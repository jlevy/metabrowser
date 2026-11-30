"""The coordinator's supervisor replaces a failed provider handle (D14, R26).

Each case serves the provider the environment selects behind `tests/perturbed_provider.py`,
whose fault seams fail the change iterator, a read, the reopen, or the close, or hold the
reopen, and checks what the host does: close the failed handle within a bound, reopen the
root, publish a reset, and keep live updates and decorations; spend one budget across
reopened handles that fail again before they prove themselves; never hold another call
behind recovery; and, once the budget is spent, leave the root in a typed failed state
that re-probes on its own schedule and that an open clears.
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import math
import time
import weakref
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import ClassVar

import pytest

from metabrowser.active_tracker import run_active_tracker
from metabrowser.events import FsResyncRequired
from metabrowser.events_route import _read_index_meta, _read_index_progress
from metabrowser.inventory_engine import coordinator as coordinator_module
from metabrowser.inventory_engine import runtime as runtime_module
from metabrowser.inventory_engine.contract import (
    DirectoryQuery,
    EntryPresence,
    EntryProjection,
    EntryQuery,
    IndexState,
    InventoryBackend,
    InventoryClosedError,
    InventoryConfig,
    IssueCode,
    LifecyclePhase,
    ObservationKind,
    PriorityRequest,
    ProviderFailureError,
    QueryKind,
    ReadRequest,
    ReadResult,
    RefreshObservation,
    RefreshRequest,
)
from metabrowser.inventory_engine.coordinator import (
    HostChange,
    InventoryCoordinator,
    InventoryPublicationError,
    InventoryRecoveringError,
    InventoryRootFailedError,
    InventoryUnservedError,
    _is_panic,
)
from metabrowser.inventory_engine.factory import InventoryProvider
from metabrowser.inventory_engine.overlay import InventoryDecoration
from metabrowser.inventory_engine.seams import DiscoveryGate, ProviderSeams
from tests.inventory_harness import inventory_harness, wait_until_settled
from tests.perturbed_provider import (
    Perturbation,
    PerturbedBackend,
    PerturbedHandle,
    reads_asking_for,
)

_CONFIG = InventoryConfig(watch_mode="off")
_DECORATION = InventoryDecoration(active=True)


class _Panic(BaseException):
    """A failure that is not an `Exception`, as a native panic surfaces."""


@pytest.fixture(autouse=True)
def immediate_reopens(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reopen at once, and never re-probe within a case unless it says so."""

    monkeypatch.setattr(coordinator_module, "RECOVERY_ATTEMPT_DELAYS_S", (0.0, 0.0, 0.0))
    monkeypatch.setattr(coordinator_module, "RECOVERY_REPROBE_DELAYS_S", (3600.0,))


class _Wrapper:
    """Wrap the harness's backend and keep the wrapper, so a case can reach its faults.

    *open_delay_s* delays every open from the first (`PerturbedBackend.delay_opens`).
    """

    def __init__(self, *, open_delay_s: float = 0.0) -> None:
        self.backend: PerturbedBackend | None = None
        self._open_delay_s = open_delay_s

    def __call__(self, inner: InventoryBackend) -> InventoryBackend:
        self.backend = PerturbedBackend(inner, Perturbation(provider_name="renamed"))
        self.backend.delay_opens(self._open_delay_s)
        return self.backend

    @property
    def wrapped(self) -> PerturbedBackend:
        assert self.backend is not None
        return self.backend


async def _next(changes: AsyncIterator[HostChange], timeout: float = 5.0) -> HostChange:
    return await asyncio.wait_for(anext(changes), timeout)


async def _present(coordinator: InventoryCoordinator, path: str) -> bool:
    read = await coordinator.read(ReadRequest(queries=(EntryQuery(query_id="entry", path=path),)))
    projection = read.result.projection("entry")
    assert isinstance(projection, EntryProjection)
    return projection.presence is EntryPresence.PRESENT


async def _assert_live(coordinator: InventoryCoordinator, root: Path, name: str) -> None:
    """A refresh after recovery reaches the host stream: live updates did not stop.

    The reopened handle may still be discovering, so changes from that discovery can
    come first; the refresh's change converges among them.
    """

    cursor, _version, _state = await coordinator.checkpoint()
    changes = coordinator.changes(after=cursor)
    (root / name).write_text(name, encoding="utf-8")
    await coordinator.refresh(
        RefreshRequest(observations=(RefreshObservation(path=name, kind=ObservationKind.CREATED),))
    )
    try:
        async with asyncio.timeout(5):
            while name not in (await anext(changes)).dirty_paths:
                pass
    finally:
        await changes.aclose()
    assert await _present(coordinator, name)


@pytest.mark.parametrize(
    "error", [RuntimeError("injected"), _Panic("injected")], ids=lambda error: type(error).__name__
)
def test_a_failed_change_stream_reopens_the_root_and_keeps_live_updates(
    tmp_path: Path, error: BaseException
) -> None:
    """A provider failure in `changes()`, a native panic included, is recovered.

    Before the supervisor, an `Exception` published a reset and ended live updates, and a
    `BaseException` escaped the relay's TaskGroup: no reset, and the group raised again
    from the coordinator's close.
    """

    (tmp_path / "kept.txt").write_text("kept", encoding="utf-8")
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            await coordinator.replace_decoration("kept.txt", _DECORATION)
            cursor, _version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            failed = wrapper.wrapped.handles[0]
            failed.fail_changes(error)

            reset = await _next(changes)
            await changes.aclose()
            assert reset.reset
            assert reset.cursor.session != cursor.session
            assert failed.closed
            assert len(wrapper.wrapped.handles) == 2
            await wait_until_settled(harness.runtime)
            read = await coordinator.read(
                ReadRequest(queries=(EntryQuery(query_id="entry", path="kept.txt"),))
            )
            assert read.entries["kept.txt"].decoration == _DECORATION
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


def test_a_read_that_reports_provider_failure_starts_recovery(tmp_path: Path) -> None:
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            cursor, _version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            wrapper.wrapped.handles[0].fail_next_read(ProviderFailureError("poisoned root"))
            with pytest.raises(ProviderFailureError, match="poisoned root"):
                await coordinator.read(ReadRequest())
            assert (await _next(changes)).reset
            await changes.aclose()
            assert len(wrapper.wrapped.handles) == 2
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


def test_past_the_reopen_cap_the_root_is_failed_until_it_opens_again(tmp_path: Path) -> None:
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    wrapper = _Wrapper()

    async def run() -> None:
        (tmp_path / "kept.txt").write_text("kept", encoding="utf-8")
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            await coordinator.replace_decoration("kept.txt", _DECORATION)
            cursor, served, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            wrapper.wrapped.fail_opens(*(OSError(f"open {index}") for index in range(attempts)))
            wrapper.wrapped.handles[0].fail_changes(_Panic("injected"))

            failed = await _next(changes)
            assert failed.reset
            assert failed.state.phase is LifecyclePhase.FAILED
            assert [issue.code for issue in failed.state.issues] == [IssueCode.PROVIDER_FAILURE]
            assert "_Panic" in failed.state.issues[0].detail
            assert "OSError" in failed.state.issues[0].detail
            # The failed state has an identity of its own, so nothing keyed on the
            # served version (a snapshot floor, an ETag) can take it as already seen.
            assert failed.version.engine.session != served.engine.session
            assert failed.cursor.session != cursor.session
            _cursor, _version, state = await coordinator.checkpoint()
            assert state == failed.state
            with pytest.raises(InventoryRootFailedError) as raised:
                await coordinator.read(ReadRequest())
            assert str(raised.value.__cause__) == f"OSError: open {attempts - 1}"
            assert raised.value.outage.state == failed.state
            assert raised.value.outage.reprobe_in_s is not None
            assert len(wrapper.wrapped.handles) == 1

            # Opening the root again is the way out: it keeps the root's decorations,
            # as recovery's own reopens do, and the stream carries on.
            await coordinator.open(tmp_path)
            reopened = await _next(changes)
            await changes.aclose()
            assert reopened.reset
            assert reopened.state.phase is not LifecyclePhase.FAILED
            await wait_until_settled(harness.runtime)
            read = await coordinator.read(
                ReadRequest(queries=(EntryQuery(query_id="entry", path="kept.txt"),))
            )
            assert read.entries["kept.txt"].decoration == _DECORATION
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


def test_a_close_that_hangs_is_abandoned_after_its_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bound = 0.05
    monkeypatch.setattr(coordinator_module, "RECOVERY_CLOSE_TIMEOUT_S", bound)
    wrapper = _Wrapper()

    async def run() -> float:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            cursor, _version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            failed = wrapper.wrapped.handles[0]
            failed.delay_close(bound * 10)
            started = time.monotonic()
            failed.fail_changes(RuntimeError("injected"))
            assert (await _next(changes)).reset
            elapsed = time.monotonic() - started
            await changes.aclose()
            assert not failed.closed
            await _assert_live(coordinator, tmp_path, "after.txt")
            # The abandoned close still finishes on its own.
            for _attempt in range(100):
                if failed.closed:
                    break
                await asyncio.sleep(bound)
            assert failed.closed
            return elapsed

    assert asyncio.run(run()) < 0.4


def test_close_during_the_reopen_backoff_ends_recovery_without_reopening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "RECOVERY_ATTEMPT_DELAYS_S", (0.0, 30.0))
    wrapper = _Wrapper()

    async def run() -> float:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            wrapper.wrapped.fail_opens(OSError("open"))
            wrapper.wrapped.handles[0].fail_changes(RuntimeError("injected"))
            # The first attempt fails at once; then the supervisor is backing off.
            await asyncio.sleep(0.2)
            started = time.monotonic()
            await coordinator.close()
            elapsed = time.monotonic() - started
            assert len(wrapper.wrapped.handles) == 1
            return elapsed

    assert asyncio.run(run()) < 5.0


async def _wait_for(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    async with asyncio.timeout(timeout):
        while True:
            if condition():
                return
            await asyncio.sleep(0.005)


async def _wait_until_served(coordinator: InventoryCoordinator, timeout: float = 5.0) -> None:
    """Wait until a handle serves the root again: a read is answered, not refused.

    A failure armed on a seam reaches the coordinator a few steps later, so a caller
    first waits for something only the failure causes, such as the reopen's open.
    """

    async with asyncio.timeout(timeout):
        while True:
            try:
                await coordinator.read(ReadRequest())
            except InventoryUnservedError:
                await asyncio.sleep(0.005)
            else:
                return


async def _wait_for_phase(
    coordinator: InventoryCoordinator, phase: LifecyclePhase, timeout: float = 5.0
) -> IndexState:
    async with asyncio.timeout(timeout):
        while True:
            _cursor, _version, state = await coordinator.checkpoint()
            if state.phase is phase:
                return state
            await asyncio.sleep(0.005)


@pytest.mark.parametrize("settle", [False, True], ids=["during-discovery", "after-settling"])
def test_handles_that_fail_again_after_each_reopen_spend_one_budget(
    tmp_path: Path, settle: bool
) -> None:
    """A root whose reopened handles fail again, during discovery or soon after it,
    reopens once per attempt delay and is then left failed, though every open succeeded.

    Before the budget spanned recoveries, each successful reopen began a fresh one, and
    such a root reopened without end.
    """

    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            for index in range(1 + attempts):
                await _wait_for(lambda index=index: len(backend.handles) > index)
                if settle:
                    await wait_until_settled(harness.runtime)
                backend.handles[index].fail_changes(RuntimeError(f"handle {index}"))
            state = await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
            assert [issue.code for issue in state.issues] == [IssueCode.PROVIDER_FAILURE]
            with pytest.raises(InventoryRootFailedError) as raised:
                await coordinator.read(ReadRequest())
            assert str(raised.value.__cause__) == f"RuntimeError: handle {attempts}"
            # The next try is the re-probe, an hour away here.
            await asyncio.sleep(0.1)
            assert backend.opens_attempted == len(backend.handles) == 1 + attempts

    asyncio.run(run())


def test_a_handle_that_serves_past_the_healthy_window_refills_the_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "RECOVERY_HEALTHY_S", 0.0)
    failures = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S) + 2
    # Every failure here begins an episode; the window that bounds how many may is
    # `test_episodes_that_keep_beginning_within_the_window_spend_one_budget`'s.
    monkeypatch.setattr(coordinator_module, "RECOVERY_EPISODES_PER_WINDOW", failures + 1)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            for index in range(failures):
                await _wait_for(lambda index=index: len(backend.handles) > index)
                await wait_until_settled(harness.runtime)
                backend.handles[index].fail_changes(RuntimeError(f"handle {index}"))
            await _wait_for(lambda: len(backend.handles) == failures + 1)
            await wait_until_settled(harness.runtime)
            _cursor, _version, state = await coordinator.checkpoint()
            assert state.phase is not LifecyclePhase.FAILED
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


def test_a_failed_root_reprobes_on_its_schedule_and_serves_once_the_cause_clears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The root is failed, says when it tries again, and serves after a re-probe succeeds.

    Each re-probe waits a whole second, so the failed root is read well inside the first
    wait; the phases are read from checkpoints, which no later reset can replace, as one
    could replace an earlier reset in a subscriber's queue.
    """

    delay = 1.0
    monkeypatch.setattr(coordinator_module, "RECOVERY_REPROBE_DELAYS_S", (delay,))
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    (tmp_path / "kept.txt").write_text("kept", encoding="utf-8")
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            await coordinator.replace_decoration("kept.txt", _DECORATION)
            # Every reopen of the episode fails, and so does the first re-probe.
            backend.fail_opens(*(OSError(f"open {index}") for index in range(attempts + 1)))
            backend.handles[0].fail_changes(RuntimeError("injected"))

            await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
            with pytest.raises(InventoryRootFailedError) as raised:
                await coordinator.read(ReadRequest())
            assert raised.value.outage.reprobe_in_s == math.ceil(delay)
            # A re-probe that fails publishes nothing; the one after it serves.
            await _wait_until_served(coordinator, timeout=10)
            await wait_until_settled(harness.runtime)
            assert len(backend.handles) == 2
            assert backend.opens_attempted == 1 + attempts + 2
            read = await coordinator.read(
                ReadRequest(queries=(EntryQuery(query_id="entry", path="kept.txt"),))
            )
            assert read.entries["kept.txt"].decoration == _DECORATION
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


def test_a_reopen_that_hangs_holds_no_other_call_and_is_abandoned_at_its_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While a reopen hangs, the root answers its own reopening state at once, at a
    version no served handle has; the hung open is abandoned at its bound, and the handle
    it returns late is closed."""

    monkeypatch.setattr(coordinator_module, "RECOVERY_ATTEMPT_DELAYS_S", (0.0,))
    monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_S", 2.0)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            _cursor, served, _state = await coordinator.checkpoint()
            gate = backend.hold_opens()
            try:
                backend.handles[0].fail_changes(RuntimeError("injected"))
                await _wait_for(lambda: backend.opens_attempted == 2)
                # While the reopen hangs, a checkpoint answers the reopening state, in a
                # version of its own, and a read fails at once with the retryable error.
                _cursor, version, state = await asyncio.wait_for(coordinator.checkpoint(), 0.5)
                assert state.phase is LifecyclePhase.OPENING
                assert [(issue.code, issue.transient) for issue in state.issues] == [
                    (IssueCode.PROVIDER_FAILURE, True)
                ]
                assert version.engine.session != served.engine.session
                with pytest.raises(InventoryRecoveringError) as raised:
                    await asyncio.wait_for(coordinator.read(ReadRequest()), 0.5)
                assert raised.value.outage.reprobe_in_s is None
                assert raised.value.outage.version == version
                # The hung open is abandoned at its bound, so the episode still ends.
                await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
                assert backend.opens_attempted == 2
            finally:
                gate.set()
            # A handle that an abandoned open returns late is closed, never served.
            await _wait_for(lambda: len(backend.handles) == 2)
            await _wait_for(lambda: all(handle.closed for handle in backend.handles))
            _cursor, _version, state = await coordinator.checkpoint()
            assert state.phase is LifecyclePhase.FAILED

    asyncio.run(run())


def test_close_returns_while_a_reopen_hangs(tmp_path: Path) -> None:
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            backend = wrapper.wrapped
            gate = backend.hold_opens()
            try:
                backend.handles[0].fail_changes(RuntimeError("injected"))
                await _wait_for(lambda: backend.opens_attempted == 2)
                # Well inside the open bound: close does not wait for the reopen.
                await asyncio.wait_for(
                    harness.runtime.coordinator.close(),
                    coordinator_module.RECOVERY_OPEN_TIMEOUT_S / 2,
                )
            finally:
                gate.set()
            await _wait_for(lambda: len(backend.handles) == 2 and backend.handles[1].closed)

    asyncio.run(run())


def test_close_bounds_its_wait_for_a_failed_handle_that_never_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(coordinator_module, "RECOVERY_CLOSE_TIMEOUT_S", 0.05)
    wrapper = _Wrapper()

    async def run() -> PerturbedHandle:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            cursor, _version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            failed = wrapper.wrapped.handles[0]
            failed.delay_close(60)
            failed.fail_changes(RuntimeError("injected"))
            assert (await _next(changes)).reset
            await changes.aclose()
            await asyncio.wait_for(coordinator.close(), 5)
            return failed

    with caplog.at_level("WARNING", logger="metabrowser.inventory_engine.coordinator"):
        failed = asyncio.run(run())
    assert not failed.closed
    assert "detached close or open" in caplog.text


def test_a_read_that_panics_answers_a_provider_failure_and_starts_recovery(
    tmp_path: Path,
) -> None:
    """A failure that is not an `Exception` from a command recovers as the relay's does.

    Before, it escaped the coordinator raw and started nothing.
    """

    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            cursor, _version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            wrapper.wrapped.handles[0].fail_next_read(_Panic("native panic"))
            with pytest.raises(ProviderFailureError) as raised:
                await coordinator.read(ReadRequest())
            assert isinstance(raised.value.__cause__, _Panic)
            assert (await _next(changes)).reset
            await changes.aclose()
            assert len(wrapper.wrapped.handles) == 2
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


def test_a_read_that_outlives_the_drain_answers_the_retryable_outage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read in flight on a failed handle past `RECOVERY_DRAIN_TIMEOUT_S` runs on into a
    closed handle; the caller gets the root's retryable outage, never what the closed
    handle answered or a consistency error (a 500)."""

    monkeypatch.setattr(coordinator_module, "RECOVERY_DRAIN_TIMEOUT_S", 0.05)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            failed = wrapper.wrapped.handles[0]
            gate = failed.hold_reads(matching=reads_asking_for(QueryKind.DIRECTORY))
            read = asyncio.ensure_future(
                coordinator.read(ReadRequest(queries=(DirectoryQuery(query_id="tree", path=""),)))
            )
            await asyncio.wait_for(failed.read_held.wait(), 5)
            # The reopen hangs, so the root is still recovering when the read returns.
            opens = wrapper.wrapped.hold_opens()
            try:
                failed.fail_changes(RuntimeError("injected"))
                await _wait_for(lambda: failed.closed)
                assert not read.done()
                gate.set()
                with pytest.raises(InventoryRecoveringError):
                    await read
            finally:
                opens.set()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("error", "panic"),
    [
        (_Panic("native"), True),
        (BaseExceptionGroup("task group", [_Panic("native")]), True),
        (RuntimeError("ordinary"), False),
        (ExceptionGroup("ordinary", [RuntimeError("ordinary")]), False),
        (asyncio.CancelledError(), False),
        (KeyboardInterrupt(), False),
        (SystemExit(1), False),
        (GeneratorExit(), False),
        (BaseExceptionGroup("with an exit", [_Panic("native"), KeyboardInterrupt()]), False),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, BaseException) else str(value),
)
def test_cancellation_and_exits_are_never_taken_for_a_panic(
    error: BaseException, panic: bool
) -> None:
    """Recovery treats a panic as a provider failure; a request to stop is never one."""

    assert _is_panic(error) is panic


def test_a_connection_idle_since_its_snapshot_is_told_the_root_failed(tmp_path: Path) -> None:
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    wrapper = _Wrapper()

    async def run() -> object:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            _snapshot, queue = await harness.bus.snapshot_and_attach("root-depth-2")
            wrapper.wrapped.fail_opens(*(OSError(f"open {index}") for index in range(attempts)))
            wrapper.wrapped.handles[0].fail_changes(RuntimeError("injected"))
            await _wait_for_phase(harness.runtime.coordinator, LifecyclePhase.FAILED)
            return (await asyncio.wait_for(queue.get(), 5)).event

    assert isinstance(asyncio.run(run()), FsResyncRequired)


def test_the_index_routes_report_a_root_no_handle_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reopening reads as an active scan, so a progress poll keeps polling; failed reads
    as failed. Both carry the `provider_failure` issue, and neither raises."""

    monkeypatch.setattr(coordinator_module, "RECOVERY_ATTEMPT_DELAYS_S", (0.0,))
    monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_S", 1.0)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            backend = wrapper.wrapped
            gate = backend.hold_opens()
            try:
                backend.handles[0].fail_changes(RuntimeError("injected"))
                await _wait_for(lambda: backend.opens_attempted == 2)
                progress, _session = await _read_index_progress(harness.runtime)
                assert (progress.status, progress.active, progress.complete) == (
                    "scanning",
                    True,
                    False,
                )
                assert [(issue["code"], issue["transient"]) for issue in progress.issues] == [
                    ("provider_failure", True)
                ]
                await _wait_for_phase(harness.runtime.coordinator, LifecyclePhase.FAILED)
                progress, _session = await _read_index_progress(harness.runtime)
                meta, _etag = await _read_index_meta(harness.runtime)
            finally:
                gate.set()
            for envelope in (progress, meta):
                assert (envelope.status, envelope.complete) == ("failed", False)
                assert [issue["code"] for issue in envelope.issues] == ["provider_failure"]
            assert not progress.active
            assert (meta.watch_state, meta.watch_reason) == ("off", "provider_failure")

    asyncio.run(run())


# ── What recovery never does ─────────────────────────────────────────────────


def test_a_read_session_leased_before_a_failure_never_reaches_the_failed_handle(
    tmp_path: Path,
) -> None:
    """A lease outlives its handle's failure, but its reads stop at the coordinator: each
    raises the root's outage without calling the handle recovery has detached, which a
    native provider may already be tearing down."""

    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            failed = backend.handles[0]
            opens = backend.hold_opens()
            try:
                async with coordinator.read_session() as session:
                    await session.read(ReadRequest())
                    failed.fail_changes(RuntimeError("injected"))
                    await _wait_for_phase(coordinator, LifecyclePhase.OPENING)
                    commands = len(failed.commands)
                    for _attempt in range(3):
                        with pytest.raises(InventoryRecoveringError):
                            await session.read(ReadRequest())
                    assert len(failed.commands) == commands
            finally:
                opens.set()

    asyncio.run(run())


@pytest.mark.parametrize("command", ["read", "refresh", "prioritize"])
def test_a_command_admitted_before_a_failure_starts_only_on_a_served_handle(
    tmp_path: Path, command: str
) -> None:
    """A command admitted while its handle served, whose failure is reported before the
    command's first step, never reaches the provider: no command starts on a handle once
    its failure is known, however late in its admission the failure lands."""

    (tmp_path / "hinted.txt").write_text("hinted", encoding="utf-8")
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            failed = backend.handles[0]
            calls: dict[str, Callable[[], Awaitable[object]]] = {
                "read": lambda: coordinator.read(ReadRequest()),
                "refresh": lambda: coordinator.refresh(
                    RefreshRequest(
                        observations=(
                            RefreshObservation(path="hinted.txt", kind=ObservationKind.MODIFIED),
                        )
                    )
                ),
                "prioritize": lambda: coordinator.prioritize(
                    PriorityRequest(paths=("hinted.txt",))
                ),
            }
            before = list(failed.commands)
            opens = backend.hold_opens()
            try:
                admitted = asyncio.ensure_future(calls[command]())
                # Runs after the command's admission, which takes the lock without
                # waiting, and before the step that would start it on the provider.
                asyncio.get_running_loop().call_soon(
                    coordinator._request_recovery, failed, ProviderFailureError("meanwhile")
                )
                with pytest.raises(InventoryRecoveringError):
                    await admitted
                assert failed.commands == before
            finally:
                opens.set()

    asyncio.run(run())


def test_a_change_stream_slow_to_stop_holds_no_call_behind_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The failed handle's relay is cancelled when the failure is reported and joined
    without the lock, so while its change stream takes its time to stop, as a native
    change thread that has to join does, the failing read still gets its answer, a
    checkpoint answers, and the root reopens and serves.

    Before, the supervisor joined the relay under the coordinator lock, with no bound:
    every read and checkpoint, and the failing read's own answer, waited for the stream.
    """

    monkeypatch.setattr(coordinator_module, "RECOVERY_DRAIN_TIMEOUT_S", 0.2)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            failed = wrapper.wrapped.handles[0]
            stop = failed.hold_changes_stop()
            try:
                failed.fail_next_read(ProviderFailureError("poisoned root"))
                with pytest.raises(ProviderFailureError, match="poisoned root"):
                    await asyncio.wait_for(coordinator.read(ReadRequest()), 2)
                await asyncio.wait_for(coordinator.checkpoint(), 2)
                await _wait_until_served(coordinator)
                assert not failed.changes_stopped.is_set()
                assert len(wrapper.wrapped.handles) == 2
                await _assert_live(coordinator, tmp_path, "after.txt")
            finally:
                stop.set()
            await asyncio.wait_for(failed.changes_stopped.wait(), 5)

    asyncio.run(run())


def test_a_failure_reported_while_an_open_takes_the_root_over_starts_no_recovery(
    tmp_path: Path,
) -> None:
    """An open owns the root from the moment it begins, so a failure the old handle
    reports while the open waits for its operations is the open's to end: no supervisor
    starts, the open closes the old handle and serves the new root, and nothing reopens
    the old root over it."""

    root = tmp_path / "root"
    other = tmp_path / "other"
    root.mkdir()
    other.mkdir()
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(root, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            old = backend.handles[0]
            gate = old.hold_reads()
            reading = asyncio.ensure_future(coordinator.read(ReadRequest()))
            await asyncio.wait_for(old.read_held.wait(), 5)
            opening = asyncio.ensure_future(coordinator.open(other))
            await _wait_for(lambda: coordinator._transitioning)
            old.fail_next_read(ProviderFailureError("during the open"))
            gate.set()
            with pytest.raises(ProviderFailureError, match="during the open"):
                await reading
            assert not coordinator._supervisors
            await asyncio.wait_for(opening, 5)
            assert backend.opens_attempted == len(backend.handles) == 2
            assert old.closed and not backend.handles[1].closed
            await _assert_live(coordinator, other, "after.txt")
            assert backend.opens_attempted == 2

    asyncio.run(run())


def test_a_failure_only_a_cancelled_caller_saw_still_starts_recovery(tmp_path: Path) -> None:
    """The command's own outcome decides: a caller that went away before its command
    failed (a client that disconnected) does not hide the failure."""

    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            failed = wrapper.wrapped.handles[0]
            gate = failed.hold_reads()
            caller = asyncio.ensure_future(coordinator.read(ReadRequest()))
            await asyncio.wait_for(failed.read_held.wait(), 5)
            caller.cancel()
            failed.fail_next_read(ProviderFailureError("after the caller left"))
            gate.set()
            with pytest.raises(asyncio.CancelledError):
                await caller
            await _wait_until_served(coordinator)
            assert len(wrapper.wrapped.handles) == 2

    asyncio.run(run())


@pytest.mark.parametrize("raised", ["synchronously", "in-a-group", "as-closed"])
def test_a_provider_failure_however_a_command_raises_it_starts_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raised: str
) -> None:
    """A command that raises its failure before it returns an awaitable, one whose own
    task group carries it, and a served handle that says it is closed, which only the
    coordinator may do, are all provider failures: the caller gets a typed provider
    failure, and the root is reopened.

    Before, the first escaped recovery, the second reached the routes as a 500, and the
    third answered every request as an inventory nothing would reopen.
    """

    wrapper = _Wrapper()

    def raise_at_the_call(request: ReadRequest) -> Awaitable[ReadResult]:
        raise ProviderFailureError("raised at the call")

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            failed = wrapper.wrapped.handles[0]
            if raised == "synchronously":
                monkeypatch.setattr(failed, "read", raise_at_the_call)
            elif raised == "in-a-group":
                failed.fail_next_read(
                    ExceptionGroup("the provider's tasks failed", [ProviderFailureError("inner")])
                )
            else:
                failed.fail_next_read(InventoryClosedError("the native root is gone"))
            with pytest.raises(ProviderFailureError) as caught:
                await coordinator.read(ReadRequest())
            if raised == "as-closed":
                assert isinstance(caught.value, InventoryRecoveringError)
            await _wait_until_served(coordinator)
            assert len(wrapper.wrapped.handles) == 2

    asyncio.run(run())


def test_a_change_stream_that_raises_its_own_cancellation_is_a_provider_failure(
    tmp_path: Path,
) -> None:
    """A relay ends only when the coordinator cancels it; a stream that raises a
    cancellation nobody asked for has failed, and is recovered.

    Before, the relay's task group took the child's cancellation for an orderly end: the
    relay stopped without a word, every refresh failed its publication, and live updates
    were dead for good.
    """

    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            cursor, _version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            wrapper.wrapped.handles[0].fail_changes(asyncio.CancelledError())
            reset = await _next(changes)
            await changes.aclose()
            assert reset.reset
            assert reset.cursor.session != cursor.session
            await _wait_until_served(coordinator)
            assert len(wrapper.wrapped.handles) == 2
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


@pytest.mark.parametrize("outcome", ["reopened", "left-failed"])
def test_recovery_keeps_nothing_of_the_failed_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    """Recovery keeps the failure that began an episode, and the last one while the root
    is failed, but only as records: a failure's traceback holds the failed handle's
    frames, and with the handle the whole index it retained.

    The coordinator's log is off, since a log handler that keeps records, as the test
    runner's does, keeps their tracebacks too.
    """

    monkeypatch.setattr(coordinator_module.LOG, "disabled", True)
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    wrapper = _Wrapper()

    async def run() -> bool:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            if outcome == "left-failed":
                backend.fail_opens(*(OSError(f"open {index}") for index in range(attempts)))
            failed = backend.handles.pop(0)
            released = weakref.ref(failed)
            failed.fail_changes(RuntimeError("injected"))
            if outcome == "reopened":
                # The failed handle is no longer in the list, so this is its replacement.
                await _wait_for(lambda: len(backend.handles) == 1)
                await _wait_until_served(coordinator)
                await wait_until_settled(harness.runtime)
            else:
                await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
            del failed
            await _wait_for(lambda: _closed(released))
            for _attempt in range(3):
                gc.collect()
                await asyncio.sleep(0.01)
            return released() is None

    assert asyncio.run(run())


def _closed(reference: weakref.ref[PerturbedHandle]) -> bool:
    handle = reference()
    return handle is None or handle.closed


# ── Bounds on what recovery spends ───────────────────────────────────────────


def test_a_failed_root_does_not_reprobe_beside_an_open_that_never_returned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A re-probe is skipped while an earlier open that outlived its bound still runs, so
    a root whose opens hang holds one hung open, not one more per re-probe; once it
    returns, the next re-probe opens the root."""

    monkeypatch.setattr(coordinator_module, "RECOVERY_ATTEMPT_DELAYS_S", (0.0,))
    monkeypatch.setattr(coordinator_module, "RECOVERY_REPROBE_DELAYS_S", (0.02,))
    monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_S", 0.05)
    monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_FACTOR", 0.0)
    wrapper = _Wrapper()

    def skipped() -> int:
        return sum("skipped" in record.getMessage() for record in caplog.records)

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            gate = backend.hold_opens()
            try:
                backend.handles[0].fail_changes(RuntimeError("injected"))
                await _wait_for(lambda: skipped() >= 5)
                assert backend.opens_attempted == 2
            finally:
                # The re-probe that follows gets a bound no loaded run can miss.
                monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_S", 10.0)
                gate.set()
            await _wait_until_served(coordinator)
            assert backend.opens_attempted == 3

    with caplog.at_level("WARNING", logger="metabrowser.inventory_engine.coordinator"):
        asyncio.run(run())


def test_a_reopen_may_take_as_long_as_the_roots_own_open_allows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reopen bound scales with the slowest open this root has served from: a root
    whose first open was slow may reopen slowly too, past `RECOVERY_OPEN_TIMEOUT_S`,
    without the attempt being abandoned. Before, the bound was fixed whatever the root.
    """

    first_open_s = 0.2
    monkeypatch.setattr(coordinator_module, "RECOVERY_ATTEMPT_DELAYS_S", (0.0,))
    monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_S", 0.05)
    wrapper = _Wrapper(open_delay_s=first_open_s)

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            # Past the floor, and well inside the factor's multiple of the first open.
            backend.delay_opens(first_open_s * coordinator_module.RECOVERY_OPEN_TIMEOUT_FACTOR / 4)
            backend.handles[0].fail_changes(RuntimeError("injected"))
            await _wait_for(lambda: backend.opens_attempted == 2)
            await _wait_until_served(coordinator)
            assert backend.opens_attempted == len(backend.handles) == 2

    asyncio.run(run())


def test_a_handle_still_discovering_never_proves_itself_however_long_it_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Health is counted from the end of a handle's discovery, not from its open: a root
    whose handles fail while still discovering spends one budget however long each one
    served first, as a panic on one file that discovery always reaches would."""

    monkeypatch.setattr(coordinator_module, "RECOVERY_HEALTHY_S", 0.05)
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    gate = DiscoveryGate()
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(
            tmp_path,
            config=_CONFIG,
            settle=False,
            seams=ProviderSeams(discovery_gate=gate),
            wrap=wrapper,
        ) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            for index in range(1 + attempts):
                await _wait_for(lambda index=index: len(backend.handles) > index)
                # Longer than the healthy window since this handle opened.
                await asyncio.sleep(coordinator_module.RECOVERY_HEALTHY_S * 2)
                backend.handles[index].fail_changes(RuntimeError(f"handle {index}"))
            await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
            assert backend.opens_attempted == 1 + attempts

    asyncio.run(run())


def test_episodes_that_keep_beginning_within_the_window_spend_one_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider that fails each time just after its handle proves itself begins at most
    `RECOVERY_EPISODES_PER_WINDOW` episodes in a window; its next failures continue the
    last one, which spends its budget and leaves the root failed, on the re-probe
    schedule. Before, such a root reopened once per failure for as long as it ran."""

    monkeypatch.setattr(coordinator_module, "RECOVERY_HEALTHY_S", 0.0)
    episodes = 2
    monkeypatch.setattr(coordinator_module, "RECOVERY_EPISODES_PER_WINDOW", episodes)
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    # Each episode's first reopen serves, and the last episode spends the rest of its
    # budget, one reopen per failure, before the failure that finds it spent.
    failures = episodes + attempts
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            for index in range(failures):
                await _wait_for(lambda index=index: len(backend.handles) > index)
                await wait_until_settled(harness.runtime)
                backend.handles[index].fail_changes(RuntimeError(f"handle {index}"))
            state = await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
            assert [issue.code for issue in state.issues] == [IssueCode.PROVIDER_FAILURE]
            assert backend.opens_attempted == len(backend.handles) == failures

    asyncio.run(run())


# ── Recovery racing a close ──────────────────────────────────────────────────


class _FirstReadHook(PerturbedHandle):
    """Run each armed hook in the step in which the next read of any handle returns."""

    armed: ClassVar[list[Callable[[], None]]] = []

    async def read(self, request: ReadRequest) -> ReadResult:
        result = await super().read(request)
        while self.armed:
            self.armed.pop()()
        return result


class _HookedBackend(PerturbedBackend):
    handle_type = _FirstReadHook


def test_a_close_as_a_reopen_completes_closes_the_reopened_handle(tmp_path: Path) -> None:
    """A close that begins in the step in which the supervisor's reopen returns cancels
    the supervisor before it serves the handle; the handle is closed, never leaked."""

    holder: list[PerturbedBackend] = []

    def wrap(inner: InventoryBackend) -> InventoryBackend:
        holder.append(_HookedBackend(inner, Perturbation(provider_name="renamed")))
        return holder[-1]

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrap) as harness:
            coordinator = harness.runtime.coordinator
            backend = holder[-1]
            closing: list[asyncio.Future[None]] = []
            # The reopened handle's first read is the next read any handle makes.
            _FirstReadHook.armed.append(
                lambda: closing.append(asyncio.ensure_future(coordinator.close()))
            )
            backend.handles[0].fail_changes(RuntimeError("injected"))
            await _wait_for(lambda: bool(closing))
            await asyncio.wait_for(closing[0], 5)
            assert len(backend.handles) == 2
            await _wait_for(lambda: all(handle.closed for handle in backend.handles))

    try:
        asyncio.run(run())
    finally:
        _FirstReadHook.armed.clear()


def test_a_root_left_failed_at_its_failure_never_names_an_early_reprobe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A handle that fails once the budget is spent leaves the root failed at once, but
    its re-probe schedule starts only after the handle is torn down; the re-probe the
    outage names meanwhile is never earlier than the one that comes, so a client told
    when to retry is not told too soon. Before, the hint left the teardown out."""

    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    monkeypatch.setattr(coordinator_module, "RECOVERY_REPROBE_DELAYS_S", (0.05, 60.0))
    # Longer than the hint's rounding to whole seconds, so an early hint shows.
    teardown_s = 1.2
    wrapper = _Wrapper()

    async def named_reprobe(coordinator: InventoryCoordinator) -> float:
        """When, on this clock, the root's outage says its next re-probe comes."""

        with pytest.raises(InventoryRootFailedError) as raised:
            await coordinator.read(ReadRequest())
        hint = raised.value.outage.reprobe_in_s
        assert hint is not None
        return time.monotonic() + hint

    async def run() -> tuple[float, float]:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            backend.fail_opens(*(OSError(f"open {index}") for index in range(attempts)))
            backend.handles[0].fail_changes(RuntimeError("injected"))
            # The episode's reopens fail, and the first re-probe serves a second handle,
            # which fails before it proves itself: the budget is spent at that failure.
            await _wait_for(lambda: len(backend.handles) == 2)
            await _wait_until_served(coordinator)
            reprobed = backend.handles[1]
            reprobed.delay_close(teardown_s)
            reprobed.fail_changes(RuntimeError("again"))
            await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
            at_failure = await named_reprobe(coordinator)
            await _wait_for(lambda: reprobed.closed)
            # The supervisor's schedule, set in the step after the close returns.
            await asyncio.sleep(0.05)
            return at_failure, await named_reprobe(coordinator)

    at_failure, after_teardown = asyncio.run(run())
    assert at_failure >= after_teardown


def test_close_joins_the_close_of_a_handle_an_abandoned_open_returns_meanwhile(
    tmp_path: Path,
) -> None:
    """Detached work can add more as it ends: an abandoned open that returns a handle
    while `close()` waits adds that handle's close, which the same bounded wait takes
    on, so the handle is closed by the time `close()` returns."""

    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            gate = backend.hold_opens()
            backend.handles[0].fail_changes(RuntimeError("injected"))
            await _wait_for(lambda: backend.opens_attempted == 2)
            closing = asyncio.ensure_future(coordinator.close())
            # The supervisor is joined; close is on to the work it detached.
            await _wait_for(lambda: not coordinator._supervisors)
            for _step in range(3):
                await asyncio.sleep(0)
            assert not closing.done()
            gate.set()
            await asyncio.wait_for(closing, 5)
            assert len(backend.handles) == 2
            assert backend.handles[1].closed

    asyncio.run(run())


# ── Who answers for a failed handle ──────────────────────────────────────────


def test_a_refresh_receipt_of_a_failed_handle_is_never_confirmed_by_its_replacement(
    tmp_path: Path,
) -> None:
    """`refresh()` confirms a receipt only through the relay of the handle that gave it:
    once that handle has failed, the replacement's relay, whose sequences start again,
    cannot answer for the receipt, however far it has published."""

    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            failed = wrapper.wrapped.handles[0]
            _cursor, served, _state = await coordinator.checkpoint()
            failed.fail_changes(RuntimeError("injected"))
            await _wait_for(lambda: len(wrapper.wrapped.handles) == 2)
            await _wait_until_served(coordinator)
            receipt_version = replace(served.engine, sequence=0)
            with pytest.raises(InventoryPublicationError):
                await asyncio.wait_for(coordinator._await_publication(failed, receipt_version), 2)

    asyncio.run(run())


def test_the_activity_tracker_pauses_quietly_while_no_handle_serves(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A root no handle serves is recovery's to report: the tracker says once that it
    paused and skips its ticks, rather than logging a traceback on every one."""

    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            wrapper.wrapped.fail_opens(*(OSError(f"open {index}") for index in range(attempts)))
            wrapper.wrapped.handles[0].fail_changes(RuntimeError("injected"))
            await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
            tracker = asyncio.create_task(
                run_active_tracker(
                    coordinator=coordinator,
                    config=harness.runtime.config,
                    root=tmp_path,
                    interval_s=0.005,
                )
            )
            await asyncio.sleep(0.1)
            tracker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await tracker

    with caplog.at_level("INFO", logger="metabrowser.active_tracker"):
        asyncio.run(run())
    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == "metabrowser.active_tracker"
    ]
    assert sum("paused" in message for message in messages) == 1
    assert not any("tick failed" in message for message in messages)


FAILED_ROOT_REPROBE_S = 3600.0
"""How far away a failed root's re-probe is in `serve_failed_root`: past any case."""


class FailingRootBackend(PerturbedBackend):
    """Fail the first handle's change stream as soon as it serves, and every reopen."""

    def __init__(self, inner: InventoryBackend) -> None:
        super().__init__(inner, Perturbation(provider_name="perturbed"))

    async def open(self, root: Path, config: InventoryConfig) -> PerturbedHandle:
        handle = await super().open(root, config)
        if len(self.handles) == 1:
            handle.fail_changes(RuntimeError("the change stream failed"))
            attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
            self.fail_opens(*(OSError(f"reopen {index}") for index in range(attempts)))
        return handle


def failed_root_seams() -> ProviderSeams:
    """Hold the first handle in discovery, so until the root fails it reads as a scan."""

    return ProviderSeams(discovery_gate=DiscoveryGate())


class _HeldClock:
    """`time` for the coordinator, with the clock it schedules re-probes by held still.

    A failed root reports the whole seconds until its re-probe, which a transcript would
    otherwise pin at whatever the run's own latency left of them.
    """

    @staticmethod
    def monotonic() -> float:
        return 0.0

    @staticmethod
    def monotonic_ns() -> int:
        return time.monotonic_ns()


def hold_failed_root_schedule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spend the recovery budget at once, re-probe only after an hour, and report it whole."""

    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    monkeypatch.setattr(coordinator_module, "RECOVERY_ATTEMPT_DELAYS_S", (0.0,) * attempts)
    monkeypatch.setattr(coordinator_module, "RECOVERY_REPROBE_DELAYS_S", (FAILED_ROOT_REPROBE_S,))
    monkeypatch.setattr(coordinator_module, "time", _HeldClock)


def serve_failed_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every runtime the process opens leave its root failed, deterministically.

    The first handle is held in discovery (`failed_root_seams`), so until the root fails
    a progress poll reads an active scan, as ``metab --api`` waits on; its change stream
    fails at once, and every reopen of the episode fails, so the root is left failed
    (`FailingRootBackend`). The re-probe is `FAILED_ROOT_REPROBE_S` away on a held clock
    (`hold_failed_root_schedule`), and the provider is renamed, so what a transcript pins
    is the same for any provider and any run.
    """

    hold_failed_root_schedule(monkeypatch)
    real = runtime_module.create_inventory_backend

    def failing(
        provider: InventoryProvider | str = InventoryProvider.PYTHON,
        *,
        seams: ProviderSeams | None = None,
    ) -> InventoryBackend:
        if seams is not None:
            raise ValueError("a failed root serves its own seams")
        return FailingRootBackend(real(provider, seams=failed_root_seams()))

    monkeypatch.setattr(runtime_module, "create_inventory_backend", failing)


class _RecoveringRootBackend(PerturbedBackend):
    """Fail the first handle's first progress read, and hold every reopen until abandoned."""

    async def open(self, root: Path, config: InventoryConfig) -> PerturbedHandle:
        if self.handles:
            # A reopen that never returns while a command runs, and that stops when
            # recovery abandons it, so the application's shutdown is not held.
            self.opens_attempted += 1
            await asyncio.Event().wait()
        handle = await super().open(root, config)
        handle.fail_next_read(
            ProviderFailureError("the provider failed during a read"),
            matching=reads_asking_for(
                QueryKind.DIAGNOSTICS, matching=lambda query: query.query_id == "progress"
            ),
        )
        return handle


def serve_recovering_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every runtime the process opens be reopening its root when asked, at once.

    The first read of the index progress, the first thing ``metab --api`` asks, meets a
    provider failure, and the reopen that starts never returns while the command runs, so
    every later answer is the root's reopening state. The provider is renamed, so what a
    transcript pins is the same for any provider.
    """

    real = runtime_module.create_inventory_backend

    def recovering(
        provider: InventoryProvider | str = InventoryProvider.PYTHON,
        *,
        seams: ProviderSeams | None = None,
    ) -> InventoryBackend:
        if seams is not None:
            raise ValueError("a recovering root serves its own seams")
        return _RecoveringRootBackend(real(provider), Perturbation(provider_name="perturbed"))

    monkeypatch.setattr(runtime_module, "create_inventory_backend", recovering)
