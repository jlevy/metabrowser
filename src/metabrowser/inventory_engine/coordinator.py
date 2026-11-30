"""Provider-neutral inventory lifecycle and host-state composition.

The coordinator is the sole application owner of an opened inventory handle. It
serializes root replacement with reads and host-overlay updates, converts provider
changes into one bounded resumable host stream, and joins sparse decorations only onto
entries returned by a query.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import math
import time
import uuid
from collections import deque
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, NoReturn

from metabrowser.inventory_engine.contract import (
    MAX_CHANGE_PATHS,
    CatalogProjection,
    ChangeBatch,
    ChangeCursor,
    Coverage,
    CoverageReason,
    DiagnosticsProjection,
    DiagnosticsQuery,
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
    bounded_issue_detail,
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
# docs/project/architecture/arch-inventory-provider.md). Nothing waits on it: the
# coordinator detaches a failed handle, and cancels its change relay, as soon as its
# failure is reported, and from then on a read raises `InventoryRecoveringError` at once
# and a checkpoint answers the root's `opening` state, so no request waits on a drain, a
# relay's stop, a close, a backoff, or a reopen. The supervisor takes the lock only for
# what it changes, never across a wait on the provider.
#
# The supervisor waits this long for the failed handle's change stream to stop and its
# operations to finish, and then this long for the handle to close: a poisoned native
# root may never join, and a stream or a close that outlives its bound is logged and left
# to finish on its own, which `close()` joins within the close bound once more. Both
# match the refresh-publication bound's order, seconds.
RECOVERY_DRAIN_TIMEOUT_S = 2.0
RECOVERY_CLOSE_TIMEOUT_S = 2.0
# How long one reopen, the backend's `open()` and the new handle's first read together,
# may take before the attempt counts as failed and is abandoned; a handle an abandoned
# open returns later is closed. A liveness bound, not a latency target: the Python
# provider opened a 3,124-file checkout in 12 ms (median of nine, first read 0.6 ms,
# 2026-11-30), and the slowest `open()` the fdu spike measured, with observation on,
# returned in 1.45 s on `project-10` (explorations/fdu-provider-spike/README.md, Engine
# Floor). This is about seven times that, and it is the floor: fdu's open grew with the
# root in the spike (0.19, 0.29, and 1.45 s from the smallest corpus to the largest), so
# a reopen may take `RECOVERY_OPEN_TIMEOUT_FACTOR` times the slowest open, its first read
# included, that this root has served from (`_open_bound_s`), the multiple the floor
# leaves above the spike's slowest.
RECOVERY_OPEN_TIMEOUT_S = 10.0
RECOVERY_OPEN_TIMEOUT_FACTOR = 7.0
# The delay before each reopen attempt of one recovery episode; their count is the
# episode's budget. The first attempt is immediate, because most failures are of the
# handle rather than the root; the later ones give a transient cause (a watch limit, a
# busy volume) time to clear. A reopened handle that fails again before it has proved
# itself (`RECOVERY_HEALTHY_S`) takes the next delay, so a root whose handles open and
# then fail again spends the budget instead of reopening forever; past it the root is
# left failed (`RECOVERY_REPROBE_DELAYS_S`).
RECOVERY_ATTEMPT_DELAYS_S = (0.0, 0.5, 2.0)
# How long a handle must serve past the end of its discovery before its next failure
# starts a new episode with the whole budget. Time alone is not enough, since a panic on
# one file recurs whenever discovery reaches that file, and settling alone is not
# enough, since a failure on the first watcher batch would refill the budget every
# cycle. It is about twice the longest one recovery can take by its own bounds (drain,
# close, the open's floor, and the longest delay: 16 s), so no recovery's own duration
# passes for health; a failure that recurs just past it is what the episode window below
# bounds.
RECOVERY_HEALTHY_S = 30.0
# Once an episode's budget is spent the root is left failed, and the supervisor tries
# one bounded reopen after each of these delays, the last repeating, until one serves.
# A cause that clears (a remounted volume, a raised watch limit) then heals without a
# restart, while a root that keeps failing costs one open, and the discovery it reaches
# before it fails, every 15 minutes. The failed root's answers say when the next try
# comes (`RootOutage.reprobe_in_s`). A re-probe is skipped, and counts as a failed one,
# while an earlier open, close, or change stream that outlived its bound is still
# running, so a root whose native work never returns holds one such task of each kind
# rather than one more per re-probe.
RECOVERY_REPROBE_DELAYS_S = (60.0, 300.0, 900.0)
# At most this many episodes may begin within the window: a failure after a handle that
# proved itself, which would begin one more, continues the current episode instead. A
# provider that fails periodically, each time just past `RECOVERY_HEALTHY_S`, would
# otherwise reopen once per failure forever; with this, its episodes spend one budget
# and leave the root failed, on the re-probe schedule, until a handle serves through a
# whole window without failing. The window is the longest re-probe delay, and the count
# one budget's worth of reopens, so a root that fails periodically reopens, within any
# window, about as often as one whose every reopen fails at once.
RECOVERY_EPISODE_WINDOW_S = 900.0
RECOVERY_EPISODES_PER_WINDOW = 3

# The query the coordinator asks of every handle it opens, beside the handle's first
# state: the diagnostics name the provider and contract that serve the root, which a
# root left unserved after a failure still reports (`RootOutage`).
_OPEN_DIAGNOSTICS = "open-diagnostics"
_OPEN_READ = ReadRequest(queries=(DiagnosticsQuery(query_id=_OPEN_DIAGNOSTICS),))

# The exceptions that stop work rather than report a failure: cancellation, and the
# interpreter's own exits, which asyncio re-raises out of the event loop. Everything
# else that is not an `Exception` is a provider failure, as a native panic is.
_STOPPING_EXCEPTIONS = (asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit)


def _is_panic(error: BaseException) -> bool:
    """Whether *error* is a failure that is not an `Exception`, as a native panic is.

    A group counts when it is not an `ExceptionGroup` and holds nothing that stops work,
    so a provider's `TaskGroup` that failed with a panic is one, and a group that carries
    a cancellation or an exit is not.
    """

    if isinstance(error, Exception):
        return False
    if isinstance(error, BaseExceptionGroup):
        return error.subgroup(_STOPPING_EXCEPTIONS) is None
    return not isinstance(error, _STOPPING_EXCEPTIONS)


def _cancelled_by_owner() -> bool:
    """Whether the running task's owner has asked it to stop, by cancelling it.

    A cancellation the task raised of its own accord, or that a provider raised into it,
    leaves no request behind, so it does not count.
    """

    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0


def _reports_provider_failure(error: BaseException) -> bool:
    """Whether a command's *error* says its provider can no longer serve the root (D14).

    That is a `ProviderFailureError`, a panic (`_is_panic`), or an `ExceptionGroup` that
    carries a `ProviderFailureError`, as a provider whose own task group failed raises.
    """

    if isinstance(error, ProviderFailureError) or _is_panic(error):
        return True
    return isinstance(error, ExceptionGroup) and error.subgroup(ProviderFailureError) is not None


class _RecordedFailure(ProviderFailureError):
    """A provider failure as recovery keeps it: its type's name and its text, no more.

    Recovery holds the failure that began an episode for as long as the episode lasts,
    and the last failure for as long as the root stays failed, as the cause of what
    readers are told. An exception's traceback holds every frame it passed through, the
    failed handle's among them, and with the handle its whole retained index, so the
    failure itself is logged where it is met and only this record of it is kept.
    """

    def __init__(self, failure: BaseException) -> None:
        self.failure_type = type(failure).__name__
        super().__init__(f"{self.failure_type}: {failure}")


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


def discovery_ended(state: IndexState) -> bool:
    """Whether discovery has ended for everything the provider can reach: decision D1's
    host half, which tells "complete with issues" from "still discovering".

    Complete coverage has, and so has coverage left partial outside `DISCOVERY_PHASES`
    only by holes the state names as issues, a directory that could not be read or that
    vanished (`CoverageReason.INACCESSIBLE`). A budget stop is not an end of discovery
    but the separate `truncated` answer, and a provider still discovering has not ended.
    The status routes answer `done` from this rather than from complete coverage alone.
    """

    return state.coverage.complete or (
        state.phase not in DISCOVERY_PHASES and state.coverage.reason is CoverageReason.INACCESSIBLE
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
class _OpenedRoot:
    """A handle the backend opened, with its first read, before the coordinator serves it."""

    handle: InventoryHandle
    initial: ReadResult
    identity: tuple[str, str]
    open_ns: int
    opened_at_ns: int
    # How long `open()` and the first read took together: what a reopen's bound bounds.
    ready_ns: int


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
class RootOutage:
    """What a reader may report about a root that no handle serves after a failure (D14).

    ``state`` is the coordinator's own: phase ``opening`` with a transient
    ``provider_failure`` issue while the supervisor reopens the root, and phase ``failed``
    with a ``provider_failure`` issue once the recovery budget is spent. ``version`` is
    a version of the coordinator's making, in a session no provider handle has, so no
    cache or snapshot keyed on a served version can answer for it. ``provider`` and
    ``contract`` name what served the root, from the diagnostics of the failed handle's
    first read. ``reprobe_in_s`` is how many whole seconds, rounded up, until a failed
    root tries to reopen; None while the supervisor is still reopening it.
    """

    version: HostVersion
    state: IndexState
    provider: str
    contract: str
    reprobe_in_s: int | None

    def __post_init__(self) -> None:
        if self.reprobe_in_s is not None and self.reprobe_in_s < 1:
            raise ValueError("reprobe_in_s must be at least one second")


class InventoryUnservedError(ProviderFailureError):
    """No handle serves the root because its provider failed; ``outage`` describes it."""

    def __init__(self, message: str, outage: RootOutage) -> None:
        super().__init__(message)
        self.outage = outage


class InventoryRecoveringError(InventoryUnservedError):
    """The supervisor is replacing the failed handle; the same request soon succeeds."""


class InventoryRootFailedError(InventoryUnservedError):
    """The recovery budget is spent; the root stays failed until a re-probe reopens it."""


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
        """Read against this root and the session's retained host observation.

        The lease outlives a failure of its handle, but its reads do not: once recovery
        has detached the handle, a read raises the root's outage without calling the
        provider (`InventoryCoordinator._provider_call`).
        """

        if not self._active:
            raise RuntimeError("the inventory read session is no longer active")
        handle = self._handle
        result = await self._coordinator._provider_call(handle, lambda: handle.read(request))
        async with self._coordinator._lock:
            if self._handle is not self._coordinator._handle:
                self._coordinator._raise_detached_locked()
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
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException:
            # A panic as well as an `Exception`: the caller's cancellation is what it
            # gets, and `_provider_call` has already seen the failure on the task.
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
        # Recovery (D14). `_recovery_task` is the supervisor that owns a root no handle
        # serves; every supervisor still running is in `_supervisors`, which `close()`
        # joins. `_recovery_attempts` counts the reopens the current episode has spent,
        # re-probes included, and `_episode_cause` is the failure that began it. While
        # the root is failed, `_failure_cause` is the last failure, the cause of every
        # `InventoryRootFailedError`, and `_reprobe_at` (monotonic) is when the next
        # re-probe ends its wait or its bounded open. Both causes are records without a
        # traceback (`_RecordedFailure`). `_episode_starts` (monotonic ns) are when the
        # episodes of the last `RECOVERY_EPISODE_WINDOW_S` began.
        self._recovery_task: asyncio.Task[None] | None = None
        self._supervisors: set[asyncio.Task[None]] = set()
        # The failed handle each supervisor owes a close, until it or its end closes it.
        self._failed_handles: dict[asyncio.Task[None], InventoryHandle] = {}
        self._recovery_attempts = 0
        self._episode_cause: _RecordedFailure | None = None
        self._failure_cause: _RecordedFailure | None = None
        self._reprobe_at = 0.0
        self._episode_starts: list[int] = []
        # The slowest open, its first read included, this root has served from, which
        # scales the reopen bound (`_open_bound_s`).
        self._slowest_open_ns = 0
        # Work on handles no longer served that is still running: closes, opens
        # recovery abandoned, and the change relays of failed handles, until they stop.
        # `close()` gives them one more bounded wait, and a re-probe waits for them.
        self._detached: set[asyncio.Future[Any]] = set()
        # What served the root, from the diagnostics of its handle's first read.
        self._provider_identity: tuple[str, str] | None = None
        self._host_session: str | None = None
        self._host_sequence = 0
        self._history: deque[HostChange] = deque(maxlen=config.change_queue_size)
        self._subscribers: set[asyncio.Queue[HostChange | None]] = set()
        self._listeners: set[InvalidationListener] = set()
        # Operations in flight per handle, by `id()`: the operation holds its handle,
        # so the id cannot be reused while it counts. Recovery waits only for the failed
        # handle's, and a root replacement or close only for the served handle's, so an
        # operation left on a failed handle past the drain bound blocks neither.
        self._operations: dict[int, int] = {}
        self._transitioning = False
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None
        # When the open handle's `open()` returned, monotonic, and how long it took;
        # `_note_discovery_locked` turns them into `_discovery`, and records when its
        # discovery ended in `_settled_at_ns`.
        self._opened_at_ns: int | None = None
        self._open_ns = 0
        self._discovery: DiscoveryRecord | None = None
        self._settled_at_ns: int | None = None

    async def open(self, root: Path) -> HostVersion:
        """Open the first root, or atomically replace the currently served root.

        Opening supersedes recovery: a supervisor's own reopen is dropped, the episode's
        budget is refilled, and a root no handle serves keeps its decorations when the
        same root opens again, as recovery's reopens keep them.
        """

        canonical_root = await asyncio.to_thread(root.resolve)
        published: HostChange | None = None
        async with self._condition:
            await self._wait_for_transition_locked()
            self._ensure_not_closed_locked()
            if self._handle is not None and canonical_root == self._root:
                return self._current_host_version_locked()
            keep_overlay = self._handle is None and canonical_root == self._root
            self._cancel_supervisors()
            self._transitioning = True
            try:
                await self._wait_for_served_operations_locked()
                published = await self._replace_root_locked(
                    canonical_root, keep_overlay=keep_overlay
                )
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
            result = await self._provider_call(handle, lambda: handle.read(request))
            async with self._lock:
                if handle is not self._handle:
                    self._raise_detached_locked()
                return self._compose_read_locked(
                    result,
                    include_catalog_decorations=include_catalog_decorations,
                )
        finally:
            await asyncio.shield(self._end_operation(handle))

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
            await asyncio.shield(self._end_operation(handle))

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
            receipt = await self._provider_call(handle, lambda: handle.refresh(request))
            receipt_paths = frozenset((*receipt.accepted_paths, *receipt.rejected_paths))
            if receipt_paths != frozenset(request.paths):
                raise InventoryConsistencyError(
                    "the provider refresh receipt did not account for every requested path"
                )
            async with self._lock:
                if handle is not self._handle:
                    self._raise_detached_locked()
                current = self._require_engine_version_locked()
                self._require_served_identity_locked(current, receipt.version)
            await self._await_publication(handle, receipt.version)
            return receipt
        finally:
            await asyncio.shield(self._end_operation(handle))

    async def _await_publication(self, handle: InventoryHandle, version: EngineVersion) -> None:
        """Wait until the relay for *handle* has published *version* as a host change."""

        try:
            async with asyncio.timeout(REFRESH_PUBLICATION_TIMEOUT_S):
                while True:
                    served = handle is self._handle
                    if served and self._published_sequence >= version.sequence:
                        return
                    relay = self._relay_task
                    # A handle recovery detached is not served, and detaching it wakes
                    # this wait, so a refresh waiting on a failed handle fails here at
                    # once, never behind its relay's stop or the drain (D14); and no
                    # other handle's relay can answer for this one's receipt.
                    if not served or relay is None or relay.done():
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

    async def _provider_call[T](
        self, handle: InventoryHandle, command: Callable[[], Awaitable[T]]
    ) -> T:
        """Run one provider *command* on *handle*, and start recovery if it reports failure.

        *command* is called only once its task runs, and only while *handle* is still
        served, in the same step as that check, so no command starts on a handle once its
        failure is known (`_command_on_served`), and a command that raises before its first
        await is one more outcome of the task. The command's own outcome decides, whoever
        awaited it: a caller cancelled while the command drains does not hide its failure.
        A failure the provider reports (`_reports_provider_failure`) starts recovery, and
        so does `InventoryClosedError` from the handle the coordinator still serves, since
        only the coordinator closes it. The caller gets a panic, or a group that carries a
        provider failure, as a `ProviderFailureError` with it as the cause, so it reaches
        the routes' typed answer rather than escaping the application; and a command that
        finds its handle closed because recovery detached and closed it gets the root's
        outage, as a read that returns on a detached handle does. Cancellation and the
        interpreter's exits pass through unchanged.
        """

        task = asyncio.ensure_future(self._command_on_served(handle, command))
        task.add_done_callback(functools.partial(self._note_provider_outcome, handle))
        try:
            return await _drain_provider_operation_on_cancel(task)
        except BaseException as error:
            if not isinstance(error, ProviderFailureError) and _reports_provider_failure(error):
                raise ProviderFailureError(
                    "the inventory provider failed during a command"
                ) from error
            if (
                isinstance(error, InventoryClosedError)
                and handle is not self._handle
                and not self._closed
            ):
                self._raise_detached_locked()
            raise

    async def _command_on_served[T](
        self, handle: InventoryHandle, command: Callable[[], Awaitable[T]]
    ) -> T:
        """Start *command* if *handle* is served; else raise the root's outage at once.

        No await separates the check from the command's first step, so a failure reported
        meanwhile either came first, and the command never reaches the provider, or comes
        later, while the command runs, and its answer is refused when it returns.
        """

        if handle is not self._handle:
            self._raise_detached_locked()
        return await command()

    def _note_provider_outcome(self, handle: InventoryHandle, task: asyncio.Future[Any]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is None:
            return
        if _reports_provider_failure(error) or isinstance(error, InventoryClosedError):
            # `_request_recovery` ignores a handle no longer served, so neither the
            # outage `_command_on_served` raises nor a closed coordinator starts anything.
            self._request_recovery(handle, error)

    def _signal_publication(self) -> None:
        event, self._publication = self._publication, asyncio.Event()
        event.set()

    async def prioritize(self, request: PriorityRequest) -> None:
        """Forward bounded interactive-priority hints to the opened handle."""

        handle = await self._begin_operation()
        try:
            await self._provider_call(handle, lambda: handle.prioritize(request))
        finally:
            await asyncio.shield(self._end_operation(handle))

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
        """Cancel and join all work, close the handle, and end subscriptions.

        A recovery supervisor is cancelled and joined; what it detached and could not
        finish, a hung close or an abandoned open, gets one more wait of
        `RECOVERY_CLOSE_TIMEOUT_S` and is then logged and left, so a poisoned root cannot
        hold shutdown.
        """

        task = self._close_task
        if task is None:
            self._closed = True
            self._cancel_supervisors()
            task = asyncio.create_task(
                self._close_owned_handle(), name="metabrowser-inventory-coordinator-close"
            )
            self._close_task = task
        # Shutdown belongs to the coordinator, not whichever request first called
        # close. Every caller joins it, even after another caller was cancelled.
        await asyncio.shield(task)

    async def _close_owned_handle(self) -> None:
        """Drain active operations and release provider ownership exactly once."""

        async with self._condition:
            await self._wait_for_transition_locked()
            self._transitioning = True
            try:
                await self._wait_for_served_operations_locked()
                await self._stop_handle_locked()
                for queue in tuple(self._subscribers):
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait(None)
                self._history.clear()
            finally:
                self._transitioning = False
                self._condition.notify_all()
        # Join the cancelled supervisors without taking on their outcome: each closes
        # what it detached or opened as it ends.
        supervisors = tuple(self._supervisors)
        if supervisors:
            await asyncio.wait(supervisors)
        await self._join_detached_work()

    async def _join_detached_work(self) -> None:
        """Give detached work and the operations on failed handles one bounded wait.

        Detached work can add more as it ends, as an abandoned open that returns a handle
        adds that handle's close, so the wait takes whatever is detached until nothing is
        or the shared bound has passed.
        """

        loop = asyncio.get_running_loop()
        deadline = loop.time() + RECOVERY_CLOSE_TIMEOUT_S
        while self._detached and (remaining := deadline - loop.time()) > 0:
            await asyncio.wait(set(self._detached), timeout=remaining)
        pending = set(self._detached)
        async with self._condition:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout_at(deadline):
                    while self._operations:
                        await self._condition.wait()
            operations = sum(self._operations.values())
        if pending or operations:
            LOG.warning(
                "inventory coordinator closed with %d detached close or open and %d "
                "operation(s) on failed handles still running; leaving them",
                len(pending),
                operations,
            )

    async def _replace_root_locked(self, root: Path, *, keep_overlay: bool = False) -> HostChange:
        await self._stop_handle_locked()
        if not keep_overlay:
            self._overlay.clear()
        # An explicit open refills the recovery budget and leaves nothing failed: if it
        # raises, the coordinator is not open, as before its first open.
        self._recovery_attempts = 0
        self._episode_cause = None
        self._failure_cause = None
        self._episode_starts.clear()
        self._slowest_open_ns = 0
        self._root = None
        self._engine_version = None
        self._engine_cursor = None
        self._state = None
        self._opened_at_ns = None
        self._discovery = None
        self._settled_at_ns = None
        return self._install_locked(root, await self._open_root(root))

    async def _open_root(self, root: Path) -> _OpenedRoot:
        """Open *root* and take the new handle's first read; the caller owns the handle."""

        open_started_ns = time.monotonic_ns()
        handle = await self._backend.open(root, self._config)
        opened_at_ns = time.monotonic_ns()
        try:
            initial = await handle.read(_OPEN_READ)
            diagnostics = initial.completed_projection(_OPEN_DIAGNOSTICS)
            if not isinstance(diagnostics, DiagnosticsProjection):
                raise InventoryConsistencyError("an opened handle's first read had no diagnostics")
        except BaseException:
            # Detached rather than awaited: a handle whose first read failed may be the
            # poisoned root whose close never joins, and `close()` bounds what is left.
            self._close_detached(handle)
            raise
        return _OpenedRoot(
            handle=handle,
            initial=initial,
            identity=(diagnostics.payload.provider, diagnostics.payload.contract),
            open_ns=opened_at_ns - open_started_ns,
            opened_at_ns=opened_at_ns,
            ready_ns=time.monotonic_ns() - open_started_ns,
        )

    def _install_locked(self, root: Path, opened: _OpenedRoot) -> HostChange:
        """Serve *opened* for *root* and publish its reset in a new host session."""

        handle, initial = opened.handle, opened.initial
        self._handle = handle
        self._root = root
        self._failure_cause = None
        self._provider_identity = opened.identity
        self._engine_version = initial.version
        self._engine_cursor = initial.cursor
        self._state = initial.state
        self._opened_at_ns = opened.opened_at_ns
        self._open_ns = opened.open_ns
        self._slowest_open_ns = max(self._slowest_open_ns, opened.ready_ns)
        self._discovery = None
        self._settled_at_ns = None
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

    async def _stop_relay_locked(self) -> None:
        """Cancel and join the change relay, without taking on its outcome.

        `asyncio.wait` neither raises the relay's failure, which the relay itself logs
        before it requests recovery, nor swallows a cancellation of the caller.
        """

        relay = self._relay_task
        self._relay_task = None
        if relay is None:
            return
        if not relay.done():
            relay.cancel()
            await asyncio.wait({relay})
        if not relay.cancelled() and (error := relay.exception()) is not None:
            LOG.debug("joined failed inventory change relay", exc_info=error)

    async def _stop_handle_locked(self) -> None:
        await self._stop_relay_locked()
        handle = self._handle
        self._handle = None
        if handle is not None:
            await handle.close()

    async def _run_change_relay(
        self,
        handle: InventoryHandle,
        after: ChangeCursor,
    ) -> None:
        """Relay *handle*'s change stream until the coordinator cancels the relay.

        That cancellation is the only way a relay ends that is not a failure. Any other
        end is the provider's, so every one recovers: the stream raising, a native panic
        among it, and the stream stopping on its own, by returning or by raising a
        cancellation the coordinator never asked for, which the relay's `TaskGroup` would
        otherwise take for an orderly end of its child. Recovery runs in its own task:
        reopening from here would cancel and await this relay itself.
        """

        queue: asyncio.Queue[ChangeBatch | None] = asyncio.Queue(
            maxsize=self._config.change_queue_size
        )
        failure: BaseException | None = None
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
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as error:
            # `BaseException`, because a native panic is one, and the TaskGroup raises a
            # failed child as a `BaseExceptionGroup`, which `except Exception` misses.
            if _cancelled_by_owner():
                raise
            failure = error
        finally:
            # A refresh waiting on this relay fails fast once it has stopped.
            self._signal_publication()
        if failure is None:
            if _cancelled_by_owner():
                return
            failure = ProviderFailureError(
                "the inventory provider change stream stopped before its handle closed"
            )
        LOG.error("inventory provider change relay failed", exc_info=failure)
        self._request_recovery(handle, failure)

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
        """Detach *handle* as soon as its failure is reported, and start its supervisor.

        Detaching here, synchronously, means no operation starts on a handle once its
        failure is known: from this point reads raise `InventoryRecoveringError`, or
        `InventoryRootFailedError` once the episode's budget is spent, a command admitted
        before the failure but not yet started raises the same without reaching the
        provider (`_command_on_served`), and a command still in flight on the handle
        raises it when it returns. The handle's relay is cancelled here too, and a
        refresh waiting on it woken, so nothing waits for a change stream that is slow to
        stop; the supervisor joins it without the lock. The only callers that hold the
        lock across an await while they rely on the served handle are an open and a
        close, which own the root while `_transitioning` is set; a failure reported
        meanwhile is theirs to end.
        """

        if self._closed or self._transitioning or handle is not self._handle:
            return
        # A relay failure arrives wrapped by its TaskGroup; name the failure itself.
        while isinstance(cause, BaseExceptionGroup) and len(cause.exceptions) == 1:
            cause = cause.exceptions[0]
        record = _RecordedFailure(cause)
        if self._begins_episode_locked():
            self._recovery_attempts = 0
            self._episode_cause = record
            self._episode_starts.append(time.monotonic_ns())
        self._handle = None
        relay, self._relay_task = self._relay_task, None
        if relay is not None:
            if relay is not asyncio.current_task():
                relay.cancel()
            self._track_detached(relay)
        self._signal_publication()
        failed_change: HostChange | None = None
        if self._budget_spent():
            # The re-probe schedule starts once the failed handle is torn down, which
            # takes at most these bounds, so the hint is never early.
            failed_change = self._fail_locked(
                record, teardown_s=RECOVERY_DRAIN_TIMEOUT_S + RECOVERY_CLOSE_TIMEOUT_S
            )
        else:
            self._enter_recovering_locked(record)
        task = asyncio.create_task(
            self._recover(handle, relay), name="metabrowser-inventory-recovery"
        )
        self._recovery_task = task
        self._supervisors.add(task)
        self._failed_handles[task] = handle
        task.add_done_callback(self._supervisor_done)
        if failed_change is not None:
            self._notify_listeners(failed_change)

    def _begins_episode_locked(self) -> bool:
        """Whether the failure being reported begins an episode with the whole budget.

        The first failure does, and so does one after a handle that proved itself
        (`RECOVERY_HEALTHY_S`), unless `RECOVERY_EPISODES_PER_WINDOW` episodes already
        began within `RECOVERY_EPISODE_WINDOW_S`; any other failure continues the episode.
        """

        if self._recovery_attempts and not self._served_healthy_locked():
            return False
        now = time.monotonic_ns()
        window_ns = RECOVERY_EPISODE_WINDOW_S * 1_000_000_000
        self._episode_starts = [start for start in self._episode_starts if now - start < window_ns]
        if len(self._episode_starts) < RECOVERY_EPISODES_PER_WINDOW:
            return True
        LOG.warning(
            "inventory provider failed again after %d recovery episodes in %.0f s; "
            "continuing the episode instead of refilling its budget",
            len(self._episode_starts),
            RECOVERY_EPISODE_WINDOW_S,
        )
        return False

    def _supervisor_done(self, task: asyncio.Task[None]) -> None:
        self._supervisors.discard(task)
        if self._recovery_task is task:
            self._recovery_task = None
        # A supervisor cancelled before it ran still owes its handle a close.
        self._close_failed_handle(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            LOG.error("the inventory recovery supervisor failed", exc_info=error)

    def _close_failed_handle(self, task: asyncio.Task[None] | None) -> asyncio.Future[Any] | None:
        """Close the failed handle *task* supervises, once, whichever of them gets there."""

        handle = self._failed_handles.pop(task, None) if task is not None else None
        return None if handle is None else self._close_detached(handle)

    def _cancel_supervisors(self) -> None:
        """Stop recovery: an open or a close is taking the root over."""

        self._recovery_task = None
        for task in tuple(self._supervisors):
            task.cancel()

    async def _recover(self, failed: InventoryHandle, relay: asyncio.Task[None] | None) -> None:
        """Replace a failed handle within the episode's budget, then re-probe (D14).

        `_request_recovery` has already detached the handle, cancelled its *relay*, and
        shown the root as reopening, or as failed if the episode's budget was spent. The
        supervisor waits for the relay to stop and the handle's operations to finish,
        together within `RECOVERY_DRAIN_TIMEOUT_S`, closes the handle within
        `RECOVERY_CLOSE_TIMEOUT_S`, and reopens the root after the episode's next delay in
        `RECOVERY_ATTEMPT_DELAYS_S`, each open within `_open_bound_s`; none of these waits
        holds the lock. A successful reopen publishes a host reset in a new host session,
        keeping the root's decorations, and ends this run. Once the budget is spent the
        root is failed: its reset carries the `failed` state, reads raise
        `InventoryRootFailedError`, and the supervisor re-probes after each of
        `RECOVERY_REPROBE_DELAYS_S` until a reopen serves, skipping a re-probe while
        detached work is still running.
        """

        task = asyncio.current_task()
        opened: _OpenedRoot | None = None
        try:
            root = self._root
            if self._closed or root is None:
                return
            deadline = asyncio.get_running_loop().time() + RECOVERY_DRAIN_TIMEOUT_S
            if relay is not None:
                await self._join_failed_relay(relay, deadline)
            async with self._condition:
                await self._drain_operations_locked(failed, deadline)
            closing = self._close_failed_handle(task)
            if closing is not None:
                await self._await_detached_close(closing)
            # A failed root's supervisor runs for as long as the root stays failed; the
            # failed handle, and the index it retained, are not this frame's to keep.
            del failed, relay, closing

            while True:
                delay = self._next_attempt_delay()
                reprobe = self._failure_cause is not None
                if reprobe:
                    self._reprobe_at = time.monotonic() + delay
                await asyncio.sleep(delay)
                self._recovery_attempts += 1
                if reprobe and self._detached:
                    self._skip_reprobe()
                    continue
                bound = self._open_bound_s()
                if reprobe:
                    self._reprobe_at = time.monotonic() + bound
                try:
                    opened = await self._open_within_bound(root, bound)
                except _STOPPING_EXCEPTIONS:
                    raise
                except BaseException as error:
                    self._note_failed_attempt(error, reprobe=reprobe)
                    if not reprobe and self._budget_spent():
                        async with self._condition:
                            await self._wait_for_transition_locked()
                            failed_change = self._fail_locked(_RecordedFailure(error))
                        self._notify_listeners(failed_change)
                    continue
                async with self._condition:
                    await self._wait_for_transition_locked()
                    published = self._install_locked(root, opened)
                    opened = None
                    self._recovery_task = None
                self._notify_listeners(published)
                LOG.warning(
                    "inventory provider reopened the root after %s (attempt %d)",
                    self._episode_cause.failure_type if self._episode_cause else "a failure",
                    self._recovery_attempts,
                )
                return
        finally:
            # A supervisor cancelled by an open or a close leaves nothing open behind it.
            self._close_failed_handle(task)
            if opened is not None:
                self._close_detached(opened.handle)

    def _budget_spent(self) -> bool:
        return self._recovery_attempts >= len(RECOVERY_ATTEMPT_DELAYS_S)

    def _next_attempt_delay(self) -> float:
        attempt = self._recovery_attempts
        if attempt < len(RECOVERY_ATTEMPT_DELAYS_S):
            return RECOVERY_ATTEMPT_DELAYS_S[attempt]
        reprobe = attempt - len(RECOVERY_ATTEMPT_DELAYS_S)
        return RECOVERY_REPROBE_DELAYS_S[min(reprobe, len(RECOVERY_REPROBE_DELAYS_S) - 1)]

    def _open_bound_s(self) -> float:
        """How long one reopen may take: `RECOVERY_OPEN_TIMEOUT_S`, or more for a slow root.

        A reopen may take `RECOVERY_OPEN_TIMEOUT_FACTOR` times the slowest open, its first
        read included, that this root has served from, its first open among them.
        """

        slowest_s = self._slowest_open_ns / 1_000_000_000
        return max(RECOVERY_OPEN_TIMEOUT_S, RECOVERY_OPEN_TIMEOUT_FACTOR * slowest_s)

    def _skip_reprobe(self) -> None:
        """Count a re-probe as failed without opening, while detached work still runs.

        Each abandoned open or close is a provider call that never returned, and may be
        a native thread that never will; opening again beside it would add one more per
        re-probe, without bound (`RECOVERY_REPROBE_DELAYS_S`).
        """

        LOG.warning(
            "inventory provider re-probe %d skipped: %d detached open, close, or change "
            "stream has not finished; the root stays failed",
            self._recovery_attempts - len(RECOVERY_ATTEMPT_DELAYS_S),
            len(self._detached),
        )

    def _note_failed_attempt(self, error: BaseException, *, reprobe: bool) -> None:
        if reprobe:
            # One line per re-probe: the failure that left the root failed was logged
            # in full, and a root that keeps failing is retried every few minutes.
            self._failure_cause = _RecordedFailure(error)
            LOG.warning(
                "inventory provider re-probe %d failed with %s; the root stays failed",
                self._recovery_attempts - len(RECOVERY_ATTEMPT_DELAYS_S),
                type(error).__name__,
            )
            return
        LOG.error(
            "inventory provider reopen attempt %d of %d failed",
            self._recovery_attempts,
            len(RECOVERY_ATTEMPT_DELAYS_S),
            exc_info=error,
        )

    def _served_healthy_locked(self) -> bool:
        """Whether the served handle has served `RECOVERY_HEALTHY_S` past its discovery."""

        settled = self._settled_at_ns
        return (
            settled is not None
            and time.monotonic_ns() - settled >= RECOVERY_HEALTHY_S * 1_000_000_000
        )

    async def _join_failed_relay(self, relay: asyncio.Task[None], deadline: float) -> None:
        """Wait until *deadline* for a failed handle's cancelled relay to stop.

        A provider's change stream may be slow to stop, as a native change thread that
        has to join is, so the wait is bounded and holds no lock; a relay that outlives
        it stays detached (`_track_detached`), and publishes nothing once it ends, since
        its handle is no longer served.
        """

        if relay.done():
            return
        remaining = max(0.0, deadline - asyncio.get_running_loop().time())
        done, _pending = await asyncio.wait({relay}, timeout=remaining)
        if not done:
            LOG.error(
                "the failed inventory handle's change stream did not stop within %s s; "
                "abandoning it",
                RECOVERY_DRAIN_TIMEOUT_S,
            )

    async def _drain_operations_locked(self, failed: InventoryHandle, deadline: float) -> None:
        """Wait until *deadline* for operations on *failed* to finish.

        The condition's wait releases the lock, so no other call waits on the drain.
        """

        try:
            async with asyncio.timeout_at(deadline):
                await self._wait_for_operations_locked(failed)
        except TimeoutError:
            LOG.warning(
                "inventory recovery proceeded with %d operation(s) still on the failed handle",
                self._operations.get(id(failed), 0),
            )

    def _close_detached(self, handle: InventoryHandle) -> asyncio.Future[Any]:
        """Close a handle no longer served, tracked so `close()` can bound what is left."""

        closing = asyncio.ensure_future(handle.close())
        self._track_detached(closing)
        return closing

    def _track_detached(self, work: asyncio.Future[Any]) -> None:
        """Hold *work* on a handle no longer served until it ends, for `close()` to bound."""

        if work.done():
            return
        self._detached.add(work)
        work.add_done_callback(self._detached_done)

    def _detached_done(self, work: asyncio.Future[Any]) -> None:
        self._detached.discard(work)
        if not work.cancelled() and (error := work.exception()) is not None:
            LOG.warning("inventory work on a detached handle failed", exc_info=error)

    @staticmethod
    async def _await_detached_close(closing: asyncio.Future[Any]) -> None:
        """Wait `RECOVERY_CLOSE_TIMEOUT_S` for the failed handle's close, then abandon it."""

        done, _pending = await asyncio.wait({closing}, timeout=RECOVERY_CLOSE_TIMEOUT_S)
        if not done:
            LOG.error(
                "the failed inventory handle did not close within %s s; abandoning it",
                RECOVERY_CLOSE_TIMEOUT_S,
            )

    async def _open_within_bound(self, root: Path, bound_s: float) -> _OpenedRoot:
        """Reopen *root* within *bound_s*, abandoning an open that hangs.

        The open runs in a task of its own, so neither the bound nor a cancellation of
        the supervisor waits on a provider that ignores cancellation. An open that is not
        returned is abandoned, whether it hangs or has just finished as the supervisor is
        cancelled, and a handle it returns, now or later, is closed.
        """

        opening = asyncio.ensure_future(self._open_root(root))
        try:
            done, _pending = await asyncio.wait({opening}, timeout=bound_s)
        except BaseException:
            self._abandon_open(opening)
            raise
        if not done:
            self._abandon_open(opening)
            raise TimeoutError(f"reopening the inventory root did not finish within {bound_s} s")
        if opening.cancelled():
            # Not this supervisor's cancellation, which `asyncio.wait` raises: the
            # provider cancelled its own open, and the attempt failed.
            raise InventoryConsistencyError("the inventory provider cancelled a reopen")
        return opening.result()

    def _abandon_open(self, opening: asyncio.Future[_OpenedRoot]) -> None:
        """Cancel a reopen that will not be served, and close a handle it returns."""

        opening.cancel()
        self._detached.add(opening)

        def finished(done: asyncio.Future[_OpenedRoot]) -> None:
            self._detached.discard(done)
            if not done.cancelled() and done.exception() is None:
                self._close_detached(done.result().handle)

        opening.add_done_callback(finished)

    def _enter_recovering_locked(self, cause: _RecordedFailure) -> None:
        """Show the detached root as reopening, at a version no served handle has."""

        state = self._require_state_locked()
        self._engine_version = self._unserved_version_locked("recovering")
        self._state = IndexState(
            phase=LifecyclePhase.OPENING,
            coverage=Coverage(complete=False, reason=CoverageReason.BUILDING),
            freshness=Freshness.STALE,
            source=state.source,
            issues=(
                InventoryIssue(
                    code=IssueCode.PROVIDER_FAILURE,
                    detail=bounded_issue_detail(
                        f"the inventory provider failed with {cause.failure_type}; "
                        "reopening the root"
                    ),
                    transient=True,
                ),
            ),
        )
        self._discovery = None
        self._settled_at_ns = None

    def _unserved_version_locked(self, kind: str) -> EngineVersion:
        """A version for a root no handle serves, in a session no provider handle has.

        No cache, ETag, or snapshot floor keyed on a served version can then answer for
        it, and the next reopen replaces it as it replaces any version.
        """

        served = self._require_engine_version_locked()
        return EngineVersion(
            session=f"{kind}:{uuid.uuid4().hex}",
            sequence=0,
            scope_fingerprint=served.scope_fingerprint,
            semantic_fingerprint=served.semantic_fingerprint,
        )

    def _fail_locked(self, error: _RecordedFailure, *, teardown_s: float = 0.0) -> HostChange:
        """Leave the root failed once its budget is spent, and publish that state.

        The reset is published in a new host session at a version of its own, so a
        stream consumer whose snapshot predates the failure cannot treat it as covered.
        *teardown_s* bounds what the supervisor still has to do for the failed handle
        before its re-probe schedule starts, so the re-probe the outage names is never
        earlier than the one that comes.
        """

        cause = self._episode_cause if self._episode_cause is not None else error
        detail = bounded_issue_detail(
            f"the inventory provider failed with {cause.failure_type}, and "
            f"{self._recovery_attempts} reopen attempts did not recover it; the last "
            f"failure was {error.failure_type}"
        )
        state = self._require_state_locked()
        failed_state = IndexState(
            phase=LifecyclePhase.FAILED,
            coverage=Coverage(complete=False, reason=CoverageReason.FAILED),
            freshness=Freshness.STALE,
            source=state.source,
            issues=(InventoryIssue(code=IssueCode.PROVIDER_FAILURE, detail=detail),),
        )
        self._engine_version = self._unserved_version_locked("failed")
        self._state = failed_state
        self._failure_cause = error
        self._reprobe_at = time.monotonic() + teardown_s + self._next_attempt_delay()
        self._host_session = uuid.uuid4().hex
        self._host_sequence = 0
        self._history.clear()
        published = self._new_host_change_locked(
            version=self._current_host_version_locked(),
            state=failed_state,
            reset=True,
            facts_changed=True,
        )
        self._publish_locked(published)
        LOG.error(
            "inventory provider left the root failed after %d reopen attempts; "
            "re-probing in %.0f s",
            self._recovery_attempts,
            self._next_attempt_delay(),
        )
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

    def _require_served_identity_locked(
        self, current: EngineVersion, observed: EngineVersion
    ) -> None:
        """Reject identity drift in an answer of the served handle, and replace the handle.

        A handle whose session or fingerprints moved has broken the contract for every
        later answer too, which is why the relay treats the same violation in a batch
        as a provider failure; a read or a refresh that sees it fails, and starts the
        same recovery (D14), so a provider that keeps drifting ends in the failed root
        rather than failing every request alike.
        """

        try:
            _require_same_provider_identity(current, observed)
        except InventoryConsistencyError as error:
            if self._handle is not None:
                self._request_recovery(self._handle, error)
            raise

    def _observe_read_locked(self, result: ReadResult) -> None:
        current = self._engine_version
        if current is not None:
            self._require_served_identity_locked(current, result.version)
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
        self._settled_at_ns = time.monotonic_ns()
        self._discovery = DiscoveryRecord(
            open_ns=self._open_ns,
            elapsed_ns=self._settled_at_ns - opened_at_ns,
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
        """The served handle, or the typed reason there is none.

        The error's own text is a reader sentence (docs/design-system-messages.md); the
        failure is its cause.
        """

        self._ensure_not_closed_locked()
        if self._handle is not None:
            return self._handle
        if self._failure_cause is not None:
            raise InventoryRootFailedError(
                "the inventory provider failed and could not be reopened",
                self._outage_locked(),
            ) from self._failure_cause
        if self._recovery_task is not None and self._state is not None:
            raise InventoryRecoveringError(
                "the inventory provider failed and its folder is reopening",
                self._outage_locked(),
            ) from self._episode_cause
        raise InventoryNotOpenError("the inventory coordinator is not open")

    def _raise_detached_locked(self) -> NoReturn:
        """Fail a command that returned on a handle recovery detached while it ran.

        Only recovery detaches a handle with operations in flight, so the answer came
        from a handle whose provider reported a failure, and it is not served: the
        caller gets the root's outage, or, once a reopened handle serves, a provider
        failure the same request can retry at once.
        """

        self._require_handle_locked()
        raise ProviderFailureError("the inventory provider failed while this answer was read")

    def _outage_locked(self) -> RootOutage:
        identity = self._provider_identity
        if identity is None:
            raise InventoryNotOpenError("the inventory coordinator is not open")
        provider, contract = identity
        reprobe_in_s = None
        if self._failure_cause is not None:
            reprobe_in_s = max(1, math.ceil(self._reprobe_at - time.monotonic()))
        return RootOutage(
            version=self._current_host_version_locked(),
            state=self._require_state_locked(),
            provider=provider,
            contract=contract,
            reprobe_in_s=reprobe_in_s,
        )

    def _require_served_locked(self) -> None:
        """Require a root whose state and stream still answer, served or not (D14)."""

        self._ensure_not_closed_locked()
        if self._engine_version is None or self._state is None or self._host_session is None:
            raise InventoryNotOpenError("the inventory coordinator is not open")

    async def _begin_operation(self) -> InventoryHandle:
        async with self._condition:
            await self._wait_for_transition_locked()
            handle = self._require_handle_locked()
            self._operations[id(handle)] = self._operations.get(id(handle), 0) + 1
            return handle

    async def _end_operation(self, handle: InventoryHandle) -> None:
        async with self._condition:
            key = id(handle)
            remaining = self._operations.get(key, 0) - 1
            if remaining < 0:
                raise RuntimeError("inventory operation accounting underflow")
            if remaining:
                self._operations[key] = remaining
            else:
                del self._operations[key]
                self._condition.notify_all()

    async def _wait_for_transition_locked(self) -> None:
        while self._transitioning:
            await self._condition.wait()

    async def _wait_for_operations_locked(self, handle: InventoryHandle) -> None:
        while self._operations.get(id(handle)):
            await self._condition.wait()

    async def _wait_for_served_operations_locked(self) -> None:
        if self._handle is not None:
            await self._wait_for_operations_locked(self._handle)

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
    "RECOVERY_HEALTHY_S",
    "RECOVERY_OPEN_TIMEOUT_S",
    "RECOVERY_REPROBE_DELAYS_S",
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
    "InventoryRecoveringError",
    "InventoryRootFailedError",
    "InventoryUnservedError",
    "RootOutage",
    "discovery_ended",
]
