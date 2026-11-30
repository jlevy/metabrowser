"""SSE routes + lifespan hook for the inventory event plane.

This module owns:

* ``GET /api/events`` — global inventory SSE stream backed by the
  application-owned inventory coordinator. Emits an ``fs.snapshot`` on
  connect, then projects provider invalidations into ``fs.change`` ops.
  A heartbeat comment after ``SSE_HEARTBEAT_INTERVAL_S`` without an event.
  Reconnects receive a new coherent snapshot boundary;
  pre-snapshot deltas are never replayed after it.
* ``GET /api/catalog`` — one-shot Quick File universe. A filesystem
  subject reads the inventory; a Git pin lists recursive blob names.
* ``GET /api/index/progress`` — lightweight crawl status for the
  left-nav progress footer. Reads in-memory inventory counters
  only; never scans the tree or rebuilds suffix tallies.
  A Git pin answers from the recursive blob index and is already done.
* ``POST /api/diagnostics/pending-tallies`` — bounded client/server state
  captured when a rendered directory total remains unresolved.
* ``GET /api/index/meta`` — bundled summary of index status,
  suffix tally, and oldest/newest mtime; ETag-cacheable. Folds
  what the search spec called ``/api/index/status`` and
  ``/api/index/suffixes`` into one envelope. A Git pin omits mtime
  and watcher fields.
* ``GET /api/capabilities`` — unified capability surface with
  filesystem-type-driven watcher status and the content-trust block.
  A Git pin reports a complete index and ``events.stream`` off rather than
  the lifespan folder's watcher.

The three index envelopes carry the index state's typed ``issues``. A root that no
handle serves after its provider failed still answers them, from the coordinator's
`RootOutage` (D14): ``scanning`` while the supervisor reopens it, or ``failed``, with its
``provider_failure`` issue.
* :func:`build_lifespan` — Starlette lifespan context manager
  that sizes the asyncio default executor to ``DEFAULT_EXECUTOR_WORKERS`` and opens
  the selected inventory provider without blocking HTTP bind.

Everything in this module is end-to-end testable via
``starlette.testclient.TestClient`` without opening a browser.
The ``parse_sse_frames`` helper at the bottom is the test-side
parser for the SSE wire format.

The endpoint, snapshot handoff, and encoder form the realtime event contract, which
``docs/project/architecture/arch-live-delivery.md`` describes.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import secrets
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from metabrowser.active_tracker import run_active_tracker
from metabrowser.capabilities import get_capabilities
from metabrowser.events import (
    CapabilityUpdate,
    CatalogChange,
    CatalogUpsert,
    EventEnvelope,
    FileChanged,
    FsChange,
    FsEntry,
    FsRemove,
    FsResyncRequired,
    FsSnapshot,
    FsUpsert,
    RingBuffer,
    StreamEvent,
    encode_heartbeat_comment,
    encode_sse,
)
from metabrowser.file_watches import (
    FILE_WATCH_MAX_BODY_BYTES,
    FileWatches,
    TooManyWatchesError,
    UnknownConnectionError,
    watch_generation,
)
from metabrowser.http_caching import (
    build_scoped_etag,
    etag_headers,
    matches_if_none_match,
)
from metabrowser.inventory_engine.contract import (
    MAX_ASSEMBLED_PAGES,
    CatalogQuery,
    CatalogRecord,
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    EntryPresence,
    EntryProjection,
    EntryQuery,
    EntryType,
    IndexState,
    InventoryConfig,
    InventoryContractError,
    IssueCode,
    LifecyclePhase,
    NavigationProjection,
    NavigationQuery,
    QueryKind,
    QueryLimitProjection,
    QueryWorkLimitError,
    ReadRequest,
    VersionUnavailableError,
    WatchMode,
    WatchState,
    parse_inventory_path,
)
from metabrowser.inventory_engine.coordinator import (
    CoordinatedRead,
    DecoratedInventoryEntry,
    HostChange,
    HostCursor,
    HostVersion,
    InventoryConsistencyError,
    InventoryCoordinator,
    InventoryReadSession,
    InventoryUnservedError,
    RootOutage,
    discovery_ended,
)
from metabrowser.inventory_engine.runtime import (
    InventoryRuntime,
    default_inventory_config,
)
from metabrowser.inventory_engine.selection import ProviderSelectionSource, provider_selection
from metabrowser.inventory_engine.tree_page_assembly import (
    assemble_catalog_pages,
    assemble_tree_pages,
)
from metabrowser.inventory_moved import inventory_outcome
from metabrowser.settings import (
    DEFAULT_EXECUTOR_WORKERS,
    INDEX_PROGRESS_UPDATE_FILES,
    INVENTORY_MAX_DEPTH,
    INVENTORY_TREE_PAGE_ROWS,
    PENDING_TALLY_DIAGNOSTIC_MAX_BODY_BYTES,
    PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT,
    SSE_HEARTBEAT_INTERVAL_S,
    SSE_PER_CONNECTION_QUEUE_SIZE,
    SSE_RING_BUFFER_CAPACITY,
)
from metabrowser.source import (
    as_git_revision_subject,
    get_source_session,
    require_filesystem_hooks,
    require_source_capability,
)

if TYPE_CHECKING:
    from starlette.applications import Starlette
    from starlette.requests import Request

    from metabrowser.git.tree_source import GitRevisionSubject

LOG = logging.getLogger(__name__)


def _git_revision_subject() -> GitRevisionSubject | None:
    return as_git_revision_subject(get_source_session().subject)


# Aliases kept so external test imports stay stable; authoritative
# values live in :mod:`metabrowser.settings`.
RING_BUFFER_CAPACITY = SSE_RING_BUFFER_CAPACITY
PER_CONNECTION_QUEUE_SIZE = SSE_PER_CONNECTION_QUEUE_SIZE
HEARTBEAT_INTERVAL_S = SSE_HEARTBEAT_INTERVAL_S

VALID_SCOPES: tuple[str, ...] = (
    "root-depth-2",
    "recent-top-N",
    "expanded-prefixes",
    "all-known",
)


# ── Lifespan hook ────────────────────────────────────────────


@asynccontextmanager  # pyright: ignore[reportDeprecated]
async def build_lifespan(
    *,
    app: Starlette,
    root_provider: Callable[[], object] = lambda: None,
) -> AsyncIterator[None]:
    """Own one runtime and stop host observation tasks before its provider."""

    loop = asyncio.get_running_loop()
    loop.set_default_executor(
        ThreadPoolExecutor(
            max_workers=DEFAULT_EXECUTOR_WORKERS,
            thread_name_prefix="metabrowser",
        )
    )

    config = default_inventory_config()
    runtime = InventoryRuntime(selection=provider_selection(), config=config)
    app.state.inventory_runtime = runtime
    app.state.inventory_event_bus = None
    root = root_provider()
    active_task: asyncio.Task[None] | None = None
    bus: _EventBus | None = None
    try:
        git_subject = _git_revision_subject()
        if git_subject is not None:
            await runtime.open_subject(git_subject)
            LOG.debug("git revision pin attached; inventory walker idle")
        elif isinstance(root, Path):
            await runtime.open(root)
            LOG.debug("inventory opened at %s", root)
            cursor, _version, _state = await runtime.coordinator.checkpoint()
            bus = _EventBus(runtime.coordinator, config=config)
            app.state.inventory_event_bus = bus
            await bus.start(after=cursor)
            active_task = asyncio.create_task(
                run_active_tracker(
                    coordinator=runtime.coordinator,
                    config=config,
                    root=root,
                ),
                name="metabrowser-active-tracker",
            )
        yield
    finally:
        for t in (active_task,):
            if t is not None and not t.done():
                t.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await t
        if bus is not None:
            await bus.close()
        await runtime.close()


# ── Process-wide ring buffer ──────────────────────────────────
#
# A single ring buffer per process assigns ordered ids and retains short-window
# diagnostics. A reconnect starts from a fresh coherent snapshot, not an older
# ring suffix.


def _wire_entry(entry: DecoratedInventoryEntry) -> FsEntry:
    """Join provider facts and host decorations into the existing SSE record."""

    facts = entry.facts
    entry_type = facts.type.value
    return FsEntry(
        path=facts.path,
        parent=facts.parent,
        name=facts.name,
        type=entry_type,
        ext=facts.ext,
        kind="file" if entry_type == "file" else entry_type,
        size=facts.size,
        mtime_ns=facts.mtime_ns,
        mtime_hash="",
        active=entry.decoration.active,
        views=entry.decoration.views,
        labels=entry.decoration.labels,
        total_files=facts.total_files,
        total_size=facts.total_size,
        unignored_files=facts.unignored_files,
        unignored_size=facts.unignored_size,
        newest_mtime_ns=facts.newest_mtime_ns,
        empty=facts.empty,
        gitignored=facts.gitignored,
    )


def _catalog_change(
    change: FsChange,
    *,
    non_file_paths: tuple[str, ...] = (),
) -> CatalogChange | None:
    """Derive the Quick File delta from one host-projected filesystem change."""

    upserts: list[CatalogUpsert] = []
    removes: list[str] = []
    remove_files: list[str] = []
    non_file_path_set = set(non_file_paths)
    current_non_file_paths: list[str] = []
    for operation in change.ops:
        if isinstance(operation, FsRemove):
            removes.append(operation.path)
        elif operation.entry.type == "file":
            if operation.entry.gitignored:
                remove_files.append(operation.entry.path)
            else:
                upserts.append(CatalogUpsert(p=operation.entry.path, e=operation.entry.ext))
        else:
            # Only a retained file -> non-file transition is meaningful here.
            # Ordinary directory aggregate upserts remain absent from the
            # catalog companion.
            if operation.entry.path in non_file_path_set:
                current_non_file_paths.append(operation.entry.path)
    if not upserts and not removes and not remove_files and not current_non_file_paths:
        return None
    return CatalogChange(
        upserts=tuple(upserts),
        removes=tuple(removes),
        remove_files=tuple(remove_files),
        non_file_paths=tuple(current_non_file_paths),
    )


# How long the event bus waits before it resubscribes after its relay crashed, doubling
# with each crash in a row up to the maximum: a short pause, so a transient fault costs
# little, and a bounded one, so a fault that recurs cannot spin the loop. Not measured;
# a crash is a defect, and these bound its cost.
RELAY_RESTART_BACKOFF_S = 0.5
RELAY_RESTART_BACKOFF_MAX_S = 30.0


class _EventBus:
    """Project coordinator invalidations into the stable browser event wire."""

    def __init__(self, coordinator: InventoryCoordinator, *, config: InventoryConfig) -> None:
        self._coordinator = coordinator
        self._config = config
        self._ring = RingBuffer(capacity=RING_BUFFER_CAPACITY)
        self._connections: dict[asyncio.Queue[EventEnvelope], HostVersion | None] = {}
        self._relay_task: asyncio.Task[None] | None = None
        self._watch_task: asyncio.Task[None] | None = None
        self._after: HostCursor | None = None
        self._lock = asyncio.Lock()
        # Each attached connection's id, which its snapshot carries and a file watch names.
        self._ids: dict[str, asyncio.Queue[EventEnvelope]] = {}
        self._queue_ids: dict[asyncio.Queue[EventEnvelope], str] = {}
        self.watches = FileWatches(send=self._send_to_connection)

    async def start(self, *, after: HostCursor) -> None:
        """Start once from an explicit captured coordinator cursor."""

        async with self._lock:
            if self._relay_task is not None and not self._relay_task.done():
                return
            self._after = after
            self._relay_task = asyncio.create_task(
                self._relay_loop(), name="metabrowser-events-bus"
            )
            self._watch_task = asyncio.create_task(
                self.watches.run(), name="metabrowser-file-watches"
            )

    async def close(self) -> None:
        """Cancel and join the coordinator relay."""

        async with self._lock:
            for task in (self._relay_task, self._watch_task):
                if task is not None and not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
            self._relay_task = None
            self._watch_task = None

    async def _read_snapshot(self, scope: _ScopeType) -> tuple[FsSnapshot, HostVersion]:
        """Assemble one lossless snapshot from version-pinned bounded pages."""

        max_depth = 2 if scope == "root-depth-2" else INVENTORY_MAX_DEPTH
        assembly = await assemble_tree_pages(
            self._coordinator,
            page_query=DirectoryQuery(
                query_id="snapshot-tree",
                path="",
                max_depth=max_depth,
                max_rows=INVENTORY_TREE_PAGE_ROWS,
            ),
            companion_queries=(EntryQuery(query_id="snapshot-root", path=""),),
        )
        return (
            FsSnapshot(
                scope=scope,
                entries=tuple(_wire_entry(entry) for entry in assembly.decorated_entries.values()),
                complete=assembly.final_read.result.state.coverage.complete,
            ),
            assembly.final_read.version,
        )

    async def snapshot(self, scope: _ScopeType) -> FsSnapshot:
        """Build one scoped initial snapshot without attaching a browser."""

        snapshot, _version = await self._read_snapshot(scope)
        return snapshot

    async def snapshot_and_attach(
        self,
        scope: _ScopeType,
    ) -> tuple[FsSnapshot, asyncio.Queue[EventEnvelope]]:
        """Attach after a coherent snapshot with no stale-delta or delivery gap."""

        async with self._lock:
            snapshot, version = await self._read_snapshot(scope)
            queue: asyncio.Queue[EventEnvelope] = asyncio.Queue(maxsize=PER_CONNECTION_QUEUE_SIZE)
            self._connections[queue] = version
            connection = secrets.token_urlsafe(12)
            self._ids[connection] = queue
            self._queue_ids[queue] = connection
            self.watches.open(connection)
            return replace(snapshot, connection=connection), queue

    def publish(self, event: StreamEvent) -> None:
        """Publish a host-owned non-inventory event in the same SSE ordering."""

        self._forward_event(event)

    def connection_is_open(self, connection: str) -> bool:
        """Whether *connection* names an attached connection still receiving events."""

        queue = self._ids.get(connection)
        return queue is not None and queue in self._connections

    def _drop(self, queue: asyncio.Queue[EventEnvelope]) -> None:
        """Stop delivering to *queue*: it ended, or it was sent a resync and will end."""

        self._connections.pop(queue, None)
        connection = self._queue_ids.pop(queue, None)
        if connection is not None:
            self._ids.pop(connection, None)
            self.watches.close(connection)

    def _send_to_connection(self, connection: str, event: FileChanged) -> None:
        """Queue *event* on one connection only, under the same overflow rule as a fan-out."""

        queue = self._ids.get(connection)
        if queue is None or queue not in self._connections:
            return
        envelope = self._ring.append(event)
        try:
            queue.put_nowait(envelope)
        except asyncio.QueueFull:
            self._replace_with_resync(queue, envelope, reason="connection_queue_overflow")
            self._drop(queue)

    @staticmethod
    def _replace_with_resync(
        queue: asyncio.Queue[EventEnvelope],
        envelope: EventEnvelope,
        *,
        reason: str,
    ) -> None:
        while True:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        event = envelope.event
        if not isinstance(event, FsResyncRequired) or event.reason != reason:
            envelope = EventEnvelope(
                id=envelope.id,
                event=FsResyncRequired(reason=reason),
            )
        queue.put_nowait(envelope)

    async def _relay_loop(self) -> None:
        # A relay exception must not stop application-wide SSE delivery. Resume
        # from the last successfully projected host cursor after a short backoff.
        # A change whose rereads the inventory cannot answer is not one: its
        # connections resync, and the loop goes on (`_resync_unprojected`).
        backoff = RELAY_RESTART_BACKOFF_S
        while True:
            try:
                async for change in self._coordinator.changes(after=self._after):
                    async with self._lock:
                        try:
                            await self._project_change(change)
                        except QueryWorkLimitError:
                            raise
                        except InventoryContractError as error:
                            self._resync_unprojected(change, error)
                    self._after = change.cursor
                    backoff = RELAY_RESTART_BACKOFF_S
            except asyncio.CancelledError:
                raise
            except Exception:
                LOG.exception("events bus relay crashed; restarting in %.1fs", backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, RELAY_RESTART_BACKOFF_MAX_S)

    def _resync_unprojected(self, change: HostChange, error: InventoryContractError) -> None:
        """Ask the connections *change* reaches for a fresh snapshot: its rereads failed.

        The inventory could not answer the rereads a change needs, because its version
        moved past an unpinned read, its provider failed, or no handle serves the root.
        None of these is the relay's own failure, and the connections cannot be brought
        level without those reads, so they resync now, with the outcome's code as the
        reason (inventory_moved.py), and the relay carries on with the next change.
        """

        reason = inventory_outcome(error).code.value
        LOG.info("events bus: could not project a change; resync reason=%s: %s", reason, error)
        self._forward_event(FsResyncRequired(reason=reason), change=change)

    async def _project_change(self, change: HostChange) -> None:
        # A fresh SSE connection always starts with a coherent snapshot. Until
        # a browser is attached, projecting every discovery batch would perform
        # provider reads and build wire records that nobody can consume. Keep
        # the coordinator cursor current and begin projection only once a
        # connection can receive the result.
        if not self._connections:
            return
        self.watches.nudge(change.dirty_paths, everything=change.reset or change.all_dirty)
        if not any(
            floor is None or not self._change_is_covered(change, floor)
            for floor in self._connections.values()
        ):
            return
        if change.reset or change.all_dirty:
            self._forward_event(
                FsResyncRequired(
                    reason="coordinator_reset" if change.reset else "inventory_all_dirty"
                ),
                change=change,
            )
            return
        if not change.dirty_paths:
            if QueryKind.DIAGNOSTICS in change.dirty_queries:
                await self._project_capability_change(change)
            return

        queries = tuple(
            EntryQuery(query_id=f"change-{index}", path=path)
            for index, path in enumerate(change.dirty_paths)
        )
        read = await self._coordinator.read(ReadRequest(queries=queries))
        # One index for the whole change. `completed_projection` scans the result's
        # tuple, so asking it once per dirty path made each change quadratic in its
        # size: 1.8 us of CPU per path at 256 paths and 7.5 us at the 1,024-path bound,
        # for every entry a walk discovers while a browser is attached.
        projections = {projection.query_id: projection for projection in read.result.projections}
        ops: list[FsUpsert | FsRemove] = []
        for query, path in zip(queries, change.dirty_paths, strict=True):
            projection = projections[query.query_id]
            if isinstance(projection, QueryLimitProjection):
                raise QueryWorkLimitError(projection)
            if not isinstance(projection, EntryProjection):
                raise TypeError("an entry query returned a non-entry projection")
            if projection.presence is EntryPresence.UNKNOWN:
                self._forward_event(
                    FsResyncRequired(reason="inventory_presence_unknown"),
                    change=change,
                )
                return
            decorated = read.entries.get(path)
            if decorated is None:
                ops.append(FsRemove(path=path))
            else:
                ops.append(FsUpsert(entry=_wire_entry(decorated)))
        if not ops:
            return
        fs_change = FsChange(ops=tuple(ops))
        self._forward_event(fs_change, change=change)
        if QueryKind.CATALOG in change.dirty_queries:
            catalog = _catalog_change(fs_change, non_file_paths=change.non_file_paths)
            if catalog is not None:
                self._forward_event(catalog, change=change)
        if QueryKind.DIAGNOSTICS in change.dirty_queries:
            await self._project_capability_change(change)

    async def _project_capability_change(self, change: HostChange) -> None:
        read = await self._coordinator.read(
            ReadRequest(queries=(DiagnosticsQuery(query_id="capability-change"),))
        )
        diagnostic = read.result.completed_projection("capability-change")
        if not isinstance(diagnostic, DiagnosticsProjection):
            raise TypeError("the capability read returned the wrong projection")
        diagnostics = diagnostic.payload
        state = read.result.state
        truncated = not state.coverage.complete and any(
            issue.code.value == "resource_budget" for issue in state.issues
        )
        self._forward_event(
            CapabilityUpdate(
                backends=(
                    {
                        "kind": "fs-watch",
                        "mode": diagnostics.watch_mode.value,
                        "state": diagnostics.watch_state.value,
                        "reason": diagnostics.watch_reason,
                    },
                ),
                index={
                    "complete": discovery_ended(state),
                    "truncated": truncated,
                    "indexed_files": diagnostics.files_indexed,
                    "max_files": self._config.budget.max_files,
                    "status": _status_from_phase(
                        state.phase,
                        complete=discovery_ended(state),
                        truncated=truncated,
                    ),
                },
                events={},
            ),
            change=change,
        )

    @staticmethod
    def _change_is_covered(change: HostChange, floor: HostVersion) -> bool:
        engine = change.version.engine
        return (
            engine.session == floor.engine.session
            and engine.sequence <= floor.engine.sequence
            and change.version.overlay_revision <= floor.overlay_revision
        )

    def _eligible_connections(
        self,
        change: HostChange | None,
    ) -> tuple[asyncio.Queue[EventEnvelope], ...]:
        if change is None:
            return tuple(self._connections)
        eligible: list[asyncio.Queue[EventEnvelope]] = []
        for queue, floor in self._connections.items():
            if floor is not None and self._change_is_covered(change, floor):
                continue
            eligible.append(queue)
            if floor is not None:
                self._connections[queue] = None
        return tuple(eligible)

    def _forward_event(
        self,
        event: StreamEvent,
        *,
        change: HostChange | None = None,
    ) -> None:
        envelope = self._ring.append(event)
        event_type = getattr(event, "type", type(event).__name__)
        eligible = self._eligible_connections(change)
        n_conns = len(eligible)
        if isinstance(event, FsResyncRequired):
            for queue in eligible:
                self._replace_with_resync(queue, envelope, reason=event.reason)
                self._drop(queue)
            LOG.debug(
                "events bus: requested fresh snapshots reason=%s conns=%d",
                event.reason,
                n_conns,
            )
            return
        dead: list[asyncio.Queue[EventEnvelope]] = []
        for queue in eligible:
            try:
                queue.put_nowait(envelope)
            except asyncio.QueueFull:
                dead.append(queue)
        for queue in dead:
            self._replace_with_resync(
                queue,
                envelope,
                reason="connection_queue_overflow",
            )
            self._drop(queue)
        if dead:
            LOG.warning(
                "events bus: refreshing %d slow browser connection(s) after queue overflow",
                len(dead),
            )
        LOG.debug(
            "events bus: forwarded id=%d type=%s conns=%d refreshed=%d",
            envelope.id,
            event_type,
            n_conns,
            len(dead),
        )

    def attach_connection(self) -> asyncio.Queue[EventEnvelope]:
        q: asyncio.Queue[EventEnvelope] = asyncio.Queue(maxsize=PER_CONNECTION_QUEUE_SIZE)
        self._connections[q] = None
        return q

    def detach_connection(self, q: asyncio.Queue[EventEnvelope]) -> None:
        self._drop(q)

    def latest_id(self) -> int:
        return self._ring.latest_id

    def connection_count(self) -> int:
        return len(self._connections)


# ── /api/events route ────────────────────────────────────────


_ScopeType = Literal["root-depth-2", "recent-top-N", "expanded-prefixes", "all-known"]


def _runtime_for(request: Request) -> InventoryRuntime:
    runtime = getattr(request.app.state, "inventory_runtime", None)
    if not isinstance(runtime, InventoryRuntime):
        raise RuntimeError("the application inventory runtime is not available")
    return runtime


def _event_bus_for(request: Request) -> _EventBus:
    bus = getattr(request.app.state, "inventory_event_bus", None)
    if not isinstance(bus, _EventBus):
        raise RuntimeError("the application inventory event bus is not available")
    return bus


def _scope_from_query(request: Request) -> _ScopeType:
    raw = request.query_params.get("scope", "root-depth-2")
    if raw not in VALID_SCOPES:
        raw = "root-depth-2"
    return cast(_ScopeType, raw)


def _parse_last_event_id(request: Request) -> int | None:
    """Parse the EventSource resume id for restart-window diagnostics.

    Every connection receives a new coherent snapshot, so the id is not used to
    replay pre-snapshot deltas.
    """

    raw = request.headers.get("Last-Event-ID", "")
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _path_depth(path: str) -> int:
    if not path:
        return 0
    return path.count("/") + 1


def _change_path(op: object) -> str:
    entry = getattr(op, "entry", None)
    if entry is not None:
        return str(getattr(entry, "path", ""))
    return str(getattr(op, "path", ""))


def _filter_event_for_scope(event: StreamEvent, scope: _ScopeType) -> StreamEvent | None:
    """Apply the connection's scope to live events.

    A root-depth-2 connection receives only rows it can render, matching
    the scope of its initial snapshot.
    """

    if scope == "all-known":
        return event
    if isinstance(event, FsChange) and scope == "root-depth-2":
        ops = tuple(op for op in event.ops if _path_depth(_change_path(op)) <= 2)
        if not ops:
            return None
        return FsChange(ops=ops)
    return event


def _filter_envelope_for_scope(
    envelope: EventEnvelope,
    scope: _ScopeType,
) -> EventEnvelope | None:
    filtered = _filter_event_for_scope(envelope.event, scope)
    if filtered is None:
        return None
    if filtered is envelope.event:
        return envelope
    return EventEnvelope(id=envelope.id, event=filtered)


async def _stream_events(
    request: Request,
) -> AsyncIterator[bytes]:
    """Yield SSE frames for one /api/events connection."""

    bus = _event_bus_for(request)
    scope = _scope_from_query(request)
    last_id = _parse_last_event_id(request)
    client = getattr(request, "client", None)
    client_str = f"{client.host}:{client.port}" if client else "?"
    try:
        snap, queue = await bus.snapshot_and_attach(scope)
    except QueryWorkLimitError:
        raise
    except InventoryContractError as error:
        # The snapshot assembly ran out of attempts while the version moved, the
        # provider failed, or no handle serves the root, so this connection has no
        # coherent starting point. The response has already started, so instead of
        # failing it, ask for a fresh snapshot the way every other gap does, with the
        # outcome's code as the reason: the browser reconnects with its own backoff
        # (inventory_moved.py).
        LOG.info("sse: snapshot unavailable client=%s; requesting resync: %s", client_str, error)
        reason = inventory_outcome(error).code.value
        yield encode_sse(EventEnvelope(id=0, event=FsResyncRequired(reason=reason)))
        return

    LOG.debug(
        "sse: attached client=%s scope=%s last_id=%s conns=%d",
        client_str,
        scope,
        last_id,
        bus.connection_count(),
    )

    try:
        # 1) On connect: emit the snapshot at the requested scope.
        # A snapshot is a local reset boundary rather than a ring event, so its
        # sentinel id stays outside the live event-id sequence.
        snap_envelope = EventEnvelope(id=0, event=snap)
        yield encode_sse(snap_envelope)

        # 2) Resume: the coherent snapshot is the new reset boundary. Replaying
        # pre-snapshot deltas after it can regress browser state, so a reconnect
        # resumes from the queue atomically attached to that boundary.
        if last_id is not None:
            latest = bus.latest_id()
            if last_id > latest:
                # Server restarted: client's last-known id is from a
                # previous process whose ring buffer is gone. The
                # snapshot above restores current state, while this
                # warning preserves the resume mismatch for diagnostics.
                LOG.warning(
                    "sse: out-of-window Last-Event-ID client=%s last_id=%d > latest=%d "
                    "(server restarted? client may need FsResyncRequired)",
                    client_str,
                    last_id,
                    latest,
                )

        # 3) Live: pull from the atomically attached queue with a
        # heartbeat fallback.
        while True:
            if await request.is_disconnected():
                break
            try:
                envelope = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_INTERVAL_S)
                scoped = _filter_envelope_for_scope(envelope, scope)
                if scoped is None:
                    continue
                yield encode_sse(scoped)
                if isinstance(envelope.event, FsResyncRequired):
                    LOG.debug(
                        "sse: ending stream for fresh snapshot client=%s reason=%s",
                        client_str,
                        envelope.event.reason,
                    )
                    return
                LOG.debug(
                    "sse: yielded id=%d to client=%s",
                    envelope.id,
                    client_str,
                )
            except TimeoutError:
                yield encode_heartbeat_comment()
    finally:
        bus.detach_connection(queue)
        LOG.debug("sse: detached client=%s conns=%d", client_str, bus.connection_count())


async def api_events(request: Request) -> Response:
    """Streaming SSE response. Wire-hygiene headers explicit per
    the spec (``X-Accel-Buffering: no``,
    ``Cache-Control: no-cache``,
    ``Content-Type: text/event-stream``). Gzip is disabled by
    leaving the response body uncompressed and emitting a
    response-level header that the gzip middleware honours
    (skipping ``text/event-stream``)."""

    require_source_capability("watcher")
    headers = {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }
    return StreamingResponse(_stream_events(request), headers=headers)


# ── /api/events/watch ────────────────────────────────────────


def _watch_error(code: str, error: str, status: int, **details: object) -> JSONResponse:
    return JSONResponse(
        {"type": "watch_error", "code": code, "error": error, **details}, status_code=status
    )


async def _watch_body(request: Request) -> dict[str, object] | JSONResponse:
    """The registration body, read to at most ``FILE_WATCH_MAX_BODY_BYTES``."""

    parts: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > FILE_WATCH_MAX_BODY_BYTES:
            return _watch_error(
                "body_too_large",
                f"a watch registration is at most {FILE_WATCH_MAX_BODY_BYTES} bytes",
                413,
            )
        parts.append(chunk)
    try:
        decoded = json.loads(b"".join(parts))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _watch_error("bad_request", "the body is not JSON", 400)
    if not isinstance(decoded, dict):
        return _watch_error("bad_request", "the body is not a JSON object", 400)
    return cast(dict[str, object], decoded)


async def api_events_watch(request: Request) -> JSONResponse:
    """``POST /api/events/watch``: watch a path on one ``/api/events`` connection.

    The body is ``{connection, path, generation, watch}``:

    - With a ``connection`` and ``watch`` true or absent, the path is registered on that
      connection and the answer carries its generation now, the baseline the watch's
      polls compare with; ``changed`` says whether it differs from the ``generation``
      the page holds, so a change between the page's read and its registration is not
      lost. A ``file.changed`` on that connection reports each later change.
    - With ``watch: false`` the path is unregistered.
    - With no ``connection`` nothing is registered: the answer is the generation a watch
      on the path would compare, which is how ``metab --api`` reads it.

    A connection id the process does not hold, as after a server restart, is refused
    with ``unknown_connection`` (409), and the page registers again on its next
    snapshot's id; a connection at ``FILE_WATCH_MAX_PATHS`` is refused with
    ``too_many_watches`` (409). A Git pin has no watcher and answers
    ``unsupported_for_subject``, as ``/api/events`` does.
    """

    require_source_capability("watcher")
    body = await _watch_body(request)
    if isinstance(body, JSONResponse):
        return body
    path = body.get("path")
    connection = body.get("connection")
    held = body.get("generation")
    watch = body.get("watch", True)
    if not isinstance(path, str):
        return _watch_error("bad_request", "path is required and must be a string", 400)
    if connection is not None and not isinstance(connection, str):
        return _watch_error("bad_request", "connection must be a string", 400)
    if held is not None and not isinstance(held, str):
        return _watch_error("bad_request", "generation must be a string or null", 400)
    if not isinstance(watch, bool):
        return _watch_error("bad_request", "watch must be true or false", 400)
    bus = _event_bus_for(request)
    answer: dict[str, object] = {"type": "file_watch", "connection": connection, "path": path}
    if connection is None:
        if not watch:
            return _watch_error("bad_request", "unregistering needs a connection", 400)
        generation = await watch_generation(path)
        return JSONResponse({**answer, "watching": False, "generation": generation})
    try:
        if not bus.connection_is_open(connection):
            raise UnknownConnectionError(connection)
        if not watch:
            bus.watches.unregister(connection, path)
            return JSONResponse({**answer, "watching": False})
        generation = await bus.watches.register(connection, path)
    except UnknownConnectionError:
        return _watch_error(
            "unknown_connection",
            "no open event stream has this connection id; register again on the next snapshot's",
            409,
            path=path,
        )
    except TooManyWatchesError:
        return _watch_error(
            "too_many_watches",
            f"a connection watches at most {bus.watches.max_paths} paths",
            409,
            path=path,
            max_paths=bus.watches.max_paths,
        )
    return JSONResponse(
        {
            **answer,
            "watching": True,
            "generation": generation,
            "changed": generation != held if "generation" in body else None,
        }
    )


# ── /api/index/meta ──────────────────────────────────────────


@dataclass(slots=True, frozen=True)
class IndexMeta:
    """One-shot summary of the inventory's current state.

    Folds what the search-spec called ``/api/index/status`` and
    ``/api/index/suffixes`` into one envelope so the filter UI
    only fetches once on focus.
    """

    status: str
    indexed_files: int
    indexed_dirs: int
    max_files: int
    truncated: bool
    complete: bool
    oldest_mtime_ns: int
    newest_mtime_ns: int
    suffixes: list[dict[str, int | str]]
    provider: str
    # The host's, beside the name the provider reports for itself: the provider this
    # process was asked for and where that was chosen (`ProviderSelection` in
    # `inventory_engine/selection.py`).
    provider_requested: str
    provider_source: ProviderSelectionSource
    contract: str
    # The contract's typed observer state, and the provider's own words for it, which
    # are display detail (`ProviderDiagnostics`).
    watch_mode: WatchMode
    watch_state: WatchState
    watch_reason: str
    issues: list[dict[str, object]]


@dataclass(slots=True, frozen=True)
class IndexProgressEnvelope:
    """Small crawl-progress envelope for frequent UI polling."""

    status: str
    indexed_files: int
    max_files: int
    truncated: bool
    complete: bool
    active: bool
    provider: str
    contract: str
    issues: list[dict[str, object]]


# The phases in which the index is still being built, which a progress poll keeps polling.
_ACTIVE_PHASES = frozenset(
    {LifecyclePhase.OPENING, LifecyclePhase.DISCOVERING, LifecyclePhase.RECONCILING}
)


def _issue_payloads(state: IndexState) -> list[dict[str, object]]:
    """The state's typed issues, as every index envelope reports them."""

    return [
        {
            "code": issue.code.value,
            "detail": issue.detail,
            "path": issue.path,
            "transient": issue.transient,
        }
        for issue in state.issues
    ]


def _unserved_progress(runtime: InventoryRuntime, outage: RootOutage) -> IndexProgressEnvelope:
    """Progress for a root no handle serves after its provider failed (D14).

    The coordinator's state says whether it is reopening (``scanning``, active) or failed,
    with the ``provider_failure`` issue. Nothing is indexed meanwhile, so the counts are
    zero.
    """

    state = outage.state
    return IndexProgressEnvelope(
        status=_status_from_phase(state.phase, complete=False, truncated=False),
        indexed_files=0,
        max_files=runtime.config.budget.max_files,
        truncated=False,
        complete=False,
        active=state.phase in _ACTIVE_PHASES,
        provider=outage.provider,
        contract=outage.contract,
        issues=_issue_payloads(state),
    )


def _status_from_phase(
    phase: LifecyclePhase,
    *,
    complete: bool,
    truncated: bool,
) -> str:
    if truncated:
        return "truncated"
    if phase is LifecyclePhase.FAILED:
        return "failed"
    if phase is LifecyclePhase.STOPPED:
        return "idle"
    if complete:
        return "done"
    return "scanning"


async def _read_index_progress(
    runtime: InventoryRuntime,
) -> tuple[IndexProgressEnvelope, str]:
    try:
        coordinated = await runtime.coordinator.read(
            ReadRequest(queries=(DiagnosticsQuery(query_id="progress"),))
        )
    except InventoryUnservedError as unserved:
        outage = unserved.outage
        return _unserved_progress(runtime, outage), outage.version.engine.session
    diagnostic = coordinated.result.completed_projection("progress")
    if not isinstance(diagnostic, DiagnosticsProjection):
        raise TypeError("the progress read returned the wrong projection")
    diagnostics = diagnostic.payload
    state = coordinated.result.state
    truncated = not state.coverage.complete and any(
        issue.code.value == "resource_budget" for issue in state.issues
    )
    status = _status_from_phase(
        state.phase,
        complete=discovery_ended(state),
        truncated=truncated,
    )
    engine = coordinated.version.engine
    return IndexProgressEnvelope(
        status=status,
        indexed_files=diagnostics.files_indexed,
        max_files=runtime.config.budget.max_files,
        truncated=truncated,
        complete=discovery_ended(state) or truncated,
        active=state.phase in _ACTIVE_PHASES,
        provider=diagnostics.provider,
        contract=diagnostics.contract,
        issues=_issue_payloads(state),
    ), engine.session


def _progress_etag(progress: IndexProgressEnvelope, session: str) -> str:
    """The progress envelope's validator: everything it says, in *session*.

    The validator is derived from the whole envelope, its index state's issues among the
    fields, so no field can change behind an unchanged validator. Only the count is
    coarsened while the index is active, to buckets of `INDEX_PROGRESS_UPDATE_FILES`, so
    the browser can poll cheaply without a 200 for every discovered file.
    """

    keyed = progress
    if progress.active:
        keyed = replace(
            progress, indexed_files=progress.indexed_files // INDEX_PROGRESS_UPDATE_FILES
        )
    identity = json.dumps(asdict(keyed), sort_keys=True, separators=(",", ":"))
    return build_scoped_etag(f"index-progress-{session}-{identity}")


async def _read_index_meta(
    runtime: InventoryRuntime,
    *,
    suffix_limit: int = 64,
) -> tuple[IndexMeta, str]:
    """Read the metadata envelope from one coherent provider boundary.

    A root no handle serves after its provider failed answers from the coordinator's
    outage instead (D14): its status and ``provider_failure`` issue, no counts, and a
    watcher that is ``off`` for that reason, since nothing observes the root meanwhile.
    """

    try:
        coordinated = await runtime.coordinator.read(
            ReadRequest(
                queries=(
                    NavigationQuery(
                        query_id="meta-navigation",
                        max_rows=max(1, suffix_limit),
                    ),
                    DiagnosticsQuery(query_id="meta-diagnostics"),
                )
            )
        )
    except InventoryUnservedError as unserved:
        return _unserved_meta(runtime, unserved.outage, suffix_limit=suffix_limit)
    navigation = coordinated.result.completed_projection("meta-navigation")
    diagnostic = coordinated.result.completed_projection("meta-diagnostics")
    if not isinstance(navigation, NavigationProjection) or not isinstance(
        diagnostic, DiagnosticsProjection
    ):
        raise TypeError("the metadata read returned the wrong projections")

    payload = navigation.payload
    diagnostics = diagnostic.payload
    summary = payload["summary"]
    files = summary["files"] + summary["ignored_files"]
    dirs = diagnostics.directories_indexed
    oldest = payload["oldest_mtime_ns"]
    newest = payload["newest_mtime_ns"]
    suffixes: list[dict[str, int | str]] = []
    if suffix_limit > 0:
        for row in payload["extensions"][:suffix_limit]:
            if len(row) < 3:
                continue
            ext, tracked, ignored = row[:3]
            if isinstance(ext, str) and isinstance(tracked, int) and isinstance(ignored, int):
                suffixes.append({"ext": ext, "count": tracked + ignored})
    state = coordinated.result.state
    truncated = not state.coverage.complete and any(
        issue.code.value == "resource_budget" for issue in state.issues
    )
    status = _status_from_phase(
        state.phase,
        complete=discovery_ended(state),
        truncated=truncated,
    )
    engine = coordinated.version.engine
    return (
        IndexMeta(
            status=status,
            indexed_files=files,
            indexed_dirs=dirs,
            max_files=runtime.config.budget.max_files,
            truncated=truncated,
            complete=discovery_ended(state) or truncated,
            oldest_mtime_ns=oldest,
            newest_mtime_ns=newest,
            suffixes=suffixes,
            provider=diagnostics.provider,
            provider_requested=runtime.selection.requested,
            provider_source=runtime.selection.source,
            contract=diagnostics.contract,
            watch_mode=diagnostics.watch_mode,
            watch_state=diagnostics.watch_state,
            watch_reason=diagnostics.watch_reason,
            issues=_issue_payloads(state),
        ),
        _index_meta_etag(engine, suffix_limit),
    )


def _index_meta_etag(engine: EngineVersion, suffix_limit: int) -> str:
    return build_scoped_etag(
        f"index-meta-{engine.session}-{engine.sequence}-{engine.scope_fingerprint}-"
        f"{engine.semantic_fingerprint}-{suffix_limit}"
    )


def _unserved_meta(
    runtime: InventoryRuntime,
    outage: RootOutage,
    *,
    suffix_limit: int,
) -> tuple[IndexMeta, str]:
    progress = _unserved_progress(runtime, outage)
    return IndexMeta(
        status=progress.status,
        indexed_files=0,
        indexed_dirs=0,
        max_files=progress.max_files,
        truncated=False,
        complete=False,
        oldest_mtime_ns=0,
        newest_mtime_ns=0,
        suffixes=[],
        provider=outage.provider,
        provider_requested=runtime.selection.requested,
        provider_source=runtime.selection.source,
        contract=outage.contract,
        watch_mode=WatchMode.NONE,
        watch_state=WatchState.OFF,
        watch_reason=IssueCode.PROVIDER_FAILURE.value,
        issues=progress.issues,
    ), _index_meta_etag(outage.version.engine, suffix_limit)


async def api_index_progress(request: Request) -> Response:
    """JSON crawl-progress envelope for the nav footer.

    Unlike ``/api/index/meta``, this path does not walk known entries
    for suffix or directory summaries. It reads the inventory's
    counters directly so polling remains cheap while the tree is still
    filling.
    """

    subject = _git_revision_subject()
    if subject is not None:
        from metabrowser.git.content_routes import git_revision_index_progress

        return await git_revision_index_progress(
            subject, ages=request.query_params.get("ages") != "0"
        )

    require_filesystem_hooks()
    progress, session = await _read_index_progress(_runtime_for(request))
    etag = _progress_etag(progress, session)
    if not progress.active and matches_if_none_match(request, etag):
        return Response(status_code=304, headers={"ETag": etag})
    body = json.dumps(asdict(progress), separators=(",", ":")).encode()
    return Response(
        body,
        media_type="application/json",
        headers=etag_headers(etag),
    )


def _pending_tally_paths(payload: dict[str, object]) -> list[str]:
    pending = payload.get("pending")
    if not isinstance(pending, dict):
        return []
    sample = pending.get("sample")
    if not isinstance(sample, list):
        return []
    paths: list[str] = []
    for item in sample[:PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT]:
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        if not isinstance(path, str) or not path:
            continue
        # The sample comes from a browser payload, so it is client input and
        # is canonicalized before it can reach a provider query. A path that
        # cannot name anything under the root is dropped from the diagnostic
        # rather than failing the request the diagnostic exists to explain.
        canonical = parse_inventory_path(path)
        if canonical is not None:
            paths.append(canonical)
    return paths


async def _direct_children(
    session: InventoryReadSession, first: CoordinatedRead, listing: DirectoryQuery
) -> int | None:
    """How many direct children *listing*, answered in *first*, holds: every page of it,
    at *first*'s version, since a provider may continue a listing its bound would fit.

    ``None`` when the version moved before the last page, as it can while discovery
    runs, which is when the browser sends this diagnostic: the count is unknown, and the
    rest of the report still stands.
    """

    page = first.result.completed_projection(listing.query_id)
    counted = 0
    for _page in range(MAX_ASSEMBLED_PAGES):
        if not isinstance(page, DirectoryProjection):
            raise TypeError("the pending-tally path read returned the wrong projection")
        counted += len(page.entries)
        if page.next_page is None:
            return counted
        try:
            continued = await session.read(
                ReadRequest(
                    queries=(replace(listing, after=page.next_page),),
                    at_version=first.version.engine,
                )
            )
        except VersionUnavailableError:
            return None
        page = continued.result.completed_projection(listing.query_id)
    raise InventoryConsistencyError("a pending-tally listing exceeded its page bound")


async def api_pending_tally_diagnostic(request: Request) -> JSONResponse:
    """Correlate a client-side pending-tally warning with server state."""

    require_filesystem_hooks()
    content_length = request.headers.get("content-length", "")
    try:
        if content_length and int(content_length) > PENDING_TALLY_DIAGNOSTIC_MAX_BODY_BYTES:
            return JSONResponse({"error": "Diagnostic payload too large"}, status_code=413)
    except ValueError:
        return JSONResponse({"error": "Invalid Content-Length"}, status_code=400)

    body_parts: list[bytes] = []
    body_size = 0
    async for chunk in request.stream():
        body_size += len(chunk)
        if body_size > PENDING_TALLY_DIAGNOSTIC_MAX_BODY_BYTES:
            return JSONResponse({"error": "Diagnostic payload too large"}, status_code=413)
        if chunk:
            body_parts.append(chunk)
    body = b"".join(body_parts)
    try:
        decoded = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Invalid diagnostic payload"}, status_code=400)
    if not isinstance(decoded, dict):
        return JSONResponse({"error": "Invalid diagnostic payload"}, status_code=400)

    payload = cast(dict[str, object], decoded)
    raw_id = payload.get("diagnostic_id")
    diagnostic_id = (
        "".join(char if char.isalnum() or char in "-_.:" else "_" for char in raw_id)[:128]
        if isinstance(raw_id, str)
        else "pending-tally-unknown"
    )
    runtime = _runtime_for(request)
    requested_paths = _pending_tally_paths(payload)
    listings = [
        DirectoryQuery(
            query_id=f"pending-children-{index}",
            path=path,
            max_depth=1,
            max_rows=runtime.config.budget.max_files,
        )
        for index, path in enumerate(requested_paths)
    ]
    queries: list[EntryQuery | DirectoryQuery | DiagnosticsQuery] = [
        DiagnosticsQuery(query_id="pending-diagnostics")
    ]
    for index, path in enumerate(requested_paths):
        queries.extend((EntryQuery(query_id=f"pending-entry-{index}", path=path), listings[index]))
    async with runtime.coordinator.read_session() as session:
        coordinated = await session.read(ReadRequest(queries=tuple(queries)))
        direct_children = [
            await _direct_children(session, coordinated, listing) for listing in listings
        ]
    diagnostic = coordinated.result.completed_projection("pending-diagnostics")
    if not isinstance(diagnostic, DiagnosticsProjection):
        raise TypeError("the pending-tally read returned the wrong projection")
    diagnostics = diagnostic.payload
    path_state: list[dict[str, object]] = []
    for index, path in enumerate(requested_paths):
        entry_projection = coordinated.result.completed_projection(f"pending-entry-{index}")
        if not isinstance(entry_projection, EntryProjection):
            raise TypeError("the pending-tally path read returned the wrong projection")
        entry = entry_projection.entry
        path_state.append(
            {
                "path": path,
                "known": entry_projection.presence is EntryPresence.PRESENT,
                "pending": bool(
                    entry is not None
                    and entry.type is EntryType.DIRECTORY
                    and entry.total_files is None
                ),
                "generation": 0,
                "direct_children": direct_children[index],
                "descendant_files": entry.total_files if entry is not None else None,
                "descendant_size": entry.total_size if entry is not None else None,
                "descendant_leaves": entry.total_files if entry is not None else None,
                "type": entry.type.value if entry is not None else None,
                "total_files": entry.total_files if entry is not None else None,
                "total_size": entry.total_size if entry is not None else None,
                "newest_mtime_ns": entry.newest_mtime_ns if entry is not None else None,
                "empty": entry.empty if entry is not None else None,
                "write_generation": 0,
            }
        )
    state = coordinated.result.state
    truncated = not state.coverage.complete and any(
        issue.code.value == "resource_budget" for issue in state.issues
    )
    status = _status_from_phase(
        state.phase,
        complete=discovery_ended(state),
        truncated=truncated,
    )
    inventory_state: dict[str, object] = {
        "status": status,
        "walker_task": (
            "active"
            if state.phase
            in {
                LifecyclePhase.OPENING,
                LifecyclePhase.DISCOVERING,
                LifecyclePhase.RECONCILING,
            }
            else status
        ),
        "provider": diagnostics.provider,
        "contract": diagnostics.contract,
        "version": coordinated.version.engine.sequence,
        "requested_paths": path_state,
    }
    bus = getattr(request.app.state, "inventory_event_bus", None)
    event_state: dict[str, object] = {
        "bus_started": isinstance(bus, _EventBus),
        "connections": bus.connection_count() if isinstance(bus, _EventBus) else 0,
        "latest_event_id": bus.latest_id() if isinstance(bus, _EventBus) else 0,
    }
    response_payload = {
        "diagnostic_id": diagnostic_id,
        "inventory": inventory_state,
        "events": event_state,
    }
    LOG.warning(
        "pending folder tallies diagnostic id=%s client=%s server=%s",
        diagnostic_id,
        json.dumps(payload, separators=(",", ":"), sort_keys=True),
        json.dumps(response_payload, separators=(",", ":"), sort_keys=True),
    )
    return JSONResponse(response_payload)


# Last encoded catalog body, keyed by its ETag. Holds at most one entry: the
# revision moves on every catalog change, so older bodies are dead weight and
# a full catalog is the largest payload the server produces.
_CATALOG_BODY_CACHE: dict[str, bytes] = {}

# The engine version and the catalog are two different clocks. Every indexed
# change advances the engine version, and most of them leave the catalog's wire
# content -- a path and a logical extension per file -- exactly as it was. An
# editor save or a build touching mtimes is the ordinary case.
#
# Keying the client-facing ETag on the engine clock therefore re-sent the whole
# catalog, up to `max_files` rows, on changes the client had nothing to do with:
# the only differing byte in the response was the revision number that claimed
# it had changed. The ETag follows content identity instead, so a client
# revalidates and gets a 304.
#
# The engine clock is still useful, just as an accelerator rather than an
# identity: within one engine version the content cannot have moved, so a repeat
# poll answers from this map without assembling the catalog at all. Bounded to
# the newest entry for the same reason as the body cache.
_CATALOG_ETAG_BY_CHECKPOINT: dict[str, str] = {}

# Content identity is a hash, and the wire field is a revision, so the count of
# distinct catalogs seen is kept here. It moves once per catalog change, which
# is what `revision` has always meant to a reader.
_CATALOG_REVISION: dict[str, object] = {"identity": None, "value": 0}


def _catalog_content_identity(
    pages: tuple[tuple[CatalogRecord, ...], ...],
    status: str,
) -> str:
    """Hash exactly what the envelope carries, and nothing else.

    Over the wire a record is its path and logical extension, so size and
    mtime are deliberately absent: including them would reintroduce the
    invalidation this identity exists to remove. Runs in a worker thread with
    the immutable provider pages.
    """

    digest = hashlib.sha256()
    digest.update(status.encode())
    for page in pages:
        # One update per page rather than four per record. At 300,000 rows the
        # per-record form spent 62 ms here and this spends 41 ms, for a digest that
        # is byte-identical because the joined bytes are the same bytes in the same
        # order. The join is per page and not per catalog on purpose: a page is
        # bounded, so the transient stays bounded with it, and hashing the whole
        # catalog in one buffer measured slower as well as unbounded.
        digest.update(
            "".join(f"\x00{record.path}\x01{record.logical_extension}" for record in page).encode()
        )
    return digest.hexdigest()


def _catalog_revision_for(identity: str) -> int:
    """The number of distinct catalogs served since the process started."""

    if _CATALOG_REVISION["identity"] != identity:
        _CATALOG_REVISION["identity"] = identity
        _CATALOG_REVISION["value"] = cast(int, _CATALOG_REVISION["value"]) + 1
    return cast(int, _CATALOG_REVISION["value"])


def _catalog_status(state: IndexState) -> str:
    truncated = not state.coverage.complete and any(
        issue.code.value == "resource_budget" for issue in state.issues
    )
    return _status_from_phase(
        state.phase,
        complete=discovery_ended(state),
        truncated=truncated,
    )


def _catalog_etag(engine: EngineVersion) -> str:
    return build_scoped_etag(
        f"catalog-{engine.session}-{engine.sequence}-{engine.scope_fingerprint}-"
        f"{engine.semantic_fingerprint}"
    )


async def _catalog_checkpoint(runtime: InventoryRuntime) -> str:
    """Read the current catalog identity without traversing catalog records."""

    coordinated = await runtime.coordinator.read(ReadRequest())
    engine = coordinated.version.engine
    return _catalog_etag(engine)


def _encode_catalog(
    pages: tuple[tuple[CatalogRecord, ...], ...],
    status: str,
    revision: int,
) -> bytes:
    """Build the wire envelope and encode it. Runs in a worker thread, so it
    must touch only the immutable provider pages, never the live index."""

    envelope = {
        "complete": status in ("done", "truncated"),
        "truncated": status == "truncated",
        "revision": revision,
        "files": [
            {"p": record.path, "e": record.logical_extension} for page in pages for record in page
        ],
    }
    return json.dumps(envelope, separators=(",", ":")).encode()


async def _read_catalog(
    runtime: InventoryRuntime,
) -> tuple[tuple[tuple[CatalogRecord, ...], ...], str, EngineVersion]:
    """Assemble the complete bounded catalog from one engine version."""

    # The provider retains at most this many entries, so the complete file catalog
    # cannot exceed this bound. Asking for that bound lets the Python provider answer
    # in one scan instead of rescanning and resorting the same index for each 50k page.
    # A provider whose pages stop sooner continues them, and the assembly follows each.
    page_size = runtime.config.budget.max_files
    assembly = await assemble_catalog_pages(
        runtime.coordinator, query=CatalogQuery(query_id="catalog", max_rows=page_size)
    )
    final = assembly.final_read
    return assembly.pages, _catalog_status(final.result.state), final.version.engine


async def api_catalog(request: Request) -> Response:
    """One-shot Quick File catalog: every non-gitignored file at
    ``all-known`` scope in the minimal ``{p, e}`` shape.

    Bulk state rides a plain JSON response instead of the event
    stream because the gzip middleware compresses it (SSE frames are
    never compressed), the ETag makes refetch-after-reconnect a 304
    when nothing changed, and encoding runs off the event loop
    instead of as one synchronous dump inside the stream handler.
    Live updates arrive as ``catalog.change`` events on the existing
    stream. The server holds no shared transaction between the two: the
    browser folds deltas that arrive before the bulk payload commits into
    that payload's staged transaction (``static/catalog-feed.js``).
    A Git pin has no watcher: the payload is the recursive blob set
    and is already complete.
    """

    subject = _git_revision_subject()
    if subject is not None:
        from metabrowser.git.content_routes import git_revision_catalog

        return await git_revision_catalog(request, subject)

    require_filesystem_hooks()
    runtime = _runtime_for(request)
    checkpoint = await _catalog_checkpoint(runtime)
    known = _CATALOG_ETAG_BY_CHECKPOINT.get(checkpoint)
    if known is not None:
        if matches_if_none_match(request, known):
            return Response(status_code=304, headers={"ETag": known})
        cached = _CATALOG_BODY_CACHE.get(known)
        if cached is not None:
            return Response(
                cached,
                media_type="application/json",
                headers=etag_headers(known),
            )

    pages, status, engine = await _read_catalog(runtime)
    identity = await asyncio.to_thread(_catalog_content_identity, pages, status)
    etag = build_scoped_etag(
        f"catalog-{engine.session}-{engine.scope_fingerprint}-"
        f"{engine.semantic_fingerprint}-{identity}"
    )
    _CATALOG_ETAG_BY_CHECKPOINT.clear()
    _CATALOG_ETAG_BY_CHECKPOINT[checkpoint] = etag
    if matches_if_none_match(request, etag):
        return Response(status_code=304, headers={"ETag": etag})
    cached = _CATALOG_BODY_CACHE.get(etag)
    if cached is not None:
        return Response(cached, media_type="application/json", headers=etag_headers(etag))
    body = await asyncio.to_thread(_encode_catalog, pages, status, _catalog_revision_for(etag))
    # Reconnect storms and multiple tabs re-request the same revision; the
    # ETag turns most of those into 304s, but a client without the ETag (a
    # fresh tab) would otherwise pay the full encode again.
    _CATALOG_BODY_CACHE.clear()
    _CATALOG_BODY_CACHE[etag] = body
    return Response(
        body,
        media_type="application/json",
        headers=etag_headers(etag),
    )


async def api_index_meta(request: Request) -> Response:
    """JSON envelope. ETag is the inventory's status + indexed
    file count + walker generation, so a 304 is cheap when
    nothing has finalized since the last poll."""

    subject = _git_revision_subject()
    if subject is not None:
        from metabrowser.git.content_routes import git_revision_index_meta

        return await git_revision_index_meta(subject)

    require_filesystem_hooks()
    meta, etag = await _read_index_meta(_runtime_for(request))
    body = json.dumps(asdict(meta), separators=(",", ":")).encode()
    if matches_if_none_match(request, etag):
        return Response(status_code=304, headers={"ETag": etag})
    return Response(
        body,
        media_type="application/json",
        headers=etag_headers(etag),
    )


# ── /api/capabilities ────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class IndexObserver:
    """What ``/api/capabilities`` says of the index and its observer.

    Everything here is in a diagnostics read, which every provider answers from its
    counters, so the capabilities never wait on a projection a provider composes from the
    whole index, as ``/api/index/meta``'s suffixes and times are.
    """

    status: str
    indexed_files: int
    max_files: int
    truncated: bool
    complete: bool
    provider: str
    provider_requested: str
    provider_source: ProviderSelectionSource
    contract: str
    watch_mode: WatchMode
    watch_state: WatchState
    watch_reason: str
    issues: list[dict[str, object]]


async def _read_index_observer(
    runtime: InventoryRuntime,
) -> tuple[IndexObserver, RootOutage | None]:
    """The index and its observer from one diagnostics read, or from the coordinator's
    outage when no handle serves the root (D14), as `_read_index_meta` answers it."""

    try:
        coordinated = await runtime.coordinator.read(
            ReadRequest(queries=(DiagnosticsQuery(query_id="capabilities"),))
        )
    except InventoryUnservedError as unserved:
        outage = unserved.outage
        meta, _etag = _unserved_meta(runtime, outage, suffix_limit=0)
        return (
            IndexObserver(
                status=meta.status,
                indexed_files=meta.indexed_files,
                max_files=meta.max_files,
                truncated=meta.truncated,
                complete=meta.complete,
                provider=meta.provider,
                provider_requested=meta.provider_requested,
                provider_source=meta.provider_source,
                contract=meta.contract,
                watch_mode=meta.watch_mode,
                watch_state=meta.watch_state,
                watch_reason=meta.watch_reason,
                issues=meta.issues,
            ),
            outage,
        )
    diagnostic = coordinated.result.completed_projection("capabilities")
    if not isinstance(diagnostic, DiagnosticsProjection):
        raise TypeError("the capabilities read returned the wrong projection")
    diagnostics = diagnostic.payload
    state = coordinated.result.state
    truncated = not state.coverage.complete and any(
        issue.code.value == "resource_budget" for issue in state.issues
    )
    return (
        IndexObserver(
            status=_status_from_phase(
                state.phase, complete=discovery_ended(state), truncated=truncated
            ),
            indexed_files=diagnostics.files_indexed,
            max_files=runtime.config.budget.max_files,
            truncated=truncated,
            complete=discovery_ended(state) or truncated,
            provider=diagnostics.provider,
            provider_requested=runtime.selection.requested,
            provider_source=runtime.selection.source,
            contract=diagnostics.contract,
            watch_mode=diagnostics.watch_mode,
            watch_state=diagnostics.watch_state,
            watch_reason=diagnostics.watch_reason,
            issues=_issue_payloads(state),
        ),
        None,
    )


EventStreamStatus = Literal["live", "polling", "off"]


def _event_stream_status(
    meta: IndexMeta | IndexObserver, *, outage: RootOutage | None
) -> tuple[EventStreamStatus, str]:
    """What ``events.stream`` reports, and why.

    It is ``off`` whenever nothing observes the served root, so no filesystem change
    reaches the stream on its own: a root the coordinator left failed after its provider
    failed (D14), which no handle serves until a re-probe reopens it, and a served root
    whose observer is off (configured off, ended by the budget, or a root being reopened)
    or has failed. It is ``live`` once discovery is complete and the observer runs
    natively, and ``polling`` otherwise: the observer polls, so a change arrives as late
    as one scan, or discovery is still running, which a client follows by polling the
    index's progress, or the observer is still being installed.

    A served handle whose own walk failed still streams what it observes, so its watcher
    decides, as it does for any served root. The watcher is read through the contract's
    typed observer state (`WatchState`, `WatchMode`), never the provider's own words.
    """

    if outage is not None and outage.state.phase is LifecyclePhase.FAILED:
        return "off", "inventory-provider-failed"
    if meta.watch_state is WatchState.FAILED:
        return "off", "inventory-watch-failed"
    if meta.watch_state is WatchState.OFF:
        return "off", "inventory-watch-off"
    if not meta.complete:
        return "polling", "inventory-walker-active"
    if meta.watch_state is WatchState.RUNNING and meta.watch_mode is WatchMode.NATIVE:
        return "live", "inventory-done+watch-native"
    if meta.watch_mode is WatchMode.POLLING:
        return "polling", "inventory-done+watch-polling"
    return "polling", "inventory-watch-starting"


async def api_capabilities(request: Request) -> JSONResponse:
    """Return watcher status, index summary, and the content-trust block."""

    subject = _git_revision_subject()
    if subject is not None:
        from metabrowser.git.content_routes import git_revision_capabilities

        return await git_revision_capabilities(subject)

    require_filesystem_hooks()
    runtime = _runtime_for(request)
    meta, outage = await _read_index_observer(runtime)

    # The contract's typed observer state (`WatchState`, `WatchMode`), never the
    # provider's own words, which `reason` only displays.
    backends_payload = [
        {
            "prefix": ".",
            "mode": meta.watch_mode.value,
            "reason": meta.watch_reason,
            "state": meta.watch_state.value,
        }
    ]

    stream_status, stream_reason = _event_stream_status(meta, outage=outage)

    payload = {
        "backends": backends_payload,
        "index": {
            "status": meta.status,
            "complete": meta.complete,
            "indexed_files": meta.indexed_files,
            "max_files": meta.max_files,
            "truncated": meta.truncated,
            "provider": meta.provider,
            "provider_requested": meta.provider_requested,
            "provider_source": meta.provider_source,
            "contract": meta.contract,
            "issues": meta.issues,
        },
        "events": {
            "stream": stream_status,
            "reason": stream_reason,
        },
        "capabilities": get_capabilities().as_wire(),
    }
    return JSONResponse(payload)


# ── Registration helper ──────────────────────────────────────


def add_inventory_routes(app: Starlette) -> None:
    """Register the inventory-plane routes onto an existing
    Starlette app. Called from
    :mod:`metabrowser.proc_browser` once at module-load
    time."""

    app.routes.extend(
        [
            Route("/api/events", api_events),
            Route("/api/events/watch", api_events_watch, methods=["POST"]),
            Route("/api/catalog", api_catalog),
            Route("/api/index/progress", api_index_progress),
            Route(
                "/api/diagnostics/pending-tallies",
                api_pending_tally_diagnostic,
                methods=["POST"],
            ),
            Route("/api/index/meta", api_index_meta),
            Route("/api/capabilities", api_capabilities),
        ]
    )


# ── Test-only SSE parser ─────────────────────────────────────


def parse_sse_frames(blob: bytes | str) -> Iterator[dict[str, str]]:
    """Parse a chunk of SSE wire bytes into ``{event, id, data}``
    dicts. The browser's EventSource handles this natively;
    server-side tests use this helper to drain a streamed
    response.

    Comment frames (``: heartbeat\\n\\n``) are surfaced as a
    record with ``event="comment"`` so tests can assert
    heartbeat cadence without depending on the parser to silently
    eat them.
    """

    text = blob.decode("utf-8", errors="replace") if isinstance(blob, bytes) else blob
    for raw_record in text.split("\n\n"):
        record = raw_record.strip("\n")
        if not record:
            continue
        if record.startswith(":"):
            yield {"event": "comment", "id": "", "data": record.lstrip(": ")}
            continue
        out = {"event": "message", "id": "", "data": ""}
        data_lines: list[str] = []
        for line in record.split("\n"):
            if line.startswith("event: "):
                out["event"] = line[len("event: ") :]
            elif line.startswith("id: "):
                out["id"] = line[len("id: ") :]
            elif line.startswith("data: "):
                data_lines.append(line[len("data: ") :])
        out["data"] = "\n".join(data_lines)
        yield out
