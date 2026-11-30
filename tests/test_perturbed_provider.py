"""The test-only perturbing provider does what `tests/perturbed_provider.py` says.

Each case wraps the provider the environment selects, so the wrapper is proven over a
real provider, and checks one perturbation or fault at the provider boundary; one wraps
a fake provider whose batches each cover several of its versions, which the Python
provider never delivers, so the split is proven over that shape too. The last
cases reach the host through the inventory harness and pin the host rules the
perturbations once broke: a refresh's split halves publish as one host change (D8) unless
they arrive further apart than the coordinator's hold, and a refresh returns only after
the host has published its receipt's version (R27).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from dataclasses import replace
from pathlib import Path

import pytest

from metabrowser.inventory_engine.contract import (
    ChangeBatch,
    ChangeCursor,
    Coverage,
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    EntryQuery,
    Freshness,
    IndexState,
    InventoryConfig,
    LifecyclePhase,
    ObservationKind,
    PriorityRequest,
    ProviderDiagnostics,
    QueryKind,
    ReadRequest,
    ReadResult,
    RefreshObservation,
    RefreshReceipt,
    RefreshRequest,
    SourceKind,
    VersionUnavailableError,
    WorkCounters,
)
from metabrowser.inventory_engine.coordinator import RECONCILING_HOLD_S, HostChange
from tests.inventory_harness import inventory_harness, selected_inventory_backend
from tests.perturbed_provider import (
    Perturbation,
    PerturbedBackend,
    PerturbedHandle,
    reads_asking_for,
)

_SETTLED = frozenset(
    {LifecyclePhase.READY, LifecyclePhase.WATCHING, LifecyclePhase.STOPPED, LifecyclePhase.FAILED}
)
# Long enough to see on a loaded runner, short enough to keep the module fast.
_DELAY_S = 0.2


class _Panic(BaseException):
    """A failure that is not an `Exception`, as a native panic can surface."""


def _wrapped(perturbation: Perturbation) -> PerturbedBackend:
    return PerturbedBackend(selected_inventory_backend(), perturbation)


async def _open_settled(
    backend: PerturbedBackend, root: Path, *, config: InventoryConfig | None = None
) -> PerturbedHandle:
    handle = await backend.open(root, config or InventoryConfig(watch_mode="off"))
    for _attempt in range(500):
        if (await handle.read(ReadRequest())).state.phase in _SETTLED:
            return handle
        await asyncio.sleep(0.005)
    await handle.close()
    raise AssertionError("the wrapped provider did not settle")


def _refresh(path: str) -> RefreshRequest:
    return RefreshRequest(
        observations=(RefreshObservation(path=path, kind=ObservationKind.CREATED),)
    )


async def _until(
    changes: AsyncIterator[ChangeBatch], done: Callable[[ChangeBatch], bool]
) -> list[ChangeBatch]:
    seen: list[ChangeBatch] = []
    async with asyncio.timeout(5):
        async for batch in changes:
            seen.append(batch)
            if done(batch):
                return seen
    raise AssertionError(f"the change stream ended first: {seen}")


def test_identity_and_sequences_translate_through_reads_and_receipts(tmp_path: Path) -> None:
    (tmp_path / "one.txt").write_text("one")

    async def run() -> None:
        backend = _wrapped(Perturbation(split_batches=True, provider_name="renamed"))
        handle = await _open_settled(backend, tmp_path)
        try:
            read = await handle.read(
                ReadRequest(queries=(DiagnosticsQuery(query_id="diagnostics"),))
            )
            diagnostics = read.projection("diagnostics")
            assert isinstance(diagnostics, DiagnosticsProjection)
            assert diagnostics.payload.provider == "renamed"
            assert read.version.sequence % 2 == 0
            assert read.cursor == read.version.cursor
            pinned = await handle.read(ReadRequest(at_version=read.version))
            assert pinned.version == read.version

            (tmp_path / "two.txt").write_text("two")
            receipt = await handle.refresh(_refresh("two.txt"))
            assert receipt.accepted_paths == ("two.txt",)
            assert receipt.version.sequence % 2 == 0
            assert receipt.version.sequence > read.version.sequence
            with pytest.raises(VersionUnavailableError):
                await handle.read(ReadRequest(at_version=read.version))
        finally:
            await handle.close()

    asyncio.run(run())


@pytest.mark.python_provider(
    "the split and replay arithmetic, which takes a batch for one version as the Python "
    "provider delivers it"
)
def test_split_delivers_state_before_data_and_resumes_past_the_half_seen(
    tmp_path: Path,
) -> None:
    async def run() -> tuple[int, list[ChangeBatch], list[ChangeBatch]]:
        backend = _wrapped(Perturbation(split_batches=True))
        handle = await _open_settled(backend, tmp_path)
        try:
            start = (await handle.read(ReadRequest())).cursor
            changes = handle.changes(after=start)
            (tmp_path / "new.txt").write_text("new")
            await handle.refresh(_refresh("new.txt"))
            first = await _until(changes, lambda batch: "new.txt" in batch.dirty_paths)
            await changes.aclose()
            state_only = first[-2]
            resumed = handle.changes(after=state_only.cursor)
            second = await _until(resumed, lambda batch: "new.txt" in batch.dirty_paths)
            await resumed.aclose()
            return start.sequence, first, second
        finally:
            await handle.close()

    start, first, second = asyncio.run(run())
    state_only, data = first[-2:]
    # Between the batch delivered before it, or the cursor the stream started from, and
    # its data half: a provider batch can cover several provider versions.
    before = first[-3].version.sequence if len(first) > 2 else start
    assert before < state_only.version.sequence < data.version.sequence
    assert state_only.state.freshness is Freshness.RECONCILING
    assert replace(state_only.state, freshness=data.state.freshness) == data.state
    assert (state_only.dirty_paths, state_only.dirty_queries) == ((), frozenset())
    assert not (state_only.reset or state_only.all_dirty)
    # Resumed from the state-only cursor, the stream starts past that half and delivers
    # the data again, however the provider replays it: `_until` saw new.txt dirty.
    assert all(batch.version.sequence > state_only.version.sequence for batch in second)
    assert second[-1].version.sequence <= data.version.sequence


_SESSION = "journal"
_SETTLED_STATE = IndexState(
    phase=LifecyclePhase.WATCHING,
    coverage=Coverage(complete=True),
    freshness=Freshness.FRESH,
    source=SourceKind.SCANNED,
)


def _journal_version(sequence: int) -> EngineVersion:
    return EngineVersion(
        session=_SESSION, sequence=sequence, scope_fingerprint="s", semantic_fingerprint="s"
    )


class _JournalHandle:
    """A provider whose every batch covers several of its versions, as fdu's can.

    *changed* names the paths each version changed, and *ends* the version each batch
    ends at. Resumed from a cursor between two ends, it replays only the versions after
    the cursor, as a provider that journals each version does, and then the stream ends.
    A read answers at the version it pins, which :attr:`pinned` records, or at version 0,
    and every read and batch reports *state*.
    """

    def __init__(
        self,
        changed: dict[int, tuple[str, ...]],
        ends: tuple[int, ...],
        *,
        state: IndexState = _SETTLED_STATE,
    ) -> None:
        self.changed = changed
        self.ends = ends
        self.state = state
        self.pinned: list[int] = []

    async def read(self, request: ReadRequest) -> ReadResult:
        sequence = 0 if request.at_version is None else request.at_version.sequence
        if request.at_version is not None:
            self.pinned.append(sequence)
        version = _journal_version(sequence)
        return ReadResult(
            version=version,
            cursor=version.cursor,
            state=self.state,
            projections=(),
            work=WorkCounters(),
        )

    def changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch]:
        return self._changes(0 if after is None else after.sequence)

    async def _changes(self, after: int) -> AsyncGenerator[ChangeBatch]:
        start = after
        for end in self.ends:
            if end <= after:
                start = end
                continue
            covered = range(start + 1, end + 1)
            start = end
            version = _journal_version(end)
            yield ChangeBatch(
                cursor=version.cursor,
                version=version,
                state=self.state,
                dirty_paths=tuple(path for each in covered for path in self.changed[each]),
            )

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        raise NotImplementedError

    async def prioritize(self, request: PriorityRequest) -> None:
        raise NotImplementedError

    async def close(self) -> None:
        return None


def test_split_halves_resume_and_pin_before_a_batch_that_covers_several_versions() -> None:
    """Resumed or pinned at a state-only half, the wrapped provider is read from before
    any version its data batch covers, so a resume loses none of the data and a pin
    reads none of it, though a provider batch spans versions the wrapper cannot see."""

    changed = {1: ("a.txt",), 2: ("b.txt",), 3: (), 4: ("c.txt",), 5: ("d.txt",)}
    ends = (3, 5)
    journal = _JournalHandle(changed, ends)
    perturbation = Perturbation(split_batches=True, sequence_stride=3)
    handle = PerturbedHandle(journal, perturbation, sequence_offset=100)

    async def collect(after: ChangeCursor) -> list[ChangeBatch]:
        return [batch async for batch in handle.changes(after=after)]

    async def run() -> None:
        start = (await handle.read(ReadRequest())).cursor
        delivered = await collect(start)
        sequences = [batch.version.sequence for batch in delivered]
        assert sequences == sorted(set(sequences)) and sequences[0] > start.sequence
        halves = [batch for batch in delivered if not batch.dirty_paths]
        assert len(halves) == len(ends) == len(delivered) - len(halves)
        for index, half in enumerate(halves):
            data = delivered[delivered.index(half) + 1]
            assert half.state.freshness is Freshness.RECONCILING and data.dirty_paths
            resumed = await collect(half.cursor)
            assert all(batch.version.sequence > half.version.sequence for batch in resumed)
            replayed = {path for batch in resumed for path in batch.dirty_paths}
            assert set(data.dirty_paths) <= replayed, (half, resumed)
            await handle.read(ReadRequest(at_version=half.version))
            before = 0 if index == 0 else ends[index - 1]
            first_covered = before + 1
            assert before <= journal.pinned[-1] < first_covered

    asyncio.run(run())


@pytest.mark.parametrize("phase", [LifecyclePhase.DISCOVERING, LifecyclePhase.WATCHING])
def test_discovery_all_dirty_widens_only_the_batches_committed_while_discovering(
    phase: LifecyclePhase,
) -> None:
    changed = {1: ("a.txt",), 2: ("b.txt",)}
    state = replace(_SETTLED_STATE, phase=phase)
    journal = _JournalHandle(changed, (1, 2), state=state)
    handle = PerturbedHandle(journal, Perturbation(discovery_all_dirty=True))

    async def run() -> list[ChangeBatch]:
        start = (await handle.read(ReadRequest())).cursor
        return [batch async for batch in handle.changes(after=start)]

    delivered = asyncio.run(run())
    assert len(delivered) == len(changed)
    if phase is LifecyclePhase.DISCOVERING:
        assert all(batch.all_dirty and not batch.dirty_paths for batch in delivered)
    else:
        assert [batch.dirty_paths for batch in delivered] == [changed[1], changed[2]]
        assert not any(batch.all_dirty for batch in delivered)


@pytest.mark.python_provider(
    "the split and replay arithmetic, which takes a batch for one version as the Python "
    "provider delivers it"
)
def test_replay_capacity_turns_an_older_resume_into_a_reset(tmp_path: Path) -> None:
    async def run() -> ChangeBatch:
        backend = _wrapped(Perturbation(replay_capacity=1))
        handle = await _open_settled(backend, tmp_path)
        try:
            start = (await handle.read(ReadRequest())).cursor
            for name in ("a.txt", "b.txt"):
                (tmp_path / name).write_text(name)
                await handle.refresh(_refresh(name))
            changes = handle.changes(after=start)
            first = (await _until(changes, lambda _batch: True))[0]
            await changes.aclose()
            return first
        finally:
            await handle.close()

    assert asyncio.run(run()).reset


def test_delivery_delay_holds_each_batch(tmp_path: Path) -> None:
    async def run() -> float:
        backend = _wrapped(Perturbation(delivery_delay_s=_DELAY_S))
        handle = await _open_settled(backend, tmp_path)
        try:
            changes = handle.changes(after=(await handle.read(ReadRequest())).cursor)
            (tmp_path / "late.txt").write_text("late")
            refreshed = time.monotonic()
            await handle.refresh(_refresh("late.txt"))
            await _until(changes, lambda batch: "late.txt" in batch.dirty_paths)
            await changes.aclose()
            return time.monotonic() - refreshed
        finally:
            await handle.close()

    assert asyncio.run(run()) >= _DELAY_S


@pytest.mark.parametrize(
    "error", [RuntimeError("injected"), _Panic("injected")], ids=lambda error: type(error).__name__
)
def test_faults_raise_from_the_next_read_and_from_a_waiting_change_iterator(
    tmp_path: Path, error: BaseException
) -> None:
    async def run() -> None:
        handle = await _open_settled(_wrapped(Perturbation()), tmp_path)
        try:
            handle.fail_next_read(error)
            with pytest.raises(type(error), match="injected"):
                await handle.read(ReadRequest())
            await handle.read(ReadRequest())

            changes = handle.changes(after=(await handle.read(ReadRequest())).cursor)
            waiting = asyncio.ensure_future(anext(changes))
            await asyncio.sleep(0.05)
            assert not waiting.done()
            handle.fail_changes(error)
            with pytest.raises(type(error), match="injected"):
                await waiting
            # The iterator it raised from has ended, so another may start and wait.
            again = handle.changes(after=None)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(anext(again), 0.05)
            await again.aclose()
        finally:
            await handle.close()

    asyncio.run(run())


def test_unavailable_reads_raise_on_every_attempt_and_others_answer(tmp_path: Path) -> None:
    (tmp_path / "one.txt").write_text("one")
    directory = DirectoryQuery(query_id="directory", path="", max_depth=1, max_rows=8)
    entry = EntryQuery(query_id="entry", path="one.txt")

    async def run() -> None:
        backend = _wrapped(
            Perturbation(unavailable=reads_asking_for(QueryKind.DIRECTORY, pinned_only=True))
        )
        handle = await _open_settled(backend, tmp_path)
        try:
            unpinned = await handle.read(ReadRequest(queries=(directory,)))
            for _attempt in range(3):
                with pytest.raises(VersionUnavailableError, match="perturbed"):
                    await handle.read(
                        ReadRequest(queries=(directory,), at_version=unpinned.version)
                    )
            pinned_entry = await handle.read(
                ReadRequest(queries=(entry,), at_version=unpinned.version)
            )
            assert pinned_entry.version == unpinned.version
        finally:
            await handle.close()

    asyncio.run(run())
    with pytest.raises(ValueError, match="at least one query kind"):
        reads_asking_for()


def test_strided_sequences_start_apart_on_each_handle_and_translate_back(
    tmp_path: Path,
) -> None:
    """Sequences step by the stride from each handle's own offset, and a pin, a receipt,
    and a resume cursor all translate through it."""

    async def run() -> None:
        backend = _wrapped(Perturbation(sequence_stride=3, sequence_offset=1_000))
        first = await _open_settled(backend, tmp_path)
        second = await _open_settled(backend, tmp_path)
        try:
            start = (await first.read(ReadRequest())).version
            other = (await second.read(ReadRequest())).version
            assert (start.sequence - 1_000) % 3 == 0 and start.sequence >= 1_000
            assert (other.sequence - 2_000) % 3 == 0 and other.sequence >= 2_000
            assert (await first.read(ReadRequest(at_version=start))).version == start
            changes = first.changes(after=start.cursor)
            (tmp_path / "new.txt").write_text("new")
            receipt = await first.refresh(_refresh("new.txt"))
            assert (receipt.version.sequence - start.sequence) % 3 == 0
            assert receipt.version.sequence > start.sequence
            seen = await _until(changes, lambda batch: "new.txt" in batch.dirty_paths)
            await changes.aclose()
            assert all((batch.cursor.sequence - 1_000) % 3 == 0 for batch in seen)
        finally:
            await first.close()
            await second.close()

    asyncio.run(run())


def test_coalescing_delivers_the_batches_of_its_window_as_one(tmp_path: Path) -> None:
    """Two refreshes inside one window reach the stream as one batch naming both, at the
    later one's version."""

    async def run() -> tuple[list[ChangeBatch], int]:
        backend = _wrapped(Perturbation(coalesce_s=_DELAY_S))
        handle = await _open_settled(backend, tmp_path)
        try:
            changes = handle.changes(after=(await handle.read(ReadRequest())).cursor)
            waiting = asyncio.ensure_future(
                _until(changes, lambda batch: "b.txt" in batch.dirty_paths)
            )
            for name in ("a.txt", "b.txt"):
                (tmp_path / name).write_text(name)
                receipt = await handle.refresh(_refresh(name))
            seen = await waiting
            await changes.aclose()
            return seen, receipt.version.sequence
        finally:
            await handle.close()

    seen, last = asyncio.run(run())
    assert "a.txt" in seen[-1].dirty_paths
    assert seen[-1].version.sequence == last


def test_a_dirty_path_bound_makes_a_broader_batch_all_dirty(tmp_path: Path) -> None:
    async def run() -> ChangeBatch:
        backend = _wrapped(Perturbation(max_dirty_paths=1))
        handle = await _open_settled(backend, tmp_path)
        try:
            changes = handle.changes(after=(await handle.read(ReadRequest())).cursor)
            (tmp_path / "new.txt").write_text("new")
            await handle.refresh(_refresh("new.txt"))
            batch = (await _until(changes, lambda batch: batch.all_dirty))[-1]
            await changes.aclose()
            return batch
        finally:
            await handle.close()

    batch = asyncio.run(run())
    assert (batch.dirty_paths, batch.non_file_paths) == ((), ())


def test_short_pages_continue_once_at_their_version_and_assemble_the_answer(
    tmp_path: Path,
) -> None:
    """A page cut at the bound continues with a continuation of the wrapper's own, which
    serves the rest at that version once; together the pages are the unwrapped answer."""

    for index in range(5):
        (tmp_path / f"f{index}.txt").write_text(str(index))
    listing = DirectoryQuery(query_id="listing", path="", max_depth=1, max_rows=100)

    async def run() -> tuple[list[tuple[str, ...]], tuple[str, ...]]:
        inner = selected_inventory_backend()
        handle = await _open_settled(
            PerturbedBackend(inner, Perturbation(max_page_rows=2)), tmp_path
        )
        whole = await _open_settled(
            PerturbedBackend(selected_inventory_backend(), Perturbation()), tmp_path
        )
        try:
            unwrapped = _directory_page(await whole.read(ReadRequest(queries=(listing,))))
            first = await handle.read(ReadRequest(queries=(listing,)))
            pages = [_directory_page(first)]
            while (after := pages[-1].next_page) is not None:
                query = replace(listing, after=after)
                page = await handle.read(ReadRequest(queries=(query,), at_version=first.version))
                pages.append(_directory_page(page))
                with pytest.raises(VersionUnavailableError):
                    await handle.read(ReadRequest(queries=(query,), at_version=first.version))
            return (
                [tuple(entry.path for entry in page.entries) for page in pages],
                tuple(entry.path for entry in unwrapped.entries),
            )
        finally:
            await handle.close()
            await whole.close()

    pages, unwrapped = asyncio.run(run())
    assert all(len(page) <= 2 for page in pages) and len(pages) == 3
    assert tuple(path for page in pages for path in page) == unwrapped


def _directory_page(result: ReadResult) -> DirectoryProjection:
    (projection,) = result.projections
    assert isinstance(projection, DirectoryProjection)
    return projection


def test_a_renamed_provider_renames_its_observer_words_and_keeps_the_typed_ones(
    tmp_path: Path,
) -> None:
    async def run() -> tuple[ProviderDiagnostics, ProviderDiagnostics]:
        handles = [
            await _open_settled(_wrapped(perturbation), tmp_path)
            for perturbation in (Perturbation(), Perturbation(provider_name="renamed"))
        ]
        try:
            payloads = []
            for handle in handles:
                read = await handle.read(
                    ReadRequest(queries=(DiagnosticsQuery(query_id="diagnostics"),))
                )
                diagnostics = read.projection("diagnostics")
                assert isinstance(diagnostics, DiagnosticsProjection)
                payloads.append(diagnostics.payload)
            return payloads[0], payloads[1]
        finally:
            for handle in handles:
                await handle.close()

    plain, renamed = asyncio.run(run())
    assert renamed.provider == "renamed"
    assert renamed.watch_reason != plain.watch_reason
    assert (renamed.watch_state, renamed.watch_mode) == (plain.watch_state, plain.watch_mode)


def _wrap(perturbation: Perturbation) -> Callable[..., PerturbedBackend]:
    return lambda inner: PerturbedBackend(inner, perturbation)


async def _host_changes_after_refresh(
    harness_changes: AsyncIterator[HostChange],
    refresh: Callable[[], Awaitable[object]],
    path: str,
) -> list[HostChange]:
    await refresh()
    seen: list[HostChange] = []
    async with asyncio.timeout(5):
        async for change in harness_changes:
            seen.append(change)
            if path in change.dirty_paths:
                return seen
    raise AssertionError(f"the host stream ended first: {seen}")


async def _split_refresh_host_changes(tmp_path: Path, delay_s: float) -> list[HostChange]:
    config = InventoryConfig(watch_mode="off")
    wrap = _wrap(
        Perturbation(split_batches=True, provider_name="renamed", delivery_delay_s=delay_s)
    )
    async with inventory_harness(tmp_path, config=config, wrap=wrap) as harness:
        coordinator = harness.runtime.coordinator
        read = await coordinator.read(
            ReadRequest(queries=(DiagnosticsQuery(query_id="diagnostics"),))
        )
        diagnostics = read.result.projection("diagnostics")
        assert isinstance(diagnostics, DiagnosticsProjection)
        assert diagnostics.payload.provider == "renamed"
        cursor, _version, _state = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)
        (tmp_path / "new.txt").write_text("new")
        seen = await _host_changes_after_refresh(
            changes, lambda: coordinator.refresh(_refresh("new.txt")), "new.txt"
        )
        await changes.aclose()
        return seen


def test_a_split_refresh_reaches_the_host_as_one_change(tmp_path: Path) -> None:
    """A refresh committed as a state-only version then its data is one host change (D8).

    The halves arrive apart, as fdu's commits did, but within the coordinator's hold,
    so the `reconciling` state-only half waits for the data and publishes with it. How
    many batches the wrapped provider commits one refresh in is its own, so the host
    changes up to the refresh's data are read together: none of them is a state-only
    half published alone, and the one carrying the data is not `reconciling`.
    """

    seen = asyncio.run(_split_refresh_host_changes(tmp_path, RECONCILING_HOLD_S / 5))
    assert not [
        change
        for change in seen
        if not change.facts_changed and change.state.freshness is Freshness.RECONCILING
    ], seen
    data = seen[-1]
    assert data.facts_changed
    assert data.state.freshness is not Freshness.RECONCILING


def test_split_halves_further_apart_than_the_hold_publish_separately(tmp_path: Path) -> None:
    """The hold is bounded: halves that arrive after it expires are separate host changes,
    so a state-only `reconciling` change publishes before the data, at a version of its
    own below the data's, however far apart the wrapped provider's sequences run."""

    seen = asyncio.run(_split_refresh_host_changes(tmp_path, RECONCILING_HOLD_S * 2))
    *before, data = seen
    assert data.facts_changed
    assert [
        change
        for change in before
        if not change.facts_changed
        and change.state.freshness is Freshness.RECONCILING
        and change.version.engine.sequence < data.version.engine.sequence
    ], seen


def test_a_refresh_returns_after_the_host_publishes_its_receipt_version(
    tmp_path: Path,
) -> None:
    """A read after a refresh sees at least the receipt's version, however late the relay.

    The wrapper's delivery delay makes the change relay trail the refresh, as fdu's
    commit poll did, so the coordinator has to wait for the relay (R27). The refresh's
    change is then already in host history, so a subscriber from before the refresh
    replays it at once.
    """

    config = InventoryConfig(watch_mode="off")

    async def run() -> tuple[int, int, HostChange]:
        wrap = _wrap(Perturbation(delivery_delay_s=_DELAY_S))
        async with inventory_harness(tmp_path, config=config, wrap=wrap) as harness:
            coordinator = harness.runtime.coordinator
            before, _version, _state = await coordinator.checkpoint()
            (tmp_path / "new.txt").write_text("new")
            receipt = await coordinator.refresh(_refresh("new.txt"))
            _cursor, version, _state = await coordinator.checkpoint()
            changes = coordinator.changes(after=before)
            replayed = await asyncio.wait_for(anext(changes), _DELAY_S / 4)
            await changes.aclose()
            return version.engine.sequence, receipt.version.sequence, replayed

    checkpoint, receipt, replayed = asyncio.run(run())
    assert checkpoint >= receipt
    assert "new.txt" in replayed.dirty_paths
