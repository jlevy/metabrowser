"""Shared SQLite filter, sort, keyset pagination, and cached facet engine for PRs and Issues.

Serves both ``GET /api/plugin/github/pulls`` and ``GET /api/plugin/github/issues`` with
one strict parameter grammar, one deterministic keyset cursor format
(``v1:<generation>:<sort>:<order>:<primary>:<number>``), and one bounded facet cache
keyed by ``(home_id, slug, lease_epoch, entity, epoch, revision)``. All reads run strictly
read-only inside SQLite WAL snapshots with zero filesystem side effects.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import unicodedata
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal, TypedDict, cast

from metabrowser.builtin_plugins.github import issue_catalog, pull_catalog
from metabrowser.builtin_plugins.github.issue_catalog import (
    IssueCatalogState,
    select_issue_catalog,
)
from metabrowser.builtin_plugins.github.issue_list import IssueListRow, project_issue_list_row
from metabrowser.builtin_plugins.github.pull_catalog import (
    MAX_WINDOW,
    CatalogState,
    catalog_read_snapshot,
    catalog_read_v9,
)
from metabrowser.builtin_plugins.github.pull_list import (
    MAX_ROW_LABEL_BYTES,
    PullListRow,
    parse_stamp,
    project_pull_list_row,
)
from metabrowser.builtin_plugins.github.pull_record import (
    cut_escaped,
    label_color,
    label_description,
)
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER, PULL_LIST_NAMES, PullListName
from metabrowser.objects.common import ReviewDecision
from metabrowser.storage_lease import (
    CacheUseScope,
    cache_use_epoch,
    current_cache_use_scope,
    register_scope_close_callback,
)

type EntityKind = Literal["pull", "issue"]
type SortField = Literal["updated", "created", "comments", "reactions"]
type SortOrder = Literal["desc", "asc"]
type QueryMode = Literal["window", "quick"]

DEFAULT_LIMIT: Final = 100
MAX_QUERY_CHARS: Final = 256
MAX_LABELS_FILTER: Final = 8
MAX_LABEL_BYTES: Final = 64
MAX_MILESTONE_CHARS: Final = 256
MAX_ISSUE_TYPE_CHARS: Final = 128
_MAX_FACET_SCAN_ROWS: Final = 2_000
_MAX_FACET_AUTHORS: Final = 50
_MAX_FACET_LABELS: Final = 100
_MAX_FACET_ASSIGNEES: Final = 50
_MAX_FACET_MILESTONES: Final = 50
_MAX_FACET_TYPES: Final = 50
_FILTER_READ_OPCODES: Final = 1_500_000
_FTS_MAX_SQL_TERMS: Final = 16
_FACET_CACHE_MAX_ENTRIES: Final = 64

_LOGIN_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}$")
_EPOCH_RE: Final = re.compile(r"^[0-9a-f]{1,64}$")

_SORT_FIELDS: Final[frozenset[str]] = frozenset({"updated", "created", "comments", "reactions"})
_SORT_ORDERS: Final[frozenset[str]] = frozenset({"desc", "asc"})
_PULL_SUBSTATES: Final[frozenset[str]] = frozenset({"draft", "ready", "merged", "unmerged"})
_ISSUE_SUBSTATES: Final[frozenset[str]] = frozenset({"completed", "not_planned"})
_REVIEW_DECISIONS: Final[frozenset[str]] = frozenset(
    {"approved", "changes_requested", "review_required"}
)
_SORT_COLUMNS: Final[dict[SortField, str]] = {
    "updated": "updated_at",
    "created": "created_at",
    "comments": "comments_count",
    "reactions": "reactions_count",
}
_COMMON_PARAMS: Final[frozenset[str]] = frozenset(
    {
        "state",
        "substate",
        "q",
        "author",
        "label",
        "assignee",
        "milestone",
        "sort",
        "order",
        "limit",
        "after",
        "mode",
    }
)
_PULL_PARAMS: Final[frozenset[str]] = _COMMON_PARAMS | {"review", "at"}
_ISSUE_PARAMS: Final[frozenset[str]] = _COMMON_PARAMS | {"type"}


class CatalogQueryError(Exception):
    """Invalid filter, sort, or pagination request parameter."""


class StaleCursorError(Exception):
    """Pagination cursor belongs to a superseded catalog generation."""


class LabelFacet(TypedDict):
    name: str
    color: str | None
    description: str | None


class IssueTypeFacet(TypedDict):
    name: str
    color: str | None
    description: str | None


class CatalogFacets(TypedDict, total=False):
    """What a list's rows hold, for its filter menus.

    ``assignees`` and ``milestones`` are ``None`` where the catalog's rows cannot say:
    rows of a projection that did not read them (:data:`_PULL_FACETS_SINCE`).
    """

    authors: list[str]
    labels: list[LabelFacet]
    assignees: list[str] | None
    milestones: list[str] | None
    types: list[IssueTypeFacet]


@dataclass(frozen=True, slots=True)
class KeysetCursor:
    generation: str
    sort: SortField
    order: SortOrder
    primary: str | int
    number: int


@dataclass(frozen=True, slots=True)
class CatalogFilterQuery:
    entity: EntityKind
    state: PullListName
    substate: str | None = None
    q: str | None = None
    author: str | None = None
    labels: tuple[str, ...] = ()
    assignee: str | None = None
    milestone: str | None = None
    issue_type: str | None = None
    review: ReviewDecision | None = None
    sort: SortField = "updated"
    order: SortOrder = "desc"
    limit: int = DEFAULT_LIMIT
    after: str | None = None
    at: int | None = None
    mode: QueryMode = "window"

    @property
    def has_filters(self) -> bool:
        return bool(
            self.substate is not None
            or self.q is not None
            or self.author is not None
            or self.labels
            or self.assignee is not None
            or self.milestone is not None
            or self.issue_type is not None
            or self.review is not None
        )

    @property
    def is_legacy_pull_window(self) -> bool:
        return (
            self.entity == "pull"
            and self.mode == "window"
            and not self.has_filters
            and self.sort == "updated"
            and self.order == "desc"
            and (self.after is None or (self.after.isascii() and self.after.isdecimal()))
        )

    def legacy_after_number(self) -> int | None:
        if self.after is None or not (self.after.isascii() and self.after.isdecimal()):
            return None
        return int(self.after)


@dataclass(frozen=True, slots=True)
class CatalogQueryResult:
    rows: list[dict[str, Any]]
    next_after: str | int | None
    matched: int
    facets: CatalogFacets | None
    position: int | None = None


@dataclass(frozen=True, slots=True)
class UnansweredQuery:
    """A query the catalog's rows cannot answer yet, in place of a count that would mislead.

    ``unknown`` names the parameters, as the grammar does, that read a field the rows do
    not hold (:func:`unanswered`). It holds no rows and no count: which rows match is not
    known, and none is not the answer.
    """

    unknown: tuple[str, ...]
    facets: CatalogFacets | None


# What a pull-request row must hold for a parameter to be answered, as the row projection
# (``pull_catalog.CATALOG_PROJECTION``) that first read it: projection 3 read assignees,
# milestone, review decision, and the comment and reaction counts
# (``pull_list.PullListRow``). A parameter not named here reads what every row has held.
# A row of an earlier projection decodes with those fields at their defaults, where a
# filter for a value matches no such row and a filter for ``none`` matches every one, so
# the parameter has no answer until the list has been read again (:func:`unanswered`).
# Each filter is named with how a query holds it; a sort is named by its value.
_PULL_FILTERS_SINCE: Final[tuple[tuple[str, Callable[[CatalogFilterQuery], object], int], ...]] = (
    ("assignee", lambda query: query.assignee, 3),
    ("milestone", lambda query: query.milestone, 3),
    ("review", lambda query: query.review, 3),
)
_PULL_SORTS_SINCE: Final[Mapping[SortField, int]] = {"comments": 3, "reactions": 3}
# And the facets that list what the rows hold of those fields.
_PULL_FACETS_SINCE: Final[Mapping[Literal["assignees", "milestones"], int]] = {
    "assignees": 3,
    "milestones": 3,
}


def unanswered(query: CatalogFilterQuery, projection: int) -> tuple[str, ...]:
    """The parameters of *query* that rows of *projection* cannot answer, sorted.

    Empty for rows of this build's projection, and for any query of what every projection
    held: state, substate, author, label, ``q``, and the creation and update orders. An
    issue's catalog has had one projection, so no issue query is named.
    """

    if query.entity != "pull":
        return ()
    named = [
        name
        for name, held, since in _PULL_FILTERS_SINCE
        if projection < since and held(query) is not None
    ]
    if projection < _PULL_SORTS_SINCE.get(query.sort, 0):
        named.append("sort")
    return tuple(sorted(named))


def _known_facets(facets: CatalogFacets, projection: int) -> CatalogFacets:
    """*facets* with ``None`` for each list that rows of *projection* cannot give."""

    unread = [name for name, since in _PULL_FACETS_SINCE.items() if projection < since]
    if not unread:
        return facets
    known = facets.copy()
    for name in unread:
        known[name] = None
    return known


def _parse_int(value: str, maximum: int, label: str, *, zero: bool = False) -> int:
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise CatalogQueryError(f'"{label}" is a whole number')
    number = int(value)
    if str(number) != value or not (0 if zero else 1) <= number <= maximum:
        raise CatalogQueryError(f'"{label}" is outside its allowed range')
    return number


def _multi_items(params: Any) -> list[tuple[str, str]]:
    multi = getattr(params, "multi_items", None)
    if callable(multi):
        pairs = cast(Iterable[tuple[Any, Any]], multi())
        return [(str(k), str(v)) for k, v in pairs]
    if isinstance(params, Mapping):
        return [(str(k), str(v)) for k, v in params.items()]
    raise TypeError("unsupported query parameters container")


def encode_cursor(
    *,
    generation: str,
    sort: SortField,
    order: SortOrder,
    primary: str | int,
    number: int,
) -> str:
    """Encode a deterministic opaque keyset cursor."""
    return f"v1:{generation}:{sort}:{order}:{primary}:{number}"


def decode_cursor(
    raw: str,
    *,
    expected_sort: SortField,
    expected_order: SortOrder,
    expected_generation: str | None = None,
) -> KeysetCursor:
    """Validate and decode a ``v1:`` keyset cursor, checking sort, order, and generation."""
    if not raw.startswith("v1:") or len(raw) > 256:
        raise CatalogQueryError('"after" is not a valid pagination cursor')
    rest = raw[3:]
    parts = rest.split(":", 4)
    if len(parts) != 5:
        raise CatalogQueryError('"after" is not a valid pagination cursor')
    epoch, gen_str, sort_str, order_str, tail = parts
    if not _EPOCH_RE.fullmatch(epoch) or not gen_str.isascii() or not gen_str.isdecimal():
        raise CatalogQueryError('"after" has an invalid catalog generation')
    if sort_str not in _SORT_FIELDS or order_str not in _SORT_ORDERS:
        raise CatalogQueryError('"after" has an invalid sort specification')
    if ":" not in tail:
        raise CatalogQueryError('"after" is missing its row boundary')
    primary_str, number_str = tail.rsplit(":", 1)
    number = _parse_int(number_str, MAX_PULL_REQUEST_NUMBER, "after")
    generation = f"{epoch}:{gen_str}"
    sort_field: SortField = sort_str  # type: ignore[assignment]
    sort_order: SortOrder = order_str  # type: ignore[assignment]
    if sort_field != expected_sort or sort_order != expected_order:
        raise CatalogQueryError('"after" does not match the requested sort and order')
    if sort_field in ("comments", "reactions"):
        primary: str | int = _parse_int(primary_str, 10**9, "after", zero=True)
    else:
        if primary_str:
            try:
                parse_stamp(primary_str)
            except ValueError as exc:
                raise CatalogQueryError('"after" has an invalid timestamp boundary') from exc
        primary = primary_str
    if expected_generation is not None and generation != expected_generation:
        raise StaleCursorError("this pagination cursor belongs to an earlier catalog generation")
    return KeysetCursor(
        generation=generation,
        sort=sort_field,
        order=sort_order,
        primary=primary,
        number=number,
    )


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def parse_catalog_query(entity: EntityKind, query_params: Any) -> CatalogFilterQuery:
    """Strictly parse and validate query parameters for ``GET pulls`` or ``GET issues``."""
    items = _multi_items(query_params)
    allowed = _PULL_PARAMS if entity == "pull" else _ISSUE_PARAMS
    singles: dict[str, str] = {}
    labels: list[str] = []
    seen_labels: set[str] = set()

    for key, value in items:
        if key not in allowed:
            raise CatalogQueryError(f'unknown query parameter "{key}"')
        if key == "label":
            cleaned = value.strip()
            if (
                not cleaned
                or _has_control_chars(cleaned)
                or len(cleaned.encode("utf-8")) > MAX_LABEL_BYTES
            ):
                raise CatalogQueryError('"label" must be a non-empty label name')
            folded = cleaned.casefold()
            if folded not in seen_labels:
                if len(labels) >= MAX_LABELS_FILTER:
                    raise CatalogQueryError(f'at most {MAX_LABELS_FILTER} "label" filters allowed')
                seen_labels.add(folded)
                labels.append(cleaned)
            continue
        if key in singles:
            raise CatalogQueryError(f'"{key}" may only be specified once')
        singles[key] = value

    raw_mode = singles.get("mode")
    if raw_mode is None:
        # Preserve legacy Quick Search on ``GET /api/plugin/github/pulls?q=...`` (and
        # ``?state=...&q=...``) when no window/filter/sort parameter is supplied.
        mode: QueryMode = (
            "quick"
            if entity == "pull" and "q" in singles and set(singles) <= {"q", "state"} and not labels
            else "window"
        )
    elif raw_mode in ("window", "quick"):
        mode = raw_mode  # type: ignore[assignment]
    else:
        raise CatalogQueryError('"mode" must be "window" or "quick"')

    raw_q = singles.get("q")
    q: str | None = None
    if raw_q is not None:
        stripped_q = raw_q.strip()
        if len(raw_q) > MAX_QUERY_CHARS or not stripped_q:
            raise CatalogQueryError(f'"q" must contain 1 to {MAX_QUERY_CHARS} characters')
        q = stripped_q

    if mode == "quick":
        if q is None:
            raise CatalogQueryError('"mode=quick" requires "q"')
        allowed_quick = {"mode", "q"} | (
            {"state"} if entity == "pull" and raw_mode is None else set()
        )
        if set(singles) - allowed_quick or labels:
            raise CatalogQueryError('"mode=quick" accepts only "q" and "mode"')
        if "state" in singles and singles["state"] not in PULL_LIST_NAMES:
            raise CatalogQueryError('"state" is all, open, or closed')
        return CatalogFilterQuery(
            entity=entity,
            state="all",
            q=q,
            sort="updated" if entity == "pull" else "created",
            order="desc",
            limit=DEFAULT_LIMIT,
            mode="quick",
        )

    raw_state = singles.get("state", "open")
    if raw_state not in PULL_LIST_NAMES:
        raise CatalogQueryError('"state" is all, open, or closed')
    state: PullListName = raw_state  # type: ignore[assignment]

    substate = singles.get("substate")
    if substate is not None:
        valid_substates = _PULL_SUBSTATES if entity == "pull" else _ISSUE_SUBSTATES
        if substate not in valid_substates:
            names = ", ".join(sorted(valid_substates))
            raise CatalogQueryError(f'"substate" must be one of {names}')

    author = singles.get("author")
    if author is not None:
        author = author.strip()
        if not _LOGIN_RE.fullmatch(author):
            raise CatalogQueryError('"author" must be a valid GitHub login')

    assignee = singles.get("assignee")
    if assignee is not None:
        assignee = assignee.strip()
        if assignee.lower() == "none":
            assignee = "none"
        elif not _LOGIN_RE.fullmatch(assignee):
            raise CatalogQueryError('"assignee" must be a valid GitHub login or "none"')

    milestone = singles.get("milestone")
    if milestone is not None:
        milestone = milestone.strip()
        if not milestone or _has_control_chars(milestone) or len(milestone) > MAX_MILESTONE_CHARS:
            raise CatalogQueryError('"milestone" must be a non-empty milestone title or "none"')
        if milestone.lower() == "none":
            milestone = "none"

    issue_type = singles.get("type")
    if issue_type is not None:
        issue_type = issue_type.strip()
        if (
            not issue_type
            or _has_control_chars(issue_type)
            or len(issue_type) > MAX_ISSUE_TYPE_CHARS
        ):
            raise CatalogQueryError('"type" must be a non-empty issue type name or "none"')
        if issue_type.lower() == "none":
            issue_type = "none"

    raw_review = singles.get("review")
    review: ReviewDecision | None = None
    if raw_review is not None:
        if raw_review not in _REVIEW_DECISIONS:
            raise CatalogQueryError(
                '"review" must be "approved", "changes_requested", or "review_required"'
            )
        review = raw_review  # type: ignore[assignment]

    default_sort: SortField = "updated" if entity == "pull" else "created"
    raw_sort = singles.get("sort", default_sort)
    if raw_sort not in _SORT_FIELDS:
        raise CatalogQueryError('"sort" must be "updated", "created", "comments", or "reactions"')
    sort: SortField = raw_sort  # type: ignore[assignment]

    raw_order = singles.get("order", "desc")
    if raw_order not in _SORT_ORDERS:
        raise CatalogQueryError('"order" must be "desc" or "asc"')
    order: SortOrder = raw_order  # type: ignore[assignment]

    limit = _parse_int(singles.get("limit", str(DEFAULT_LIMIT)), MAX_WINDOW, "limit", zero=True)

    raw_at = singles.get("at")
    at = _parse_int(raw_at, MAX_PULL_REQUEST_NUMBER, "at") if raw_at is not None else None

    raw_after = singles.get("after")
    if at is not None:
        if raw_after is not None or state != "all":
            raise CatalogQueryError('"at" requires state=all and no "after"')
        if (
            substate is not None
            or q is not None
            or author is not None
            or labels
            or assignee is not None
            or milestone is not None
            or review is not None
            or sort != "updated"
            or order != "desc"
        ):
            raise CatalogQueryError('"at" cannot be combined with filters or custom sort')

    if raw_after is not None:
        if raw_after.startswith("v1:"):
            decode_cursor(raw_after, expected_sort=sort, expected_order=order)
        elif entity == "pull" and sort == "updated" and order == "desc":
            _parse_int(raw_after, MAX_PULL_REQUEST_NUMBER, "after")
        else:
            raise CatalogQueryError('"after" is not a valid pagination cursor')

    return CatalogFilterQuery(
        entity=entity,
        state=state,
        substate=substate,
        q=q,
        author=author,
        labels=tuple(labels),
        assignee=assignee,
        milestone=milestone,
        issue_type=issue_type,
        review=review,
        sort=sort,
        order=order,
        limit=limit,
        after=raw_after,
        at=at,
        mode="window",
    )


# ── Bounded warm cache for catalog facets ─────────────────────────────────────


type _FacetCacheKey = tuple[
    int, int, str, object | None, EntityKind, str, int, int, tuple[str, str]
]


@dataclass(frozen=True, slots=True)
class _FacetCacheEntry:
    source_key: tuple[int, int, str]
    home_str: str
    scope: CacheUseScope
    version: tuple[str, int, int, tuple[str, str]]
    facets: CatalogFacets


class _FacetCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: OrderedDict[_FacetCacheKey, _FacetCacheEntry] = OrderedDict()

    def get(self, key: _FacetCacheKey) -> CatalogFacets | None:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            self._items.move_to_end(key)
            return _copy_facets(entry.facets)

    def put(self, key: _FacetCacheKey, facets: CatalogFacets, *, home_str: str) -> None:
        source_key = (key[0], key[1], key[2])
        version = (key[5], key[6], key[7], key[8])
        scope = current_cache_use_scope()
        with self._lock:
            stale = [
                k
                for k, entry in self._items.items()
                if entry.source_key == source_key and k[4] == key[4] and entry.version != version
            ]
            for k in stale:
                self._items.pop(k, None)
            self._items.pop(key, None)
            self._items[key] = _FacetCacheEntry(
                source_key=source_key,
                home_str=home_str,
                scope=scope,
                version=version,
                facets=_copy_facets(facets),
            )
            while len(self._items) > _FACET_CACHE_MAX_ENTRIES:
                self._items.popitem(last=False)

    def clear_source(self, home: str | Path, slug: str) -> None:
        home_str = str(home)
        home_id = _home_identity(Path(home))
        with self._lock:
            targets = [
                key
                for key, entry in self._items.items()
                if entry.source_key[2] == slug
                and (
                    entry.home_str == home_str
                    or (
                        home_id is not None
                        and (entry.source_key[0], entry.source_key[1]) == home_id
                    )
                )
            ]
            for key in targets:
                self._items.pop(key, None)

    def on_scope_close(
        self, scope: CacheUseScope, released_roots: tuple[tuple[int, int], ...]
    ) -> None:
        released = set(released_roots)
        with self._lock:
            targets = [
                key
                for key, entry in self._items.items()
                if (entry.source_key[0], entry.source_key[1]) in released or entry.scope is scope
            ]
            for key in targets:
                self._items.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def after_fork_in_child(self) -> None:
        self._items = OrderedDict()
        self._lock = threading.Lock()


def _home_identity(home: Path) -> tuple[int, int] | None:
    try:
        info = os.lstat(home)
    except OSError:
        return None
    return (info.st_dev, info.st_ino)


def _copy_facets(facets: CatalogFacets) -> CatalogFacets:
    # The cache holds what was computed from the rows; ``None`` is written by
    # :func:`_known_facets` for one catalog's answer, after this copy.
    copied: CatalogFacets = {
        "authors": list(facets.get("authors", ())),
        "labels": [dict(item) for item in facets.get("labels", ())],  # type: ignore[misc]
        "assignees": list(facets.get("assignees") or ()),
        "milestones": list(facets.get("milestones") or ()),
    }
    if "types" in facets:
        copied["types"] = [dict(item) for item in facets["types"]]  # type: ignore[misc]
    return copied


def empty_facets(entity: EntityKind) -> CatalogFacets:
    base: CatalogFacets = {
        "authors": [],
        "labels": [],
        "assignees": [],
        "milestones": [],
    }
    if entity == "issue":
        base["types"] = []
    return base


_FACET_CACHE: Final = _FacetCache()
register_scope_close_callback(_FACET_CACHE.on_scope_close)
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_FACET_CACHE.after_fork_in_child)


def clear_facet_cache() -> None:
    _FACET_CACHE.clear()


def _clear_caches_for_source(home: str, slug: str) -> None:
    _FACET_CACHE.clear_source(home, slug)


def _repo_metadata_key(db: sqlite3.Connection, source: str, version: int) -> tuple[str, str]:
    if version < 7:
        return ("", "")
    row = db.execute(
        "SELECT reader, revision FROM repo_metadata WHERE source = ? "
        "ORDER BY observed_at DESC, rowid DESC LIMIT 1",
        (source,),
    ).fetchone()
    if row is None:
        return ("", "")
    return (str(row[0] or ""), str(row[1] or ""))


def _repo_metadata_standing(db: sqlite3.Connection, source: str, version: int) -> Any | None:
    if version < 7:
        return None
    from metabrowser.builtin_plugins.github.repo_metadata import RepoMetadataPayload

    row = db.execute(
        "SELECT payload_json FROM repo_metadata WHERE source = ? "
        "ORDER BY observed_at DESC, rowid DESC LIMIT 1",
        (source,),
    ).fetchone()
    if row is None or not isinstance(row[0], str) or not row[0]:
        return None
    try:
        payload = RepoMetadataPayload.model_validate_json(row[0])
    except ValueError:
        return None
    return payload.repository.standing


def compute_facets(
    db: sqlite3.Connection,
    *,
    entity: EntityKind,
    source: str,
    user_version: int,
) -> CatalogFacets:
    """Compute bounded distinct facets inside an already-open read-only SQLite snapshot."""
    table = "pulls" if entity == "pull" else "issues"
    if entity == "issue" and user_version < 9:
        return empty_facets(entity)

    standing = _repo_metadata_standing(db, source, user_version)

    author_counts: Counter[str] = Counter()
    author_display: dict[str, str] = {}
    if user_version >= 6:
        authors = [
            str(row[0])
            for row in db.execute(
                f"SELECT author FROM {table} WHERE author <> '' "
                "GROUP BY author COLLATE NOCASE "
                "ORDER BY COUNT(*) DESC, author COLLATE NOCASE ASC LIMIT ?",
                (_MAX_FACET_AUTHORS,),
            ).fetchall()
        ]
    else:
        authors = []

    milestone_counts: Counter[str] = Counter()
    milestone_display: dict[str, str] = {}
    if user_version >= 9:
        for raw_ms, count in db.execute(
            f"SELECT milestone, COUNT(*) FROM {table} WHERE milestone <> '' "
            "GROUP BY milestone COLLATE NOCASE "
            "ORDER BY COUNT(*) DESC, milestone COLLATE NOCASE ASC LIMIT ?",
            (_MAX_FACET_MILESTONES,),
        ).fetchall():
            title = str(raw_ms)
            key = title.casefold()
            milestone_counts[key] += int(count)
            milestone_display.setdefault(key, title)
    if standing is not None:
        for ms in standing.milestones:
            key = ms.title.casefold()
            milestone_display.setdefault(key, ms.title)
            milestone_counts.setdefault(key, 0)

    label_counts: Counter[str] = Counter()
    label_meta: dict[str, LabelFacet] = {}
    assignee_counts: Counter[str] = Counter()
    assignee_display: dict[str, str] = {}
    body_filter = " WHERE labels_text <> '' OR assignees_text <> ''" if user_version >= 9 else ""
    for (body,) in db.execute(
        f"SELECT body FROM {table}{body_filter} ORDER BY updated_at DESC, number DESC LIMIT ?",
        (_MAX_FACET_SCAN_ROWS,),
    ):
        try:
            parsed = json.loads(body)
        except ValueError:
            continue
        if not isinstance(parsed, dict):
            continue
        if user_version < 6:
            raw_author = parsed.get("author")
            if isinstance(raw_author, str) and _LOGIN_RE.fullmatch(raw_author):
                akey = raw_author.casefold()
                author_counts[akey] += 1
                author_display.setdefault(akey, raw_author)
        if user_version < 9:
            raw_milestone = parsed.get("milestone")
            if isinstance(raw_milestone, dict):
                raw_title = raw_milestone.get("title")
                if isinstance(raw_title, str):
                    title = cut_escaped(raw_title.strip(), MAX_MILESTONE_CHARS)[0]
                    if title:
                        mkey = title.casefold()
                        milestone_counts[mkey] += 1
                        milestone_display.setdefault(mkey, title)
        raw_labels = parsed.get("labels")
        if isinstance(raw_labels, list):
            for entry in raw_labels:
                if isinstance(entry, str) and entry:
                    raw_name = entry
                    color: str | None = None
                    description: str | None = None
                elif (
                    isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]
                ):
                    raw_name = entry["name"]
                    raw_c = entry.get("color")
                    color = label_color(raw_c) if raw_c is not None else None
                    raw_d = entry.get("description")
                    parsed_desc = label_description(raw_d) if raw_d is not None else None
                    description = cut_escaped(parsed_desc, 512)[0] if parsed_desc else None
                else:
                    continue
                name = cut_escaped(raw_name, MAX_ROW_LABEL_BYTES)[0]
                if not name:
                    continue
                key = name.casefold()
                label_counts[key] += 1
                existing = label_meta.get(key)
                if existing is None:
                    label_meta[key] = {"name": name, "color": color, "description": description}
                elif existing["color"] is None and color is not None:
                    label_meta[key] = {
                        "name": existing["name"],
                        "color": color,
                        "description": existing["description"] or description,
                    }
        raw_assignees = parsed.get("assignees")
        if isinstance(raw_assignees, list):
            for entry in raw_assignees:
                if not isinstance(entry, dict):
                    continue
                login = entry.get("login")
                if isinstance(login, str) and _LOGIN_RE.fullmatch(login):
                    key = login.casefold()
                    assignee_counts[key] += 1
                    assignee_display.setdefault(key, login)

    if user_version < 6:
        authors = [
            author_display[key]
            for key, _ in sorted(author_counts.items(), key=lambda pair: (-pair[1], pair[0]))[
                :_MAX_FACET_AUTHORS
            ]
        ]
    milestones = [
        milestone_display[key]
        for key, _ in sorted(milestone_counts.items(), key=lambda pair: (-pair[1], pair[0]))[
            :_MAX_FACET_MILESTONES
        ]
    ]

    labels = [
        label_meta[key]
        for key, _ in sorted(label_counts.items(), key=lambda pair: (-pair[1], pair[0]))[
            :_MAX_FACET_LABELS
        ]
    ]
    assignees = [
        assignee_display[key]
        for key, _ in sorted(assignee_counts.items(), key=lambda pair: (-pair[1], pair[0]))[
            :_MAX_FACET_ASSIGNEES
        ]
    ]

    result: CatalogFacets = {
        "authors": authors,
        "labels": labels,
        "assignees": assignees,
        "milestones": milestones,
    }

    if entity == "issue":
        type_counts: Counter[str] = Counter()
        type_meta: dict[str, IssueTypeFacet] = {}
        if standing is not None:
            for item in standing.issue_types:
                key = item.name.casefold()
                type_meta[key] = {
                    "name": item.name,
                    "color": item.color,
                    "description": item.description,
                }
                type_counts.setdefault(key, 0)
        for raw_type, count in db.execute(
            "SELECT issue_type, COUNT(*) FROM issues WHERE issue_type <> '' "
            "GROUP BY issue_type COLLATE NOCASE "
            "ORDER BY COUNT(*) DESC, issue_type COLLATE NOCASE ASC LIMIT ?",
            (_MAX_FACET_TYPES,),
        ).fetchall():
            name = str(raw_type)
            key = name.casefold()
            type_counts[key] += int(count)
            type_meta.setdefault(key, {"name": name, "color": None, "description": None})
        result["types"] = [
            type_meta[key]
            for key, _ in sorted(type_counts.items(), key=lambda pair: (-pair[1], pair[0]))[
                :_MAX_FACET_TYPES
            ]
        ]

    return result


def _get_or_compute_facets(
    db: sqlite3.Connection,
    *,
    home: Path,
    slug: str,
    entity: EntityKind,
    source: str,
    epoch: str,
    revision: int,
    user_version: int,
) -> CatalogFacets:
    home_id = _home_identity(home)
    lease_epoch = cache_use_epoch(home)
    meta_key = _repo_metadata_key(db, source, user_version)
    cache_key: _FacetCacheKey | None = None
    if home_id is not None:
        cache_key = (
            home_id[0],
            home_id[1],
            slug,
            lease_epoch,
            entity,
            epoch,
            revision,
            user_version,
            meta_key,
        )
        cached = _FACET_CACHE.get(cache_key)
        if cached is not None:
            return cached
    computed = compute_facets(db, entity=entity, source=source, user_version=user_version)
    if cache_key is not None:
        _FACET_CACHE.put(cache_key, computed, home_str=str(home))
    return computed


# ── SQL predicate builder and deterministic keyset execution ──────────────────


def _is_fts_token_char(ch: str) -> bool:
    category = unicodedata.category(ch)
    return bool(category) and category[0] in ("L", "N", "M")


def _fts5_match_expr(text: str) -> str | None:
    tokens: list[str] = []
    for raw_term in text.split():
        buf: list[str] = []
        for ch in raw_term:
            if _is_fts_token_char(ch):
                buf.append(ch)
            elif buf:
                tokens.append("".join(buf))
                buf.clear()
        if buf:
            tokens.append("".join(buf))
    unique = tuple(dict.fromkeys(tokens))[:_FTS_MAX_SQL_TERMS]
    if not unique:
        return None
    return " ".join('"' + token.replace('"', '""') + '"*' for token in unique)


def _escape_like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _build_where(
    query: CatalogFilterQuery, *, use_fts: bool
) -> tuple[list[str], list[object], bool]:
    clauses: list[str] = []
    params: list[object] = []
    used_fts = False

    if query.state != "all":
        clauses.append("t.state = ?")
        params.append(query.state)

    if query.substate is not None:
        if query.entity == "pull":
            if query.substate == "draft":
                clauses.append("t.state = 'open' AND t.draft = 1")
            elif query.substate == "ready":
                clauses.append("t.state = 'open' AND t.draft = 0")
            elif query.substate == "merged":
                clauses.append("t.merged_at IS NOT NULL")
            elif query.substate == "unmerged":
                clauses.append("t.state = 'closed' AND t.merged_at IS NULL")
        elif query.substate == "completed":
            clauses.append(
                "t.state = 'closed' AND (t.state_reason IS NULL "
                "OR t.state_reason NOT IN ('not_planned', 'duplicate'))"
            )
        elif query.substate == "not_planned":
            clauses.append("t.state = 'closed' AND t.state_reason IN ('not_planned', 'duplicate')")

    if query.author is not None:
        clauses.append("t.author = ? COLLATE NOCASE")
        params.append(query.author)

    for label in query.labels:
        clauses.append("INSTR(t.labels_text, ?) > 0")
        params.append(f"\n{label.lower()}\n")

    if query.assignee is not None:
        if query.assignee == "none":
            clauses.append("t.assignees_text = ''")
        else:
            clauses.append("INSTR(t.assignees_text, ?) > 0")
            params.append(f"\n{query.assignee.lower()}\n")

    if query.milestone is not None:
        if query.milestone == "none":
            clauses.append("t.milestone = ''")
        else:
            clauses.append("t.milestone = ? COLLATE NOCASE")
            params.append(query.milestone)

    if query.issue_type is not None:
        if query.issue_type == "none":
            clauses.append("t.issue_type = ''")
        else:
            clauses.append("t.issue_type = ? COLLATE NOCASE")
            params.append(query.issue_type)

    if query.review is not None:
        clauses.append("t.review_decision = ?")
        params.append(query.review)

    if query.q is not None:
        raw_q = query.q
        if raw_q.startswith("#") and raw_q[1:].isascii() and raw_q[1:].isdecimal():
            num = int(raw_q[1:])
            if num <= MAX_PULL_REQUEST_NUMBER:
                clauses.append("t.number = ?")
                params.append(num)
            else:
                clauses.append("0")
        elif raw_q.isascii() and raw_q.isdecimal() and int(raw_q) <= MAX_PULL_REQUEST_NUMBER:
            num = int(raw_q)
            clauses.append("(t.number = ? OR t.title LIKE ? ESCAPE '\\')")
            params.extend((num, _escape_like(raw_q)))
        else:
            fts_expr = _fts5_match_expr(raw_q) if use_fts else None
            if fts_expr is not None:
                fts_table = "pulls_fts" if query.entity == "pull" else "issues_fts"
                clauses.append(
                    f"t.number IN (SELECT rowid FROM {fts_table} WHERE {fts_table} MATCH ?)"
                )
                params.append(fts_expr)
                used_fts = True
            else:
                for term in raw_q.split()[:8]:
                    clauses.append("t.title LIKE ? ESCAPE '\\'")
                    params.append(_escape_like(term))

    return clauses, params, used_fts


def _cursor_generation(state: CatalogState | IssueCatalogState, query: CatalogFilterQuery) -> str:
    """Return the cursor generation token for *query*.

    ``state.generation(query.state)`` only advances when a write touches the cached
    ``updated_at DESC`` prefix. Non-default sorts/orders can receive older backfilled rows
    ahead of an active cursor, so they pin the cursor to ``(epoch, revision)`` instead.
    """
    if query.sort == "updated" and query.order == "desc":
        return state.generation(query.state)
    return f"{state.epoch}:{state.revision}"


def _copy_issue_wire_row(row: dict[str, Any]) -> dict[str, Any]:
    milestone = row.get("milestone")
    issue_type = row.get("issue_type")
    sub_issues = row.get("sub_issues")
    return row | {
        "actor": None if row["actor"] is None else dict(row["actor"]),
        "labels": [dict(label) for label in row["labels"]],
        "assignees": [dict(assignee) for assignee in row.get("assignees", ())],
        "milestone": None if milestone is None else dict(milestone),
        "issue_type": None if issue_type is None else dict(issue_type),
        "sub_issues": None if sub_issues is None else dict(sub_issues),
    }


def _execute_window(
    db: sqlite3.Connection,
    *,
    query: CatalogFilterQuery,
    generation: str,
    total_unfiltered: int,
) -> tuple[list[tuple[object, int, str]], str | int | None, int]:
    """Run one deterministic filtered/sorted keyset page inside an open snapshot."""
    table = "pulls" if query.entity == "pull" else "issues"
    primary_col = _SORT_COLUMNS[query.sort]
    direction = "DESC" if query.order == "desc" else "ASC"
    cmp_op = "<" if query.order == "desc" else ">"

    use_fts = query.q is not None
    clauses, params, used_fts = _build_where(query, use_fts=use_fts)
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    if query.has_filters:
        (matched,) = db.execute(f"SELECT COUNT(*) FROM {table} t{where_sql}", params).fetchone()
        # If FTS5 yielded zero matches (e.g., mid-word substring or punctuation query),
        # fall back to bounded scalar title LIKE so in-list search never misses substrings.
        if matched == 0 and query.q is not None and used_fts:
            clauses, params, _ = _build_where(query, use_fts=False)
            where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
            (matched,) = db.execute(f"SELECT COUNT(*) FROM {table} t{where_sql}", params).fetchone()
    else:
        matched = total_unfiltered

    # Resolve cursor boundary (either v1 keyset cursor or legacy integer PR cursor).
    boundary: tuple[object, int] | None = None
    if query.after is not None:
        if query.after.startswith("v1:"):
            parsed_cursor = decode_cursor(
                query.after,
                expected_sort=query.sort,
                expected_order=query.order,
                expected_generation=generation,
            )
            boundary = (parsed_cursor.primary, parsed_cursor.number)
        else:
            legacy_num = query.legacy_after_number()
            assert legacy_num is not None
            row = db.execute(
                f"SELECT {primary_col} FROM {table} WHERE number = ?", (legacy_num,)
            ).fetchone()
            if row is None:
                return [], None, int(matched)
            boundary = (row[0], legacy_num)

    if query.limit == 0 or matched == 0:
        return [], None, int(matched)

    take = query.limit + 1
    found: list[tuple[object, int, str]] = []
    base_select = f"SELECT t.{primary_col}, t.number, t.body FROM {table} t"

    if boundary is not None:
        b_primary, b_number = boundary
        same_clauses = [*clauses, f"t.{primary_col} = ?", f"t.number {cmp_op} ?"]
        same_sql = " WHERE " + " AND ".join(same_clauses)
        found.extend(
            db.execute(
                f"{base_select}{same_sql} ORDER BY t.number {direction} LIMIT ?",
                (*params, b_primary, b_number, take),
            ).fetchall()
        )
        remaining = take - len(found)
        if remaining > 0:
            next_clauses = [*clauses, f"t.{primary_col} {cmp_op} ?"]
            next_sql = " WHERE " + " AND ".join(next_clauses)
            found.extend(
                db.execute(
                    f"{base_select}{next_sql} "
                    f"ORDER BY t.{primary_col} {direction}, t.number {direction} LIMIT ?",
                    (*params, b_primary, remaining),
                ).fetchall()
            )
    else:
        found.extend(
            db.execute(
                f"{base_select}{where_sql} "
                f"ORDER BY t.{primary_col} {direction}, t.number {direction} LIMIT ?",
                (*params, take),
            ).fetchall()
        )

    page = found[: query.limit]
    has_more = len(found) > query.limit and bool(page)
    next_after: str | int | None = None
    if has_more:
        last_primary, last_number, _ = page[-1]
        if query.is_legacy_pull_window:
            next_after = int(last_number)
        else:
            next_after = encode_cursor(
                generation=generation,
                sort=query.sort,
                order=query.order,
                primary=last_primary if isinstance(last_primary, int) else str(last_primary),
                number=int(last_number),
            )
    return page, next_after, int(matched)


def query_pulls_catalog(
    home: Path,
    slug: str,
    source: str,
    query: CatalogFilterQuery,
) -> tuple[CatalogState | None, CatalogQueryResult | UnansweredQuery | None]:
    """Execute one filtered/sorted Pull Requests catalog window strictly read-only.

    A query of a field the catalog's rows do not hold yet, in a catalog an earlier
    version filled, is :class:`UnansweredQuery` and reads no row. Every other query of
    that catalog is answered as from any, since its list is whole.
    """

    def run(
        db: sqlite3.Connection, user_version: int, state: CatalogState | None
    ) -> tuple[CatalogState | None, CatalogQueryResult | UnansweredQuery | None]:
        if state is None or state.source != source:
            return None, None
        # Un-upgraded v1-v8 catalogs lack v9 pulls columns (`created_at`, `labels_text`,
        # `comments_count`, `reactions_count`, `milestone`, `review_decision`, `assignees_text`).
        # Return ``(None, None)`` before computing facets so ``pull_list_route.read_catalog_window``
        # triggers an automatic in-place ``upgrade_catalog`` when writable (or cleanly stays
        # absent if read-only), instead of wasting work or answering ``200 OK`` with ``rows=[]``.
        if query.at is None and user_version < 9 and not query.is_legacy_pull_window:
            return None, None
        facets = (
            _get_or_compute_facets(
                db,
                home=home,
                slug=slug,
                entity="pull",
                source=source,
                epoch=state.epoch,
                revision=state.revision,
                user_version=user_version,
            )
            if query.limit > 0
            else None
        )
        if facets is not None:
            facets = _known_facets(facets, state.rows_projection)
        if query.at is not None:
            found = db.execute(
                "SELECT updated_at, body FROM pulls WHERE number = ?", (query.at,)
            ).fetchone()
            if found is None:
                return state, CatalogQueryResult(
                    rows=[],
                    next_after=None,
                    matched=state.cached["all"],
                    facets=facets,
                    position=None,
                )
            row = PullListRow.model_validate_json(found[1])
            (position,) = db.execute(
                "SELECT COUNT(*) FROM (SELECT 1 FROM pulls WHERE updated_at > ? "
                "UNION ALL SELECT 1 FROM pulls WHERE updated_at = ? AND number > ? LIMIT ?)",
                (found[0], found[0], query.at, query.limit),
            ).fetchone()
            return state, CatalogQueryResult(
                rows=[project_pull_list_row(row)],
                next_after=None,
                matched=state.cached["all"],
                facets=facets,
                position=int(position),
            )

        unknown = unanswered(query, state.rows_projection)
        if unknown:
            return state, UnansweredQuery(unknown, facets)
        generation = _cursor_generation(state, query)
        overlay_key = None
        if not query.has_filters and query.limit > 0:
            home_id = _home_identity(home)
            if home_id is not None:
                overlay_key = (
                    home_id[0],
                    home_id[1],
                    slug,
                    cache_use_epoch(home),
                    state.epoch,
                    state.revision,
                    (
                        "query_window",
                        source,
                        query.state,
                        query.sort,
                        query.order,
                        query.after,
                        query.limit,
                    ),
                )
                cached = pull_catalog._WARM_OVERLAY.get(overlay_key)  # pyright: ignore[reportPrivateUsage]
                if isinstance(cached, tuple) and len(cached) == 3:
                    cached_rows, cached_next, cached_matched = cached
                    return state, CatalogQueryResult(
                        rows=[pull_catalog._copy_wire_row(r) for r in cached_rows],  # pyright: ignore[reportPrivateUsage]
                        next_after=cached_next,
                        matched=int(cached_matched),
                        facets=facets,
                    )

        page, next_after, matched = _execute_window(
            db,
            query=query,
            generation=generation,
            total_unfiltered=state.cached[query.state],
        )
        rows = [project_pull_list_row(PullListRow.model_validate_json(body)) for _, _, body in page]
        if overlay_key is not None:
            pull_catalog._WARM_OVERLAY.put(  # pyright: ignore[reportPrivateUsage]
                overlay_key,
                (tuple(pull_catalog._copy_wire_row(r) for r in rows), next_after, matched),  # pyright: ignore[reportPrivateUsage]
                home_str=str(home),
                row_count=len(rows),
            )
        return state, CatalogQueryResult(
            rows=rows,
            next_after=next_after,
            matched=matched,
            facets=facets,
        )

    return catalog_read_snapshot(
        home,
        slug,
        run,
        default=(None, None),
        strict=False,
        read_opcodes=_FILTER_READ_OPCODES,
    )


def query_issues_catalog(
    home: Path,
    slug: str,
    source: str,
    query: CatalogFilterQuery,
) -> tuple[IssueCatalogState | None, CatalogQueryResult | None]:
    """Execute one filtered/sorted Issues catalog window strictly read-only."""

    def run(db: sqlite3.Connection) -> tuple[IssueCatalogState | None, CatalogQueryResult | None]:
        state = select_issue_catalog(db)
        if state is None or state.source != source:
            return None, None
        facets = (
            _get_or_compute_facets(
                db,
                home=home,
                slug=slug,
                entity="issue",
                source=source,
                epoch=state.epoch,
                revision=state.revision,
                user_version=9,
            )
            if query.limit > 0
            else None
        )
        generation = _cursor_generation(state, query)
        overlay_key = None
        if not query.has_filters and query.limit > 0:
            home_id = _home_identity(home)
            if home_id is not None:
                overlay_key = (
                    home_id[0],
                    home_id[1],
                    slug,
                    cache_use_epoch(home),
                    state.epoch,
                    state.revision,
                    (
                        "query_window",
                        source,
                        query.state,
                        query.sort,
                        query.order,
                        query.after,
                        query.limit,
                    ),
                )
                cached = issue_catalog._ISSUE_WARM_OVERLAY.get(overlay_key)  # pyright: ignore[reportPrivateUsage]
                if isinstance(cached, tuple) and len(cached) == 3:
                    cached_rows, cached_next, cached_matched = cached
                    return state, CatalogQueryResult(
                        rows=[_copy_issue_wire_row(r) for r in cached_rows],
                        next_after=cached_next,
                        matched=int(cached_matched),
                        facets=facets,
                    )

        page, next_after, matched = _execute_window(
            db,
            query=query,
            generation=generation,
            total_unfiltered=state.cached[query.state],
        )
        rows = [
            project_issue_list_row(IssueListRow.model_validate_json(body)) for _, _, body in page
        ]
        if overlay_key is not None:
            issue_catalog._ISSUE_WARM_OVERLAY.put(  # pyright: ignore[reportPrivateUsage]
                overlay_key,
                (tuple(_copy_issue_wire_row(r) for r in rows), next_after, matched),
                home_str=str(home),
                row_count=len(rows),
            )
        return state, CatalogQueryResult(
            rows=rows,
            next_after=next_after,
            matched=matched,
            facets=facets,
        )

    return catalog_read_v9(
        home,
        slug,
        run,
        default=(None, None),
        strict=False,
        read_opcodes=_FILTER_READ_OPCODES,
    )


__all__ = [
    "CatalogFacets",
    "CatalogFilterQuery",
    "CatalogQueryError",
    "CatalogQueryResult",
    "DEFAULT_LIMIT",
    "EntityKind",
    "IssueTypeFacet",
    "KeysetCursor",
    "LabelFacet",
    "MAX_LABELS_FILTER",
    "MAX_QUERY_CHARS",
    "QueryMode",
    "SortField",
    "SortOrder",
    "StaleCursorError",
    "UnansweredQuery",
    "clear_facet_cache",
    "compute_facets",
    "decode_cursor",
    "empty_facets",
    "encode_cursor",
    "parse_catalog_query",
    "query_issues_catalog",
    "query_pulls_catalog",
    "unanswered",
]
