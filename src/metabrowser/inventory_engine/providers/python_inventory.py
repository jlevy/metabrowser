"""Python reference provider for filesystem inventory and rollups.

The public backend opens one five-method provider handle. Its private store is the sole
owner of retained filesystem facts, aggregate indexes, discovery, watcher translation,
and coherent read projections for that root.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import heapq
import itertools
import logging
import os
import stat as stat_module
import threading
import time
import uuid
from array import array
from bisect import bisect_left
from collections import ChainMap, deque
from collections.abc import (
    AsyncGenerator,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Literal, cast, override

from metabrowser.cancellable_thread import run_cancellable_thread
from metabrowser.events import (
    CapabilityUpdate,
    FsChange,
    FsChangeOp,
    FsEntry,
    FsRemove,
    FsResyncRequired,
    FsUpsert,
    StreamEvent,
    WriteToken,
)
from metabrowser.file_type_registry import (
    FileTypeClassification,
    load_file_type_registry_from_text,
)
from metabrowser.fs_paths import is_visible_segment
from metabrowser.inventory_engine.contract import (
    MAX_ASSEMBLED_ROWS,
    MAX_CHANGE_PATHS,
    BoundaryMetrics,
    CatalogProjection,
    CatalogQuery,
    CatalogRecord,
    ChangeBatch,
    ChangeCursor,
    ChangeStreamBusyError,
    CountKind,
    CountResult,
    Coverage,
    CoverageReason,
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    EntryPresence,
    EntryProjection,
    EntryQuery,
    EntryType,
    FilteredTreeProjection,
    FilteredTreeQuery,
    Freshness,
    GroupedTreeProjection,
    GroupedTreeQuery,
    IndexProgress,
    IndexState,
    InventoryClosedError,
    InventoryConfig,
    InventoryEntry,
    InventoryFilter,
    InventoryHandle,
    InventoryIssue,
    IssueCode,
    LifecyclePhase,
    NavigationProjection,
    NavigationQuery,
    ObservationKind,
    PriorityRequest,
    ProjectionResult,
    ProviderDiagnostics,
    QueryKind,
    QueryLimitProjection,
    ReadQuery,
    ReadRequest,
    ReadResult,
    RecentProjection,
    RecentQuery,
    RecentRecord,
    RefreshObservation,
    RefreshReceipt,
    RefreshRequest,
    RollupProjection,
    RollupQuery,
    SourceKind,
    TreeGroupProjection,
    VersionUnavailableError,
    WatchMode,
    WatchState,
    WorkCounters,
    ascii_casefold,
    bounded_issue_detail,
    catalog_terminal_suffix,
    inventory_scope_fingerprint,
    native_inventory_path,
)
from metabrowser.inventory_engine.seams import DiscoveryGate, ProviderSeams
from metabrowser.inventory_rollup import (
    RollupEncoding,
    RollupIgnored,
    RollupOptions,
    RollupRank,
    SubtreeAggregate,
    SubtreeAggregateCache,
    build_rollup,
)
from metabrowser.settings import (
    ROLLUP_DEFAULT_NODES,
    ROLLUP_FILE_TYPE_FILENAME_LIMIT,
    ROLLUP_FILE_TYPE_REMAINING_LIMIT,
    SLOW_OPERATION_LOG_SECONDS,
)
from metabrowser.walker import (
    WALKER_EMIT_BATCH,
    walk_tree,
)
from metabrowser.walker import (
    build_gitignore_check_for as _build_gitignore_check_for,
)
from metabrowser.walker import (
    depth_of as _depth_of,
)
from metabrowser.watch_backends import WatcherStatus, run_watcher
from metabrowser.watch_backends import WatchMode as WatcherMode
from metabrowser.wire_models import (
    FileTypeRegistryIdentity,
    NavigationTallies,
    RollupResult,
)

LOG = logging.getLogger(__name__)

# Unit conversion for comparing second-based filter windows with inventory mtimes.
_NANOSECONDS_PER_SECOND = 1_000_000_000
# The first exact v0.7 release comparison found one 928.9 ms tally pass on a
# 123,658-file corpus and a 291.7 ms unrelated-request delay. At that cold-tail
# rate, 2,048 entries are about 15 ms of work. GitHub's shared Linux runner
# later measured that batch at 52 ms under contention, beyond a 50 ms budget for
# an unrelated request's delay. Yield every 1,024 entries, which halves it;
# `test_worker_tally_pass_cooperatively_yields_to_the_event_loop` pins that
# cadence by counting yields rather than timing them. A one-microsecond
# timer-backed pause releases the GIL and prevents the worker from immediately
# reacquiring it, keeping the request loop independent of the interpreter's
# ordinary thread-switch interval.
#
# At that rate 1,024 entries are still about 7.5 ms, longer than the 5 ms switch
# interval, so a loop waiting on the GIL was served by the interpreter's forced
# switch rather than by this yield: up to a switch interval for every loop
# iteration. That was affordable while a request was one iteration, as v0.9.1's
# progress route was. A provider read through the coordinator is eight loop
# iterations and a worker hop, counted on a settled index, so a progress poll
# during a tally paid the wait eight times over, and exp-033 recorded 213-254 ms
# against its 200 ms budget on 300,000 files. 256 entries, about 1.9 ms, yields
# inside the switch interval.
_NAVIGATION_TALLY_COOPERATIVE_YIELD_BATCH = 256
_NAVIGATION_TALLY_COOPERATIVE_YIELD_S = 0.000_001
# The same rule for the catalog pass, which the activity tracker runs over the whole
# index every five seconds, including throughout the initial walk. Without a yield it
# held the GIL for the pass, and every event-loop iteration -- the walker's included
# -- waited on a forced switch until it finished. At its measured 1.56 us per entry
# when every entry becomes a record (0.37 us for the tracker's selective query),
# 1,024 entries is at most 1.6 ms.
_CATALOG_COOPERATIVE_YIELD_BATCH = 1_024
_CATALOG_COOPERATIVE_YIELD_S = 0.000_001
# The exact installed-build browser comparison in exp-014 measured a 1 ms
# `/api/tree` handler queued for 33-37 ms while the startup walker applied a
# wide directory without suspending. Yield four times inside each 256-entry
# delivery batch so request tasks run independently of directory width. The
# positive timer delay matters: `sleep(0)` can immediately resume this task and
# reacquire the GIL before a provider-read worker gets a turn.
_WALKER_COOPERATIVE_YIELD_BATCH = 64
_WALKER_COOPERATIVE_YIELD_S = 0.000_001
# The shortest time a root-summary read reuses a retained boundary while the revision
# moves. The bound is the greater of this and the last pass's cost
# (`navigation_tallies_fresh_within`), so this floor matters only for a tree small
# enough that the pass is nearly free.
_NAVIGATION_TALLY_REFRESH_FLOOR_S = 0.5
# Multi-page projections retained for their continuations, oldest evicted first, with
# their rows also bounded by `MAX_ASSEMBLED_ROWS` (`_retain_page_memo_locked`). A reader
# whose memo was evicted gets `VersionUnavailableError` and restarts its assembly.
_PAGE_MEMO_CAPACITY = 64
# How many evicted continuation cursors are remembered, so one that finds its page gone
# says it was evicted rather than reading as a change to the files.
_EVICTED_PAGE_TOKEN_MEMORY = 256
# The provider contract this store implements, as diagnostics report it.
_CONTRACT_ID = "inventory-provider-v1"
# The watcher's own words (`watch_backends.WatcherStatus`, and this store's "off" and
# "starting"), as the contract's typed state; the words stay only in `watch_reason`.
_WATCH_STATES: Mapping[str, WatchState] = {
    "off": WatchState.OFF,
    "starting": WatchState.STARTING,
    "running": WatchState.RUNNING,
    "failed": WatchState.FAILED,
}
# And its modes. "auto" is a watcher still choosing, and "off" none at all.
_WATCH_MODES: Mapping[str, WatchMode] = {
    "native": WatchMode.NATIVE,
    "polling": WatchMode.POLLING,
    "auto": WatchMode.NONE,
    "off": WatchMode.NONE,
}
# How many directories the watcher cannot read (`WatcherStatus.unobserved`) the state
# names one `permission` issue each; one more issue counts the rest. Every index envelope
# carries the issues, the shell's frequent progress poll included, so a root with many
# unreadable directories, as a broad one can have, must not make each poll carry them all.
_NAMED_UNOBSERVED_ISSUES = 16


# Rollup revisions come from one process-wide sequence rather than a
# per-instance counter. The revision is what an /api/rollup ETag is keyed on,
# so it must never repeat for different content within a process: two handles
# must not hand out the same tag for different trees.
_ROLLUP_REVISIONS = itertools.count(1)


IndexStatus = Literal["idle", "scanning", "done", "truncated", "failed"]


@dataclass(frozen=True, slots=True)
class _NavigationTallyBase:
    """The clock-independent half of the navigation tallies, plus sorted mtimes.

    Everything here is a pure function of the index entries, so it can be
    memoized on the index revision with no time term. The mtimes are kept
    sorted and typed rather than as row counts, because that is what lets a
    recency window be answered by a binary search instead of another pass:
    the answer to "how many files are newer than this cutoff" is the length
    minus the insertion point.

    ``array("q")`` rather than a list: at the half-million-entry cap two lists
    of Python ints cost tens of megabytes where two int64 arrays cost about
    eight.
    """

    summary: dict[str, int]
    file_type_registry: FileTypeRegistryIdentity
    extensions: list[list[object]]
    canonical_extensions: list[list[object]]
    type_families: list[list[object]]
    type_presets: list[list[object]]
    tracked_mtimes: array[int]
    ignored_mtimes: array[int]
    oldest_mtime_ns: int
    newest_mtime_ns: int


# Python inventory handle


class _RollupViewMoved(RuntimeError):
    """The retained index changed while an optimistic rollup was reading it."""


class _ChildrenView(Mapping[str, "Sequence[FsEntry]"]):
    """Read-through view of ``_PythonInventoryStore._children_index``.

    A rollup visits only the directories whose aggregates are missing, so
    copying every bucket up front is wasted work. Each lookup instead takes
    the index lock and copies just that directory's children, which keeps the
    walker's writes from resizing a bucket mid-iteration.
    """

    __slots__ = ("_expected_epoch", "_index")

    def __init__(self, index: _PythonInventoryStore, expected_epoch: int) -> None:
        self._index = index
        self._expected_epoch = expected_epoch

    def _require_current(self) -> None:
        if self._index._aggregate_epoch != self._expected_epoch:
            raise _RollupViewMoved

    def __getitem__(self, parent: str) -> Sequence[FsEntry]:
        with self._index._rollup_cache_lock:
            self._require_current()
            bucket = self._index._children_index.get(parent)
            if bucket is None:
                raise KeyError(parent)
            return tuple(sorted(bucket.values(), key=_child_order))

    def get(  # type: ignore[override]
        self,
        parent: str,
        default: Sequence[FsEntry] = (),
    ) -> Sequence[FsEntry]:
        with self._index._rollup_cache_lock:
            self._require_current()
            bucket = self._index._children_index.get(parent)
            return (
                tuple(sorted(bucket.values(), key=_child_order)) if bucket is not None else default
            )

    def __iter__(self) -> Iterator[str]:
        with self._index._rollup_cache_lock:
            self._require_current()
            return iter(tuple(self._index._children_index))

    def __len__(self) -> int:
        with self._index._rollup_cache_lock:
            self._require_current()
            return len(self._index._children_index)


class _AggregateView(Mapping[str, SubtreeAggregate]):
    """Generation-checked read-through view of retained subtree aggregates."""

    __slots__ = ("_expected_epoch", "_index")

    def __init__(self, index: _PythonInventoryStore, expected_epoch: int) -> None:
        self._index = index
        self._expected_epoch = expected_epoch

    def _require_current(self) -> None:
        if self._index._aggregate_epoch != self._expected_epoch:
            raise _RollupViewMoved

    def __getitem__(self, path: str) -> SubtreeAggregate:
        with self._index._rollup_cache_lock:
            self._require_current()
            return self._index._subtree_aggregates[path]

    def __iter__(self) -> Iterator[str]:
        with self._index._rollup_cache_lock:
            self._require_current()
            return iter(tuple(self._index._subtree_aggregates))

    def __len__(self) -> int:
        with self._index._rollup_cache_lock:
            self._require_current()
            return len(self._index._subtree_aggregates)


def _with_recency(
    base: _NavigationTallyBase,
    recency_windows: Sequence[tuple[str, float]],
    current_ns: int,
) -> NavigationTallies:
    """Add the clock-dependent rows to a memoized base.

    Each window is one binary search per population rather than a pass over
    the index: the mtimes are sorted ascending, so everything at or after the
    cutoff's insertion point is inside the window.

    The row lists from *base* are shared rather than copied. Every consumer
    treats them as read-only -- they are serialized straight to JSON -- and
    copying them per request would reintroduce a cost proportional to the
    index, which is the thing being removed.
    """

    rows: list[list[object]] = []
    for window_key, seconds in recency_windows:
        cutoff_ns = current_ns - int(seconds * _NANOSECONDS_PER_SECOND)
        tracked = len(base.tracked_mtimes) - bisect_left(base.tracked_mtimes, cutoff_ns)
        ignored = len(base.ignored_mtimes) - bisect_left(base.ignored_mtimes, cutoff_ns)
        rows.append([window_key, tracked, ignored])
    return {
        "summary": base.summary,
        "file_type_registry": base.file_type_registry,
        "extensions": base.extensions,
        "canonical_extensions": base.canonical_extensions,
        "type_families": base.type_families,
        "type_presets": base.type_presets,
        "recency_tallies": rows,
        "oldest_mtime_ns": base.oldest_mtime_ns,
        "newest_mtime_ns": base.newest_mtime_ns,
    }


# The navigation tally memo's key: the index revision it was computed at, the
# row cap, and the caller's preset shape. Only the last two identify *what* was
# computed -- the revision says when, and the staleness bound reads it from the
# clock instead, because during a walk the revision moves on every write.
_NavigationTallyKey = tuple[int, int, tuple[tuple[str, tuple[str, ...]], ...]]
_NavigationReadShape = tuple[
    str,
    str,
    str,
    int,
    tuple[tuple[str, tuple[str, ...]], ...],
    tuple[tuple[str, float], ...],
]


@dataclass(frozen=True, slots=True)
class _NavigationReadMemo:
    """One coherent root-summary read retained across moving revisions."""

    shape: _NavigationReadShape
    version: EngineVersion
    cursor: ChangeCursor
    state: IndexState
    projections: tuple[ProjectionResult, ...]
    base: _NavigationTallyBase
    computed_at: float
    compute_cost_s: float
    # Monotonic nanoseconds before the image was captured: every reader that arrived
    # earlier asked about writes the image already holds.
    captured_ns: int


@dataclass(frozen=True, slots=True)
class _ReadImage:
    """One immutable entry and state image captured under the writer lock."""

    entries: tuple[FsEntry, ...]
    total_entries: int
    rows_visited: int
    version: EngineVersion
    cursor: ChangeCursor
    state: IndexState
    diagnostics: ProviderDiagnostics
    rollup_aggregates: SubtreeAggregateCache
    rollup_epoch: int
    rollup_passes: int
    query_limits: Mapping[str, int]
    # Entry-query answers, looked up under the same lock as `entries`.
    entry_lookups: Mapping[str, FsEntry]


@dataclass(frozen=True, slots=True)
class _DirectoryPageMemo:
    """One multi-page directory projection at a coherent provider version."""

    version: EngineVersion
    state: IndexState
    path: str
    max_depth: int
    include_ignored: bool
    rows: tuple[FsEntry, ...]
    token: str
    offset: int


@dataclass(frozen=True, slots=True)
class _FilteredTreePageMemo:
    """One multi-page filtered projection at a coherent provider version."""

    version: EngineVersion
    state: IndexState
    query: FilteredTreeQuery
    rows: tuple[InventoryEntry, ...]
    matching_leaves: int
    matching_files: int
    matching_bytes: int
    token: str
    offset: int


@dataclass(frozen=True, slots=True)
class _CatalogPageMemo:
    """One multi-page catalog projection at a coherent provider version."""

    version: EngineVersion
    state: IndexState
    selection: tuple[object, ...]
    records: tuple[CatalogRecord, ...]
    total_matches: CountResult
    token: str
    offset: int


type _PageMemo = _DirectoryPageMemo | _FilteredTreePageMemo | _CatalogPageMemo


@dataclass(slots=True)
class _SelectedDirectoryTotals:
    """Regular-file totals for one directory in a filtered projection."""

    file_count: int = 0
    size: int = 0
    newest_mtime_ns: int | None = None


class _ListedFolders:
    """The folders a tree under *root* lists to *max_depth*: which of them holds a given
    folder deepest, and which hold a listed one. Memoized for one read, so several
    selections over the same rows share the work."""

    __slots__ = ("_chains", "_deepest", "_max_depth", "_names", "_prefix", "_root")

    def __init__(self, root: str, max_depth: int) -> None:
        self._root = root
        self._prefix = f"{root}/" if root else ""
        self._max_depth = max_depth
        self._deepest: dict[str, str | None] = {}
        # One string per listed folder, shared by every folder under it.
        self._names: dict[str, str] = {}
        self._chains: dict[str, tuple[str, ...]] = {}

    def deepest(self, folder: str) -> str | None:
        """The deepest listed folder holding *folder*: *folder* itself when it is listed,
        else its ancestor *max_depth* below *root*; None for *root*."""

        try:
            return self._deepest[folder]
        except KeyError:
            pass
        listed: str | None = None
        if folder != self._root:
            parts = folder[len(self._prefix) :].split("/", self._max_depth)
            if len(parts) <= self._max_depth:
                listed = folder
            else:
                name = self._prefix + "/".join(parts[: self._max_depth])
                listed = self._names.setdefault(name, name)
        self._deepest[folder] = listed
        return listed

    def holding(self, listed: str) -> tuple[str, ...]:
        """The listed folders that hold the listed folder *listed*: it and its ancestors
        below *root*, nearest the root first."""

        chain = self._chains.get(listed)
        if chain is None:
            parts = listed[len(self._prefix) :].split("/")
            nearest = self._prefix + parts[0]
            names = [nearest]
            for part in parts[1:]:
                nearest = f"{nearest}/{part}"
                names.append(nearest)
            chain = self._chains[listed] = tuple(names)
        return chain


@dataclass(slots=True)
class _TreeSelection:
    """What one filtered tree keeps under its path, as far as its listed rows need it: how
    many leaves it keeps and their totals, the kept leaves a row can show, and the totals
    of the kept files each listed folder holds deepest, which `rows` rolls up into every
    listed folder holding them.

    It holds nothing per folder of the index: a kept leaf is remembered only when it is
    within the listed depth (its folder is in *shallow*, which `_tree_leaves` fills), and
    a kept file counts toward the deepest listed folder holding it (`_ListedFolders`, one
    for every selection of a read). Keeping every kept leaf, and totals for every folder
    holding one, would cost a grouped pass a 55 MB peak against 9 MB, and 0.51-0.55 s
    against 0.31-0.36 s, on 260,000 files in 111,500 folders (measured at the provider,
    warm, 2026-11-15).
    """

    listed: _ListedFolders
    shallow: Mapping[str, object]
    matched: set[str] = field(default_factory=set[str])
    matching_leaves: int = 0
    matching_files: int = 0
    matching_bytes: int = 0
    # Every listed folder that holds a kept leaf deepest is a key of `own_files`, one
    # holding kept symlinks only at zero; `own_newest` has only those holding a kept file.
    own_files: dict[str, int] = field(default_factory=dict[str, int])
    own_bytes: dict[str, int] = field(default_factory=dict[str, int])
    own_newest: dict[str, int] = field(default_factory=dict[str, int])

    def add(self, entry: FsEntry) -> None:
        self.matching_leaves += 1
        parent = entry.parent
        if parent in self.shallow:
            self.matched.add(entry.path)
        holder = self.listed.deepest(parent)
        own_files = self.own_files
        if entry.type != "file":
            # A kept symlink makes its folders kept ones, with no file in their totals.
            if holder is not None and holder not in own_files:
                own_files[holder] = 0
            return
        size = entry.size
        self.matching_files += 1
        self.matching_bytes += size
        if holder is None:
            return
        own_files[holder] = own_files.get(holder, 0) + 1
        own_bytes = self.own_bytes
        own_bytes[holder] = own_bytes.get(holder, 0) + size
        newest = self.own_newest.get(holder)
        if newest is None or entry.mtime_ns > newest:
            self.own_newest[holder] = entry.mtime_ns

    def listed_totals(self) -> dict[str, _SelectedDirectoryTotals]:
        """Each listed folder's totals over every kept file under it, rolled up once from
        the listed folders that hold the files deepest: one dictionary update per leaf and
        a few per listed folder, where a walk from each leaf to the root pays one per
        ancestor of every leaf."""

        totals: dict[str, _SelectedDirectoryTotals] = {}
        own_bytes = self.own_bytes
        own_newest = self.own_newest
        for folder, files in self.own_files.items():
            size = own_bytes.get(folder, 0)
            newest = own_newest.get(folder)
            for holder in self.listed.holding(folder):
                bucket = totals.get(holder)
                if bucket is None:
                    bucket = totals[holder] = _SelectedDirectoryTotals()
                bucket.file_count += files
                bucket.size += size
                if newest is not None and (
                    bucket.newest_mtime_ns is None or newest > bucket.newest_mtime_ns
                ):
                    bucket.newest_mtime_ns = newest
        return totals

    def rows(
        self,
        rows: Sequence[FsEntry],
        semantic: Callable[[FsEntry], InventoryEntry],
    ) -> list[InventoryEntry]:
        """The kept *rows*, in their order: each folder with its totals over the kept
        files, and each kept leaf. *rows* lists folders to the listed depth."""

        selected: list[InventoryEntry] = []
        totals_by_path = self.listed_totals()
        matched = self.matched
        for entry in rows:
            if entry.type == "dir":
                totals = totals_by_path.get(entry.path)
                if totals is None:
                    continue
                selected.append(
                    replace(
                        semantic(entry),
                        total_files=totals.file_count,
                        total_size=totals.size,
                        newest_mtime_ns=totals.newest_mtime_ns,
                        empty=False,
                    )
                )
            elif entry.path in matched:
                selected.append(semantic(entry))
        return selected


@dataclass(frozen=True, slots=True)
class _CompiledInventoryFilter:
    """One query's normalized filter values, reused across every candidate row."""

    include_ignored: bool
    extensions: frozenset[str]
    semantic_suffixes: tuple[str, ...]
    filenames: frozenset[str]
    type_families: frozenset[str]
    cutoff_ns: int | None
    # An age band: entries modified before `band_cutoff_ns` are older than its near edge,
    # and entries modified at or after `floor_ns` are newer than its far edge.
    band_cutoff_ns: int | None
    floor_ns: int | None
    type_group: str | None
    # The group each extension classifies into, filled as this query meets them: a name
    # that is not classified by itself classifies as its extension does
    # (`FileTypeRegistry.classifies_by_name`), so one pass classifies each extension once.
    group_by_extension: dict[str, str]
    minimum_size: int | None
    rejects_symlinks: bool


# The retained record spells its type as the enum's value. Calling `EntryType(value)`
# resolves it through the enum machinery -- four Python calls -- on every row every read
# returns, where a dictionary lookup is one.
_ENTRY_TYPES: dict[str, EntryType] = {kind.value: kind for kind in EntryType}

# The registry's fallback display group, which takes every file it does not recognize,
# and, under Group by, every symlink.
_OTHER_GROUP = "other"


def _semantic_entry(entry: FsEntry) -> InventoryEntry:
    """Drop Python-engine bookkeeping and host decorations at the boundary.

    Paths cross unchanged. The store is keyed by the canonical identity, escaped once by
    the walker when the entry was built, so this boundary has no encoding left to do --
    it only sheds the host's bookkeeping fields.

    That is a deliberate reversal of the earlier arrangement, where the store held raw
    platform names and this function escaped three fields of every row of every read. A
    canonical store does the same work once per entry instead of once per row per read,
    and -- the reason it changed -- it makes the store's keys the same strings the
    contract's queries carry, so an inbound lookup cannot silently miss.
    """

    return InventoryEntry(
        path=entry.path,
        parent=entry.parent,
        name=entry.name,
        type=_ENTRY_TYPES[entry.type],
        ext=entry.ext,
        size=entry.size,
        mtime_ns=entry.mtime_ns,
        gitignored=entry.gitignored,
        total_files=entry.total_files,
        total_size=entry.total_size,
        unignored_files=entry.unignored_files,
        unignored_size=entry.unignored_size,
        newest_mtime_ns=entry.newest_mtime_ns,
        empty=entry.empty,
    )


def _hidden_from_stat(error: OSError) -> bool:
    """Whether *error*, from a path's own ``lstat``, means the path cannot be seen now
    rather than that the filesystem failed.

    Ordinary changes race a refresh into each of these: the path is gone (``ENOENT``), a
    directory above it became a file (``ENOTDIR``) or a symbolic link loop (``ELOOP``),
    or one above it can no longer be searched (``EACCES``, ``EPERM``). A walk records no
    entry for such a path either, so a refresh takes it as absent; any other error, such
    as ``EIO``, is the filesystem's and still fails the refresh.
    """

    return (
        isinstance(error, (FileNotFoundError, NotADirectoryError, PermissionError))
        or error.errno == errno.ELOOP
    )


def _internal_entry(entry: InventoryEntry | FsEntry) -> FsEntry:
    """Convert a contract entry to the Python store's retained record.

    Built positionally: this runs once per discovered entry, and binding twenty
    keywords costs measurably more than passing them in order.
    """

    if isinstance(entry, FsEntry):
        return entry
    entry_type = entry.type.value
    return FsEntry(
        entry.path,
        entry.parent,
        entry.name,
        entry_type,
        entry.ext,
        entry_type if entry_type != "file" else "file",
        entry.size,
        entry.mtime_ns,
        "",
        False,
        (),
        (),
        entry.total_files,
        entry.total_size,
        entry.unignored_files,
        entry.unignored_size,
        entry.newest_mtime_ns,
        entry.empty,
        entry.gitignored,
    )


def _child_order(row: FsEntry) -> tuple[bool, bytes]:
    """The contract's intra-directory order: directories first, then canonical bytes.

    One definition, because there are two paths that produce a directory's children and
    they disagreed. The snapshot builder sorted; the read-through view returned dictionary
    insertion order, so which order a directory page came back in depended on which path
    served it. Byte order also gives uppercase before lowercase, which is what the
    contract states.

    Ordering by the canonical form, not the raw name: `scandir` decodes an undecodable
    byte to a surrogate, and encoding a surrogate as UTF-8 raises, so one such file made the
    whole directory unlistable. The walker escapes on the way in, so the retained name is
    already that form and this sorts it directly -- which is also what makes this order
    agree with fdu's, which sorts the same canonical bytes.
    """

    return (row.type != "dir", row.name.encode("utf-8"))


class _ChildRows(Mapping[str, tuple[FsEntry, ...]]):
    """Each folder's children in canonical order (`_child_order`), each folder's sorted
    when it is first read.

    A tree read lists a few levels under one folder, so sorting every folder's children up
    front would sort the whole index to list a few hundred rows: 87,000 sorts per read on a
    380,000-entry folder.
    """

    __slots__ = ("_sorted", "_unsorted")

    def __init__(self, unsorted: dict[str, list[FsEntry]]) -> None:
        self._unsorted = unsorted
        self._sorted: dict[str, tuple[FsEntry, ...]] = {}

    def __getitem__(self, parent: str) -> tuple[FsEntry, ...]:
        rows = self._sorted.get(parent)
        if rows is None:
            rows = self._sorted[parent] = tuple(sorted(self._unsorted[parent], key=_child_order))
        return rows

    def __iter__(self) -> Iterator[str]:
        return iter(self._unsorted)

    def __len__(self) -> int:
        return len(self._unsorted)


def _children_for(entries: Sequence[FsEntry]) -> _ChildRows:
    mutable: dict[str, list[FsEntry]] = {}
    for entry in entries:
        if entry.path == entry.parent:
            continue
        mutable.setdefault(entry.parent, []).append(entry)
    return _ChildRows(mutable)


def _tree_leaves(
    entries: Sequence[FsEntry],
    path: str,
    *,
    max_depth: int,
    shallow: dict[str, list[FsEntry]],
) -> Iterator[FsEntry]:
    """The files and symlinks under *path* a filtered tree can keep.

    On the way it files every entry within *max_depth* of *path* under its parent in
    *shallow*, which is all `_directory_rows` reads to list the tree that far, so a
    filtered read need not index every folder's children (`_children_for`).
    """

    prefix = f"{path}/" if path else ""
    # A path's depth below *path* is its separators past *path*'s own.
    base = path.count("/") if path else -1
    for entry in entries:
        entry_path = entry.path
        if entry_path == path or (prefix and not entry_path.startswith(prefix)):
            continue
        if entry_path.count("/") - base <= max_depth:
            rows = shallow.get(entry.parent)
            if rows is None:
                shallow[entry.parent] = [entry]
            else:
                rows.append(entry)
        if entry.type != "dir":
            yield entry


def _directory_rows(
    children: Mapping[str, Sequence[FsEntry]],
    *,
    path: str,
    max_depth: int,
    include_ignored: bool,
) -> list[FsEntry]:
    rows: list[FsEntry] = []
    frontier = [path]
    for _depth in range(max_depth):
        next_frontier: list[str] = []
        for parent in frontier:
            for entry in children.get(parent, ()):
                if not include_ignored and entry.gitignored:
                    continue
                rows.append(entry)
                if entry.type == "dir":
                    next_frontier.append(entry.path)
        frontier = next_frontier
        if not frontier:
            break
    return rows


def _catalog_selection(query: CatalogQuery) -> tuple[object, ...]:
    return (
        query.include_ignored,
        query.terminal_extensions,
        query.ancestor_names,
        query.size_less_than,
        query.count_cap,
    )


def _bounded_count(total: int, count_cap: int, returned: int) -> CountResult:
    """Report an exact count or the strongest lower bound already proved."""

    if total <= count_cap:
        return CountResult(CountKind.EXACT, total)
    return CountResult(CountKind.AT_LEAST, max(count_cap, returned))


def projection_rows(projection: ProjectionResult) -> int:
    """The rows one projection returns, as ``WorkCounters.rows_returned`` counts them."""

    if isinstance(projection, QueryLimitProjection):
        return 0
    if isinstance(projection, (DirectoryProjection, FilteredTreeProjection)):
        return len(projection.entries)
    if isinstance(projection, GroupedTreeProjection):
        return sum(len(group.entries) for group in projection.groups)
    if isinstance(projection, RecentProjection):
        return len(projection.entries)
    if isinstance(projection, CatalogProjection):
        return len(projection.records)
    if isinstance(projection, EntryProjection):
        return int(projection.entry is not None)
    return 1


def _catalog_entry_filter(query: CatalogQuery) -> Callable[[FsEntry], bool]:
    """Compile the catalog predicates once per query, for a pass over every entry.

    A catalog read visits the whole index, and the activity tracker issues one every
    five seconds, including throughout the initial walk. Folding the wanted suffixes
    inside the per-entry test rebuilt that set for every entry -- eight case folds per
    file for the tracker's seven suffixes -- and each suffix match then parsed a
    `PurePosixPath` to read its ancestors. The tracker's pass cost 1.77 us of CPU per
    entry, against 0.37 us compiled once; v0.9.1's equivalent filter cost about 0.4 us.
    On the 300,000-file bench corpus it was called 1,107,519 times during one profiled
    walk.

    The answers are unchanged. The suffixes are folded exactly as before, just once;
    and splitting a canonical path on `/` yields the same components `PurePosixPath`
    does, because the canonical grammar has no empty, `.`, or `..` segment for it to
    normalize.
    """

    include_ignored = query.include_ignored
    size_less_than = query.size_less_than
    # Both sides are folded. Folding only the candidate would silently reject a query
    # that spelled its suffix `.PDF`, which is the kind of asymmetry that reads as a
    # missing file rather than as a rejected filter.
    wanted = frozenset(ascii_casefold(value) for value in query.terminal_extensions)
    ancestor_names = frozenset(query.ancestor_names)

    def matches(entry: FsEntry) -> bool:
        if entry.type != "file" or (entry.gitignored and not include_ignored):
            return False
        if size_less_than is not None and entry.size >= size_less_than:
            return False
        if wanted and catalog_terminal_suffix(entry.name) not in wanted:
            return False
        return not ancestor_names or not ancestor_names.isdisjoint(entry.path.split("/")[:-1])

    return matches


class _PythonInventoryStore:
    """Private retained Python implementation for one opened filesystem root.

    Every consumer reads from this object. The walker writes into
    it. Per-path generation counters serialize concurrent
    invalidations against in-flight walker writes.

    This is the provider's only retained filesystem state. Walker and watcher
    observations pass through it so reads and change cursors share one ordered
    view of each path.
    """

    def __init__(
        self,
        *,
        config: InventoryConfig | None = None,
        seams: ProviderSeams | None = None,
    ) -> None:
        if config is None:
            config = InventoryConfig()
        if seams is None:
            seams = ProviderSeams()
        self._config = config
        self._discovery_gate: DiscoveryGate | None = seams.discovery_gate
        # The rows `_page_memos` may hold at once (`_retain_page_memo_locked`).
        self._max_retained_rows = (
            MAX_ASSEMBLED_ROWS if seams.max_retained_rows is None else seams.max_retained_rows
        )
        self._session = uuid.uuid4().hex
        self._scope_fingerprint = inventory_scope_fingerprint(config)
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None
        self._last_error: str | None = None
        self._root: Path | None = None
        self._entries: dict[str, FsEntry] = {}
        self._rollup_cache_lock = threading.Lock()
        self._work_lock = threading.Lock()
        self._work_totals = WorkCounters()
        self._metrics_totals = BoundaryMetrics(cpu_time_ns=0)
        self._read_requests = 0
        # Navigation tallies are one full pass over every file entry: 486ms at
        # 100k on the reference machine, and the root nav request is the first
        # one the browser makes. The pass is a pure function of the entries and
        # the clock, so it is memoized on the index revision rather than
        # recomputed per request.
        #
        # A dedicated lock, held across the computation. Not
        # ``_rollup_cache_lock``: the walker takes that on every write, and
        # holding it for half a second would stall the crawl. Held across the
        # pass rather than around the dict operations because that is what makes
        # simultaneous askers share one pass -- under the GIL, running the same
        # aggregation N times in parallel costs N times as much as running it
        # once, so serializing identical work loses nothing and saves N-1 of it.
        self._navigation_tally_lock = threading.Lock()
        # When the memoized tallies were computed, monotonic. During a walk the
        # revision they key on advances on every write, so revision equality can
        # never hold and age is the only usable freshness test.
        self._navigation_tally_at: float = 0.0
        # How long the last tally pass took, seconds. The staleness bound is
        # derived from this rather than fixed: the pass costs one visit per
        # entry, so what is affordable to repeat scales with the tree, and a
        # constant that is right at 10,000 files is wrong at a million.
        self._navigation_tally_cost_s: float = 0.0
        # One entry. A superseded revision can never be requested again, so
        # there is nothing to evict and nothing to bound.
        self._navigation_tally_memo: tuple[_NavigationTallyKey, _NavigationTallyBase] | None = None
        # The root-summary route bundles its root lookup with the navigation
        # projection. Retain that complete observation boundary so a cache hit can
        # return the older version honestly instead of pairing stale tallies with the
        # provider's current version and state.
        self._navigation_read_memo: _NavigationReadMemo | None = None
        # One root-summary pass at a time (``_read_navigation_sync``), so readers who
        # arrive together share a pass instead of queueing for one each.
        self._navigation_pass_lock = threading.Lock()
        # Complete projections are retained only when a response has another page.
        # The small table supports bundled paged queries without repeating full scans.
        self._page_lock = threading.Lock()
        self._page_memos: dict[str, _PageMemo] = {}
        # Why each recently evicted cursor's page is gone, oldest first.
        self._evicted_page_tokens: dict[str, str] = {}
        self._rollup_generation = next(_ROLLUP_REVISIONS)
        # Per-directory subtree aggregates, retained across rollup requests.
        # Without this, every ``/api/rollup`` re-walked every file under the
        # requested path: measured at 580-720ms for a 100k-file root, and the
        # cost grows with the index, so a scanning root got slower with each
        # refresh until the client could never catch up. Writes evict the
        # changed path's ancestor chain (see ``_evict_subtree_aggregates``),
        # so a rollup during a scan recomputes only what actually moved.
        self._subtree_aggregates: SubtreeAggregateCache = {}
        # Monotonic eviction counter and the epoch each path was last evicted
        # at. Together they let a rollup pass that ran concurrently with the
        # walker publish only the aggregates the walker has not invalidated.
        self._aggregate_epoch = 0
        self._aggregate_evicted_at: dict[str, int] = {}
        # Rollup passes between _rollup_view and their merge. The eviction
        # epochs above are only consulted by a merge, so at zero they can go.
        self._rollup_passes_in_flight = 0
        # Parent path -> {child path: entry}, maintained on every write. The
        # rollup used to rebuild this grouping from a full copy of the index on
        # each request, which cost ~155ms at 100k entries and grew with the
        # index; keeping it incrementally lets a request read the few buckets
        # it actually visits instead.
        self._children_index: dict[str, dict[str, FsEntry]] = {}
        self._direct_child_counts: dict[str, int] = {}
        self._child_mtime_heaps: dict[str, list[tuple[int, str]]] = {}
        self._recorded_child_mtimes: dict[str, tuple[str, int]] = {}
        self._pending_dirs: set[str] = set()
        self._descendant_file_counts: dict[str, int] = {}
        self._descendant_file_sizes: dict[str, int] = {}
        self._descendant_unignored_file_counts: dict[str, int] = {}
        self._descendant_unignored_file_sizes: dict[str, int] = {}
        self._descendant_leaf_counts: dict[str, int] = {}
        self._walker_dir_generations: dict[str, int] = {}
        self._generation: dict[str, int] = {}
        self._change_history: deque[ChangeBatch] = deque()
        self._replay_floor_sequence = self._rollup_generation
        self._change_subscribers: set[asyncio.Queue[ChangeBatch | None]] = set()
        self._change_stream_active = False
        self._walker_task: asyncio.Task[None] | None = None
        self._watcher_task: asyncio.Task[None] | None = None
        self._watcher_started = asyncio.Event()
        self._watcher_mode = "off"
        self._watcher_state = "off"
        self._watcher_reason = "disabled"
        self._watcher_detail = ""
        self._watcher_unobserved: tuple[str, ...] = ()
        self._priority_tasks: set[asyncio.Task[None]] = set()
        self._priority_paths: set[str] = set()
        self._done_event: asyncio.Event = asyncio.Event()
        self._status: IndexStatus = "idle"
        self._registry = load_file_type_registry_from_text(config.registry_document)
        self._max_files = config.budget.max_files
        self._files_indexed = 0
        self._directories_indexed = 0
        self._started_at_ns: int = 0
        # Monotonic per handle, bumped on every catalog-relevant mutation and
        # on ``clear()``.
        self._catalog_revision = 0

    # Lifecycle

    def start(self, root: Path) -> asyncio.Task[None]:
        """Spawn the walker if not already running. Idempotent —
        a second call returns the existing task without spawning a
        new walker. The boot lifespan hook is the only caller in
        production; tests call this directly."""

        if self._walker_task is not None and not self._walker_task.done():
            return self._walker_task
        self._root = root
        with self._rollup_cache_lock:
            self._status = "scanning"
            self._rollup_generation = next(_ROLLUP_REVISIONS)
        self._done_event.clear()
        self._files_indexed = 0
        self._directories_indexed = 0
        self._started_at_ns = time.monotonic_ns()
        self._walker_task = asyncio.create_task(
            self._run_walker(root), name="metabrowser-inventory-walker"
        )
        return self._walker_task

    def start_watcher(self, root: Path) -> asyncio.Task[None] | None:
        """Start the provider-owned observation task once for this root."""

        if self._config.watch_mode == "off":
            return None
        if self._watcher_task is not None and not self._watcher_task.done():
            return self._watcher_task
        self._root = root
        mode: WatcherMode | None = None
        if self._config.watch_mode == "native":
            mode = "native"
        elif self._config.watch_mode == "poll":
            mode = "polling"
        self._watcher_started.clear()
        self._watcher_mode = mode or "auto"
        self._watcher_state = "starting"
        self._watcher_reason = "selecting"
        self._watcher_unobserved = ()
        self._watcher_task = asyncio.create_task(
            run_watcher(
                root=root,
                refresh=self._refresh_observed,
                on_status=self._observe_watcher_status,
                mode=mode,
                hidden_allowlist=self._config.hidden_allowlist,
            ),
            name="metabrowser-python-inventory-watcher",
        )
        self._watcher_task.add_done_callback(lambda _task: self._watcher_started.set())
        return self._watcher_task

    async def wait_until_watcher_started(self) -> None:
        """Wait until observation is installed or has failed explicitly."""

        if self._watcher_task is not None:
            await self._watcher_started.wait()

    def _observe_watcher_status(self, status: WatcherStatus) -> None:
        self._watcher_started.set()
        if (
            status.mode == self._watcher_mode
            and status.state == self._watcher_state
            and status.reason == self._watcher_reason
            and status.detail == self._watcher_detail
            and status.unobserved == self._watcher_unobserved
        ):
            return
        self._watcher_mode = status.mode
        self._watcher_state = status.state
        self._watcher_reason = status.reason
        self._watcher_detail = status.detail
        self._watcher_unobserved = status.unobserved
        with self._rollup_cache_lock:
            self._rollup_generation = next(_ROLLUP_REVISIONS)
        self._record_provider_change(dirty_queries=frozenset({QueryKind.DIAGNOSTICS}))

    async def _stop_watcher_for_resource_budget(self) -> None:
        watcher = self._watcher_task
        if watcher is not None and not watcher.done():
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher
        self._watcher_task = None
        self._watcher_state = "off"
        self._watcher_reason = "resource_budget"
        self._watcher_detail = ""
        self._watcher_unobserved = ()

    def clear(self) -> None:
        """Drop all state and stop the walker. Called by
        ``paths_safe.register_root_callback`` on root swap; a
        subsequent ``start()`` against the new root rebuilds.

        Records a reset batch so coordinator consumers know to take a fresh
        snapshot.
        """

        if self._walker_task is not None and not self._walker_task.done():
            self._walker_task.cancel()
        self._walker_task = None
        if self._watcher_task is not None and not self._watcher_task.done():
            self._watcher_task.cancel()
        self._watcher_task = None
        with self._rollup_cache_lock:
            self._entries.clear()
            self._files_indexed = 0
            self._directories_indexed = 0
            self._status = "idle"
            self._rollup_generation = next(_ROLLUP_REVISIONS)
            self._children_index.clear()
            self._subtree_aggregates.clear()
            self._aggregate_evicted_at.clear()
            self._aggregate_epoch += 1
        self._direct_child_counts.clear()
        self._child_mtime_heaps.clear()
        self._recorded_child_mtimes.clear()
        self._pending_dirs.clear()
        self._descendant_file_counts.clear()
        self._descendant_file_sizes.clear()
        self._descendant_unignored_file_counts.clear()
        self._descendant_unignored_file_sizes.clear()
        self._descendant_leaf_counts.clear()
        self._walker_dir_generations.clear()
        self._generation.clear()
        self._done_event.clear()
        self._catalog_revision += 1
        with self._navigation_tally_lock:
            self._navigation_tally_at = 0.0
            self._navigation_tally_cost_s = 0.0
            self._navigation_tally_memo = None
            self._navigation_read_memo = None
        with self._page_lock:
            self._page_memos.clear()
            self._evicted_page_tokens.clear()
        self._emit(FsResyncRequired(reason="root_swap"))

    async def wait_until_done(self, timeout: float | None = None) -> None:
        """Resolve when the walker completes (or hits truncation or
        failure). For tests; production code reads ``status()``
        instead. Raises ``asyncio.TimeoutError`` on timeout.
        Returning normally does NOT imply success — callers that need
        to distinguish must check ``status()`` for ``"failed"``."""

        if self._status in ("done", "truncated", "failed"):
            return
        await asyncio.wait_for(self._done_event.wait(), timeout)

    async def read(self, request: ReadRequest) -> ReadResult:
        """Answer a bundled request from one immutable entry image."""

        self._ensure_open()
        return await asyncio.to_thread(self._read_sync, request)

    def changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch, None]:
        """Yield resumable provider invalidations after *after*."""

        return self._changes(after=after)

    async def _changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch, None]:
        self._ensure_open()
        if self._change_stream_active:
            raise ChangeStreamBusyError("the Python inventory change stream is already active")
        self._change_stream_active = True
        queue: asyncio.Queue[ChangeBatch | None] = asyncio.Queue(
            maxsize=self._config.change_queue_size
        )

        if after is not None and (
            after.session != self._session
            or after.sequence > self._rollup_generation
            or after.sequence < self._replay_floor_sequence
        ):
            replay = (self._reset_batch(),)
        else:
            history = tuple(self._change_history)
            sequence = after.sequence if after is not None else self._rollup_generation
            replay = tuple(batch for batch in history if batch.cursor.sequence > sequence)

        self._change_subscribers.add(queue)
        try:
            for batch in replay:
                yield batch
            while True:
                batch = await queue.get()
                if batch is None:
                    return
                yield batch
        finally:
            self._change_subscribers.discard(queue)
            self._change_stream_active = False

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        """Verify bounded path hints and feed observations through the delta path."""

        self._ensure_open()
        return await self._refresh_observed(request)

    async def _refresh_observed(self, request: RefreshRequest) -> RefreshReceipt:
        """Apply path hints without the caller-facing closed check.

        The provider-owned watcher submits through here. ``close`` marks the handle
        closed to callers at once but joins the watcher before it tears anything down,
        and a backend may still deliver the batch it had collected when the stop
        arrived. Refusing that batch failed the watcher and logged a traceback at
        shutdown; applying it is safe because nothing is released until the watcher
        has returned.
        """

        accepted: list[str] = []
        rejected: list[str] = []
        valid: list[RefreshObservation] = []
        for observation in request.observations:
            if not self._valid_relative_path(observation.path):
                rejected.append(observation.path)
                continue
            retained = self.get(observation.path)
            if self._status == "truncated" and (retained is None or retained.type == "dir"):
                rejected.append(observation.path)
                continue
            valid.append(observation)
        if not valid:
            return RefreshReceipt(
                version=self._current_version(),
                accepted_paths=(),
                rejected_paths=tuple(rejected),
            )
        root = self._root
        if root is None:
            raise InventoryClosedError("the Python inventory handle has no open root")
        gitignore_check = await run_cancellable_thread(
            lambda cancel_event: _build_gitignore_check_for(
                root,
                cancel_event=cancel_event,
            )
        )
        for observation in valid:
            rel = observation.path
            if await self._refresh_path(observation, gitignore_check=gitignore_check):
                accepted.append(rel)
            else:
                rejected.append(rel)
        return RefreshReceipt(
            version=self._current_version(),
            accepted_paths=tuple(accepted),
            rejected_paths=tuple(rejected),
        )

    async def prioritize(self, request: PriorityRequest) -> None:
        """Schedule bounded verification without delaying the interactive read path."""

        self._ensure_open()
        if self._status == "truncated":
            return
        paths = tuple(
            rel
            for rel in request.paths
            if self._valid_relative_path(rel)
            and self.get(rel) is None
            and rel not in self._priority_paths
        )
        if not paths:
            return
        self._priority_paths.update(paths)
        task = asyncio.create_task(
            self._run_priority_refresh(paths, max_depth=request.max_depth),
            name="metabrowser-python-inventory-priority",
        )
        self._priority_tasks.add(task)
        task.add_done_callback(self._priority_finished)

    async def _run_priority_refresh(
        self,
        paths: tuple[str, ...],
        *,
        max_depth: int,
    ) -> None:
        try:
            root = self._root
            if root is None:
                return
            gitignore_check = await run_cancellable_thread(
                lambda cancel_event: _build_gitignore_check_for(
                    root,
                    cancel_event=cancel_event,
                )
            )
            for rel in paths:
                if self.get(rel) is None:
                    await self._refresh_path(
                        RefreshObservation(path=rel),
                        gitignore_check=gitignore_check,
                        max_depth=max_depth,
                    )
        finally:
            self._priority_paths.difference_update(paths)

    def _priority_finished(self, task: asyncio.Task[None]) -> None:
        self._priority_tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            LOG.error("inventory priority refresh failed: %s", error)

    async def close(self) -> None:
        """Cancel and join discovery, then wake every change consumer."""

        task = self._close_task
        if task is None:
            self._closed = True
            task = asyncio.create_task(
                self._close_owned_tasks(),
                name="metabrowser-python-inventory-close",
            )
            self._close_task = task
        await asyncio.shield(task)

    async def _close_owned_tasks(self) -> None:
        """Perform shutdown once while every ``close`` caller joins the task."""

        watcher_task = self._watcher_task
        if watcher_task is not None and not watcher_task.done():
            watcher_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher_task
        self._watcher_task = None
        task = self._walker_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._walker_task = None
        priority_tasks = tuple(self._priority_tasks)
        for priority_task in priority_tasks:
            priority_task.cancel()
        if priority_tasks:
            await asyncio.gather(*priority_tasks, return_exceptions=True)
        self._priority_tasks.clear()
        self._priority_paths.clear()
        self._status = "idle"
        for queue in tuple(self._change_subscribers):
            while not queue.empty():
                queue.get_nowait()
            queue.put_nowait(None)

    def _ensure_open(self) -> None:
        if self._closed:
            raise InventoryClosedError("the Python inventory handle is closed")

    def _version(self, sequence: int) -> EngineVersion:
        return EngineVersion(
            session=self._session,
            sequence=sequence,
            scope_fingerprint=self._scope_fingerprint,
            semantic_fingerprint=self._registry.fingerprint,
        )

    def _current_version(self) -> EngineVersion:
        """Capture the provider boundary after a completed command."""

        with self._rollup_cache_lock:
            return self._version(self._rollup_generation)

    def _settled_phase(self) -> LifecyclePhase:
        """Report whether the settled store has a live observation task."""

        watcher = self._watcher_task
        if watcher is None or watcher.done() or self._watcher_state == "failed":
            return LifecyclePhase.READY
        if self._watcher_state == "starting":
            return LifecyclePhase.RECONCILING
        return LifecyclePhase.WATCHING

    def _state_for(
        self,
        status: IndexStatus,
        *,
        entries_observed: int,
        files_indexed: int,
        directory_count: int,
    ) -> IndexState:
        issues: tuple[InventoryIssue, ...] = ()
        if status == "scanning":
            phase = LifecyclePhase.DISCOVERING
            coverage = Coverage(complete=False, reason=CoverageReason.BUILDING)
            freshness = Freshness.PARTIAL
        elif status == "done":
            phase = self._settled_phase()
            coverage = Coverage(complete=True)
            freshness = (
                Freshness.RECONCILING if phase is LifecyclePhase.RECONCILING else Freshness.FRESH
            )
        elif status == "truncated":
            phase = LifecyclePhase.STOPPED
            coverage = Coverage(complete=False, reason=CoverageReason.BUDGET)
            freshness = Freshness.PARTIAL
            issues = (
                InventoryIssue(
                    code=IssueCode.RESOURCE_BUDGET,
                    detail="the retained-entry budget stopped discovery",
                ),
            )
        elif status == "failed":
            phase = LifecyclePhase.FAILED
            coverage = Coverage(complete=False, reason=CoverageReason.FAILED)
            freshness = Freshness.PARTIAL
            issues = (
                InventoryIssue(
                    code=IssueCode.PROVIDER_FAILURE,
                    detail=bounded_issue_detail(self._last_error or "the Python walker failed"),
                ),
            )
        else:
            phase = LifecyclePhase.STOPPED
            coverage = Coverage(complete=False, reason=CoverageReason.CANCELLED)
            freshness = Freshness.STALE
        if self._watcher_state == "failed":
            freshness = Freshness.STALE
            issues += (
                InventoryIssue(
                    code=IssueCode.OBSERVATION_GAP,
                    detail=bounded_issue_detail(
                        self._watcher_detail or "filesystem observation stopped"
                    ),
                    transient=True,
                ),
            )
        return IndexState(
            phase=phase,
            coverage=coverage,
            freshness=freshness,
            source=SourceKind.SCANNED,
            progress=IndexProgress(
                entries_observed=entries_observed,
                directories_observed=directory_count,
            ),
            issues=issues + self._unobserved_issues(),
        )

    def _unobserved_issues(self) -> tuple[InventoryIssue, ...]:
        """A `permission` issue for each directory the running watcher cannot read, up to
        `_NAMED_UNOBSERVED_ISSUES`, and one counting the rest.

        The walker cannot list such a directory either, so it reads as empty; these say
        why, and that nothing below it is observed. The root's coverage stays complete:
        the host already tells complete-with-issues from still discovering
        (`discovery_ended` in `coordinator.py`), but this provider does not yet report
        such a directory as a hole with partial `inaccessible` coverage (D1's provider
        half, `mb-kde1`).
        """

        unobserved = self._watcher_unobserved
        named = tuple(
            InventoryIssue(
                code=IssueCode.PERMISSION,
                detail="this directory cannot be read, so changes in it are not observed",
                path=path,
            )
            for path in unobserved[:_NAMED_UNOBSERVED_ISSUES]
        )
        if len(unobserved) <= len(named):
            return named
        rest = len(unobserved) - len(named)
        return (
            *named,
            InventoryIssue(
                code=IssueCode.PERMISSION,
                detail=(
                    f"{rest} more director{'y' if rest == 1 else 'ies'} cannot be read, "
                    "so changes in them are not observed"
                ),
            ),
        )

    def _provider_diagnostics(
        self,
        *,
        files_indexed: int,
        directory_count: int,
        read_requests: int,
        cumulative_work: WorkCounters,
        cumulative_metrics: BoundaryMetrics,
    ) -> ProviderDiagnostics:
        return ProviderDiagnostics(
            provider="python",
            contract=_CONTRACT_ID,
            files_indexed=files_indexed,
            directories_indexed=directory_count,
            # A watcher that is off has no mode, whatever it last ran with, as after a
            # budget stop.
            watch_mode=(
                WatchMode.NONE if self._watcher_state == "off" else _WATCH_MODES[self._watcher_mode]
            ),
            watch_state=_WATCH_STATES[self._watcher_state],
            watch_reason=self._watcher_reason,
            read_requests=read_requests,
            cumulative_work=cumulative_work,
            cumulative_metrics=cumulative_metrics,
        )

    def _capture_image(self, request: ReadRequest) -> _ReadImage:
        with self._work_lock:
            work_totals = self._work_totals
            metrics_totals = self._metrics_totals
            read_requests = self._read_requests
        with self._rollup_cache_lock:
            sequence = self._rollup_generation
            version = self._version(sequence)
            if request.at_version is not None and request.at_version != version:
                raise VersionUnavailableError(
                    "the requested Python inventory version is no longer retained"
                )
            total_entries = len(self._entries)
            scanning_queries = tuple(
                query
                for query in request.queries
                if isinstance(
                    query,
                    (
                        FilteredTreeQuery,
                        GroupedTreeQuery,
                        RollupQuery,
                        NavigationQuery,
                        RecentQuery,
                        CatalogQuery,
                    ),
                )
            )
            query_limits = {
                query.query_id: query.max_work
                for query in scanning_queries
                if total_entries > query.max_work
            }
            broad_read = any(query.query_id not in query_limits for query in scanning_queries)
            selected: dict[str, FsEntry] = {}
            entry_lookups: dict[str, FsEntry] = {}
            rows_visited = sum(
                query.max_work if query.query_id in query_limits else total_entries
                for query in scanning_queries
            )
            for query in request.queries:
                if isinstance(query, EntryQuery):
                    rows_visited += 1
                    entry = self._entries.get(query.path)
                    if entry is not None:
                        selected[entry.path] = entry
                        entry_lookups[entry.path] = entry
                elif isinstance(query, DirectoryQuery):
                    query_rows_visited = 0
                    query_selected: dict[str, FsEntry] = {}
                    limited = False
                    frontier = [query.path]
                    for _depth in range(query.max_depth):
                        next_frontier: list[str] = []
                        for parent in frontier:
                            bucket = self._children_index.get(parent, {})
                            for entry in bucket.values():
                                if query_rows_visited == query.max_work:
                                    limited = True
                                    break
                                query_rows_visited += 1
                                if not query.include_ignored and entry.gitignored:
                                    continue
                                query_selected[entry.path] = entry
                                if entry.type == "dir":
                                    next_frontier.append(entry.path)
                            if limited:
                                break
                        if limited:
                            break
                        frontier = next_frontier
                        if not frontier:
                            break
                    rows_visited += query_rows_visited
                    if limited:
                        query_limits[query.query_id] = query_rows_visited
                    else:
                        selected.update(query_selected)
            entries = tuple(self._entries.values()) if broad_read else tuple(selected.values())
            status = self._status
            files_indexed = self._files_indexed
            directory_count = self._directories_indexed
            rollup_passes = sum(
                isinstance(query, RollupQuery) and query.query_id not in query_limits
                for query in request.queries
            )
            rollup_aggregates = dict(self._subtree_aggregates) if rollup_passes else {}
            rollup_epoch = self._aggregate_epoch
            self._rollup_passes_in_flight += rollup_passes
        state = self._state_for(
            status,
            entries_observed=total_entries,
            files_indexed=files_indexed,
            directory_count=directory_count,
        )
        return _ReadImage(
            entries=entries,
            total_entries=total_entries,
            rows_visited=rows_visited,
            version=version,
            cursor=version.cursor,
            state=state,
            diagnostics=self._provider_diagnostics(
                files_indexed=files_indexed,
                directory_count=directory_count,
                read_requests=read_requests,
                cumulative_work=work_totals,
                cumulative_metrics=metrics_totals,
            ),
            rollup_aggregates=rollup_aggregates,
            rollup_epoch=rollup_epoch,
            rollup_passes=rollup_passes,
            query_limits=MappingProxyType(query_limits),
            entry_lookups=MappingProxyType(entry_lookups),
        )

    def _read_sync(self, request: ReadRequest) -> ReadResult:
        cached_page = self._read_cached_page_sync(request)
        if cached_page is not None:
            return cached_page
        navigation_shape = self._navigation_read_shape(request)
        if navigation_shape is not None:
            return self._read_navigation_sync(request, navigation_shape)
        if any(isinstance(query, RollupQuery) for query in request.queries) and all(
            isinstance(query, (RollupQuery, DiagnosticsQuery)) for query in request.queries
        ):
            return self._read_rollup_sync(request)

        return self._read_snapshot_sync(request)

    def _read_cached_page_sync(self, request: ReadRequest) -> ReadResult | None:
        """Serve a continuation without rebuilding its complete projection."""

        if (
            len(request.queries) != 1
            or request.at_version is None
            or not isinstance(
                request.queries[0],
                (DirectoryQuery, FilteredTreeQuery, CatalogQuery),
            )
            or request.queries[0].after is None
        ):
            return None

        wall_started = time.monotonic_ns()
        cpu_started = time.thread_time_ns()
        # Continuations own immutable rows, version and state. Ordinary live
        # mutations do not invalidate that image; only bounded memo eviction does.
        query = request.queries[0]
        after = query.after
        if after is None:  # pragma: no cover - guarded above
            return None
        lock_started = time.monotonic_ns()
        with self._page_lock:
            lock_wait_ns = time.monotonic_ns() - lock_started
            memo = self._page_memos.get(after)
            if isinstance(query, DirectoryQuery):
                if not isinstance(memo, _DirectoryPageMemo) or not (
                    memo.version == request.at_version
                    and memo.path == query.path
                    and memo.max_depth == query.max_depth
                    and memo.include_ignored == query.include_ignored
                    and memo.token == query.after
                ):
                    raise self._unavailable_cursor_locked("directory", after)
                rows = memo.rows[memo.offset : memo.offset + query.max_rows]
                if len(rows) > query.max_work:
                    projection = QueryLimitProjection(
                        query_id=query.query_id,
                        query_kind=query.kind,
                        max_work=query.max_work,
                        rows_visited=query.max_work,
                    )
                else:
                    self._page_memos.pop(after)
                    next_offset = memo.offset + len(rows)
                    next_page = uuid.uuid4().hex if next_offset < len(memo.rows) else None
                    if next_page is not None:
                        self._retain_page_memo_locked(
                            replace(memo, token=next_page, offset=next_offset)
                        )
                    projection = DirectoryProjection(
                        query_id=query.query_id,
                        entries=tuple(_semantic_entry(entry) for entry in rows),
                        next_page=next_page,
                    )
            elif isinstance(query, FilteredTreeQuery):
                if not isinstance(memo, _FilteredTreePageMemo) or not (
                    memo.version == request.at_version
                    and memo.query.path == query.path
                    and memo.query.max_depth == query.max_depth
                    and memo.query.filter == query.filter
                    and memo.token == query.after
                ):
                    raise self._unavailable_cursor_locked("filtered-tree", after)
                rows = memo.rows[memo.offset : memo.offset + query.max_rows]
                if len(rows) > query.max_work:
                    projection = QueryLimitProjection(
                        query_id=query.query_id,
                        query_kind=query.kind,
                        max_work=query.max_work,
                        rows_visited=query.max_work,
                    )
                else:
                    self._page_memos.pop(after)
                    next_offset = memo.offset + len(rows)
                    next_page = uuid.uuid4().hex if next_offset < len(memo.rows) else None
                    if next_page is not None:
                        self._retain_page_memo_locked(
                            replace(memo, token=next_page, offset=next_offset)
                        )
                    projection = FilteredTreeProjection(
                        query_id=query.query_id,
                        entries=rows,
                        matching_leaves=memo.matching_leaves,
                        matching_files=memo.matching_files,
                        matching_bytes=memo.matching_bytes,
                        next_page=next_page,
                    )
            else:
                if not isinstance(memo, _CatalogPageMemo) or not (
                    memo.version == request.at_version
                    and memo.selection == _catalog_selection(query)
                    and memo.token == query.after
                ):
                    raise self._unavailable_cursor_locked("catalog", after)
                records = memo.records[memo.offset : memo.offset + query.max_rows]
                if len(records) > query.max_work:
                    projection = QueryLimitProjection(
                        query_id=query.query_id,
                        query_kind=query.kind,
                        max_work=query.max_work,
                        rows_visited=query.max_work,
                    )
                else:
                    self._page_memos.pop(after)
                    next_offset = memo.offset + len(records)
                    next_page = uuid.uuid4().hex if next_offset < len(memo.records) else None
                    if next_page is not None:
                        self._retain_page_memo_locked(
                            replace(memo, token=next_page, offset=next_offset)
                        )
                    total_matches = memo.total_matches
                    if (
                        total_matches.kind is CountKind.AT_LEAST
                        and total_matches.value < next_offset
                    ):
                        total_matches = CountResult(CountKind.AT_LEAST, next_offset)
                    projection = CatalogProjection(
                        query_id=query.query_id,
                        records=records,
                        total_matches=total_matches,
                        next_page=next_page,
                    )

        projection_rows = self._projection_rows(projection)
        work = WorkCounters(
            rows_visited=(
                projection.rows_visited
                if isinstance(projection, QueryLimitProjection)
                else projection_rows
            ),
            rows_returned=projection_rows,
            maintained_index_work=1,
        )
        metrics = BoundaryMetrics(
            lock_wait_ns=lock_wait_ns,
            cpu_time_ns=time.thread_time_ns() - cpu_started,
            wall_time_ns=time.monotonic_ns() - wall_started,
        )
        self._record_read_work(work, metrics)
        return ReadResult(
            version=memo.version,
            cursor=memo.version.cursor,
            state=memo.state,
            projections=(projection,),
            work=work,
            metrics=metrics,
        )

    def _retain_page_memo_locked(self, memo: _PageMemo) -> None:
        """Retain one continuation while holding `_page_lock`."""

        memo_rows = len(memo.records) if isinstance(memo, _CatalogPageMemo) else len(memo.rows)
        if memo_rows > MAX_ASSEMBLED_ROWS:  # pragma: no cover - query validation prevents it
            raise ValueError("page memo exceeds the provider row bound")
        max_retained_rows = self._max_retained_rows
        retained_rows = sum(
            len(retained.records) if isinstance(retained, _CatalogPageMemo) else len(retained.rows)
            for retained in self._page_memos.values()
        )
        while self._page_memos and (
            len(self._page_memos) >= _PAGE_MEMO_CAPACITY
            or retained_rows + memo_rows > max_retained_rows
        ):
            reason = (
                f"the provider retains at most {_PAGE_MEMO_CAPACITY} continuations"
                if len(self._page_memos) >= _PAGE_MEMO_CAPACITY
                else f"retained continuations reached {max_retained_rows:,} rows"
            )
            evicted = self._page_memos.pop(next(iter(self._page_memos)))
            retained_rows -= (
                len(evicted.records) if isinstance(evicted, _CatalogPageMemo) else len(evicted.rows)
            )
            self._evicted_page_tokens[evicted.token] = reason
            if len(self._evicted_page_tokens) > _EVICTED_PAGE_TOKEN_MEMORY:
                del self._evicted_page_tokens[next(iter(self._evicted_page_tokens))]
        self._page_memos[memo.token] = memo

    def _unavailable_cursor_locked(self, kind: str, after: str) -> VersionUnavailableError:
        """The error for a continuation whose page is gone, naming eviction when that is
        why, while holding `_page_lock`."""

        reason = self._evicted_page_tokens.get(after)
        if reason is None:
            return VersionUnavailableError(f"the {kind} page cursor is unavailable")
        return VersionUnavailableError(
            f"the {kind} page cursor is unavailable: its page was evicted, as {reason}"
        )

    def _read_snapshot_sync(self, request: ReadRequest) -> ReadResult:
        """Answer from one immutable image when a query needs broad traversal."""

        wall_started = time.monotonic_ns()
        cpu_started = time.thread_time_ns()
        image = self._capture_image(request)
        # Only the rollup and Recent passes walk the path graph. An entry lookup is
        # answered from the image's own lookups, so a root navigation bundle -- one
        # entry query beside the tallies -- no longer indexes every entry by path to
        # find the root: a Python pass over the whole index with no cooperative yield,
        # repeated by every root tally refresh during a walk.
        needs_entry_graph = any(
            isinstance(query, (RollupQuery, RecentQuery)) for query in request.queries
        )
        entries_by_path = (
            {entry.path: entry for entry in image.entries} if needs_entry_graph else {}
        )
        # A filtered or grouped tree files the few rows it lists as it passes the index
        # (`_tree_leaves`), so only a directory listing and a rollup index every folder.
        needs_children = any(
            isinstance(query, (DirectoryQuery, RollupQuery)) for query in request.queries
        )
        children = _children_for(image.entries) if needs_children else {}
        projections: list[ProjectionResult] = []
        rows_returned = 0
        remaining_rollup_passes = image.rollup_passes

        try:
            for query in request.queries:
                if isinstance(query, RollupQuery) and query.query_id not in image.query_limits:
                    remaining_rollup_passes -= 1
                projection = self._project_query(
                    query,
                    image=image,
                    entries_by_path=entries_by_path,
                    children=children,
                )
                projections.append(projection)
                rows_returned += self._projection_rows(projection)
        finally:
            for _unused in range(remaining_rollup_passes):
                self._merge_subtree_aggregates({}, image.rollup_epoch)

        work = WorkCounters(
            rows_visited=image.rows_visited,
            rows_returned=rows_returned,
            maintained_index_work=image.rows_visited,
        )
        metrics = BoundaryMetrics(
            cpu_time_ns=time.thread_time_ns() - cpu_started,
            wall_time_ns=time.monotonic_ns() - wall_started,
        )
        self._record_read_work(work, metrics)
        return ReadResult(
            version=image.version,
            cursor=image.cursor,
            state=image.state,
            projections=tuple(projections),
            work=work,
            metrics=metrics,
        )

    @staticmethod
    def _navigation_read_shape(request: ReadRequest) -> _NavigationReadShape | None:
        """The one bounded bundle polled while the root inventory is moving."""

        if len(request.queries) != 2:
            return None
        entry, navigation = request.queries
        if (
            not isinstance(entry, EntryQuery)
            or entry.path
            or not isinstance(navigation, NavigationQuery)
        ):
            return None
        return (
            entry.query_id,
            entry.path,
            navigation.query_id,
            navigation.max_rows,
            navigation.presets,
            navigation.recency_windows,
        )

    def _read_navigation_sync(
        self,
        request: ReadRequest,
        shape: _NavigationReadShape,
    ) -> ReadResult:
        """Reuse one coherent root-summary boundary before copying the index.

        A miss runs one pass at a time, and every reader that waited behind a pass whose
        image was captured after it arrived takes that pass's answer. A live tree moves
        its revision between any two reads, so readers that arrived together each used
        to find the memo superseded and queue for a pass of their own, one after another
        on the tally lock: on a 303,000-file tree with writes every 250 ms, five
        identical root requests at once took about 3.2 s each
        (``explorations/tree-summary-storm/README.md``). Now a burst of readers costs at
        most the pass already running and one more, and each still gets an answer
        computed from an image taken after it asked, which is the exactness a settled or
        live-mutating index requires (see ``_navigation_memo_read``).
        """

        arrived_ns = time.monotonic_ns()
        cached = self._navigation_memo_read(request, shape, arrived_ns=arrived_ns)
        if cached is not None:
            return cached
        with self._navigation_pass_lock:
            cached = self._navigation_memo_read(request, shape, arrived_ns=arrived_ns)
            if cached is not None:
                return cached
            # Read before the image: an image captured after this instant reflects every
            # write that preceded any reader who arrived before it.
            captured_ns = time.monotonic_ns()
            result = self._read_snapshot_sync(request)
            navigation = request.queries[1]
            if not isinstance(navigation, NavigationQuery):  # pragma: no cover - shape proves it
                raise TypeError("the navigation cache received the wrong query shape")
            expected_key: _NavigationTallyKey = (
                result.version.sequence,
                navigation.max_rows,
                tuple(
                    (preset_id, tuple(sorted(values))) for preset_id, values in navigation.presets
                ),
            )
            with self._navigation_tally_lock:
                tally_memo = self._navigation_tally_memo
                existing = self._navigation_read_memo
                if (
                    tally_memo is not None
                    and tally_memo[0] == expected_key
                    and (existing is None or existing.version.sequence <= result.version.sequence)
                ):
                    self._navigation_read_memo = _NavigationReadMemo(
                        shape=shape,
                        version=result.version,
                        cursor=result.cursor,
                        state=result.state,
                        projections=result.projections,
                        base=tally_memo[1],
                        computed_at=self._navigation_tally_at,
                        compute_cost_s=self._navigation_tally_cost_s,
                        captured_ns=captured_ns,
                    )
        return result

    def _navigation_memo_read(
        self,
        request: ReadRequest,
        shape: _NavigationReadShape,
        *,
        arrived_ns: int,
    ) -> ReadResult | None:
        """The memoized root summary, when it answers a reader that arrived at *arrived_ns*."""

        lock_started = time.monotonic_ns()
        with self._rollup_cache_lock:
            lock_wait_ns = time.monotonic_ns() - lock_started
            current_sequence = self._rollup_generation
            current_status = self._status
        now = time.monotonic()
        with self._navigation_tally_lock:
            memo = self._navigation_read_memo
            if memo is None or memo.shape != shape:
                return None
            if request.at_version is not None:
                reusable = request.at_version == memo.version
            elif memo.version.sequence == current_sequence:
                reusable = True
            elif memo.captured_ns >= arrived_ns:
                # Captured after this reader asked, so it holds every write the reader
                # could be asking about: the pass it waited behind is its answer.
                reusable = True
            elif current_status == "scanning":
                refresh_after = max(
                    _NAVIGATION_TALLY_REFRESH_FLOOR_S,
                    memo.compute_cost_s,
                )
                reusable = now - memo.computed_at <= refresh_after
            else:
                # A finalized walk or a live mutation needs one exact refresh.
                # Otherwise a single debounced browser request could consume a
                # completed-but-stale summary and have no later event that asks
                # again. The cost-aware concession exists only while discovery is
                # already labelling every tally provisional.
                reusable = False
        if not reusable:
            return None

        wall_started = time.monotonic_ns()
        cpu_started = time.thread_time_ns()
        navigation = request.queries[1]
        if not isinstance(navigation, NavigationQuery):  # pragma: no cover - shape proves it
            raise TypeError("the navigation cache received the wrong query shape")
        current_ns = time.time_ns() if navigation.as_of_ns is None else navigation.as_of_ns
        projections = tuple(
            NavigationProjection(
                query_id=projection.query_id,
                payload=_with_recency(
                    memo.base,
                    navigation.recency_windows,
                    current_ns,
                ),
            )
            if isinstance(projection, NavigationProjection)
            else projection
            for projection in memo.projections
        )
        rows_returned = sum(self._projection_rows(projection) for projection in projections)
        work = WorkCounters(
            rows_visited=1,
            rows_returned=rows_returned,
            maintained_index_work=1,
        )
        metrics = BoundaryMetrics(
            lock_wait_ns=lock_wait_ns,
            cpu_time_ns=time.thread_time_ns() - cpu_started,
            wall_time_ns=time.monotonic_ns() - wall_started,
        )
        self._record_read_work(work, metrics)
        return ReadResult(
            version=memo.version,
            cursor=memo.cursor,
            state=memo.state,
            projections=projections,
            work=work,
            metrics=metrics,
        )

    def _read_rollup_sync(self, request: ReadRequest) -> ReadResult:
        """Answer rollup bundles atomically without copying the whole index.

        The retained entry and child maps already have the lookup shape the
        reducer needs. A stable generation proves the optimistic reduction and
        its metadata came from one version. If discovery races the reduction,
        a pinned read reports that its version moved; an unpinned read falls
        back to the immutable-image path. This boundary owns that retry so the
        payload and version are captured together and a collision runs at most
        one discarded optimistic bundle. The provider therefore avoids an
        O(index) copy for settled reads without holding the writer lock while
        it reduces a large tree.
        """

        wall_started = time.monotonic_ns()
        cpu_started = time.thread_time_ns()
        lock_started = time.monotonic_ns()
        with self._work_lock:
            work_totals = self._work_totals
            metrics_totals = self._metrics_totals
            read_requests = self._read_requests
        with self._rollup_cache_lock:
            lock_wait_ns = time.monotonic_ns() - lock_started
            sequence = self._rollup_generation
            version = self._version(sequence)
            if request.at_version is not None and request.at_version != version:
                raise VersionUnavailableError(
                    "the requested Python inventory version is no longer retained"
                )
            total_entries = len(self._entries)
            status = self._status
            files_indexed = self._files_indexed
            directory_count = self._directories_indexed
            state = self._state_for(
                status,
                entries_observed=total_entries,
                files_indexed=files_indexed,
                directory_count=directory_count,
            )
            diagnostics = self._provider_diagnostics(
                files_indexed=files_indexed,
                directory_count=directory_count,
                read_requests=read_requests,
                cumulative_work=work_totals,
                cumulative_metrics=metrics_totals,
            )

        projections: list[ProjectionResult] = []
        rows_visited = 0
        for query in request.queries:
            if isinstance(query, DiagnosticsQuery):
                projections.append(
                    DiagnosticsProjection(
                        query_id=query.query_id,
                        payload=diagnostics,
                    )
                )
                continue
            if not isinstance(query, RollupQuery):
                raise TypeError("the rollup fast path received an unsupported query")
            if total_entries > query.max_work:
                projections.append(
                    QueryLimitProjection(
                        query_id=query.query_id,
                        query_kind=query.kind,
                        max_work=query.max_work,
                        rows_visited=query.max_work,
                    )
                )
                rows_visited += query.max_work
                continue
            options = RollupOptions(
                depth=query.max_depth,
                top=query.top,
                ext_top=query.extension_top,
                remaining_top=query.remaining_top,
                filename_top=query.filename_top,
                ext_rank=query.rank,
                max_nodes=query.max_nodes,
                ignored=query.ignored,
                encoding=query.encoding,
            )
            # Count the attempt before entering the reducer: a moved view is
            # discarded output, but still real provider work that the fallback
            # result and cumulative diagnostics must report.
            rows_visited += total_entries
            try:
                payload = self._build_rollup_pass(
                    query.path,
                    options,
                    self._rollup_view(query.path),
                )
            except _RollupViewMoved:
                return self._read_rollup_collision_fallback(
                    request,
                    rows_visited=rows_visited,
                    lock_wait_ns=lock_wait_ns,
                    cpu_started=cpu_started,
                    wall_started=wall_started,
                )
            projections.append(RollupProjection(query_id=query.query_id, payload=payload))

        with self._rollup_cache_lock:
            stable = self._rollup_generation == sequence
        if not stable:
            return self._read_rollup_collision_fallback(
                request,
                rows_visited=rows_visited,
                lock_wait_ns=lock_wait_ns,
                cpu_started=cpu_started,
                wall_started=wall_started,
            )

        work = WorkCounters(
            rows_visited=rows_visited,
            rows_returned=len(projections),
            maintained_index_work=rows_visited,
        )
        metrics = BoundaryMetrics(
            lock_wait_ns=lock_wait_ns,
            cpu_time_ns=time.thread_time_ns() - cpu_started,
            wall_time_ns=time.monotonic_ns() - wall_started,
        )
        self._record_read_work(work, metrics)
        return ReadResult(
            version=version,
            cursor=version.cursor,
            state=state,
            projections=tuple(projections),
            work=work,
            metrics=metrics,
        )

    def _read_rollup_collision_fallback(
        self,
        request: ReadRequest,
        *,
        rows_visited: int,
        lock_wait_ns: int,
        cpu_started: int,
        wall_started: int,
    ) -> ReadResult:
        """Retry one moved optimistic rollup from a coherent immutable image."""

        if request.at_version is not None:
            raise VersionUnavailableError(
                "the requested Python inventory version moved during the rollup read"
            )
        attempted_work = WorkCounters(
            rows_visited=rows_visited,
            maintained_index_work=rows_visited,
        )
        attempted_cpu_ns = time.thread_time_ns() - cpu_started
        attempted_metrics = BoundaryMetrics(
            lock_wait_ns=lock_wait_ns,
            cpu_time_ns=attempted_cpu_ns,
            wall_time_ns=time.monotonic_ns() - wall_started,
        )
        fallback = self._read_snapshot_sync(request)
        # _read_snapshot_sync records the one logical request. Add the discarded
        # attempt to cumulative costs without counting a second request, then
        # expose the same combined costs on the returned boundary.
        self._record_read_work(attempted_work, attempted_metrics, count_request=False)
        fallback_cpu_ns = fallback.metrics.cpu_time_ns
        combined_metrics = BoundaryMetrics(
            bytes_copied=attempted_metrics.bytes_copied + fallback.metrics.bytes_copied,
            lock_wait_ns=attempted_metrics.lock_wait_ns + fallback.metrics.lock_wait_ns,
            cpu_time_ns=(None if fallback_cpu_ns is None else attempted_cpu_ns + fallback_cpu_ns),
            wall_time_ns=attempted_metrics.wall_time_ns + fallback.metrics.wall_time_ns,
        )
        combined_work = replace(
            fallback.work,
            rows_visited=attempted_work.rows_visited + fallback.work.rows_visited,
            maintained_index_work=(
                attempted_work.maintained_index_work + fallback.work.maintained_index_work
            ),
        )
        return replace(fallback, work=combined_work, metrics=combined_metrics)

    def _record_read_work(
        self,
        work: WorkCounters,
        metrics: BoundaryMetrics,
        *,
        count_request: bool = True,
    ) -> None:
        with self._work_lock:
            current = self._work_totals
            current_metrics = self._metrics_totals
            cpu_time_ns = (
                current_metrics.cpu_time_ns + metrics.cpu_time_ns
                if current_metrics.cpu_time_ns is not None and metrics.cpu_time_ns is not None
                else None
            )
            self._work_totals = WorkCounters(
                observations=current.observations + work.observations,
                unchanged=current.unchanged + work.unchanged,
                stale=current.stale + work.stale,
                resource_refused=current.resource_refused + work.resource_refused,
                rows_visited=current.rows_visited + work.rows_visited,
                rows_returned=current.rows_returned + work.rows_returned,
                maintained_index_work=(current.maintained_index_work + work.maintained_index_work),
                commits_visited=current.commits_visited + work.commits_visited,
                commits_returned=current.commits_returned + work.commits_returned,
                directories_read=current.directories_read + work.directories_read,
                entries_visited=current.entries_visited + work.entries_visited,
                files_visited=current.files_visited + work.files_visited,
                bytes_visited=current.bytes_visited + work.bytes_visited,
            )
            self._metrics_totals = BoundaryMetrics(
                bytes_copied=current_metrics.bytes_copied + metrics.bytes_copied,
                lock_wait_ns=current_metrics.lock_wait_ns + metrics.lock_wait_ns,
                cpu_time_ns=cpu_time_ns,
                wall_time_ns=current_metrics.wall_time_ns + metrics.wall_time_ns,
            )
            self._read_requests += int(count_request)

    def _project_query(
        self,
        query: ReadQuery,
        *,
        image: _ReadImage,
        entries_by_path: Mapping[str, FsEntry],
        children: Mapping[str, Sequence[FsEntry]],
    ) -> ProjectionResult:
        limited_rows = image.query_limits.get(query.query_id)
        if limited_rows is not None and isinstance(
            query,
            (
                DirectoryQuery,
                FilteredTreeQuery,
                GroupedTreeQuery,
                RollupQuery,
                NavigationQuery,
                RecentQuery,
                CatalogQuery,
            ),
        ):
            return QueryLimitProjection(
                query_id=query.query_id,
                query_kind=query.kind,
                max_work=query.max_work,
                rows_visited=limited_rows,
            )
        if isinstance(query, EntryQuery):
            entry = image.entry_lookups.get(query.path)
            if entry is not None:
                return EntryProjection(
                    query_id=query.query_id,
                    presence=EntryPresence.PRESENT,
                    entry=_semantic_entry(entry),
                )
            presence = (
                EntryPresence.ABSENT if image.state.coverage.complete else EntryPresence.UNKNOWN
            )
            return EntryProjection(query_id=query.query_id, presence=presence, entry=None)
        if isinstance(query, DirectoryQuery):
            return self._directory_projection(query, children, image=image)
        if isinstance(query, FilteredTreeQuery):
            return self._filtered_tree_projection(query, image.entries, image=image)
        if isinstance(query, GroupedTreeQuery):
            return self._grouped_tree_projection(query, image.entries, image=image)
        if isinstance(query, RollupQuery):
            options = RollupOptions(
                depth=query.max_depth,
                top=query.top,
                ext_top=query.extension_top,
                remaining_top=query.remaining_top,
                filename_top=query.filename_top,
                ext_rank=query.rank,
                max_nodes=query.max_nodes,
                ignored=query.ignored,
                encoding=query.encoding,
            )
            computed: SubtreeAggregateCache = {}
            try:
                payload = build_rollup(
                    entries_by_path,
                    children,
                    query.path,
                    options,
                    ancestor_gitignored=self._ancestor_gitignored(query.path, entries_by_path),
                    aggregates=ChainMap(computed, image.rollup_aggregates),
                    registry=self._registry,
                )
            finally:
                self._merge_subtree_aggregates(computed, image.rollup_epoch)
            return RollupProjection(query_id=query.query_id, payload=payload)
        if isinstance(query, NavigationQuery):
            presets = tuple((name, values) for name, values in query.presets)
            payload = self.navigation_tallies(
                presets,
                query.recency_windows,
                query.max_rows,
                now_ns=query.as_of_ns,
                entries=image.entries,
                revision=image.version.sequence,
            )
            return NavigationProjection(query_id=query.query_id, payload=payload)
        if isinstance(query, RecentQuery):
            return self._recent_projection(query, image.entries, entries_by_path)
        if isinstance(query, CatalogQuery):
            matches = _catalog_entry_filter(query)
            selected_records: list[CatalogRecord] = []
            for entry_index, entry in enumerate(image.entries):
                if entry_index > 0 and entry_index % _CATALOG_COOPERATIVE_YIELD_BATCH == 0:
                    time.sleep(_CATALOG_COOPERATIVE_YIELD_S)
                if matches(entry):
                    selected_records.append(
                        CatalogRecord(
                            path=entry.path,
                            logical_extension=entry.ext,
                            size=entry.size,
                            mtime_ns=entry.mtime_ns,
                        )
                    )
            selected_records.sort(key=lambda record: record.path.encode("utf-8"))
            records = tuple(selected_records)
            page = records[: query.max_rows]
            next_offset = len(page)
            total_matches = _bounded_count(len(records), query.count_cap, len(page))
            next_page = uuid.uuid4().hex if next_offset < len(records) else None
            if next_page is not None:
                with self._page_lock:
                    self._retain_page_memo_locked(
                        _CatalogPageMemo(
                            version=image.version,
                            state=image.state,
                            selection=_catalog_selection(query),
                            records=records,
                            total_matches=total_matches,
                            token=next_page,
                            offset=next_offset,
                        )
                    )
            return CatalogProjection(
                query_id=query.query_id,
                records=page,
                total_matches=total_matches,
                next_page=next_page,
            )
        return DiagnosticsProjection(
            query_id=query.query_id,
            payload=image.diagnostics,
        )

    def _directory_projection(
        self,
        query: DirectoryQuery,
        children: Mapping[str, Sequence[FsEntry]],
        *,
        image: _ReadImage,
    ) -> DirectoryProjection:
        rows = _directory_rows(
            children,
            path=query.path,
            max_depth=query.max_depth,
            include_ignored=query.include_ignored,
        )
        page = rows[: query.max_rows]
        next_offset = len(page)
        next_page = uuid.uuid4().hex if next_offset < len(rows) else None
        if next_page is not None:
            with self._page_lock:
                self._retain_page_memo_locked(
                    _DirectoryPageMemo(
                        version=image.version,
                        state=image.state,
                        path=query.path,
                        max_depth=query.max_depth,
                        include_ignored=query.include_ignored,
                        rows=tuple(rows),
                        token=next_page,
                        offset=next_offset,
                    )
                )
        return DirectoryProjection(
            query_id=query.query_id,
            entries=tuple(_semantic_entry(entry) for entry in page),
            next_page=next_page,
        )

    def _filtered_tree_projection(
        self,
        query: FilteredTreeQuery,
        entries: Sequence[FsEntry],
        *,
        image: _ReadImage,
    ) -> FilteredTreeProjection:
        selection = self._compile_inventory_filter(query.filter)
        ignored_dirs = (
            {} if selection.include_ignored else self._effective_ignored_directories(entries)
        )
        shallow: dict[str, list[FsEntry]] = {}
        kept = _TreeSelection(_ListedFolders(query.path, query.max_depth), shallow)
        for entry in _tree_leaves(entries, query.path, max_depth=query.max_depth, shallow=shallow):
            if self._filter_matches(entry, selection, ignored_dirs):
                kept.add(entry)
        rows = _directory_rows(
            _ChildRows(shallow),
            path=query.path,
            max_depth=query.max_depth,
            include_ignored=query.filter.include_ignored,
        )
        page, next_page = self._first_tree_page(
            query, kept, kept.rows(rows, _semantic_entry), image=image
        )
        return FilteredTreeProjection(
            query_id=query.query_id,
            entries=page,
            matching_leaves=kept.matching_leaves,
            matching_files=kept.matching_files,
            matching_bytes=kept.matching_bytes,
            next_page=next_page,
        )

    def _first_tree_page(
        self,
        query: FilteredTreeQuery,
        kept: _TreeSelection,
        selected: list[InventoryEntry],
        *,
        image: _ReadImage,
    ) -> tuple[tuple[InventoryEntry, ...], str | None]:
        """A filtered tree's first page, retaining the rest for *query*'s continuation."""

        page = tuple(selected[: query.max_rows])
        next_offset = len(page)
        next_page = uuid.uuid4().hex if next_offset < len(selected) else None
        if next_page is not None:
            with self._page_lock:
                self._retain_page_memo_locked(
                    _FilteredTreePageMemo(
                        version=image.version,
                        state=image.state,
                        query=query,
                        rows=tuple(selected),
                        matching_leaves=kept.matching_leaves,
                        matching_files=kept.matching_files,
                        matching_bytes=kept.matching_bytes,
                        token=next_page,
                        offset=next_offset,
                    )
                )
        return page, next_page

    def _grouped_tree_projection(
        self,
        query: GroupedTreeQuery,
        entries: Sequence[FsEntry],
        *,
        image: _ReadImage,
    ) -> GroupedTreeProjection:
        """Every group's filtered tree from one pass over *entries*.

        Each leaf is tested against the shared filter once and classified into its type
        group once; a group then only compares that group id and the leaf's mtime with
        its band. Asking for each group as its own filtered tree would repeat the whole
        pass per group: on 100,000 files File type's six groups take 0.62-0.69 s that way
        and 92-96 ms this way, and on a 380,000-entry folder 4.0-4.5 s against 0.42-0.48 s
        (measured in process, warm, 2026-11-15; `docs/design-system.md`, "Grouping the
        Files Tree", has the rest).
        """

        shared = self._compile_inventory_filter(query.filter)
        ignored_dirs = (
            {} if shared.include_ignored else self._effective_ignored_directories(entries)
        )
        # With no filter set, every leaf passes it, so the pass skips the test. A field added
        # to the filter is a filter set here too, so it is never skipped by mistake.
        unfiltered = query.filter == InventoryFilter(as_of_ns=query.filter.as_of_ns)
        group_queries = tuple(query.group_query(group) for group in query.groups)
        listed = _ListedFolders(query.path, query.max_depth)
        shallow: dict[str, list[FsEntry]] = {}
        kept = tuple(_TreeSelection(listed, shallow) for _group in query.groups)
        # Each group's own fields, as `_filter_matches` tests them past the shared filter:
        # its type group, then its age band (`_in_age_band`). A group of a type is looked
        # up by the leaf's type group; a group of no type is tested for every leaf.
        typed: dict[str, list[tuple[int | None, int | None, _TreeSelection]]] = {}
        untyped: list[tuple[int | None, int | None, _TreeSelection]] = []
        for group_query, selection in zip(group_queries, kept, strict=True):
            compiled = self._compile_inventory_filter(group_query.filter)
            member = (compiled.band_cutoff_ns, compiled.floor_ns, selection)
            if compiled.type_group is None:
                untyped.append(member)
            else:
                typed.setdefault(compiled.type_group, []).append(member)
        no_members: list[tuple[int | None, int | None, _TreeSelection]] = []
        by_extension = shared.group_by_extension
        for entry in _tree_leaves(entries, query.path, max_depth=query.max_depth, shallow=shallow):
            if not unfiltered and not self._filter_matches(entry, shared, ignored_dirs):
                continue
            mtime_ns = entry.mtime_ns
            if typed:
                for band_cutoff_ns, floor_ns, selection in typed.get(
                    self._group_type_id(entry, by_extension), no_members
                ):
                    if band_cutoff_ns is not None and mtime_ns < band_cutoff_ns:
                        continue
                    if floor_ns is not None and mtime_ns >= floor_ns:
                        continue
                    selection.add(entry)
            for band_cutoff_ns, floor_ns, selection in untyped:
                if band_cutoff_ns is not None and mtime_ns < band_cutoff_ns:
                    continue
                if floor_ns is not None and mtime_ns >= floor_ns:
                    continue
                selection.add(entry)

        rows = _directory_rows(
            _ChildRows(shallow),
            path=query.path,
            max_depth=query.max_depth,
            include_ignored=query.filter.include_ignored,
        )
        # A leaf row is the same in every group that keeps it, so it crosses once.
        semantic: dict[str, InventoryEntry] = {}

        def semantic_once(entry: FsEntry) -> InventoryEntry:
            row = semantic.get(entry.path)
            if row is None:
                row = semantic[entry.path] = _semantic_entry(entry)
            return row

        projections: list[TreeGroupProjection] = []
        for group, group_query, selection in zip(query.groups, group_queries, kept, strict=True):
            page, next_page = self._first_tree_page(
                group_query, selection, selection.rows(rows, semantic_once), image=image
            )
            projections.append(
                TreeGroupProjection(
                    key=group.key,
                    entries=page,
                    matching_leaves=selection.matching_leaves,
                    matching_files=selection.matching_files,
                    matching_bytes=selection.matching_bytes,
                    next_page=next_page,
                )
            )
        return GroupedTreeProjection(query_id=query.query_id, groups=tuple(projections))

    def _group_type_id(self, entry: FsEntry, by_extension: dict[str, str]) -> str:
        """The type group Group by places *entry* in, as `_filter_matches` tests it: a
        symlink in Other, since a link is no kind of file, and anything else where the
        registry classifies it."""

        if entry.type == "symlink":
            return _OTHER_GROUP
        return self._registry_group_id(entry, by_extension)

    def _filter_matches(
        self,
        entry: FsEntry,
        selection: _CompiledInventoryFilter,
        ignored_dirs: Mapping[str, bool],
    ) -> bool:
        if not selection.include_ignored and (
            entry.gitignored or ignored_dirs.get(entry.parent, False)
        ):
            return False
        if entry.type == "symlink":
            if selection.rejects_symlinks:
                return False
            # A group places a symlink as it places a file: an age band by the link's
            # own mtime, and File type in Other, since a link is no kind of file.
            if selection.type_group is not None and selection.type_group != _OTHER_GROUP:
                return False
            return self._in_age_band(entry, selection)
        if selection.minimum_size is not None and entry.size < selection.minimum_size:
            return False
        if selection.cutoff_ns is not None and entry.mtime_ns < selection.cutoff_ns:
            return False
        if not self._in_age_band(entry, selection):
            return False
        if selection.extensions or selection.filenames:
            # `ascii_casefold`, not `str.lower()`: the contract pins the alphabet the
            # fold covers, and `str.lower()` folds all of Unicode. The two agree on
            # ASCII and diverge past it, so a filter matching `archive.TÜRKÇE` here
            # would be dropped by a provider folding only ASCII, and nothing above the
            # boundary could attribute the difference.
            lowered_ext = ascii_casefold(entry.ext)
            extension_match = lowered_ext in selection.extensions or any(
                lowered_ext.endswith(extension) for extension in selection.semantic_suffixes
            )
            filename_match = ascii_casefold(entry.name) in selection.filenames
            if not extension_match and not filename_match:
                return False
        if selection.type_families:
            family_id = self._registry_family_id(entry.ext)
            if family_id is None or family_id not in selection.type_families:
                return False
        return (
            selection.type_group is None
            or self._registry_group_id(entry, selection.group_by_extension) == selection.type_group
        )

    def _compile_inventory_filter(self, selection: InventoryFilter) -> _CompiledInventoryFilter:
        """Normalize query constants once rather than once per indexed entry."""

        extensions = frozenset(ascii_casefold(value) for value in selection.extensions)
        return _CompiledInventoryFilter(
            include_ignored=selection.include_ignored,
            extensions=extensions,
            semantic_suffixes=tuple(
                extension
                for extension in extensions
                if self._registry_family_id(extension) is not None
            ),
            filenames=frozenset(ascii_casefold(value) for value in selection.filenames),
            type_families=frozenset(selection.type_families),
            cutoff_ns=(
                selection.as_of_ns - int(selection.recency_seconds * _NANOSECONDS_PER_SECOND)
                if selection.as_of_ns is not None and selection.recency_seconds is not None
                else None
            ),
            band_cutoff_ns=(
                selection.as_of_ns - int(selection.band_within_seconds * _NANOSECONDS_PER_SECOND)
                if selection.as_of_ns is not None and selection.band_within_seconds is not None
                else None
            ),
            floor_ns=(
                selection.as_of_ns - int(selection.older_than_seconds * _NANOSECONDS_PER_SECOND)
                if selection.as_of_ns is not None and selection.older_than_seconds is not None
                else None
            ),
            type_group=selection.type_group,
            group_by_extension={},
            minimum_size=selection.minimum_size,
            # The filters drop symlinks, which are no file of any type, size, or age; a
            # group keeps them (`_filter_matches`).
            rejects_symlinks=bool(
                selection.extensions
                or selection.filenames
                or selection.type_families
                or selection.recency_seconds
                or selection.minimum_size
            ),
        )

    @staticmethod
    def _in_age_band(entry: FsEntry, selection: _CompiledInventoryFilter) -> bool:
        """Whether *entry*'s mtime is inside the filter's age band, if it has one."""

        if selection.band_cutoff_ns is not None and entry.mtime_ns < selection.band_cutoff_ns:
            return False
        return selection.floor_ns is None or entry.mtime_ns < selection.floor_ns

    def _registry_group_id(self, entry: FsEntry, by_extension: dict[str, str]) -> str:
        """The display group the registry classifies *entry* into (`other` when it does
        not recognize it), as `category_for_file` answers for the type filter."""

        named = self._registry.name_group_id(entry.name)
        if named is not None:
            return named
        group = by_extension.get(entry.ext)
        if group is None:
            group = self._registry.classify("", entry.ext).group_id
            by_extension[entry.ext] = group
        return group

    def _registry_family_id(self, extension: str) -> str | None:
        match = self._registry.match("", extension)
        return match.kind.family_id if match is not None else None

    @staticmethod
    def _effective_ignored_directories(entries: Sequence[FsEntry]) -> dict[str, bool]:
        resolved: dict[str, bool] = {"": False}
        directories = sorted(
            (entry for entry in entries if entry.type == "dir" and entry.path),
            key=lambda entry: _depth_of(entry.path),
        )
        for entry in directories:
            resolved[entry.path] = entry.gitignored or resolved.get(entry.parent, False)
        return resolved

    def _recent_projection(
        self,
        query: RecentQuery,
        entries: Sequence[FsEntry],
        entries_by_path: Mapping[str, FsEntry],
    ) -> RecentProjection:
        selection = self._compile_inventory_filter(query.filter)
        ignored_dirs = (
            {} if selection.include_ignored else self._effective_ignored_directories(entries)
        )
        matching = [
            entry
            for entry in entries
            if entry.type == "file"
            and (not query.prefix or entry.path.startswith(query.prefix))
            and self._filter_matches(entry, selection, ignored_dirs)
        ]
        # Two orders, and they are different questions.
        #
        # Selection ranks ignored last, then newest, then canonical path. Presentation
        # then restores pure recency within the page that survived.
        #
        # Demoting ignored entries is deliberate and load-bearing: an `npm install` writes
        # thousands of files at once, and a pure recency ranking would hand back ten
        # `node_modules` entries and none of the caller's own work, which is a useless
        # answer to "what have I been working on".
        #
        # Applying it in *every* branch is the change. It used to fire only when the match
        # count exceeded the row bound, so the same query name carried two different
        # ranking contracts and which one a caller received depended on how many rows
        # happened to match. A rule that appears at a threshold cannot be agreed with a
        # second provider, and cannot be tested without knowing the corpus size.
        #
        # The path is the final key in both sorts because it is unique within one index,
        # which makes each total. A stable sort on time alone leaves ties resolved by
        # whatever order `entries` was built in, and that is not a contract.
        matching.sort(key=lambda entry: (entry.gitignored, -entry.mtime_ns, entry.path))
        total = len(matching)
        capped = matching[: query.max_rows]
        capped.sort(key=lambda entry: (-entry.mtime_ns, entry.path))
        ignored_directories: set[str] = set()
        seen: set[str] = set()
        for entry in capped:
            ancestor = entry.parent
            # Siblings share their entire ancestor chain. Once a directory has been
            # visited, its parents have too; work scales with distinct ancestors.
            while ancestor and ancestor not in seen:
                seen.add(ancestor)
                candidate = entries_by_path.get(ancestor)
                if candidate is not None and candidate.gitignored:
                    ignored_directories.add(ancestor)
                ancestor = ancestor.rpartition("/")[0]
        return RecentProjection(
            query_id=query.query_id,
            entries=tuple(
                RecentRecord(entry.path, entry.ext, entry.size, entry.mtime_ns, entry.gitignored)
                for entry in capped
            ),
            total_matches=_bounded_count(total, query.count_cap, len(capped)),
            gitignored_directories=tuple(sorted(ignored_directories)),
        )

    @staticmethod
    def _projection_rows(projection: ProjectionResult) -> int:
        return projection_rows(projection)

    def _valid_relative_path(self, rel: str) -> bool:
        path = PurePosixPath(rel)
        return (
            bool(rel)
            and "\\" not in rel
            and not path.is_absolute()
            and ".." not in path.parts
            and path.as_posix() == rel
            and is_visible_segment(rel, self._config.hidden_allowlist)
        )

    def _has_native_parent(self, rel: str) -> bool:
        """Reject hints through symlink ancestors, including links inside the root."""

        native = native_inventory_path(rel)
        root = self._root
        if native is None or root is None:
            return False
        target = root / native
        try:
            return target.is_relative_to(root) and target.parent.resolve() == target.parent
        # Python 3.12 reports a symbolic link loop on the way as RuntimeError.
        except (OSError, RuntimeError):
            return False

    async def _refresh_path(
        self,
        observation: RefreshObservation,
        *,
        gitignore_check: Callable[[Path, bool], bool] | None,
        max_depth: int | None = None,
    ) -> bool:
        root = self._root
        if root is None:
            raise InventoryClosedError("the Python inventory handle has no open root")
        rel = observation.path
        # `rel` is the contract's canonical identity and the store's key; the filesystem
        # only answers to the name it gave us. This is one of the three places the
        # provider crosses back, and the inverse is total on anything the walker stored,
        # so `None` here means a caller invented a path no platform name produces.
        native_rel = native_inventory_path(rel)
        if native_rel is None:
            return False
        target = root / native_rel
        existing = self.get(rel)
        self.invalidate(rel)
        token = self.capture_write_token(rel)

        def observe() -> tuple[bool, os.stat_result | None]:
            # Priority, watcher and activity hints share the same no-follow scope.
            if not self._has_native_parent(rel):
                return False, None
            try:
                return True, target.lstat()
            except OSError as error:
                if not _hidden_from_stat(error):
                    raise
                LOG.debug("inventory: refresh finds %s not visible: %s", rel, error)
                return True, None

        allowed, stat_result = await asyncio.to_thread(observe)
        if not allowed:
            return False
        if stat_result is None:
            if self.capture_write_token(rel) == token:
                self.remove(rel)
            return True
        # Watcher, activity, and explicit refreshes may observe the same path
        # concurrently. The filesystem read must retain its generation across the
        # await, just like a walker's delayed directory finalization.
        if self.capture_write_token(rel) != token:
            return True
        parent = rel.rpartition("/")[0]
        try:
            gitignored = bool(
                gitignore_check(target, stat_module.S_ISDIR(stat_result.st_mode))
                if gitignore_check is not None
                else False
            )
        except Exception:
            gitignored = existing.gitignored if existing is not None else False
        if stat_module.S_ISLNK(stat_result.st_mode):
            entry = FsEntry.for_observed_symlink(
                path=rel,
                parent=parent,
                name=rel.rpartition("/")[2],
                size=stat_result.st_size,
                mtime_ns=stat_result.st_mtime_ns,
                gitignored=gitignored,
            )
            self.apply_live_entry(entry)
        elif stat_module.S_ISDIR(stat_result.st_mode):
            if observation.kind is ObservationKind.DELETED and existing is not None:
                self.remove(rel)
            await self.rewalk_subtree(
                rel,
                gitignore_check=gitignore_check,
                gitignore_prepared=True,
                max_depth=max_depth,
            )
        elif stat_module.S_ISREG(stat_result.st_mode):
            self.apply_live_entry(
                FsEntry.for_stat(
                    path=rel,
                    parent=parent,
                    name=rel.rpartition("/")[2],
                    stat=stat_result,
                    gitignored=gitignored,
                    existing=existing,
                )
            )
        else:
            # Keep refresh semantics aligned with the boot walker: the browser
            # wire cannot represent sockets, FIFOs, or device nodes.
            self.remove(rel)

        return True

    def _reset_batch(self) -> ChangeBatch:
        with self._rollup_cache_lock:
            sequence = self._rollup_generation
            entry_count = len(self._entries)
            directory_count = self._directories_indexed
            state = self._state_for(
                self._status,
                entries_observed=entry_count,
                files_indexed=self._files_indexed,
                directory_count=directory_count,
            )
        version = self._version(sequence)
        return ChangeBatch(
            cursor=version.cursor,
            version=version,
            state=state,
            reset=True,
        )

    # Reads

    def status(self) -> IndexStatus:
        return self._status

    def get(self, path: str) -> FsEntry | None:
        return self._entries.get(path)

    def has_direct_child(self, path: str) -> bool:
        """Return whether *path* has a child already present in the index."""

        return self._direct_child_counts.get(path, 0) > 0

    def entries(
        self,
        scope: Literal["root-depth-2", "all-known"] = "all-known",
        *,
        max_depth: int | None = None,
    ) -> list[FsEntry]:
        """Snapshot of currently-known entries filtered by scope.

        ``root-depth-2`` returns entries at depth 0–2 (matches the
        default ``/api/tree`` first-paint).
        ``all-known`` returns everything currently in the index.
        """

        if scope == "all-known":
            base = list(self._entries.values())
        elif scope == "root-depth-2":
            depth_cap = 2 if max_depth is None else max_depth
            base = [e for e in self._entries.values() if _depth_of(e.path) <= depth_cap]
        else:  # pragma: no cover — type-checked at the boundary
            raise ValueError(f"unknown scope: {scope!r}")
        return base

    def files_indexed(self) -> int:
        return self._files_indexed

    def rollup_revision(self) -> int:
        """Counter that advances on every index write.

        A rollup response is a pure function of the index contents and the
        request's bounds, so an unchanged revision means an unchanged body.
        That is what lets ``/api/rollup`` answer a repeat request with a
        validator instead of re-aggregating and re-serializing the same
        answer. Advances constantly during a scan, which is correct: the
        answer really is changing then.
        """

        with self._rollup_cache_lock:
            return self._rollup_generation

    def root_summary(
        self,
        *,
        entries: Sequence[FsEntry] | None = None,
    ) -> dict[str, int]:
        """Whole-index file counts and bytes, split by gitignore status.

        The per-directory ``total_files`` / ``total_size`` aggregates
        are gitignore-blind, and they have to stay that way: a folder's
        size is its size. But the nav header wants to say how much of
        the tree is tracked versus ignored, and summing top-level
        children cannot answer that — ignored files nested under
        tracked directories would be counted as tracked.

        One pass over the entries is the honest way to get it. Navigation
        requests use :meth:`navigation_tallies` to perform the same calculation
        alongside filter counts; this focused method avoids doing that extra work for
        callers that need only the summary.
        """

        snapshot = self.entries(scope="all-known") if entries is None else entries
        files = size = ignored_files = ignored_size = 0
        for entry in snapshot:
            if entry.type != "file":
                continue
            if entry.gitignored:
                ignored_files += 1
                ignored_size += entry.size or 0
            else:
                files += 1
                size += entry.size or 0
        return {
            "files": files,
            "size": size,
            "ignored_files": ignored_files,
            "ignored_size": ignored_size,
        }

    def navigation_tallies(
        self,
        presets: Sequence[tuple[str, Collection[str]]],
        recency_windows: Sequence[tuple[str, float]],
        limit: int = 200,
        *,
        now_ns: int | None = None,
        entries: Sequence[FsEntry] | None = None,
        revision: int | None = None,
    ) -> NavigationTallies:
        """
        Return root, file-type, and cumulative recency tallies in one index pass.

        Every row is ``[key, tracked_files, ignored_files]``. Keeping the two
        populations separate lets the browser use the same snapshot when the user
        changes whether gitignored files are shown.

        Pass *revision* -- the value :meth:`rollup_revision` reported when
        *entries* was snapshotted -- to memoize the result. The pass costs one
        visit per file entry, so on a settled index every root request would
        otherwise redo the same half-second of work, once per open tab. Omit it
        for a self-contained tally.
        """

        snapshot = self.entries(scope="all-known") if entries is None else entries
        current_ns = time.time_ns() if now_ns is None else now_ns
        if revision is None:
            base = self._compute_navigation_tallies(presets, limit, snapshot)
            return _with_recency(base, recency_windows, current_ns)
        # Everything the pass depends on, and nothing else. The bounds and the
        # preset definitions are caller-supplied, so they belong in the key
        # even though the server passes module constants: a key that assumed
        # them would hand a future second caller the first one's shape.
        #
        # No clock term, deliberately. An earlier version keyed on a rounded
        # second, which fails exactly where this is needed: at 400,000 entries
        # the pass takes about two seconds, so every request landed in a later
        # bucket than the one before it and the memo never hit. The recency
        # windows are the only clock-dependent part, and they are now answered
        # from sorted mtimes below rather than recomputed.
        key = (
            revision,
            limit,
            tuple((preset_id, tuple(sorted(values))) for preset_id, values in presets),
        )
        with self._navigation_tally_lock:
            memo = self._navigation_tally_memo
            if memo is not None and memo[0] == key:
                base = memo[1]
            else:
                started = time.monotonic()
                base = self._compute_navigation_tallies(presets, limit, snapshot)
                finished = time.monotonic()
                self._navigation_tally_memo = (key, base)
                self._navigation_tally_at = finished
                self._navigation_tally_cost_s = finished - started
        return _with_recency(base, recency_windows, current_ns)

    def navigation_tallies_fresh_within(
        self,
        presets: Sequence[tuple[str, Collection[str]]],
        recency_windows: Sequence[tuple[str, float]],
        limit: int,
        *,
        min_stale_s: float,
        now_ns: int | None = None,
    ) -> NavigationTallies | None:
        """The memoized tallies if they are still current, else None.

        Cheap enough for the event loop: a nonblocking lock attempt, a tuple
        compare, and a clock read, with no index pass or snapshot. Contention is
        a cache miss rather than a wait because the same lock is held across the
        O(index) worker pass. That is the point of having this separate: the
        caller can find out whether it needs to pay O(index) *before* paying the
        O(index) list copy that feeding the pass requires.

        Freshness is by age rather than by revision because during a walk
        ``rollup_revision`` advances on every write -- roughly ninety times a
        second at the emit batch size -- so a revision test can never hold
        while scanning, which is exactly when the pass is most expensive and
        most repeated. The numbers are already labelled provisional to the
        client (``tally_cache_status``), so serving them a beat stale says
        nothing new; recomputing them per request during a scan is what the
        client never asked for.

        The bound is *at least* ``min_stale_s`` and at least as long as the
        last pass took. Deriving it from the measured cost is what keeps it
        right across corpus sizes: the pass visits every entry, so a bound
        that is generous at ten thousand files starves the event loop at a
        million. Refusing to spend more than about half the time recomputing a
        number the client is already told is provisional is the rule; the
        constant is only the floor for a tree small enough that the pass is
        free.
        """

        key_presets = tuple((preset_id, tuple(sorted(values))) for preset_id, values in presets)
        if not self._navigation_tally_lock.acquire(blocking=False):
            return None
        try:
            memo = self._navigation_tally_memo
            if memo is None:
                return None
            memo_key, base = memo
            # Everything after the revision is what this caller's shape has to
            # match; a different limit or preset set is a different question.
            if memo_key[1:] != (limit, key_presets):
                return None
            # An unchanged revision *proves* the memo current, so age has
            # nothing to add and must not gate it. Letting it do so killed this
            # fast path exactly where it should always hit: the timestamp is
            # written only when the pass runs, so once a walk finishes and the
            # revision stops moving, the memo aged past the bound and every
            # later poll missed forever -- each one then paying a full index
            # copy before discovering the revision had not moved after all.
            #
            # The bound is a concession to a revision that is *moving*, which
            # is the scan. It has no business deciding anything once the tree
            # has settled.
            if memo_key[0] != self._rollup_generation:
                bound = max(min_stale_s, self._navigation_tally_cost_s)
                if time.monotonic() - self._navigation_tally_at > bound:
                    return None
        finally:
            self._navigation_tally_lock.release()
        current_ns = time.time_ns() if now_ns is None else now_ns
        return _with_recency(base, recency_windows, current_ns)

    def navigation_tallies_snapshotting(
        self,
        presets: Sequence[tuple[str, Collection[str]]],
        recency_windows: Sequence[tuple[str, float]],
        limit: int,
    ) -> NavigationTallies:
        """Take the index snapshot and compute the tallies, both off the loop.

        The snapshot is a list copy of every known entry -- 300,000 of them on
        the bench corpus -- so taking it in the caller means the event loop
        pays it even when the pass that needs it is about to be memoized away.
        Pairing the two here lets the route hand the whole cost to a thread.
        """

        # One lock covering both reads, for two reasons that happen to share a fix.
        #
        # This is the first call site that reads the index from a worker thread
        # rather than from the event loop, so the writers' lock was no longer
        # doing anything for this reader. Benign under the GIL today -- a
        # ``list(dict.values())`` does not tear -- and not benign on a
        # free-threaded build, which CI already exercises on 3.14.
        #
        # And the revision has to be read with the snapshot, not after it. The
        # walker can write in between, which keys the memo to a revision newer
        # than the contents it summarizes; if that lands on the walk's final
        # writes, the settled tree serves under-counted tallies from that memo
        # forever, because the revision never advances again to evict it. A
        # narrow window with a permanent consequence.
        with self._rollup_cache_lock:
            snapshot = list(self._entries.values())
            revision = self._rollup_generation
        return self.navigation_tallies(
            presets,
            recency_windows,
            limit,
            entries=snapshot,
            revision=revision,
        )

    def _compute_navigation_tallies(
        self,
        presets: Sequence[tuple[str, Collection[str]]],
        limit: int,
        snapshot: Sequence[FsEntry],
    ) -> _NavigationTallyBase:
        """One pass over *snapshot*, with nothing in it that depends on the clock.

        Recency is the only clock-dependent part, and bucketing it here would
        tie the whole result to the moment it was computed. Instead the pass
        collects sorted mtimes, which the caller searches per window. That
        keeps everything above memoizable on the index revision alone.
        """

        files = size = ignored_files = ignored_size = 0
        tracked_mtimes: array[int] = array("q")
        ignored_mtimes: array[int] = array("q")
        extension_counts: dict[str, list[int]] = {}
        canonical_extension_counts: dict[str, list[int]] = {}
        family_counts: dict[str, list[int]] = {}
        preset_counts: dict[str, list[int]] = {}
        normalized_presets: list[tuple[str, frozenset[str], frozenset[str]]] = []
        for preset_id, values in presets:
            extensions: set[str] = set()
            names: set[str] = set()
            for value in values:
                normalized = ascii_casefold(value)
                (extensions if normalized.startswith(".") else names).add(normalized)
            preset_counts[preset_id] = [0, 0]
            normalized_presets.append((preset_id, frozenset(extensions), frozenset(names)))
        # Each distinct extension is classified once. Classifying every file twice was
        # four fifths of the pass: 1.7 s of a 300,000-file pass, measured with
        # ``explorations/tree-summary-storm/profile_pass.py``. A name decides its own
        # classification only when the registry lists it (``classifies_by_name``).
        by_extension: dict[str, FileTypeClassification] = {}
        for entry_index, entry in enumerate(snapshot):
            if entry_index > 0 and entry_index % _NAVIGATION_TALLY_COOPERATIVE_YIELD_BATCH == 0:
                time.sleep(_NAVIGATION_TALLY_COOPERATIVE_YIELD_S)
            if entry.type != "file":
                continue
            ignored_index = 1 if entry.gitignored else 0
            if entry.gitignored:
                ignored_files += 1
                ignored_size += entry.size or 0
            else:
                files += 1
                size += entry.size or 0

            ext = ascii_casefold(entry.ext)
            extension_classification = by_extension.get(ext)
            if extension_classification is None:
                extension_classification = self._registry.classify("", ext)
                by_extension[ext] = extension_classification
            if ext:
                row = extension_counts.get(ext)
                if row is None:
                    row = [0, 0]
                    extension_counts[ext] = row
                row[ignored_index] += 1

                canonical = extension_classification.canonical_extension or ext
                canonical_row = canonical_extension_counts.setdefault(canonical, [0, 0])
                canonical_row[ignored_index] += 1

                if extension_classification.family_id is not None:
                    family_row = family_counts.setdefault(
                        extension_classification.family_id,
                        [0, 0],
                    )
                    family_row[ignored_index] += 1

            name = ascii_casefold(entry.name)
            semantic_category = (
                self._registry.classify(name, ext).group_id
                if self._registry.classifies_by_name(name)
                else extension_classification.group_id
            )
            for preset_id, preset_extensions, preset_names in normalized_presets:
                if (
                    preset_id == semantic_category
                    or ext in preset_extensions
                    or name in preset_names
                ):
                    preset_counts[preset_id][ignored_index] += 1

            (ignored_mtimes if entry.gitignored else tracked_mtimes).append(entry.mtime_ns)

        summary = {
            "files": files,
            "size": size,
            "ignored_files": ignored_files,
            "ignored_size": ignored_size,
        }
        ranked = sorted(
            extension_counts.items(),
            key=lambda item: (-(item[1][0] + item[1][1]), item[0]),
        )
        extension_rows: list[list[object]] = [
            [ext, counts[0], counts[1]] for ext, counts in ranked[:limit]
        ]
        canonical_ranked = sorted(
            canonical_extension_counts.items(),
            key=lambda item: (-(item[1][0] + item[1][1]), item[0]),
        )
        canonical_rows: list[list[object]] = [
            [ext, counts[0], counts[1]] for ext, counts in canonical_ranked[:limit]
        ]
        family_rows: list[list[object]] = [
            [family_id, counts[0], counts[1]]
            for family_id, counts in sorted(
                family_counts.items(),
                key=lambda item: (-(item[1][0] + item[1][1]), item[0]),
            )
        ]
        preset_rows: list[list[object]] = [
            [preset_id, counts[0], counts[1]] for preset_id, counts in preset_counts.items()
        ]
        registry = self._registry
        tracked_mtimes = array("q", sorted(tracked_mtimes))
        ignored_mtimes = array("q", sorted(ignored_mtimes))
        oldest_mtime_ns = min(
            tracked_mtimes[0] if tracked_mtimes else 0,
            ignored_mtimes[0] if ignored_mtimes else 0,
        )
        if not tracked_mtimes:
            oldest_mtime_ns = ignored_mtimes[0] if ignored_mtimes else 0
        elif not ignored_mtimes:
            oldest_mtime_ns = tracked_mtimes[0]
        newest_mtime_ns = max(
            tracked_mtimes[-1] if tracked_mtimes else 0,
            ignored_mtimes[-1] if ignored_mtimes else 0,
        )
        return _NavigationTallyBase(
            summary=summary,
            file_type_registry={
                "schema_version": registry.schema_version,
                "revision": registry.revision,
                "fingerprint": registry.fingerprint,
            },
            extensions=extension_rows,
            canonical_extensions=canonical_rows,
            type_families=family_rows,
            type_presets=preset_rows,
            tracked_mtimes=tracked_mtimes,
            ignored_mtimes=ignored_mtimes,
            oldest_mtime_ns=oldest_mtime_ns,
            newest_mtime_ns=newest_mtime_ns,
        )

    def file_type_tallies(
        self,
        presets: Sequence[tuple[str, Collection[str]]],
        limit: int = 200,
        *,
        entries: Sequence[FsEntry] | None = None,
    ) -> tuple[list[list[object]], list[list[object]]]:
        """Return extension and aggregate-preset rows in one index pass.

        Both shapes are ``[key, tracked_files, ignored_files]``. Dotted
        preset tokens match the indexed logical extension; other tokens
        match a complete filename case-insensitively. A file is counted
        at most once per preset.
        """

        tallies = self.navigation_tallies(presets, (), limit=limit, entries=entries)
        return tallies["extensions"], tallies["type_presets"]

    def extension_tally(self, limit: int = 200) -> list[list[object]]:
        """``[ext, tracked_files, ignored_files]`` rows, most frequent first.

        The nav's extension filter cannot tally from the Quick File
        catalog: ``catalog_files`` drops gitignored entries by design
        (nobody wants to fuzzy-find into ``node_modules``), so a menu
        built from it undercounts every extension the tree still shows
        while gitignored rows are visible.

        Tracked and ignored are kept apart rather than summed so the
        menu can report whichever total matches the user's current
        gitignored setting instead of one that is wrong half the time.

        Bounded by ``limit`` on the way out; the tail of one-off
        extensions is exactly what a filter menu does not need.
        """

        rows, _presets = self.file_type_tallies((), limit=limit)
        return rows

    def rollup(
        self,
        path: str,
        *,
        depth: int,
        top: int,
        ext_top: int,
        remaining_top: int = ROLLUP_FILE_TYPE_REMAINING_LIMIT,
        filename_top: int = ROLLUP_FILE_TYPE_FILENAME_LIMIT,
        ext_rank: RollupRank = "bytes",
        max_nodes: int | None = None,
        ignored: RollupIgnored = "include",
        encoding: RollupEncoding = "json",
    ) -> RollupResult | None:
        """Return the bounded rollup for an indexed directory."""

        options = RollupOptions(
            depth=depth,
            top=top,
            ext_top=ext_top,
            remaining_top=remaining_top,
            filename_top=filename_top,
            ext_rank=ext_rank,
            max_nodes=ROLLUP_DEFAULT_NODES if max_nodes is None else max_nodes,
            ignored=ignored,
            encoding=encoding,
        )
        try:
            return self._build_rollup_pass(path, options, self._rollup_view(path))
        except _RollupViewMoved:
            # A write landed between two optimistic reads. Retrying from one
            # immutable image is the rare collision path: ordinary rollups
            # still copy only the requested entry's ancestor chain and the
            # child buckets they visit.
            return self._build_rollup_pass(path, options, self._rollup_snapshot())

    def _build_rollup_pass(
        self,
        path: str,
        options: RollupOptions,
        view: tuple[
            Mapping[str, FsEntry],
            Mapping[str, Sequence[FsEntry]],
            Mapping[str, SubtreeAggregate],
            int,
        ],
    ) -> RollupResult | None:
        """Build and retire one optimistic or immutable rollup pass."""

        entries, children_by_parent, retained_aggregates, snapshot_epoch = view
        # Reads fall through to the shared memo; writes land in ``computed``.
        # ``build_rollup`` runs in a worker thread while the walker keeps
        # mutating the index on the event loop, so writing the shared memo in
        # place would let an aggregate computed here land *after* a newer
        # write evicted it, leaving a tally that is wrong and never corrects
        # itself. Keeping this pass's own results separate also means the
        # guarded merge below touches only what this pass actually computed
        # rather than everything already cached.
        computed: SubtreeAggregateCache = {}
        try:
            result = build_rollup(
                entries,
                children_by_parent,
                path,
                options,
                ancestor_gitignored=self._ancestor_gitignored(path, entries),
                aggregates=ChainMap(
                    computed,
                    cast(SubtreeAggregateCache, retained_aggregates),
                ),
                registry=self._registry,
            )
        except BaseException:
            # The pass is still counted in flight; retiring it here keeps a
            # failed rollup from pinning the eviction-epoch map forever.
            self._merge_subtree_aggregates({}, snapshot_epoch)
            raise
        self._merge_subtree_aggregates(computed, snapshot_epoch)
        return result

    def _merge_subtree_aggregates(
        self,
        memo: SubtreeAggregateCache,
        snapshot_epoch: int,
    ) -> None:
        """Publish aggregates from one rollup pass, dropping the stale ones.

        A directory is only republished when nothing has evicted it since
        *snapshot_epoch* — the epoch that was current when the pass took its
        entry snapshot. Anything evicted after that was computed from data the
        walker has already moved past, so it is discarded rather than cached.
        """

        with self._rollup_cache_lock:
            for directory_path, aggregate in memo.items():
                if self._aggregate_evicted_at.get(directory_path, 0) <= snapshot_epoch:
                    self._subtree_aggregates[directory_path] = aggregate
            self._rollup_passes_in_flight -= 1
            if self._rollup_passes_in_flight == 0:
                # The map only exists to let a merge refuse an aggregate the
                # walker has moved past. With no pass in flight there is no
                # merge left to consult it, so every epoch in it is now dead
                # weight. Without this it grows with every directory path seen
                # in the process lifetime rather than with the directory count,
                # and a long session over a churning tree (build outputs,
                # node_modules reinstalls, temp dirs) never gives any of it back.
                self._aggregate_evicted_at.clear()

    def _rollup_view(
        self,
        path: str,
    ) -> tuple[
        Mapping[str, FsEntry],
        Mapping[str, Sequence[FsEntry]],
        Mapping[str, SubtreeAggregate],
        int,
    ]:
        """Return a bounded optimistic view tied to one eviction epoch.

        The reducer needs only the selected entry and its strict ancestors
        from the entry map, so those are copied under the writer lock. Child
        buckets and retained aggregates stay lazy for the normal path, but
        every lookup verifies the same epoch. A concurrent write therefore
        asks :meth:`rollup` to retry from an immutable image instead of mixing
        pre-write aggregates with post-write topology.
        """

        with self._rollup_cache_lock:
            epoch = self._aggregate_epoch
            entries: dict[str, FsEntry] = {}
            cursor = path
            while True:
                entry = self._entries.get(cursor)
                if entry is not None:
                    entries[cursor] = entry
                if not cursor:
                    break
                cursor = cursor.rpartition("/")[0]
            self._rollup_passes_in_flight += 1
        return (
            MappingProxyType(entries),
            _ChildrenView(self, epoch),
            _AggregateView(self, epoch),
            epoch,
        )

    def _rollup_snapshot(
        self,
    ) -> tuple[
        Mapping[str, FsEntry],
        Mapping[str, Sequence[FsEntry]],
        Mapping[str, SubtreeAggregate],
        int,
    ]:
        """Capture the full immutable fallback used only after a live-view collision."""

        with self._rollup_cache_lock:
            entries = dict(self._entries)
            retained_aggregates = dict(self._subtree_aggregates)
            epoch = self._aggregate_epoch
            self._rollup_passes_in_flight += 1
        return (
            MappingProxyType(entries),
            MappingProxyType(_children_for(tuple(entries.values()))),
            MappingProxyType(retained_aggregates),
            epoch,
        )

    def _evict_subtree_aggregates(self, path: str, *, is_dir: bool) -> None:
        """Drop the cached aggregate for *path* and every ancestor up to root.

        Caller must hold ``_rollup_cache_lock``.

        A directory's aggregate summarizes everything beneath it, so a write
        at *path* only invalidates *path* and its ancestors; sibling subtrees
        stay valid and are reused, which is what keeps a rollup during a scan
        proportional to what moved rather than to the whole index.

        Only directories are tracked. Eviction epochs are recorded even for a
        directory that holds no aggregate right now, because a rollup pass
        already in flight may be about to publish one, and the epoch is what
        tells the merge to refuse it. Files are skipped so the epoch map stays
        proportional to the directory count rather than the entry count.

        Cost is one chain walk per stored entry, bounded by the entry's depth.
        """

        self._aggregate_epoch += 1
        epoch = self._aggregate_epoch
        if is_dir:
            self._subtree_aggregates.pop(path, None)
            self._aggregate_evicted_at[path] = epoch
        cursor = path
        while cursor:
            cursor = cursor.rpartition("/")[0]
            self._subtree_aggregates.pop(cursor, None)
            self._aggregate_evicted_at[cursor] = epoch
            if not cursor:
                return

    def _replace_index_entry(self, entry: FsEntry) -> None:
        """Store an entry and invalidate cached rollup topology atomically."""

        with self._rollup_cache_lock:
            self._replace_index_entry_locked(entry)
            self._rollup_generation = next(_ROLLUP_REVISIONS)

    def _replace_index_entry_locked(self, entry: FsEntry) -> None:
        """Store *entry*: the entry map, the counts, the children index, and the cached
        aggregates of its ancestor chain, together. Caller holds ``_rollup_cache_lock``
        and names the revision the store is at afterwards."""

        existing = self._entries.get(entry.path)
        if entry.type == "file" and (existing is None or existing.type != "file"):
            self._files_indexed += 1
        elif entry.type != "file" and existing is not None and existing.type == "file":
            self._files_indexed -= 1
        if entry.type == "dir" and (existing is None or existing.type != "dir"):
            self._directories_indexed += 1
        elif entry.type != "dir" and existing is not None and existing.type == "dir":
            self._directories_indexed -= 1
        self._entries[entry.path] = entry
        # The served root is its own parent; listing it as its own child
        # would make subtree aggregation recurse forever.
        if entry.path != entry.parent:
            self._children_index.setdefault(entry.parent, {})[entry.path] = entry
        self._evict_subtree_aggregates(entry.path, is_dir=entry.type == "dir")

    def _pop_index_entry(self, path: str) -> FsEntry | None:
        """Remove an entry and invalidate cached rollup topology atomically."""

        with self._rollup_cache_lock:
            entry = self._pop_index_entry_locked(path)
            if entry is not None:
                self._rollup_generation = next(_ROLLUP_REVISIONS)
            return entry

    def _pop_index_entry_locked(self, path: str) -> FsEntry | None:
        """Remove the entry at *path*, as :meth:`_replace_index_entry_locked` stores one.
        Caller holds ``_rollup_cache_lock`` and names the revision afterwards."""

        entry = self._entries.pop(path, None)
        if entry is not None:
            if entry.type == "file":
                self._files_indexed -= 1
            elif entry.type == "dir":
                self._directories_indexed -= 1
            siblings = self._children_index.get(entry.parent)
            if siblings is not None:
                siblings.pop(path, None)
                if not siblings:
                    del self._children_index[entry.parent]
            self._children_index.pop(path, None)
            self._evict_subtree_aggregates(path, is_dir=entry.type == "dir")
        return entry

    def _ancestor_gitignored(self, path: str, entries: Mapping[str, FsEntry]) -> bool:
        """Whether any strict ancestor of *path* carries the gitignore flag."""

        if not path:
            return False
        segments = path.split("/")
        prefix = ""
        for segment in segments[:-1]:
            prefix = f"{prefix}/{segment}" if prefix else segment
            ancestor = entries.get(prefix)
            if ancestor is not None and ancestor.gitignored:
                return True
        return False

    # Writes

    def invalidate(self, path: str) -> None:
        """Bump the generation counter on *path* and every
        ancestor up to root. The walker (or a subsequent watcher
        op) only writes a result if the generation it started with
        matches the current one; stale writes are dropped on the
        floor. Cheap: an ancestor chain is at most ``MAX_DEPTH``
        entries.
        """

        cursor = path
        while True:
            self._generation[cursor] = self._generation.get(cursor, 0) + 1
            if not cursor:
                break
            slash = cursor.rfind("/")
            cursor = cursor[:slash] if slash >= 0 else ""

    async def rewalk_subtree(
        self,
        rel: str,
        *,
        gitignore_check: Callable[[Path, bool], bool] | None = None,
        gitignore_prepared: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """Run ``walk_tree`` rooted at ``self._root / rel`` and apply
        each yielded entry through :meth:`_apply_walker_entry`. Used
        by the watcher to ingest a newly-created directory subtree
        without waiting for a process restart.

        Race-safety: walker entries arrive with
        ``write_token=None`` (fresh observation) and
        :meth:`_store_walker_entry` stamps them with the current
        generation at write time. Producers that need to detect a
        write-while-invalidating race opt in by reading
        :meth:`capture_write_token` before observing the filesystem
        and passing the token back on the resulting entry.

        Caller's responsibility: only point this at subtrees the
        watcher reported as created. Capping depth/file-count is
        shared with the boot walker — pointing this at a
        multi-million-file subtree will block the watcher's task
        until the walk hits the cap.
        """

        if self._root is None:
            return
        root = self._root
        if not rel:
            # The whole-root re-walk is what start() does; refuse to
            # avoid two walkers writing into the index simultaneously.
            return
        # The second crossing back to the filesystem: `rel` keys the store canonically,
        # the filesystem answers to the platform name it gave us.
        native_rel = native_inventory_path(rel)
        if native_rel is None:
            return
        target = root / native_rel
        if not await asyncio.to_thread(self._has_native_parent, rel):
            return
        try:
            target_resolved = target.resolve()
        # Python 3.12 reports a symbolic link loop on the way as RuntimeError.
        except (OSError, RuntimeError):
            return

        # Containment and symlink safety
        #
        # A rewalk must never escape the served root. ``rel`` is
        # joined onto the root and then ``resolve()``-d, which
        # collapses ``..`` and *follows symlinks*. Two failure modes
        # this guards against, both observed as a phantom subtree in
        # the nav (a directory appearing to contain a copy of itself
        # or of a sibling repo):
        #
        #   1. ``rel`` (or an ancestor of it) is a symlink that
        #      resolves *outside* the served root — e.g. an
        #      ``attic/foo`` link pointing at ``/repos/bar`` or back
        #      up to the root's own parent. Following it would graft
        #      a foreign tree into the inventory under ``rel``.
        #   2. ``rel``'s final component is a symlink to a directory.
        #      The boot walker records symlinks as *leaf* entries
        #      (``follow_symlinks=False``); descending into one here
        #      would diverge from the boot tree and, because the
        #      rebased entries keep the *resolved* target's basename
        #      as their ``name``, mislabel the grafted node.
        #
        # In both cases we refuse and warn rather than walk, so an
        # unexpected filesystem shape is visible in the logs instead
        # of silently corrupting the tree.
        root_resolved = root.resolve()
        if target_resolved != root_resolved and root_resolved not in target_resolved.parents:
            LOG.warning(
                "inventory: refusing rewalk of %r — resolves to %s, outside served root %s",
                rel,
                target_resolved,
                root_resolved,
            )
            return
        try:
            is_symlink = target.is_symlink()
            is_dir = target_resolved.is_dir()
        except OSError:
            # Changed since the refresh stat'ed it, as when a directory above it can no
            # longer be searched (Python before 3.14 raises for that); the change that
            # did it is observed on its own.
            return
        if is_symlink:
            LOG.warning(
                "inventory: refusing rewalk of symlinked dir %r -> %s "
                "(boot walker treats symlinks as leaf entries)",
                rel,
                target_resolved,
            )
            return
        if not is_dir:
            return
        # Verbose trace at DEBUG so a high log level (``--log-level debug``
        # / ``METABROWSER_LOG_LEVEL=DEBUG``) shows every rewalk target and
        # its resolved path, making symlink-following auditable.
        LOG.debug("inventory: rewalk_subtree rel=%s resolved=%s", rel, target_resolved)
        gi_check = gitignore_check
        if not gitignore_prepared:
            gi_check = await run_cancellable_thread(
                lambda cancel_event: _build_gitignore_check_for(
                    root,
                    cancel_event=cancel_event,
                )
            )
        async for entry in walk_tree(
            target_resolved,
            max_depth=max_depth,
            max_files=self._max_files,
            gitignore_check=gi_check,
            hidden_allowlist=self._config.hidden_allowlist,
        ):
            # ``walk_tree`` yields paths relative to *target_resolved*,
            # not the served root. Re-key under the served root so
            # entries land at the right place in ``_entries``.
            if entry.path == "":
                rebased_path = rel
                rebased_parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
                rebased_parent = rebased_parent if rebased_parent != rel else ""
            else:
                rebased_path = f"{rel}/{entry.path}"
                rebased_parent = f"{rel}/{entry.parent}" if entry.parent else rel
            # A folder the walk finalizes takes its totals from the index, not from the
            # walk's own sums. The walk is post-order, so every file it saw beneath the
            # folder is already stored; the counters also hold any file another writer
            # stored meanwhile that the walk missed, which its ancestors count as well.
            totals = (
                self._indexed_totals(rebased_path)
                if entry.type == "dir" and entry.total_files is not None
                else {}
            )
            rebased = _internal_entry(
                replace(entry, path=rebased_path, parent=rebased_parent, **totals)
            )
            self._apply_walker_entry(rebased)

        current_subtree = self._entries.get(rel)
        if current_subtree is not None and current_subtree.type == "dir":
            aggregate_updates = self._update_ancestor_aggregates(parent=current_subtree.parent)
            if aggregate_updates:
                self._emit(FsChange(ops=tuple(FsUpsert(entry=e) for e in aggregate_updates)))

    def remove(self, path: str) -> None:
        """Remove *path* and every descendant from the index. Emits
        one ``FsChange`` event whose ops cover every removed path so
        subscribers can drop the corresponding rows in a single
        batch. Idempotent: removing a path that isn't in the index
        is a no-op.

        For files and symlinks this drops one entry. For directories it walks
        ``_entries`` for any path equal to ``{path}`` or under
        ``{path}/`` and drops them all. The order of ops in the
        emitted ``FsChange`` is unspecified — clients should treat
        each op independently.
        """

        if not path:
            # Refuse to remove the served root.
            return
        # The whole method runs synchronously: every inventory writer
        # (walker, rewalk_subtree, watcher, active_tracker) lives on
        # the same asyncio event loop and only yields at explicit
        # ``await`` points. No await happens here, so no other
        # coroutine can mutate ``_entries`` between the snapshot and
        # the pops. A producer that wants to land a write *across*
        # this region opts into race-safety via
        # :meth:`capture_write_token` — the bumped generation drops
        # any stale captured write that lands after the remove.
        target = self._entries.get(path)
        if target is None:
            return
        if target.type == "dir":
            prefix = path + "/"
            removed = [
                cur for cur in list(self._entries.keys()) if cur == path or cur.startswith(prefix)
            ]
        else:
            removed = [path]
        outer_parent = target.parent
        for cur in removed:
            entry = self._pop_index_entry(cur)
            if entry is not None:
                if entry.type in ("file", "symlink"):
                    self._adjust_descendant_leaf_aggregates(
                        parent=entry.parent,
                        delta_leaves=-1,
                    )
                if entry.type == "file":
                    self._adjust_descendant_file_aggregates(
                        parent=entry.parent,
                        delta_files=-1,
                        delta_size=-entry.size,
                    )
                    if not entry.gitignored:
                        self._adjust_descendant_unignored_file_aggregates(
                            parent=entry.parent,
                            delta_files=-1,
                            delta_size=-entry.size,
                        )
                elif entry.type == "dir":
                    self._pending_dirs.discard(entry.path)
                    self._child_mtime_heaps.pop(entry.path, None)
                self._remove_direct_child(entry)
                self._recorded_child_mtimes.pop(entry.path, None)
            # Bump the generation so any in-flight walker write for
            # this path with a captured WriteToken is dropped on
            # store rather than resurrecting a removed entry.
            self.invalidate(cur)
        aggregate_updates = self._update_ancestor_aggregates(parent=outer_parent)
        ops: list[FsChangeOp] = [FsRemove(path=cur) for cur in removed]
        ops.extend(FsUpsert(entry=entry) for entry in aggregate_updates)
        self._emit(FsChange(ops=tuple(ops)))

    # Internals

    def _mark_discovery_failed(self, error: Exception) -> None:
        with self._rollup_cache_lock:
            self._last_error = f"{type(error).__name__}: {error}"
            self._status = "failed"
            self._rollup_generation = next(_ROLLUP_REVISIONS)
        self._done_event.set()
        self._record_provider_change(dirty_queries=frozenset({QueryKind.DIAGNOSTICS}))

    async def _run_walker(self, root: Path) -> None:
        """Drive ``walk_tree`` and apply each yielded entry. On
        completion, set ``done_event`` so ``wait_until_done()``
        resolves.

        Walker upserts are batched into ``fs.change`` events with up
        to ``WALKER_EMIT_BATCH`` ops apiece. Per-entry emits would
        produce one event per file, overflowing every subscriber's
        queue on the initial scan.
        """

        batch: list[FsEntry] = []
        entries_since_yield = 0
        try:
            gi_check = await run_cancellable_thread(
                lambda cancel_event: _build_gitignore_check_for(
                    root,
                    cancel_event=cancel_event,
                )
            )
            gate = self._discovery_gate
            async for observation in walk_tree(
                root,
                max_depth=None,
                max_files=self._max_files,
                gitignore_check=gi_check,
                hidden_allowlist=self._config.hidden_allowlist,
                before_scan=gate.hold if gate is not None else None,
            ):
                entry = _internal_entry(observation)
                if entry.type == "dir" and entry.total_files is None:
                    self._walker_dir_generations.setdefault(
                        entry.path, self._generation.get(entry.path, 0)
                    )
                elif entry.type == "dir":
                    observed_generation = self._walker_dir_generations.pop(
                        entry.path, self._generation.get(entry.path, 0)
                    )
                    entry = entry.with_write_token(WriteToken(observed_generation))
                stored = self._store_walker_entry(entry)
                if stored is not None:
                    batch.append(stored)
                    if len(batch) >= WALKER_EMIT_BATCH:
                        self._emit(FsChange(ops=tuple(FsUpsert(entry=e) for e in batch)))
                        batch.clear()
                entries_since_yield += 1
                if entries_since_yield >= _WALKER_COOPERATIVE_YIELD_BATCH:
                    entries_since_yield = 0
                    await asyncio.sleep(_WALKER_COOPERATIVE_YIELD_S)
            if batch:
                self._emit(FsChange(ops=tuple(FsUpsert(entry=e) for e in batch)))
                batch.clear()
        except asyncio.CancelledError:
            self._status = "idle"
            raise
        except Exception as error:
            LOG.exception("inventory walker crashed")
            self._mark_discovery_failed(error)
            return

        is_truncated = self._files_indexed >= self._max_files
        if is_truncated:
            await self._stop_watcher_for_resource_budget()
        if not is_truncated:
            try:
                self._repair_pending_dir_aggregates()
            except Exception as error:
                LOG.exception("inventory repair of pending dir aggregates failed")
                self._mark_discovery_failed(error)
                return
        with self._rollup_cache_lock:
            self._status = "truncated" if is_truncated else "done"
            self._rollup_generation = next(_ROLLUP_REVISIONS)
        self._done_event.set()
        # Push-based completion for stream clients: the Quick File
        # catalog converges through live ops, so all it needs at
        # walk end is the completeness flip — not a refetch.
        self._emit(
            CapabilityUpdate(
                backends=(),
                index={
                    "complete": True,
                    "truncated": is_truncated,
                    "indexed_files": self._files_indexed,
                    "max_files": self._max_files,
                    "status": self._status,
                },
                events={},
            )
        )
        elapsed_ms = (time.monotonic_ns() - self._started_at_ns) // 1_000_000
        # INFO only when the walk is worth a line in someone's terminal:
        # a truncated index means the browser is showing part of the tree,
        # and a slow one explains a wait the user just sat through. The
        # ordinary case — a small tree indexed before the first paint —
        # is routine lifecycle, which belongs at DEBUG with the rest.
        notable = is_truncated or elapsed_ms >= SLOW_OPERATION_LOG_SECONDS * 1000
        LOG.log(
            logging.INFO if notable else logging.DEBUG,
            "inventory walker complete: provider=python contract=%s status=%s "
            "files=%d entries=%d elapsed=%dms",
            _CONTRACT_ID,
            self._status,
            self._files_indexed,
            len(self._entries),
            elapsed_ms,
        )

    def _repair_pending_dir_aggregates(self) -> None:
        """Finalize any directory placeholders left by stale writes.

        Watcher invalidations can bump an ancestor generation while
        the boot walker is still running. That correctly rejects the
        stale final write, but after an uncapped walk the inventory
        already contains the descendant file entries needed to compute
        a useful aggregate. Rebuild those pending dir totals from the
        known files so ``status=done`` never exposes null tallies.

        Descendant counts and sizes are maintained as entries change, so
        completion visits only pending directories. Processing deepest
        paths first lets each repaired mtime feed its parent's child heap.
        """

        pending_dirs = sorted(self._pending_dirs, key=_depth_of, reverse=True)
        if not pending_dirs:
            return

        batch: list[FsEntry] = []
        repaired_count = 0
        for path in pending_dirs:
            existing = self._entries.get(path)
            if existing is None or existing.type != "dir" or existing.total_files is not None:
                self._pending_dirs.discard(path)
                continue
            newest_mtime = self._direct_child_newest(path)
            repaired = replace(
                existing,
                **self._indexed_totals(path),
                newest_mtime_ns=newest_mtime,
                empty=self._descendant_leaf_counts.get(path, 0) == 0,
                mtime_ns=newest_mtime,
                write_token=WriteToken(self._generation.get(path, 0)),
            )
            self._replace_index_entry(repaired)
            self._pending_dirs.discard(path)
            self._record_child_mtime(repaired)
            repaired_count += 1
            batch.append(repaired)
            if len(batch) >= WALKER_EMIT_BATCH:
                self._emit(FsChange(ops=tuple(FsUpsert(entry=e) for e in batch)))
                batch.clear()
        if batch:
            self._emit(FsChange(ops=tuple(FsUpsert(entry=e) for e in batch)))
        LOG.debug("inventory repaired %d pending dir aggregate(s)", repaired_count)

    def capture_write_token(self, path: str) -> WriteToken:
        """Capture the inventory's current generation counter for *path*.

        Producers that want race-safety call this before doing slow
        observation (stat, scandir, file hash) and pass the result on
        the resulting :class:`FsEntry`'s ``write_token`` field. If an
        :meth:`invalidate` bumps the counter before the write lands,
        :meth:`_store_walker_entry` drops the write.

        Producers that need no race-safety (the entry reflects the
        filesystem *now*) leave ``write_token=None``; the inventory
        stamps the entry at write time.
        """

        return WriteToken(self._generation.get(path, 0))

    def _store_walker_entry(self, entry: FsEntry) -> FsEntry | None:
        """Apply *entry* to in-memory state. Returns the canonical
        entry (with the latest generation stamped) for downstream
        emit, or ``None`` if a concurrent invalidation made it stale.

        Split from :meth:`_apply_walker_entry` so the walker can
        batch the resulting upserts into one ``fs.change`` event.

        Contract on ``entry.write_token``:

        * ``None`` — freshly observed: the producer (walker / watcher
          / active_tracker) read the filesystem right now and wants
          the inventory to stamp the entry with the current
          generation. Always accepted.
        * :class:`WriteToken(generation=N)` — captured snapshot: the
          producer called :meth:`capture_write_token` before its
          observation and is asking for race-safety. If an
          invalidation has bumped the counter to ``> N`` since,
          the write is dropped.

        The type-level discriminator distinguishes fresh observations from
        captured generations so an unstamped observation cannot be silently
        dropped.
        """

        cur_gen = self._generation.get(entry.path, 0)
        token = entry.write_token
        if token is not None and token.generation < cur_gen:
            # The producer captured the counter at observation start,
            # but an invalidation has bumped it since; drop the stale
            # write and let the next observer pass refresh. This is the
            # expected result of a watcher invalidation racing the boot walk,
            # so retain it for concurrency debugging without presenting
            # normal conflict resolution as a failure.
            LOG.debug(
                "inventory: dropped stale walker write path=%s token_gen=%d cur_gen=%d",
                entry.path,
                token.generation,
                cur_gen,
            )
            return None
        # Either token is None (fresh observation; stamp with cur_gen)
        # or token.generation >= cur_gen (captured snapshot still
        # current; restamp at the latest cur_gen so downstream
        # consumers see a uniform value).
        stamped_token = WriteToken(cur_gen)
        if entry.write_token != stamped_token:
            entry = entry.with_write_token(stamped_token)
        existing = self._entries.get(entry.path)
        existing_leaf = (
            existing if existing is not None and existing.type in ("file", "symlink") else None
        )
        incoming_leaf = entry if entry.type in ("file", "symlink") else None
        # Leaf, file, and tracked-file aggregates all hang off the same ancestor
        # chain, and the ordinary walker event -- a new file -- moves all three by
        # the same parent. Adjusting them separately climbed that chain three
        # times, splitting every path component three times on the way up, for
        # 180,000 climbs over a 60,000-file tree.
        #
        # Netting the deltas per parent first collapses that to one climb per
        # parent, and it also subsumes the special cases the separate calls
        # spelled out: a leaf that stays in place contributes -1 and +1 to one
        # parent and nets to zero, and a file that only changes size nets to a
        # size delta with no count delta. Rows that net to nothing are skipped,
        # which is what those guards were for.
        #
        # The add path -- no existing entry, which is every entry of a first walk
        # -- has exactly one parent, so it skips the map and its closure. Building
        # a dict per entry cost more than the traversals it saved when this was
        # first written, and measured as no change at all.
        if existing is None:
            if entry.type == "file":
                tracked = 0 if entry.gitignored else 1
                self._adjust_descendant_aggregates(
                    entry.parent,
                    [1, 1, entry.size, tracked, entry.size if tracked else 0],
                )
            elif entry.type == "symlink":
                self._adjust_descendant_aggregates(entry.parent, [1, 0, 0, 0, 0])
            self._add_direct_child(entry)
            if entry.type == "dir" and entry.total_files is not None:
                entry = entry.with_empty(self._descendant_leaf_counts.get(entry.path, 0) == 0)
            self._replace_index_entry(entry)
            if entry.type == "dir" and entry.total_files is None:
                self._pending_dirs.add(entry.path)
            else:
                self._pending_dirs.discard(entry.path)
            self._record_child_mtime(entry)
            return entry

        deltas: dict[str, list[int]] = {}

        def _delta(parent: str) -> list[int]:
            row = deltas.get(parent)
            if row is None:
                row = deltas[parent] = [0, 0, 0, 0, 0]
            return row

        if existing_leaf is not None:
            _delta(existing_leaf.parent)[0] -= 1
        if incoming_leaf is not None:
            _delta(incoming_leaf.parent)[0] += 1
        existing_file = existing if existing.type == "file" else None
        incoming_file = entry if entry.type == "file" else None
        if existing_file is not None:
            row = _delta(existing_file.parent)
            row[1] -= 1
            row[2] -= existing_file.size
        if incoming_file is not None:
            row = _delta(incoming_file.parent)
            row[1] += 1
            row[2] += incoming_file.size
        if existing_file is not None and not existing_file.gitignored:
            row = _delta(existing_file.parent)
            row[3] -= 1
            row[4] -= existing_file.size
        if incoming_file is not None and not incoming_file.gitignored:
            row = _delta(incoming_file.parent)
            row[3] += 1
            row[4] += incoming_file.size
        for parent, row in deltas.items():
            if any(row):
                self._adjust_descendant_aggregates(parent, row)
        if existing.parent != entry.parent:
            self._remove_direct_child(existing)
            self._add_direct_child(entry)
        if entry.type == "dir" and entry.total_files is not None:
            entry = entry.with_empty(self._descendant_leaf_counts.get(entry.path, 0) == 0)
        self._replace_index_entry(entry)
        if entry.type == "dir" and entry.total_files is None:
            self._pending_dirs.add(entry.path)
        else:
            self._pending_dirs.discard(entry.path)
        self._record_child_mtime(entry)
        return entry

    def apply_live_entry(self, entry: FsEntry) -> None:
        """Store a watcher observation and refresh finalized ancestor totals."""

        existing = self._entries.get(entry.path)
        stored = self._store_walker_entry(entry)
        if stored is None:
            return
        aggregate_updates = self._update_ancestor_aggregates(parent=stored.parent)
        ops = [FsUpsert(entry=stored)]
        ops.extend(FsUpsert(entry=ancestor) for ancestor in aggregate_updates)
        self._emit(
            FsChange(ops=tuple(ops)),
            non_file_paths=(stored.path,)
            if existing is not None and existing.type == "file" and stored.type != "file"
            else (),
        )

    def _indexed_totals(self, path: str) -> dict[str, int]:
        """The totals of directory *path* as the index holds them, as ``FsEntry`` fields.

        The end-of-walk repair, each folder a rewalk finalizes, and every ancestor a
        write restates (which reads the same counters inline) take their totals from
        these counters. They move exactly once per indexed file, inside the synchronous
        write that stores or removes it, so they cannot count a file twice.
        """

        return {
            "total_files": self._descendant_file_counts.get(path, 0),
            "total_size": self._descendant_file_sizes.get(path, 0),
            "unignored_files": self._descendant_unignored_file_counts.get(path, 0),
            "unignored_size": self._descendant_unignored_file_sizes.get(path, 0),
        }

    def _update_ancestor_aggregates(self, *, parent: str) -> list[FsEntry]:
        """Restate every finalized directory from *parent* to the root from the index.

        The totals are the descendant counters :meth:`_indexed_totals` reads, not a
        caller's delta. A delta is right only if nothing else counted the same files
        first, and ``rewalk_subtree`` cannot promise that: its walk awaits, and
        meanwhile a second refresh of the same new directory, or a live write inside it,
        can add part of the subtree to these ancestors. Adding the walk's delta
        afterwards counted that part twice. Restating is idempotent, so concurrent
        writers leave the true totals in whatever order they finish.
        """

        updates: list[FsEntry] = []
        cursor = parent
        while True:
            existing = self._entries.get(cursor)
            if (
                existing is not None
                and existing.type == "dir"
                and existing.total_files is not None
                and existing.total_size is not None
            ):
                newest_mtime_ns = self._direct_child_newest(cursor)
                # `_indexed_totals`, read inline: every live write and removal runs this
                # loop once per ancestor, and the helper's call and dict made a burst of
                # 1,000 live writes and their removals 4% slower (median of 20
                # alternating pairs).
                updated = replace(
                    existing,
                    total_files=self._descendant_file_counts.get(cursor, 0),
                    total_size=self._descendant_file_sizes.get(cursor, 0),
                    unignored_files=self._descendant_unignored_file_counts.get(cursor, 0),
                    unignored_size=self._descendant_unignored_file_sizes.get(cursor, 0),
                    mtime_ns=newest_mtime_ns,
                    newest_mtime_ns=newest_mtime_ns,
                    empty=self._descendant_leaf_counts.get(cursor, 0) == 0,
                    write_token=WriteToken(self._generation.get(cursor, 0)),
                )
                self._replace_index_entry(updated)
                self._record_child_mtime(updated)
                updates.append(updated)
            if cursor == "":
                break
            cursor = cursor.rsplit("/", 1)[0] if "/" in cursor else ""
        return updates

    def _record_child_mtime(self, entry: FsEntry) -> None:
        if entry.path == entry.parent:
            return
        newest = entry.mtime_ns if entry.type == "file" else entry.newest_mtime_ns or 0
        recorded = (entry.parent, newest)
        if self._recorded_child_mtimes.get(entry.path) == recorded:
            return
        self._recorded_child_mtimes[entry.path] = recorded
        heap = self._child_mtime_heaps.setdefault(entry.parent, [])
        heapq.heappush(heap, (-newest, entry.path))
        # Heap entries are versioned implicitly by `_recorded_child_mtimes`.
        # Real mtime changes leave stale versions behind until they reach the
        # top, so compact occasionally to keep a frequently-written file from
        # growing this auxiliary index for the lifetime of the process.
        compact_after = max(64, self._direct_child_counts.get(entry.parent, 0) * 4)
        if len(heap) > compact_after:
            current: dict[str, tuple[int, str]] = {}
            for _negative_mtime, path in heap:
                recorded = self._recorded_child_mtimes.get(path)
                if recorded is not None and recorded[0] == entry.parent:
                    current[path] = (-recorded[1], path)
            heap[:] = current.values()
            heapq.heapify(heap)

    def _adjust_descendant_aggregates(self, parent: str, row: list[int]) -> None:
        """Apply one parent's netted deltas to every ancestor in a single climb.

        *row* is ``[leaves, files, size, unignored_files, unignored_size]``. The
        per-aggregate methods below remain for the callers that move exactly one
        of them; this is the walker's path, where all five move together.
        """

        delta_leaves, delta_files, delta_size, delta_unignored, delta_unignored_size = row
        leaf_counts = self._descendant_leaf_counts
        file_counts = self._descendant_file_counts
        file_sizes = self._descendant_file_sizes
        unignored_counts = self._descendant_unignored_file_counts
        unignored_sizes = self._descendant_unignored_file_sizes
        cursor = parent
        while True:
            if delta_leaves:
                leaves = leaf_counts.get(cursor, 0) + delta_leaves
                if leaves <= 0:
                    leaf_counts.pop(cursor, None)
                else:
                    leaf_counts[cursor] = leaves
            if delta_files or delta_size:
                files = file_counts.get(cursor, 0) + delta_files
                if files <= 0:
                    file_counts.pop(cursor, None)
                    file_sizes.pop(cursor, None)
                else:
                    file_counts[cursor] = files
                    file_sizes[cursor] = max(0, file_sizes.get(cursor, 0) + delta_size)
            if delta_unignored or delta_unignored_size:
                tracked = unignored_counts.get(cursor, 0) + delta_unignored
                if tracked <= 0:
                    unignored_counts.pop(cursor, None)
                    unignored_sizes.pop(cursor, None)
                else:
                    unignored_counts[cursor] = tracked
                    unignored_sizes[cursor] = max(
                        0, unignored_sizes.get(cursor, 0) + delta_unignored_size
                    )
            if cursor == "":
                break
            cursor = cursor.rsplit("/", 1)[0] if "/" in cursor else ""

    def _adjust_descendant_file_aggregates(
        self,
        *,
        parent: str,
        delta_files: int,
        delta_size: int,
    ) -> None:
        cursor = parent
        while True:
            file_count = self._descendant_file_counts.get(cursor, 0) + delta_files
            if file_count <= 0:
                self._descendant_file_counts.pop(cursor, None)
                self._descendant_file_sizes.pop(cursor, None)
            else:
                self._descendant_file_counts[cursor] = file_count
                self._descendant_file_sizes[cursor] = max(
                    0, self._descendant_file_sizes.get(cursor, 0) + delta_size
                )
            if cursor == "":
                break
            cursor = cursor.rsplit("/", 1)[0] if "/" in cursor else ""

    def _adjust_descendant_unignored_file_aggregates(
        self,
        *,
        parent: str,
        delta_files: int,
        delta_size: int,
    ) -> None:
        """Adjust tracked-file counts and sizes for every ancestor."""

        cursor = parent
        while True:
            file_count = self._descendant_unignored_file_counts.get(cursor, 0) + delta_files
            if file_count <= 0:
                self._descendant_unignored_file_counts.pop(cursor, None)
                self._descendant_unignored_file_sizes.pop(cursor, None)
            else:
                self._descendant_unignored_file_counts[cursor] = file_count
                self._descendant_unignored_file_sizes[cursor] = max(
                    0, self._descendant_unignored_file_sizes.get(cursor, 0) + delta_size
                )
            if cursor == "":
                break
            cursor = cursor.rsplit("/", 1)[0] if "/" in cursor else ""

    def _adjust_descendant_leaf_aggregates(self, *, parent: str, delta_leaves: int) -> None:
        """Adjust visible file-or-symlink leaf counts for every ancestor."""

        cursor = parent
        while True:
            leaf_count = self._descendant_leaf_counts.get(cursor, 0) + delta_leaves
            if leaf_count <= 0:
                self._descendant_leaf_counts.pop(cursor, None)
            else:
                self._descendant_leaf_counts[cursor] = leaf_count
            if cursor == "":
                break
            cursor = cursor.rsplit("/", 1)[0] if "/" in cursor else ""

    def _direct_child_newest(self, parent: str) -> int:
        heap = self._child_mtime_heaps.get(parent)
        if heap is None:
            return 0
        while heap:
            negative_mtime, path = heap[0]
            entry = self._entries.get(path)
            current_mtime = (
                entry.mtime_ns
                if entry is not None and entry.type == "file"
                else (entry.newest_mtime_ns or 0 if entry is not None else 0)
            )
            if (
                entry is not None
                and entry.parent == parent
                and current_mtime == -negative_mtime
                and self._recorded_child_mtimes.get(path) == (parent, current_mtime)
            ):
                return current_mtime
            heapq.heappop(heap)
        self._child_mtime_heaps.pop(parent, None)
        return 0

    def _add_direct_child(self, entry: FsEntry) -> None:
        if entry.path == entry.parent:
            return
        self._direct_child_counts[entry.parent] = self._direct_child_counts.get(entry.parent, 0) + 1

    def _remove_direct_child(self, entry: FsEntry) -> None:
        if entry.path == entry.parent:
            return
        count = self._direct_child_counts.get(entry.parent, 0)
        if count <= 1:
            self._direct_child_counts.pop(entry.parent, None)
        else:
            self._direct_child_counts[entry.parent] = count - 1

    def _apply_walker_entry(self, entry: FsEntry) -> None:
        """Single-entry path used by the watcher and other live
        producers. Writes the entry and emits one ``fs.change``."""

        existing = self._entries.get(entry.path)
        stored = self._store_walker_entry(entry)
        if stored is not None:
            self._emit(
                FsChange(ops=(FsUpsert(entry=stored),)),
                non_file_paths=(stored.path,)
                if existing is not None and existing.type == "file" and stored.type != "file"
                else (),
            )

    def _emit(self, event: StreamEvent, *, non_file_paths: tuple[str, ...] = ()) -> None:
        """Translate an internal mutation into the provider change contract."""

        if isinstance(event, FsResyncRequired):
            self._record_provider_change(reset=True)
        elif isinstance(event, FsChange):
            self._catalog_revision += 1
            dirty_paths = tuple(
                dict.fromkeys(
                    op.path if isinstance(op, FsRemove) else op.entry.path for op in event.ops
                )
            )
            self._record_provider_change(
                dirty_paths=dirty_paths,
                non_file_paths=non_file_paths,
                dirty_queries=frozenset(
                    {
                        QueryKind.ENTRY,
                        QueryKind.DIRECTORY,
                        QueryKind.FILTERED_TREE,
                        QueryKind.GROUPED_TREE,
                        QueryKind.ROLLUP,
                        QueryKind.NAVIGATION,
                        QueryKind.RECENT,
                        QueryKind.CATALOG,
                        QueryKind.DIAGNOSTICS,
                    }
                ),
            )
        elif isinstance(event, CapabilityUpdate):
            self._record_provider_change(dirty_queries=frozenset({QueryKind.DIAGNOSTICS}))

    def _record_provider_change(
        self,
        *,
        dirty_paths: tuple[str, ...] = (),
        non_file_paths: tuple[str, ...] = (),
        dirty_queries: frozenset[QueryKind] = frozenset(),
        reset: bool = False,
    ) -> None:
        """Translate one retained-state mutation into a bounded invalidation."""

        with self._rollup_cache_lock:
            sequence = self._rollup_generation
            entry_count = len(self._entries)
            directory_count = self._directories_indexed
            state = self._state_for(
                self._status,
                entries_observed=entry_count,
                files_indexed=self._files_indexed,
                directory_count=directory_count,
            )
        version = self._version(sequence)
        all_dirty = len(dirty_paths) > MAX_CHANGE_PATHS
        batch = ChangeBatch(
            cursor=version.cursor,
            version=version,
            state=state,
            dirty_paths=() if all_dirty or reset else dirty_paths,
            non_file_paths=() if all_dirty or reset else non_file_paths,
            dirty_queries=frozenset() if reset else dirty_queries,
            all_dirty=all_dirty and not reset,
            reset=reset,
        )
        if len(self._change_history) >= self._config.change_queue_size:
            dropped = self._change_history.popleft()
            self._replay_floor_sequence = dropped.cursor.sequence
        self._change_history.append(batch)
        for queue in tuple(self._change_subscribers):
            try:
                queue.put_nowait(batch)
            except asyncio.QueueFull:
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(self._reset_batch())


type ComposedQuery = (
    FilteredTreeQuery | GroupedTreeQuery | RollupQuery | NavigationQuery | RecentQuery
)
"""The kinds :class:`ImageProjector` answers: the five that read the whole index."""

COMPOSED_QUERY_TYPES: tuple[type[ComposedQuery], ...] = (
    FilteredTreeQuery,
    GroupedTreeQuery,
    RollupQuery,
    NavigationQuery,
    RecentQuery,
)
"""The classes of :data:`ComposedQuery`, for an ``isinstance`` test."""


@dataclass(frozen=True, slots=True)
class ProjectorImage:
    """Every retained entry of one provider version, for :class:`ImageProjector`.

    *entries* holds the root, whose path is ``""``, and every entry below it, each once;
    *files* and *directories* are the counts the provider's diagnostics report for that
    version, the root among the directories.
    """

    sequence: int
    entries: Sequence[InventoryEntry]
    files: int
    directories: int


class _ImageStore(_PythonInventoryStore):
    """The store's projections over a loaded image, with nothing walked or watched.

    Its version, state, and diagnostics are the supplying provider's, so a projection,
    and a continuation it retains, name that provider's version.
    """

    def __init__(
        self,
        *,
        config: InventoryConfig,
        version_for: Callable[[int], EngineVersion],
        max_retained_rows: int | None,
    ) -> None:
        super().__init__(config=config, seams=ProviderSeams(max_retained_rows=max_retained_rows))
        self._version_for = version_for
        self._image_state: IndexState | None = None
        self._image_diagnostics: ProviderDiagnostics | None = None

    @override
    def _version(self, sequence: int) -> EngineVersion:
        return self._version_for(sequence)

    @override
    def _state_for(
        self,
        status: IndexStatus,
        *,
        entries_observed: int,
        files_indexed: int,
        directory_count: int,
    ) -> IndexState:
        if self._image_state is None:
            raise RuntimeError("the image projector has no image loaded")
        return self._image_state

    @override
    def _provider_diagnostics(
        self,
        *,
        files_indexed: int,
        directory_count: int,
        read_requests: int,
        cumulative_work: WorkCounters,
        cumulative_metrics: BoundaryMetrics,
    ) -> ProviderDiagnostics:
        if self._image_diagnostics is None:
            raise RuntimeError("the image projector has no image loaded")
        return self._image_diagnostics

    def restate(self, *, state: IndexState, diagnostics: ProviderDiagnostics) -> None:
        self._image_state = state
        self._image_diagnostics = diagnostics

    def load_image(
        self,
        entries: dict[str, FsEntry],
        *,
        sequence: int,
        files: int,
        directories: int,
    ) -> None:
        children: dict[str, dict[str, FsEntry]] = {}
        for entry in entries.values():
            if entry.path != entry.parent:
                children.setdefault(entry.parent, {})[entry.path] = entry
        with self._rollup_cache_lock:
            self._entries = entries
            # Held as the store holds it for its own entries, so the store's one way
            # of storing and removing an entry (`patch_image`) keeps it whole.
            self._children_index = children
            self._files_indexed = files
            self._directories_indexed = directories
            self._rollup_generation = sequence
            # Every cache below is a function of the entries, so a new image empties
            # them; a continuation already retained keeps its own rows and version.
            self._subtree_aggregates = {}
            self._aggregate_evicted_at = {}
            self._aggregate_epoch += 1
        self._forget_navigation()

    def patch_image(
        self, *, sequence: int, upserts: Iterable[FsEntry], removals: Iterable[str]
    ) -> None:
        """Move the loaded image to *sequence* in one step under the writer lock: no
        reader sees some of the entries changed, or the changed entries at the
        sequence they were loaded at. Each entry goes through the store's own way of
        storing and removing one, which keeps the counts and the children index and
        evicts the cached aggregates of exactly the ancestor chains that changed."""

        with self._rollup_cache_lock:
            for path in removals:
                self._pop_index_entry_locked(path)
            for entry in upserts:
                self._replace_index_entry_locked(entry)
            self._rollup_generation = sequence
            if self._rollup_passes_in_flight == 0:
                # As a merge does: with no rollup pass in flight nothing consults the
                # eviction epochs, and an image patched for hours without a rollup
                # read would keep one for every directory that ever changed.
                self._aggregate_evicted_at.clear()
        self._forget_navigation()

    def _forget_navigation(self) -> None:
        with self._navigation_tally_lock:
            self._navigation_tally_memo = None
            self._navigation_read_memo = None

    def image_counts(self) -> tuple[int, int, int]:
        with self._rollup_cache_lock:
            return len(self._entries), self._files_indexed, self._directories_indexed

    def release_image(self) -> None:
        with self._rollup_cache_lock:
            self._entries = {}
            self._children_index = {}
            self._subtree_aggregates = {}
            self._aggregate_evicted_at = {}
            self._aggregate_epoch += 1
        self._forget_navigation()
        self._image_state = None
        self._image_diagnostics = None

    def project(self, query: ComposedQuery | CatalogQuery) -> tuple[ProjectionResult, WorkCounters]:
        result = self._read_snapshot_sync(ReadRequest(queries=(query,)))
        return result.projections[0], result.work

    def continued(self, request: ReadRequest) -> ReadResult | None:
        return self._read_cached_page_sync(request)


class ImageProjector:
    """The Python provider's projections of the five whole-index kinds, over an image
    another provider supplies.

    A provider whose engine cannot answer a :data:`ComposedQuery` natively loads every
    entry of one of its own versions (:class:`ProjectorImage`), with that version's state
    and diagnostics, and asks for projections, which are the ones this provider gives for
    the same entries. Nothing is walked, watched, or read from the filesystem: what the
    image holds is the whole index. *version_for* names a sequence as the supplying
    provider's ``EngineVersion``, so the continuations a projection retains are pinned to
    that provider's versions, and *max_retained_rows* bounds them as
    ``ProviderSeams.max_retained_rows`` bounds this provider's (``MAX_ASSEMBLED_ROWS``
    when ``None``).

    It answers a :class:`CatalogQuery` too, and continues one, for a provider that answers
    its catalog natively and falls back to the image only when its engine cannot hold one
    version for as long as its native pages take.

    One image is loaded at a time, and the projector is its only holder: :meth:`load`
    keeps the entries as the store's own records and nothing of the image it was given.
    A provider whose engine reports what changed between two of its versions moves the
    loaded image forward with :meth:`patch` instead of loading the next one whole. The
    caller serializes :meth:`load`, :meth:`patch`, :meth:`restate`, :meth:`project`, and
    :meth:`release`; :meth:`continued` may run beside them.
    ``tests/test_image_projector.py`` holds every kind to this provider's own answer,
    and a patched image to the same image loaded whole.
    """

    def __init__(
        self,
        *,
        config: InventoryConfig,
        version_for: Callable[[int], EngineVersion],
        max_retained_rows: int | None = None,
    ) -> None:
        self._store = _ImageStore(
            config=config, version_for=version_for, max_retained_rows=max_retained_rows
        )
        self._sequence: int | None = None

    @property
    def loaded_sequence(self) -> int | None:
        """The sequence of the image loaded now, or ``None`` when none is."""

        return self._sequence

    def load(
        self, image: ProjectorImage, *, state: IndexState, diagnostics: ProviderDiagnostics
    ) -> None:
        """Answer from *image*, at *state* and *diagnostics*, until the next load."""

        self._store.load_image(
            {entry.path: _internal_entry(entry) for entry in image.entries},
            sequence=image.sequence,
            files=image.files,
            directories=image.directories,
        )
        self._store.restate(state=state, diagnostics=diagnostics)
        self._sequence = image.sequence

    def patch(
        self,
        *,
        sequence: int,
        upserts: Iterable[InventoryEntry] = (),
        removals: Iterable[str] = (),
    ) -> None:
        """Make the loaded image the supplying provider's image at *sequence*.

        *removals* are the paths that image no longer holds and *upserts* its entries
        that are new or differ, each whole: a directory whose totals changed is given
        again. The caller answers for the two being every difference between the
        loaded image and the one at *sequence*; the projector applies them in one step
        and keeps what it computed for the subtrees none of them is in. The state and
        diagnostics of *sequence* follow with :meth:`restate`.
        """

        if self._sequence is None:
            raise RuntimeError("the image projector has no image loaded")
        self._store.patch_image(
            sequence=sequence,
            upserts=[_internal_entry(entry) for entry in upserts],
            removals=removals,
        )
        self._sequence = sequence

    def restate(self, *, state: IndexState, diagnostics: ProviderDiagnostics) -> None:
        """Answer the loaded image at *state* and *diagnostics* from now on."""

        if self._sequence is None:
            raise RuntimeError("the image projector has no image loaded")
        self._store.restate(state=state, diagnostics=diagnostics)

    def counts(self) -> tuple[int, int, int]:
        """The loaded image's entries, files, and directories, the root among the
        entries and the directories: what a caller that patches holds against its
        engine's own counts for the same version."""

        return self._store.image_counts()

    def project(self, query: ComposedQuery | CatalogQuery) -> tuple[ProjectionResult, WorkCounters]:
        """*query*'s projection over the loaded image, and the work it took.

        A query whose ``max_work`` is below the image's entry count answers the typed
        limit, as this provider's own reads do. A catalog is answered too, for a
        provider that answers its catalog natively and falls back to the image only
        when its engine cannot hold a version for as long as the native pages take.
        """

        if self._sequence is None:
            raise RuntimeError("the image projector has no image loaded")
        return self._store.project(query)

    def continued(self, request: ReadRequest) -> ReadResult | None:
        """The next page of a filtered tree or a catalog a projection retained, at the
        version it was projected at, or ``None`` when *request* is no such
        continuation.

        A continuation that was consumed or evicted raises ``VersionUnavailableError``.
        """

        if (
            len(request.queries) != 1
            or request.at_version is None
            or not isinstance(request.queries[0], (FilteredTreeQuery, CatalogQuery))
            or request.queries[0].after is None
        ):
            return None
        return self._store.continued(request)

    def release(self) -> None:
        """Drop the loaded image and what was computed from it; continuations stay."""

        self._sequence = None
        self._store.release_image()


class PythonInventoryBackend:
    """Construct one Python reference-provider handle per served root.

    *seams* (`inventory_engine/seams.py`) apply to every handle this backend opens: the
    discovery gate holds the boot walk before it scans the gate's directory, and the
    retained-row bound replaces `MAX_ASSEMBLED_ROWS` for continuations.
    """

    def __init__(self, *, seams: ProviderSeams | None = None) -> None:
        self._seams = seams if seams is not None else ProviderSeams()

    async def open(
        self,
        root: Path,
        config: InventoryConfig,
    ) -> InventoryHandle:
        canonical_root = await asyncio.to_thread(root.resolve)
        store = _PythonInventoryStore(config=config, seams=self._seams)
        watcher = store.start_watcher(canonical_root)
        if watcher is not None:
            try:
                await store.wait_until_watcher_started()
            except BaseException:
                await store.close()
                raise
        store.start(canonical_root)
        return store


__all__ = [
    "COMPOSED_QUERY_TYPES",
    "ComposedQuery",
    "ImageProjector",
    "ProjectorImage",
    "PythonInventoryBackend",
    "projection_rows",
]
