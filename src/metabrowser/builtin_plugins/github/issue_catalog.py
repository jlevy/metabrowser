"""Decoupled GitHub Issues catalog over ``issues``, ``issues_fts``, and ``repo_ops``.

Persists issue rows and their trigger-free external-content FTS5 index inside the shared
per-source provider-store WAL database (``source_pulls_catalog(slug)``, ``CATALOG_SCHEMA = 9``)
while storing its checkpoint in ``repo_ops`` under key ``"issue_checkpoint"``. Committing
an issue page never touches ``checkpoint`` or bumps pull-request ``checkpoint.revision``,
so Pulls windows and warm overlays remain untouched.

Every ``GET`` read opens the WAL database strictly read-only with zero filesystem side
effects across all four WAL states, returning absent/default cleanly on un-upgraded
v1–v8 catalogs.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import unicodedata
import uuid
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal, Self, TypedDict

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from metabrowser.builtin_plugins.github import provider_format
from metabrowser.builtin_plugins.github.issue_list import (
    IssueListRow,
    project_issue_list_row,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    MAX_WINDOW,
    PAGE_SIZE,
    POST_BACKFILL_VACUUM_MIN_ROWS,
    CatalogRefreshTiming,
    CatalogVacuumRecord,
    catalog_read_v9,
    catalog_write_tx,
    encode_sentinel_terms,
    read_repo_op,
    select_repo_op,
    update_repo_op,
    upsert_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository, parse_stamp
from metabrowser.cache.local_sqlite import (
    DEFAULT_CACHE_KIB,
    LOCAL_SQLITE_POOL,
    DirLockTimeoutError,
)
from metabrowser.cache.paths import (
    MAX_PULL_REQUEST_NUMBER,
    PULL_LIST_NAMES,
    PullListName,
    source_pulls_catalog,
)
from metabrowser.home import PrivateStorageError
from metabrowser.objects.common import IssueState, IssueStateReason
from metabrowser.storage_lease import (
    CacheUseScope,
    cache_use_epoch,
    current_cache_use_scope,
    register_scope_close_callback,
)

log = logging.getLogger(__name__)

ISSUE_CHECKPOINT_SCHEMA: Final = provider_format.ISSUE_CHECKPOINT_SCHEMA
ISSUE_CATALOG_PROJECTION: Final = provider_format.ISSUE_CATALOG_PROJECTION
ISSUE_CHECKPOINT_OP_KEY: Final = "issue_checkpoint"
ISSUE_CATALOG_TIMING_OP_KEY: Final = "issue_catalog_timing"
ISSUE_CATALOG_VACUUM_OP_KEY: Final = "issue_catalog_vacuum"

# Quick Search top-N completions and bounded fallback scan matching pull_catalog.py.
_SEARCH_RESULT_LIMIT: Final = 12
_SEARCH_MAX_SQL_TERMS: Final = 16
_SEARCH_MAX_LIKE_SQL_TERMS: Final = 8
ISSUES_SEARCH_SCAN_ROWS: Final = 50_000
_SEARCH_READ_OPCODES: Final = 1_500_000

_WARM_OVERLAY_MAX_ENTRIES: Final = 64
_WARM_OVERLAY_MAX_ROWS: Final = 100_000
_CATALOG_VALUE_MAX_BYTES: Final = 160 * 1024


class IssueCatalogState(BaseModel):
    """Constant-size Issues catalog checkpoint stored in ``repo_ops('issue_checkpoint')``."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = ISSUE_CHECKPOINT_SCHEMA
    projection_version: int = Field(
        default=ISSUE_CATALOG_PROJECTION, ge=0, le=ISSUE_CATALOG_PROJECTION
    )
    source: str
    repository_id: str
    reader: str
    has_issues_enabled: bool = True
    epoch: str = Field(default_factory=lambda: uuid.uuid4().hex)
    revision: int = 0
    generations: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    totals: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    cached: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    cursors: dict[str, str | None] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES))
    covered: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    done: dict[str, bool] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, False))
    backfill_cursor: str | None = None
    backfill_capped: bool = False
    prefix_heads: dict[str, tuple[str, int] | None] = Field(
        default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES)
    )
    fetched_at: str
    count_at: str
    watermark: str | None = None
    delta_cursor: str | None = None
    delta_watermark: str | None = None
    delta_started: bool = False
    delta_started_at: str | None = None
    truncated: bool = False

    @model_validator(mode="after")
    def _valid_checkpoint(self) -> Self:
        for values in (self.generations, self.totals, self.cached, self.covered):
            if set(values) != set(PULL_LIST_NAMES) or any(value < 0 for value in values.values()):
                raise ValueError("invalid issue catalog counts")
        for values in (self.cursors, self.done, self.prefix_heads):
            if set(values) != set(PULL_LIST_NAMES):
                raise ValueError("invalid issue catalog scans")
        for cursor in (*self.cursors.values(), self.backfill_cursor, self.delta_cursor):
            if cursor is not None and not 1 <= len(cursor) <= 1024:
                raise ValueError("invalid issue catalog cursor")
        if self.revision < 0 or not self.epoch or len(self.epoch) > 64:
            raise ValueError("invalid issue catalog revision")
        if not self.source.startswith("https://github.com/") or not self.reader.startswith("gh:"):
            raise ValueError("invalid issue catalog identity")
        if not 1 <= len(self.repository_id) <= 256:
            raise ValueError("invalid repository identity")
        for stamp in (
            self.fetched_at,
            self.count_at,
            self.watermark,
            self.delta_watermark,
            self.delta_started_at,
        ):
            if stamp is not None:
                parse_stamp(stamp)
        for head in self.prefix_heads.values():
            if head is not None:
                stamp, number = head
                parse_stamp(stamp)
                if not 1 <= number <= MAX_PULL_REQUEST_NUMBER:
                    raise ValueError("invalid issue prefix head")
        return self

    def generation(self, name: PullListName) -> str:
        return f"{self.epoch}:{self.generations[name]}"


def select_issue_catalog(db: sqlite3.Connection) -> IssueCatalogState | None:
    """Decode ``repo_ops('issue_checkpoint')`` inside an already-open transaction."""
    row = select_repo_op(db, ISSUE_CHECKPOINT_OP_KEY)
    if row is None:
        return None
    try:
        return IssueCatalogState.model_validate_json(row.body)
    except (ValueError, ValidationError):
        return None


def read_issue_catalog(home: Path, slug: str) -> IssueCatalogState | None:
    """Read the Issues catalog checkpoint strictly read-only with zero disk mutations."""
    return catalog_read_v9(home, slug, select_issue_catalog, default=None)


# ── Process-local (epoch, revision) warm RAM overlay ────────────────────────────


type _OverlaySourceKey = tuple[int, int, str]
type _OverlayEntryKey = tuple[int, int, str, object | None, str, int, tuple[object, ...]]


@dataclass(frozen=True, slots=True)
class _OverlayEntry:
    source_key: _OverlaySourceKey
    home_str: str
    scope: CacheUseScope
    catalog_version: tuple[str, int]
    row_count: int
    value: object


class _IssueWarmOverlay:
    """Bounded thread-safe LRU cache keyed by ``(home_dev, home_ino, slug, lease, epoch, rev, tag)``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: OrderedDict[_OverlayEntryKey, _OverlayEntry] = OrderedDict()
        self._total_rows = 0

    def get(self, key: _OverlayEntryKey) -> object | None:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            self._items.move_to_end(key)
            return entry.value

    def put(
        self,
        key: _OverlayEntryKey,
        value: object,
        *,
        home_str: str,
        row_count: int,
    ) -> None:
        if row_count > _WARM_OVERLAY_MAX_ROWS:
            return
        source_key: _OverlaySourceKey = (key[0], key[1], key[2])
        catalog_version = (key[4], key[5])
        scope = current_cache_use_scope()
        with self._lock:
            stale = [
                existing_key
                for existing_key, existing in self._items.items()
                if existing.source_key == source_key and existing.catalog_version != catalog_version
            ]
            for existing_key in stale:
                removed = self._items.pop(existing_key)
                self._total_rows -= removed.row_count
            previous = self._items.pop(key, None)
            if previous is not None:
                self._total_rows -= previous.row_count
            self._items[key] = _OverlayEntry(
                source_key=source_key,
                home_str=home_str,
                scope=scope,
                catalog_version=catalog_version,
                row_count=row_count,
                value=value,
            )
            self._total_rows += row_count
            while (
                len(self._items) > _WARM_OVERLAY_MAX_ENTRIES
                or self._total_rows > _WARM_OVERLAY_MAX_ROWS
            ):
                _, evicted = self._items.popitem(last=False)
                self._total_rows -= evicted.row_count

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
                removed = self._items.pop(key)
                self._total_rows -= removed.row_count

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
                removed = self._items.pop(key)
                self._total_rows -= removed.row_count

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._total_rows = 0

    def after_fork_in_child(self) -> None:
        self._items = OrderedDict()
        self._total_rows = 0
        self._lock = threading.Lock()


def _home_identity(home: Path) -> tuple[int, int] | None:
    try:
        info = os.lstat(home)
    except OSError:
        return None
    return (info.st_dev, info.st_ino)


_ISSUE_WARM_OVERLAY: Final = _IssueWarmOverlay()
register_scope_close_callback(_ISSUE_WARM_OVERLAY.on_scope_close)
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_ISSUE_WARM_OVERLAY.after_fork_in_child)


def clear_issue_warm_overlay() -> None:
    """Clear all entries from the process-local Issues warm RAM overlay."""
    _ISSUE_WARM_OVERLAY.clear()


def _clear_warm_overlay_for_source(home: str, slug: str) -> None:
    """Drop Issues warm RAM overlay entries belonging to ``(home, slug)``."""
    _ISSUE_WARM_OVERLAY.clear_source(home, slug)


# ── Row projection, FTS5 sync, and atomic WAL publication ─────────────────────


def _issue_scalars(
    row: IssueListRow,
) -> tuple[
    str,
    str | None,
    str,
    str,
    str | None,
    int,
    int,
    str,
    str,
    str,
    str,
    str,
    int,
    int,
    str,
]:
    milestone = row.milestone.title if row.milestone is not None else ""
    issue_type = row.issue_type.name if row.issue_type is not None else ""
    labels_text = encode_sentinel_terms([label.name for label in row.labels])
    assignees_text = encode_sentinel_terms([a.login or a.name for a in row.assignees])
    return (
        row.state,
        row.state_reason,
        row.updated_at,
        row.created_at,
        row.closed_at,
        row.comments_count,
        row.reactions_count,
        row.author or "",
        milestone,
        issue_type,
        labels_text,
        assignees_text,
        int(row.locked),
        int(row.pinned),
        row.title,
    )


def _sync_issues_fts_row(
    db: sqlite3.Connection,
    number: int,
    old_fts: tuple[str, str, str, str, str] | None,
    new_fts: tuple[str, str, str, str, str],
) -> None:
    """Maintain external-content ``issues_fts`` explicitly inside ``BEGIN IMMEDIATE``."""
    if old_fts is None:
        db.execute(
            "INSERT INTO issues_fts(rowid,title,author,labels_text,milestone,issue_type) "
            "VALUES(?,?,?,?,?,?)",
            (number, *new_fts),
        )
        return
    if old_fts == new_fts:
        return
    db.execute(
        "INSERT INTO issues_fts(issues_fts,rowid,title,author,labels_text,milestone,issue_type) "
        "VALUES('delete',?,?,?,?,?,?)",
        (number, *old_fts),
    )
    db.execute(
        "INSERT INTO issues_fts(rowid,title,author,labels_text,milestone,issue_type) "
        "VALUES(?,?,?,?,?,?)",
        (number, *new_fts),
    )


def publish_issue_page(
    repository: ListedRepository,
    expected: IssueCatalogState | None,
    proposed: IssueCatalogState,
    rows: tuple[IssueListRow, ...],
    *,
    clear_rows: bool = False,
) -> bool:
    """Commit one Issues page and checkpoint atomically without touching PR ``checkpoint``."""
    if proposed.source != repository.source:
        raise ValueError("an issue catalog publication belongs to its source")
    if len(rows) > PAGE_SIZE:
        raise ValueError("an issue catalog transaction contains at most one page")

    def apply(db: sqlite3.Connection) -> bool:
        current = select_issue_catalog(db)
        current_key = (current.epoch, current.revision) if current else None
        expected_key = (expected.epoch, expected.revision) if expected else None
        if current_key != expected_key:
            return False
        reset = (
            clear_rows
            or current is None
            or (current.reader, current.repository_id, current.source)
            != (
                proposed.reader,
                proposed.repository_id,
                proposed.source,
            )
        )
        if reset:
            db.execute("DELETE FROM issues")
            db.execute("INSERT INTO issues_fts(issues_fts) VALUES('delete-all')")
            counts = dict.fromkeys(PULL_LIST_NAMES, 0)
            generations = (
                {name: current.generations[name] + 1 for name in PULL_LIST_NAMES}
                if clear_rows and current is not None
                else dict.fromkeys(PULL_LIST_NAMES, 0)
            )
        else:
            assert current is not None
            counts = dict(current.cached)
            generations = dict(current.generations)
        minima = {
            name: db.execute(
                "SELECT updated_at,number FROM issues"
                + (" WHERE state=?" if name != "all" else "")
                + " ORDER BY updated_at,number LIMIT 1",
                (name,) if name != "all" else (),
            ).fetchone()
            for name in PULL_LIST_NAMES
        }
        changed: set[PullListName] = set()
        for row in rows:
            body = row.model_dump_json()
            old = db.execute(
                "SELECT state,updated_at,body,title,author,labels_text,milestone,issue_type "
                "FROM issues WHERE number=?",
                (row.number,),
            ).fetchone()
            if old and (old[1] > row.updated_at or old[2] == body):
                continue
            if old:
                counts[old[0]] -= 1
                changed.update(("all", old[0], row.state))
                old_fts: tuple[str, str, str, str, str] | None = (
                    old[3],
                    old[4],
                    old[5],
                    old[6],
                    old[7],
                )
            else:
                counts["all"] += 1
                for name in ("all", row.state):
                    oldest = minima[name]
                    if not reset and (oldest is None or (row.updated_at, row.number) > oldest):
                        changed.add(name)
                old_fts = None
            counts[row.state] += 1
            scalars = _issue_scalars(row)
            (
                state_val,
                state_reason,
                updated_at,
                created_at,
                closed_at,
                comments_count,
                reactions_count,
                author,
                milestone,
                issue_type,
                labels_text,
                assignees_text,
                locked,
                pinned,
                title,
            ) = scalars
            db.execute(
                "INSERT INTO issues("
                "number,state,state_reason,updated_at,created_at,closed_at,"
                "comments_count,reactions_count,author,milestone,issue_type,"
                "labels_text,assignees_text,locked,pinned,title,body"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(number) DO UPDATE SET "
                "state=excluded.state,state_reason=excluded.state_reason,"
                "updated_at=excluded.updated_at,created_at=excluded.created_at,"
                "closed_at=excluded.closed_at,comments_count=excluded.comments_count,"
                "reactions_count=excluded.reactions_count,author=excluded.author,"
                "milestone=excluded.milestone,issue_type=excluded.issue_type,"
                "labels_text=excluded.labels_text,assignees_text=excluded.assignees_text,"
                "locked=excluded.locked,pinned=excluded.pinned,title=excluded.title,"
                "body=excluded.body",
                (
                    row.number,
                    state_val,
                    state_reason,
                    updated_at,
                    created_at,
                    closed_at,
                    comments_count,
                    reactions_count,
                    author,
                    milestone,
                    issue_type,
                    labels_text,
                    assignees_text,
                    locked,
                    pinned,
                    title,
                    body,
                ),
            )
            _sync_issues_fts_row(
                db, row.number, old_fts, (title, author, labels_text, milestone, issue_type)
            )
        for name in changed:
            generations[name] += 1
        final = proposed.model_copy(
            update={
                "cached": counts,
                "generations": generations,
                "revision": (current.revision if current else 0) + 1,
            }
        )
        upsert_repo_op(db, ISSUE_CHECKPOINT_OP_KEY, final.model_dump_json())
        return True

    return catalog_write_tx(repository.home, repository.slug, apply, source_label=repository.source)


# ── Point lookups and Quick Search ────────────────────────────────────────────


def issue_catalog_member(
    home: Path, slug: str, number: int
) -> tuple[IssueCatalogState | None, IssueListRow | None]:
    """Read the Issues checkpoint and one issue's row in one read-only transaction."""

    def query(db: sqlite3.Connection) -> tuple[IssueCatalogState | None, IssueListRow | None]:
        state = select_issue_catalog(db)
        row = db.execute("SELECT body FROM issues WHERE number=?", (number,)).fetchone()
        return state, IssueListRow.model_validate_json(row[0]) if row else None

    return catalog_read_v9(home, slug, query, default=(None, None))


def issue_catalog_row(home: Path, slug: str, number: int) -> IssueListRow | None:
    """Read one cached :class:`IssueListRow` strictly read-only with zero disk mutations."""
    _, row = issue_catalog_member(home, slug, number)
    return row


def issue_catalog_rows(
    repository: ListedRepository, reader: str, numbers: tuple[int, ...]
) -> dict[int, IssueListRow]:
    """Read one indexed batch of issue rows, bounded by ``MAX_WINDOW``."""
    if not numbers or len(numbers) > MAX_WINDOW:
        raise ValueError("invalid issue catalog row request")

    def query(db: sqlite3.Connection) -> dict[int, IssueListRow]:
        state = select_issue_catalog(db)
        if state is None or (state.source, state.reader) != (repository.source, reader):
            return {}
        placeholders = ",".join("?" for _ in numbers)
        found: dict[int, IssueListRow] = {}
        for number, body in db.execute(
            f"SELECT number,body FROM issues WHERE number IN ({placeholders})", numbers
        ):
            row = IssueListRow.model_validate_json(body)
            if row.number != number:
                return {}
            found[number] = row
        return found

    return catalog_read_v9(repository.home, repository.slug, query, default={})


class IssueSearchRow(TypedDict):
    number: int
    title: str
    state: IssueState
    state_reason: IssueStateReason | None


class IssueSearchEnvelope(TypedDict):
    rows: list[IssueSearchRow]
    complete: bool
    limited: bool
    truncated: bool
    has_issues_enabled: bool


def _copy_search_envelope(envelope: IssueSearchEnvelope) -> IssueSearchEnvelope:
    return {
        "rows": [dict(row) for row in envelope["rows"]],  # type: ignore[misc]
        "complete": envelope["complete"],
        "limited": envelope["limited"],
        "truncated": envelope["truncated"],
        "has_issues_enabled": envelope["has_issues_enabled"],
    }


def _is_fts_token_char(ch: str) -> bool:
    category = unicodedata.category(ch)
    return bool(category) and category[0] in ("L", "N", "M")


def _fts5_title_query(raw_terms: Sequence[str]) -> str | None:
    tokens: list[str] = []
    for term in raw_terms:
        buf: list[str] = []
        for ch in term:
            if _is_fts_token_char(ch):
                buf.append(ch)
            elif buf:
                tokens.append("".join(buf))
                buf.clear()
        if buf:
            tokens.append("".join(buf))
    unique = tuple(dict.fromkeys(tokens))[:_SEARCH_MAX_SQL_TERMS]
    if not unique:
        return None
    quoted = " ".join('"' + token.replace('"', '""') + '"*' for token in unique)
    return f"title : ({quoted})"


def _escape_like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _search_row_from_scalars(
    number: object, state: object, state_reason: object, title: object
) -> IssueSearchRow | None:
    if type(number) is not int or state not in ("open", "closed") or not isinstance(title, str):
        return None
    reason: IssueStateReason | None = (
        state_reason
        if state_reason in ("completed", "not_planned", "reopened", "duplicate")
        else None
    )
    return {"number": number, "title": title, "state": state, "state_reason": reason}


def _search_numbers(
    db: sqlite3.Connection, digits: str, *, include_prefix: bool
) -> list[IssueSearchRow]:
    canonical = digits.lstrip("0")
    max_width = len(str(MAX_PULL_REQUEST_NUMBER))
    if not canonical or len(canonical) > max_width:
        return []
    number = int(canonical)
    if number > MAX_PULL_REQUEST_NUMBER:
        return []
    raw_rows: list[tuple[object, ...]] = db.execute(
        "SELECT number, state, state_reason, title FROM issues WHERE number = ?", (number,)
    ).fetchall()
    if include_prefix and digits == canonical:
        for width in range(max_width - len(canonical), 0, -1):
            scale = 10**width
            remaining = _SEARCH_RESULT_LIMIT + 1 - len(raw_rows)
            raw_rows.extend(
                db.execute(
                    "SELECT number, state, state_reason, title FROM issues "
                    "WHERE number BETWEEN ? AND ? ORDER BY number DESC LIMIT ?",
                    (
                        number * scale,
                        min((number + 1) * scale - 1, MAX_PULL_REQUEST_NUMBER),
                        remaining,
                    ),
                )
            )
            if len(raw_rows) > _SEARCH_RESULT_LIMIT:
                break
    parsed = [_search_row_from_scalars(*row) for row in raw_rows]
    return [row for row in parsed if row is not None]


def _search_title_fts_and_fallback(
    db: sqlite3.Connection, text: str, *, oldest: int
) -> list[IssueSearchRow]:
    raw_terms = tuple(dict.fromkeys(text.split()))
    terms = tuple(dict.fromkeys(text.casefold().split()))
    want = _SEARCH_RESULT_LIMIT + 1

    fts_expr = _fts5_title_query(raw_terms)
    fts_rows: list[IssueSearchRow] = []
    if fts_expr is not None:
        extra_clauses: list[str] = []
        extra_params: list[object] = []
        for term in terms:
            if (
                len(extra_clauses) < _SEARCH_MAX_LIKE_SQL_TERMS
                and term.isascii()
                and "\x00" not in term
                and not all(_is_fts_token_char(ch) for ch in term)
            ):
                extra_clauses.append(
                    "(i.title LIKE ? ESCAPE '\\' OR length(CAST(i.title AS BLOB)) > length(i.title))"
                )
                extra_params.append(_escape_like_pattern(term))
        extra_sql = (" AND " + " AND ".join(extra_clauses)) if extra_clauses else ""
        cursor = db.execute(
            "SELECT i.number, i.state, i.state_reason, i.title "
            "FROM issues_fts f JOIN issues i ON i.number = f.rowid "
            f"WHERE issues_fts MATCH ? AND f.rowid >= ?{extra_sql} "
            "ORDER BY f.rowid DESC LIMIT ?",
            (fts_expr, oldest, *extra_params, want),
        )
        for number, state, state_reason, title in cursor:
            parsed = _search_row_from_scalars(number, state, state_reason, title)
            if parsed is None:
                continue
            folded = parsed["title"].casefold()
            if all(term in folded for term in terms):
                fts_rows.append(parsed)
                if len(fts_rows) >= want:
                    break

    if len(fts_rows) >= _SEARCH_RESULT_LIMIT:
        return fts_rows

    ascii_like_terms = tuple(term for term in terms if term.isascii() and "\x00" not in term)[
        :_SEARCH_MAX_LIKE_SQL_TERMS
    ]
    has_nul = any("\x00" in term for term in terms)
    fallback_params: list[object] = [oldest]
    if has_nul:
        where_extra = ""
    elif ascii_like_terms:
        likes = " AND ".join("title LIKE ? ESCAPE '\\'" for _ in ascii_like_terms)
        where_extra = f" AND (({likes}) OR length(CAST(title AS BLOB)) > length(title))"
        fallback_params.extend(_escape_like_pattern(term) for term in ascii_like_terms)
    else:
        where_extra = " AND length(CAST(title AS BLOB)) > length(title)"

    fallback_rows: list[IssueSearchRow] = []
    cursor = db.execute(
        "SELECT number, state, state_reason, title "
        f"FROM issues WHERE number >= ?{where_extra} ORDER BY number DESC",
        fallback_params,
    )
    for number, state, state_reason, title in cursor:
        parsed = _search_row_from_scalars(number, state, state_reason, title)
        if parsed is None:
            continue
        folded = parsed["title"].casefold()
        if all(term in folded for term in terms):
            fallback_rows.append(parsed)
            if len(fallback_rows) >= want:
                break
    return fallback_rows


def issue_catalog_search(repository: ListedRepository | None, query: str) -> IssueSearchEnvelope:
    """Read recent issues or search local metadata across open and closed issues."""
    if repository is None:
        return IssueSearchEnvelope(
            rows=[], complete=False, limited=False, truncated=False, has_issues_enabled=True
        )
    explicit = query.startswith("#")
    text = query[1:].strip() if explicit else query.strip()
    home_id = _home_identity(repository.home)
    lease_epoch = cache_use_epoch(repository.home)
    query_tag: tuple[object, ...] = ("search", repository.source, query, ISSUES_SEARCH_SCAN_ROWS)

    def run(db: sqlite3.Connection) -> IssueSearchEnvelope | None:
        state = select_issue_catalog(db)
        if state is None or state.source != repository.source:
            return None
        if not state.has_issues_enabled:
            return IssueSearchEnvelope(
                rows=[],
                complete=True,
                limited=False,
                truncated=False,
                has_issues_enabled=False,
            )
        overlay_key: _OverlayEntryKey | None = None
        if home_id is not None:
            overlay_key = (
                home_id[0],
                home_id[1],
                repository.slug,
                lease_epoch,
                state.epoch,
                state.revision,
                query_tag,
            )
            cached = _ISSUE_WARM_OVERLAY.get(overlay_key)
            if isinstance(cached, dict):
                return _copy_search_envelope(cached)  # type: ignore[arg-type]

        complete = state.done["all"] and not state.backfill_capped
        limited = False
        if text.isascii() and text.isdecimal():
            rows = _search_numbers(db, text, include_prefix=explicit)
        elif not text:
            raw = db.execute(
                "SELECT number, state, state_reason, title FROM issues ORDER BY number DESC LIMIT ?",
                (_SEARCH_RESULT_LIMIT + 1,),
            ).fetchall()
            parsed = [_search_row_from_scalars(*item) for item in raw]
            rows = [item for item in parsed if item is not None]
        else:
            limited = state.cached["all"] > ISSUES_SEARCH_SCAN_ROWS
            oldest = 1
            if limited:
                cutoff = db.execute(
                    "SELECT number FROM issues ORDER BY number DESC LIMIT 1 OFFSET ?",
                    (ISSUES_SEARCH_SCAN_ROWS - 1,),
                ).fetchone()
                if cutoff is not None:
                    oldest = cutoff[0]
            rows = _search_title_fts_and_fallback(db, text, oldest=oldest)

        envelope: IssueSearchEnvelope = {
            "rows": rows[:_SEARCH_RESULT_LIMIT],
            "complete": complete,
            "limited": limited,
            "truncated": len(rows) > _SEARCH_RESULT_LIMIT,
            "has_issues_enabled": True,
        }
        if overlay_key is not None:
            _ISSUE_WARM_OVERLAY.put(
                overlay_key,
                _copy_search_envelope(envelope),
                home_str=str(repository.home),
                row_count=len(envelope["rows"]),
            )
        return envelope

    found = catalog_read_v9(
        repository.home,
        repository.slug,
        run,
        default=None,
        read_opcodes=_SEARCH_READ_OPCODES,
    )
    if found is not None:
        return found
    from metabrowser.builtin_plugins.github.repo_metadata import cached_has_issues_enabled

    enabled = (
        cached_has_issues_enabled(repository.home, repository.slug, repository.source) is not False
    )
    return IssueSearchEnvelope(
        rows=[],
        complete=not enabled,
        limited=False,
        truncated=False,
        has_issues_enabled=enabled,
    )


# ── Refresh timing and one-shot post-backfill VACUUM ──────────────────────────


def read_issue_catalog_refresh_timing(home: Path, slug: str) -> CatalogRefreshTiming | None:
    """Read the Issues catalog refresh timing record from ``repo_ops`` without mutating disk."""
    row = read_repo_op(home, slug, ISSUE_CATALOG_TIMING_OP_KEY)
    if row is None:
        return None
    try:
        return CatalogRefreshTiming.model_validate_json(row.body)
    except ValueError:
        return None


def write_issue_catalog_refresh_timing(
    repository: ListedRepository, timing: CatalogRefreshTiming
) -> None:
    """Keep a completion in ``repo_ops`` while it still describes the served Issues catalog."""

    def update(db: sqlite3.Connection, held: Any) -> tuple[str | None, None]:
        state = select_issue_catalog(db)
        if state is None or (state.source, state.epoch) != (repository.source, timing.epoch):
            return None, None
        if held is not None:
            try:
                previous = CatalogRefreshTiming.model_validate_json(held.body)
            except ValueError:
                previous = None
            if (
                previous is not None
                and previous.epoch == timing.epoch
                and previous.finished_at > timing.finished_at
            ):
                return None, None
        return timing.model_dump_json(), None

    try:
        update_repo_op(
            repository.home,
            repository.slug,
            ISSUE_CATALOG_TIMING_OP_KEY,
            update,
            source_label=repository.source,
        )
    except (PrivateStorageError, OSError, sqlite3.Error, ValueError) as exc:
        log.debug("could not keep issue catalog refresh timing: %s", exc)


def vacuum_issue_catalog_after_backfill(repository: ListedRepository) -> bool:
    """Run a one-shot ``VACUUM`` after Issues bulk backfill reaches the threshold."""
    from metabrowser.builtin_plugins.github.pull_catalog import (
        CATALOG_SCHEMA,
        _admit_catalog_write,  # pyright: ignore[reportPrivateUsage]
        _inspect_catalog_header,  # pyright: ignore[reportPrivateUsage]
    )

    home, slug = repository.home, repository.slug
    state = read_issue_catalog(home, slug)
    if (
        state is None
        or state.source != repository.source
        or not state.done["all"]
        or state.cached["all"] < POST_BACKFILL_VACUUM_MIN_ROWS
    ):
        return False
    recorded_row = read_repo_op(home, slug, ISSUE_CATALOG_VACUUM_OP_KEY)
    if recorded_row is not None:
        try:
            recorded = CatalogVacuumRecord.model_validate_json(recorded_row.body)
            if recorded.epoch == state.epoch:
                return False
        except ValueError:
            pass

    target_epoch = state.epoch
    measured_rows = state.cached["all"]

    def should_vacuum(db: sqlite3.Connection) -> bool:
        nonlocal target_epoch, measured_rows
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if version != CATALOG_SCHEMA:
            return False
        current = select_issue_catalog(db)
        if current is None or current.source != repository.source or not current.done["all"]:
            return False
        held = select_repo_op(db, ISSUE_CATALOG_VACUUM_OP_KEY)
        if held is not None:
            try:
                already = CatalogVacuumRecord.model_validate_json(held.body)
                if already.epoch == current.epoch:
                    return False
            except ValueError:
                pass
        (row_count,) = db.execute("SELECT COUNT(*) FROM issues").fetchone()
        if type(row_count) is not int or row_count < POST_BACKFILL_VACUUM_MIN_ROWS:
            return False
        target_epoch = current.epoch
        measured_rows = row_count
        return True

    def on_vacuumed(db: sqlite3.Connection) -> None:
        record = CatalogVacuumRecord(
            epoch=target_epoch,
            rows=measured_rows,
            vacuumed_at=datetime.now(UTC),
        )
        upsert_repo_op(db, ISSUE_CATALOG_VACUUM_OP_KEY, record.model_dump_json())

    try:
        return LOCAL_SQLITE_POOL.vacuum(
            home,
            source_pulls_catalog(slug),
            value_max_bytes=_CATALOG_VALUE_MAX_BYTES,
            cache_kib=DEFAULT_CACHE_KIB,
            inspect_header=_inspect_catalog_header,
            admit_write=_admit_catalog_write,
            should_vacuum=should_vacuum,
            on_vacuumed=on_vacuumed,
        )
    except (DirLockTimeoutError, PrivateStorageError, OSError, sqlite3.Error, ValueError) as exc:
        log.debug("could not run post-backfill issue catalog VACUUM: %s", exc)
        return False


def project_wire_issue(body: str) -> dict[str, Any]:
    """Decode one ``issues.body`` JSON row and project it to an ``IssueSummary`` dict."""
    return project_issue_list_row(IssueListRow.model_validate_json(body))


__all__ = [
    "ISSUES_SEARCH_SCAN_ROWS",
    "ISSUE_CATALOG_PROJECTION",
    "ISSUE_CATALOG_TIMING_OP_KEY",
    "ISSUE_CATALOG_VACUUM_OP_KEY",
    "ISSUE_CHECKPOINT_OP_KEY",
    "ISSUE_CHECKPOINT_SCHEMA",
    "IssueCatalogState",
    "IssueSearchEnvelope",
    "IssueSearchRow",
    "clear_issue_warm_overlay",
    "issue_catalog_member",
    "issue_catalog_row",
    "issue_catalog_rows",
    "issue_catalog_search",
    "project_wire_issue",
    "publish_issue_page",
    "read_issue_catalog",
    "read_issue_catalog_refresh_timing",
    "select_issue_catalog",
    "vacuum_issue_catalog_after_backfill",
    "write_issue_catalog_refresh_timing",
]
