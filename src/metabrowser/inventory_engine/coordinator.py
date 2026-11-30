"""Provider-neutral inventory lifecycle and host-state composition.

The coordinator is the sole application owner of an opened inventory handle. It
serializes root replacement with reads and host-overlay updates, converts provider
changes into one bounded resumable host stream, and joins sparse decorations only onto
entries returned by a query.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from collections import deque
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from metabrowser.inventory_engine.contract import (
    MAX_CHANGE_PATHS,
    MAX_ISSUE_DETAIL_BYTES,
    CatalogProjection,
    ChangeBatch,
    ChangeCursor,
    Coverage,
    CoverageReason,
    DirectoryProjection,
    EngineVersion,
    EntryProjection,
    FilteredTreeProjection,
    Freshness,
    IndexState,
    InventoryBackend,
    InventoryClosedError,
    InventoryConfig,
    InventoryContractError,
    InventoryEntry,
    InventoryHandle,
    InventoryIssue,
    IssueCode,
    LifecyclePhase,
    PriorityRequest,
    ProviderFailureError,
    QueryKind,
    ReadRequest,
    ReadResult,
    RefreshReceipt,
    RefreshRequest,
    WorkCounters,
)
from metabrowser.inventory_engine.overlay import (
    EMPTY_DECORATION,
    InventoryDecoration,
    InventoryDecorationPatch,
    InventoryOverlay,
    OverlaySnapshot,
)
from metabrowser.source import (
    RepositorySubject,
    RepositorySubjectKind,
    UnsupportedSourceCapabilityError,
)

LOG = logging.getLogger(__name__)

_DECORATED_QUERY_KINDS = frozenset(
    {
        QueryKind.ENTRY,
        QueryKind.DIRECTORY,
        QueryKind.FILTERED_TREE,
        QueryKind.RECENT,
    }
)


class InventoryNotOpenError(InventoryContractError):
    """The coordinator has not opened its first served root."""


# How long the change relay holds a batch whose freshness is `reconciling`, with every
# batch after it, waiting for freshness to settle before it publishes them as one host
# change (D8 in docs/project/architecture/arch-inventory-provider.md). A provider may
# commit a refresh's state transition as a version of its own; fdu's three commits for
# one refresh arrived within one 250 ms poll of its change thread in the spike
# (explorations/fdu-provider-spike/README.md), so the hold matches that poll. It is also
# the most a provider that stays `reconciling`, as the Python provider does while its
# watcher starts, delays each change.
RECONCILING_HOLD_S = 0.25

# How long `refresh()` waits for the change relay to publish its receipt's version
# before it fails (R27). This is a liveness bound for a provider whose change stream
# never delivers the version its receipt named, not a latency target: a relay that
# delivers answers within the provider's own commit latency plus one reconciling hold.
REFRESH_PUBLICATION_TIMEOUT_S = 5.0


# Recovery after a provider failure (D14 in
# docs/project/architecture/arch-inventory-provider.md). The supervisor waits this long
# for operations on the failed handle to finish, and then this long for the handle to
# close: a poisoned native root may never join, and an abandoned close is logged and
# left to finish on its own rather than holding the root closed. Both match the
# refresh-publication bound's order, seconds, because nothing served the root meanwhile.
RECOVERY_DRAIN_TIMEOUT_S = 2.0
RECOVERY_CLOSE_TIMEOUT_S = 2.0
# The delay before each reopen attempt; their count is the cap, after which the root is
# left failed until it is opened again. The first attempt is immediate, because most
# failures are of the handle rather than the root; the later ones give a transient cause
# (a watch limit, a busy volume) time to clear.
RECOVERY_ATTEMPT_DELAYS_S = (0.0, 0.5, 2.0)


class InventoryPublicationError(InventoryContractError):
    """The change relay did not publish a refresh receipt's version.

    The refresh itself was applied; what failed is the host's read-your-writes promise,
    because the relay stopped or its provider's change stream never reached the
    receipt's version within `REFRESH_PUBLICATION_TIMEOUT_S`.
    """


class InventoryConsistencyError(InventoryContractError):
    """A provider returned mutually inconsistent values in one coherent read."""


def _require_same_provider_identity(
    current: EngineVersion,
    observed: EngineVersion,
) -> None:
    """Reject identity drift from one opened provider handle."""

    if observed.session != current.session:
        raise InventoryConsistencyError("an opened inventory handle changed provider session")
    if (
        observed.scope_fingerprint != current.scope_fingerprint
        or observed.semantic_fingerprint != current.semantic_fingerprint
    ):
        raise InventoryConsistencyError("an opened inventory handle changed provider fingerprints")


# The phases in which an opened root's first discovery has not ended. The host records
# the first state outside them (`DiscoveryRecord`), and the engine harness
# (`devtools/bench_engine.py`) waits for the same, so the two layers time one thing.
DISCOVERY_PHASES: frozenset[LifecyclePhase] = frozenset(
    {LifecyclePhase.OPENING, LifecyclePhase.DISCOVERING}
)


@dataclass(frozen=True, slots=True)
class DiscoveryRecord:
    """When the served root's first discovery ended, as the host first observed it.

    The host times its own call to the backend's ``open()`` and the arrival, through a
    read or a change batch, of the first provider state outside `DISCOVERY_PHASES`, so
    every provider's discovery has one definition and no provider has to report it.
    ``elapsed_ns`` starts when ``open()`` returns, because a provider discovers after
    that, and ``open_ns`` is the time ``open()`` itself took.
    """

    open_ns: int
    elapsed_ns: int
    state: IndexState


@dataclass(frozen=True, slots=True)
class HostVersion:
    """Cache identity for provider facts plus host-owned decorations."""

    engine: EngineVersion
    overlay_revision: int

    def __post_init__(self) -> None:
        if self.overlay_revision < 0:
            raise ValueError("overlay_revision must be nonnegative")


@dataclass(frozen=True, slots=True)
class HostCursor:
    """Resume point in one coordinator root session's ordered change stream."""

    session: str
    sequence: int

    def __post_init__(self) -> None:
        if not self.session:
            raise ValueError("session must not be empty")
        if self.sequence < 0:
            raise ValueError("sequence must be nonnegative")


@dataclass(frozen=True, slots=True)
class DecoratedInventoryEntry:
    """One provider entry paired with its Metabrowser-owned decoration."""

    facts: InventoryEntry
    decoration: InventoryDecoration = field(default_factory=InventoryDecoration)


@dataclass(frozen=True, slots=True)
class CoordinatedRead:
    """One provider read joined with one sparse-overlay observation boundary."""

    result: ReadResult
    version: HostVersion
    cursor: HostCursor
    entries: Mapping[str, DecoratedInventoryEntry]
    decorations: Mapping[str, InventoryDecoration]

    def __post_init__(self) -> None:
        if self.version.engine != self.result.version:
            raise ValueError("host and provider versions must describe the same read")
        if any(path != entry.facts.path for path, entry in self.entries.items()):
            raise ValueError("decorated-entry keys must match provider paths")


class InventoryReadSession:
    """Pin a root and sparse overlay without serializing provider I/O."""

    def __init__(self, coordinator: InventoryCoordinator, handle: InventoryHandle) -> None:
        # Constructed under the coordinator lock; the operation lease keeps this root
        # alive, while the immutable sparse snapshot pins only host-owned state.
        self._coordinator = coordinator
        self._handle = handle
        self._overlay = coordinator._overlay.snapshot(None)
        self._cursor = coordinator._current_host_cursor_locked()
        self._active = True

    async def read(
        self,
        request: ReadRequest,
        *,
        include_catalog_decorations: bool = False,
    ) -> CoordinatedRead:
        """Read against this root and the session's retained host observation."""

        if not self._active:
            raise RuntimeError("the inventory read session is no longer active")
        result = await self._coordinator._provider_call(self._handle, self._handle.read(request))
        async with self._coordinator._lock:
            if self._handle is not self._coordinator._handle:
                raise InventoryConsistencyError("the served root changed during a read session")
            return self._coordinator._compose_read_locked(
                result,
                include_catalog_decorations=include_catalog_decorations,
                overlay=self._overlay,
                cursor=self._cursor,
            )

    def _finish(self) -> None:
        self._active = False


@dataclass(frozen=True, slots=True)
class HostChange:
    """Bounded invalidation in the coordinator's host ordering."""

    cursor: HostCursor
    version: HostVersion
    state: IndexState
    dirty_paths: tuple[str, ...] = ()
    non_file_paths: tuple[str, ...] = ()
    dirty_queries: frozenset[QueryKind] = frozenset()
    all_dirty: bool = False
    reset: bool = False
    facts_changed: bool = False
    work: WorkCounters = field(default_factory=WorkCounters)

    def __post_init__(self) -> None:
        if self.all_dirty and (self.dirty_paths or self.non_file_paths):
            raise ValueError("all_dirty replaces individual dirty paths")
        if self.reset and (
            self.all_dirty or self.dirty_paths or self.non_file_paths or self.dirty_queries
        ):
            raise ValueError("reset replaces dirty paths and projections")
        if len(self.dirty_paths) > MAX_CHANGE_PATHS:
            raise ValueError(f"a host change accepts at most {MAX_CHANGE_PATHS} dirty paths")
        dirty_path_set = set(self.dirty_paths)
        if len(self.dirty_paths) != len(dirty_path_set):
            raise ValueError("host-change dirty paths must be unique")
        non_file_path_set = set(self.non_file_paths)
        if len(self.non_file_paths) != len(non_file_path_set):
            raise ValueError("host-change non-file paths must be unique")
        if not non_file_path_set.issubset(dirty_path_set):
            raise ValueError("host-change non-file paths must also be dirty paths")


type InvalidationListener = Callable[[HostChange], None]


def _sum_work(items: tuple[WorkCounters, ...]) -> WorkCounters:
    return WorkCounters(
        observations=sum(item.observations for item in items),
        unchanged=sum(item.unchanged for item in items),
        stale=sum(item.stale for item in items),
        resource_refused=sum(item.resource_refused for item in items),
        rows_visited=sum(item.rows_visited for item in items),
        rows_returned=sum(item.rows_returned for item in items),
        maintained_index_work=sum(item.maintained_index_work for item in items),
        commits_visited=sum(item.commits_visited for item in items),
        commits_returned=sum(item.commits_returned for item in items),
        directories_read=sum(item.directories_read for item in items),
        entries_visited=sum(item.entries_visited for item in items),
        files_visited=sum(item.files_visited for item in items),
        bytes_visited=sum(item.bytes_visited for item in items),
    )


def _reset_from(change: HostChange) -> HostChange:
    return HostChange(
        cursor=change.cursor,
        version=change.version,
        state=change.state,
        reset=True,
        facts_changed=change.facts_changed,
        work=change.work,
    )


def _provider_reset_from(batch: ChangeBatch) -> ChangeBatch:
    return ChangeBatch(
        cursor=batch.cursor,
        version=batch.version,
        state=batch.state,
        reset=True,
        work=batch.work,
    )


async def _drain_provider_operation_on_cancel[T](operation: Awaitable[T]) -> T:
    """Keep a cancelled caller accounted for until provider work has stopped."""

    task = asyncio.ensure_future(operation)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:
            LOG.debug(
                "inventory provider operation failed while its cancelled caller drained it",
                exc_info=True,
            )
        raise


class InventoryCoordinator:
    """Own and compose exactly one opened inventory handle at a time."""

    def __init__(
        self,
        *,
        backend: InventoryBackend,
        config: InventoryConfig,
        overlay: InventoryOverlay | None = None,
    ) -> None:
        self._backend = backend
        self._config = config
        self._overlay = overlay if overlay is not None else InventoryOverlay()
        self._lock = asyncio.Lock()
        self._condition = asyncio.Condition(self._lock)
        self._handle: InventoryHandle | None = None
        self._root: Path | None = None
        self._engine_version: EngineVersion | None = None
        self._engine_cursor: ChangeCursor | None = None
        self._state: IndexState | None = None
        self._relay_task: asyncio.Task[None] | None = None
        # The newest provider sequence the relay has published as a host change, and
        # an event set and replaced at each publication or relay exit, which
        # `refresh()` waits on. Reads also advance `_engine_version`, so it cannot
        # stand for what the change stream has published.
        self._published_sequence = -1
        self._publication = asyncio.Event()
        # The supervisor that replaces a failed handle (D14), and the failure that ended
        # recovery when every reopen attempt failed; reads raise it until the root opens
        # again.
        self._recovery_task: asyncio.Task[None] | None = None
        self._failure: ProviderFailureError | None = None
        self._abandoned_closes: set[asyncio.Future[None]] = set()
        self._host_session: str | None = None
        self._host_sequence = 0
        self._history: deque[HostChange] = deque(maxlen=config.change_queue_size)
        self._subscribers: set[asyncio.Queue[HostChange | None]] = set()
        self._listeners: set[InvalidationListener] = set()
        self._active_operations = 0
        self._transitioning = False
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None
        # When the open handle's `open()` returned, monotonic, and how long it took;
        # `_note_discovery_locked` turns them into `_discovery`.
        self._opened_at_ns: int | None = None
        self._open_ns = 0
        self._discovery: DiscoveryRecord | None = None

    async def open(self, root: Path) -> HostVersion:
        """Open the first root, or atomically replace the currently served root."""

        canonical_root = await asyncio.to_thread(root.resolve)
        published: HostChange | None = None
        async with self._condition:
            await self._wait_for_transition_locked()
            self._ensure_not_closed_locked()
            if self._handle is not None and canonical_root == self._root:
                return self._current_host_version_locked()
            self._transitioning = True
            try:
                await self._wait_for_operations_locked()
                published = await self._replace_root_locked(canonical_root)
                version = published.version
            finally:
                self._transitioning = False
                self._condition.notify_all()
        self._notify_listeners(published)
        return version

    async def replace_root(self, root: Path) -> HostVersion:
        """Close the old root completely before making the replacement visible."""

        return await self.open(root)

    async def open_subject(self, subject: RepositorySubject) -> HostVersion:
        """Open inventory for a subject that can navigate and index.

        Filesystem subjects reuse :meth:`open`. A Git pin has those
        capabilities without a host path: the walker stays closed and Git
        routes own the complete-at-once index.
        """

        subject.capabilities.require("index")
        subject.capabilities.require("navigation")
        root = subject.filesystem_root
        if root is not None:
            return await self.open(root)
        if subject.kind != RepositorySubjectKind.git_revision.value:
            raise UnsupportedSourceCapabilityError("filesystem")
        async with self._condition:
            await self._wait_for_transition_locked()
            self._ensure_not_closed_locked()
            if self._handle is not None:
                raise InventoryConsistencyError(
                    "a Git revision pin cannot open while a filesystem inventory is open"
                )
            return HostVersion(
                engine=EngineVersion(
                    session=f"git-revision:{subject.identity}",
                    sequence=0,
                    scope_fingerprint=subject.identity,
                    semantic_fingerprint=RepositorySubjectKind.git_revision.value,
                ),
                overlay_revision=self._overlay.snapshot().revision,
            )

    async def read(
        self,
        request: ReadRequest,
        *,
        include_catalog_decorations: bool = False,
    ) -> CoordinatedRead:
        """Run one coherent provider read and join requested host decorations.

        Entry-bearing projections always receive their sparse overlay. Recent records
        contain only file facts and do not consume decorations. Catalog
        projections carry identities rather than entries, so their decorations are
        joined only for the activity tracker that consumes them. Bulk catalog delivery
        leaves this false and therefore performs no O(catalog) work on the event loop.
        """

        handle = await self._begin_operation()
        try:
            result = await self._provider_call(handle, handle.read(request))
            async with self._lock:
                if handle is not self._handle:
                    raise InventoryConsistencyError(
                        "the served root changed during a coordinated read"
                    )
                return self._compose_read_locked(
                    result,
                    include_catalog_decorations=include_catalog_decorations,
                )
        finally:
            await asyncio.shield(self._end_operation())

    @contextlib.asynccontextmanager
    async def read_session(self) -> AsyncGenerator[InventoryReadSession]:
        """Lease one root and snapshot the sparse overlay for a page assembly.

        Callers pin provider pages to the first engine version and retry if it expires.
        Host publication and other operations continue while provider I/O is awaited;
        only root replacement and shutdown wait for this session to finish.
        """

        handle = await self._begin_operation()
        session: InventoryReadSession | None = None
        try:
            async with self._lock:
                session = InventoryReadSession(self, handle)
            yield session
        finally:
            if session is not None:
                session._finish()
            await asyncio.shield(self._end_operation())

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        """Forward verified filesystem hints and return once the host has published them.

        The receipt returns only after the change relay has published a host change at
        or past the receipt's version, so a read, checkpoint, or change subscription
        that follows sees the refresh (R27). The wait fails fast with
        `InventoryPublicationError` if the relay has stopped, and after
        `REFRESH_PUBLICATION_TIMEOUT_S` if it never reaches the version.
        """

        handle = await self._begin_operation()
        try:
            receipt = await self._provider_call(handle, handle.refresh(request))
            receipt_paths = frozenset((*receipt.accepted_paths, *receipt.rejected_paths))
            if receipt_paths != frozenset(request.paths):
                raise InventoryConsistencyError(
                    "the provider refresh receipt did not account for every requested path"
                )
            async with self._lock:
                if handle is not self._handle:
                    raise InventoryConsistencyError(
                        "the served root changed during a coordinated refresh"
                    )
                current = self._require_engine_version_locked()
                _require_same_provider_identity(current, receipt.version)
            await self._await_publication(handle, receipt.version)
            return receipt
        finally:
            await asyncio.shield(self._end_operation())

    async def _await_publication(self, handle: InventoryHandle, version: EngineVersion) -> None:
        """Wait until the relay for *handle* has published *version* as a host change."""

        try:
            async with asyncio.timeout(REFRESH_PUBLICATION_TIMEOUT_S):
                while True:
                    if handle is not self._handle:
                        raise InventoryConsistencyError(
                            "the served root changed during a coordinated refresh"
                        )
                    if self._published_sequence >= version.sequence:
                        return
                    relay = self._relay_task
                    if relay is None or relay.done():
                        raise InventoryPublicationError(
                            "the inventory change relay stopped before it published "
                            "the refresh receipt's version"
                        )
                    # No await separates the checks above from taking this event, so
                    # a publication cannot fall between them.
                    await self._publication.wait()
        except TimeoutError as error:
            raise InventoryPublicationError(
                "the inventory change relay did not publish the refresh receipt's version "
                f"within {REFRESH_PUBLICATION_TIMEOUT_S} s"
            ) from error

    async def _provider_call[T](self, handle: InventoryHandle, operation: Awaitable[T]) -> T:
        """Await one provider command, and start recovery if it reports the root failed."""

        try:
            return await _drain_provider_operation_on_cancel(operation)
        except ProviderFailureError as error:
            self._request_recovery(handle, error)
            raise

    def _signal_publication(self) -> None:
        event, self._publication = self._publication, asyncio.Event()
        event.set()

    async def prioritize(self, request: PriorityRequest) -> None:
        """Forward bounded interactive-priority hints to the opened handle."""

        handle = await self._begin_operation()
        try:
            await self._provider_call(handle, handle.prioritize(request))
        finally:
            await asyncio.shield(self._end_operation())

    async def replace_decoration(
        self,
        path: str,
        decoration: InventoryDecoration | None,
    ) -> HostVersion:
        """Replace one sparse decoration in host event order."""

        return await self.replace_decorations({path: decoration})

    async def replace_decorations(
        self,
        replacements: Mapping[str, InventoryDecoration | None],
    ) -> HostVersion:
        """Atomically update decorations and publish at most one host change."""

        published: HostChange | None
        async with self._condition:
            await self._wait_for_transition_locked()
            self._require_handle_locked()
            version, published = self._replace_decorations_locked(replacements)
        if published is not None:
            self._notify_listeners(published)
        return version

    async def patch_decorations(
        self,
        patches: Mapping[str, InventoryDecorationPatch],
    ) -> HostVersion:
        """Atomically merge feature-owned fields and publish one host change."""

        published: HostChange | None
        async with self._condition:
            await self._wait_for_transition_locked()
            self._require_handle_locked()
            before = self._overlay.snapshot(patches)
            replacements = {
                path: patch.apply(before.decorations.get(path, EMPTY_DECORATION))
                for path, patch in patches.items()
            }
            version, published = self._replace_decorations_locked(replacements)
        if published is not None:
            self._notify_listeners(published)
        return version

    def _replace_decorations_locked(
        self,
        replacements: Mapping[str, InventoryDecoration | None],
    ) -> tuple[HostVersion, HostChange | None]:
        before = self._overlay.snapshot(replacements)
        changed_paths = tuple(
            path
            for path, requested in replacements.items()
            if before.decorations.get(path, EMPTY_DECORATION)
            != (requested if requested is not None else EMPTY_DECORATION)
        )
        revision = self._overlay.replace_many(replacements)
        published: HostChange | None = None
        if changed_paths:
            all_dirty = len(changed_paths) > MAX_CHANGE_PATHS
            published = self._new_host_change_locked(
                version=HostVersion(
                    engine=self._require_engine_version_locked(),
                    overlay_revision=revision,
                ),
                state=self._require_state_locked(),
                dirty_paths=() if all_dirty else changed_paths,
                dirty_queries=_DECORATED_QUERY_KINDS,
                all_dirty=all_dirty,
            )
            self._publish_locked(published)
        return (
            HostVersion(
                engine=self._require_engine_version_locked(),
                overlay_revision=revision,
            ),
            published,
        )

    def discovery(self) -> DiscoveryRecord | None:
        """The served root's first discovery, once it has ended; None until then."""

        return self._discovery

    def changes(self, *, after: HostCursor | None) -> AsyncGenerator[HostChange]:
        """Yield resumable bounded host invalidations after *after*."""

        return self._changes(after=after)

    async def checkpoint(self) -> tuple[HostCursor, HostVersion, IndexState]:
        """Return the current host change checkpoint and diagnostic state."""

        async with self._condition:
            await self._wait_for_transition_locked()
            self._require_served_locked()
            return (
                self._current_host_cursor_locked(),
                self._current_host_version_locked(),
                self._require_state_locked(),
            )

    def add_invalidation_listener(self, listener: InvalidationListener) -> Callable[[], None]:
        """Register a synchronous cache-invalidation listener.

        The returned callback removes the listener. Listener failures are isolated and
        logged so one response cache cannot stop inventory change delivery.
        """

        self._listeners.add(listener)

        def remove() -> None:
            self._listeners.discard(listener)

        return remove

    async def close(self) -> None:
        """Cancel and join all work, close the handle, and end subscriptions."""

        task = self._close_task
        if task is None:
            self._closed = True
            task = asyncio.create_task(
                self._close_owned_handle(), name="metabrowser-inventory-coordinator-close"
            )
            self._close_task = task
        # Shutdown belongs to the coordinator, not whichever request first called
        # close. Every caller joins it, even after another caller was cancelled.
        await asyncio.shield(task)
        recovery = self._recovery_task
        if recovery is not None:
            # A supervisor still waiting for the lock sees the coordinator closed and
            # returns without reopening.
            await asyncio.shield(recovery)

    async def _close_owned_handle(self) -> None:
        """Drain active operations and release provider ownership exactly once."""

        async with self._condition:
            # Wake a recovery supervisor backing off between reopen attempts, so it sees
            # the coordinator closed and ends instead of finishing its wait.
            self._condition.notify_all()
            await self._wait_for_transition_locked()
            self._transitioning = True
            try:
                await self._wait_for_operations_locked()
                await self._stop_handle_locked()
                for queue in tuple(self._subscribers):
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait(None)
                self._history.clear()
            finally:
                self._transitioning = False
                self._condition.notify_all()

    async def _replace_root_locked(self, root: Path, *, keep_overlay: bool = False) -> HostChange:
        await self._stop_handle_locked()
        if not keep_overlay:
            self._overlay.clear()
        self._root = None
        self._engine_version = None
        self._engine_cursor = None
        self._state = None
        self._opened_at_ns = None
        self._discovery = None

        open_started_ns = time.monotonic_ns()
        handle = await self._backend.open(root, self._config)
        opened_at_ns = time.monotonic_ns()
        try:
            initial = await handle.read(ReadRequest())
        except BaseException:
            await handle.close()
            raise

        self._handle = handle
        self._root = root
        self._failure = None
        self._engine_version = initial.version
        self._engine_cursor = initial.cursor
        self._state = initial.state
        self._opened_at_ns = opened_at_ns
        self._open_ns = opened_at_ns - open_started_ns
        self._note_discovery_locked(initial.state)
        self._published_sequence = initial.version.sequence
        self._host_session = uuid.uuid4().hex
        self._host_sequence = 0
        self._history.clear()
        published = self._new_host_change_locked(
            version=HostVersion(
                engine=initial.version,
                overlay_revision=self._overlay.snapshot().revision,
            ),
            state=initial.state,
            reset=True,
            facts_changed=True,
            work=initial.work,
        )
        self._publish_locked(published)
        self._relay_task = asyncio.create_task(
            self._run_change_relay(handle, initial.cursor),
            name="metabrowser-inventory-change-relay",
        )
        return published

    async def _stop_handle_locked(self) -> None:
        relay = self._relay_task
        self._relay_task = None
        if relay is not None and not relay.done():
            relay.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await relay
        elif relay is not None:
            try:
                relay.result()
            except asyncio.CancelledError:
                pass
            except Exception:
                # The running relay logs failures at ERROR before publishing its
                # recovery reset. Retrieval here is cleanup accounting only.
                LOG.debug("joined failed inventory change relay", exc_info=True)

        handle = self._handle
        self._handle = None
        if handle is not None:
            await handle.close()

    async def _run_change_relay(
        self,
        handle: InventoryHandle,
        after: ChangeCursor,
    ) -> None:
        queue: asyncio.Queue[ChangeBatch | None] = asyncio.Queue(
            maxsize=self._config.change_queue_size
        )
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self._pump_provider_changes(handle, after, queue))
                tasks.create_task(
                    self._dispatch_provider_changes(
                        handle,
                        queue,
                        after_sequence=after.sequence,
                    )
                )
        except (asyncio.CancelledError, KeyboardInterrupt, SystemExit):
            raise
        except BaseException as error:
            # `BaseException`, because a native panic is one, and the TaskGroup raises a
            # failed child as a `BaseExceptionGroup`, which `except Exception` misses.
            # Recovery runs in its own task: reopening from here would cancel and await
            # this relay itself.
            LOG.error("inventory provider change relay failed", exc_info=error)
            self._request_recovery(handle, error)
        finally:
            # A refresh waiting on this relay fails fast once it has stopped.
            self._signal_publication()

    @staticmethod
    async def _pump_provider_changes(
        handle: InventoryHandle,
        after: ChangeCursor,
        queue: asyncio.Queue[ChangeBatch | None],
    ) -> None:
        completed = False
        try:
            async for batch in handle.changes(after=after):
                if queue.full():
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait(_provider_reset_from(batch))
                else:
                    queue.put_nowait(batch)
            completed = True
        finally:
            task = asyncio.current_task()
            if task is not None and task.cancelling():
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
            else:
                await queue.put(None)
        if completed:
            raise RuntimeError("inventory provider change stream ended before handle close")

    async def _dispatch_provider_changes(
        self,
        handle: InventoryHandle,
        queue: asyncio.Queue[ChangeBatch | None],
        *,
        after_sequence: int,
    ) -> None:
        previous_sequence = after_sequence
        while True:
            first = await queue.get()
            if first is None:
                return
            await asyncio.sleep(0)
            batches = [first]
            ended = self._take_ready_batches(queue, batches)
            if not ended:
                ended = await self._hold_reconciling_batches(queue, batches)
            for batch in batches:
                if batch.version.sequence <= previous_sequence:
                    raise InventoryConsistencyError(
                        "provider change batches must have strictly increasing sequences"
                    )
                previous_sequence = batch.version.sequence
            await self._publish_provider_batches(handle, tuple(batches))
            if ended:
                return

    @staticmethod
    def _take_ready_batches(
        queue: asyncio.Queue[ChangeBatch | None], batches: list[ChangeBatch]
    ) -> bool:
        """Append every batch already queued; true when the stream's end was among them."""

        while True:
            try:
                batch = queue.get_nowait()
            except asyncio.QueueEmpty:
                return False
            if batch is None:
                return True
            batches.append(batch)

    @classmethod
    async def _hold_reconciling_batches(
        cls, queue: asyncio.Queue[ChangeBatch | None], batches: list[ChangeBatch]
    ) -> bool:
        """Hold a transient `reconciling` freshness until it settles, within a bound (D8).

        While the newest batch reports `reconciling`, every batch that follows joins
        the held group, so a provider that commits a refresh's state transition before
        its data publishes one host change at the settled version. The hold ends when
        freshness settles or after `RECONCILING_HOLD_S`; true when the stream ended.
        """

        loop = asyncio.get_running_loop()
        deadline = loop.time() + RECONCILING_HOLD_S
        while batches[-1].state.freshness is Freshness.RECONCILING:
            remaining = deadline - loop.time()
            if remaining <= 0:
                return False
            try:
                async with asyncio.timeout(remaining):
                    batch = await queue.get()
            except TimeoutError:
                return False
            if batch is None:
                return True
            batches.append(batch)
            if cls._take_ready_batches(queue, batches):
                return True
        return False

    async def _publish_provider_batches(
        self,
        handle: InventoryHandle,
        batches: tuple[ChangeBatch, ...],
    ) -> None:
        published: HostChange | None = None
        async with self._lock:
            if handle is not self._handle or self._closed:
                return
            current = self._require_engine_version_locked()
            for batch in batches:
                _require_same_provider_identity(current, batch.version)
            merged = self._merge_provider_batches(batches)
            self._published_sequence = max(self._published_sequence, merged.version.sequence)
            if merged.version.sequence >= current.sequence:
                self._engine_version = merged.version
                self._engine_cursor = merged.cursor
                self._state = merged.state
                self._note_discovery_locked(merged.state)
            published = self._new_host_change_locked(
                version=self._current_host_version_locked(),
                state=self._require_state_locked(),
                dirty_paths=merged.dirty_paths,
                non_file_paths=merged.non_file_paths,
                dirty_queries=merged.dirty_queries,
                all_dirty=merged.all_dirty,
                reset=merged.reset,
                facts_changed=bool(merged.dirty_paths) or merged.all_dirty or merged.reset,
                work=merged.work,
            )
            self._publish_locked(published)
            self._signal_publication()
        self._notify_listeners(published)

    def _request_recovery(self, handle: InventoryHandle, cause: BaseException) -> None:
        """Start the supervisor for *handle*, once, unless it is no longer served."""

        if self._closed or handle is not self._handle:
            return
        # A relay failure arrives wrapped by its TaskGroup; name the failure itself.
        while isinstance(cause, BaseExceptionGroup) and len(cause.exceptions) == 1:
            cause = cause.exceptions[0]
        task = self._recovery_task
        if task is not None and not task.done():
            return
        self._recovery_task = asyncio.create_task(
            self._recover(handle, cause), name="metabrowser-inventory-recovery"
        )

    async def _recover(self, failed: InventoryHandle, cause: BaseException) -> None:
        """Replace a failed handle: drain, close with a bound, reopen up to the cap (D14).

        Each successful reopen publishes a host reset in a new host session, keeping the
        root's decorations. When every attempt fails, the root is left failed: the
        coordinator publishes a reset whose state is `failed` with a `provider_failure`
        issue, and reads raise `ProviderFailureError` until the root is opened again.
        """

        async with self._condition:
            await self._wait_for_transition_locked()
            root = self._root
            if self._closed or failed is not self._handle or root is None:
                return
            self._transitioning = True
            try:
                await self._drain_operations_locked()
                last_version = self._require_engine_version_locked()
                last_state = self._require_state_locked()
                await self._stop_failed_handle_locked()
                last_error = cause
                for attempt, delay in enumerate(RECOVERY_ATTEMPT_DELAYS_S, start=1):
                    if delay:
                        # Waiting on the condition releases the lock, so a close or a
                        # checkpoint is not held behind the backoff.
                        with contextlib.suppress(TimeoutError):
                            async with asyncio.timeout(delay):
                                await self._condition.wait()
                    if self._closed:
                        return
                    try:
                        published = await self._replace_root_locked(root, keep_overlay=True)
                    except (asyncio.CancelledError, KeyboardInterrupt, SystemExit):
                        raise
                    except BaseException as error:
                        last_error = error
                        LOG.error(
                            "inventory provider reopen attempt %d of %d failed",
                            attempt,
                            len(RECOVERY_ATTEMPT_DELAYS_S),
                            exc_info=error,
                        )
                    else:
                        LOG.warning(
                            "inventory provider recovered after %s on attempt %d",
                            type(cause).__name__,
                            attempt,
                        )
                        break
                else:
                    published = self._fail_locked(root, last_version, last_state, last_error)
            finally:
                self._transitioning = False
                self._condition.notify_all()
        self._notify_listeners(published)

    async def _drain_operations_locked(self) -> None:
        """Wait a bounded time for operations on the failed handle to finish."""

        try:
            async with asyncio.timeout(RECOVERY_DRAIN_TIMEOUT_S):
                await self._wait_for_operations_locked()
        except TimeoutError:
            LOG.warning(
                "inventory recovery proceeded with %d operation(s) still on the failed handle",
                self._active_operations,
            )

    async def _stop_failed_handle_locked(self) -> None:
        """Stop the relay and close the failed handle, abandoning a close that hangs."""

        relay = self._relay_task
        self._relay_task = None
        if relay is not None and not relay.done():
            relay.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await relay
        handle = self._handle
        self._handle = None
        if handle is None:
            return
        closing = asyncio.ensure_future(handle.close())
        try:
            async with asyncio.timeout(RECOVERY_CLOSE_TIMEOUT_S):
                await asyncio.shield(closing)
        except TimeoutError:
            LOG.error(
                "the failed inventory handle did not close within %s s; abandoning it",
                RECOVERY_CLOSE_TIMEOUT_S,
            )
            self._abandoned_closes.add(closing)
            closing.add_done_callback(self._abandoned_close_done)
        except (asyncio.CancelledError, KeyboardInterrupt, SystemExit):
            raise
        except BaseException as error:
            LOG.warning("the failed inventory handle raised while closing", exc_info=error)

    def _abandoned_close_done(self, closing: asyncio.Future[None]) -> None:
        self._abandoned_closes.discard(closing)
        if not closing.cancelled() and (error := closing.exception()) is not None:
            LOG.warning("an abandoned inventory handle close failed", exc_info=error)

    def _fail_locked(
        self,
        root: Path,
        version: EngineVersion,
        state: IndexState,
        error: BaseException,
    ) -> HostChange:
        """Leave *root* failed after the last reopen attempt and publish that state."""

        detail = (
            f"the inventory provider failed and {len(RECOVERY_ATTEMPT_DELAYS_S)} reopen "
            f"attempts failed; the last raised {type(error).__name__}"
        )
        failed_state = IndexState(
            phase=LifecyclePhase.FAILED,
            coverage=Coverage(complete=False, reason=CoverageReason.FAILED),
            freshness=Freshness.STALE,
            source=state.source,
            progress=state.progress,
            issues=(
                InventoryIssue(
                    code=IssueCode.PROVIDER_FAILURE,
                    detail=detail.encode("utf-8")[:MAX_ISSUE_DETAIL_BYTES].decode(
                        "utf-8", errors="ignore"
                    ),
                ),
            ),
        )
        self._root = root
        self._engine_version = version
        self._state = failed_state
        # The issue's detail names the exception; the error's own text is a reader
        # sentence (docs/design-system-messages.md), and the exception is its cause.
        failure = ProviderFailureError(
            f"the inventory provider failed and {len(RECOVERY_ATTEMPT_DELAYS_S)} reopen "
            "attempts failed"
        )
        failure.__cause__ = error
        self._failure = failure
        published = self._new_host_change_locked(
            version=self._current_host_version_locked(),
            state=failed_state,
            reset=True,
            facts_changed=True,
        )
        self._publish_locked(published)
        return published

    @staticmethod
    def _merge_provider_batches(batches: tuple[ChangeBatch, ...]) -> ChangeBatch:
        if not batches:
            raise ValueError("at least one provider batch is required")
        if len(batches) == 1:
            # A lone batch already is its own merge: its paths are unique, within the
            # path bound, and validated when the provider built it. Rebuilding it
            # validated every dirty path a second time, once per discovered entry, and
            # a walk delivers almost every batch alone.
            return batches[0]
        latest = batches[-1]
        work = _sum_work(tuple(batch.work for batch in batches))
        if any(batch.reset for batch in batches):
            return ChangeBatch(
                cursor=latest.cursor,
                version=latest.version,
                state=latest.state,
                reset=True,
                work=work,
            )
        dirty_paths = tuple(dict.fromkeys(path for batch in batches for path in batch.dirty_paths))
        all_dirty = any(batch.all_dirty for batch in batches) or len(dirty_paths) > MAX_CHANGE_PATHS
        non_file_paths = tuple(
            dict.fromkeys(path for batch in batches for path in batch.non_file_paths)
        )
        return ChangeBatch(
            cursor=latest.cursor,
            version=latest.version,
            state=latest.state,
            dirty_paths=() if all_dirty else dirty_paths,
            non_file_paths=() if all_dirty else non_file_paths,
            dirty_queries=frozenset(query for batch in batches for query in batch.dirty_queries),
            all_dirty=all_dirty,
            work=work,
        )

    async def _changes(self, *, after: HostCursor | None) -> AsyncGenerator[HostChange]:
        queue: asyncio.Queue[HostChange | None] = asyncio.Queue(
            maxsize=self._config.change_queue_size
        )
        async with self._condition:
            await self._wait_for_transition_locked()
            self._require_served_locked()
            replay = self._replay_locked(after)
            self._subscribers.add(queue)
        try:
            for change in replay:
                yield change
            while True:
                change = await queue.get()
                if change is None:
                    return
                yield change
        finally:
            self._subscribers.discard(queue)

    def _replay_locked(self, after: HostCursor | None) -> tuple[HostChange, ...]:
        if after is None:
            return ()
        current = self._current_host_cursor_locked()
        if after.session != current.session or after.sequence > current.sequence:
            return (self._current_reset_locked(),)
        history = tuple(self._history)
        if history and after.sequence < history[0].cursor.sequence - 1:
            return (self._current_reset_locked(),)
        return tuple(change for change in history if change.cursor.sequence > after.sequence)

    def _current_reset_locked(self) -> HostChange:
        return HostChange(
            cursor=self._current_host_cursor_locked(),
            version=self._current_host_version_locked(),
            state=self._require_state_locked(),
            reset=True,
            facts_changed=True,
        )

    def _new_host_change_locked(
        self,
        *,
        version: HostVersion,
        state: IndexState,
        dirty_paths: tuple[str, ...] = (),
        non_file_paths: tuple[str, ...] = (),
        dirty_queries: frozenset[QueryKind] = frozenset(),
        all_dirty: bool = False,
        reset: bool = False,
        facts_changed: bool = False,
        work: WorkCounters = WorkCounters(),
    ) -> HostChange:
        session = self._host_session
        if session is None:
            raise InventoryNotOpenError("the inventory coordinator is not open")
        self._host_sequence += 1
        return HostChange(
            cursor=HostCursor(session=session, sequence=self._host_sequence),
            version=version,
            state=state,
            dirty_paths=dirty_paths,
            non_file_paths=non_file_paths,
            dirty_queries=dirty_queries,
            all_dirty=all_dirty,
            reset=reset,
            facts_changed=facts_changed,
            work=work,
        )

    def _publish_locked(self, change: HostChange) -> None:
        self._history.append(change)
        for queue in tuple(self._subscribers):
            outgoing = change
            if change.reset or queue.full():
                while not queue.empty():
                    queue.get_nowait()
                outgoing = _reset_from(change)
            queue.put_nowait(outgoing)

    def _notify_listeners(self, change: HostChange) -> None:
        for listener in tuple(self._listeners):
            try:
                listener(change)
            except Exception:
                LOG.exception("inventory invalidation listener failed")

    def _observe_read_locked(self, result: ReadResult) -> None:
        current = self._engine_version
        if current is not None:
            _require_same_provider_identity(current, result.version)
        if current is None or result.version.sequence >= current.sequence:
            self._engine_version = result.version
            self._engine_cursor = result.cursor
            self._state = result.state
            self._note_discovery_locked(result.state)

    def _note_discovery_locked(self, state: IndexState) -> None:
        """Record the first state past discovery that reaches the host."""

        opened_at_ns = self._opened_at_ns
        if self._discovery is not None or opened_at_ns is None:
            return
        if state.phase in DISCOVERY_PHASES:
            return
        self._discovery = DiscoveryRecord(
            open_ns=self._open_ns,
            elapsed_ns=time.monotonic_ns() - opened_at_ns,
            state=state,
        )

    def _compose_read_locked(
        self,
        result: ReadResult,
        *,
        include_catalog_decorations: bool,
        overlay: OverlaySnapshot | None = None,
        cursor: HostCursor | None = None,
    ) -> CoordinatedRead:
        """Join one provider result while the coordinator lock is held."""

        self._observe_read_locked(result)
        facts = self._returned_entries(result)
        returned_paths = self._returned_paths(
            result,
            facts,
            include_catalog=include_catalog_decorations,
        )
        if overlay is None:
            overlay = self._overlay.snapshot(returned_paths)
        else:
            overlay = OverlaySnapshot(
                revision=overlay.revision,
                decorations=MappingProxyType(
                    {
                        path: decoration
                        for path in returned_paths
                        if (decoration := overlay.decorations.get(path)) is not None
                    }
                ),
            )
        decorated = {
            path: DecoratedInventoryEntry(
                facts=entry,
                decoration=overlay.decorations.get(path, EMPTY_DECORATION),
            )
            for path, entry in facts.items()
        }
        return CoordinatedRead(
            result=result,
            version=HostVersion(
                engine=result.version,
                overlay_revision=overlay.revision,
            ),
            cursor=cursor if cursor is not None else self._current_host_cursor_locked(),
            entries=MappingProxyType(decorated),
            decorations=overlay.decorations,
        )

    @staticmethod
    def _returned_entries(result: ReadResult) -> dict[str, InventoryEntry]:
        returned: dict[str, InventoryEntry] = {}
        for projection in result.projections:
            entries: tuple[InventoryEntry, ...]
            if isinstance(projection, EntryProjection):
                entries = (projection.entry,) if projection.entry is not None else ()
            elif isinstance(
                projection,
                (DirectoryProjection, FilteredTreeProjection),
            ):
                entries = projection.entries
            else:
                continue
            for entry in entries:
                prior = returned.get(entry.path)
                if prior is not None and prior != entry:
                    raise InventoryConsistencyError(
                        f"provider returned conflicting entries for {entry.path!r}"
                    )
                returned[entry.path] = entry
        return returned

    @staticmethod
    def _returned_paths(
        result: ReadResult,
        entries: Mapping[str, InventoryEntry],
        *,
        include_catalog: bool,
    ) -> tuple[str, ...]:
        """Path identities returned by any projection at this read boundary."""

        paths = dict.fromkeys(entries)
        if include_catalog:
            for projection in result.projections:
                if isinstance(projection, CatalogProjection):
                    paths.update((record.path, None) for record in projection.records)
        return tuple(paths)

    def _current_host_version_locked(self) -> HostVersion:
        return HostVersion(
            engine=self._require_engine_version_locked(),
            overlay_revision=self._overlay.snapshot().revision,
        )

    def _current_host_cursor_locked(self) -> HostCursor:
        session = self._host_session
        if session is None:
            raise InventoryNotOpenError("the inventory coordinator is not open")
        return HostCursor(session=session, sequence=self._host_sequence)

    def _require_handle_locked(self) -> InventoryHandle:
        self._ensure_not_closed_locked()
        failure = self._failure
        if failure is not None:
            raise ProviderFailureError(str(failure)) from failure.__cause__
        if self._handle is None:
            raise InventoryNotOpenError("the inventory coordinator is not open")
        return self._handle

    def _require_served_locked(self) -> None:
        """Require an open root, or one left failed, whose state and stream still answer."""

        if self._failure is None:
            self._require_handle_locked()
        else:
            self._ensure_not_closed_locked()

    async def _begin_operation(self) -> InventoryHandle:
        async with self._condition:
            await self._wait_for_transition_locked()
            handle = self._require_handle_locked()
            self._active_operations += 1
            return handle

    async def _end_operation(self) -> None:
        async with self._condition:
            if self._active_operations <= 0:
                raise RuntimeError("inventory operation accounting underflow")
            self._active_operations -= 1
            if self._active_operations == 0:
                self._condition.notify_all()

    async def _wait_for_transition_locked(self) -> None:
        while self._transitioning:
            await self._condition.wait()

    async def _wait_for_operations_locked(self) -> None:
        while self._active_operations:
            await self._condition.wait()

    def _require_engine_version_locked(self) -> EngineVersion:
        if self._engine_version is None:
            raise InventoryNotOpenError("the inventory coordinator is not open")
        return self._engine_version

    def _require_state_locked(self) -> IndexState:
        if self._state is None:
            raise InventoryNotOpenError("the inventory coordinator is not open")
        return self._state

    def _ensure_not_closed_locked(self) -> None:
        if self._closed:
            raise InventoryClosedError("the inventory coordinator is closed")


__all__ = [
    "DISCOVERY_PHASES",
    "RECOVERY_ATTEMPT_DELAYS_S",
    "RECOVERY_CLOSE_TIMEOUT_S",
    "RECOVERY_DRAIN_TIMEOUT_S",
    "RECONCILING_HOLD_S",
    "REFRESH_PUBLICATION_TIMEOUT_S",
    "CoordinatedRead",
    "DecoratedInventoryEntry",
    "DiscoveryRecord",
    "HostChange",
    "HostCursor",
    "HostVersion",
    "InvalidationListener",
    "InventoryConsistencyError",
    "InventoryCoordinator",
    "InventoryNotOpenError",
    "InventoryPublicationError",
    "InventoryReadSession",
]
