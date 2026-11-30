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
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest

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
    ProviderFailureError,
    QueryKind,
    ReadRequest,
    RefreshObservation,
    RefreshRequest,
)
from metabrowser.inventory_engine.coordinator import (
    HostChange,
    InventoryCoordinator,
    InventoryRecoveringError,
    InventoryRootFailedError,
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
    """Wrap the harness's backend and keep the wrapper, so a case can reach its faults."""

    def __init__(self) -> None:
        self.backend: PerturbedBackend | None = None

    def __call__(self, inner: InventoryBackend) -> InventoryBackend:
        self.backend = PerturbedBackend(inner, Perturbation(provider_name="renamed"))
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
            assert isinstance(raised.value.__cause__, OSError)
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
            assert str(raised.value.__cause__) == f"handle {attempts}"
            # The next try is the re-probe, an hour away here.
            await asyncio.sleep(0.1)
            assert backend.opens_attempted == len(backend.handles) == 1 + attempts

    asyncio.run(run())


def test_a_handle_that_serves_past_the_healthy_window_refills_the_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "RECOVERY_HEALTHY_S", 0.0)
    failures = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S) + 2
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
    monkeypatch.setattr(coordinator_module, "RECOVERY_REPROBE_DELAYS_S", (0.3,))
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    (tmp_path / "kept.txt").write_text("kept", encoding="utf-8")
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            await coordinator.replace_decoration("kept.txt", _DECORATION)
            cursor, _version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=cursor)
            # Every reopen of the episode fails, and so does the first re-probe.
            backend.fail_opens(*(OSError(f"open {index}") for index in range(attempts + 1)))
            backend.handles[0].fail_changes(RuntimeError("injected"))

            failed = await _next(changes)
            assert failed.state.phase is LifecyclePhase.FAILED
            with pytest.raises(InventoryRootFailedError) as raised:
                await coordinator.read(ReadRequest())
            assert raised.value.outage.reprobe_in_s == 1
            # A re-probe that fails publishes nothing; the one after it serves.
            reopened = await _next(changes)
            await changes.aclose()
            assert reopened.reset
            assert reopened.state.phase is not LifecyclePhase.FAILED
            assert backend.opens_attempted == 1 + attempts + 2
            await wait_until_settled(harness.runtime)
            read = await coordinator.read(
                ReadRequest(queries=(EntryQuery(query_id="entry", path="kept.txt"),))
            )
            assert read.entries["kept.txt"].decoration == _DECORATION
            await _assert_live(coordinator, tmp_path, "after.txt")

    asyncio.run(run())


def test_a_reopen_that_hangs_holds_no_other_call_and_is_abandoned_at_its_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_S", 0.2)
    attempts = len(coordinator_module.RECOVERY_ATTEMPT_DELAYS_S)
    wrapper = _Wrapper()

    async def run() -> None:
        async with inventory_harness(tmp_path, config=_CONFIG, wrap=wrapper) as harness:
            coordinator = harness.runtime.coordinator
            backend = wrapper.wrapped
            gate = backend.hold_opens()
            try:
                backend.handles[0].fail_changes(RuntimeError("injected"))
                await _wait_for(lambda: backend.opens_attempted == 2)
                # While the reopen hangs, a checkpoint answers the reopening state and a
                # read fails at once with the retryable error.
                _cursor, _version, state = await asyncio.wait_for(coordinator.checkpoint(), 1)
                assert state.phase is LifecyclePhase.OPENING
                assert [(issue.code, issue.transient) for issue in state.issues] == [
                    (IssueCode.PROVIDER_FAILURE, True)
                ]
                with pytest.raises(InventoryRecoveringError) as raised:
                    await asyncio.wait_for(coordinator.read(ReadRequest()), 1)
                assert raised.value.outage.reprobe_in_s is None
                # Each hung open is abandoned at its bound, so the episode still ends.
                await _wait_for_phase(coordinator, LifecyclePhase.FAILED)
                assert backend.opens_attempted == 1 + attempts
            finally:
                gate.set()
            # A handle that an abandoned open returns late is closed, never served.
            await _wait_for(lambda: len(backend.handles) == 1 + attempts)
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
    """A read in flight on a failed handle past `RECOVERY_DRAIN_TIMEOUT_S` meets a closed
    handle, or returns after recovery detached it; either way the caller gets a provider
    failure it can retry, never the closed handle or a consistency error (a 500)."""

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
            await asyncio.sleep(0.05)
            failed.fail_changes(RuntimeError("injected"))
            await _wait_for(lambda: failed.closed)
            gate.set()
            with pytest.raises(ProviderFailureError) as raised:
                await read
            assert not isinstance(raised.value, InventoryClosedError)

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

    monkeypatch.setattr(coordinator_module, "RECOVERY_OPEN_TIMEOUT_S", 0.2)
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
