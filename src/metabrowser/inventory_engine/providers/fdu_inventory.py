"""The experimental fdu inventory provider: fdu's opened index behind the contract.

Off by default, and served only when a choice names it (``--inventory-provider fdu``,
``METABROWSER_INVENTORY_PROVIDER=fdu``, or ``inventory_provider: fdu`` in
``config.yml``); the ``fdu`` extra installs it. It uses only fdu's public opened-root
surface (``fdu.opened``), at the one release ``FDU_VERSION`` names (decision D19).
``docs/project/architecture/arch-inventory-engine-fdu.md`` is its engine document.

What answers what, every read at one fdu version:

- **Native**: the checkpoint (``state()``), ``EntryQuery`` (``Lookup``),
  ``DirectoryQuery`` (``Tree`` and ``Continue``), ``CatalogQuery`` (``Flat`` and
  ``Aggregate`` chained), ``RecentQuery`` (``ReportProjection``'s ``recent`` view, in the
  read's first native call; ``_native_recent``), state, changes, refresh, prioritize, and
  close.
- **Composed** (decision D12, a temporary bridge): ``COMPOSED_KINDS``, whose native
  mappings through fdu's ``ReportProjection`` have not landed (the engine document's
  "Target Architecture"), and a Recent whose filter no report selection states exactly
  or that fdu's report work ceiling refuses. A read of one materializes every entry of
  its exact native version as one image
  (``Flat`` pages of full rows, each read with ``expected=`` that version, so no image
  mixes versions) and asks the Python provider's projections of it
  (:class:`~metabrowser.inventory_engine.providers.python_inventory.ImageProjector`). A
  query whose ``max_work`` is below the entry count answers the typed limit before
  anything is read, which bounds the image; one image is kept, while its version is
  fdu's current one; and :meth:`FduInventoryHandle.compositions` counts each. The list
  of composed kinds may only shrink.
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
from collections import OrderedDict
from collections.abc import AsyncGenerator, Callable, Collection, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Final, cast

import fdu as fdu_package
from fdu import opened as fdu

from metabrowser.file_type_registry import FileTypeRegistry, load_file_type_registry_from_text
from metabrowser.fs_paths import (
    MAX_LOGICAL_EXTENSION_COMPONENTS,
    derive_ext,
    is_logical_extension_component,
)
from metabrowser.inventory_engine.contract import (
    MAX_CHANGE_PATHS,
    MAX_INVENTORY_ISSUES,
    NANOSECONDS_PER_SECOND,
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
    GroupedTreeQuery,
    IndexProgress,
    IndexState,
    InventoryClosedError,
    InventoryConfig,
    InventoryContractError,
    InventoryEntry,
    InventoryFilter,
    InventoryIssue,
    IssueCode,
    LifecyclePhase,
    NavigationQuery,
    PriorityRequest,
    ProjectionResult,
    ProviderDiagnostics,
    ProviderFailureError,
    QueryKind,
    QueryLimitProjection,
    ReadQuery,
    ReadRequest,
    ReadResult,
    RecentProjection,
    RecentQuery,
    RecentRecord,
    RefreshReceipt,
    RefreshRequest,
    RollupQuery,
    SourceKind,
    VersionUnavailableError,
    WatchMode,
    WatchState,
    WorkCounters,
    ascii_casefold,
    bounded_count,
    bounded_issue_detail,
    canonical_inventory_path,
    extension_matches_by_suffix,
    inventory_scope_fingerprint,
    native_inventory_name,
    native_inventory_path,
    require_canonical_inventory_path,
)
from metabrowser.inventory_engine.providers.python_inventory import (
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
# batches of one refresh each.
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
# would help; a kind answered natively needs none, being one read. The budget is past
# the slow case that succeeds. The envelope this leaves is in the engine document.
RETRY_FIRST_S: Final = 0.005
RETRY_MAX_S: Final = 0.2
RETRY_BUDGET_S: Final = 5.0
# Reads run on pools that `close()` joins, so none touches the native handle after it
# closes, and a read waiting to retry waits on the event loop, holding no worker. Reads
# take a pool by what one attempt can cost: one native call or a few takes the read
# pool; a catalog, or a directory page larger than fdu's, chains native pages and takes
# the chain pool; a composed kind builds an image and takes the compose pool, where
# composed reads serialize on that one image anyway. A plain read so never waits behind
# a chained or composed one: with four full-catalog reads retrying under churn, an entry
# read waited up to 5.2 s on the shared pool (50,000 files, 5 appends a second,
# 2026-11-30).
READ_WORKERS: Final = 4
CHAIN_WORKERS: Final = 2
COMPOSE_WORKERS: Final = 2
# The kinds this adapter composes from one image at one version, the bridge decision D12
# allows until each kind's native mapping lands: the list only shrinks. Recent and the
# filtered tree left it for fdu's `ReportProjection`; each is composed only when no report
# selection states its query exactly (`_report_selection`; for a filtered tree, also a
# filter that keeps symlinks, which fdu's tree view does not list) or fdu's report work
# ceiling refuses it.
COMPOSED_KINDS: Final[tuple[type[ComposedQuery], ...]] = (
    GroupedTreeQuery,
    RollupQuery,
    NavigationQuery,
)
# The kinds whose read visits the whole index, natively or composed: they take the
# compose pool, so a plain read never waits for a worker behind one.
_WHOLE_INDEX_KINDS: Final[tuple[type[ComposedQuery], ...]] = (*COMPOSED_KINDS, RecentQuery)
# The probe that decides `empty` for a directory holding no file: `Tree` pages of its
# whole subtree, as large as fdu allows, so that one page nearly always ends the probe
# and a probe a leaf stops early rarely leaves a continuation record behind to evict
# one a reader holds; past this many pages `empty` is unknown (`None`), never guessed.
EMPTY_PROBE_ROWS: Final = NATIVE_MAX_PAGE_ROWS
EMPTY_PROBE_PAGES: Final = 4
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


class _VersionMovedError(Exception):
    """A follow-up native read at the first read's version found it gone."""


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


# ── Report selections: a contract filter as fdu's own ─────────────────────────────────


# fdu's glob language (`crates/fdu-core/src/query/query_glob.rs`): these characters are
# syntax unless escaped with `\`, which escapes any character.
_GLOB_SYNTAX: Final = frozenset("*?[]{}\\,")
# fdu holds a time window's edges as signed 64-bit nanoseconds; a filter whose edge falls
# outside is composed rather than clamped.
_NATIVE_INSTANTS: Final = range(-(2**63), 2**63)


def _glob_literal(text: str) -> str:
    return "".join(
        "\\" + character if character in _GLOB_SYNTAX else character for character in text
    )


def _glob_folded(text: str) -> str:
    """*text* as a glob that matches it in any ASCII letter case, which is how
    `ascii_casefold` compares: other characters match only themselves."""

    return "".join(
        f"[{character.lower()}{character.upper()}]"
        if character.isascii() and character.isalpha()
        else _glob_literal(character)
        for character in text
    )


def _portable(canonical: str) -> str:
    """A whole canonical spelling as fdu's portable one, the inverse of
    `_canonical_portable`: the two escape `%` and undecodable bytes alike, and only the
    canonical one escapes a POSIX backslash (D10). Every `%` in a canonical spelling starts
    an escape, so a `%5C` found in it is the backslash's."""

    return canonical.replace("%5C", "\\")


def _instant(nanoseconds: int) -> str:
    """An instant as fdu's time grammar spells it exactly: `@` seconds since the epoch with
    nine fractional digits (`query_values.rs`, `parse_when`), so a window edge keeps every
    nanosecond, which a `datetime` would floor to the microsecond."""

    sign = "-" if nanoseconds < 0 else ""
    seconds, fraction = divmod(abs(nanoseconds), NANOSECONDS_PER_SECOND)
    return f"@{sign}{seconds}.{fraction:09d}"


@dataclass(frozen=True, slots=True)
class _NameMatch:
    """One extension or filename a filter keeps, as a rule over one name: ending with
    `text` and longer than it (`suffix`), or equal to it (not `suffix`), in any ASCII
    letter case."""

    text: str
    suffix: bool

    def pattern(self) -> str:
        """The rule as a glob over one name component."""

        return f"?*{_glob_folded(self.text)}" if self.suffix else _glob_folded(self.text)

    def starting_with(self, start: str) -> list[str]:
        """Globs over one name component for the names that begin with *start*, exactly
        as written, and keep this rule: the intersection of the two, which fdu's selection
        cannot state, since its patterns are alternatives."""

        literal = _glob_literal(start)
        if not self.suffix:
            if len(start) > len(self.text) or ascii_casefold(start) != self.text[: len(start)]:
                return []
            return [literal + _glob_folded(self.text[len(start) :])]
        patterns = [f"{literal}{'*' if start else '?*'}{_glob_folded(self.text)}"]
        # Or the start's end is the suffix's beginning: `a.p` and `.py` meet in `a.py`.
        for overlap in range(1, min(len(self.text), len(start)) + 1):
            if len(start) > overlap and ascii_casefold(start[-overlap:]) == self.text[:overlap]:
                patterns.append(literal + _glob_folded(self.text[overlap:]))
        return patterns


def _name_matches(
    selection: InventoryFilter, registry: FileTypeRegistry
) -> tuple[_NameMatch, ...] | None:
    """The filter's extensions and filenames as name rules, or `None` when a glob cannot
    state one of them exactly.

    The Python provider keeps a file whose logical extension (`derive_ext`) is one of the
    extensions, or ends with one the registry matches by suffix
    (`extension_matches_by_suffix`), or whose name is one of the filenames, in any ASCII
    case. A suffix rule states that exactly for an extension of one or two logical
    components that is matched by suffix, or of two (which only a whole two-component
    logical extension can end with): the names ending with it, and longer than it, are
    the names whose logical extension ends with it. An extension of one component that is
    matched only whole is not: `model.v3.qqq` ends with `.qqq` and has `.v3.qqq`. Nor is
    a malformed one, nor a filename that holds `%` or a backslash, whose canonical and
    portable spellings differ.
    """

    matches: list[_NameMatch] = []
    for value in selection.extensions:
        extension = ascii_casefold(value)
        components = extension[1:].split(".") if extension.startswith(".") else []
        if not (
            0 < len(components) <= MAX_LOGICAL_EXTENSION_COMPONENTS
            and all(is_logical_extension_component(component) for component in components)
        ):
            return None
        if len(components) == 1 and not extension_matches_by_suffix(registry, extension):
            return None
        matches.append(_NameMatch(extension, suffix=True))
    for value in selection.filenames:
        name = ascii_casefold(value)
        if not name or any(character in name for character in "/%\\"):
            return None
        matches.append(_NameMatch(name, suffix=False))
    return tuple(matches)


def _prefix_patterns(prefix: str, matches: tuple[_NameMatch, ...]) -> list[str]:
    """Anchored globs over portable paths for the canonical paths that start with
    *prefix*, a raw string as `RecentQuery.prefix` is, and whose name keeps one of
    *matches* (any name, when there are none); empty when no canonical path does.

    Every component before the prefix's last `/` must match whole, and the last must
    begin with what follows it: a path deeper than the prefix's components keeps its rule
    in its own name, and one ending there keeps both in one name (`starting_with`). A
    prefix that ends inside an escape can go on as more than one portable spelling: `%`
    as `%25` and the undecodable `%80` to `%FF`, which fdu spells the same, or as `%5C`,
    which fdu spells as a backslash; `%5` only as the backslash.
    """

    folder, slash, tail = prefix.rpartition("/")
    if slash:
        try:
            require_canonical_inventory_path(folder, "prefix", allow_root=False)
        except ValueError:
            return []
    body, endings = tail, ("",)
    cut = tail.rfind("%")
    if cut >= 0 and len(tail) - cut < 3:
        body, partial = tail[:cut], tail[cut:]
        if partial == "%":
            endings = ("%", "\\")
        elif partial == "%5":
            endings = ("\\",)
        elif partial[1] in "289ABCDEF":
            endings = (partial,)
        else:
            return []
    if body and native_inventory_name(body) is None:
        return []
    base = "/" + "".join(f"{_glob_literal(part)}/" for part in _portable(folder).split("/") if part)
    patterns: list[str] = []
    for start in (_portable(body) + ending for ending in endings):
        if not matches:
            patterns.append(f"{base}{_glob_literal(start)}*/**")
        for match in matches:
            patterns.append(f"{base}{_glob_literal(start)}*/**/{match.pattern()}")
            patterns.extend(base + pattern for pattern in match.starting_with(start))
    return patterns


@dataclass(frozen=True, slots=True)
class _ReportSelection:
    """A contract filter as fdu's report selection, or `selection` `None` when the filter
    keeps nothing, so nothing need be read."""

    selection: fdu_package.Selection | None


def _report_selection(
    selection: InventoryFilter,
    registry: FileTypeRegistry,
    *,
    kinds: tuple[fdu.EntryKind, ...],
    limit: int | fdu.Bound,
    prefix: str = "",
    under: str = "",
    depth: int | fdu.Bound | None = None,
    tree: bool = False,
) -> _ReportSelection | None:
    """*selection* over entries of *kinds* as one fdu report selection that keeps exactly
    what the Python provider keeps, or `None` when fdu 0.6.0 cannot state it, so the kind
    is composed instead.

    A type group or family has no fdu predicate (U2), a name rule may have no glob
    (`_name_matches`), and a time edge may fall outside fdu's range; everything else maps:
    `include_ignored=False` is `ignored=exclude`, which prunes an ignored folder's
    subtree as the Python provider's effective flag does; the recency window and the age
    band's near edge are an inclusive `since`, and its far edge an exclusive `before`, to
    the nanosecond (`_instant`); `minimum_size` is `min_size` in apparent bytes.
    Entries outside the folder *under* are left out by anchoring every pattern there,
    and a *tree* takes every row its *depth* reaches, ordered by name, with no share bound.
    """

    if selection.type_group is not None or selection.type_families:
        return None
    matches = _name_matches(selection, registry)
    if matches is None:
        return None
    since = max(
        (
            edge
            for edge in (selection.recency_cutoff_ns, selection.band_cutoff_ns)
            if edge is not None
        ),
        default=None,
    )
    before = selection.floor_ns
    if any(edge is not None and edge not in _NATIVE_INSTANTS for edge in (since, before)):
        return None
    if prefix:
        include = tuple(_prefix_patterns(prefix, matches))
        if not include:
            return _ReportSelection(None)
    elif under:
        folder = "/" + "".join(f"{_glob_literal(part)}/" for part in _portable(under).split("/"))
        include = tuple(f"{folder}**/{match.pattern()}" for match in matches) or (f"{folder}**",)
    else:
        include = tuple(match.pattern() for match in matches)
    return _ReportSelection(
        fdu_package.Selection(
            include=include,
            min_size=selection.minimum_size,
            since=None if since is None else _instant(since),
            before=None if before is None else _instant(before),
            kinds=kinds,
            depth=depth,
            limit=limit,
            breadth=fdu.Bound.ALL if tree else None,
            min_share="0%" if tree else None,
            sort=fdu_package.SortKey.NAME if tree else None,
            size=fdu_package.SizeMetric.APPARENT,
            time=fdu_package.TimeBasis.MODIFIED,
            ignored=None if selection.include_ignored else fdu_package.IgnoredEntries.EXCLUDE,
        )
    )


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
        # Held across building an image, loading it, and projecting from it, so one image
        # is loaded at a time and the projector has one caller.
        self._projector_lock = threading.Lock()
        self._image: ProjectorImage | None = None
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
        images built and reused, their pages and rows, each composed kind, retries,
        chained pages, chunked reads, and `empty` probes. Logged at debug level when the
        handle closes."""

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
        executor = self._executor_for(request)
        loop = asyncio.get_running_loop()
        delay = RETRY_FIRST_S
        cpu_ns = 0
        while True:
            attempt = await loop.run_in_executor(executor, self._attempt, request)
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

    def _executor_for(self, request: ReadRequest) -> ThreadPoolExecutor:
        if any(isinstance(query, _WHOLE_INDEX_KINDS) for query in request.queries):
            return self._compose_executor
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

    def _attempt(self, request: ReadRequest) -> _Attempt:
        started = time.thread_time_ns()
        # Checked on the worker too, so a read still queued when the handle starts closing
        # ends without touching the native handle.
        self._ensure_open()
        try:
            result = self._read_once(request)
        except _VersionMovedError as moved:
            return _Attempt(result=None, moved=moved, cpu_ns=time.thread_time_ns() - started)
        return _Attempt(result=result, moved=None, cpu_ns=time.thread_time_ns() - started)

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

    def _read_once(self, request: ReadRequest) -> ReadResult:
        if self._index is None and self._open_error is None:
            return self._read_held(request)
        index = self._require_index()
        # A retained continuation of a filtered tree, native or composed, is its answer's
        # rows at its version, so it answers although fdu's tip has moved: the pin is
        # honoured, not relaxed. It reads nothing, so it counts as neither.
        continued = self._projector.continued(request)
        if continued is not None:
            self._count("retained_pages")
            return continued
        expected = self._native_expected(request.at_version)
        if not request.queries:
            return self._checkpoint(index, expected)

        # Each native Recent's and filtered tree's report projections, empty when it
        # keeps nothing; one no report selection states exactly is composed.
        reports: dict[str, list[fdu.Projection]] = {}
        composed: list[ComposedQuery] = []
        for query in request.queries:
            if isinstance(query, COMPOSED_KINDS):
                composed.append(query)
            elif isinstance(query, (RecentQuery, FilteredTreeQuery)):
                planned = (
                    self._recent_reports(query)
                    if isinstance(query, RecentQuery)
                    else self._filtered_reports(query)
                )
                if planned is None:
                    composed.append(query)
                else:
                    reports[query.query_id] = planned
        # The root's `Lookup` rides along wherever a composed read may need the image's
        # root at this version: a native read that fdu's work ceiling refuses is composed
        # after this call (`_native_recent`, `_native_filtered`).
        wants_root = (
            bool(composed)
            or bool(reports)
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
            elif isinstance(query, (RecentQuery, FilteredTreeQuery)) and reports.get(
                query.query_id
            ):
                plan.append((query, len(projections)))
                projections.extend(reports[query.query_id])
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
                projection, extra = self._catalog_read(
                    index,
                    query,
                    version=version,
                    first_page=None if answered is None else (answered, _work(first.work)),
                )
                results[query.query_id] = projection
                work = _sum_work(work, extra)
            elif isinstance(query, RecentQuery) and query.query_id in reports:
                answered_reports = (
                    first.results[position : position + len(reports[query.query_id])]
                    if position >= 0
                    else ()
                )
                native = self._native_recent(
                    index,
                    query,
                    answered_reports,
                    version=version,
                    total_entries=diagnostics.entries if diagnostics is not None else 0,
                )
                if native is None:
                    composed.append(query)
                else:
                    results[query.query_id] = native
            elif isinstance(query, FilteredTreeQuery) and query.query_id in reports:
                native = self._native_filtered(
                    query,
                    first.results[position] if position >= 0 else None,
                    version=version,
                    state=state,
                    total_entries=diagnostics.entries if diagnostics is not None else 0,
                )
                if native is None:
                    composed.append(query)
                else:
                    results[query.query_id] = native
        if probe:
            results = self._with_probed_empty(results, self._probe_empty(index, probe, version))

        provider_diagnostics = self._diagnostics(first.state)
        if composed:
            composed_results, composed_work = self._compose(
                index,
                composed,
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

    # Native Recent ------------------------------------------------------------------

    def _recent_reports(self, query: RecentQuery) -> list[fdu.Projection] | None:
        """The report projections that answer *query*: fdu's `recent` view of its files
        with ignored entries excluded, and with them included a second of the ignored
        ones only, which rank after every other (the Python provider's order); empty when
        its prefix or filter keeps nothing; `None` when no report selection states its
        filter exactly, so it is composed.

        Each report's own work bound is fdu's ceiling: the contract's limit is decided
        from the entry count (`_native_recent`), as the Python provider decides it.
        """

        mapped = _report_selection(
            query.filter,
            self._registry,
            kinds=(fdu.EntryKind.FILE,),
            limit=query.max_rows,
            prefix=query.prefix,
        )
        if mapped is None:
            return None
        if mapped.selection is None:
            return []
        partitions = [fdu_package.IgnoredEntries.EXCLUDE]
        if query.filter.include_ignored:
            partitions.append(fdu_package.IgnoredEntries.ONLY)
        return [
            fdu.ReportProjection(
                fdu_package.Query(
                    views=(fdu_package.View.RECENT,),
                    selection=replace(mapped.selection, ignored=ignored),
                ),
                max_work=NATIVE_MAX_PAGE_WORK,
            )
            for ignored in partitions
        ]

    def _native_recent(
        self,
        index: fdu.OpenedIndex,
        query: RecentQuery,
        answered: Sequence[fdu.ProjectionResult],
        *,
        version: fdu.EngineVersion,
        total_entries: int,
    ) -> ProjectionResult | None:
        """*query* from its reports, *answered* at *version*, or `None` when fdu's work
        ceiling refused one although the contract answers, so it is composed.

        The contract's limit falls where the Python provider's does: a root of more
        entries than `max_work` answers the typed limit, charged at the bound. The rows
        are the unignored partition's newest and then the ignored one's, each in fdu's
        newest-first, path-ordered rank, cut at `max_rows` and returned newest first then
        by canonical path; the count is both partitions' totals under the cap. Each row's
        logical extension is `derive_ext` of its name, as the Python provider derives
        it, and the ignored folders above the rows are read by `_ignored_ancestors`.
        """

        if total_entries > query.max_work:
            return QueryLimitProjection(
                query_id=query.query_id,
                query_kind=QueryKind.RECENT,
                max_work=query.max_work,
                rows_visited=query.max_work,
            )
        rows: list[fdu_package.FileRow] = []
        total = 0
        for result in answered:
            if isinstance(result, fdu.LimitResult):
                self._count("recent_ceiling_fallbacks")
                return None
            if not isinstance(result, fdu.ReportResult):
                raise InventoryContractError("fdu answered a recent report with another projection")
            section = next(
                (
                    item
                    for item in result.value.sections
                    if isinstance(item, fdu_package.FilesSection)
                ),
                None,
            )
            if section is None:
                raise InventoryContractError("fdu's recent report carried no file rows")
            rows.extend(section.files)
            total += section.bound.total if section.bound is not None else len(section.files)
        records = sorted(
            (self._recent_record(row) for row in rows[: query.max_rows]),
            key=lambda record: (-record.mtime_ns, record.path),
        )
        self._count("native_recent")
        return RecentProjection(
            query_id=query.query_id,
            entries=tuple(records),
            total_matches=bounded_count(total, query.count_cap, len(records)),
            gitignored_directories=self._ignored_ancestors(
                index, [record.path for record in records if record.gitignored], version=version
            ),
        )

    def _recent_record(self, row: fdu_package.FileRow) -> RecentRecord:
        path = self._canonical(row.path)
        if not path:
            raise InventoryContractError("fdu returned a recent row outside the root")
        return RecentRecord(
            path=path,
            ext=derive_ext(path.rpartition("/")[2]),
            size=row.bytes,
            mtime_ns=row.mtime_ns,
            gitignored=bool(row.ignored),
        )

    def _ignored_ancestors(
        self, index: fdu.OpenedIndex, paths: Sequence[str], *, version: fdu.EngineVersion
    ) -> tuple[str, ...]:
        """The ignored folders above *paths*, ignored rows of a read at *version*, as
        they were at that version.

        Only an ignored row has one: every descendant of an ignored folder is ignored in
        fdu (`query_subtrees.rs`, `measure`). fdu 0.6.0's report rows do not say which of
        their ancestors is, so each is looked up, `NATIVE_MAX_PROJECTIONS` to a native
        read. Those reads are not pinned to *version*: a writer that waited for the
        report's walk commits as soon as it ends, so a pinned read would fail whenever
        the files change. A read that finds the version moved instead asks fdu's journal
        what changed since *version*, and the flags stand when nothing could have changed
        one: no folder among them was made or removed, and no change reclassified,
        invalidated, or touched a `.gitignore` anywhere. Otherwise, or when an ancestor
        is gone, the read starts over.
        """

        ancestors = sorted(
            {ancestor for path in paths for ancestor in _ancestors(path) if ancestor}
        )
        if not ancestors:
            return ()
        ignored: dict[str, bool] = {}
        moved = False
        for offset in range(0, len(ancestors), NATIVE_MAX_PROJECTIONS):
            chunk = ancestors[offset : offset + NATIVE_MAX_PROJECTIONS]
            lookups: list[fdu.Projection] = []
            for path in chunk:
                native = native_inventory_path(path)
                if native is None:  # pragma: no cover - fdu's rows have native names
                    raise InventoryContractError("a recent row's folder has no native spelling")
                lookups.append(fdu.Lookup(native))
            response = _translate(index.read, *lookups)
            self._remember(response.version)
            self._count("recent_ancestor_reads")
            moved = moved or response.version.sequence != version.sequence
            for path, result in zip(chunk, response.results, strict=True):
                entry = result.value.value if isinstance(result, fdu.LookupResult) else None
                if entry is None:
                    raise _VersionMovedError()
                ignored[path] = entry.ignored
        if moved and not self._ancestors_unchanged(index, version, frozenset(ancestors)):
            raise _VersionMovedError()
        return tuple(path for path in ancestors if ignored[path])

    def _ancestors_unchanged(
        self, index: fdu.OpenedIndex, since: fdu.EngineVersion, paths: frozenset[str]
    ) -> bool:
        """Whether no commit after *since* can have changed whether a folder in *paths*
        is ignored, by fdu's journal: none made or removed one, and none reclassified,
        invalidated, or changed a `.gitignore`. A journal that no longer reaches *since*
        cannot say, so it is `False`."""

        self._count("recent_ancestor_checks")
        try:
            poll = _translate(index.changes, since, timeout=0)
        except VersionUnavailableError:
            return False
        outcome = poll.outcome
        if outcome.kind is fdu.ChangeOutcomeKind.IDLE:
            return True
        if outcome.kind is not fdu.ChangeOutcomeKind.CHANGES or (
            outcome.impact is not None and outcome.impact.all_dirty
        ):
            return False
        for commit in outcome.commits:
            for change in commit.changes:
                if change.kind is fdu.EffectiveChangeKind.UPDATED:
                    continue
                if change.kind not in {
                    fdu.EffectiveChangeKind.INSERTED,
                    fdu.EffectiveChangeKind.REMOVED,
                }:
                    return False
                if self._canonical(change.path) in paths:
                    return False
        return True

    # Native filtered tree ---------------------------------------------------------

    def _filtered_reports(self, query: FilteredTreeQuery) -> list[fdu.Projection] | None:
        """The one tree report that answers *query*, or `None` when it is composed.

        fdu's tree view lists no symlink, so only a filter that drops every one can be
        answered from it (`InventoryFilter.rejects_symlinks`, the rule the Python
        provider's filter reads too); a filter that keeps links is composed until fdu
        lists them (U3), as is one no report selection states exactly, and a
        continuation, which the page it continues retained. The report reaches every row
        to the query's depth below its folder, every pattern anchored in that folder.
        """

        if query.after is not None or not query.filter.rejects_symlinks:
            return None
        mapped = _report_selection(
            query.filter,
            self._registry,
            kinds=(fdu.EntryKind.FILE,),
            limit=fdu.Bound.ALL,
            under=query.path,
            depth=(query.path.count("/") + 1 if query.path else 0) + query.max_depth,
            tree=True,
        )
        if mapped is None or mapped.selection is None:
            return None
        return [
            fdu.ReportProjection(
                fdu_package.Query(views=(fdu_package.View.TREE,), selection=mapped.selection),
                max_work=NATIVE_MAX_PAGE_WORK,
            )
        ]

    def _native_filtered(
        self,
        query: FilteredTreeQuery,
        answered: fdu.ProjectionResult | None,
        *,
        version: fdu.EngineVersion,
        state: IndexState,
        total_entries: int,
    ) -> ProjectionResult | None:
        """*query* from its tree report, *answered* at *version*, or `None` when fdu's
        work ceiling refused it although the contract answers, so it is composed.

        The contract's limit falls where the Python provider's does. The rows are the
        report's nodes below the query's folder in level order, folders first and then
        by canonical name: a folder with the totals and newest mtime of the files it
        keeps at any depth, which fdu computes over the selection, and a file with its
        own facts and `derive_ext` of its name. The folder's node holds the matching
        totals; with every symlink dropped, the leaves kept are its files. The answer is
        paged as the Python provider pages its own, the rest retained for continuations
        at this version (`ImageProjector.first_filtered_page`).
        """

        if total_entries > query.max_work:
            return QueryLimitProjection(
                query_id=query.query_id,
                query_kind=QueryKind.FILTERED_TREE,
                max_work=query.max_work,
                rows_visited=query.max_work,
            )
        if isinstance(answered, fdu.LimitResult):
            self._count("filtered_tree_ceiling_fallbacks")
            return None
        if not isinstance(answered, fdu.ReportResult):
            raise InventoryContractError("fdu answered a filtered tree with another projection")
        section = next(
            (item for item in answered.value.sections if isinstance(item, fdu_package.TreeSection)),
            None,
        )
        if section is None:
            raise InventoryContractError("fdu's tree report carried no tree")
        node = section.tree
        reached = ""
        for part in query.path.split("/") if query.path else ():
            reached = f"{reached}/{part}" if reached else part
            node = (
                next((child for child in node.children if self._node_path(child) == reached), None)
                if node is not None
                else None
            )
        rows: list[InventoryEntry] = []
        files = size = 0
        if node is not None and node.kind is fdu.EntryKind.DIR:
            files, size = node.files, node.bytes
            frontier = [node]
            while frontier:
                following: list[fdu_package.TreeNode] = []
                for parent in frontier:
                    children = sorted(
                        ((child, self._node_path(child)) for child in parent.children),
                        key=lambda pair: (
                            pair[0].kind is not fdu.EntryKind.DIR,
                            pair[1].rpartition("/")[2].encode("utf-8"),
                        ),
                    )
                    for child, path in children:
                        if child.kind is fdu.EntryKind.DIR and child.files:
                            rows.append(self._filtered_folder(child, path))
                            following.append(child)
                        elif child.kind is fdu.EntryKind.FILE:
                            rows.append(self._filtered_file(child, path))
                frontier = following
        self._count("native_filtered_tree")
        return self._projector.first_filtered_page(
            query,
            rows,
            matching_leaves=files,
            matching_files=files,
            matching_bytes=size,
            version=self._to_version(version),
            state=state,
        )

    def _node_path(self, node: fdu_package.TreeNode) -> str:
        path = self._canonical(node.path)
        if path is None:  # pragma: no cover - a report's rows are inside its root
            raise InventoryContractError("fdu returned a tree node outside the root")
        return path

    @staticmethod
    def _filtered_folder(node: fdu_package.TreeNode, path: str) -> InventoryEntry:
        parent, _slash, name = path.rpartition("/")
        newest = node.newest_file_time_ns
        return InventoryEntry(
            path=path,
            parent=parent,
            name=name,
            type=EntryType.DIRECTORY,
            ext="",
            size=0,
            mtime_ns=newest or 0,
            gitignored=bool(node.entry_ignored),
            total_files=node.files,
            total_size=node.bytes,
            newest_mtime_ns=newest,
            empty=False,
        )

    @staticmethod
    def _filtered_file(node: fdu_package.TreeNode, path: str) -> InventoryEntry:
        parent, _slash, name = path.rpartition("/")
        return InventoryEntry(
            path=path,
            parent=parent,
            name=name,
            type=EntryType.FILE,
            ext=derive_ext(name),
            size=node.bytes,
            mtime_ns=node.time_ns or 0,
            gitignored=bool(node.entry_ignored),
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
    ) -> ProjectorImage:
        """The image of *version*: the one held, when it is that version's, or a new one.

        The image held before, of another version, is released first, so at most one is in
        memory. Called with `_projector_lock` held. Rebuilding is what makes churn the
        composed kinds' limit, which each kind's native mapping removes.
        """

        cached = self._image
        if cached is not None:
            if cached.sequence == version.sequence:
                self._count("image_reuses")
                return cached
            self._image = None
            self._projector.release()
        image = self._build_image(index, version, final=final, root_entry=root_entry)
        self._image = image
        return image

    def _build_image(
        self,
        index: fdu.OpenedIndex,
        version: fdu.EngineVersion,
        *,
        final: bool,
        root_entry: fdu.Entry | None,
    ) -> ProjectorImage:
        """Every retained entry at exactly *version*, or `_VersionMovedError`.

        `ceil(entries / 4096)` native reads, each pinned to *version*: a read that finds
        the version gone ends the image, so no image mixes versions. A handle that starts
        closing ends the build at its next page, so `close()` never waits out an image.
        """

        page = fdu.Page(limit=NATIVE_MAX_PAGE_ROWS, max_work=NATIVE_MAX_PAGE_WORK)
        projection: fdu.Projection = fdu.Flat(shape=fdu.RowShape.FULL, page=page)
        rows: list[fdu.Entry] = [] if root_entry is None else [root_entry]
        pages = 0
        while True:
            self._ensure_open()
            pages += 1
            try:
                response = _translate(index.read, projection, expected=version)
            except VersionUnavailableError as error:
                raise _VersionMovedError() from error
            result = response.results[0]
            if isinstance(result, fdu.LimitResult):
                raise InventoryContractError("fdu refused an image page within its own bound")
            if isinstance(result, fdu.RefusedResult):
                raise _VersionMovedError()
            if not isinstance(result, fdu.FlatResult):
                raise InventoryContractError("fdu answered the image page with another projection")
            rows.extend(result.value.rows)
            if result.value.next is None:
                break
            projection = fdu.Continue(continuation=result.value.next, page=page)
        image = self._image_of(rows, version=version, final=final)
        self._count("images")
        self._count("image_pages", pages)
        self._count("image_rows", len(image.entries))
        return image

    def _image_of(
        self, rows: Sequence[fdu.Entry], *, version: fdu.EngineVersion, final: bool
    ) -> ProjectorImage:
        """*rows* as an image, every file-less directory's `empty` decided from it.

        The image holds the whole index, so no probe is needed: a directory with a leaf
        below it is not empty, one whose listing, or a listing below which, fdu could not
        complete is unknown, and any other file-less directory is empty.
        """

        entries: list[InventoryEntry] = []
        for position, row in enumerate(rows):
            if position % NATIVE_MAX_PAGE_ROWS == 0:
                self._ensure_open()
            entries.append(self._contract_entry(row, final=final))
        if not final:
            return ProjectorImage(
                sequence=version.sequence,
                entries=entries,
                files=sum(entry.type is EntryType.FILE for entry in entries),
                directories=sum(entry.type is EntryType.DIRECTORY for entry in entries),
            )
        leaf_above: set[str] = set()
        unknown_above: set[str] = set()
        files = directories = 0
        for row, entry in zip(rows, entries, strict=True):
            if entry.type is EntryType.FILE:
                files += 1
            elif entry.type is EntryType.DIRECTORY:
                directories += 1
                if row.children_complete is False:
                    unknown_above.add(entry.path)
                    unknown_above.update(_ancestors(entry.path))
            if entry.type is not EntryType.DIRECTORY:
                for ancestor in _ancestors(entry.path):
                    if ancestor in leaf_above:
                        break
                    leaf_above.add(ancestor)
        for position, entry in enumerate(entries):
            if entry.type is not EntryType.DIRECTORY or entry.total_files:
                continue
            if entry.path in leaf_above:
                empty: bool | None = False
            elif entry.path in unknown_above:
                empty = None
            else:
                empty = True
            if entry.empty is not empty:
                entries[position] = replace(entry, empty=empty)
        return ProjectorImage(
            sequence=version.sequence, entries=entries, files=files, directories=directories
        )

    def _compose(
        self,
        index: fdu.OpenedIndex,
        queries: Sequence[ComposedQuery],
        *,
        version: fdu.EngineVersion,
        total_entries: int,
        final: bool,
        root_entry: fdu.Entry | None,
        state: IndexState,
        diagnostics: ProviderDiagnostics,
    ) -> tuple[dict[str, ProjectionResult], WorkCounters]:
        results: dict[str, ProjectionResult] = {}
        work = WorkCounters()
        pending: list[ComposedQuery] = []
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
            image = self._materialize(index, version, final=final, root_entry=root_entry)
            self._projector.load(image, state=state, diagnostics=diagnostics)
            for query in pending:
                projection, spent = self._projector.project(query)
                results[query.query_id] = projection
                work = _sum_work(work, spent)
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
