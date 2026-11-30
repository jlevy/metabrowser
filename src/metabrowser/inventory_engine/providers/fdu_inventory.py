"""The experimental fdu inventory provider: fdu's opened index behind the contract.

Off by default, and served only when a choice names it (``--inventory-provider fdu``,
``METABROWSER_INVENTORY_PROVIDER=fdu``, or ``inventory_provider: fdu`` in
``config.yml``); the ``fdu`` extra installs it. It uses only fdu's public opened-root
surface (``fdu.opened``), at the one release ``FDU_VERSION`` names (decision D19).
``docs/project/architecture/arch-inventory-engine-fdu.md`` is its engine document.

What answers what, every read at one fdu version:

- **Native**: the checkpoint (``state()``), ``EntryQuery`` (``Lookup``),
  ``DirectoryQuery`` (``Tree`` and ``Continue``), ``CatalogQuery`` (``Flat`` and
  ``Aggregate`` chained), state, changes, refresh, prioritize, and close. A catalog whose
  chained pages find fdu's version gone is answered by the read's next attempts from the
  composed image at their version, once discovery has ended, and counted as
  ``fallback_catalog`` (decision D12 as amended).
- **Composed** (decision D12 as amended): ``FilteredTreeQuery``, ``GroupedTreeQuery``,
  ``RollupQuery``, ``NavigationQuery``, and ``RecentQuery``, which fdu has no projection
  for. A read of one asks the Python provider's projections
  (:class:`~metabrowser.inventory_engine.providers.python_inventory.ImageProjector`) of
  one image of every retained entry at the read's exact native version. A query whose
  ``max_work`` is below the entry count answers the typed limit before anything is read,
  which bounds the image. One image is kept, and moved forward to the next read's
  version from fdu's change journal rather than read again (``_patch_image``); it is
  built in pieces no version needs to outlive (``_build_image``), and answers only once
  every entry in it is of the read's version (``_HeldImage``).
  :meth:`FduInventoryHandle.compositions` counts each. The list of composed kinds may
  only shrink.
- **Derived**: ``DiagnosticsQuery`` (state and the root's rollup), and a file-less
  directory's ``empty`` fact, from bounded ``Tree`` probes bundled into reads of
  ``NATIVE_MAX_PROJECTIONS``, since fdu's rollup counts files and not symlinks.

What this provider does not do yet, each with its bead, is the expected-difference
list in ``tests/provider_differences.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib.metadata
import json
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict, deque
from collections.abc import AsyncGenerator, Callable, Collection, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Final, cast

import fdu as fdu_package
from fdu import opened as fdu

from metabrowser.file_type_registry import FileTypeRegistry, load_file_type_registry_from_text
from metabrowser.inventory_engine.contract import (
    MAX_CHANGE_PATHS,
    MAX_INVENTORY_ISSUES,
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
    FilteredTreeQuery,
    Freshness,
    IndexProgress,
    IndexState,
    InventoryClosedError,
    InventoryConfig,
    InventoryContractError,
    InventoryEntry,
    InventoryIssue,
    IssueCode,
    LifecyclePhase,
    PriorityRequest,
    ProjectionResult,
    ProviderDiagnostics,
    ProviderFailureError,
    QueryKind,
    QueryLimitProjection,
    ReadQuery,
    ReadRequest,
    ReadResult,
    RefreshReceipt,
    RefreshRequest,
    SourceKind,
    VersionUnavailableError,
    WatchMode,
    WatchState,
    WorkCounters,
    bounded_issue_detail,
    canonical_inventory_path,
    inventory_scope_fingerprint,
    native_inventory_path,
)
from metabrowser.inventory_engine.providers.python_inventory import (
    COMPOSED_QUERY_TYPES,
    ComposedQuery,
    ImageProjector,
    ProjectorImage,
    projection_rows,
)
from metabrowser.inventory_engine.seams import DiscoveryGate, ProviderSeams

# The one fdu release this adapter runs (decision D19), which `provider_availability`
# checks before anything opens and `FduInventoryBackend.open` checks again.
from metabrowser.inventory_engine.selection import FDU_VERSION
from metabrowser.watch_backends import select_watch_mode

LOG = logging.getLogger(__name__)

PROVIDER_ID: Final = "fdu"
_CONTRACT_ID: Final = "inventory-provider-v1"

# fdu 0.6.0's bounds. fdu exports none of them to Python (F24), so each is restated from
# fdu's source at the pinned release, `crates/fdu-core/src/engine_contract.rs`,
# `opened.rs`, and `opened/continuation.rs`, and `tests/test_fdu_provider.py` probes each
# against the installed wheel: the bound is accepted and one past it refused, so a
# release that moves one fails that test rather than a read.
NATIVE_MAX_PAGE_ROWS: Final = 4_096  # MAX_PAGE_ROWS
NATIVE_MAX_PAGE_WORK: Final = 1_000_000  # MAX_PAGE_WORK
NATIVE_MAX_PROJECTIONS: Final = 16  # MAX_READ_PROJECTIONS
NATIVE_MAX_PRIORITY_PATHS: Final = 64  # MAX_PRIORITY_PATHS
NATIVE_MAX_REFRESH_PATHS: Final = 1_024  # MAX_REFRESH_PATHS
NATIVE_MIN_JOURNAL_BYTES: Final = 64 * 1024  # MIN_JOURNAL_CAPACITY_BYTES
# The continuation records one opened root keeps (MAX_CONTINUATIONS), least recently
# issued evicted first. The adapter's ledger, which checks a resubmitted continuation
# against the query it was issued for as fdu's `Continue` cannot, holds as many: an entry
# past it would name a record fdu no longer has.
NATIVE_MAX_CONTINUATIONS: Final = 128
# fdu budgets its change journal in bytes, and the contract sizes replay in the
# provider's own units (decision D8): a queue slot is this many bytes of retained
# commits. fdu charges a commit 256 bytes, and 128 more for each change, transition, and
# dirty path it holds, plus that path's bytes (`Commit::retained_cost`). In a copy of
# this repository's checkout (3,071 files), one file appended to cost 838 to 1,352
# bytes (10th to 90th percentile, median 1,084, at most 1,923) and one created 1,107 to
# 1,651 (median 1,371, at most 2,247), over 100 commits each from `changes()`
# (2026-11-30). A 4 KiB slot holds three such commits, so the default queue of 1,024
# slots, 4 MiB, keeps about three times the history of the Python provider's 1,024
# batches of one refresh each. It is also how far back the held composed image can be
# patched from (`_patch_image`); past it the next composed read builds the image once.
# Measured on a 3,000-file root by polling from its first version every 200 appends
# (2026-11-30): observed, one file appended to 20 times a second, the default journal
# kept 5,141 to 5,267 commits, 8 minutes of appends, before that poll reset; unobserved,
# with each append refreshed, 4,200 to 4,500 commits, three to an append.
JOURNAL_BYTES_PER_QUEUE_SLOT: Final = 4_096
# How long one poll of fdu's journal blocks. `close()` and an iterator's cancellation
# join an in-flight poll, which fdu cannot cancel (F25), so this bounds both.
CHANGE_POLL_S: Final = 0.25
# An unpinned read whose follow-up native reads found fdu's version moved starts over,
# waiting from the first to the largest delay, doubling, until one wall-clock deadline,
# `RETRY_BUDGET_S` after the read was asked for, its wait for a worker included; past it
# the read raises `VersionUnavailableError`, which the host answers as the retryable
# `inventory_version_moved` without trying again itself. Measured with one file appended
# to on a 20,000-file synthetic corpus (2026-11-30): at 2 versions a second every
# composed read completed, the slowest in 2.1 s, building one image in about 0.5 s; at 15
# a second none did, since an image takes longer than a version lives, and no budget
# would help, which is why the held image is patched from the journal instead
# (`_patch_image`): the budget now covers a first image, and one read again after a
# change too large to patch. The envelope this leaves is in the engine document.
RETRY_FIRST_S: Final = 0.005
RETRY_MAX_S: Final = 0.2
RETRY_BUDGET_S: Final = 5.0
# Reads run on pools that `close()` joins, so none touches the native handle after it
# closes, and a read waiting to retry waits on the event loop, holding no worker. Reads
# take a pool by what one attempt can cost: one native call or a few takes the read
# pool, the continuation of a composed tree among them, which is the projector's
# retained rows; a catalog, or a directory page larger than fdu's, chains native pages
# and takes the chain pool; a composed kind takes the compose pool. A plain read so
# never waits behind a chained or composed one: with four full-catalog reads retrying
# under churn, an entry read waited up to 5.2 s on the shared pool (50,000 files, 5
# appends a second, 2026-11-30).
#
# The compose pool has one worker, because composed reads share the one image. An
# attempt reads fdu's version in its first native call and patches the image to it in
# its next few, and must do both before fdu moves; on one worker nothing of another
# read's comes between them. With two, an attempt read its version and then waited for
# the image behind another's projection, 250 ms for a filtered tree of 50,000 files
# while a version lived 50 ms: 30 of 167 reads started over, four readers at 20 appends
# a second (2026-11-30). Projection holds the interpreter lock, so a second worker
# added no throughput to lose.
READ_WORKERS: Final = 4
CHAIN_WORKERS: Final = 2
COMPOSE_WORKERS: Final = 1
# The probe that decides `empty` for a directory holding no file: `Tree` pages of its
# whole subtree, as large as fdu allows, so that one page nearly always ends the probe
# and a probe a leaf stops early rarely leaves a continuation record behind to evict
# one a reader holds; past this many pages `empty` is unknown (`None`), never guessed.
EMPTY_PROBE_ROWS: Final = NATIVE_MAX_PAGE_ROWS
EMPTY_PROBE_PAGES: Final = 4
# The most paths one patch of the held image reads again, changed entries and their
# ancestors together: as many as one native page of an image holds, so a patch never
# reads more than a page of a build would, and past it the image is built again. Each
# path is one `Lookup`, `NATIVE_MAX_PROJECTIONS` to a native read pinned to the read's
# version, so the bound is also how long a patch needs fdu to hold that version.
# Measured on 50,000 files (CPython 3.13, fdu 0.6.0, a shared four-processor Linux
# machine, 2026-11-30): a `Lookup` costs 21 to 24 microseconds a path, so 86 ms pinned
# at the bound, and a whole patch about 50 a path with conversion and storing, 0.23 s
# at 4,506 paths, against 1.1 s to build the image at 22 microseconds an entry. A patch
# so costs less than a build while it reads under about two fifths of the entries,
# which the bound keeps it to for any root past some 10,000. A patch also reads no more
# paths than the smallest `max_work` among the queries it answers, as the entry count,
# which a build reads, is held below it.
PATCH_MAX_PATHS: Final = NATIVE_MAX_PAGE_ROWS
# A directory with more direct children than one native page holds is the one piece of
# an image that needs fdu to hold a version, for the pages of its listing; this many
# tries at it before the read starts over and builds again. A judgment from two
# measurements on the same machine (2026-11-30): a listing of 4,200 children, two native
# pages, took 38 ms (median of 20, at most 50), and one file appended to 20 times a
# second moved fdu's version about 11 times a second, about 90 ms apart, so a try fails
# about two times in five and four in a row about one time in forty
# (`test_a_wide_folder_is_listed_again_when_fdu_moves_between_its_pages`).
WIDE_LISTING_ATTEMPTS: Final = 4
# Attempts to read a moving state and its issues at one version before a reset.
ISSUE_READ_ATTEMPTS: Final = 8
# How much `.gitignore` fdu applies: by default it refuses a file holding a line over
# 16 KiB, and files past 4 MiB of rules in all, keeping their entries but not their
# rules. The Python provider reads every `.gitignore` whole and applies it, so both
# bounds are lifted and one root has one set of ignored files whichever provider serves
# it (`test_fdu_applies_a_gitignore_past_its_own_default_limits`). A file fdu still
# refuses is an `invalid_metadata` issue naming it (`_control_issue`), never dropped
# silently.
CONTROL_BUDGET: Final = fdu.Bound.ALL
CONTROL_LINE_LIMIT: Final = fdu.Bound.ALL
# Where a query's first page is in a read's first native call: not there, because it
# needs no native projection (`_UNASKED`), or because it reads its own (`_OWN_READ`).
_UNASKED: Final = -1
_OWN_READ: Final = -2

_ENTRY_TYPES = {
    fdu.EntryKind.FILE: EntryType.FILE,
    fdu.EntryKind.DIR: EntryType.DIRECTORY,
    fdu.EntryKind.SYMLINK: EntryType.SYMLINK,
}
_PHASES = {phase.value: LifecyclePhase(phase.value) for phase in fdu.LifecyclePhase}
_COVERAGE_REASONS = {reason.value: CoverageReason(reason.value) for reason in fdu.CoverageReason}
_ALL_DATA_QUERIES = frozenset(QueryKind)
_DATA_DOMAINS = frozenset(
    {
        fdu.ImpactDomain.TOPOLOGY,
        fdu.ImpactDomain.METADATA,
        fdu.ImpactDomain.CLASSIFICATION,
        fdu.ImpactDomain.AGGREGATES,
        fdu.ImpactDomain.CONTENT,
    }
)
# Discovery has ended in these phases, so a directory's aggregates are final for what
# the index retains even where coverage is partial (a budget stop, an unreadable
# directory); during discovery they are pending, which the host reads from `None`.
_SETTLED = frozenset(
    {fdu.LifecyclePhase.READY, fdu.LifecyclePhase.WATCHING, fdu.LifecyclePhase.STOPPED}
)
# Partial coverage that is not done yet, or that a budget stop ended: the index holds
# less than the root, so it is `partial`.
_UNFINISHED = frozenset({fdu.CoverageReason.BUILDING, fdu.CoverageReason.BUDGET})
# What a read answers before a gated root has opened its native index.
_EMPTY_IMAGE: Final = ProjectorImage(sequence=0, entries=(), files=0, directories=0)
_NO_WORK: Final = WorkCounters()


class _VersionMovedError(Exception):
    """A follow-up native read at the first read's version found it gone."""


class _CatalogMovedError(_VersionMovedError):
    """A catalog's chain of native pages found the read's version gone: fdu did not hold
    one version for as long as the pages took, which the read's next attempts answer
    from the image instead (`_read_once`)."""


@dataclass(frozen=True, slots=True)
class _Attempt:
    """One attempt at a read on a worker: its result, or the move that ended it, and the
    processor time it took."""

    result: ReadResult | None
    moved: _VersionMovedError | None
    cpu_ns: int


# ── Registry: the classification profile fdu reads ─────────────────────────────────────


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_strings(values: Sequence[str]) -> str:
    return "[" + ", ".join(_toml_string(value) for value in values) + "]"


# Every field of the parsed registry the profile below either writes or deliberately
# leaves out as presentation. `tests/test_fdu_provider.py` holds these sets equal to the
# registry dataclasses' fields, so a field added to the registry fails that test until
# someone decides which kind it is.
PROFILE_FIELDS: Final = {
    "group": {"written": {"id", "label", "order"}, "presentation": {"icon"}},
    "family": {
        "written": {"id", "label", "group_id", "order"},
        "presentation": {
            "extensions",  # derived from the kinds, not declared
            "hue",
            "linguist",
            "linguist_color",
            "deviation",
            "lightness_rank",
            "chroma_ratio",
            "icon",
        },
    },
    "kind": {
        "written": {
            "id",
            "family_id",
            "group_id",
            "content_family",
            "extensions",
            "filenames",
            "shebangs",
            "priority",
        },
        "presentation": set(),
    },
}
# The schema fdu 0.6.0 reads (3 and 4); the profile declares the newer.
PROFILE_SCHEMA_VERSION: Final = 4
# fdu 0.6.0 requires a family `hue` in [0, 360) and does not retain it: it is outside
# fdu's registry fingerprint, so this constant changes no identity or classification.
PROFILE_PLACEHOLDER_HUE: Final = 0


def classification_profile(registry: FileTypeRegistry) -> str:
    """The File Rollup classification profile of *registry*, as fdu 0.6.0 reads it.

    Written from the registry Metabrowser already parsed and validated, never by editing
    its text: every field fdu classifies by (D9) and nothing else, so a presentation
    field a later schema adds cannot reach fdu's strict parser, and one registry is one
    classification identity whatever its presentation says.
    """

    lines = [
        f"schema_version = {PROFILE_SCHEMA_VERSION}",
        f"registry_revision = {registry.revision}",
        f"max_extension_components = {registry.max_extension_components}",
    ]
    for group in registry.groups:
        lines += [
            "",
            "[[group]]",
            f"id = {_toml_string(group.id)}",
            f"label = {_toml_string(group.label)}",
            f"order = {group.order}",
        ]
    for family in registry.families:
        lines += [
            "",
            "[[family]]",
            f"id = {_toml_string(family.id)}",
            f"label = {_toml_string(family.label)}",
            f"group = {_toml_string(family.group_id)}",
            f"order = {family.order}",
            f"hue = {PROFILE_PLACEHOLDER_HUE}",
        ]
    for kind in registry.kinds:
        lines += ["", "[[kind]]", f"id = {_toml_string(kind.id)}"]
        if kind.family_id is not None:
            lines.append(f"family = {_toml_string(kind.family_id)}")
        else:
            lines.append(f"group = {_toml_string(kind.group_id)}")
        lines += [
            f"content_family = {_toml_string(kind.content_family.value)}",
            f"extensions = {_toml_strings(kind.extensions)}",
            f"filenames = {_toml_strings(kind.filenames)}",
            f"shebangs = {_toml_strings(kind.shebangs)}",
            f"priority = {kind.priority}",
        ]
    return "\n".join(lines) + "\n"


# ── Error translation ──────────────────────────────────────────────────────────────────


def _translate[T](function: Callable[..., T], /, *args: object, **kwargs: object) -> T:
    """Call fdu and translate its failures into the contract's.

    A native panic is a ``BaseException`` (``pyo3_runtime.PanicException``) and a
    poisoned or failed root is the bare ``OpenedIndexError``; both mean this handle can
    no longer serve, which is ``ProviderFailureError`` (D14). Cancellation and
    interpreter exit pass through.
    """

    try:
        return function(*args, **kwargs)
    except fdu.OpenedIndexClosedError as error:
        raise InventoryClosedError("the fdu index is closed") from error
    except (
        fdu.VersionUnavailableError,
        fdu.ContinuationUnavailableError,
        fdu.ChangeCursorUnavailableError,
    ) as error:
        raise VersionUnavailableError("fdu no longer holds the version this read needs") from error
    except fdu.OpenedIndexStoppedError as error:
        raise InventoryContractError("fdu stopped this root at its file budget") from error
    except fdu.OpenedIndexLimitError as error:
        raise InventoryContractError("the request is past one of fdu's bounds") from error
    except fdu.OpenedIndexError as error:
        raise ProviderFailureError("fdu can no longer serve this root") from error
    except fdu_package.FduError as error:
        raise InventoryContractError("fdu refused the request") from error
    except (KeyboardInterrupt, SystemExit, GeneratorExit, asyncio.CancelledError):
        raise
    except BaseException as error:
        if isinstance(error, Exception):
            raise
        raise ProviderFailureError("fdu panicked") from error


def _work(native: fdu.Work) -> WorkCounters:
    return WorkCounters(
        **{name: getattr(native, name) for name in WorkCounters.__dataclass_fields__}
    )


def _sum_work(left: WorkCounters, right: WorkCounters) -> WorkCounters:
    return WorkCounters(
        **{
            name: getattr(left, name) + getattr(right, name)
            for name in WorkCounters.__dataclass_fields__
        }
    )


def _sum_metrics(left: BoundaryMetrics, right: BoundaryMetrics) -> BoundaryMetrics:
    cpu = (
        None
        if left.cpu_time_ns is None or right.cpu_time_ns is None
        else left.cpu_time_ns + right.cpu_time_ns
    )
    return BoundaryMetrics(
        bytes_copied=left.bytes_copied + right.bytes_copied,
        lock_wait_ns=left.lock_wait_ns + right.lock_wait_ns,
        cpu_time_ns=cpu,
        wall_time_ns=left.wall_time_ns + right.wall_time_ns,
    )


def _combine_semantics(version: fdu.EngineVersion) -> str:
    """fdu's three native semantic identities, hashed in the contract's pair form."""

    components = (
        ("schema", "fdu-semantics-v1"),
        ("ignore_rules", str(version.semantics.ignore_rules_fingerprint)),
        ("reducers", str(version.semantics.reducers_fingerprint)),
        ("type_rules", str(version.semantics.type_rules_fingerprint)),
    )
    payload = json.dumps(sorted(components), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _canonical_portable(portable: str) -> str:
    """fdu's portable path as Metabrowser's canonical path.

    Both escape ``%`` and undecodable bytes alike; only Metabrowser escapes a POSIX
    backslash (D10). The identity translates exactly. Native row order does not (F2): a
    directory or catalog page holding such a name is ordered by fdu's spelling.
    """

    return portable if "\\" not in portable else portable.replace("\\", "%5C")


def _ancestors(path: str) -> Iterable[str]:
    """*path*'s strict ancestors, nearest first, the root ``""`` last."""

    while path:
        path = path.rpartition("/")[0]
        yield path


def _without_frames[E: BaseException](error: E) -> E:
    """*error* and the errors it was raised from, without their tracebacks.

    A read that found its version moved waits before it starts over, and the move is
    kept for that wait as the cause of the refusal a last attempt raises. Its frames
    would keep alive everything the attempt held when it ended, a build's rows among
    them, through the wait and the next attempt.
    """

    pending: list[BaseException | None] = [error]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        current.__traceback__ = None
        pending += [current.__cause__, current.__context__]
    return error


def _first_catalog(query: ReadQuery) -> bool:
    """Whether *query* is a catalog's first page, which the image may answer."""

    return isinstance(query, CatalogQuery) and query.after is None


def _projector_continuation(request: ReadRequest) -> bool:
    """Whether *request* continues a page the projector retained: a composed tree's, or
    a catalog's that the image answered. The adapter's own tokens, for fdu's
    continuation records, name the kind after `fdu.` (`_token`); the projector's do not."""

    return (
        len(request.queries) == 1
        and isinstance(request.queries[0], (FilteredTreeQuery, CatalogQuery))
        and request.queries[0].after is not None
        and not request.queries[0].after.startswith("fdu.")
    )


def _adjust(counts: dict[str, int], path: str, delta: int) -> None:
    value = counts.get(path, 0) + delta
    if value:
        counts[path] = value
    else:
        counts.pop(path, None)


@dataclass(slots=True)
class _HeldImage:
    """What the adapter keeps of the one image the projector holds: the fdu versions its
    entries were read at, and the two facts about them that decide a file-less
    directory's `empty` and that no retained entry carries.

    Every entry was read at a version from `since` to `sequence`, so the image is one
    version's exactly when the two are equal (:attr:`exact`). An image built while fdu
    moved spans several, and the patch that reads again every path fdu's journal names
    after `since` makes it the later version's (`_patch_image`).

    fdu's rollup counts files, so only a symlink can make a file-less directory hold a
    leaf, and only a directory whose listing fdu could not complete can make it unknown.
    Both are kept as sets, with a count for each directory above one, so that a whole
    image and a patched one decide `empty` by the one rule (:meth:`empty`).

    `uncharged` is the native work spent on the image that no read has been charged
    yet: a build that fdu moved during is kept for the next attempt's patch, and the
    first read answered from the image is charged for both (:meth:`charge`).
    """

    since: int
    sequence: int
    final: bool
    uncharged: WorkCounters = field(default_factory=WorkCounters)
    symlinks: set[str] = field(default_factory=set)
    incomplete: set[str] = field(default_factory=set)
    # For each directory: the symlinks below it, and the incomplete directories at or
    # below it. A directory with neither has no key.
    symlinks_below: dict[str, int] = field(default_factory=dict)
    incomplete_below: dict[str, int] = field(default_factory=dict)

    @property
    def exact(self) -> bool:
        return self.since == self.sequence

    def charge(self, work: WorkCounters = _NO_WORK) -> WorkCounters:
        """*work* with the work no read has been charged yet, which this takes."""

        charged, self.uncharged = _sum_work(self.uncharged, work), WorkCounters()
        return charged

    def note(self, path: str, *, symlink: bool, incomplete: bool) -> None:
        """Record what the entry at *path* is now: a symlink, a directory whose listing
        is incomplete, or neither (any other entry, or none)."""

        if symlink != (path in self.symlinks):
            delta = 1 if symlink else -1
            (self.symlinks.add if symlink else self.symlinks.discard)(path)
            for ancestor in _ancestors(path):
                _adjust(self.symlinks_below, ancestor, delta)
        if incomplete != (path in self.incomplete):
            delta = 1 if incomplete else -1
            (self.incomplete.add if incomplete else self.incomplete.discard)(path)
            _adjust(self.incomplete_below, path, delta)
            for ancestor in _ancestors(path):
                _adjust(self.incomplete_below, ancestor, delta)

    def empty(self, path: str) -> bool | None:
        """Whether the file-less directory at *path* holds nothing: not when a symlink
        is below it, unknown when a listing at or below it is incomplete, and so
        otherwise."""

        if path in self.symlinks_below:
            return False
        if path in self.incomplete_below:
            return None
        return True


@dataclass(frozen=True, slots=True)
class _LedgerEntry:
    identity: tuple[object, ...]
    emitted: int
    count: CountResult | None = None


class FduInventoryHandle:
    """One opened fdu root behind Metabrowser's ``InventoryHandle`` protocol."""

    def __init__(
        self,
        *,
        root: Path,
        config: InventoryConfig,
        seams: ProviderSeams,
    ) -> None:
        self._root = root
        self._config = config
        self._seams = seams
        self._index: fdu.OpenedIndex | None = None
        self._scope_fingerprint = inventory_scope_fingerprint(config)
        self._registry = load_file_type_registry_from_text(config.registry_document)
        # Until fdu has parsed the profile there is no native identity to hash; a gated
        # handle answers at sequence 0 with the profile's own digest, and the native
        # identity is checked against nothing earlier because no read preceded it.
        self._semantic_fingerprint: str | None = None
        self._session = f"fdu-{uuid.uuid4().hex}"
        self._native_session: int | None = None
        self._native_identity: fdu.EngineVersion | None = None
        self._version_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._opened = asyncio.Event()
        self._open_task: asyncio.Task[None] | None = None
        self._open_error: BaseException | None = None
        self._changes_active = False
        self._closing = False
        self._closed = False
        self._close_task: asyncio.Task[None] | None = None
        self._poll_executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="metabrowser-fdu-poll"
        )
        self._read_executor = ThreadPoolExecutor(
            max_workers=READ_WORKERS, thread_name_prefix="metabrowser-fdu-read"
        )
        self._chain_executor = ThreadPoolExecutor(
            max_workers=CHAIN_WORKERS, thread_name_prefix="metabrowser-fdu-chain"
        )
        self._compose_executor = ThreadPoolExecutor(
            max_workers=COMPOSE_WORKERS, thread_name_prefix="metabrowser-fdu-compose"
        )
        self._work_lock = threading.Lock()
        self._read_requests = 0
        self._cumulative_work = WorkCounters()
        self._cumulative_metrics = BoundaryMetrics(cpu_time_ns=0)
        self._ledger: OrderedDict[str, _LedgerEntry] = OrderedDict()
        self._ledger_lock = threading.Lock()
        self._projector = ImageProjector(
            config=config, version_for=self._version, max_retained_rows=seams.max_retained_rows
        )
        # Held across building or patching an image and projecting from it, so one
        # image is loaded at a time and the projector has one caller: the one compose
        # worker, a read before the gated open, or `close()`.
        self._projector_lock = threading.Lock()
        # The image the projector holds, or `None` when it holds none. Written only by
        # `_materialize` and `close()`, under `_projector_lock`.
        self._image: _HeldImage | None = None
        self._directories_indexed = 0
        # Why native observation is not running although the config asked for it, or
        # `None`. Set once at open and never cleared: the handle is degraded for life (D5).
        self._observer_gap: str | None = None
        self._observing = False
        # The observer as the Python provider words it (`watch_backends`): why this mode
        # was chosen, as `select_watch_mode` says or `override` for an explicit choice; and,
        # for a root served unobserved, the mode that failed (`none` where fdu has no
        # observer of the kind the root needs) and why.
        self._watch_reason = "disabled"
        self._gap_mode = WatchMode.NONE
        self._gap_reason = "watch-failed"
        self._counts_lock = threading.Lock()
        self._counts: dict[str, int] = {}
        # The `.gitignore` files fdu refused, as of the last diagnostics read: they stand
        # until a change to them is read, so a change batch, which reads diagnostics only
        # when fdu retains issues, carries the last known.
        self._refused_controls: InventoryIssue | None = None

    def compositions(self) -> dict[str, int]:
        """How many times this handle composed or worked around each thing, by name:
        images built, patched, and reused, their native reads, rows, and patched paths,
        the builds fdu moved during (`images_across_versions`), why a patch gave way to
        a build (`image_rebuild_*`), each composed kind, the catalogs answered from the
        image because fdu could not hold a version for their native pages
        (`fallback_catalog`, and their continued pages), retries, chained pages, chunked
        reads, and `empty` probes. Logged at debug level when the handle closes."""

        with self._counts_lock:
            return dict(self._counts)

    def _count(self, name: str, amount: int = 1) -> None:
        with self._counts_lock:
            self._counts[name] = self._counts.get(name, 0) + amount

    # Opening --------------------------------------------------------------------------

    def _options(self, *, observe: bool) -> fdu.OpenedOptions:
        config = self._config
        return fdu.OpenedOptions(
            follow_symlinks=config.follow_symlinks,
            one_filesystem=config.one_filesystem,
            prune_hidden=not config.include_hidden,
            hidden_allow=config.hidden_allowlist,
            exclude_special=True,
            max_files=config.budget.max_files,
            observe=observe,
            journal_capacity_bytes=max(
                NATIVE_MIN_JOURNAL_BYTES, config.change_queue_size * JOURNAL_BYTES_PER_QUEUE_SLOT
            ),
            type_rules=classification_profile(self._registry),
            control_budget=CONTROL_BUDGET,
            control_line_limit=CONTROL_LINE_LIMIT,
        )

    def _open_native_sync(self) -> None:
        """Open fdu, observed when the config and the filesystem allow it.

        An observed open that fails with a filesystem error is reopened unobserved, and
        the handle then reports D5's degraded state for life: `ready`, `stale`, and an
        `observation_gap` issue naming the cause. The provider never changes; only
        observation is off.
        """

        mode = self._config.watch_mode
        observe = mode in {"auto", "native"}
        if mode == "native":
            self._watch_reason = "override"
        if mode == "poll":
            # fdu has no polling observer (F20). Not a silent downgrade: the gap is an
            # issue on every state this handle reports.
            self._observer_gap = "fdu has no polling observer; this root is not observed"
            self._gap_reason = "polling-unavailable"
            observe = False
        elif mode == "auto":
            selected, reason = select_watch_mode(self._root)
            self._watch_reason = reason
            if selected != "native":
                # D21: native events are not trusted on a remote or unknown filesystem,
                # and `WATCHFILES_FORCE_POLLING` asks for polling, which fdu lacks.
                self._observer_gap = (
                    f"native observation is not trusted here ({reason}) and fdu has no "
                    "polling observer; this root is not observed"
                )
                self._gap_reason = "polling-unavailable"
                observe = False
        index: fdu.OpenedIndex
        try:
            index = _translate(fdu.OpenedIndex.open, self._root, self._options(observe=observe))
        except InventoryContractError as error:
            cause = error.__cause__
            if not (observe and isinstance(cause, fdu_package.FilesystemError)):
                raise
            # An observed open that fails where an unobserved one succeeds failed for
            # observation, not for the root: an unreadable directory under it (even a
            # pruned one), or a watch limit. fdu gives these no errno to tell them by
            # (`FilesystemError.errno` is `None` for a watcher error), so the test is the
            # second open itself; if that fails too, its error is the root's and is raised.
            index = _translate(fdu.OpenedIndex.open, self._root, self._options(observe=False))
            self._observer_gap = (
                f"fdu could not observe this root ({cause.strerror or cause}); it is not observed"
            )
            self._gap_mode = WatchMode.NATIVE
            self._count("observer_fallback")
            LOG.warning("fdu inventory: %s", self._observer_gap)
            observe = False
        try:
            initial = _translate(index.state)
        except BaseException:
            with contextlib.suppress(Exception):
                index.close()
            raise
        self._observing = observe
        self._native_session = initial.version.session
        self._semantic_fingerprint = _combine_semantics(initial.version)
        with self._version_lock:
            self._native_identity = initial.version
        self._index = index

    async def open_native(self, gate: DiscoveryGate | None) -> None:
        if gate is None:
            await asyncio.to_thread(self._open_native_sync)
            self._opened.set()
            return
        # A root gate: nothing below the root is listed until release, so the native
        # index is not opened until then. The handle answers reads from an empty image
        # at sequence 0 meanwhile, which is fdu's own state before its first commit.
        self._semantic_fingerprint = self._gated_semantic_fingerprint()

        async def opened_after_release() -> None:
            try:
                await gate.hold("")
                gated = self._semantic_fingerprint
                await asyncio.to_thread(self._open_native_sync)
                # The gated identity stands for the session (one handle, one identity).
                self._semantic_fingerprint = gated
            except asyncio.CancelledError:
                raise
            except BaseException as error:
                self._open_error = error
            finally:
                self._opened.set()

        self._open_task = asyncio.create_task(opened_after_release(), name="metabrowser-fdu-open")

    def _gated_semantic_fingerprint(self) -> str:
        return hashlib.sha256(
            ("fdu-gated:" + classification_profile(self._registry)).encode("utf-8")
        ).hexdigest()

    def _require_index(self) -> fdu.OpenedIndex:
        if self._open_error is not None:
            raise ProviderFailureError("fdu could not open this root") from self._open_error
        index = self._index
        if index is None:  # pragma: no cover - callers check `_index` first
            raise InventoryContractError("the fdu index is not open yet")
        return index

    # Identity and state translation ---------------------------------------------------

    def _remember(self, version: fdu.EngineVersion) -> None:
        if version.session != self._native_session:
            raise ProviderFailureError("fdu changed session identity without reopening")
        if self._open_task is None and _combine_semantics(version) != self._semantic_fingerprint:
            raise ProviderFailureError("fdu changed semantic identity within one session")
        with self._version_lock:
            self._native_identity = version

    def _version(self, sequence: int) -> EngineVersion:
        return EngineVersion(
            session=self._session,
            sequence=sequence,
            scope_fingerprint=self._scope_fingerprint,
            semantic_fingerprint=cast("str", self._semantic_fingerprint),
        )

    def _to_version(self, version: fdu.EngineVersion) -> EngineVersion:
        return self._version(version.sequence)

    def _native_expected(self, version: EngineVersion | None) -> fdu.EngineVersion | None:
        if version is None:
            return None
        if (
            version.session != self._session
            or version.scope_fingerprint != self._scope_fingerprint
            or version.semantic_fingerprint != self._semantic_fingerprint
        ):
            raise VersionUnavailableError("the requested version belongs to another session")
        with self._version_lock:
            identity = self._native_identity
        if identity is None:
            raise VersionUnavailableError("the requested version is no longer current")
        return replace(identity, sequence=version.sequence)

    def _canonical(self, value: Path | None) -> str | None:
        if value is None:
            return None
        if value.is_absolute():
            try:
                value = value.relative_to(self._root)
            except ValueError:
                return None
        text = os.fsdecode(value)
        if text in {"", "."}:
            return ""
        return canonical_inventory_path(text.replace(os.sep, "/"))

    def _issues(self, diagnostics: fdu.ReadDiagnostics | None) -> tuple[InventoryIssue, ...]:
        if diagnostics is None:
            return ()
        return tuple(
            InventoryIssue(
                code=IssueCode(issue.kind.value),
                detail=bounded_issue_detail(issue.message or "fdu reported no detail"),
                path=self._canonical(issue.path),
                transient=issue.kind in {fdu.IssueKind.DISAPPEARED, fdu.IssueKind.OBSERVATION_GAP},
            )
            for issue in diagnostics.issues[:MAX_INVENTORY_ISSUES]
        )

    def _gap_issue(self, detail: str) -> InventoryIssue:
        return InventoryIssue(
            code=IssueCode.OBSERVATION_GAP, detail=bounded_issue_detail(detail), transient=True
        )

    def _current_issues(
        self, state: fdu.OpenedState, diagnostics: fdu.ReadDiagnostics | None
    ) -> tuple[InventoryIssue, ...]:
        """The issues *state* has now, from the ones fdu retains.

        fdu retains an issue for the root's life once it meets one, and the retained
        issues are capped, the rest counted as omitted. Among them is an `observation_gap`
        at each directory it could not watch in time (`WatchSetupRace`) or whose files it
        saw before the directory (`UnknownAncestry`), which it then verifies by reading
        it; such a gap stays retained after that, and after the directory is deleted. So
        once fdu reports itself watching and fresh with complete coverage, nothing a
        path's gap names is unverified, and the gaps are history rather than issues: they
        are reported only until then. Every other issue is reported while fdu retains it,
        with the count fdu omitted beside the last, unless only gaps were retained, which
        a fresh and complete root then has none of.
        """

        issues = self._issues(diagnostics)
        omitted = state.issues.omitted
        if (
            state.phase is fdu.LifecyclePhase.WATCHING
            and state.freshness.value == Freshness.FRESH.value
            and state.coverage.kind is fdu.CoverageKind.COMPLETE
        ):
            current = tuple(
                issue
                for issue in issues
                if issue.code is not IssueCode.OBSERVATION_GAP or issue.path is None
            )
            if len(current) < len(issues) and not current:
                omitted = 0
            issues = current
        if omitted and issues:
            last = issues[-1]
            issues = (
                *issues[:-1],
                replace(
                    last,
                    detail=bounded_issue_detail(
                        f"{last.detail} (+{omitted} further issues omitted by fdu)"
                    ),
                ),
            )
        return issues

    def _control_issue(self, diagnostics: fdu.ReadDiagnostics | None) -> InventoryIssue | None:
        """An issue for the `.gitignore` files fdu refused to apply, or `None`."""

        if diagnostics is not None:
            controls = diagnostics.controls
            issue: InventoryIssue | None = None
            if controls.refused:
                first = controls.refusals[0] if controls.refusals else None
                named = (
                    f", first {first.path} past its {first.reason.value.replace('_', ' ')}"
                    if first is not None
                    else ""
                )
                issue = InventoryIssue(
                    code=IssueCode.INVALID_METADATA,
                    detail=bounded_issue_detail(
                        f"fdu refused {controls.refused} .gitignore file(s){named}; their "
                        "rules are not applied"
                    ),
                    path=None if first is None else self._canonical(first.path),
                )
            self._refused_controls = issue
        return self._refused_controls

    def _state(self, state: fdu.OpenedState, diagnostics: fdu.ReadDiagnostics | None) -> IndexState:
        issues = self._current_issues(state, diagnostics)
        refused = self._control_issue(diagnostics)
        if refused is not None:
            issues = (*issues[: MAX_INVENTORY_ISSUES - 1], refused)
        phase = _PHASES[state.phase.value]
        freshness = Freshness(state.freshness.value)
        complete = state.coverage.kind is fdu.CoverageKind.COMPLETE
        if not complete and state.coverage.reason in _UNFINISHED:
            # fdu calls what it holds fresh while it discovers and after a budget stop,
            # since every entry it retains is verified; the index does not hold the root,
            # which the Python provider, and so the host, call `partial`.
            freshness = Freshness.PARTIAL
        if self._observing and state.phase is fdu.LifecyclePhase.READY:
            # With observation on, fdu passes through `ready` between discovery and its
            # pre-watch reconcile. An observer failure is `failed`, never `ready`, so this
            # `ready` is the contract's `reconciling`, not "no live observer".
            phase = LifecyclePhase.RECONCILING
            freshness = Freshness.RECONCILING
        elif self._observing and state.phase is fdu.LifecyclePhase.FAILED and complete:
            # A discovery failure sets coverage partial(failed); an observer failure
            # leaves coverage alone. The latter is D5's readable-but-stale `ready`.
            phase = LifecyclePhase.READY
            freshness = Freshness.STALE
            if not any(issue.code is IssueCode.OBSERVATION_GAP for issue in issues):
                issues = (
                    *issues[: MAX_INVENTORY_ISSUES - 1],
                    self._gap_issue("fdu reported that filesystem observation failed"),
                )
        if self._observer_gap is not None and state.phase in _SETTLED - {
            fdu.LifecyclePhase.STOPPED
        }:
            # Opened unobserved although the config asked for observation (D5, D21).
            freshness = Freshness.STALE
            issues = (*issues[: MAX_INVENTORY_ISSUES - 1], self._gap_issue(self._observer_gap))
        return IndexState(
            phase=phase,
            coverage=Coverage(
                complete=complete,
                reason=(
                    _COVERAGE_REASONS[state.coverage.reason.value]
                    if state.coverage.reason is not None
                    else None
                ),
            ),
            freshness=freshness,
            source=SourceKind(state.source.value),
            progress=IndexProgress(
                # Every entry retained, as the Python provider counts, from the same read's
                # diagnostics; a change batch, which reads them only when fdu has issues,
                # counts the files and listed directories fdu's progress has.
                entries_observed=(
                    diagnostics.entries
                    if diagnostics is not None
                    else state.progress.files_retained + state.progress.directories_complete
                ),
                directories_observed=state.progress.directories_complete,
            ),
            issues=issues,
        )

    def _held_state(self) -> IndexState:
        return IndexState(
            phase=LifecyclePhase.DISCOVERING,
            coverage=Coverage(complete=False, reason=CoverageReason.BUILDING),
            freshness=Freshness.PARTIAL,
            source=SourceKind.SCANNED,
        )

    def _watch_facts(self, state: fdu.OpenedState | None) -> tuple[WatchMode, WatchState, str]:
        """`watch_mode` and `watch_state` in the contract's words, and `watch_reason` in
        the Python provider's (`watch_backends`), from the native state of the same read.

        fdu's observer is live exactly while fdu reports `watching`, so the state agrees
        with the phase the same read reports, and its reason is why native observation
        was chosen. A failed observer reports the mode it ran with and `watch-failed`, as
        a failed Python watcher does: an observed open that fell back to an unobserved
        one (D5) is native, and a root fdu cannot observe at all, since it has no polling
        observer (D21, F20), has no mode and `polling-unavailable`.
        """

        if self._config.watch_mode == "off":
            return WatchMode.NONE, WatchState.OFF, "disabled"
        if state is not None and state.phase is fdu.LifecyclePhase.STOPPED:
            if state.coverage.reason is fdu.CoverageReason.BUDGET:
                return WatchMode.NONE, WatchState.OFF, "resource_budget"
            return WatchMode.NONE, WatchState.OFF, "stopped"
        if self._observer_gap is not None:
            return self._gap_mode, WatchState.FAILED, self._gap_reason
        if state is None:
            return WatchMode.NONE, WatchState.STARTING, "selecting"
        if state.phase is fdu.LifecyclePhase.FAILED:
            if state.coverage.kind is fdu.CoverageKind.COMPLETE:
                return WatchMode.NATIVE, WatchState.FAILED, "watch-failed"
            return WatchMode.NONE, WatchState.FAILED, "provider_failure"
        if state.phase is fdu.LifecyclePhase.WATCHING:
            return WatchMode.NATIVE, WatchState.RUNNING, self._watch_reason
        return WatchMode.NATIVE, WatchState.STARTING, self._watch_reason

    # Entry conversion ---------------------------------------------------------------

    def _contract_entry(
        self,
        entry: fdu.Entry,
        *,
        final: bool,
        empty: bool | None = None,
        probe: set[str] | None = None,
    ) -> InventoryEntry:
        """*entry* as the contract's entry.

        A directory's aggregates are its rollup once discovery has ended (*final*), and
        pending (`None`) before. fdu's rollup counts files, so a directory holding one
        is not empty, and a file-less one whose listing fdu could not complete has an
        unknown `empty`. Any other file-less directory's `empty` is *empty*; with *probe*
        given, its path is added there too, for `_probe_empty` to decide.
        """

        path = _canonical_portable(entry.portable_path)
        parent, separator, name = path.rpartition("/")
        if not separator:
            parent = ""
            name = path if path else self._root.name
        entry_type = _ENTRY_TYPES.get(entry.kind)
        if entry_type is None:
            raise InventoryContractError("fdu returned a special entry the contract excludes")
        if entry_type is EntryType.FILE:
            classification = entry.classification
            extension = (
                classification.logical_extension
                if classification is not None and classification.logical_extension is not None
                else ""
            )
            return InventoryEntry(
                path=path,
                parent=parent,
                name=name,
                type=entry_type,
                ext=extension,
                size=entry.attrs.size,
                mtime_ns=entry.attrs.mtime_ns,
                gitignored=entry.ignored,
            )
        if entry_type is EntryType.SYMLINK:
            return InventoryEntry(
                path=path,
                parent=parent,
                name=name,
                type=entry_type,
                ext="",
                size=entry.attrs.size,
                mtime_ns=entry.attrs.mtime_ns,
                gitignored=entry.ignored,
            )
        rollup = entry.rollup
        if not final or rollup is None:
            return InventoryEntry(
                path=path,
                parent=parent,
                name=name,
                type=entry_type,
                ext="",
                size=0,
                mtime_ns=0,
                gitignored=entry.ignored,
            )
        if rollup.all.files:
            empty = False
        elif entry.children_complete is False:
            empty = None
        elif probe is not None:
            probe.add(path)
        newest = rollup.all.newest_mtime_ns or 0
        return InventoryEntry(
            path=path,
            parent=parent,
            name=name,
            type=entry_type,
            ext="",
            size=0,
            mtime_ns=newest,
            gitignored=entry.ignored,
            total_files=rollup.all.files,
            total_size=rollup.all.bytes,
            unignored_files=rollup.unignored.files,
            unignored_size=rollup.unignored.bytes,
            newest_mtime_ns=newest,
            empty=empty,
        )

    # Continuation tokens --------------------------------------------------------------

    def _token(self, kind: str, continuation: fdu.Continuation) -> str:
        return f"fdu.{kind}.{continuation.session:x}.{continuation.ordinal:x}"

    def _decode(self, kind: str, token: str) -> fdu.Continuation:
        parts = token.split(".")
        if len(parts) != 4 or parts[0] != "fdu" or parts[1] != kind:
            raise VersionUnavailableError(f"the {kind} continuation is not an fdu page token")
        try:
            session = int(parts[2], 16)
            ordinal = int(parts[3], 16)
        except ValueError as error:
            raise VersionUnavailableError(f"the {kind} continuation is malformed") from error
        return fdu.Continuation(session=session, ordinal=ordinal)

    def _ledger_put(
        self,
        token: str,
        identity: tuple[object, ...],
        emitted: int,
        count: CountResult | None = None,
    ) -> None:
        with self._ledger_lock:
            self._ledger[token] = _LedgerEntry(identity=identity, emitted=emitted, count=count)
            while len(self._ledger) > NATIVE_MAX_CONTINUATIONS:
                self._ledger.popitem(last=False)

    def _ledger_take(self, token: str, identity: tuple[object, ...]) -> _LedgerEntry:
        with self._ledger_lock:
            entry = self._ledger.get(token)
            if entry is None or entry.identity != identity:
                raise VersionUnavailableError(
                    "the continuation is unavailable or belongs to a different query"
                )
        return entry

    def _ledger_consume(self, token: str) -> None:
        with self._ledger_lock:
            self._ledger.pop(token, None)

    @staticmethod
    def _directory_identity(query: DirectoryQuery) -> tuple[object, ...]:
        return ("directory", query.path, query.max_depth, query.include_ignored)

    @staticmethod
    def _catalog_identity(query: CatalogQuery) -> tuple[object, ...]:
        return (
            "catalog",
            query.include_ignored,
            query.terminal_extensions,
            query.ancestor_names,
            query.size_less_than,
            query.count_cap,
        )

    @staticmethod
    def _catalog_selection(query: CatalogQuery) -> fdu.EntrySelection:
        # The contract's sizes are a file's length in bytes. fdu filters by allocated
        # blocks unless told otherwise, which keeps a sparse file below a bound its length
        # passes, and drops a small file with preallocated blocks
        # (`test_provider_sizes_are_apparent_bytes_not_allocated_blocks`).
        return fdu.EntrySelection(
            query=fdu.Selection(kinds=(fdu.EntryKind.FILE,), size=fdu_package.SizeMetric.APPARENT),
            max_size=None if query.size_less_than is None else query.size_less_than - 1,
            exclude_ignored=not query.include_ignored,
            terminal_extensions=query.terminal_extensions,
            ancestor_names=query.ancestor_names,
        )

    # Reads ---------------------------------------------------------------------------

    async def read(self, request: ReadRequest) -> ReadResult:
        """*request* at one fdu version.

        An unpinned read whose version moved under it is tried again until one deadline,
        `RETRY_BUDGET_S` after this call, so the time it waited for a worker counts; the
        waits between attempts are the event loop's, so a read waiting to retry holds no
        worker, and each attempt takes the pool its cost calls for (`_executor_for`).
        """

        self._ensure_open()
        wall_started = time.monotonic_ns()
        deadline = time.monotonic() + RETRY_BUDGET_S
        loop = asyncio.get_running_loop()
        delay = RETRY_FIRST_S
        cpu_ns = 0
        # Set once a catalog's native chain has found its version gone: the attempts after
        # it answer the catalog from the image.
        catalog_from_image = False
        while True:
            attempt = await loop.run_in_executor(
                self._executor_for(request, catalog_from_image=catalog_from_image),
                self._attempt,
                request,
                catalog_from_image,
            )
            cpu_ns += attempt.cpu_ns
            if attempt.result is not None:
                result = attempt.result
                break
            if request.at_version is not None:
                raise VersionUnavailableError(
                    "the fdu version moved during a coherent read"
                ) from attempt.moved
            if time.monotonic() + delay >= deadline:
                # The host answers this as the retryable `inventory_version_moved`.
                raise VersionUnavailableError(
                    "fdu did not hold one version long enough to answer this read"
                ) from attempt.moved
            if isinstance(attempt.moved, _CatalogMovedError):
                catalog_from_image = True
            self._count("read_retries")
            await asyncio.sleep(delay)
            delay = min(delay * 2, RETRY_MAX_S)
            # A read waiting to retry when the handle starts closing ends here rather than
            # holding `close()` for its budget.
            self._ensure_open()
        metrics = replace(
            result.metrics, cpu_time_ns=cpu_ns, wall_time_ns=time.monotonic_ns() - wall_started
        )
        with self._work_lock:
            self._read_requests += 1
            self._cumulative_work = _sum_work(self._cumulative_work, result.work)
            self._cumulative_metrics = _sum_metrics(self._cumulative_metrics, metrics)
        return replace(result, metrics=metrics)

    def _executor_for(
        self, request: ReadRequest, *, catalog_from_image: bool = False
    ) -> ThreadPoolExecutor:
        if self._uses_image(request) or (
            catalog_from_image and any(_first_catalog(query) for query in request.queries)
        ):
            return self._compose_executor
        if _projector_continuation(request):
            return self._read_executor
        if any(
            isinstance(query, CatalogQuery)
            or (isinstance(query, DirectoryQuery) and query.max_rows > NATIVE_MAX_PAGE_ROWS)
            for query in request.queries
        ):
            return self._chain_executor
        return self._read_executor

    def _ensure_open(self) -> None:
        with self._lifecycle_lock:
            if self._closed or self._closing:
                raise InventoryClosedError("the fdu inventory handle is closed")

    def _attempt(self, request: ReadRequest, catalog_from_image: bool = False) -> _Attempt:
        started = time.thread_time_ns()
        # Checked on the worker too, so a read still queued when the handle starts closing
        # ends without touching the native handle.
        self._ensure_open()
        try:
            result = self._read_once(request, catalog_from_image=catalog_from_image)
        except _VersionMovedError as moved:
            return _Attempt(
                result=None, moved=_without_frames(moved), cpu_ns=time.thread_time_ns() - started
            )
        return _Attempt(result=result, moved=None, cpu_ns=time.thread_time_ns() - started)

    @staticmethod
    def _uses_image(request: ReadRequest) -> bool:
        """Whether *request* is answered from the image: it asks a composed kind, and is
        not the continuation of one, which is the projector's retained rows."""

        return any(
            isinstance(query, COMPOSED_QUERY_TYPES)
            and not (isinstance(query, FilteredTreeQuery) and query.after is not None)
            for query in request.queries
        )

    def _read_held(self, request: ReadRequest) -> ReadResult:
        """A read before the gated native open: the empty index at sequence 0."""

        version = self._version(0)
        if request.at_version is not None and request.at_version != version:
            raise VersionUnavailableError("the requested version is not this handle's")
        state = self._held_state()
        diagnostics = self._diagnostics(None)
        results: dict[str, ProjectionResult] = {}
        with self._projector_lock:
            for query in request.queries:
                if isinstance(query, DiagnosticsQuery):
                    results[query.query_id] = DiagnosticsProjection(
                        query_id=query.query_id, payload=diagnostics
                    )
                elif isinstance(query, EntryQuery):
                    results[query.query_id] = EntryProjection(
                        query_id=query.query_id, presence=EntryPresence.UNKNOWN, entry=None
                    )
                elif isinstance(query, DirectoryQuery):
                    results[query.query_id] = DirectoryProjection(
                        query_id=query.query_id, entries=()
                    )
                elif isinstance(query, CatalogQuery):
                    results[query.query_id] = CatalogProjection(
                        query_id=query.query_id,
                        records=(),
                        total_matches=CountResult(CountKind.EXACT, 0),
                    )
                else:
                    self._projector.load(_EMPTY_IMAGE, state=state, diagnostics=diagnostics)
                    results[query.query_id], _work_unused = self._projector.project(query)
                    # Nothing is held of it: the first read after the open builds one.
                    self._projector.release()
        return ReadResult(
            version=version,
            cursor=version.cursor,
            state=state,
            projections=tuple(results[query.query_id] for query in request.queries),
            work=WorkCounters(),
        )

    def _checkpoint(self, index: fdu.OpenedIndex, expected: fdu.EngineVersion | None) -> ReadResult:
        # `Diagnostics()` costs no work and carries the state's issues, so one native call
        # answers the checkpoint at whatever version it reads.
        response = _translate(index.read, fdu.Diagnostics(), expected=expected)
        self._remember(response.version)
        first = response.results[0]
        diagnostics = first.value if isinstance(first, fdu.DiagnosticsResult) else None
        version = self._to_version(response.version)
        return ReadResult(
            version=version,
            cursor=version.cursor,
            state=self._state(response.state, diagnostics),
            projections=(),
            work=_work(response.work),
        )

    def _read_once(self, request: ReadRequest, *, catalog_from_image: bool = False) -> ReadResult:
        """*request* at one fdu version, or `_VersionMovedError`.

        With *catalog_from_image*, a catalog's first page is answered from the image at
        the read's version, as the composed kinds are, once discovery has ended: the
        read's earlier attempt found that fdu did not hold one version for as long as
        the catalog's native pages took (`_CatalogMovedError`). The answer is the Python
        provider's catalog of the same entries, exact and at one version, and
        `compositions()` counts it as `fallback_catalog`.
        """

        if self._index is None and self._open_error is None:
            return self._read_held(request)
        index = self._require_index()
        # A retained continuation of a composed tree, or of a catalog answered from the
        # image, is its image's rows at its version, so it answers although fdu's tip
        # has moved: the pin is honoured, not relaxed.
        if _projector_continuation(request):
            continued = self._projector.continued(request)
            if continued is not None:
                catalog = isinstance(request.queries[0], CatalogQuery)
                self._count(
                    "fallback_catalog_continuations" if catalog else "composed_continuations"
                )
                return continued
        expected = self._native_expected(request.at_version)
        if not request.queries:
            return self._checkpoint(index, expected)

        composed = [query for query in request.queries if isinstance(query, COMPOSED_QUERY_TYPES)]
        # Catalogs the image may answer, decided once the first call says whether
        # discovery has ended.
        from_image = [
            query
            for query in request.queries
            if catalog_from_image and isinstance(query, CatalogQuery) and query.after is None
        ]
        wants_root = (
            bool(composed)
            or bool(from_image)
            or any(isinstance(query, DiagnosticsQuery) for query in request.queries)
        )
        catalogs = sum(isinstance(query, CatalogQuery) for query in request.queries)
        listings = any(isinstance(query, (EntryQuery, DirectoryQuery)) for query in request.queries)
        # One native call answers a read wherever it can: fdu's version moves between any
        # two calls while it discovers or the files change, and a follow-up pinned to the
        # first call's version then fails the read. So the first call carries
        # `Diagnostics()`, which costs no work and holds the state's issues; the root's
        # `Lookup` when a composed kind or the diagnostics need it; and every query's first
        # page. A catalog's page shares that call only as its one work-bearing projection,
        # so that the catalog's own work is known (`_catalog_read` charges it as one pass).
        catalog_first = catalogs == 1 and not listings and not wants_root
        projections: list[fdu.Projection] = [fdu.Diagnostics()]
        if wants_root:
            projections.append(fdu.Lookup(""))
        plan: list[tuple[ReadQuery, int]] = []
        for query in request.queries:
            if isinstance(query, EntryQuery):
                native = native_inventory_path(query.path)
                if native is None:
                    plan.append((query, _UNASKED))
                    continue
                plan.append((query, len(projections)))
                projections.append(fdu.Lookup(native))
            elif isinstance(query, DirectoryQuery):
                if query.after is not None:
                    self._ledger_take(query.after, self._directory_identity(query))
                elif native_inventory_path(query.path) is None:
                    plan.append((query, _UNASKED))
                    continue
                plan.append((query, len(projections)))
                projections.append(self._directory_first(query))
            elif isinstance(query, CatalogQuery):
                if query.after is not None:
                    self._ledger_take(query.after, self._catalog_identity(query))
                if catalog_first:
                    plan.append((query, len(projections)))
                    projections.append(self._catalog_first(query))
                else:
                    plan.append((query, _OWN_READ))
            else:
                plan.append((query, _UNASKED))

        first = self._read_chunked(index, projections, expected)
        self._remember(first.version)
        version = first.version
        found = first.results[0]
        diagnostics = found.value if isinstance(found, fdu.DiagnosticsResult) else None
        root_entry: fdu.Entry | None = None
        if wants_root:
            looked_up = first.results[1]
            if isinstance(looked_up, fdu.LookupResult):
                root_entry = looked_up.value.value
        complete = first.state.coverage.kind is fdu.CoverageKind.COMPLETE
        final = complete or first.state.phase in _SETTLED
        if root_entry is not None and root_entry.rollup is not None:
            # fdu's root rollup counts the directories below the root; the contract's
            # `directories_indexed` counts the root too.
            self._directories_indexed = root_entry.rollup.all.dirs + 1
        state = self._state(first.state, diagnostics)
        work = _work(first.work)
        results: dict[str, ProjectionResult] = {}
        # File-less directories the projections carry, whose `empty` one bundled probe
        # pass decides once every native projection is converted.
        probe: set[str] = set()

        for query, position in plan:
            answered = first.results[position] if position >= 0 else None
            if isinstance(query, EntryQuery):
                results[query.query_id] = self._entry_projection(
                    query, answered, complete=complete, final=final, probe=probe
                )
            elif isinstance(query, DirectoryQuery):
                if answered is not None and query.max_rows > NATIVE_MAX_PAGE_ROWS:
                    answered, extra = self._continued_tree(index, answered, query, version=version)
                    work = _sum_work(work, extra)
                results[query.query_id] = self._directory_projection(
                    query, answered, final=final, probe=probe
                )
            elif isinstance(query, CatalogQuery):
                if final and query in from_image:
                    continue  # Answered from the image, below.
                try:
                    projection, extra = self._catalog_read(
                        index,
                        query,
                        version=version,
                        first_page=None if answered is None else (answered, _work(first.work)),
                    )
                except _CatalogMovedError:
                    raise
                except _VersionMovedError as moved:
                    raise _CatalogMovedError() from moved
                results[query.query_id] = projection
                work = _sum_work(work, extra)
        if probe:
            results = self._with_probed_empty(results, self._probe_empty(index, probe, version))

        provider_diagnostics = self._diagnostics(first.state)
        imaged: list[ComposedQuery | CatalogQuery] = [*composed]
        if final:
            imaged += from_image
        if imaged:
            composed_results, composed_work = self._compose(
                index,
                imaged,
                version=version,
                total_entries=diagnostics.entries if diagnostics is not None else 0,
                final=final,
                root_entry=root_entry,
                state=state,
                diagnostics=provider_diagnostics,
            )
            results.update(composed_results)
            work = _sum_work(work, composed_work)

        for query in request.queries:
            if isinstance(query, DiagnosticsQuery):
                results[query.query_id] = DiagnosticsProjection(
                    query_id=query.query_id, payload=provider_diagnostics
                )

        translated = self._to_version(version)
        ordered = tuple(results[query.query_id] for query in request.queries)
        # fdu counts a `Tree` page's own directory among the rows it returned; the
        # contract's `rows_returned` is the rows the projections carry.
        work = replace(work, rows_returned=sum(projection_rows(item) for item in ordered))
        return ReadResult(
            version=translated,
            cursor=translated.cursor,
            state=state,
            projections=ordered,
            work=work,
        )

    def _directory_first(self, query: DirectoryQuery) -> fdu.Projection:
        page = fdu.Page(
            limit=min(query.max_rows, NATIVE_MAX_PAGE_ROWS),
            max_work=min(query.max_work, NATIVE_MAX_PAGE_WORK),
        )
        if query.after is not None:
            return fdu.Continue(continuation=self._decode("tree", query.after), page=page)
        native = native_inventory_path(query.path)
        if native is None:  # pragma: no cover - the planner answers these without fdu
            raise InventoryContractError("the directory path has no native spelling")
        return fdu.Tree(
            path=native, page=page, depth=query.max_depth, include_ignored=query.include_ignored
        )

    def _catalog_first(self, query: CatalogQuery) -> fdu.Projection:
        page = fdu.Page(
            limit=min(query.max_rows, NATIVE_MAX_PAGE_ROWS),
            max_work=min(query.max_work, NATIVE_MAX_PAGE_WORK),
        )
        if query.after is not None:
            return fdu.Continue(continuation=self._decode("flat", query.after), page=page)
        return fdu.Flat(
            selection=self._catalog_selection(query), shape=fdu.RowShape.COMPACT, page=page
        )

    def _read_chunked(
        self,
        index: fdu.OpenedIndex,
        projections: list[fdu.Projection],
        expected: fdu.EngineVersion | None,
    ) -> fdu.ReadResponse:
        """One coherent read of any number of projections, 16 at a time at one version."""

        first = _translate(index.read, *projections[:NATIVE_MAX_PROJECTIONS], expected=expected)
        if len(projections) <= NATIVE_MAX_PROJECTIONS:
            return first
        results = list(first.results)
        work = _work(first.work)
        for offset in range(NATIVE_MAX_PROJECTIONS, len(projections), NATIVE_MAX_PROJECTIONS):
            try:
                chunk = _translate(
                    index.read,
                    *projections[offset : offset + NATIVE_MAX_PROJECTIONS],
                    expected=first.version,
                )
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            results.extend(chunk.results)
            work = _sum_work(work, _work(chunk.work))
        self._count("projection_chunks", len(projections) // NATIVE_MAX_PROJECTIONS)
        native_work = fdu.Work(
            **{name: getattr(work, name) for name in fdu.Work.__dataclass_fields__}
        )
        return replace(first, results=tuple(results), work=native_work)

    def _entry_projection(
        self,
        query: EntryQuery,
        result: fdu.ProjectionResult | None,
        *,
        complete: bool,
        final: bool,
        probe: set[str],
    ) -> EntryProjection:
        if result is None:
            presence = EntryPresence.ABSENT if complete else EntryPresence.UNKNOWN
            return EntryProjection(query_id=query.query_id, presence=presence, entry=None)
        if not isinstance(result, fdu.LookupResult):
            raise InventoryContractError("fdu answered a lookup with another projection")
        knowledge = result.value
        if knowledge.kind is fdu.KnowledgeKind.PRESENT and knowledge.value is not None:
            entry = self._contract_entry(knowledge.value, final=final, probe=probe)
            return EntryProjection(
                query_id=query.query_id, presence=EntryPresence.PRESENT, entry=entry
            )
        presence = (
            EntryPresence.ABSENT
            if knowledge.kind is fdu.KnowledgeKind.ABSENT
            else EntryPresence.UNKNOWN
        )
        return EntryProjection(query_id=query.query_id, presence=presence, entry=None)

    def _probe_empty(
        self, index: fdu.OpenedIndex, paths: Collection[str], version: fdu.EngineVersion
    ) -> dict[str, bool | None]:
        """Whether each file-less directory in *paths* holds no leaf, at *version*.

        fdu's rollup counts files only, so a directory without one may still hold a
        symlink. Each directory's whole subtree is read in `Tree` pages, the probes
        bundled `NATIVE_MAX_PROJECTIONS` to a native read: a leaf answers `False`; a
        subtree that ends without one answers `True`, or `None` when fdu could not
        complete the listing of a directory in it, or the probe ran out of pages.
        """

        page_bound = fdu.Page(limit=EMPTY_PROBE_ROWS, max_work=NATIVE_MAX_PAGE_WORK)
        pending: dict[str, fdu.Projection] = {}
        for path in sorted(paths):
            native = native_inventory_path(path)
            if native is not None:
                pending[path] = fdu.Tree(path=native, page=page_bound, depth=fdu.Bound.ALL)
        answers: dict[str, bool | None] = dict.fromkeys(paths)
        incomplete: set[str] = set()
        pages: dict[str, int] = {}
        while pending:
            batch = list(pending.items())[:NATIVE_MAX_PROJECTIONS]
            self._count("empty_probe_reads")
            try:
                response = _translate(
                    index.read, *(projection for _path, projection in batch), expected=version
                )
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            for (path, _projection), result in zip(batch, response.results, strict=True):
                del pending[path]
                if not isinstance(result, fdu.TreeResult) or result.value.value is None:
                    continue
                page = result.value.value
                if any(row.kind is not fdu.EntryKind.DIR for row in page.rows):
                    answers[path] = False
                    continue
                if page.directory.children_complete is False or any(
                    row.children_complete is False for row in page.rows
                ):
                    incomplete.add(path)
                if page.next is None:
                    answers[path] = None if path in incomplete else True
                    continue
                pages[path] = pages.get(path, 1) + 1
                if pages[path] > EMPTY_PROBE_PAGES:
                    self._count("empty_probe_bounds")
                    continue
                pending[path] = fdu.Continue(continuation=page.next, page=page_bound)
        self._count("empty_probes", len(answers))
        return answers

    @staticmethod
    def _with_probed_empty(
        results: dict[str, ProjectionResult], answers: dict[str, bool | None]
    ) -> dict[str, ProjectionResult]:
        def settled(entry: InventoryEntry) -> InventoryEntry:
            if entry.type is not EntryType.DIRECTORY or entry.path not in answers:
                return entry
            return replace(entry, empty=answers[entry.path])

        updated: dict[str, ProjectionResult] = {}
        for query_id, projection in results.items():
            if isinstance(projection, EntryProjection) and projection.entry is not None:
                projection = replace(projection, entry=settled(projection.entry))
            elif isinstance(projection, DirectoryProjection):
                projection = replace(
                    projection, entries=tuple(settled(entry) for entry in projection.entries)
                )
            updated[query_id] = projection
        return updated

    def _continued_tree(
        self,
        index: fdu.OpenedIndex,
        answered: fdu.ProjectionResult,
        query: DirectoryQuery,
        *,
        version: fdu.EngineVersion,
    ) -> tuple[fdu.ProjectionResult, WorkCounters]:
        """A directory page larger than fdu's bound: *answered*, its first native page,
        continued at *version*. The first page shares its native call, so what it spent
        is taken as the rows it returned and its own directory, as fdu counts them; a
        tree's budget is soft (D6) either way."""

        if not isinstance(answered, fdu.TreeResult) or answered.value.value is None:
            return answered, WorkCounters()
        page = answered.value.value
        if page.next is None or len(page.rows) >= query.max_rows:
            return answered, WorkCounters()
        return self._paged(
            index,
            "tree",
            answered,
            query,
            version=version,
            spent=WorkCounters(rows_visited=len(page.rows) + 1),
        )

    def _paged(
        self,
        index: fdu.OpenedIndex,
        kind: str,
        answered: fdu.ProjectionResult,
        query: DirectoryQuery | CatalogQuery,
        *,
        version: fdu.EngineVersion,
        spent: WorkCounters,
    ) -> tuple[fdu.ProjectionResult, WorkCounters]:
        """*answered*, a first native page whose read spent *spent*, chained at *version*
        to a page as large as the query asks, with the work of the reads that chained it.

        The query's `max_work` is one budget across the chain. A catalog chain that runs
        out answers the typed limit; a tree chain stops with rows and a continuation,
        because fdu's tree budget is soft (D6).
        """

        rows: list[fdu.Entry] = []
        chained = WorkCounters()
        calls = 0
        result = answered
        first_tree: fdu.TreePage | None = None
        continuation: fdu.Continuation | None = None
        while True:
            used = spent.rows_visited + chained.rows_visited
            if isinstance(result, fdu.LimitResult):
                return fdu.LimitResult(
                    "limit",
                    projection=result.projection,
                    max_work=query.max_work,
                    rows_visited=min(query.max_work, used),
                ), chained
            if isinstance(result, fdu.RefusedResult):
                return result, chained
            if isinstance(result, fdu.TreeResult):
                if result.value.value is None:
                    return result, chained
                page = result.value.value
                first_tree = first_tree or page
                rows.extend(page.rows)
                continuation = page.next
            elif isinstance(result, fdu.FlatResult):
                rows.extend(result.value.rows)
                continuation = result.value.next
            else:
                raise InventoryContractError(f"fdu answered a {kind} page with {result.kind}")
            remaining = query.max_work - used
            if continuation is None or len(rows) >= query.max_rows:
                break
            if remaining <= 0:
                if kind == "flat":
                    return fdu.LimitResult(
                        "limit",
                        projection=fdu.LimitedProjection.FLAT,
                        max_work=query.max_work,
                        rows_visited=query.max_work,
                    ), chained
                break
            calls += 1
            projection = fdu.Continue(
                continuation=continuation,
                page=fdu.Page(
                    limit=min(query.max_rows - len(rows), NATIVE_MAX_PAGE_ROWS),
                    max_work=min(remaining, NATIVE_MAX_PAGE_WORK),
                ),
            )
            try:
                response = _translate(index.read, projection, expected=version)
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            chained = _sum_work(chained, _work(response.work))
            result = response.results[0]
        self._count("page_chains")
        self._count("page_chain_reads", calls)
        if first_tree is not None:
            return fdu.TreeResult(
                "tree",
                fdu.Knowledge(
                    fdu.KnowledgeKind.PRESENT,
                    fdu.TreePage(
                        directory=first_tree.directory,
                        rows=tuple(rows),
                        next=continuation,
                        complete=first_tree.complete,
                    ),
                ),
            ), chained
        return fdu.FlatResult("flat", fdu.FlatPage(rows=tuple(rows), next=continuation)), chained

    def _directory_projection(
        self,
        query: DirectoryQuery,
        result: fdu.ProjectionResult | None,
        *,
        final: bool,
        probe: set[str],
    ) -> ProjectionResult:
        if query.after is not None:
            self._ledger_consume(query.after)
        if result is None:
            return DirectoryProjection(query_id=query.query_id, entries=())
        if isinstance(result, fdu.LimitResult):
            if query.after is not None:
                # fdu restores an underfunded continuation; keep the ledger entry too.
                self._ledger_put(query.after, self._directory_identity(query), 0)
            return QueryLimitProjection(
                query_id=query.query_id,
                query_kind=QueryKind.DIRECTORY,
                max_work=query.max_work,
                rows_visited=min(result.rows_visited, query.max_work),
            )
        if isinstance(result, fdu.RefusedResult):
            if result.reason is fdu.RefusalReason.NOT_A_DIRECTORY:
                return DirectoryProjection(query_id=query.query_id, entries=())
            raise VersionUnavailableError(f"fdu refused the directory page: {result.reason.value}")
        if not isinstance(result, fdu.TreeResult):
            raise InventoryContractError("fdu answered a tree with another projection")
        knowledge = result.value
        if knowledge.value is None:
            return DirectoryProjection(query_id=query.query_id, entries=())
        page = knowledge.value
        continuation = page.next
        entries = tuple(self._contract_entry(row, final=final, probe=probe) for row in page.rows)
        next_page: str | None = None
        if continuation is not None and entries:
            next_page = self._token("tree", continuation)
            self._ledger_put(next_page, self._directory_identity(query), 0)
        return DirectoryProjection(query_id=query.query_id, entries=entries, next_page=next_page)

    def _catalog_read(
        self,
        index: fdu.OpenedIndex,
        query: CatalogQuery,
        *,
        version: fdu.EngineVersion,
        first_page: tuple[fdu.ProjectionResult, WorkCounters] | None,
    ) -> tuple[ProjectionResult, WorkCounters]:
        """One catalog page at *version*, with its capped count on a first page, and the
        work of the native reads it made beyond *first_page*, its first native page and
        that call's work, when the read's first call carried it.

        A first page that ends the catalog counts its own rows, as the Python provider
        does; one that does not reads fdu's `Aggregate` for the count. Both visit the same
        entries from the start, so the catalog is charged as one pass, the larger of the
        two, and each is bounded by `max_work` alone: the typed limit falls where one pass
        runs out, as it does for the Python provider, not at the sum of the two.
        """

        own = WorkCounters()
        if first_page is None:
            try:
                response = _translate(index.read, self._catalog_first(query), expected=version)
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            own = _work(response.work)
            first_page = (response.results[0], own)
        answered, flat = first_page
        if isinstance(answered, fdu.LimitResult):
            return self._catalog_limit(query, answered.rows_visited), own
        if isinstance(answered, fdu.RefusedResult):
            raise VersionUnavailableError(f"fdu refused the catalog page: {answered.reason.value}")
        if not isinstance(answered, fdu.FlatResult):
            raise InventoryContractError("fdu answered a catalog with another projection")
        page = answered
        if page.value.next is not None and len(page.value.rows) < query.max_rows:
            chained_result, chained = self._paged(
                index, "flat", page, query, version=version, spent=flat
            )
            own = _sum_work(own, chained)
            flat = _sum_work(flat, chained)
            if isinstance(chained_result, fdu.LimitResult):
                return self._catalog_limit(query, chained_result.rows_visited), own
            if not isinstance(chained_result, fdu.FlatResult):
                raise InventoryContractError("fdu answered a catalog page with another projection")
            page = chained_result
        aggregate: fdu.AggregateResult | None = None
        if query.after is None and page.value.next is not None:
            try:
                response = _translate(
                    index.read,
                    fdu.Aggregate(
                        selection=self._catalog_selection(query),
                        count_cap=query.count_cap,
                        max_work=min(query.max_work, NATIVE_MAX_PAGE_WORK),
                    ),
                    expected=version,
                )
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            counted = _work(response.work)
            result = response.results[0]
            if isinstance(result, fdu.LimitResult):
                return self._catalog_limit(query, result.rows_visited), _sum_work(own, counted)
            if not isinstance(result, fdu.AggregateResult):
                raise InventoryContractError("fdu answered a catalog count with another projection")
            aggregate = result
            # One pass: the count's work beyond the pages' replaces neither, the larger
            # stands for both.
            own = _sum_work(
                own,
                replace(
                    counted,
                    rows_visited=max(0, counted.rows_visited - flat.rows_visited),
                ),
            )
        return self._catalog_projection(query, page, aggregate), own

    def _catalog_limit(self, query: CatalogQuery, rows_visited: int) -> QueryLimitProjection:
        return QueryLimitProjection(
            query_id=query.query_id,
            query_kind=QueryKind.CATALOG,
            max_work=query.max_work,
            rows_visited=min(rows_visited, query.max_work),
        )

    def _catalog_projection(
        self,
        query: CatalogQuery,
        page: fdu.FlatResult,
        aggregate: fdu.AggregateResult | None,
    ) -> ProjectionResult:
        emitted_before = 0
        carried: CountResult | None = None
        if query.after is not None:
            ledger = self._ledger_take(query.after, self._catalog_identity(query))
            emitted_before = ledger.emitted
            carried = ledger.count
            self._ledger_consume(query.after)
        records: list[CatalogRecord] = []
        for row in page.value.rows:
            classification = row.classification
            records.append(
                CatalogRecord(
                    path=_canonical_portable(row.portable_path),
                    logical_extension=(
                        classification.logical_extension
                        if classification is not None
                        and classification.logical_extension is not None
                        else ""
                    ),
                    size=row.attrs.size,
                    mtime_ns=row.attrs.mtime_ns,
                )
            )
        continuation = page.value.next
        emitted = emitted_before + len(records)
        if aggregate is not None:
            native_count = aggregate.value
            first_count = CountResult(
                CountKind.EXACT if native_count.kind is fdu.CountKind.EXACT else CountKind.AT_LEAST,
                native_count.value,
            )
        elif carried is not None:
            first_count = carried
        elif continuation is None:
            # A first page that ends the catalog holds every match, so it counts them; past
            # the cap it reports what it returned, the Python provider's lower bound.
            first_count = CountResult(
                CountKind.EXACT if emitted <= query.count_cap else CountKind.AT_LEAST, emitted
            )
        else:  # pragma: no cover - a page with a continuation reads a count or carries one
            raise VersionUnavailableError("the catalog continuation lost its count")
        if first_count.kind is CountKind.EXACT:
            total = first_count
        else:
            total = CountResult(CountKind.AT_LEAST, max(first_count.value, emitted))
        next_page: str | None = None
        if continuation is not None and records:
            next_page = self._token("flat", continuation)
            self._ledger_put(next_page, self._catalog_identity(query), emitted, first_count)
        return CatalogProjection(
            query_id=query.query_id,
            records=tuple(records),
            total_matches=total,
            next_page=next_page,
        )

    # Composed kinds --------------------------------------------------------------------

    def _materialize(
        self,
        index: fdu.OpenedIndex,
        version: fdu.EngineVersion,
        *,
        final: bool,
        root_entry: fdu.Entry | None,
        total_entries: int,
        max_paths: int,
        state: IndexState,
        diagnostics: ProviderDiagnostics,
    ) -> WorkCounters:
        """Make the projector's image the one of exactly *version*, or raise
        `_VersionMovedError`, and return the native work that took, which the read is
        charged. Called with `_projector_lock` held.

        The invariant, which `_HeldImage` names: each of the projector's entries is
        fdu's retained entry at some version from `since` to `sequence`, converted by
        `_contract_entry` and `_image_entry`, so with the two equal the image is that
        version's. Three steps keep it and nothing else writes the image. The image
        exactly at *version* is used as it is. An older one, or one built across several
        versions, is patched to *version* from fdu's journal (`_patch_image`), which
        reads again at *version* every path changed after `since`, at most *max_paths*
        of them, or changes nothing; and fdu's own counts at *version* are the check
        that the patch kept the image whole. Otherwise the held image is released, so
        at most one is in memory, and one is built (`_build_image`); built while fdu
        moved, it is kept for the patch of the next attempt and this one starts over.
        An image never moves backward: one already past *version* means fdu has moved
        on from this read's version, and the read starts over, or, pinned, is refused.
        """

        held = self._image
        work = WorkCounters()
        if held is not None:
            if held.exact and held.sequence == version.sequence:
                self._count("image_reuses")
                self._projector.restate(state=state, diagnostics=diagnostics)
                return held.charge()
            if held.sequence > version.sequence:
                raise _VersionMovedError()
            reason, work = self._patch_image(
                index, held, version, final=final, root_entry=root_entry, max_paths=max_paths
            )
            if reason is None and not self._counts_agree(total_entries, root_entry):
                # An image that kept an entry fdu dropped, or missed one, is built again
                # rather than served.
                reason = "count_mismatch"
                LOG.warning("a patched fdu image disagreed with fdu's counts; building it again")
            if reason is None:
                self._projector.restate(state=state, diagnostics=diagnostics)
                return held.charge(work)
            self._count(f"image_rebuild_{reason}")
            work = held.charge(work)
            self._image = None
            self._projector.release()
            del held
        image, built, build_work = self._build_image(
            index, version, final=final, root_entry=root_entry
        )
        self._count("images")
        self._count("image_rows", len(image.entries))
        self._projector.load(image, state=state, diagnostics=diagnostics)
        del image  # The projector holds the entries now, and nothing else does.
        built.uncharged = _sum_work(work, build_work)
        piecewise = final and root_entry is not None
        if piecewise and built.exact and not self._counts_agree(total_entries, root_entry):
            # A build read in pieces that disagrees with fdu's counts at the version it
            # was read at is a fault in the pieces, not in fdu: the pinned whole read
            # is the definition of fdu's image at a version, so it answers instead.
            self._count("image_rebuild_build_count_mismatch")
            LOG.warning("an fdu image read in pieces disagreed with fdu's counts; reading it whole")
            self._projector.release()
            rows, flat_work = self._flat_rows(index, version, root_entry=root_entry)
            image, built = self._image_of(
                rows, since=version.sequence, sequence=version.sequence, final=final
            )
            del rows
            self._projector.load(image, state=state, diagnostics=diagnostics)
            del image
            built.uncharged = _sum_work(_sum_work(work, build_work), flat_work)
        self._image = built
        if not built.exact:
            # fdu moved while the image was read. It is kept, and the next attempt's
            # patch makes it that attempt's version.
            self._count("images_across_versions")
            raise _VersionMovedError()
        return built.charge()

    def _counts_agree(self, total_entries: int, root_entry: fdu.Entry | None) -> bool:
        """Whether the projector's image counts what fdu counts at the read's version:
        its retained entries (`Diagnostics.entries`), and the root rollup's files and
        directories, the root among the directories as `_read_once` counts them."""

        if root_entry is None or root_entry.rollup is None:
            return False
        return self._projector.counts() == (
            total_entries,
            root_entry.rollup.all.files,
            self._directories_indexed,
        )

    def _patch_image(
        self,
        index: fdu.OpenedIndex,
        held: _HeldImage,
        version: fdu.EngineVersion,
        *,
        final: bool,
        root_entry: fdu.Entry | None,
        max_paths: int,
    ) -> tuple[str | None, WorkCounters]:
        """Make the held image, read at versions from `held.since` on, exactly
        *version*'s, and return the native work that took.

        The reason is `None` when the image is now *version*'s, or why it cannot be
        patched and must be built again, in which case nothing was changed; raises
        `_VersionMovedError` when fdu has moved past *version*, again with nothing
        changed.

        fdu's journal holds every commit after `held.since`, each with its exact
        changes (`Commit.changes`: one for every entry inserted, updated, removed, or
        moved across the ignore partition, a removed subtree entry by entry) and its
        state transitions. A poll whose terminal version is *version* therefore names
        every path whose entry differs between any two versions the image was read at
        or *version*, and the directories above them are the only others whose totals
        or `empty` can. An entry the journal does not name is the same at every one of
        those versions. Each named path is read at *version* itself (`Lookup` with
        `expected=`), so what is stored is that version's entry and never a value
        carried from a change record: a path changed twice is read once, as it ended.
        A patch reads at most `PATCH_MAX_PATHS` paths and at most *max_paths*, the
        smallest `max_work` among the queries it answers, so the work it is charged
        stays within what they allow, as a build's does.
        """

        work = WorkCounters()
        if not (held.final and final):
            # Before discovery ends an image carries no aggregates, and it moves at
            # every batch discovered.
            return "discovering", work
        if root_entry is None:
            return "no_root", work
        limit = min(PATCH_MAX_PATHS, max_paths)
        paths: set[str] = set()
        commits = 0
        after = replace(version, sequence=held.since)
        while after.sequence < version.sequence:
            try:
                poll = _translate(index.changes, after, timeout=0)
            except VersionUnavailableError:
                return "cursor_unknown", work
            work = _sum_work(work, _work(poll.work))
            if poll.outcome.kind is not fdu.ChangeOutcomeKind.CHANGES:
                # A reset: the journal no longer reaches back to the held image.
                return "journal_reset", work
            if poll.version.sequence != version.sequence or poll.cursor.sequence <= after.sequence:
                # fdu is past this read's version, which it no longer holds to be read at.
                raise _VersionMovedError()
            for commit in poll.outcome.commits:
                natives = [change.path for change in commit.changes]
                natives += [
                    transition.path for transition in commit.state if transition.path is not None
                ]
                for native in natives:
                    canonical = self._canonical(native)
                    if canonical is None:
                        return "unrepresentable_path", work
                    if canonical not in paths:
                        paths.add(canonical)
                        paths.update(_ancestors(canonical))
                if len(paths) > limit:
                    return "too_many_paths", work
            commits += len(poll.outcome.commits)
            # One poll has so far delivered every commit up to fdu's version; a poll
            # that stops short is followed from its cursor.
            after = poll.cursor
        # The root was read at *version* by the read's own first call.
        paths.discard("")
        ordered = sorted(paths)
        lookups: list[fdu.Projection] = []
        for canonical in ordered:
            native_path = native_inventory_path(canonical)
            if native_path is None:
                return "unrepresentable_path", work
            lookups.append(fdu.Lookup(native_path))
        found: list[fdu.Entry | None] = []
        for offset in range(0, len(lookups), NATIVE_MAX_PROJECTIONS):
            # Close waits for at most one read of `NATIVE_MAX_PROJECTIONS` lookups.
            self._ensure_open()
            try:
                response = _translate(
                    index.read,
                    *lookups[offset : offset + NATIVE_MAX_PROJECTIONS],
                    expected=version,
                )
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            work = _sum_work(work, _work(response.work))
            for result in response.results:
                if not isinstance(result, fdu.LookupResult):
                    return "lookup_refused", work
                knowledge = result.value
                if knowledge.kind is fdu.KnowledgeKind.PRESENT and knowledge.value is not None:
                    found.append(knowledge.value)
                elif knowledge.kind is fdu.KnowledgeKind.ABSENT:
                    found.append(None)
                else:
                    # Unknown is neither retained nor known gone; only a whole read
                    # says which entries fdu holds there.
                    return "lookup_unknown", work
        present: list[fdu.Entry] = [root_entry]
        removals: list[str] = []
        for canonical, entry in zip(ordered, found, strict=True):
            if entry is None:
                removals.append(canonical)
            elif _canonical_portable(entry.portable_path) != canonical:
                # The journal and the entry spell this path differently, so the image
                # cannot be keyed by what the journal names.
                return "path_spelling", work
            else:
                present.append(entry)
        converted = [self._contract_entry(entry, final=True) for entry in present]
        # Everything that can refuse or raise has happened: from here the held facts
        # and the projector's entries move together, in memory, to *version*.
        for canonical in removals:
            held.note(canonical, symlink=False, incomplete=False)
        for entry, contract in zip(present, converted, strict=True):
            held.note(
                contract.path,
                symlink=contract.type is EntryType.SYMLINK,
                incomplete=contract.type is EntryType.DIRECTORY
                and entry.children_complete is False,
            )
        self._projector.patch(
            sequence=version.sequence,
            upserts=[self._image_entry(contract, held) for contract in converted],
            removals=removals,
        )
        held.since = held.sequence = version.sequence
        self._count("image_patches")
        self._count("image_patch_commits", commits)
        self._count("image_patch_paths", len(present) + len(removals))
        return None, work

    @staticmethod
    def _image_entry(entry: InventoryEntry, held: _HeldImage) -> InventoryEntry:
        """*entry* as an image holds it: a file-less directory's `empty` decided from
        the whole image, which holds every entry and so needs no probe."""

        if entry.type is not EntryType.DIRECTORY or entry.total_files:
            return entry
        empty = held.empty(entry.path)
        return entry if entry.empty is empty else replace(entry, empty=empty)

    def _build_image(
        self,
        index: fdu.OpenedIndex,
        version: fdu.EngineVersion,
        *,
        final: bool,
        root_entry: fdu.Entry | None,
    ) -> tuple[ProjectorImage, _HeldImage, WorkCounters]:
        """Every retained entry, and the native work reading them took.

        Once discovery has ended, a subtree at a time, each native read at whatever
        version fdu holds then: an image of the versions from *version* to the last
        read's, which `_patch_image` makes one version's. No read is pinned, so a build
        needs no version to outlive it, which under churn none does. A directory's
        rollup says how many entries are below it: one that fits a native page is read
        whole (`Tree` to any depth), and a larger one is listed one level, alone in its
        native read, and its directories planned the same way. Subtrees are packed to
        about a page of rows a read, `NATIVE_MAX_PROJECTIONS` at most, and each read
        checks for `close()` first, so close waits for at most one page. A directory
        that is gone or no longer one when its read comes changed after *version*, so
        the journal names it and the patch reads it; the same holds for anything that
        changes under a piece already read.

        Before discovery ends an image has no aggregates to patch, and fdu moves at
        every batch it discovers, so it is read in `Flat` pages pinned to *version*
        (`_flat_rows`), as one would be read whole, and a moved version ends it at its
        next page.
        """

        if not final or root_entry is None:
            rows, work = self._flat_rows(index, version, root_entry=root_entry)
            image, held = self._image_of(
                rows, since=version.sequence, sequence=version.sequence, final=final
            )
            return image, held, work
        page = fdu.Page(limit=NATIVE_MAX_PAGE_ROWS, max_work=NATIVE_MAX_PAGE_WORK)
        held = _HeldImage(since=version.sequence, sequence=version.sequence, final=True)
        entries: dict[str, InventoryEntry] = {}
        work = WorkCounters()
        # Directories to list one level, and (directory, rows expected) to read whole.
        listings: deque[Path] = deque()
        subtrees: deque[tuple[Path, int]] = deque()

        def plan(directory: fdu.Entry) -> None:
            rollup = directory.rollup
            below = None if rollup is None else rollup.all.files + rollup.all.dirs
            if below is None or below > NATIVE_MAX_PAGE_ROWS:
                listings.append(directory.path)
            else:
                subtrees.append((directory.path, max(below, 1)))

        self._collect(entries, held, (root_entry,))
        plan(root_entry)
        while listings or subtrees:
            self._ensure_open()
            batch: list[tuple[Path, bool]] = []
            if listings:
                batch.append((listings.popleft(), False))
            else:
                expected_rows = 0
                while (
                    subtrees
                    and len(batch) < NATIVE_MAX_PROJECTIONS
                    and (not batch or expected_rows + subtrees[0][1] <= NATIVE_MAX_PAGE_ROWS)
                ):
                    path, below = subtrees.popleft()
                    batch.append((path, True))
                    expected_rows += below
            response = _translate(
                index.read,
                *(
                    fdu.Tree(path=path, page=page, depth=fdu.Bound.ALL if whole else 1)
                    for path, whole in batch
                ),
            )
            self._remember(response.version)
            self._count("image_reads")
            work = _sum_work(work, _work(response.work))
            held.sequence = max(held.sequence, response.version.sequence)
            for (path, whole), result in zip(batch, response.results, strict=True):
                if isinstance(result, fdu.RefusedResult) and (
                    result.reason is fdu.RefusalReason.NOT_A_DIRECTORY
                ):
                    continue  # No longer a directory: changed after *version*.
                if not isinstance(result, fdu.TreeResult):
                    raise InventoryContractError(
                        "fdu answered an image piece with another projection"
                    )
                tree = result.value.value
                if tree is None:
                    continue  # Gone: changed after *version*.
                found = tree.rows
                if tree.next is not None:
                    if whole:
                        # More below it than its rollup counts, which leaves out symlinks.
                        listings.append(path)
                        continue
                    found, read_at, listed = self._wide_listing(index, path, page)
                    work = _sum_work(work, listed)
                    held.sequence = max(held.sequence, read_at)
                self._collect(entries, held, found)
                if not whole:
                    for row in found:
                        if row.kind is fdu.EntryKind.DIR:
                            plan(row)
        return self._finish(entries, held), held, work

    def _wide_listing(
        self, index: fdu.OpenedIndex, path: Path, page: fdu.Page
    ) -> tuple[list[fdu.Entry], int, WorkCounters]:
        """The children of a directory with more than a native page of them, the version
        they were read at, and the native work that took: the one piece of an image
        whose pages need one version, tried `WIDE_LISTING_ATTEMPTS` times before the
        read starts over."""

        work = WorkCounters()
        for _attempt in range(WIDE_LISTING_ATTEMPTS):
            self._ensure_open()
            self._count("image_wide_listings")
            response = _translate(index.read, fdu.Tree(path=path, page=page, depth=1))
            work = _sum_work(work, _work(response.work))
            rows: list[fdu.Entry] = []
            result = response.results[0]
            while True:
                if not isinstance(result, fdu.TreeResult) or result.value.value is None:
                    if not rows:
                        # Gone, or no longer a directory, since it was planned.
                        return [], response.version.sequence, work
                    break  # Its continuation went with its version.
                tree = result.value.value
                rows.extend(tree.rows)
                if tree.next is None:
                    return rows, response.version.sequence, work
                self._ensure_open()
                try:
                    following = _translate(
                        index.read,
                        fdu.Continue(continuation=tree.next, page=page),
                        expected=response.version,
                    )
                except VersionUnavailableError:
                    break
                work = _sum_work(work, _work(following.work))
                result = following.results[0]
        raise _VersionMovedError()

    def _flat_rows(
        self, index: fdu.OpenedIndex, version: fdu.EngineVersion, *, root_entry: fdu.Entry | None
    ) -> tuple[list[fdu.Entry], WorkCounters]:
        """Every retained entry at exactly *version*, or `_VersionMovedError`, and the
        native work reading them took: `Flat` pages, each pinned to *version*, which
        needs fdu to hold one version for as long as the pages take. A handle that
        starts closing ends the read at its next page."""

        page = fdu.Page(limit=NATIVE_MAX_PAGE_ROWS, max_work=NATIVE_MAX_PAGE_WORK)
        projection: fdu.Projection = fdu.Flat(shape=fdu.RowShape.FULL, page=page)
        rows: list[fdu.Entry] = [] if root_entry is None else [root_entry]
        work = WorkCounters()
        while True:
            self._ensure_open()
            self._count("image_pages")
            try:
                response = _translate(index.read, projection, expected=version)
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            work = _sum_work(work, _work(response.work))
            result = response.results[0]
            if isinstance(result, fdu.LimitResult):
                raise InventoryContractError("fdu refused an image page within its own bound")
            if isinstance(result, fdu.RefusedResult):
                raise _VersionMovedError()
            if not isinstance(result, fdu.FlatResult):
                raise InventoryContractError("fdu answered the image page with another projection")
            rows.extend(result.value.rows)
            if result.value.next is None:
                return rows, work
            projection = fdu.Continue(continuation=result.value.next, page=page)

    def _collect(
        self, entries: dict[str, InventoryEntry], held: _HeldImage, rows: Iterable[fdu.Entry]
    ) -> None:
        """Add *rows* to an image being made, converted as they arrive so that no native
        row outlives its read, with the facts `_HeldImage` keeps of each."""

        for row in rows:
            entry = self._contract_entry(row, final=held.final)
            entries[entry.path] = entry
            if held.final:
                held.note(
                    entry.path,
                    symlink=entry.type is EntryType.SYMLINK,
                    incomplete=entry.type is EntryType.DIRECTORY and row.children_complete is False,
                )

    def _finish(self, entries: dict[str, InventoryEntry], held: _HeldImage) -> ProjectorImage:
        """The image of *entries*, at `held.sequence`: every file-less directory's
        `empty` decided by `_HeldImage.empty`, as a patch decides it."""

        files = directories = 0
        for path, entry in entries.items():
            if entry.type is EntryType.FILE:
                files += 1
            elif entry.type is EntryType.DIRECTORY:
                directories += 1
                if held.final:
                    entries[path] = self._image_entry(entry, held)
        return ProjectorImage(
            sequence=held.sequence,
            entries=list(entries.values()),
            files=files,
            directories=directories,
        )

    def _image_of(
        self, rows: Sequence[fdu.Entry], *, since: int, sequence: int, final: bool
    ) -> tuple[ProjectorImage, _HeldImage]:
        """*rows*, every retained entry, as an image and what is held of it."""

        held = _HeldImage(since=since, sequence=sequence, final=final)
        entries: dict[str, InventoryEntry] = {}
        for offset in range(0, len(rows), NATIVE_MAX_PAGE_ROWS):
            self._ensure_open()
            self._collect(entries, held, rows[offset : offset + NATIVE_MAX_PAGE_ROWS])
        return self._finish(entries, held), held

    def _compose(
        self,
        index: fdu.OpenedIndex,
        queries: Sequence[ComposedQuery | CatalogQuery],
        *,
        version: fdu.EngineVersion,
        total_entries: int,
        final: bool,
        root_entry: fdu.Entry | None,
        state: IndexState,
        diagnostics: ProviderDiagnostics,
    ) -> tuple[dict[str, ProjectionResult], WorkCounters]:
        """*queries* projected from the image of *version*, and the work charged: each
        query's projection, as the Python provider charges it, and once for the read the
        native work of bringing the image to *version* (`_materialize`)."""

        results: dict[str, ProjectionResult] = {}
        work = WorkCounters()
        pending: list[ComposedQuery | CatalogQuery] = []
        for query in queries:
            # A composed read visits every retained entry, so a bound below that count is
            # the typed limit before any image is read, charged at the bound. This is
            # also what bounds the image: `max_work` is at most `MAX_ASSEMBLED_ROWS`.
            if total_entries > query.max_work:
                results[query.query_id] = QueryLimitProjection(
                    query_id=query.query_id,
                    query_kind=query.kind,
                    max_work=query.max_work,
                    rows_visited=query.max_work,
                )
                work = _sum_work(work, WorkCounters(rows_visited=query.max_work))
                continue
            pending.append(query)
        if not pending:
            return results, work
        with self._projector_lock:
            image_work = self._materialize(
                index,
                version,
                final=final,
                root_entry=root_entry,
                total_entries=total_entries,
                max_paths=min(query.max_work for query in pending),
                state=state,
                diagnostics=diagnostics,
            )
            work = _sum_work(work, image_work)
            for query in pending:
                projection, spent = self._projector.project(query)
                results[query.query_id] = projection
                work = _sum_work(work, spent)
                if isinstance(query, CatalogQuery):
                    self._count("fallback_catalog")
                else:
                    self._count(f"composed_{query.kind.value}")
        return results, work

    def _diagnostics(self, state: fdu.OpenedState | None) -> ProviderDiagnostics:
        watch_mode, watch_state, watch_reason = self._watch_facts(state)
        with self._work_lock:
            read_requests = self._read_requests + 1
            work = self._cumulative_work
            metrics = self._cumulative_metrics
        return ProviderDiagnostics(
            provider=PROVIDER_ID,
            contract=_CONTRACT_ID,
            files_indexed=0 if state is None else state.progress.files_retained,
            directories_indexed=self._directories_indexed,
            watch_mode=watch_mode,
            watch_state=watch_state,
            watch_reason=watch_reason,
            read_requests=read_requests,
            cumulative_work=work,
            cumulative_metrics=metrics,
        )

    # Changes -------------------------------------------------------------------------

    def changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch, None]:
        return self._changes(after=after)

    async def _changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch, None]:
        with self._lifecycle_lock:
            if self._closing or self._closed:
                raise InventoryClosedError("the fdu inventory handle is closed")
            if self._changes_active:
                raise ChangeStreamBusyError("one fdu handle permits one active change iterator")
            self._changes_active = True
        try:
            if after is not None and after.session != self._session:
                raise VersionUnavailableError("the change cursor belongs to another session")
            await self._opened.wait()
            with self._lifecycle_lock:
                if self._closing or self._closed:
                    return
            index = self._require_index()
            if after is None:
                initial = await asyncio.to_thread(_translate, index.state)
                self._remember(initial.version)
                cursor = initial.version
            else:
                with self._version_lock:
                    identity = cast("fdu.EngineVersion", self._native_identity)
                cursor = replace(identity, sequence=after.sequence)
            loop = asyncio.get_running_loop()
            while True:
                with self._lifecycle_lock:
                    if self._closing or self._closed:
                        return
                future = loop.run_in_executor(
                    self._poll_executor,
                    partial(_translate, index.changes, cursor, timeout=CHANGE_POLL_S),
                )
                try:
                    poll = await asyncio.shield(future)
                except asyncio.CancelledError:
                    # Iterator-only cancellation joins the in-flight poll, never the handle.
                    with contextlib.suppress(InventoryContractError):
                        await future
                    raise
                except InventoryClosedError:
                    return
                except VersionUnavailableError:
                    # A foreign or future cursor: the consumer rereads from a reset.
                    reset, cursor = await asyncio.to_thread(self._reset_batch, index)
                    yield reset
                    continue
                self._remember(poll.version)
                before, cursor = cursor, poll.cursor
                if poll.outcome.kind is fdu.ChangeOutcomeKind.IDLE:
                    continue
                batch, cursor = await asyncio.to_thread(self._batch, index, poll, before)
                if batch is None:
                    continue
                yield batch
        finally:
            with self._lifecycle_lock:
                self._changes_active = False

    def _current_with_issues(
        self, index: fdu.OpenedIndex
    ) -> tuple[fdu.ReadResponse, fdu.ReadDiagnostics | None]:
        for _attempt in range(ISSUE_READ_ATTEMPTS):
            response = _translate(index.state)
            self._remember(response.version)
            if not (response.state.issues.retained or response.state.issues.omitted):
                return response, None
            try:
                follow = _translate(index.read, fdu.Diagnostics(), expected=response.version)
            except VersionUnavailableError:
                continue
            result = follow.results[0]
            if isinstance(result, fdu.DiagnosticsResult):
                return response, result.value
        raise VersionUnavailableError("fdu's issues could not be read at one version")

    def _reset_batch(self, index: fdu.OpenedIndex) -> tuple[ChangeBatch, fdu.EngineVersion]:
        current, diagnostics = self._current_with_issues(index)
        translated = self._to_version(current.version)
        return ChangeBatch(
            cursor=translated.cursor,
            version=translated,
            state=self._state(current.state, diagnostics),
            reset=True,
        ), current.version

    def _batch(
        self, index: fdu.OpenedIndex, poll: fdu.ChangePoll, before: fdu.EngineVersion
    ) -> tuple[ChangeBatch | None, fdu.EngineVersion]:
        for _attempt in range(ISSUE_READ_ATTEMPTS):
            if not (poll.state.issues.retained or poll.state.issues.omitted):
                return self._batch_at(poll, None)
            try:
                follow = _translate(index.read, fdu.Diagnostics(), expected=poll.version)
            except VersionUnavailableError:
                # The poll's issues went with its version, and a batch without them
                # would report an issue-free state. The journal still holds the
                # commits after `before`, so the poll is taken again at the version
                # that moved on, its batch the union of both. A journal that dropped
                # them answers fdu's reset, and a cursor fdu no longer knows, ours.
                try:
                    poll = _translate(index.changes, before, timeout=0)
                except VersionUnavailableError:
                    break
                self._remember(poll.version)
                continue
            first = follow.results[0]
            return self._batch_at(
                poll, first.value if isinstance(first, fdu.DiagnosticsResult) else None
            )
        return self._reset_batch(index)

    def _batch_at(
        self, poll: fdu.ChangePoll, diagnostics: fdu.ReadDiagnostics | None
    ) -> tuple[ChangeBatch | None, fdu.EngineVersion]:
        version = self._to_version(poll.version)
        state = self._state(poll.state, diagnostics)
        work = _work(poll.work)
        if poll.outcome.kind is fdu.ChangeOutcomeKind.RESET:
            return ChangeBatch(
                cursor=version.cursor, version=version, state=state, reset=True, work=work
            ), poll.cursor
        impact = poll.outcome.impact
        if impact is None:
            raise InventoryContractError("fdu change outcome omitted its impact")
        paths: list[str] = []
        seen: set[str] = set()
        # A state-only commit (a refresh entering reconciliation) still names the paths
        # it concerns, though nothing about them changed; only commits with a data
        # domain contribute dirty paths, or the host rereads before the change lands.
        for commit in poll.outcome.commits:
            if not _DATA_DOMAINS.intersection(commit.impact.domains):
                continue
            for native in commit.impact.dirty_paths:
                canonical = self._canonical(native)
                if canonical is not None and canonical not in seen:
                    seen.add(canonical)
                    paths.append(canonical)
        removed_files: set[str] = set()
        non_file: list[str] = []
        for commit in poll.outcome.commits:
            for change in commit.changes:
                canonical = self._canonical(change.path)
                if canonical is None:
                    continue
                if (
                    change.kind is fdu.EffectiveChangeKind.REMOVED
                    and change.entry_kind is fdu.EntryKind.FILE
                ):
                    removed_files.add(canonical)
                elif (
                    change.kind is fdu.EffectiveChangeKind.INSERTED
                    and change.entry_kind in {fdu.EntryKind.DIR, fdu.EntryKind.SYMLINK}
                    and canonical in removed_files
                    and canonical not in non_file
                ):
                    non_file.append(canonical)
        all_dirty = impact.all_dirty or len(paths) > MAX_CHANGE_PATHS
        dirty_queries: set[QueryKind] = set()
        if _DATA_DOMAINS.intersection(impact.domains):
            dirty_queries.update(_ALL_DATA_QUERIES)
        if fdu.ImpactDomain.STATE in impact.domains:
            dirty_queries.add(QueryKind.DIAGNOSTICS)
        if not dirty_queries and not paths and not all_dirty:
            dirty_queries.add(QueryKind.DIAGNOSTICS)
        return ChangeBatch(
            cursor=version.cursor,
            version=version,
            state=state,
            dirty_paths=() if all_dirty else tuple(paths),
            non_file_paths=() if all_dirty else tuple(path for path in non_file if path in seen),
            dirty_queries=frozenset(dirty_queries),
            all_dirty=all_dirty,
            work=work,
        ), poll.cursor

    # Commands ------------------------------------------------------------------------

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        self._ensure_open()
        await self._opened.wait()
        index = self._require_index()
        natives: list[str] = []
        unrepresentable: list[str] = []
        for path in request.paths:
            native = native_inventory_path(path)
            if native is None:
                unrepresentable.append(path)
            else:
                natives.append(native)
        try:
            receipt = await asyncio.to_thread(_translate, index.refresh, natives)
        except InventoryContractError as error:
            if not isinstance(error.__cause__, fdu.OpenedIndexStoppedError):
                raise
            state = await asyncio.to_thread(_translate, index.state)
            self._remember(state.version)
            return RefreshReceipt(
                version=self._to_version(state.version),
                accepted_paths=(),
                rejected_paths=request.paths,
            )
        self._remember(receipt.version)
        accepted = {self._canonical(path) for path in receipt.accepted}
        rejected = {self._canonical(item.path) for item in receipt.rejected}
        rejected.update(unrepresentable)
        return RefreshReceipt(
            version=self._to_version(receipt.version),
            accepted_paths=tuple(path for path in request.paths if path in accepted),
            rejected_paths=tuple(
                path for path in request.paths if path in rejected and path not in accepted
            ),
        )

    async def prioritize(self, request: PriorityRequest) -> None:
        self._ensure_open()
        if self._index is None:
            return  # A hint, and nothing is discovering yet.
        index = self._require_index()
        natives = [
            native for native in map(native_inventory_path, request.paths) if native is not None
        ]
        for offset in range(0, len(natives), NATIVE_MAX_PRIORITY_PATHS):
            chunk = natives[offset : offset + NATIVE_MAX_PRIORITY_PATHS]
            try:
                await asyncio.to_thread(_translate, index.prioritize, chunk)
            except InventoryContractError as error:
                if isinstance(error.__cause__, fdu.OpenedIndexStoppedError):
                    return  # Priority hints are inert after a resource stop.
                raise

    async def close(self) -> None:
        task = self._close_task
        if task is None:
            with self._lifecycle_lock:
                self._closing = True
            task = asyncio.create_task(self._close_owned(), name="metabrowser-fdu-close")
            self._close_task = task
        await asyncio.shield(task)

    async def _close_owned(self) -> None:
        loop = asyncio.get_running_loop()
        open_task = self._open_task
        if open_task is not None and not open_task.done():
            open_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await open_task
        self._opened.set()
        # New reads are refused once closing is set, and a queued or retrying one ends at
        # its next attempt; join the ones already running so none touches the native
        # handle after it closes.
        for executor in (self._read_executor, self._chain_executor, self._compose_executor):
            await asyncio.to_thread(executor.shutdown, True, cancel_futures=False)
        index = self._index
        try:
            if index is not None:
                await loop.run_in_executor(self._poll_executor, partial(_translate, index.close))
        finally:
            self._poll_executor.shutdown(wait=True, cancel_futures=False)
            with self._projector_lock:
                self._image = None
                self._projector.release()
            counts = self.compositions()
            if counts:
                LOG.debug("fdu inventory compositions: %s", counts)
            with self._lifecycle_lock:
                self._closed = True
                self._closing = False


class FduInventoryBackend:
    """Open fdu handles. Experimental and opt-in: nothing selects it by default.

    A discovery gate (`ProviderSeams.discovery_gate`) is honoured at the root, where the
    native index is opened only once it is released; fdu has no seam that holds its own
    discovery below the root (F18), so a gate there is refused at open.
    """

    def __init__(self, *, seams: ProviderSeams | None = None) -> None:
        self._seams = seams if seams is not None else ProviderSeams()

    async def open(self, root: Path, config: InventoryConfig) -> FduInventoryHandle:
        installed = importlib.metadata.version("fdu")
        if installed != FDU_VERSION:
            raise InventoryContractError(
                f"the fdu inventory provider runs fdu {FDU_VERSION}, and fdu {installed} is "
                "installed; reinstall Metabrowser with its `fdu` extra"
            )
        gate = self._seams.discovery_gate
        if gate is not None and gate.before != "":
            raise InventoryContractError(
                "the fdu provider cannot hold native discovery before a directory below "
                f"the root (gate before {gate.before!r}); fdu has no discovery seam"
            )
        canonical_root = await asyncio.to_thread(root.resolve)
        handle = FduInventoryHandle(root=canonical_root, config=config, seams=self._seams)
        await handle.open_native(gate)
        return handle


__all__ = [
    "FDU_VERSION",
    "PROVIDER_ID",
    "FduInventoryBackend",
    "FduInventoryHandle",
    "classification_profile",
]
