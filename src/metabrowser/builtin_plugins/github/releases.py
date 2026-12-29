"""Cached paginated GitHub Releases stored in ``ProviderBlobStore`` and ``repo_ops``.

``POST /api/plugin/github/releases-refresh`` paginates
``GET repos/{owner}/{repo}/releases?per_page=100&page=<p>`` through :mod:`.gh` with
per-page conditional ``If-None-Match`` ETags (``304 Not Modified`` spends zero rate-limit
points and preserves the content-derived ``revision``), stepping down ``per_page`` on
:class:`.gh_lists.PageTooLargeError`, and persisting the full bounded release list in
Tier 2 :class:`~metabrowser.cache.provider_blobs.ProviderBlobStore`
(``kind="repo_releases"``, ``entity_key="<reader>"``) paired with a lightweight
operational/stamp row in ``repo_ops`` (``key="repo_releases:<reader>"``) inside the
unified per-source WAL database, the catalog of this build's provider store
(:func:`~metabrowser.cache.paths.source_pulls_catalog`), without bumping
``CATALOG_SCHEMA``.

Oversized release bodies (``>= 4096`` JSON-escaped UTF-8 bytes) spill to the exact same
``kind="release-notes"``, ``entity_key="<reader>:release-<safe_id>"`` Tier 2 blob
convention as :mod:`.repo_metadata`, with coordinated owner tracking in
``blob_meta.meta_json`` so ``GET /api/plugin/github/release-markdown?id=<release_id>``
renders notes for any cached release (including releases beyond ``RepoPulseMeta``'s
10-release preview) and neither refresh prunes blobs still owned by the other.

``GET /api/plugin/github/releases`` reads strictly from disk and in-process memory in one
read-only SQLite snapshot with zero filesystem side effects and never calls ``gh``. When
the full paginated cache is absent, it falls back cleanly to ``repo_metadata``'s cached
10-release preview (marking ``complete = False`` whenever ``total_count`` exceeds the
preview or is unknown) and never lets plain Git tags impersonate GitHub releases.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from metabrowser.builtin_plugins.github import (
    gh_budget,
    provider_format,
    pull_list,
    pull_list_route,
    repo_metadata,
)
from metabrowser.builtin_plugins.github.avatars import avatar_url
from metabrowser.builtin_plugins.github.catalog_wait import decide_again
from metabrowser.builtin_plugins.github.checkout import claim_source
from metabrowser.builtin_plugins.github.gh import (
    invalidate_account_cache,
    reuse_verified_account,
)
from metabrowser.builtin_plugins.github.gh_lists import (
    PageTooLargeError,
    PullDataError,
    active_account,
    get_response,
    login_of,
    response_json,
    unconditional_304,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    CatalogState,
    NewerCatalogError,
    UnknownCatalogError,
    catalog_blob_store,
    catalog_read_snapshot,
    catalog_read_v5,
    catalog_refusal,
    catalog_write_tx,
    select_repo_op,
    upsert_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PullRefreshStamp,
    cut_escaped,
    escaped_size,
    normalize_persisted_stamp_outcome,
    note_refresh_outcome,
    parse_refresh_stamp_json,
)
from metabrowser.builtin_plugins.github.repo_metadata import (
    RELEASE_NOTES_BLOB_KIND,
    RELEASE_NOTES_BLOB_MAX_BYTES,
    RELEASE_NOTES_OWNER_RELEASES,
    REPO_METADATA_EXCERPT_BYTES,
    REPO_METADATA_INLINE_RELEASE_NOTES_BYTES,
    REPO_METADATA_MAX_PAYLOAD_BYTES,
    REPO_METADATA_MAX_RELEASE_NOTES_BYTES,
    ReleaseNotesBlob,
    ReleaseSummary,
    RepoMetadataPayload,
    RepoMetadataRecord,
    encode_release_notes_owners,
    read_release_notes,
    release_notes_entity_key,
    release_notes_owners,
    safe_http_url,
)
from metabrowser.builtin_plugins.github.repo_metadata import (
    last_refresh as repo_metadata_last_refresh,
)
from metabrowser.builtin_plugins.github.repo_metadata import (
    read_repo_metadata as read_repo_metadata_row,
)
from metabrowser.builtin_plugins.github.repository_snapshot import (
    FAILURES,
    RefreshHold,
    RefreshVerdict,
    Unwritten,
    budget_signature,
    check_hold,
    failure_stamp,
    rate_hold,
    record_failure,
    snapshot_verdict,
    source_matches,
    verdict_hold,
)
from metabrowser.builtin_plugins.github.repository_snapshot import (
    remaining_freshness as snapshot_freshness,
)
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import source_pulls_blobs, source_pulls_catalog
from metabrowser.cache.provider_blobs import (
    BlobMeta,
    StagedBlob,
    blob_is_referenced,
    blob_relative_path,
    blob_still_staged,
    select_blob_meta,
    stat_blob_mtime_ns,
    unlink_unreferenced_blob_best_effort,
    upsert_blob_meta,
)
from metabrowser.home import PrivateStorageError
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import RefreshCoordinator, refresh_coordinator
from metabrowser.objects.common import Actor, UtcTimestamp, format_utc_timestamp
from metabrowser.paths_safe import register_root_callback
from metabrowser.settings import (
    REPO_RELEASES_DEFAULT_LIMIT,
    REPO_RELEASES_MAX_ITEMS,
    REPO_RELEASES_MAX_LIMIT,
    REPO_RELEASES_MAX_PAGES,
    REPO_RELEASES_PAGE_SIZE,
    REPO_RELEASES_TTL_S,
)
from metabrowser.storage_lease import cache_use_epoch

RELEASES_ROUTE: Final = "/api/plugin/github/releases"
REPO_RELEASES_BLOB_KIND: Final = "repo_releases"
REPO_RELEASES_SCHEMA_VERSION: Final = provider_format.REPO_RELEASES_SCHEMA_VERSION
REPO_RELEASES_FRESH_FOR_S: Final[float] = REPO_RELEASES_TTL_S
# Tier 2 blob ceiling matching ``pull_labels.MAX_LABELS_BYTES`` (4 MiB): 1,000 releases
# with oversized descriptions (>= 4 KiB) spilled to ``release-notes`` blobs fit comfortably
# under this bound, and ``_fit_releases_blob`` trims trailing releases if ever exceeded.
REPO_RELEASES_MAX_BLOB_BYTES: Final = 4 * 1024 * 1024
# Small operational row in ``repo_ops`` (metadata and stamp only; release pages live in blobs).
_REPO_RELEASES_ROW_MAX_BYTES: Final = 16 * 1024
_ENVELOPE_HEADROOM_BYTES: Final = 16 * 1024
RELEASES_READ_OPCODES: Final = 250_000

_REPO_RELEASES_OP_PREFIX: Final = "repo_releases:"
# Exact exclusive upper bound for PK B-tree range scan over ``repo_ops(key)``
# (':' is 0x3A, ';' is 0x3B).
_REPO_RELEASES_OP_UPPER: Final = "repo_releases;"
_LIST_REFRESH_ALL_KEY: Final = "list_refresh:all"
_ETAG_RE: Final = re.compile(pull_list.ETAG_PATTERN)
_SAFE_ID_RE: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_GENERATION_RE: Final = re.compile(r"\A[0-9a-f]{16}\Z")
_CURSOR_RE: Final = re.compile(r"\Av1:([0-9a-f]{16}):([1-9][0-9]{0,6})\Z")
# Divisors of ``REPO_RELEASES_PAGE_SIZE`` (100) so stepped-down sub-pages align cleanly.
_RELEASES_PAGE_SIZES: Final[tuple[int, ...]] = (100, 50, 25, 10, 5, 1)
_MAX_STEPDOWN_REQUESTS: Final = 20
_COMMIT_MAX_ATTEMPTS: Final = 4
_MAX_TITLE_BYTES: Final = 512

_QUERY_KEYS: Final = frozenset({"after", "limit"})
_REFRESH_BODY_KEYS: Final = frozenset({"retry", "speculative"})


class ReleasesRequestError(ValueError):
    """Raised when query parameters or a POST refresh body fail strict validation."""


class StaleReleasesCursorError(ValueError):
    """Raised when an ``after`` cursor names a superseded releases generation."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReleasePage(_Model):
    """One REST page of repository releases with its conditional ETag."""

    etag: str | None = None
    has_next: StrictBool = False
    releases: tuple[ReleaseSummary, ...] = Field(default=(), max_length=REPO_RELEASES_PAGE_SIZE)


class RepoReleasesBlob(_Model):
    """Tier 2 ``ProviderBlobStore`` payload for cached paginated GitHub releases."""

    schema_version: Literal[1] = REPO_RELEASES_SCHEMA_VERSION
    source: str = Field(min_length=1, max_length=512)
    reader: str = Field(min_length=1, max_length=128)
    fetched_at: UtcTimestamp
    complete: StrictBool
    truncated: StrictBool = False
    pages: tuple[ReleasePage, ...] = Field(default=(), max_length=REPO_RELEASES_MAX_PAGES)

    def all_releases(self) -> tuple[ReleaseSummary, ...]:
        """Return deduplicated releases across all cached pages in GitHub's order."""
        seen: set[str] = set()
        ordered: list[ReleaseSummary] = []
        for page in self.pages:
            for release in page.releases:
                if release.id not in seen:
                    seen.add(release.id)
                    ordered.append(release)
        return tuple(ordered)


@dataclass(frozen=True, slots=True)
class RepoReleasesRecord:
    """One persisted ``repo_releases:<reader>`` metadata row from ``repo_ops``."""

    reader: str
    source: str
    revision: str
    fetched_at: str | None
    complete: bool
    truncated: bool
    cached_count: int
    total_count: int | None
    last_refresh: PullRefreshStamp
    observed_at: str
    seq: int = 0
    rowid: int = 0


@dataclass(frozen=True, slots=True)
class ReleasesQuery:
    """Validated query parameters for ``GET /api/plugin/github/releases``."""

    after: str | None = None
    limit: int = REPO_RELEASES_DEFAULT_LIMIT


@dataclass(frozen=True, slots=True)
class ReleasesRefreshRequest:
    """Validated JSON body for ``POST /api/plugin/github/releases-refresh``."""

    retry: bool = False
    speculative: bool = False


@dataclass(frozen=True, slots=True)
class ReleasesSnapshot:
    """Consistent read-only snapshot across ``repo_ops``, ``blob_meta``, Tier 2 blob, and ``repo_metadata``."""

    active_reader: str | None
    releases_row: RepoReleasesRecord | None
    releases_blob: RepoReleasesBlob | None
    durable_stamp: PullRefreshStamp | None
    active_hold: PullRefreshStamp | None
    catalog_rate_hold: PullRefreshStamp | None
    metadata_payload: RepoMetadataPayload | None
    metadata_revision: str
    metadata_reader: str | None


@dataclass(frozen=True, slots=True)
class ReleasesView:
    repository: ListedRepository | None
    coordinator: RefreshCoordinator | None
    refreshing: bool


class ReleasesEnvelope(TypedDict):
    state: Literal["current", "stale", "absent", "not_github"]
    reason: str | None
    freshness: Literal["current", "stale", "absent"]
    backing: Literal["releases", "repo_metadata", "none"]
    source: str | None
    reader: str | None
    fetched_at: str | None
    fresh_for_s: float
    revision: str | None
    generation: str | None
    refreshing: bool
    hold: RefreshHold | None
    last_refresh: dict[str, Any] | None
    latest_release_id: str | None
    rows: list[dict[str, Any]]
    next_after: str | None
    complete: bool
    truncated: bool
    cached_count: int
    total_count: int | None
    limit: int


# A refused cache write still backs off in this process (:class:`.Unwritten`).
_UNWRITTEN: Final = Unwritten()

# Bounded in-process response memo for ``GET /api/plugin/github/releases``, avoiding repeated
# Tier 2 blob reads, Pydantic validation, and JSON serialization during polling and revisits.
_RELEASES_MEMO_MAX_ENTRIES: Final[int] = 32
_RELEASES_MEMO_LOCK: Final = threading.Lock()


@dataclass(frozen=True, slots=True)
class _ReleasesMemoEntry:
    envelope: ReleasesEnvelope
    etag: str
    stamp: PullRefreshStamp | None
    cached_fresh_s: float
    cached_body: bytes


@dataclass(frozen=True, slots=True)
class CachedReleasesAnswer:
    """Memoized ``GET /api/plugin/github/releases`` answer ready for 304 or 200 delivery."""

    etag: str
    fresh_s: float
    cached_fresh_s: float
    cached_body: bytes
    envelope: ReleasesEnvelope

    def body_bytes(self) -> bytes:
        if self.fresh_s == self.cached_fresh_s:
            return self.cached_body
        updated = dict(self.envelope)
        updated["fresh_for_s"] = self.fresh_s
        return json.dumps(updated, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


_RELEASES_MEMO: OrderedDict[tuple[object, ...], _ReleasesMemoEntry] = OrderedDict()

_RELEASES_PROBE_CACHE_MAX_ENTRIES: Final[int] = 32
_RELEASES_PROBE_CACHE_LOCK: Final = threading.Lock()
_ABSENT_CATALOG: Final = object()


@dataclass(frozen=True, slots=True)
class _ReleasesDbProbeSummary:
    static_part: dict[str, Any]
    rel_rows: tuple[RepoReleasesRecord, ...]
    latest_row: RepoReleasesRecord | None
    catalog_stamp: PullRefreshStamp | None
    blob_rows: tuple[tuple[object, ...], ...]


_RELEASES_PROBE_CACHE: OrderedDict[tuple[object, ...], _ReleasesDbProbeSummary] = OrderedDict()


def _clear_releases_memo(home: str | None = None, slug: str | None = None) -> None:
    with _RELEASES_MEMO_LOCK:
        if home is None:
            _RELEASES_MEMO.clear()
        else:
            stale = [
                key for key in _RELEASES_MEMO if key[0] == home and (slug is None or key[1] == slug)
            ]
            for key in stale:
                _RELEASES_MEMO.pop(key, None)
    with _RELEASES_PROBE_CACHE_LOCK:
        if home is None:
            _RELEASES_PROBE_CACHE.clear()
        else:
            prefix = str(Path(home) / source_pulls_catalog(slug)) if slug is not None else home
            stale_probes = [
                key
                for key in _RELEASES_PROBE_CACHE
                if isinstance(key[0], str)
                and (key[0] == prefix if slug is not None else key[0].startswith(prefix))
            ]
            for key in stale_probes:
                _RELEASES_PROBE_CACHE.pop(key, None)


def _clear_caches_for_source(home: str, slug: str) -> None:
    _UNWRITTEN.clear_home(home)
    _clear_releases_memo(home, slug)


def forget() -> None:
    """Forget every unwritten outcome and memoized response in this process; for tests."""
    _UNWRITTEN.clear()
    _clear_releases_memo()


register_root_callback(_clear_releases_memo)


def releases_job_key(source: str) -> str:
    """The refresh coordinator key for a repository's paginated releases snapshot."""
    return f"{source}:releases"


# ── Query, cursor, and request body validation ────────────────────────────────


def format_releases_cursor(generation: str, offset: int) -> str:
    """Encode a generation-pinned pagination cursor ``v1:<16-hex-generation>:<offset>``."""
    if _GENERATION_RE.fullmatch(generation) is None:
        raise ValueError(f"generation must be 16 lowercase hex chars, got {generation!r}")
    if offset <= 0:
        raise ValueError("cursor offset must be positive")
    return f"v1:{generation}:{offset}"


def parse_releases_cursor(raw: str) -> tuple[str, int]:
    """Decode ``v1:<16-hex-generation>:<positive-offset>``, or raise :class:`ReleasesRequestError`."""
    if not raw.isascii():
        raise ReleasesRequestError('invalid "after" cursor')
    match = _CURSOR_RE.fullmatch(raw)
    if match is None:
        raise ReleasesRequestError('invalid "after" cursor')
    return match.group(1), int(match.group(2))


def _parse_strict_limit(raw: object) -> int:
    if not isinstance(raw, str) or not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
        raise ReleasesRequestError('"limit" must be a positive integer')
    value = int(raw)
    if str(value) != raw or value < 1 or value > REPO_RELEASES_MAX_LIMIT:
        raise ReleasesRequestError(
            f'"limit" must be an integer between 1 and {REPO_RELEASES_MAX_LIMIT}'
        )
    return value


def parse_releases_query(params: Any) -> ReleasesQuery:
    """Validate ``GET /api/plugin/github/releases`` query parameters strictly."""
    keys = set(params.keys())
    unknown = sorted(keys - _QUERY_KEYS)
    if unknown:
        raise ReleasesRequestError(
            f'unknown query parameter "{unknown[0]}"; only "after" and "limit" are accepted'
        )
    if hasattr(params, "getlist"):
        for name in _QUERY_KEYS:
            if len(params.getlist(name)) > 1:
                raise ReleasesRequestError(f'"{name}" may be named only once')

    limit = REPO_RELEASES_DEFAULT_LIMIT
    if "limit" in params:
        limit = _parse_strict_limit(params.get("limit"))

    after: str | None = None
    if "after" in params:
        raw_after = params.get("after")
        if not isinstance(raw_after, str) or not raw_after:
            raise ReleasesRequestError('invalid "after" cursor')
        parse_releases_cursor(raw_after)
        after = raw_after

    return ReleasesQuery(after=after, limit=limit)


def releases_refresh_request(body: Mapping[str, object]) -> ReleasesRefreshRequest:
    """Validate ``POST /api/plugin/github/releases-refresh`` JSON request body."""
    unknown = sorted(set(body) - _REFRESH_BODY_KEYS)
    if unknown:
        raise ReleasesRequestError(
            'a releases refresh accepts only optional booleans "retry" and "speculative"'
        )
    retry = body.get("retry", False)
    if type(retry) is not bool:
        raise ReleasesRequestError('"retry" must be a boolean')
    speculative = body.get("speculative", False)
    if type(speculative) is not bool:
        raise ReleasesRequestError('"speculative" must be a boolean')
    return ReleasesRefreshRequest(retry=retry, speculative=speculative)


# ── Sanitization and REST release parsing ─────────────────────────────────────


def _sanitize_actor(actor: Actor | None) -> Actor | None:
    """Enforce ``avatars.avatar_url`` validation on both write and cache read."""
    if actor is None:
        return None
    clean_avatar = avatar_url(actor.avatar_url)
    if clean_avatar == actor.avatar_url:
        return actor
    return actor.model_copy(update={"avatar_url": clean_avatar})


def _sanitize_release(release: ReleaseSummary) -> ReleaseSummary:
    clean_url = safe_http_url(release.url)
    clean_href = safe_http_url(release.href) or "/view/"
    clean_actor = _sanitize_actor(release.actor)
    if clean_url == release.url and clean_href == release.href and clean_actor == release.actor:
        return release
    return release.model_copy(update={"url": clean_url, "href": clean_href, "actor": clean_actor})


def _project_release_wire(release: ReleaseSummary) -> dict[str, Any]:
    sanitized = _sanitize_release(release)
    dumped = sanitized.model_dump(mode="json")
    dumped["has_notes"] = bool(sanitized.notes_excerpt or sanitized.notes_blob_key)
    dumped["notes_spilled"] = bool(sanitized.notes_blob_key)
    return dumped


def _normalize_timestamp(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    try:
        return format_utc_timestamp(parsed)
    except ValueError:
        return None


def _safe_release_id(raw_id: object, tag_name: str) -> str:
    if isinstance(raw_id, str) and _SAFE_ID_RE.fullmatch(raw_id):
        return raw_id
    seed = raw_id if isinstance(raw_id, str) and raw_id else tag_name
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def _parse_rest_actor(raw: object) -> Actor | None:
    if not isinstance(raw, Mapping):
        return None
    login = login_of(raw)
    if login is None:
        return None
    avatar = avatar_url(raw.get("avatar_url"))
    raw_type = raw.get("type")
    is_bot = (
        (isinstance(raw_type, str) and raw_type.lower() == "bot")
        or login.endswith("[bot]")
        or (avatar is not None and "/in/" in avatar)
    )
    return Actor(
        name=login,
        login=login,
        avatar_url=avatar,
        is_bot=is_bot,
        contributor_id=f"gh:{login}",
    )


def parse_rest_release(
    raw: object,
    *,
    spilled: dict[str, bytes],
) -> ReleaseSummary | None:
    """Validate and project one GitHub REST release object to :class:`ReleaseSummary`.

    Prefers ``node_id`` over numeric ``id`` so release IDs match GraphQL ``RepoPulseMeta``
    identities identically. Spills release bodies ``>= REPO_METADATA_INLINE_RELEASE_NOTES_BYTES``
    into *spilled* using the shared ``release-notes`` blob format.
    """
    if not isinstance(raw, Mapping):
        return None
    raw_tag = raw.get("tag_name")
    if not isinstance(raw_tag, str) or not raw_tag.strip():
        return None
    tag_name = cut_escaped(raw_tag.strip(), 256)[0]

    raw_node_id = raw.get("node_id")
    raw_db_id = raw.get("id")
    id_source: object
    if isinstance(raw_node_id, str) and raw_node_id.strip():
        id_source = raw_node_id.strip()
    elif type(raw_db_id) is int and raw_db_id > 0:
        id_source = str(raw_db_id)
    elif isinstance(raw_db_id, str) and raw_db_id.strip():
        id_source = raw_db_id.strip()
    else:
        id_source = None
    release_id = _safe_release_id(id_source, tag_name)

    raw_name = raw.get("name")
    title = (
        cut_escaped(raw_name.strip(), _MAX_TITLE_BYTES)[0]
        if isinstance(raw_name, str) and raw_name.strip()
        else tag_name
    )
    published_at = _normalize_timestamp(raw.get("published_at"))
    url = safe_http_url(raw.get("html_url"))
    href = url if url is not None else "/view/"
    is_prerelease = raw.get("prerelease") is True
    is_draft = raw.get("draft") is True
    actor = _parse_rest_actor(raw.get("author"))

    notes_excerpt: str | None = None
    notes_blob_key: str | None = None
    raw_body = raw.get("body")
    if isinstance(raw_body, str) and raw_body.strip():
        if escaped_size(raw_body) >= REPO_METADATA_INLINE_RELEASE_NOTES_BYTES:
            body, was_cut = cut_escaped(raw_body, REPO_METADATA_MAX_RELEASE_NOTES_BYTES)
            notes_excerpt = cut_escaped(raw_body, REPO_METADATA_EXCERPT_BYTES)[0]
            notes_blob_key = f"release-{release_id}"
            blob = ReleaseNotesBlob(
                release_id=release_id,
                tag_name=tag_name,
                description=body,
                truncated=was_cut,
            )
            blob_bytes = blob.model_dump_json().encode("utf-8")
            if len(blob_bytes) > RELEASE_NOTES_BLOB_MAX_BYTES:
                raise ValueError("release notes blob exceeds its cache bound")
            spilled[notes_blob_key] = blob_bytes
        else:
            notes_excerpt = cut_escaped(raw_body, REPO_METADATA_INLINE_RELEASE_NOTES_BYTES - 1)[0]

    return ReleaseSummary(
        id=release_id,
        href=href,
        title=title,
        updated_at=published_at,
        actor=actor,
        tag_name=tag_name,
        is_prerelease=is_prerelease,
        is_draft=is_draft,
        published_at=published_at,
        url=url,
        notes_excerpt=notes_excerpt,
        notes_blob_key=notes_blob_key,
    )


def compute_releases_revision(
    releases: Sequence[ReleaseSummary],
    spilled_digests: Mapping[str, str] | None = None,
) -> str:
    """Deterministic SHA-256 hex digest of normalized releases and spilled notes digests."""
    canonical = {
        "releases": [_sanitize_release(rel).model_dump(mode="json") for rel in releases],
        "spilled_notes": dict(sorted((spilled_digests or {}).items())),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _fit_releases_blob(
    *,
    source: str,
    reader: str,
    fetched_at: str,
    complete: bool,
    truncated: bool,
    pages: Sequence[ReleasePage],
    spilled_notes: Mapping[str, bytes],
    spilled_digests: Mapping[str, str],
) -> tuple[RepoReleasesBlob, bytes, dict[str, bytes], dict[str, str]]:
    """Build ``RepoReleasesBlob`` strictly within ``REPO_RELEASES_MAX_BLOB_BYTES``."""
    mutable_pages: list[ReleasePage] = list(pages[:REPO_RELEASES_MAX_PAGES])
    is_complete = complete
    is_truncated = truncated

    while True:
        blob = RepoReleasesBlob(
            source=source,
            reader=reader,
            fetched_at=fetched_at,
            complete=is_complete,
            truncated=is_truncated,
            pages=tuple(mutable_pages),
        )
        encoded = blob.model_dump_json().encode("utf-8")
        if len(encoded) <= REPO_RELEASES_MAX_BLOB_BYTES:
            kept_keys = {
                rel.notes_blob_key for rel in blob.all_releases() if rel.notes_blob_key is not None
            }
            kept_spilled = {k: v for k, v in spilled_notes.items() if k in kept_keys}
            kept_digests = {k: v for k, v in spilled_digests.items() if k in kept_keys}
            return blob, encoded, kept_spilled, kept_digests
        if not mutable_pages:
            raise ValueError("repository releases payload exceeds its cache bound")
        is_complete = False
        is_truncated = True
        last = mutable_pages[-1]
        if len(last.releases) > 1:
            # Drop the trailing release from the last page and invalidate its page ETag.
            mutable_pages[-1] = ReleasePage(
                etag=None,
                has_next=True,
                releases=last.releases[:-1],
            )
        else:
            mutable_pages.pop()


# ── SQLite WAL storage, rate-hold safety, and RO snapshot projection ──────────


def _is_strictly_newer_timestamp(existing_at: str, incoming_at: str) -> bool:
    try:
        return pull_list.parse_stamp(existing_at) > pull_list.parse_stamp(incoming_at)
    except ValueError:
        return existing_at > incoming_at


def _releases_op_key(reader: str) -> str:
    """``repo_ops`` key for one reader's releases row (bare ``""`` for pre-account failures)."""
    return f"{_REPO_RELEASES_OP_PREFIX}{reader}"


def _valid_etag(value: object) -> str | None:
    if (
        isinstance(value, str)
        and "\n" not in value
        and "\r" not in value
        and _ETAG_RE.fullmatch(value) is not None
    ):
        return value
    return None


def _row_order_key(row: RepoReleasesRecord) -> tuple[str, str, int, int, int]:
    """Deterministic freshness order with monotonic ``seq``, SQLite ``rowid``, and auth tie-break."""
    return (
        row.observed_at,
        row.last_refresh.at,
        row.seq,
        row.rowid,
        1 if row.reader else 0,
    )


def _decode_op_row(
    key: object, body: object, rowid: object, *, source: str
) -> RepoReleasesRecord | None:
    if (
        not isinstance(key, str)
        or not key.startswith(_REPO_RELEASES_OP_PREFIX)
        or not isinstance(body, str)
        or type(rowid) is not int
        or len(body.encode("utf-8")) > _REPO_RELEASES_ROW_MAX_BYTES
    ):
        return None
    key_reader = key.removeprefix(_REPO_RELEASES_OP_PREFIX)
    try:
        raw = json.loads(body)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    reader = raw.get("reader")
    row_source = raw.get("source")
    revision = raw.get("revision")
    observed_at = raw.get("observed_at")
    if (
        raw.get("schema_version") != REPO_RELEASES_SCHEMA_VERSION
        or not isinstance(reader, str)
        or reader != key_reader
        or not isinstance(row_source, str)
        or row_source != source
        or not isinstance(revision, str)
        or not isinstance(observed_at, str)
    ):
        return None
    try:
        stamp = PullRefreshStamp.model_validate(
            normalize_persisted_stamp_outcome(raw.get("last_refresh"))
        )
    except (ValueError, ValidationError):
        return None
    raw_seq = raw.get("seq", 0)
    seq = raw_seq if (type(raw_seq) is int and raw_seq >= 0) else 0
    raw_fetched_at = raw.get("fetched_at")
    fetched_at = raw_fetched_at if isinstance(raw_fetched_at, str) and raw_fetched_at else None
    complete = raw.get("complete") is True
    truncated = raw.get("truncated") is True
    raw_cached = raw.get("cached_count", 0)
    cached_count = raw_cached if (type(raw_cached) is int and raw_cached >= 0) else 0
    raw_total = raw.get("total_count")
    total_count = raw_total if (type(raw_total) is int and raw_total >= 0) else None
    return RepoReleasesRecord(
        reader=reader,
        source=row_source,
        revision=revision,
        fetched_at=fetched_at,
        complete=complete,
        truncated=truncated,
        cached_count=cached_count,
        total_count=total_count,
        last_refresh=stamp,
        observed_at=observed_at,
        seq=seq,
        rowid=rowid,
    )


def _select_all_rows(db: sqlite3.Connection, *, source: str) -> list[RepoReleasesRecord]:
    rows = db.execute(
        "SELECT key, body, rowid FROM repo_ops WHERE key >= ? AND key < ?",
        (_REPO_RELEASES_OP_PREFIX, _REPO_RELEASES_OP_UPPER),
    ).fetchall()
    parsed: list[RepoReleasesRecord] = []
    for key, body, rowid in rows:
        decoded = _decode_op_row(key, body, rowid, source=source)
        if decoded is not None:
            parsed.append(decoded)
    return parsed


def _pick_longest_active_hold(
    stamps: Sequence[PullRefreshStamp], *, now: datetime
) -> PullRefreshStamp | None:
    holding = [stamp for stamp in stamps if pull_list.rate_limit_holds(stamp, now=now)]
    if not holding:
        return None
    return max(
        holding,
        key=lambda stamp: (
            pull_list.parse_stamp(stamp.reset_at) if stamp.reset_at is not None else now,
            stamp.at,
        ),
    )


def _active_durable_hold(
    rows: Sequence[RepoReleasesRecord], *, now: datetime
) -> PullRefreshStamp | None:
    return _pick_longest_active_hold([row.last_refresh for row in rows], now=now)


def _active_rate_hold(
    rows: Sequence[RepoReleasesRecord],
    *,
    home: Path,
    source: str,
    now: datetime,
    catalog_stamp: PullRefreshStamp | None = None,
) -> PullRefreshStamp | None:
    """Check active rate-limit holds across ALL ``repo_releases:*`` rows, ``_UNWRITTEN``, and catalog."""
    candidates = [row.last_refresh for row in rows]
    unwritten = _UNWRITTEN.last_refresh(home, source, None)
    if unwritten is not None:
        candidates.append(unwritten)
    if catalog_stamp is not None:
        candidates.append(catalog_stamp)
    return _pick_longest_active_hold(candidates, now=now)


def _read_list_refresh_in_tx(db: sqlite3.Connection) -> PullRefreshStamp | None:
    row = select_repo_op(db, _LIST_REFRESH_ALL_KEY)
    if row is None:
        return None
    try:
        return parse_refresh_stamp_json(row.body)
    except (ValueError, ValidationError):
        return None


def _read_repo_metadata_in_tx(
    db: sqlite3.Connection, *, reader: str, source: str
) -> RepoMetadataRecord | None:
    row = db.execute(
        "SELECT reader, source, revision, payload_json, stamp_json, observed_at "
        "FROM repo_metadata WHERE reader = ? AND source = ?",
        (reader, source),
    ).fetchone()
    if row is None:
        return None
    row_reader, row_source, rev, payload_json, stamp_json, observed_at = row
    if (
        not isinstance(row_reader, str)
        or not isinstance(row_source, str)
        or row_source != source
        or not isinstance(rev, str)
        or not isinstance(payload_json, str)
        or not isinstance(stamp_json, str)
        or not isinstance(observed_at, str)
    ):
        return None
    try:
        stamp = parse_refresh_stamp_json(stamp_json)
    except (ValueError, ValidationError):
        return None
    payload: RepoMetadataPayload | None = None
    if payload_json and len(payload_json.encode("utf-8")) <= REPO_METADATA_MAX_PAYLOAD_BYTES:
        with contextlib.suppress(ValueError, ValidationError):
            payload = RepoMetadataPayload.model_validate_json(payload_json)
    return RepoMetadataRecord(
        reader=row_reader,
        source=row_source,
        revision=rev if payload is not None else "",
        payload=payload,
        last_refresh=stamp,
        observed_at=observed_at,
    )


def _empty_snapshot() -> ReleasesSnapshot:
    return ReleasesSnapshot(
        active_reader=None,
        releases_row=None,
        releases_blob=None,
        durable_stamp=None,
        active_hold=None,
        catalog_rate_hold=None,
        metadata_payload=None,
        metadata_revision="",
        metadata_reader=None,
    )


def _read_releases_snapshot_parts(
    home: Path,
    slug: str,
    source: str,
    *,
    reader: str | None = None,
) -> ReleasesSnapshot:
    """Read ``repo_releases`` metadata, Tier 2 blob, and ``repo_metadata`` preview in ONE RO snapshot."""

    def query(
        db: sqlite3.Connection, version: int, checkpoint: CatalogState | None
    ) -> tuple[
        str | None,
        RepoReleasesRecord | None,
        BlobMeta | None,
        PullRefreshStamp | None,
        PullRefreshStamp | None,
        PullRefreshStamp | None,
        RepoMetadataPayload | None,
        str,
        str | None,
    ]:
        now_dt = pull_list.utc_now()
        all_rows = _select_all_rows(db, source=source) if version >= 5 else []
        row_by_reader = {row.reader: row for row in all_rows}
        catalog_stamp = _read_list_refresh_in_tx(db) if version >= 5 else None
        catalog_hold = (
            catalog_stamp
            if catalog_stamp is not None and pull_list.rate_limit_holds(catalog_stamp, now=now_dt)
            else None
        )
        active_hold = _active_durable_hold(all_rows, now=now_dt)
        latest_row = max(all_rows, key=_row_order_key) if all_rows else None
        durable_stamp = (
            active_hold
            if active_hold is not None
            else (latest_row.last_refresh if latest_row is not None else None)
        )
        effective_stamp = _UNWRITTEN.last_refresh(home, source, durable_stamp)

        active_reader: str | None = reader
        releases_row: RepoReleasesRecord | None = None
        if active_reader is not None:
            releases_row = row_by_reader.get(active_reader)
        elif effective_stamp is not None and effective_stamp.reader is not None:
            active_reader = effective_stamp.reader
            releases_row = row_by_reader.get(active_reader)
        else:
            payload_rows = [row for row in all_rows if row.reader and row.revision]
            if payload_rows:
                releases_row = max(payload_rows, key=_row_order_key)
                active_reader = releases_row.reader
            elif version >= 7:
                meta_row = db.execute(
                    "SELECT reader FROM repo_metadata WHERE source = ? AND reader != '' "
                    "ORDER BY observed_at DESC, rowid DESC LIMIT 1",
                    (source,),
                ).fetchone()
                if meta_row is not None and isinstance(meta_row[0], str) and meta_row[0]:
                    active_reader = meta_row[0]
            if active_reader is None and checkpoint is not None and checkpoint.source == source:
                active_reader = checkpoint.reader

        blob_meta: BlobMeta | None = None
        if version >= 5 and active_reader:
            candidate = select_blob_meta(db, REPO_RELEASES_BLOB_KIND, active_reader)
            if candidate is not None and candidate.reader == active_reader:
                blob_meta = candidate

        metadata_payload: RepoMetadataPayload | None = None
        metadata_revision = ""
        metadata_reader: str | None = None
        if version >= 7 and active_reader:
            md_record = _read_repo_metadata_in_tx(db, reader=active_reader, source=source)
            effective_md_stamp = repo_metadata_last_refresh(home, source, md_record)
            md_mismatch = (
                effective_md_stamp is not None
                and effective_md_stamp.reader is not None
                and effective_md_stamp.reader != active_reader
            )
            if md_record is not None and md_record.payload is not None and not md_mismatch:
                metadata_payload = md_record.payload
                metadata_revision = md_record.revision
                metadata_reader = active_reader

        return (
            active_reader,
            releases_row,
            blob_meta,
            durable_stamp,
            active_hold,
            catalog_hold,
            metadata_payload,
            metadata_revision,
            metadata_reader,
        )

    default_tuple: tuple[
        str | None,
        RepoReleasesRecord | None,
        BlobMeta | None,
        PullRefreshStamp | None,
        PullRefreshStamp | None,
        PullRefreshStamp | None,
        RepoMetadataPayload | None,
        str,
        str | None,
    ] = (None, None, None, None, None, None, None, "", None)

    (
        active_reader,
        releases_row,
        blob_meta,
        durable_stamp,
        active_hold,
        catalog_hold,
        metadata_payload,
        metadata_revision,
        metadata_reader,
    ) = catalog_read_snapshot(
        home,
        slug,
        query,
        default=default_tuple,
        read_opcodes=RELEASES_READ_OPCODES,
    )

    releases_blob: RepoReleasesBlob | None = None
    if blob_meta is not None and active_reader:
        found = catalog_blob_store(home, slug).read_bytes(
            REPO_RELEASES_BLOB_KIND,
            active_reader,
            max_bytes=REPO_RELEASES_MAX_BLOB_BYTES,
            shared="refuse",
            initial_meta=blob_meta,
        )
        if (
            found.status == "ok"
            and found.data is not None
            and found.meta is not None
            and found.meta.reader == active_reader
        ):
            try:
                parsed_blob = RepoReleasesBlob.model_validate_json(found.data)
            except (ValueError, ValidationError):
                parsed_blob = None
            if (
                parsed_blob is not None
                and parsed_blob.source == source
                and parsed_blob.reader == active_reader
            ):
                releases_blob = parsed_blob

    return ReleasesSnapshot(
        active_reader=active_reader,
        releases_row=releases_row,
        releases_blob=releases_blob,
        durable_stamp=durable_stamp,
        active_hold=active_hold,
        catalog_rate_hold=catalog_hold,
        metadata_payload=metadata_payload,
        metadata_revision=metadata_revision,
        metadata_reader=metadata_reader,
    )


def read_releases_snapshot(
    repository: ListedRepository | None,
    *,
    reader: str | None = None,
) -> ReleasesSnapshot:
    """Read ``repo_releases`` metadata, Tier 2 blob, and ``repo_metadata`` preview in ONE RO snapshot."""
    if repository is None:
        return _empty_snapshot()
    return _read_releases_snapshot_parts(
        repository.home, repository.slug, repository.source, reader=reader
    )


def read_repo_releases(
    home: Path,
    slug: str,
    source: str,
    *,
    reader: str | None = None,
) -> tuple[RepoReleasesRecord | None, RepoReleasesBlob | None]:
    """Read one reader's ``repo_releases`` metadata row and Tier 2 blob strictly read-only."""
    snap = _read_releases_snapshot_parts(home, slug, source, reader=reader)
    return snap.releases_row, snap.releases_blob


def _find_in_metadata(payload: RepoMetadataPayload, release_id: str) -> ReleaseSummary | None:
    for rel in payload.releases:
        if rel.id == release_id:
            return rel
    latest = payload.repository.standing.latest_release
    if latest is not None and latest.id == release_id:
        return latest
    return None


def _find_in_releases(blob: RepoReleasesBlob, release_id: str) -> ReleaseSummary | None:
    for rel in blob.all_releases():
        if rel.id == release_id:
            return rel
    return None


def _load_notes_text(
    repository: ListedRepository,
    release: ReleaseSummary,
    *,
    reader: str,
) -> tuple[str, bool]:
    if release.notes_blob_key is not None:
        blob = read_release_notes(
            repository.home,
            repository.slug,
            release.notes_blob_key,
            reader=reader,
        )
        if blob is not None:
            return blob.description, bool(blob.truncated)
        return release.notes_excerpt or "", True
    return release.notes_excerpt or "", False


def find_cached_release(
    repository: ListedRepository,
    release_id: str,
) -> tuple[ReleaseSummary, str, str, bool] | None:
    """Resolve one cached release and its notes text across ``repo_releases`` and ``repo_metadata``.

    Strictly read-only with zero filesystem side effects and full reader isolation.
    Returns ``(release, revision, notes_text, truncated)`` or ``None``.
    """
    snap = read_releases_snapshot(repository)
    rel_blob = snap.releases_blob
    rel_row = snap.releases_row
    rel_reader = snap.active_reader if (rel_blob is not None and snap.active_reader) else None

    md_record = read_repo_metadata_row(repository.home, repository.slug, repository.source)
    md_stamp = repo_metadata_last_refresh(repository.home, repository.source, md_record)
    md_mismatch = (
        md_record is not None
        and md_stamp is not None
        and md_stamp.reader is not None
        and md_stamp.reader != md_record.reader
    )
    md_valid = (
        md_record is not None
        and md_record.payload is not None
        and not md_mismatch
        and (snap.active_reader is None or md_record.reader == snap.active_reader)
    )

    candidates: list[tuple[str, ReleaseSummary, str, str]] = []
    if rel_blob is not None and rel_reader is not None:
        found_in_rel = _find_in_releases(rel_blob, release_id)
        if found_in_rel is not None:
            rel_rev = (
                rel_row.revision
                if (rel_row is not None and rel_row.revision)
                else compute_releases_revision(rel_blob.all_releases())
            )
            candidates.append((rel_blob.fetched_at, found_in_rel, rel_rev, rel_reader))
    if md_valid:
        assert md_record is not None and md_record.payload is not None
        found_in_md = _find_in_metadata(md_record.payload, release_id)
        if found_in_md is not None:
            candidates.append(
                (md_record.payload.fetched_at, found_in_md, md_record.revision, md_record.reader)
            )
    if not candidates:
        return None
    # Prefer the fresher snapshot when both hold the release (ties preserve repo_releases first).
    _fetched_at, release, revision, chosen_reader = max(
        candidates,
        key=lambda item: (
            item[0],
            1 if item[2] != (md_record.revision if md_record else "") else 0,
        ),
    )
    text, truncated = _load_notes_text(repository, release, reader=chosen_reader)
    return _sanitize_release(release), revision, text, truncated


def last_refresh(
    home: Path, source: str, snapshot: ReleasesSnapshot | None = None
) -> PullRefreshStamp | None:
    durable = snapshot.durable_stamp if snapshot is not None else None
    return _UNWRITTEN.last_refresh(home, source, durable)


def remaining_freshness(stamp: PullRefreshStamp | None) -> float:
    if stamp is not None and gh_budget.network_error_recovered(stamp.outcome, stamp.at):
        return 0.0
    return snapshot_freshness(stamp, REPO_RELEASES_FRESH_FOR_S)


def _shared_hold_stamps(repository: ListedRepository, *, now: datetime) -> list[PullRefreshStamp]:
    stamps: list[PullRefreshStamp] = []
    if (
        persisted := gh_budget.read_persisted_rate_hold(repository.home, repository.slug, now=now)
    ) is not None:
        stamps.append(
            PullRefreshStamp(
                outcome="rate_limited",
                message="GitHub's API rate limit is exhausted",
                reset_at=persisted.reset_at,
                at=persisted.observed_at,
            )
        )
    return stamps


def _rate_hold_from_snapshot(
    repository: ListedRepository, snapshot: ReleasesSnapshot
) -> PullRefreshStamp | None:
    now = pull_list.utc_now()
    candidates: list[PullRefreshStamp] = []
    if snapshot.active_hold is not None:
        candidates.append(snapshot.active_hold)
    unwritten = _UNWRITTEN.last_refresh(repository.home, repository.source, None)
    if unwritten is not None:
        candidates.append(unwritten)
    if snapshot.catalog_rate_hold is not None:
        candidates.append(snapshot.catalog_rate_hold)
    candidates.extend(_shared_hold_stamps(repository, now=now))
    return _pick_longest_active_hold(candidates, now=now)


def _rate_hold(repository: ListedRepository) -> PullRefreshStamp | None:
    now = pull_list.utc_now()

    def query(
        db: sqlite3.Connection, version: int, _state: CatalogState | None
    ) -> PullRefreshStamp | None:
        rows = _select_all_rows(db, source=repository.source) if version >= 5 else []
        catalog_stamp = _read_list_refresh_in_tx(db) if version >= 5 else None
        return _active_rate_hold(
            rows,
            home=repository.home,
            source=repository.source,
            now=now,
            catalog_stamp=catalog_stamp,
        )

    candidates: list[PullRefreshStamp] = []
    own = catalog_read_snapshot(repository.home, repository.slug, query, default=None)
    if own is not None:
        candidates.append(own)
    else:
        fallback = rate_hold(
            repository, _UNWRITTEN.last_refresh(repository.home, repository.source, None)
        )
        if fallback is not None:
            candidates.append(fallback)
    candidates.extend(_shared_hold_stamps(repository, now=now))
    return _pick_longest_active_hold(candidates, now=now)


def refresh_verdict_from_snapshot(
    repository: ListedRepository,
    snapshot: ReleasesSnapshot,
    *,
    retry: bool = False,
    speculative: bool = False,
) -> RefreshVerdict:
    """What a releases ask gets now, from a pre-read snapshot (zero extra SQLite reads)."""
    stamp = last_refresh(repository.home, repository.source, snapshot)
    # Self-heal immediately if a previously succeeded row lost its Tier 2 blob on disk.
    blob_lost = (
        snapshot.releases_row is not None
        and bool(snapshot.releases_row.revision)
        and snapshot.releases_blob is None
        and stamp is not None
        and stamp.outcome == "succeeded"
    )
    return snapshot_verdict(
        held=_rate_hold_from_snapshot(repository, snapshot),
        retry=retry,
        stamp=stamp,
        fresh_for_s=0.0 if blob_lost else REPO_RELEASES_FRESH_FOR_S,
        resources=("core",),
        speculative=speculative,
    )


def refresh_wanted_from_snapshot(
    repository: ListedRepository,
    snapshot: ReleasesSnapshot,
    *,
    retry: bool = False,
    speculative: bool = False,
) -> bool:
    """Decide whether a releases refresh is due using a pre-read snapshot (zero extra SQLite reads)."""
    verdict = refresh_verdict_from_snapshot(
        repository, snapshot, retry=retry, speculative=speculative
    )
    return verdict == "due"


def envelope_hold(view: ReleasesView, snapshot: ReleasesSnapshot) -> RefreshHold | None:
    """The hold the page's own automatic ask for *view* meets now; none while its job runs.

    Every envelope names this one, whichever ask it answers, a read or a POST: a
    speculative warm-up refused by its own share, or a reader's retry, learns its verdict
    from the POST's ``refresh`` and never leaves the page a hold its automatic ask would
    not meet.
    """
    if view.repository is None or view.refreshing:
        return None
    return verdict_hold(refresh_verdict_from_snapshot(view.repository, snapshot))


def refresh_wanted(
    repository: ListedRepository, *, retry: bool = False, speculative: bool = False
) -> bool:
    """Whether an ask reads paginated releases from GitHub now. Blocking, never calls ``gh``."""
    snapshot = read_releases_snapshot(repository)
    return refresh_wanted_from_snapshot(repository, snapshot, retry=retry, speculative=speculative)


def publish_repo_releases(
    repository: ListedRepository,
    *,
    reader: str | None,
    blob: RepoReleasesBlob | None,
    blob_bytes: bytes | None,
    revision: str,
    stamp: PullRefreshStamp,
    spilled_notes: Mapping[str, bytes] | None = None,
    retained_notes_keys: Sequence[str] = (),
) -> bool:
    """Commit ``repo_releases`` Tier 2 blob, spilled ``release-notes`` blobs, and ``repo_ops`` atomically.

    Staging runs lock-free outside SQLite (Model 3 Step 1). Step 2 verifies source identity,
    staged blob liveness, cross-key active rate-limit holds, and monotonic ``observed_at`` /
    ``seq`` inside one short ``BEGIN IMMEDIATE`` transaction, coordinating ``release-notes``
    ownership with :mod:`.repo_metadata` via ``blob_meta.meta_json``.
    """
    source_matches(repository)
    scoped_spilled: list[tuple[str, bytes]] = []
    active_notes_keys: set[str] = set()
    if blob is not None:
        if not reader or blob_bytes is None:
            raise ValueError("a successful repository releases payload requires a reader and bytes")
        if len(blob_bytes) > REPO_RELEASES_MAX_BLOB_BYTES:
            raise ValueError("repository releases payload exceeds its cache bound")
        for blob_key, note_bytes in (spilled_notes or {}).items():
            scoped_key = release_notes_entity_key(reader, blob_key)
            if len(note_bytes) > RELEASE_NOTES_BLOB_MAX_BYTES:
                raise ValueError("release notes blob exceeds its cache bound")
            scoped_spilled.append((scoped_key, note_bytes))
            active_notes_keys.add(scoped_key)
        for blob_key in retained_notes_keys:
            active_notes_keys.add(release_notes_entity_key(reader, blob_key))
    elif spilled_notes or retained_notes_keys:
        raise ValueError("spilled release notes require a repository releases payload")

    target_reader = reader if reader is not None else ""
    home, slug = repository.home, repository.slug
    blobs_relative = source_pulls_blobs(slug)
    store = catalog_blob_store(home, slug, source_label=repository.source)

    def _is_referenced(blob_sha256: str) -> bool:
        return catalog_read_v5(
            home,
            slug,
            lambda db: blob_is_referenced(db, blob_sha256),
            default=False,
            strict=True,
        )

    for _ in range(_COMMIT_MAX_ATTEMPTS):
        staged_main: StagedBlob | None = store.stage(blob_bytes) if blob_bytes is not None else None
        staged_notes: list[tuple[str, StagedBlob]] = [
            (scoped_key, store.stage(note_bytes)) for scoped_key, note_bytes in scoped_spilled
        ]

        def apply(
            db: sqlite3.Connection,
            current_main: StagedBlob | None = staged_main,
            current_notes: list[tuple[str, StagedBlob]] = staged_notes,
        ) -> tuple[bool, bool, list[tuple[str, int | None]]]:
            source_matches(repository)
            if current_main is not None and not blob_still_staged(
                home, blobs_relative, current_main
            ):
                return False, True, []
            for _key, staged in current_notes:
                if not blob_still_staged(home, blobs_relative, staged):
                    return False, True, []

            all_rows = _select_all_rows(db, source=repository.source)
            existing_target = next((row for row in all_rows if row.reader == target_reader), None)
            next_seq = max((row.seq for row in all_rows), default=0) + 1
            now_utc = pull_list.utc_now()
            active_rate_hold = stamp.outcome == "rate_limited" and pull_list.rate_limit_holds(
                stamp, now=now_utc
            )
            existing_any_hold = _active_rate_hold(
                all_rows, home=home, source=repository.source, now=now_utc
            )
            if existing_any_hold is not None and not active_rate_hold:
                return False, False, []
            if (
                active_rate_hold
                and existing_target is not None
                and pull_list.rate_limit_holds(existing_target.last_refresh, now=now_utc)
                and existing_target.last_refresh.reset_at is not None
                and stamp.reset_at is not None
                and _is_strictly_newer_timestamp(
                    existing_target.last_refresh.reset_at, stamp.reset_at
                )
            ):
                return False, False, []
            if (
                existing_target is not None
                and not active_rate_hold
                and _is_strictly_newer_timestamp(existing_target.observed_at, stamp.at)
            ):
                return False, False, []

            replaced: list[tuple[str, int | None]] = []
            if blob is not None and current_main is not None:
                assert reader is not None
                prior_main = select_blob_meta(db, REPO_RELEASES_BLOB_KIND, reader)
                old_main_mtime = (
                    stat_blob_mtime_ns(home, blobs_relative, prior_main.blob_sha256)
                    if prior_main is not None and prior_main.blob_sha256 != current_main.blob_sha256
                    else None
                )
                replaced_main = upsert_blob_meta(
                    db,
                    BlobMeta(
                        kind=REPO_RELEASES_BLOB_KIND,
                        entity_key=reader,
                        revision=revision,
                        blob_sha256=current_main.blob_sha256,
                        byte_size=current_main.byte_size,
                        reader=reader,
                        observed_at=stamp.at,
                    ),
                )
                if replaced_main is not None:
                    replaced.append((replaced_main, old_main_mtime))

                staged_keys: set[str] = set()
                for scoped_key, staged in current_notes:
                    staged_keys.add(scoped_key)
                    prior_note = select_blob_meta(db, RELEASE_NOTES_BLOB_KIND, scoped_key)
                    old_note_mtime = (
                        stat_blob_mtime_ns(home, blobs_relative, prior_note.blob_sha256)
                        if prior_note is not None and prior_note.blob_sha256 != staged.blob_sha256
                        else None
                    )
                    owners = (
                        release_notes_owners(prior_note.meta_json) | {RELEASE_NOTES_OWNER_RELEASES}
                        if prior_note is not None
                        else {RELEASE_NOTES_OWNER_RELEASES}
                    )
                    replaced_note = upsert_blob_meta(
                        db,
                        BlobMeta(
                            kind=RELEASE_NOTES_BLOB_KIND,
                            entity_key=scoped_key,
                            revision=revision,
                            blob_sha256=staged.blob_sha256,
                            byte_size=staged.byte_size,
                            reader=reader,
                            observed_at=stamp.at,
                            meta_json=encode_release_notes_owners(owners),
                        ),
                    )
                    if replaced_note is not None:
                        replaced.append((replaced_note, old_note_mtime))

                # Ensure 304-retained release-notes rows carry the repo_releases owner tag.
                for retained_key in active_notes_keys - staged_keys:
                    prior_note = select_blob_meta(db, RELEASE_NOTES_BLOB_KIND, retained_key)
                    if prior_note is not None:
                        owners = release_notes_owners(prior_note.meta_json) | {
                            RELEASE_NOTES_OWNER_RELEASES
                        }
                        encoded_owners = encode_release_notes_owners(owners)
                        if encoded_owners != prior_note.meta_json:
                            db.execute(
                                "UPDATE blob_meta SET meta_json = ? "
                                "WHERE kind = ? AND entity_key = ?",
                                (encoded_owners, RELEASE_NOTES_BLOB_KIND, retained_key),
                            )

                # Prune retired release-notes rows for this reader without disturbing repo_metadata.
                stale_rows = db.execute(
                    "SELECT entity_key, blob_sha256, meta_json "
                    "FROM blob_meta WHERE kind = ? AND reader = ?",
                    (RELEASE_NOTES_BLOB_KIND, reader),
                ).fetchall()
                for stale_key, stale_sha, stale_meta_json in stale_rows:
                    if not isinstance(stale_key, str) or stale_key in active_notes_keys:
                        continue
                    existing_owners = (
                        release_notes_owners(stale_meta_json)
                        if isinstance(stale_meta_json, str)
                        else {RELEASE_NOTES_OWNER_RELEASES}
                    )
                    if RELEASE_NOTES_OWNER_RELEASES not in existing_owners:
                        continue
                    remaining = existing_owners - {RELEASE_NOTES_OWNER_RELEASES}
                    if remaining:
                        db.execute(
                            "UPDATE blob_meta SET meta_json = ? WHERE kind = ? AND entity_key = ?",
                            (
                                encode_release_notes_owners(remaining),
                                RELEASE_NOTES_BLOB_KIND,
                                stale_key,
                            ),
                        )
                        continue
                    db.execute(
                        "DELETE FROM blob_meta WHERE kind = ? AND entity_key = ?",
                        (RELEASE_NOTES_BLOB_KIND, stale_key),
                    )
                    if isinstance(stale_sha, str):
                        old_mtime = stat_blob_mtime_ns(home, blobs_relative, stale_sha)
                        replaced.append((stale_sha, old_mtime))

                all_rels = blob.all_releases()
                final_revision = revision
                final_fetched_at: str | None = blob.fetched_at
                final_complete = bool(blob.complete)
                final_truncated = bool(blob.truncated)
                final_cached_count = len(all_rels)
                final_total_count: int | None = len(all_rels) if blob.complete else None
            elif existing_target is not None:
                # Preserve last-known-good metadata on failure.
                final_revision = existing_target.revision
                final_fetched_at = existing_target.fetched_at
                final_complete = existing_target.complete
                final_truncated = existing_target.truncated
                final_cached_count = existing_target.cached_count
                final_total_count = existing_target.total_count
            else:
                final_revision = ""
                final_fetched_at = None
                final_complete = False
                final_truncated = False
                final_cached_count = 0
                final_total_count = None

            observed_at = stamp.at
            if active_rate_hold:
                for row in all_rows:
                    if _is_strictly_newer_timestamp(row.observed_at, observed_at):
                        observed_at = row.observed_at
            elif existing_target is not None and _is_strictly_newer_timestamp(
                existing_target.observed_at, observed_at
            ):
                observed_at = existing_target.observed_at

            encoded_body = json.dumps(
                {
                    "schema_version": REPO_RELEASES_SCHEMA_VERSION,
                    "reader": target_reader,
                    "source": repository.source,
                    "revision": final_revision,
                    "fetched_at": final_fetched_at,
                    "complete": final_complete,
                    "truncated": final_truncated,
                    "cached_count": final_cached_count,
                    "total_count": final_total_count,
                    "last_refresh": stamp.model_dump(mode="json"),
                    "observed_at": observed_at,
                    "seq": next_seq,
                },
                separators=(",", ":"),
                ensure_ascii=False,
            )
            if len(encoded_body.encode("utf-8")) > _REPO_RELEASES_ROW_MAX_BYTES:
                raise ValueError("repository releases operational row exceeds its cache bound")

            upsert_repo_op(
                db, _releases_op_key(target_reader), encoded_body, updated_at=observed_at
            )
            if target_reader and blob is not None and not active_rate_hold:
                db.execute("DELETE FROM repo_ops WHERE key = ?", (_releases_op_key(""),))
            return True, False, replaced

        committed, retry_stage, replaced_blobs = catalog_write_tx(
            home, slug, apply, source_label=repository.source
        )
        if retry_stage:
            continue
        if committed:
            _UNWRITTEN.written(repository)
            for replaced_sha, old_mtime in replaced_blobs:
                unlink_unreferenced_blob_best_effort(
                    home,
                    blobs_relative,
                    replaced_sha,
                    expected_mtime_ns=old_mtime,
                    is_referenced=_is_referenced,
                )
        else:
            all_staged = [
                *([] if staged_main is None else [staged_main]),
                *(s for _, s in staged_notes),
            ]
            for staged in all_staged:
                if staged.created_new:
                    unlink_unreferenced_blob_best_effort(
                        home,
                        blobs_relative,
                        staged.blob_sha256,
                        expected_mtime_ns=staged.mtime_ns,
                        is_referenced=_is_referenced,
                    )
        return committed

    raise OSError("could not commit repository releases after concurrent blob sweeps")


# ── Background paginated REST refresh ─────────────────────────────────────────


async def _check_hold(repository: ListedRepository) -> None:
    await check_hold(partial(_rate_hold, repository))


def _verified_prior_notes(
    repository: ListedRepository,
    reader: str,
    prior_pages: Sequence[ReleasePage],
) -> dict[str, str]:
    """Return ``{blob_key: blob_sha256}`` for all currently verified spilled notes of *reader*."""
    key_to_scoped: dict[str, str] = {}
    for page in prior_pages:
        for rel in page.releases:
            if rel.notes_blob_key is not None:
                with contextlib.suppress(ValueError):
                    key_to_scoped[rel.notes_blob_key] = release_notes_entity_key(
                        reader, rel.notes_blob_key
                    )
    if not key_to_scoped:
        return {}
    stamps = catalog_blob_store(repository.home, repository.slug).read_stamps(
        RELEASE_NOTES_BLOB_KIND, list(key_to_scoped.values())
    )
    return {
        blob_key: stamps[scoped][1]
        for blob_key, scoped in key_to_scoped.items()
        if scoped in stamps
    }


async def _fetch_releases_page(
    repository: ListedRepository,
    page_index: int,
    *,
    cached_page: ReleasePage | None,
    verified_notes: Mapping[str, str],
) -> tuple[ReleasePage, dict[str, bytes], dict[str, str], list[str], bool]:
    """Fetch one 100-item releases page slot with conditional ETag and ``PageTooLargeError`` step-down.

    Returns ``(page, newly_spilled_bytes, note_digests, retained_note_keys, stepped_down_cut)``.
    """
    prior_etag = _valid_etag(cached_page.etag) if cached_page is not None else None
    if (
        cached_page is not None
        and prior_etag is not None
        and any(
            rel.notes_blob_key is not None and rel.notes_blob_key not in verified_notes
            for rel in cached_page.releases
        )
    ):
        # Drop conditional ETag if any spilled note on the cached page vanished on disk so
        # this refresh self-heals unconditionally.
        prior_etag = None

    full_path = (
        f"repos/{repository.owner}/{repository.repo}/releases"
        f"?per_page={REPO_RELEASES_PAGE_SIZE}&page={page_index + 1}"
    )
    await _check_hold(repository)
    try:
        response = await get_response(full_path, etag=prior_etag, now=pull_list.utc_now())
    except PageTooLargeError:
        return await _fetch_stepped_down_page(repository, page_index)

    if response.status == 304:
        if cached_page is None or prior_etag is None:
            raise unconditional_304()
        has_next = response.has_next_page if "link" in response.headers else cached_page.has_next
        new_etag = _valid_etag(response.etag) or prior_etag
        reused = cached_page.model_copy(update={"etag": new_etag, "has_next": has_next})
        retained = [rel.notes_blob_key for rel in reused.releases if rel.notes_blob_key is not None]
        digests = {key: verified_notes[key] for key in retained if key in verified_notes}
        return reused, {}, digests, retained, False

    raw = response_json(response)
    if not isinstance(raw, list) or len(raw) > REPO_RELEASES_PAGE_SIZE:
        raise PullDataError(
            "gh_failed", "GitHub answered with a releases list Metabrowser cannot read"
        )
    spilled: dict[str, bytes] = {}
    parsed: list[ReleaseSummary] = []
    for item in raw:
        rel = parse_rest_release(item, spilled=spilled)
        if rel is not None:
            parsed.append(rel)
    digests = {k: hashlib.sha256(v).hexdigest() for k, v in spilled.items()}
    page = ReleasePage(
        etag=_valid_etag(response.etag),
        has_next=response.has_next_page,
        releases=tuple(parsed),
    )
    return page, spilled, digests, [], False


async def _fetch_stepped_down_page(
    repository: ListedRepository,
    page_index: int,
) -> tuple[ReleasePage, dict[str, bytes], dict[str, str], list[str], bool]:
    """Read one 100-slot window in smaller pages after ``PageTooLargeError`` on ``per_page=100``."""
    start = page_index * REPO_RELEASES_PAGE_SIZE
    end = start + REPO_RELEASES_PAGE_SIZE
    offset = start
    size = _RELEASES_PAGE_SIZES[1]  # 50
    spilled: dict[str, bytes] = {}
    parsed: list[ReleaseSummary] = []
    has_next = False
    cut = False

    for _attempt in range(_MAX_STEPDOWN_REQUESTS):
        if offset >= end:
            break
        await _check_hold(repository)
        path = (
            f"repos/{repository.owner}/{repository.repo}/releases"
            f"?per_page={size}&page={offset // size + 1}"
        )
        try:
            response = await get_response(path, etag=None, now=pull_list.utc_now())
        except PageTooLargeError as exc:
            smaller = next(
                (cand for cand in _RELEASES_PAGE_SIZES if cand < size and offset % cand == 0),
                None,
            )
            if smaller is None:
                raise PullDataError(
                    "record_too_large",
                    "GitHub's repository releases response is larger than Metabrowser can read",
                ) from exc
            size = smaller
            continue
        if response.status == 304:
            raise unconditional_304()
        raw = response_json(response)
        if not isinstance(raw, list) or len(raw) > size:
            raise PullDataError(
                "gh_failed", "GitHub answered with a releases list Metabrowser cannot read"
            )
        for item in raw:
            if len(parsed) >= REPO_RELEASES_PAGE_SIZE:
                break
            rel = parse_rest_release(item, spilled=spilled)
            if rel is not None:
                parsed.append(rel)
        offset += len(raw)
        has_next = response.has_next_page
        if not raw or not has_next:
            break
        size = max(cand for cand in _RELEASES_PAGE_SIZES[1:] if offset % cand == 0)
    else:
        if offset < end and has_next:
            cut = True

    digests = {k: hashlib.sha256(v).hexdigest() for k, v in spilled.items()}
    # Stepped-down pages carry no conditional ETag because they did not come from per_page=100.
    page = ReleasePage(etag=None, has_next=has_next, releases=tuple(parsed))
    return page, spilled, digests, [], cut


async def refresh_repo_releases(
    repository: ListedRepository,
    *,
    slot: contextlib.AbstractAsyncContextManager[None] | None = None,
    retry: bool = False,
    speculative: bool = False,
) -> None:
    """Refresh paginated GitHub releases via conditional-ETag REST pages."""
    if not await decide_again(
        partial(refresh_wanted, repository, retry=retry, speculative=speculative)
    ):
        return
    if gh_budget.connectivity_defer(retry=retry):
        return
    reader: str | None = None
    try:
        refusal = await asyncio.to_thread(catalog_refusal, repository.home, repository.slug)
        if refusal is not None:
            kind, why = refusal
            if kind == "newer":
                raise NewerCatalogError(why)
            raise UnknownCatalogError(why)

        repository = await claim_source(repository)
        async with slot if slot is not None else contextlib.nullcontext():
            await _check_hold(repository)
            with reuse_verified_account(now=pull_list.utc_now()):
                login = await active_account()
            reader = f"gh:{login}"

        _prior_row, prior_blob = await asyncio.to_thread(
            read_repo_releases,
            repository.home,
            repository.slug,
            repository.source,
            reader=reader,
        )
        prior_pages: tuple[ReleasePage, ...] = (
            prior_blob.pages if (prior_blob is not None and prior_blob.reader == reader) else ()
        )
        verified_notes = await asyncio.to_thread(
            _verified_prior_notes, repository, reader, prior_pages
        )

        pages: list[ReleasePage] = []
        spilled_notes: dict[str, bytes] = {}
        spilled_digests: dict[str, str] = {}
        retained_keys: list[str] = []
        used_bytes = 0
        complete = False
        truncated = False
        total_items = 0

        for page_index in range(REPO_RELEASES_MAX_PAGES):
            cached_page = prior_pages[page_index] if page_index < len(prior_pages) else None
            async with slot if slot is not None else contextlib.nullcontext():
                (
                    page,
                    page_spilled,
                    page_digests,
                    page_retained,
                    page_cut,
                ) = await _fetch_releases_page(
                    repository,
                    page_index,
                    cached_page=cached_page,
                    verified_notes=verified_notes,
                )
            page_bytes = len(page.model_dump_json().encode("utf-8"))
            if used_bytes + page_bytes > REPO_RELEASES_MAX_BLOB_BYTES - _ENVELOPE_HEADROOM_BYTES:
                truncated = True
                break
            pages.append(page)
            used_bytes += page_bytes
            spilled_notes.update(page_spilled)
            spilled_digests.update(page_digests)
            retained_keys.extend(page_retained)
            total_items += len(page.releases)
            if page_cut:
                truncated = True
                break
            if not page.has_next:
                complete = True
                break
            if total_items >= REPO_RELEASES_MAX_ITEMS or page_index + 1 >= REPO_RELEASES_MAX_PAGES:
                truncated = True
                break
            await asyncio.sleep(0)

        async with slot if slot is not None else contextlib.nullcontext():
            await _check_hold(repository)
            with reuse_verified_account(now=pull_list.utc_now()):
                if await active_account() != login:
                    invalidate_account_cache()
                    raise PullDataError(
                        "account_changed",
                        "GitHub account changed while reading repository releases",
                    )

        now = utc_stamp(pull_list.utc_now())
        blob, blob_bytes, kept_spilled, kept_digests = _fit_releases_blob(
            source=repository.source,
            reader=reader,
            fetched_at=now,
            complete=complete,
            truncated=truncated,
            pages=pages,
            spilled_notes=spilled_notes,
            spilled_digests=spilled_digests,
        )
        kept_key_set = {
            rel.notes_blob_key for rel in blob.all_releases() if rel.notes_blob_key is not None
        }
        kept_retained = [k for k in retained_keys if k in kept_key_set and k not in kept_spilled]
        revision = compute_releases_revision(blob.all_releases(), kept_digests)
        stamp = PullRefreshStamp(outcome="succeeded", at=now, reader=reader)
        await run_lock_section(
            partial(
                publish_repo_releases,
                repository,
                reader=reader,
                blob=blob,
                blob_bytes=blob_bytes,
                revision=revision,
                stamp=stamp,
                spilled_notes=kept_spilled,
                retained_notes_keys=kept_retained,
            )
        )
        return
    except FAILURES as exc:
        stamp = failure_stamp(
            exc,
            repository,
            reader=reader,
            subject="the repository's releases",
            unavailable="The repository's releases are unavailable",
        )
        note_refresh_outcome(stamp)
        if stamp.outcome == "rate_limited":
            await asyncio.to_thread(
                gh_budget.write_persisted_rate_hold,
                repository.home,
                repository.slug,
                resource="core",
                reset_at=stamp.reset_at,
                observed_at=stamp.at,
                unknown_reset=stamp.reset_at is None,
            )
    await record_failure(
        partial(
            publish_repo_releases,
            repository,
            reader=reader,
            blob=None,
            blob_bytes=None,
            revision="",
            stamp=stamp,
        ),
        repository,
        stamp,
        _UNWRITTEN,
    )


# ── Envelope builders & coordinator helpers ───────────────────────────────────


def releases_view(app: Any) -> ReleasesView:
    repository, coordinator = pull_list_route.served_repository(app), refresh_coordinator(app)
    return ReleasesView(
        repository,
        coordinator,
        bool(
            repository is not None
            and coordinator is not None
            and coordinator.running(releases_job_key(repository.source))
        ),
    )


def _resolve_latest_release_id(
    all_releases: Sequence[ReleaseSummary],
    metadata_payload: RepoMetadataPayload | None,
    *,
    backing: Literal["releases", "repo_metadata"],
    releases_fetched_at: str | None,
) -> str | None:
    md_latest = (
        metadata_payload.repository.standing.latest_release
        if metadata_payload is not None
        else None
    )
    if md_latest is not None and (
        backing == "repo_metadata"
        or releases_fetched_at is None
        or (
            metadata_payload is not None
            and not _is_strictly_newer_timestamp(releases_fetched_at, metadata_payload.fetched_at)
        )
    ):
        return md_latest.id
    for rel in all_releases:
        if not rel.is_draft and not rel.is_prerelease:
            return rel.id
    return md_latest.id if md_latest is not None else None


def build_releases_envelope(
    view: ReleasesView,
    snapshot: ReleasesSnapshot,
    *,
    query: ReleasesQuery | None = None,
) -> ReleasesEnvelope:
    """Project a pre-read :class:`ReleasesSnapshot` into ``GET /api/plugin/github/releases``.

    Its ``hold`` is the page's own automatic ask's (:func:`envelope_hold`).
    """
    effective_query = query if query is not None else ReleasesQuery()
    repository = view.repository
    if repository is None:
        return ReleasesEnvelope(
            state="not_github",
            reason="not_github",
            freshness="absent",
            backing="none",
            source=None,
            reader=None,
            fetched_at=None,
            fresh_for_s=0.0,
            revision=None,
            generation=None,
            refreshing=False,
            hold=None,
            last_refresh=None,
            latest_release_id=None,
            rows=[],
            next_after=None,
            complete=False,
            truncated=False,
            cached_count=0,
            total_count=None,
            limit=effective_query.limit,
        )

    stamp = last_refresh(repository.home, repository.source, snapshot)
    last_refresh_wire = stamp.model_dump(exclude={"reader"}) if stamp is not None else None
    fresh_s = remaining_freshness(stamp)
    hold = envelope_hold(view, snapshot)

    backing: Literal["releases", "repo_metadata", "none"] = "none"
    all_releases: tuple[ReleaseSummary, ...] = ()
    complete = False
    truncated = False
    total_count: int | None = None
    fetched_at: str | None = None
    revision: str | None = None

    if snapshot.releases_blob is not None:
        backing = "releases"
        all_releases = snapshot.releases_blob.all_releases()
        complete = bool(snapshot.releases_blob.complete)
        truncated = bool(snapshot.releases_blob.truncated)
        fetched_at = snapshot.releases_blob.fetched_at
        if complete:
            total_count = len(all_releases)
        elif (
            snapshot.metadata_payload is not None
            and snapshot.metadata_payload.releases_total >= len(all_releases)
        ):
            total_count = snapshot.metadata_payload.releases_total
        else:
            total_count = None
        revision = (
            snapshot.releases_row.revision
            if (snapshot.releases_row is not None and snapshot.releases_row.revision)
            else compute_releases_revision(all_releases)
        )
    elif snapshot.metadata_payload is not None:
        backing = "repo_metadata"
        all_releases = snapshot.metadata_payload.releases
        total_count = snapshot.metadata_payload.releases_total
        complete = total_count <= len(all_releases)
        truncated = not complete
        fetched_at = snapshot.metadata_payload.fetched_at
        revision = compute_releases_revision(all_releases)

    if backing == "none" or revision is None:
        if effective_query.after is not None:
            raise StaleReleasesCursorError("releases changed; refresh required")
        reason = (
            stamp.outcome if (stamp is not None and stamp.outcome != "succeeded") else "not_cached"
        )
        return ReleasesEnvelope(
            state="absent",
            reason=reason,
            freshness="absent",
            backing="none",
            source=repository.source,
            reader=None,
            fetched_at=None,
            fresh_for_s=fresh_s,
            revision=None,
            generation=None,
            refreshing=view.refreshing,
            hold=hold,
            last_refresh=last_refresh_wire,
            latest_release_id=None,
            rows=[],
            next_after=None,
            complete=False,
            truncated=False,
            cached_count=0,
            total_count=None,
            limit=effective_query.limit,
        )

    catalog_digest = revision
    generation = catalog_digest[:16]
    offset = 0
    if effective_query.after is not None:
        cursor_gen, cursor_offset = parse_releases_cursor(effective_query.after)
        if cursor_gen != generation:
            raise StaleReleasesCursorError("releases changed; refresh required")
        if cursor_offset >= len(all_releases):
            raise ReleasesRequestError('"after" cursor is past the end of cached releases')
        offset = cursor_offset

    page_items = all_releases[offset : offset + effective_query.limit]
    next_offset = offset + len(page_items)
    next_after = (
        format_releases_cursor(generation, next_offset) if next_offset < len(all_releases) else None
    )

    is_current = (
        backing == "releases" and fresh_s > 0 and stamp is not None and stamp.outcome == "succeeded"
    )
    freshness: Literal["current", "stale"] = "current" if is_current else "stale"
    latest_id = _resolve_latest_release_id(
        all_releases,
        snapshot.metadata_payload,
        backing=backing,
        releases_fetched_at=fetched_at if backing == "releases" else None,
    )

    return ReleasesEnvelope(
        state=freshness,
        reason=None,
        freshness=freshness,
        backing=backing,
        source=repository.source,
        reader=snapshot.active_reader,
        fetched_at=fetched_at,
        fresh_for_s=fresh_s,
        revision=revision,
        generation=generation,
        refreshing=view.refreshing,
        hold=hold,
        last_refresh=last_refresh_wire,
        latest_release_id=latest_id,
        rows=[_project_release_wire(rel) for rel in page_items],
        next_after=next_after,
        complete=complete,
        truncated=truncated,
        cached_count=len(all_releases),
        total_count=total_count,
        limit=effective_query.limit,
    )


def releases_envelope(
    view: ReleasesView,
    *,
    query: ReleasesQuery | None = None,
) -> ReleasesEnvelope:
    """Read one RO snapshot and project ``GET /api/plugin/github/releases``."""
    snapshot = read_releases_snapshot(view.repository)
    return build_releases_envelope(view, snapshot, query=query)


def envelope_etag(envelope: ReleasesEnvelope) -> str:
    """Scoped ETag omitting the ``fresh_for_s`` countdown (expiry moves ``state``)."""
    stable = {key: value for key, value in envelope.items() if key != "fresh_for_s"}
    digest = hashlib.sha256(
        json.dumps(stable, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return build_scoped_etag(f"releases-{digest[:32]}")


_RELEASES_TOKEN_OPCODES: Final[int] = 50_000


def _stat_pair(path: Path) -> tuple[int, int, int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def _stamp_signature(stamp: PullRefreshStamp | None) -> tuple[object, ...] | None:
    if stamp is None:
        return None
    return (stamp.outcome, stamp.at, stamp.reader, stamp.reset_at, stamp.message)


def _freshness_at(stamp: PullRefreshStamp | None, freshness_s: float, *, now: datetime) -> float:
    """Seconds remaining at *now* before *stamp* ages past *freshness_s*."""
    if stamp is None:
        return 0.0
    if gh_budget.network_error_recovered(stamp.outcome, stamp.at):
        return 0.0
    age = (now - pull_list.parse_stamp(stamp.at)).total_seconds()
    return max(0.0, min(freshness_s, freshness_s - age))


def _read_releases_cache_token(
    repository: ListedRepository, *, now: datetime | None = None
) -> str | None:
    """Lightweight read-only token for ``GET /api/plugin/github/releases`` memoization."""
    db_path = repository.home / source_pulls_catalog(repository.slug)
    wal_path = Path(f"{db_path}-wal")
    shm_path = Path(f"{db_path}-shm")
    db_stat = _stat_pair(db_path)
    wal_stat = _stat_pair(wal_path)
    shm_stat = _stat_pair(shm_path)
    cache_epoch = cache_use_epoch(repository.home)
    now_dt = now if now is not None else pull_list.utc_now()
    unwritten = _UNWRITTEN.last_refresh(repository.home, repository.source, None)
    meta_unwritten = repo_metadata._UNWRITTEN.last_refresh(  # pyright: ignore[reportPrivateUsage]
        repository.home, repository.source, None
    )
    blobs_dir = source_pulls_blobs(repository.slug)

    def probe(
        db: sqlite3.Connection, version: int, _checkpoint: CatalogState | None
    ) -> _ReleasesDbProbeSummary:
        data_version = int(db.execute("PRAGMA data_version").fetchone()[0])
        probe_key: tuple[object, ...] = (
            str(db_path),
            cache_epoch,
            id(db),
            data_version,
            db_stat,
            wal_stat,
            shm_stat,
            version,
            repository.source,
        )
        with _RELEASES_PROBE_CACHE_LOCK:
            cached_summary = _RELEASES_PROBE_CACHE.get(probe_key)
            if cached_summary is not None:
                _RELEASES_PROBE_CACHE.move_to_end(probe_key)
                return cached_summary

        rel_rows = _select_all_rows(db, source=repository.source) if version >= 5 else []
        catalog_stamp = _read_list_refresh_in_tx(db) if version >= 5 else None
        latest_row = max(rel_rows, key=_row_order_key) if rel_rows else None
        blob_rows: tuple[tuple[object, ...], ...] = ()
        if version >= 5:
            blob_rows = tuple(
                tuple(row)
                for row in db.execute(
                    "SELECT entity_key, revision, blob_sha256, byte_size, observed_at "
                    "FROM blob_meta WHERE kind = ? ORDER BY entity_key",
                    (REPO_RELEASES_BLOB_KIND,),
                ).fetchall()
            )
        meta_rows: list[list[object]] = []
        if version >= 7:
            meta_rows = [
                list(row)
                for row in db.execute(
                    "SELECT reader, revision, observed_at, rowid FROM repo_metadata "
                    "WHERE source = ? ORDER BY reader",
                    (repository.source,),
                ).fetchall()
            ]
        summary = _ReleasesDbProbeSummary(
            static_part={
                "v": version,
                "rows": [
                    [
                        r.reader,
                        r.revision,
                        r.observed_at,
                        r.seq,
                        r.rowid,
                        _stamp_signature(r.last_refresh),
                    ]
                    for r in sorted(rel_rows, key=lambda r: r.reader)
                ],
                "meta": meta_rows,
            },
            rel_rows=tuple(rel_rows),
            latest_row=latest_row,
            catalog_stamp=catalog_stamp,
            blob_rows=blob_rows,
        )
        with _RELEASES_PROBE_CACHE_LOCK:
            _RELEASES_PROBE_CACHE[probe_key] = summary
            _RELEASES_PROBE_CACHE.move_to_end(probe_key)
            while len(_RELEASES_PROBE_CACHE) > _RELEASES_PROBE_CACHE_MAX_ENTRIES:
                _RELEASES_PROBE_CACHE.popitem(last=False)
        return summary

    try:
        summary_or_absent: object = catalog_read_snapshot(
            repository.home,
            repository.slug,
            probe,
            default=_ABSENT_CATALOG,
            strict=True,
            read_opcodes=_RELEASES_TOKEN_OPCODES,
        )
    except (PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None

    shared_holds = _shared_hold_stamps(repository, now=now_dt)
    if summary_or_absent is _ABSENT_CATALOG:
        unwritten_hold = (
            unwritten
            if unwritten is not None and pull_list.rate_limit_holds(unwritten, now=now_dt)
            else None
        )
        absent_candidates = [
            *([unwritten_hold] if unwritten_hold is not None else []),
            *shared_holds,
        ]
        db_part: dict[str, Any] = {
            "absent": True,
            "fresh": _freshness_at(unwritten, REPO_RELEASES_FRESH_FOR_S, now=now_dt) > 0,
            "hold": _stamp_signature(_pick_longest_active_hold(absent_candidates, now=now_dt)),
        }
    else:
        assert isinstance(summary_or_absent, _ReleasesDbProbeSummary)
        summary = summary_or_absent
        active_hold = _active_durable_hold(summary.rel_rows, now=now_dt)
        durable_stamp = (
            active_hold
            if active_hold is not None
            else (summary.latest_row.last_refresh if summary.latest_row is not None else None)
        )
        effective_stamp = _UNWRITTEN.last_refresh(repository.home, repository.source, durable_stamp)
        is_fresh = _freshness_at(effective_stamp, REPO_RELEASES_FRESH_FOR_S, now=now_dt) > 0
        hold = _active_rate_hold(
            summary.rel_rows,
            home=repository.home,
            source=repository.source,
            now=now_dt,
            catalog_stamp=summary.catalog_stamp,
        )
        combined_hold = _pick_longest_active_hold(
            [*([hold] if hold is not None else []), *shared_holds], now=now_dt
        )
        blob_entries: list[list[object]] = []
        for entity_key, rev, sha, size, obs_at in summary.blob_rows:
            blob_stat = (
                _stat_pair(repository.home / blob_relative_path(blobs_dir, sha))
                if isinstance(sha, str) and len(sha) == 64
                else None
            )
            blob_entries.append([entity_key, rev, sha, size, obs_at, blob_stat])
        db_part = {
            **summary.static_part,
            "blobs": blob_entries,
            "fresh": is_fresh,
            "hold": _stamp_signature(combined_hold),
        }

    full = {
        "db_stat": db_stat,
        "wal_stat": wal_stat,
        "shm_stat": shm_stat,
        "db": db_part,
        "unwritten": _stamp_signature(unwritten),
        "meta_unwritten": _stamp_signature(meta_unwritten),
        "budget": budget_signature(("core",), now_dt),
    }
    encoded = json.dumps(full, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:32]


def cached_releases_response(
    view: ReleasesView,
    *,
    query: ReleasesQuery | None = None,
) -> CachedReleasesAnswer:
    """Return a memoized ``GET /api/plugin/github/releases`` answer (ETag + encoded body)."""
    effective_query = query if query is not None else ReleasesQuery()
    repository = view.repository
    if repository is None:
        env = build_releases_envelope(view, _empty_snapshot(), query=effective_query)
        etag = envelope_etag(env)
        body = json.dumps(dict(env), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return CachedReleasesAnswer(
            etag=etag,
            fresh_s=env["fresh_for_s"],
            cached_fresh_s=env["fresh_for_s"],
            cached_body=body,
            envelope=env,
        )

    now_dt = pull_list.utc_now()
    token = _read_releases_cache_token(repository, now=now_dt)
    memo_key: tuple[object, ...] | None = None
    if token is not None:
        memo_key = (
            str(repository.home),
            repository.slug,
            repository.source,
            effective_query.after or "",
            effective_query.limit,
            view.refreshing,
            token,
        )
        with _RELEASES_MEMO_LOCK:
            entry = _RELEASES_MEMO.get(memo_key)
            if entry is not None:
                fresh_s = _freshness_at(entry.stamp, REPO_RELEASES_FRESH_FOR_S, now=now_dt)
                if not (entry.envelope["state"] == "current" and fresh_s <= 0.0):
                    _RELEASES_MEMO.move_to_end(memo_key)
                    return CachedReleasesAnswer(
                        etag=entry.etag,
                        fresh_s=fresh_s,
                        cached_fresh_s=entry.cached_fresh_s,
                        cached_body=entry.cached_body,
                        envelope=entry.envelope,
                    )

    snapshot = read_releases_snapshot(repository)
    env = build_releases_envelope(view, snapshot, query=effective_query)
    etag = envelope_etag(env)
    body = json.dumps(dict(env), separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    if memo_key is not None:
        after_token = _read_releases_cache_token(repository)
        if after_token == token:
            stamp = last_refresh(repository.home, repository.source, snapshot)
            entry = _ReleasesMemoEntry(
                envelope=env,
                etag=etag,
                stamp=stamp,
                cached_fresh_s=env["fresh_for_s"],
                cached_body=body,
            )
            with _RELEASES_MEMO_LOCK:
                _RELEASES_MEMO[memo_key] = entry
                _RELEASES_MEMO.move_to_end(memo_key)
                while len(_RELEASES_MEMO) > _RELEASES_MEMO_MAX_ENTRIES:
                    _RELEASES_MEMO.popitem(last=False)

    return CachedReleasesAnswer(
        etag=etag,
        fresh_s=env["fresh_for_s"],
        cached_fresh_s=env["fresh_for_s"],
        cached_body=body,
        envelope=env,
    )


def start_refresh(
    view: ReleasesView,
    ask: ReleasesRefreshRequest,
    *,
    wanted: bool,
) -> Literal["started", "joined", "not_due"]:
    """Start or join the single-flight paginated repository releases refresh job."""
    repository, coordinator = view.repository, view.coordinator
    assert repository is not None and coordinator is not None
    key = releases_job_key(repository.source)
    if coordinator.running(key):
        return "joined"
    if not wanted:
        return "not_due"
    slot = coordinator.selected_pulse_slot() if ask.retry else coordinator.pulse_slot()
    return coordinator.start(
        key,
        partial(
            refresh_repo_releases,
            repository,
            slot=slot,
            retry=ask.retry,
            speculative=ask.speculative,
        ),
        network=False,
    )


__all__ = [
    "RELEASES_READ_OPCODES",
    "RELEASES_ROUTE",
    "REPO_RELEASES_BLOB_KIND",
    "REPO_RELEASES_FRESH_FOR_S",
    "REPO_RELEASES_MAX_BLOB_BYTES",
    "REPO_RELEASES_SCHEMA_VERSION",
    "CachedReleasesAnswer",
    "ReleasePage",
    "ReleasesEnvelope",
    "ReleasesQuery",
    "ReleasesRefreshRequest",
    "ReleasesRequestError",
    "ReleasesSnapshot",
    "ReleasesView",
    "RepoReleasesBlob",
    "RepoReleasesRecord",
    "StaleReleasesCursorError",
    "build_releases_envelope",
    "cached_releases_response",
    "compute_releases_revision",
    "envelope_etag",
    "envelope_hold",
    "find_cached_release",
    "forget",
    "format_releases_cursor",
    "last_refresh",
    "parse_releases_cursor",
    "parse_releases_query",
    "parse_rest_release",
    "publish_repo_releases",
    "read_releases_snapshot",
    "read_repo_releases",
    "refresh_repo_releases",
    "refresh_wanted",
    "refresh_verdict_from_snapshot",
    "refresh_wanted_from_snapshot",
    "releases_envelope",
    "releases_job_key",
    "releases_refresh_request",
    "releases_view",
    "remaining_freshness",
    "start_refresh",
]
