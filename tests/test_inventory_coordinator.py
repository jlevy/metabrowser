"""Contract tests for the application-owned inventory coordinator."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import AsyncIterator
from pathlib import Path
from typing import cast

import pytest

from metabrowser.file_type_registry import load_file_type_registry_from_text
from metabrowser.inventory_engine import coordinator as coordinator_module
from metabrowser.inventory_engine.contract import (
    BoundaryMetrics,
    CatalogProjection,
    CatalogQuery,
    CatalogRecord,
    ChangeBatch,
    ChangeCursor,
    CountKind,
    CountResult,
    Coverage,
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    EntryPresence,
    EntryProjection,
    EntryQuery,
    FilteredTreeProjection,
    Freshness,
    GroupedTreeQuery,
    IndexState,
    InventoryBackend,
    InventoryClosedError,
    InventoryConfig,
    InventoryEntry,
    InventoryHandle,
    LifecyclePhase,
    PriorityRequest,
    ProviderDiagnostics,
    QueryKind,
    ReadRequest,
    ReadResult,
    RefreshObservation,
    RefreshReceipt,
    RefreshRequest,
    SourceKind,
    TreeGroupFilter,
    WatchMode,
    WatchState,
    WorkCounters,
)
from metabrowser.inventory_engine.coordinator import (
    CoordinatedRead,
    HostChange,
    HostCursor,
    InventoryConsistencyError,
    InventoryCoordinator,
    InventoryPublicationError,
    InventoryReadSession,
)
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.overlay import InventoryDecoration
from metabrowser.inventory_engine.providers.python_inventory import PythonInventoryBackend
from metabrowser.inventory_engine.selection import InventoryProvider, UnknownInventoryProviderError
from metabrowser.inventory_engine.tree_page_assembly import (
    assemble_grouped_tree,
    assemble_tree_pages,
)
from tests.inventory_harness import inventory_harness, next_registry_revision


def _state(freshness: Freshness = Freshness.FRESH) -> IndexState:
    return IndexState(
        phase=LifecyclePhase.WATCHING,
        coverage=Coverage(complete=True),
        freshness=freshness,
        source=SourceKind.SCANNED,
    )


class _FakeHandle:
    def __init__(self, *, root: Path, config: InventoryConfig, events: list[str]) -> None:
        self.root = root
        self.config = config
        self.events = events
        self.session = f"engine-{root.name}"
        self.sequence = 0
        self.entries: dict[str, InventoryEntry] = {}
        self.history: list[ChangeBatch] = []
        self.subscribers: set[asyncio.Queue[ChangeBatch | None]] = set()
        self.changes_started = asyncio.Event()
        self.closed = False
        self.close_count = 0
        self.refreshes: list[RefreshRequest] = []
        self.refresh_receipt: RefreshReceipt | None = None
        self.priorities: list[PriorityRequest] = []
        self.read_gate: asyncio.Event | None = None
        self.read_error: Exception | None = None
        self.read_started = asyncio.Event()
        self.concurrent_reads_started = asyncio.Event()
        self.active_reads = 0
        self.max_active_reads = 0

    def version(self) -> EngineVersion:
        return EngineVersion(
            session=self.session,
            sequence=self.sequence,
            scope_fingerprint=f"scope-{self.root.name}",
            semantic_fingerprint=load_file_type_registry_from_text(
                self.config.registry_document
            ).fingerprint,
        )

    def cursor(self) -> ChangeCursor:
        return ChangeCursor(session=self.session, sequence=self.sequence)

    async def read(self, request: ReadRequest) -> ReadResult:
        should_gate = self.read_gate is not None and any(
            not isinstance(query, DiagnosticsQuery) for query in request.queries
        )
        if should_gate:
            self.active_reads += 1
            self.read_started.set()
            self.max_active_reads = max(self.max_active_reads, self.active_reads)
            if self.active_reads >= 2:
                self.concurrent_reads_started.set()
        try:
            if should_gate:
                await cast(asyncio.Event, self.read_gate).wait()
            if self.read_error is not None:
                raise self.read_error
            projections = []
            for query in request.queries:
                if isinstance(query, DiagnosticsQuery):
                    projections.append(
                        DiagnosticsProjection(
                            query_id=query.query_id,
                            payload=ProviderDiagnostics(
                                provider="fake",
                                contract="inventory-provider-v1",
                                files_indexed=0,
                                directories_indexed=0,
                                watch_mode=WatchMode.NONE,
                                watch_state=WatchState.OFF,
                                watch_reason="disabled",
                                read_requests=0,
                                cumulative_work=WorkCounters(),
                                cumulative_metrics=BoundaryMetrics(),
                            ),
                        )
                    )
                elif isinstance(query, EntryQuery):
                    entry = self.entries.get(query.path)
                    projections.append(
                        EntryProjection(
                            query_id=query.query_id,
                            presence=(
                                EntryPresence.PRESENT if entry is not None else EntryPresence.ABSENT
                            ),
                            entry=entry,
                        )
                    )
                elif isinstance(query, DirectoryQuery):
                    projections.append(
                        DirectoryProjection(
                            query_id=query.query_id,
                            entries=tuple(self.entries.values()),
                        )
                    )
                elif isinstance(query, CatalogQuery):
                    records = tuple(
                        CatalogRecord(
                            path=entry.path,
                            logical_extension=entry.logical_extension,
                            size=entry.size,
                            mtime_ns=entry.mtime_ns,
                        )
                        for entry in self.entries.values()
                        if entry.type.value == "file"
                    )
                    projections.append(
                        CatalogProjection(
                            query_id=query.query_id,
                            records=records,
                            total_matches=CountResult(CountKind.EXACT, len(records)),
                        )
                    )
                else:
                    raise AssertionError(f"unsupported fake query: {query!r}")
            return ReadResult(
                version=self.version(),
                cursor=self.cursor(),
                state=_state(),
                projections=tuple(projections),
                work=WorkCounters(rows_returned=len(projections)),
            )
        finally:
            if should_gate:
                self.active_reads -= 1

    def changes(self, *, after: ChangeCursor | None) -> AsyncIterator[ChangeBatch]:
        return self._changes(after=after)

    async def _changes(self, *, after: ChangeCursor | None) -> AsyncIterator[ChangeBatch]:
        queue: asyncio.Queue[ChangeBatch | None] = asyncio.Queue()
        self.subscribers.add(queue)
        self.changes_started.set()
        try:
            sequence = after.sequence if after is not None and after.session == self.session else -1
            for batch in self.history:
                if batch.cursor.sequence > sequence:
                    yield batch
            while True:
                batch = await queue.get()
                if batch is None:
                    return
                yield batch
        finally:
            self.subscribers.discard(queue)

    def emit(
        self,
        *,
        dirty_paths: tuple[str, ...] = (),
        non_file_paths: tuple[str, ...] = (),
        dirty_queries: frozenset[QueryKind] = frozenset(),
        reset: bool = False,
        work: WorkCounters = WorkCounters(),
        freshness: Freshness = Freshness.FRESH,
    ) -> ChangeBatch:
        self.sequence += 1
        batch = ChangeBatch(
            cursor=self.cursor(),
            version=self.version(),
            state=_state(freshness),
            dirty_paths=() if reset else dirty_paths,
            non_file_paths=() if reset else non_file_paths,
            dirty_queries=frozenset() if reset else dirty_queries,
            reset=reset,
            work=work,
        )
        self.history.append(batch)
        for queue in tuple(self.subscribers):
            queue.put_nowait(batch)
        return batch

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        self.refreshes.append(request)
        return self.refresh_receipt or RefreshReceipt(
            version=self.version(),
            accepted_paths=request.paths,
        )

    async def prioritize(self, request: PriorityRequest) -> None:
        self.priorities.append(request)

    async def close(self) -> None:
        self.close_count += 1
        if self.closed:
            return
        self.closed = True
        self.events.append(f"close:{self.root.name}")
        for queue in tuple(self.subscribers):
            queue.put_nowait(None)


class _FakeBackend:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.handles: list[_FakeHandle] = []

    async def open(self, root: Path, config: InventoryConfig) -> InventoryHandle:
        self.events.append(f"open:{root.name}")
        handle = _FakeHandle(root=root, config=config, events=self.events)
        self.handles.append(handle)
        return handle


def _coordinator(
    backend: _FakeBackend,
    *,
    queue_size: int = 8,
) -> InventoryCoordinator:
    return InventoryCoordinator(
        backend=cast(InventoryBackend, backend),
        config=InventoryConfig(change_queue_size=queue_size),
    )


def test_factory_is_sealed_to_the_real_python_provider() -> None:
    backend = create_inventory_backend(InventoryProvider.PYTHON)
    assert isinstance(backend, PythonInventoryBackend)
    assert isinstance(backend, InventoryBackend)
    assert isinstance(create_inventory_backend(" PYTHON "), PythonInventoryBackend)
    with pytest.raises(UnknownInventoryProviderError, match="'fdu' is not an inventory provider"):
        create_inventory_backend("fdu")

    source = inspect.getsource(__import__("metabrowser.inventory_engine.factory", fromlist=["*"]))
    assert "FduInventory" not in source


def test_tree_page_assembly_enforces_page_and_row_bounds(tmp_path: Path) -> None:
    for index in range(7):
        (tmp_path / f"directory-{index}").mkdir()

    async def run() -> None:
        async with inventory_harness(
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        ) as harness:
            query = DirectoryQuery(query_id="tree", max_depth=2, max_rows=2)
            with pytest.raises(InventoryConsistencyError, match="page bound"):
                await assemble_tree_pages(
                    harness.runtime.coordinator,
                    page_query=query,
                    max_pages=2,
                )
            with pytest.raises(InventoryConsistencyError, match="row bound"):
                await assemble_tree_pages(
                    harness.runtime.coordinator,
                    page_query=query,
                    max_assembled_rows=3,
                )

    asyncio.run(run())


def test_grouped_tree_assembly_enforces_page_and_row_bounds_page_by_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The grouped assembly stops at its row bound on the page that crosses it, as the
    ungrouped one does, not after reading the rest of that group's pages; and with room,
    each group's pages assemble into its whole filtered tree."""

    for index in range(20):
        (tmp_path / f"note-{index:02}.md").write_text("x")
    (tmp_path / "app.py").write_text("x")
    groups = (
        TreeGroupFilter(key="docs", type_group="docs"),
        TreeGroupFilter(key="code", type_group="code"),
    )
    query = GroupedTreeQuery(query_id="grouped", groups=groups, max_depth=2, max_rows=2)
    reads: list[ReadRequest] = []
    original_read = InventoryReadSession.read

    async def counting_read(
        self: InventoryReadSession, request: ReadRequest, **kwargs: bool
    ) -> CoordinatedRead:
        reads.append(request)
        return await original_read(self, request, **kwargs)

    monkeypatch.setattr(InventoryReadSession, "read", counting_read)

    async def run() -> None:
        async with inventory_harness(
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        ) as harness:
            coordinator = harness.runtime.coordinator
            with pytest.raises(InventoryConsistencyError, match="page bound"):
                await assemble_grouped_tree(coordinator, query=query, max_pages=2)
            assert len(reads) == 2
            reads.clear()
            with pytest.raises(InventoryConsistencyError, match="row bound"):
                await assemble_grouped_tree(coordinator, query=query, max_assembled_rows=3)
            # The first read, and the one page that crosses three rows.
            assert len(reads) == 2
            reads.clear()
            assembly = await assemble_grouped_tree(coordinator, query=query)
            assert [group.key for group in assembly.groups] == ["docs", "code"]
            for group, assembled in zip(groups, assembly.groups, strict=True):
                alone = await assemble_tree_pages(coordinator, page_query=query.group_query(group))
                assert isinstance(alone.projection, FilteredTreeProjection)
                assert assembled.entries == alone.projection.entries
                assert assembled.next_page is None
            assert len(assembly.groups[0].entries) == 20

    asyncio.run(run())


def test_coordinator_opens_one_handle_and_closes_before_root_replacement(
    tmp_path: Path,
) -> None:
    async def _run() -> tuple[_FakeBackend, InventoryCoordinator]:
        first = tmp_path / "first"
        second = tmp_path / "second"
        first.mkdir()
        second.mkdir()
        backend = _FakeBackend()
        coordinator = _coordinator(backend)

        await coordinator.open(first)
        await coordinator.open(first)
        assert len(backend.handles) == 1
        await coordinator.replace_root(second)
        assert backend.events == ["open:first", "close:first", "open:second"]
        assert backend.handles[0].close_count == 1

        await coordinator.close()
        await coordinator.close()
        return backend, coordinator

    backend, coordinator = asyncio.run(_run())
    assert backend.events == ["open:first", "close:first", "open:second", "close:second"]
    assert backend.handles[1].close_count == 1
    with pytest.raises(InventoryClosedError):
        asyncio.run(coordinator.read(ReadRequest(queries=(DiagnosticsQuery(query_id="state"),))))


def test_reads_run_concurrently_and_root_replacement_waits_for_them(tmp_path: Path) -> None:
    async def _run() -> None:
        first = tmp_path / "first"
        second = tmp_path / "second"
        first.mkdir()
        second.mkdir()
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(first)
        handle = backend.handles[0]
        handle.read_gate = asyncio.Event()
        request = ReadRequest(queries=(DirectoryQuery(query_id="tree"),))

        first_read = asyncio.create_task(coordinator.read(request))
        second_read = asyncio.create_task(coordinator.read(request))
        await asyncio.wait_for(handle.concurrent_reads_started.wait(), timeout=1)
        replacement = asyncio.create_task(coordinator.replace_root(second))
        await asyncio.sleep(0)
        assert handle.max_active_reads == 2
        assert backend.events == ["open:first"]

        handle.read_gate.set()
        await asyncio.gather(first_read, second_read)
        await replacement
        assert backend.events == ["open:first", "close:first", "open:second"]
        await coordinator.close()

    asyncio.run(_run())


def test_cancelled_read_drains_before_root_replacement_closes_handle(tmp_path: Path) -> None:
    async def _run() -> None:
        first = tmp_path / "first"
        second = tmp_path / "second"
        first.mkdir()
        second.mkdir()
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(first)
        handle = backend.handles[0]
        handle.read_gate = asyncio.Event()

        read = asyncio.create_task(
            coordinator.read(ReadRequest(queries=(DirectoryQuery(query_id="tree"),)))
        )
        await asyncio.wait_for(handle.read_started.wait(), timeout=1)
        read.cancel()
        replacement = asyncio.create_task(coordinator.replace_root(second))
        await asyncio.sleep(0)

        assert not read.done()
        assert not replacement.done()
        assert backend.events == ["open:first"]

        handle.read_gate.set()
        with pytest.raises(asyncio.CancelledError):
            await read
        await replacement
        assert backend.events == ["open:first", "close:first", "open:second"]
        await coordinator.close()

    asyncio.run(_run())


@pytest.mark.parametrize("cancel_first", [False, True])
def test_every_close_joins_shutdown_even_if_the_first_caller_is_cancelled(
    tmp_path: Path, cancel_first: bool
) -> None:
    async def run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        handle.read_gate = asyncio.Event()
        read = asyncio.create_task(
            coordinator.read(ReadRequest(queries=(DirectoryQuery(query_id="tree"),)))
        )
        await asyncio.wait_for(handle.read_started.wait(), timeout=1)
        first = asyncio.create_task(coordinator.close())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        if cancel_first:
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        second = asyncio.create_task(coordinator.close())
        finished: list[str] = []
        read.add_done_callback(lambda _task: finished.append("read"))
        second.add_done_callback(lambda _task: finished.append("close"))
        try:
            # Loop turns, not a pause: the fake provider does no I/O, so a close that
            # did not wait for the read would have returned within these.
            for _ in range(20):
                await asyncio.sleep(0)
            assert finished == [], "close returned while a provider read was still running"
            assert not handle.closed
        finally:
            handle.read_gate.set()
            await read
            await asyncio.gather(first, second, return_exceptions=True)
        assert finished == ["read", "close"]
        assert handle.closed
        assert handle.close_count == 1
        with pytest.raises(InventoryClosedError):
            await coordinator.read(ReadRequest())

    asyncio.run(run())


def test_cancelled_read_logs_a_provider_failure_discovered_while_draining(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        handle.read_gate = asyncio.Event()
        handle.read_error = RuntimeError("late provider failure")

        read = asyncio.create_task(
            coordinator.read(ReadRequest(queries=(DirectoryQuery(query_id="tree"),)))
        )
        await asyncio.wait_for(handle.read_started.wait(), timeout=1)
        read.cancel()
        handle.read_gate.set()
        with pytest.raises(asyncio.CancelledError):
            await read
        await coordinator.close()

    with caplog.at_level("DEBUG", logger="metabrowser.inventory_engine.coordinator"):
        asyncio.run(_run())
    assert "cancelled caller drained it" in caplog.text
    assert "late provider failure" in caplog.text


def test_coherent_read_joins_only_returned_overlay_entries_without_changing_facts(
    tmp_path: Path,
) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        handle.entries["logs/a.jsonl"] = InventoryEntry.for_observed_file(
            path="logs/a.jsonl",
            parent="logs",
            name="a.jsonl",
            size=41,
            mtime_ns=9,
        )
        handle.entries["logs/b.jsonl"] = InventoryEntry.for_observed_file(
            path="logs/b.jsonl",
            parent="logs",
            name="b.jsonl",
            size=7,
            mtime_ns=10,
        )
        engine_before = handle.version()
        overlay_version = await coordinator.replace_decorations(
            {
                "logs/a.jsonl": InventoryDecoration(
                    active=True,
                    views=("source",),
                    labels=(("pid_alive", "1"),),
                ),
                "logs/b.jsonl": InventoryDecoration(active=True),
            }
        )
        read = await coordinator.read(
            ReadRequest(queries=(EntryQuery(query_id="a", path="logs/a.jsonl"),))
        )

        assert read.result.version == engine_before
        assert overlay_version.engine == engine_before
        assert read.version.overlay_revision == overlay_version.overlay_revision
        assert tuple(read.entries) == ("logs/a.jsonl",)
        returned = read.entries["logs/a.jsonl"]
        assert returned.facts.size == 41
        assert returned.decoration.active is True
        assert returned.decoration.labels == (("pid_alive", "1"),)
        assert handle.sequence == 0

        before_cursor, before_version, _state_value = await coordinator.checkpoint()
        no_op_version = await coordinator.replace_decoration("logs/a.jsonl", returned.decoration)
        after_cursor, after_version, _state_value = await coordinator.checkpoint()
        assert no_op_version == before_version == after_version
        assert after_cursor == before_cursor
        await coordinator.close()

    asyncio.run(_run())


def test_catalog_decorations_are_joined_only_when_requested(tmp_path: Path) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        path = "logs/a.jsonl"
        handle.entries[path] = InventoryEntry.for_observed_file(
            path=path,
            parent="logs",
            name="a.jsonl",
            size=41,
            mtime_ns=9,
        )
        await coordinator.replace_decoration(path, InventoryDecoration(active=True))
        request = ReadRequest(queries=(CatalogQuery(query_id="catalog", max_rows=10),))

        bulk = await coordinator.read(request)
        activity = await coordinator.read(request, include_catalog_decorations=True)

        assert bulk.decorations == {}
        assert activity.decorations[path].active
        await coordinator.close()

    asyncio.run(_run())


def test_provider_changes_are_coalesced_and_reset_dominates(tmp_path: Path) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        cursor, _version, _state_value = await coordinator.checkpoint()
        observed = []
        coordinator.add_invalidation_listener(observed.append)
        changes = coordinator.changes(after=cursor)

        first_change = asyncio.ensure_future(anext(changes))
        await asyncio.sleep(0)
        handle.emit(
            dirty_paths=("a",),
            dirty_queries=frozenset({QueryKind.ENTRY}),
            work=WorkCounters(entries_visited=1, observations=1),
        )
        handle.emit(
            dirty_paths=("b",),
            non_file_paths=("b",),
            dirty_queries=frozenset({QueryKind.DIRECTORY}),
            work=WorkCounters(entries_visited=2, observations=2),
        )
        handle.emit(
            dirty_paths=("a", "c"),
            work=WorkCounters(entries_visited=3, observations=3),
        )
        merged = await asyncio.wait_for(first_change, timeout=1)
        assert merged.dirty_paths == ("a", "b", "c")
        assert merged.non_file_paths == ("b",)
        assert merged.facts_changed is True
        assert merged.dirty_queries == frozenset({QueryKind.ENTRY, QueryKind.DIRECTORY})
        assert merged.version.engine.sequence == 3
        assert merged.work.entries_visited == 6
        assert merged.work.observations == 6
        assert observed[-1] == merged

        second_change = asyncio.ensure_future(anext(changes))
        await asyncio.sleep(0)
        handle.emit(dirty_paths=("d",), work=WorkCounters(stale=4))
        handle.emit(dirty_paths=("e",), work=WorkCounters())
        merged_second = await asyncio.wait_for(second_change, timeout=1)
        assert merged_second.work.stale == 4

        reset_change = asyncio.ensure_future(anext(changes))
        handle.emit(dirty_paths=("before-reset",))
        handle.emit(reset=True)
        reset = await asyncio.wait_for(reset_change, timeout=1)
        assert reset.reset is True
        assert reset.dirty_paths == ()
        assert reset.non_file_paths == ()
        assert reset.dirty_queries == frozenset()
        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_host_resume_overflow_and_history_expiry_return_reset(tmp_path: Path) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend, queue_size=1)
        await coordinator.open(tmp_path)
        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)

        first_task = asyncio.ensure_future(anext(changes))
        await asyncio.sleep(0)
        await coordinator.replace_decoration("a", InventoryDecoration(active=True))
        first = await asyncio.wait_for(first_task, timeout=1)
        assert first.reset is False
        assert first.facts_changed is False

        await coordinator.replace_decoration("b", InventoryDecoration(active=True))
        await coordinator.replace_decoration("c", InventoryDecoration(active=True))
        overflow = await asyncio.wait_for(anext(changes), timeout=1)
        assert overflow.reset is True

        wrong_session = coordinator.changes(after=HostCursor(session="old-root", sequence=99))
        wrong_reset = await asyncio.wait_for(anext(wrong_session), timeout=1)
        assert wrong_reset.reset is True
        await wrong_session.aclose()

        expired = coordinator.changes(after=cursor)
        expired_reset = await asyncio.wait_for(anext(expired), timeout=1)
        assert expired_reset.reset is True
        await expired.aclose()
        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_old_root_changes_cannot_publish_and_close_ends_subscriptions(
    tmp_path: Path,
) -> None:
    async def _run() -> None:
        first = tmp_path / "first"
        second = tmp_path / "second"
        first.mkdir()
        second.mkdir()
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(first)
        old_handle = backend.handles[0]
        observed = []
        coordinator.add_invalidation_listener(observed.append)

        await coordinator.replace_root(second)
        assert len(observed) == 1
        assert observed[0].reset is True
        old_handle.emit(dirty_paths=("must-not-leak",))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert len(observed) == 1

        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)
        pending = asyncio.ensure_future(anext(changes))
        await asyncio.sleep(0)
        await coordinator.close()
        with pytest.raises(StopAsyncIteration):
            await pending

    asyncio.run(_run())


async def _assert_reopened(
    coordinator: InventoryCoordinator,
    backend: _FakeBackend,
    cursor: HostCursor,
    reset: HostChange,
) -> None:
    """The supervisor replaced the failed handle and published a reset in a new session."""

    assert reset.reset is True
    assert reset.cursor.session != cursor.session
    assert len(backend.handles) == 2
    assert backend.handles[0].closed
    read = await coordinator.read(ReadRequest())
    assert read.version.engine.session == backend.handles[1].session


def test_provider_session_drift_reopens_the_root_and_resets_stream_consumers(
    tmp_path: Path,
) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)
        pending = asyncio.create_task(anext(changes))
        await asyncio.sleep(0)

        handle.session = "illegal-replacement-session"
        handle.emit(dirty_paths=("changed",))
        await _assert_reopened(coordinator, backend, cursor, await asyncio.wait_for(pending, 1))

        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_provider_fingerprint_drift_reopens_the_root_and_resets_stream_consumers(
    tmp_path: Path,
) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)
        pending = asyncio.create_task(anext(changes))
        await asyncio.sleep(0)

        changed_registry = next_registry_revision(handle.config.registry_document)
        handle.config = InventoryConfig(registry_document=changed_registry)
        handle.emit(dirty_paths=("changed",))
        await _assert_reopened(coordinator, backend, cursor, await asyncio.wait_for(pending, 1))

        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_a_read_that_sees_provider_identity_drift_fails_and_reopens_the_root(
    tmp_path: Path,
) -> None:
    """A read meets the violation the relay treats as a provider failure, and recovers
    from it the same way, rather than failing every later read alike."""

    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)
        backend.handles[0].session = "illegal-replacement-session"
        with pytest.raises(InventoryConsistencyError, match="provider session"):
            await coordinator.read(ReadRequest(queries=(DirectoryQuery(query_id="tree"),)))
        await _assert_reopened(coordinator, backend, cursor, await _next_change(changes))
        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_nonmonotonic_provider_batches_reset_stream_consumers(tmp_path: Path) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)
        pending = asyncio.create_task(anext(changes))
        await asyncio.wait_for(handle.changes_started.wait(), timeout=1)

        first = handle.emit(dirty_paths=("first",))
        duplicate = ChangeBatch(
            cursor=first.cursor,
            version=first.version,
            state=first.state,
            dirty_paths=("duplicate",),
        )
        for queue in tuple(handle.subscribers):
            queue.put_nowait(duplicate)

        change = await asyncio.wait_for(pending, timeout=1)
        reset = change if change.reset else await asyncio.wait_for(anext(changes), timeout=1)
        assert reset.reset is True
        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_refresh_and_priority_are_provider_neutral(tmp_path: Path) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        refresh = RefreshRequest(observations=(RefreshObservation(path="a"),))
        priority = PriorityRequest(paths=("b",), max_depth=3)
        receipt = await coordinator.refresh(refresh)
        await coordinator.prioritize(priority)
        assert receipt == RefreshReceipt(version=handle.version(), accepted_paths=("a",))
        assert handle.refreshes == [refresh]
        assert handle.priorities == [priority]
        await coordinator.close()

    asyncio.run(_run())


def test_refresh_rejects_incomplete_receipts_and_provider_identity_drift(
    tmp_path: Path,
) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        refresh = RefreshRequest(observations=(RefreshObservation(path="a"),))

        handle.refresh_receipt = RefreshReceipt(version=handle.version(), accepted_paths=())
        with pytest.raises(InventoryConsistencyError, match="every requested path"):
            await coordinator.refresh(refresh)

        version = handle.version()
        handle.refresh_receipt = RefreshReceipt(
            version=EngineVersion(
                session=version.session,
                sequence=version.sequence,
                scope_fingerprint="wrong-scope",
                semantic_fingerprint=version.semantic_fingerprint,
            ),
            accepted_paths=("a",),
        )
        with pytest.raises(InventoryConsistencyError, match="provider fingerprints"):
            await coordinator.refresh(refresh)
        await coordinator.close()

    asyncio.run(_run())


def _ahead_receipt(handle: _FakeHandle, path: str) -> RefreshReceipt:
    """A receipt one version past what the fake has delivered, as a refresh's would be."""

    version = handle.version()
    return RefreshReceipt(
        version=EngineVersion(
            session=version.session,
            sequence=version.sequence + 1,
            scope_fingerprint=version.scope_fingerprint,
            semantic_fingerprint=version.semantic_fingerprint,
        ),
        accepted_paths=(path,),
    )


def test_refresh_returns_after_the_relay_publishes_its_receipt_version(tmp_path: Path) -> None:
    """R27: a refresh's receipt is a host fact once it returns, not a provider's promise."""

    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        await asyncio.wait_for(handle.changes_started.wait(), timeout=1)
        cursor, _version, _state_value = await coordinator.checkpoint()
        handle.refresh_receipt = _ahead_receipt(handle, "a")
        refresh = asyncio.ensure_future(
            coordinator.refresh(RefreshRequest(observations=(RefreshObservation(path="a"),)))
        )
        await asyncio.sleep(0.05)
        assert not refresh.done()

        handle.emit(dirty_paths=("a",))
        receipt = await asyncio.wait_for(refresh, timeout=1)
        new_cursor, version, _state_value = await coordinator.checkpoint()
        assert version.engine.sequence >= receipt.version.sequence
        assert new_cursor.sequence == cursor.sequence + 1
        # The change is already in host history, so a subscriber from before the
        # refresh replays it without waiting on the relay.
        changes = coordinator.changes(after=cursor)
        change = await asyncio.wait_for(anext(changes), timeout=0.05)
        assert change.dirty_paths == ("a",)
        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_refresh_fails_fast_when_the_relay_stops_while_it_waits(tmp_path: Path) -> None:
    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        await asyncio.wait_for(handle.changes_started.wait(), timeout=1)
        handle.refresh_receipt = _ahead_receipt(handle, "a")
        refresh = asyncio.ensure_future(
            coordinator.refresh(RefreshRequest(observations=(RefreshObservation(path="a"),)))
        )
        await asyncio.sleep(0.05)
        assert not refresh.done()
        # Ending the provider's stream while the handle is open stops the relay.
        for queue in tuple(handle.subscribers):
            queue.put_nowait(None)
        with pytest.raises(InventoryPublicationError, match="stopped"):
            await asyncio.wait_for(refresh, timeout=1)
        await coordinator.close()

    asyncio.run(_run())


def test_refresh_fails_when_the_stream_never_reaches_its_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "REFRESH_PUBLICATION_TIMEOUT_S", 0.05)

    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        handle.refresh_receipt = _ahead_receipt(handle, "a")
        with pytest.raises(InventoryPublicationError, match="did not publish"):
            await coordinator.refresh(RefreshRequest(observations=(RefreshObservation(path="a"),)))
        # The failed wait released its operation, so the root can still close.
        await asyncio.wait_for(coordinator.close(), timeout=1)

    asyncio.run(_run())


async def _next_change(changes: AsyncIterator[HostChange]) -> HostChange:
    return await asyncio.wait_for(anext(changes), timeout=1)


def test_a_reconciling_batch_and_the_batches_after_it_publish_as_one_change(
    tmp_path: Path,
) -> None:
    """D8: a transient `reconciling` state is not an envelope of its own."""

    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        await asyncio.wait_for(handle.changes_started.wait(), timeout=1)
        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)
        pending = asyncio.ensure_future(_next_change(changes))

        handle.emit(freshness=Freshness.RECONCILING)
        await asyncio.sleep(0.02)
        handle.emit(dirty_paths=("a",), freshness=Freshness.RECONCILING)
        await asyncio.sleep(0.02)
        assert not pending.done()
        settled = handle.emit(dirty_paths=("b",))

        change = await pending
        assert change.version.engine == settled.version
        assert change.state.freshness is Freshness.FRESH
        assert change.dirty_paths == ("a", "b")
        assert change.cursor.sequence == cursor.sequence + 1
        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_a_reconciling_hold_publishes_when_its_bound_expires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "RECONCILING_HOLD_S", 0.05)

    async def _run() -> None:
        backend = _FakeBackend()
        coordinator = _coordinator(backend)
        await coordinator.open(tmp_path)
        handle = backend.handles[0]
        await asyncio.wait_for(handle.changes_started.wait(), timeout=1)
        cursor, _version, _state_value = await coordinator.checkpoint()
        changes = coordinator.changes(after=cursor)

        loop = asyncio.get_running_loop()
        started = loop.time()
        held = handle.emit(dirty_paths=("a",), freshness=Freshness.RECONCILING)
        first = await _next_change(changes)
        assert loop.time() - started >= 0.05
        assert first.version.engine == held.version
        assert first.state.freshness is Freshness.RECONCILING
        assert first.dirty_paths == ("a",)

        # A provider that stays reconciling still publishes, one bounded hold at a time.
        handle.emit(dirty_paths=("b",), freshness=Freshness.RECONCILING)
        second = await _next_change(changes)
        assert second.dirty_paths == ("b",)
        await changes.aclose()
        await coordinator.close()

    asyncio.run(_run())


def test_page_session_pins_overlay_without_blocking_other_host_operations(tmp_path: Path) -> None:
    async def run() -> None:
        backend = _FakeBackend()
        coordinator = InventoryCoordinator(backend=backend, config=InventoryConfig())
        await coordinator.open(tmp_path)
        path = "a.txt"
        backend.handles[0].entries[path] = InventoryEntry.for_observed_file(
            path=path,
            parent="",
            name=path,
            size=1,
            mtime_ns=1,
        )
        await coordinator.replace_decoration(path, InventoryDecoration(active=True))
        patch = None
        try:
            async with coordinator.read_session() as session:
                request = ReadRequest(queries=(EntryQuery(query_id="entry", path=path),))
                before = await session.read(request)
                patch = asyncio.create_task(
                    coordinator.replace_decoration(path, InventoryDecoration(views=("source",)))
                )
                # A hang breaker, not a budget: an update the session held up would
                # not finish before the session ends, however long this waited.
                done, _ = await asyncio.wait({patch}, timeout=5)
                assert patch in done, "a page assembly must not hold up unrelated host updates"
                after = await session.read(request)
                assert after.version.overlay_revision == before.version.overlay_revision
                assert after.decorations == before.decorations
                assert after.cursor == before.cursor
            current = await coordinator.read(request)
            assert current.version.overlay_revision > before.version.overlay_revision
        finally:
            if patch is not None:
                await patch
            await coordinator.close()

    asyncio.run(run())
