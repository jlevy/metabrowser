"""Cached GitHub repository activity, bounded events, velocity KPIs, release Markdown,
and ``/api/updates`` provider sources stored in ``repo_ops``.

``POST /api/plugin/github/activity-refresh`` fetches page 1 of
``repos/{owner}/{repo}/activity?per_page=100`` and ``repos/{owner}/{repo}/events?per_page=100``
through :mod:`.gh` with conditional ``If-None-Match`` ETags (``304 Not Modified`` spends
zero rate-limit points and leaves the content-derived ``revision`` unchanged), rolling-merges
normalized rows into ``repo_ops`` (under ``key = "repo_activity:<reader>"``) inside the
unified per-source WAL database, the catalog of this build's provider store
(:func:`~metabrowser.cache.paths.source_pulls_catalog`), decoupled from
``checkpoint.revision`` and isolated per ``reader`` (``gh:<login>``).

``GET /api/plugin/github/activity`` reads strictly from disk and in-process memory in one
read-only SQLite snapshot with zero filesystem side effects and never calls ``gh``: it
combines window-filtered ``repo_ops`` activity rows, ``pulls`` velocity KPIs (indexed via
``pulls_updated_number`` plus ``pull_status`` readiness), ``repo_metadata`` releases and
exact open issue counts, bounded issue velocity from ``/events``, and optional linked
pull-request chips for up to :data:`~metabrowser.settings.REPO_ACTIVITY_BRANCHES_MAX`
repeated ``branch`` query parameters via :mod:`.ref_pulls`.

``GET /api/plugin/github/release-markdown`` renders cached release notes (inline excerpt or
Tier 2 :class:`~metabrowser.cache.provider_blobs.ProviderBlobStore` blob) offline as inert
HTML through :func:`.pull_text_render.render_inert_markdown`.

:func:`github_update_sources` supplies :class:`PullRequestsUpdateSource` (``pull-requests``)
and :class:`GithubActivityUpdateSource` (``github-activity``) lazily to
:meth:`.provider.GithubProvider.update_sources`, sharing one request-scoped read-only
SQLite snapshot per ``GET /api/updates`` request.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import sqlite3
import threading
import urllib.parse
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Final, Literal, TypedDict

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
)

from metabrowser import kpress_adapter
from metabrowser.builtin_plugins.github import (
    gh_budget,
    provider_format,
    pull_list,
    pull_list_route,
    repo_metadata,
)
from metabrowser.builtin_plugins.github.avatars import avatar_url
from metabrowser.builtin_plugins.github.catalog_wait import decide_again
from metabrowser.builtin_plugins.github.checkout import claim_source, ensure_resolved
from metabrowser.builtin_plugins.github.contributors import (
    ContributorProfile,
    git_id_from_email_hash,
)
from metabrowser.builtin_plugins.github.gh import (
    GhResponse,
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
from metabrowser.builtin_plugins.github.issue_catalog import (
    ISSUE_CHECKPOINT_OP_KEY,
    IssueCatalogState,
    select_issue_catalog,
)
from metabrowser.builtin_plugins.github.issue_list import ISSUE_LIST_REFRESH_ALL_KEY, IssueListRow
from metabrowser.builtin_plugins.github.pull_catalog import (
    CatalogState,
    NewerCatalogError,
    UnknownCatalogError,
    catalog_read_snapshot,
    catalog_refusal,
    catalog_write_tx,
    select_repo_op,
    upsert_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository, PullListRow
from metabrowser.builtin_plugins.github.pull_readiness import readiness
from metabrowser.builtin_plugins.github.pull_record import (
    PullRefreshStamp,
    cut_escaped,
    normalize_persisted_stamp_outcome,
    note_refresh_outcome,
    parse_refresh_stamp_json,
)
from metabrowser.builtin_plugins.github.pull_stacks import (
    STACKS_BLOB_KIND,
    NativeStack,
    read_stacks,
)
from metabrowser.builtin_plugins.github.pull_status import PullStatus, describes
from metabrowser.builtin_plugins.github.pull_status_scan import STATUSES_SCAN_OP_KEY, ScanStamp
from metabrowser.builtin_plugins.github.pull_statuses_route import unscanned
from metabrowser.builtin_plugins.github.pull_text_render import render_inert_markdown
from metabrowser.builtin_plugins.github.ref_pulls import ref_pulls_of
from metabrowser.builtin_plugins.github.repo_metadata import (
    REPO_METADATA_MAX_PAYLOAD_BYTES,
    ReleaseSummary,
    RepoMetadataPayload,
    safe_http_url,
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
from metabrowser.cache.provider_blobs import blob_relative_path
from metabrowser.commit_ids import short_commit
from metabrowser.config_file import (
    EMPTY_CONTRIBUTOR_ALIASES,
    ConfigSettingError,
    ConfigStorageError,
    ResolvedContributorAliases,
    configured_contributor_aliases,
)
from metabrowser.diff.markdown_projection_worker import InertRenderRefused
from metabrowser.git.wire import is_full_revision
from metabrowser.home import PrivateStorageError
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import RefreshCoordinator, refresh_coordinator
from metabrowser.objects.common import (
    Actor,
    CommitSha,
    ObjectHeader,
    Reference,
    UtcTimestamp,
    derive_pull_request_state,
    format_utc_timestamp,
    parse_utc_timestamp,
)
from metabrowser.paths_safe import register_root_callback
from metabrowser.settings import (
    REPO_ACTIVITY_BRANCHES_MAX,
    REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS,
    REPO_ACTIVITY_COMMIT_GROUPS_MAX_STACKS,
    REPO_ACTIVITY_EVENTS_MAX_ITEMS,
    REPO_ACTIVITY_MAX_ITEMS,
    REPO_ACTIVITY_PULLS_LIMIT,
    REPO_ACTIVITY_TTL_S,
    UPDATES_COMMENT_GAP_S,
    UPDATES_GAP_S,
)
from metabrowser.storage_lease import cache_use_epoch
from metabrowser.updates.clump import SQUASH_PAIR_WINDOW_S
from metabrowser.updates.models import (
    WINDOW_SECONDS,
    SourceCoverage,
    SourceState,
    UpdatesWindow,
)
from metabrowser.updates.registry import (
    PullContext,
    UpdateChange,
    UpdateSource,
    UpdateSourceRequest,
    UpdateSourceResult,
)

log = logging.getLogger(__name__)

ACTIVITY_ROUTE: Final = "/api/plugin/github/activity"
REPO_ACTIVITY_FRESH_FOR_S: Final[float] = REPO_ACTIVITY_TTL_S
REPO_ACTIVITY_MAX_EVENTS: Final[int] = REPO_ACTIVITY_EVENTS_MAX_ITEMS
ACTIVITY_PULLS_SCAN_CAP: Final[int] = REPO_ACTIVITY_PULLS_LIMIT
# Hard cap on serialized ``RepoActivityPayload`` inside ``repo_ops`` (``repo_activity:<reader>``),
# matching ``REPO_METADATA_MAX_PAYLOAD_BYTES`` with 32 KiB headroom below
# ``pull_catalog._CATALOG_VALUE_MAX_BYTES`` (160 KiB) for outer record metadata.
REPO_ACTIVITY_MAX_PAYLOAD_BYTES: Final[int] = 128 * 1024
# Hard cap on one serialized ``repo_ops.body`` row (8 KiB headroom below 160 KiB SQLite value cap).
_REPO_ACTIVITY_ROW_MAX_BYTES: Final[int] = 152 * 1024
# Covers ``repo_ops`` + ``pulls`` (2,000 rows, ~8k-20k opcodes) + ``pull_status`` +
# ``repo_metadata`` + ``commit_attributions`` + ``contributor_profiles`` in one RO snapshot
# with >10x headroom.
ACTIVITY_READ_OPCODES: Final[int] = 500_000
REPO_ACTIVITY_SCHEMA_VERSION: Final = provider_format.REPO_ACTIVITY_SCHEMA_VERSION

_REPO_ACTIVITY_OP_PREFIX: Final = "repo_activity:"
# Exact exclusive upper bound for B-tree range scan over ``repo_ops(key)`` (':' is 0x3A, ';' is 0x3B).
_REPO_ACTIVITY_OP_UPPER: Final = "repo_activity;"
_ETAG_RE: Final = re.compile(pull_list.ETAG_PATTERN)
_ACTIVITY_PAGE_SIZES: Final[tuple[int, ...]] = (100, 50, 25, 10, 1)

_OPEN_STATUS_SCAN_CAP: Final[int] = 500
_MAX_PROFILE_PAYLOAD_BYTES: Final[int] = 16 * 1024
_MAX_TITLE_BYTES: Final[int] = 512
_MAX_REF_BYTES: Final[int] = 512
_MAX_BRANCH_LEN: Final[int] = 256
_MAX_NOW_EPOCH: Final[int] = 253_402_300_799
_MIN_POLL_INTERVAL_S: Final[int] = 60
_MAX_POLL_INTERVAL_S: Final[int] = 3_600
_LIST_REFRESH_ALL_KEY: Final = "list_refresh:all"

_SAFE_RELEASE_ID_RE: Final = re.compile(r"\A[A-Za-z0-9_-]{1,64}\Z")
_QUERY_KEYS: Final = frozenset({"window", "now", "branch"})
_SINGLE_QUERY_KEYS: Final = frozenset({"window", "now"})
_RELEASE_MD_QUERY_KEYS: Final = frozenset({"id"})
_REFRESH_BODY_KEYS: Final = frozenset({"retry", "speculative"})
_ZERO_SHA_40: Final = "0" * 40
_ZERO_SHA_64: Final = "0" * 64

type ActivityType = Literal[
    "push",
    "force_push",
    "branch_creation",
    "branch_deletion",
    "pr_merge",
    "merge_queue_merge",
]
_ACTIVITY_TYPES: Final[frozenset[str]] = frozenset(
    {
        "push",
        "force_push",
        "branch_creation",
        "branch_deletion",
        "pr_merge",
        "merge_queue_merge",
    }
)

type NormalizedEventType = Literal[
    "CreateEvent",
    "DeleteEvent",
    "IssuesEvent",
    "IssueCommentEvent",
    "PullRequestEvent",
    "PullRequestReviewEvent",
    "PullRequestReviewCommentEvent",
    "ReleaseEvent",
]

type SafeHttpUrl = Annotated[str | None, BeforeValidator(safe_http_url)]


def _is_none(value: object) -> bool:
    return value is None


class ActivityRequestError(ValueError):
    """Raised when query parameters or a POST refresh body fail strict validation."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _sanitize_actor(actor: Actor | None) -> Actor | None:
    """Enforce ``avatars.avatar_url`` validation on both write and cache read."""
    if actor is None:
        return None
    clean_avatar = avatar_url(actor.avatar_url)
    if clean_avatar == actor.avatar_url:
        return actor
    return actor.model_copy(update={"avatar_url": clean_avatar})


class ActivityItem(_Model):
    """One normalized row from GitHub's ``GET repos/{o}/{r}/activity`` endpoint."""

    id: int = Field(ge=1)
    activity_type: ActivityType
    ref: str = Field(min_length=1, max_length=_MAX_REF_BYTES)
    before: CommitSha | None = None
    after: CommitSha | None = None
    timestamp: UtcTimestamp
    actor: Actor | None = None

    @field_validator("actor", mode="after")
    @classmethod
    def _validate_actor_avatar(cls, value: Actor | None) -> Actor | None:
        return _sanitize_actor(value)


class EventItem(_Model):
    """One normalized high-signal row from GitHub's ``GET repos/{o}/{r}/events`` endpoint."""

    id: str = Field(min_length=1, max_length=64)
    event_type: NormalizedEventType
    action: str | None = Field(default=None, max_length=64)
    ref: str | None = Field(default=None, max_length=_MAX_REF_BYTES)
    ref_type: Literal["branch", "tag"] | None = None
    number: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=_MAX_TITLE_BYTES)
    url: SafeHttpUrl = None
    merge_commit_sha: CommitSha | None = None
    state_reason: str | None = Field(default=None, max_length=64)
    review_state: Literal["approved", "changes_requested", "commented"] | None = None
    is_pull_request: StrictBool = False
    is_prerelease: StrictBool = False
    comment_id: int | None = Field(default=None, ge=1)
    path: str | None = Field(default=None, max_length=512, exclude_if=_is_none)
    timestamp: UtcTimestamp
    actor: Actor | None = None

    @field_validator("actor", mode="after")
    @classmethod
    def _validate_actor_avatar(cls, value: Actor | None) -> Actor | None:
        return _sanitize_actor(value)


class RepoActivityPayload(_Model):
    """Serialized JSON payload persisted inside ``repo_ops`` under ``repo_activity:<reader>``."""

    schema_version: Literal[1] = REPO_ACTIVITY_SCHEMA_VERSION
    fetched_at: UtcTimestamp
    activity_checked_at: UtcTimestamp | None = None
    events_checked_at: UtcTimestamp | None = None
    activity_covers_since: UtcTimestamp | None = None
    events_covers_since: UtcTimestamp | None = None
    events_poll_interval_s: int | None = Field(
        default=None, ge=_MIN_POLL_INTERVAL_S, le=_MAX_POLL_INTERVAL_S
    )
    activity_items: tuple[ActivityItem, ...] = Field(default=(), max_length=REPO_ACTIVITY_MAX_ITEMS)
    event_items: tuple[EventItem, ...] = Field(default=(), max_length=REPO_ACTIVITY_MAX_EVENTS)


@dataclass(frozen=True, slots=True)
class RepoActivityRecord:
    """One persisted ``repo_activity:<reader>`` row from ``repo_ops``, decoded and validated."""

    reader: str
    source: str
    revision: str
    activity_etag: str | None
    events_etag: str | None
    payload: RepoActivityPayload | None
    last_refresh: PullRefreshStamp
    observed_at: str
    seq: int = 0
    rowid: int = 0


@dataclass(frozen=True, slots=True)
class ActivityQuery:
    """Validated query parameters for ``GET /api/plugin/github/activity``."""

    window: UpdatesWindow = UpdatesWindow.d30
    now_s: int | None = None
    branches: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ActivityRefreshRequest:
    """Validated JSON body for ``POST /api/plugin/github/activity-refresh``."""

    retry: bool = False
    speculative: bool = False


@dataclass(frozen=True, slots=True)
class ActivitySnapshot:
    """Consistent read-only snapshot across ``repo_ops`` (``repo_activity:<reader>``), ``pulls``,
    ``repo_metadata``, ``pull_status``, and (optionally) contributor tables in one SQLite
    transaction."""

    active_reader: str | None
    activity_row: RepoActivityRecord | None
    durable_stamp: PullRefreshStamp | None
    active_hold: PullRefreshStamp | None
    catalog_rate_hold: PullRefreshStamp | None
    checkpoint: CatalogState | None
    pulls_available: bool
    pulls_degraded: bool
    pulls_limited: bool
    pull_rows: tuple[PullListRow, ...]
    open_ready: int
    open_failing: int
    releases: tuple[ReleaseSummary, ...]
    releases_total: int | None
    open_issues: int | None
    metadata_revision: str
    actor_map: dict[str, Actor]
    actor_aliases: dict[str, frozenset[str]]
    profiles_by_cf: dict[str, ContributorProfile]
    alias_digest: str = ""
    stacks: tuple[NativeStack, ...] = ()
    stacks_available: bool = False
    pulls_overflow_updated_at: str | None = None
    has_issues_enabled: bool = True
    issues_checkpoint: IssueCatalogState | None = None
    issues_available: bool = False
    issues_degraded: bool = False
    issues_limited: bool = False
    issues_overflow_updated_at: str | None = None
    issue_rows: tuple[IssueListRow, ...] = ()
    catalog_stamp: PullRefreshStamp | None = None
    # How the Issues catalog's last refresh ended, as `catalog_stamp` says the Pulls one's.
    issue_list_stamp: PullRefreshStamp | None = None


@dataclass(frozen=True, slots=True)
class ActivityView:
    repository: ListedRepository | None
    coordinator: RefreshCoordinator | None
    refreshing: bool
    catalog_refreshing: bool


class ActivityEnvelope(TypedDict):
    state: Literal["current", "stale", "absent", "not_github"]
    reason: str | None
    freshness: Literal["current", "stale", "absent"]
    source: str | None
    reader: str | None
    window: str
    fetched_at: str | None
    fresh_for_s: float
    revision: str | None
    refreshing: bool
    hold: RefreshHold | None
    last_refresh: dict[str, Any] | None
    covers_since: dict[str, str | None]
    activity_items: list[dict[str, Any]]
    event_items: list[dict[str, Any]]
    releases: list[dict[str, Any]]
    releases_total: int | None
    pull_velocity: dict[str, Any]
    issue_velocity: dict[str, Any]
    branch_pulls: dict[str, list[dict[str, Any]]]
    commit_groups: dict[str, Any]


# A refused cache write still backs off in this process (:class:`.Unwritten`).
_UNWRITTEN: Final = Unwritten()

# Bounded in-process response memo for ``GET /api/plugin/github/activity``, keyed by
# validated query parameters, refreshing flags, and a lightweight read-only SQLite +
# unwritten + freshness token. Eliminates full SQLite scans, Pydantic validation, and
# 207 KB JSON re-encoding during 250 ms polling and tab revisits.
_ACTIVITY_MEMO_MAX_ENTRIES: Final[int] = 32
_ACTIVITY_MEMO_LOCK: Final = threading.Lock()


@dataclass(frozen=True, slots=True)
class _ActivityMemoEntry:
    envelope: ActivityEnvelope
    etag: str
    stamp: PullRefreshStamp | None
    freshness_window_s: float
    cached_fresh_s: float
    cached_body: bytes
    valid_min_s: int
    valid_max_s: int


@dataclass(frozen=True, slots=True)
class CachedActivityAnswer:
    """Memoized ``GET /api/plugin/github/activity`` answer ready for 304 or 200 delivery."""

    etag: str
    fresh_s: float
    cached_fresh_s: float
    cached_body: bytes
    envelope: ActivityEnvelope

    def body_bytes(self) -> bytes:
        if self.fresh_s == self.cached_fresh_s:
            return self.cached_body
        updated = dict(self.envelope)
        updated["fresh_for_s"] = self.fresh_s
        return json.dumps(updated, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


_ACTIVITY_MEMO: OrderedDict[tuple[object, ...], _ActivityMemoEntry] = OrderedDict()

# Bounded read-only cache of parsed SQLite probe summaries keyed on catalog path,
# cache_use_epoch, pooled connection id, PRAGMA data_version, file stats, schema version,
# and probe flags. Avoids re-parsing large repo_ops blobs or re-running table probes on
# unchanged catalogs while detecting every write (in-process or external) immediately via
# PRAGMA data_version + file stats.
_CATALOG_PROBE_CACHE_MAX_ENTRIES: Final[int] = 32
_CATALOG_PROBE_CACHE_LOCK: Final = threading.Lock()
_ABSENT_CATALOG: Final = object()


@dataclass(frozen=True, slots=True)
class _ActProbeRow:
    reader: str
    order_key: tuple[str, str, int, int, int]
    stamp: PullRefreshStamp
    poll_s: int | None
    has_payload: bool


@dataclass(frozen=True, slots=True)
class _CatalogDbProbeSummary:
    static_part: dict[str, Any]
    act_rows: tuple[_ActProbeRow, ...]
    catalog_stamp: PullRefreshStamp | None
    stack_blobs: tuple[tuple[object, ...], ...]


_CATALOG_PROBE_CACHE: OrderedDict[tuple[object, ...], _CatalogDbProbeSummary] = OrderedDict()


def _clear_activity_memo(home: str | None = None, slug: str | None = None) -> None:
    with _ACTIVITY_MEMO_LOCK:
        if home is None:
            _ACTIVITY_MEMO.clear()
        else:
            stale = [
                key for key in _ACTIVITY_MEMO if key[0] == home and (slug is None or key[1] == slug)
            ]
            for key in stale:
                _ACTIVITY_MEMO.pop(key, None)
    with _CATALOG_PROBE_CACHE_LOCK:
        if home is None:
            _CATALOG_PROBE_CACHE.clear()
        else:
            prefix = str(Path(home) / source_pulls_catalog(slug)) if slug is not None else home
            stale_probes = [
                key
                for key in _CATALOG_PROBE_CACHE
                if isinstance(key[0], str)
                and (key[0] == prefix if slug is not None else key[0].startswith(prefix))
            ]
            for key in stale_probes:
                _CATALOG_PROBE_CACHE.pop(key, None)


def _clear_caches_for_source(home: str, slug: str) -> None:
    _UNWRITTEN.clear_home(home)
    _clear_activity_memo(home, slug)


def forget() -> None:
    """Forget every unwritten outcome and memoized response in this process; for tests."""
    _UNWRITTEN.clear()
    _clear_activity_memo()


register_root_callback(_clear_activity_memo)


def activity_job_key(source: str) -> str:
    """The refresh coordinator key for a repository's activity snapshot."""
    return f"{source}:activity"


# ── Query & request body validation ───────────────────────────────────────────


def parse_activity_query(params: Any) -> ActivityQuery:
    """Validate ``GET /api/plugin/github/activity`` query parameters strictly.

    Accepts optional single-valued ``window`` and ``now``, plus repeatable ``branch`` query
    parameters (each carrying one literal branch name with no comma splitting so valid Git
    branch names containing commas such as ``release/1,2`` pass through intact).
    """
    keys = set(params.keys())
    unknown = sorted(keys - _QUERY_KEYS)
    if unknown:
        raise ActivityRequestError(
            f'unknown query parameter "{unknown[0]}"; only "window", "now", and "branch" are accepted'
        )
    if hasattr(params, "getlist"):
        for name in _SINGLE_QUERY_KEYS:
            if len(params.getlist(name)) > 1:
                raise ActivityRequestError(f'"{name}" may be named only once')

    raw_window = params.get("window")
    window = UpdatesWindow.d30
    if raw_window is not None and raw_window != "":
        if not isinstance(raw_window, str):
            raise ActivityRequestError('"window" must be a valid time window')
        try:
            window = UpdatesWindow(raw_window)
        except ValueError as exc:
            allowed = ", ".join(member.value for member in UpdatesWindow)
            raise ActivityRequestError(f'"window" must be one of: {allowed}') from exc

    raw_now = params.get("now")
    now_s: int | None = None
    if raw_now is not None and raw_now != "":
        if not isinstance(raw_now, str):
            raise ActivityRequestError('"now" must be an integer Unix timestamp in seconds')
        try:
            parsed_now = int(raw_now)
        except ValueError as exc:
            raise ActivityRequestError(
                '"now" must be an integer Unix timestamp in seconds'
            ) from exc
        if parsed_now < 0 or parsed_now > _MAX_NOW_EPOCH:
            raise ActivityRequestError('"now" is outside the supported UTC timestamp range')
        now_s = parsed_now

    raw_branches: list[object] = []
    if hasattr(params, "getlist"):
        raw_branches = list(params.getlist("branch"))
    elif "branch" in params:
        raw_branch_value = params["branch"]
        if isinstance(raw_branch_value, str):
            raw_branches = [raw_branch_value]
        elif isinstance(raw_branch_value, Sequence) and not isinstance(
            raw_branch_value, (bytes, bytearray)
        ):
            raw_branches = list(raw_branch_value)
        else:
            raise ActivityRequestError('"branch" must name one or more branch strings')

    if len(raw_branches) > REPO_ACTIVITY_BRANCHES_MAX:
        raise ActivityRequestError(
            f'"branch" accepts at most {REPO_ACTIVITY_BRANCHES_MAX} branch names'
        )

    branches: list[str] = []
    seen: set[str] = set()
    for raw_name in raw_branches:
        if not isinstance(raw_name, str):
            raise ActivityRequestError('"branch" contains an invalid branch name')
        if (
            not raw_name
            or raw_name != raw_name.strip()
            or len(raw_name) > _MAX_BRANCH_LEN
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_name)
        ):
            raise ActivityRequestError('"branch" contains an invalid branch name')
        if raw_name not in seen:
            seen.add(raw_name)
            branches.append(raw_name)

    return ActivityQuery(window=window, now_s=now_s, branches=tuple(branches))


def parse_release_markdown_query(params: Any) -> str:
    """Validate ``GET /api/plugin/github/release-markdown?id=<release_id>`` query parameters."""
    keys = set(params.keys())
    unknown = sorted(keys - _RELEASE_MD_QUERY_KEYS)
    if unknown:
        raise ActivityRequestError(f'unknown query parameter "{unknown[0]}"; only "id" is accepted')
    if hasattr(params, "getlist") and len(params.getlist("id")) > 1:
        raise ActivityRequestError('"id" may be named only once')
    raw_id = params.get("id")
    if not isinstance(raw_id, str) or _SAFE_RELEASE_ID_RE.fullmatch(raw_id) is None:
        raise ActivityRequestError('name a valid release "id"')
    return raw_id


def activity_refresh_request(body: Mapping[str, object]) -> ActivityRefreshRequest:
    """Validate ``POST /api/plugin/github/activity-refresh`` JSON request body."""
    unknown = sorted(set(body) - _REFRESH_BODY_KEYS)
    if unknown:
        raise ActivityRequestError(
            'an activity refresh accepts only optional booleans "retry" and "speculative"'
        )
    retry = body.get("retry", False)
    if type(retry) is not bool:
        raise ActivityRequestError('"retry" must be a boolean')
    speculative = body.get("speculative", False)
    if type(speculative) is not bool:
        raise ActivityRequestError('"speculative" must be a boolean')
    return ActivityRefreshRequest(retry=retry, speculative=speculative)


# ── Parsing & normalization of GitHub REST payloads ───────────────────────────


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


def _normalize_sha(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value.strip().lower()
    if candidate in (_ZERO_SHA_40, _ZERO_SHA_64):
        return None
    return candidate if is_full_revision(candidate) else None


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


def _optional_short_text(value: object, max_bytes: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return cut_escaped(cleaned, max_bytes)[0]


def _positive_int(value: object) -> int | None:
    return value if type(value) is int and value >= 1 else None


def parse_activity_items(raw_items: Sequence[object]) -> tuple[ActivityItem, ...]:
    """Validate, normalize, deduplicate, and bound rows from ``repos/{o}/{r}/activity``."""
    by_id: dict[int, ActivityItem] = {}
    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        item_id = _positive_int(raw.get("id"))
        raw_type = raw.get("activity_type")
        raw_ref = _optional_short_text(raw.get("ref"), _MAX_REF_BYTES)
        timestamp = _normalize_timestamp(raw.get("timestamp"))
        if (
            item_id is None
            or not isinstance(raw_type, str)
            or raw_type not in _ACTIVITY_TYPES
            or raw_ref is None
            or timestamp is None
        ):
            continue
        activity_type: ActivityType = raw_type  # type: ignore[assignment]
        item = ActivityItem(
            id=item_id,
            activity_type=activity_type,
            ref=raw_ref,
            before=_normalize_sha(raw.get("before")),
            after=_normalize_sha(raw.get("after")),
            timestamp=timestamp,
            actor=_parse_rest_actor(raw.get("actor")),
        )
        by_id[item.id] = item
    ordered = sorted(by_id.values(), key=lambda i: (i.timestamp, i.id), reverse=True)
    return tuple(ordered[:REPO_ACTIVITY_MAX_ITEMS])


def _parse_single_event(raw: object) -> EventItem | None:
    if not isinstance(raw, Mapping):
        return None
    raw_id = raw.get("id")
    if not isinstance(raw_id, str) or not raw_id.strip() or len(raw_id.strip()) > 64:
        return None
    event_id = raw_id.strip()
    event_type = raw.get("type")
    timestamp = _normalize_timestamp(raw.get("created_at"))
    payload = raw.get("payload")
    if not isinstance(event_type, str) or timestamp is None or not isinstance(payload, Mapping):
        return None
    actor = _parse_rest_actor(raw.get("actor"))

    if event_type in ("CreateEvent", "DeleteEvent"):
        ref_type = payload.get("ref_type")
        ref = _optional_short_text(payload.get("ref"), _MAX_REF_BYTES)
        if ref_type not in ("branch", "tag") or ref is None:
            return None
        ev_type: Literal["CreateEvent", "DeleteEvent"] = (
            "CreateEvent" if event_type == "CreateEvent" else "DeleteEvent"
        )
        return EventItem(
            id=event_id,
            event_type=ev_type,
            ref=ref,
            ref_type=ref_type,
            timestamp=timestamp,
            actor=actor,
        )

    if event_type == "IssuesEvent":
        action = payload.get("action")
        issue = payload.get("issue")
        if action not in ("opened", "closed", "reopened") or not isinstance(issue, Mapping):
            return None
        number = _positive_int(issue.get("number"))
        if number is None:
            return None
        state_reason = _optional_short_text(issue.get("state_reason"), 64)
        return EventItem(
            id=event_id,
            event_type="IssuesEvent",
            action=action,
            number=number,
            title=_optional_short_text(issue.get("title"), _MAX_TITLE_BYTES),
            url=safe_http_url(issue.get("html_url")),
            state_reason=state_reason,
            timestamp=timestamp,
            actor=actor,
        )

    if event_type == "IssueCommentEvent":
        action = payload.get("action")
        issue = payload.get("issue")
        comment = payload.get("comment")
        if action != "created" or not isinstance(issue, Mapping):
            return None
        number = _positive_int(issue.get("number"))
        if number is None:
            return None
        comment_url = (
            safe_http_url(comment.get("html_url")) if isinstance(comment, Mapping) else None
        )
        comment_id = _positive_int(comment.get("id")) if isinstance(comment, Mapping) else None
        is_pr = isinstance(issue.get("pull_request"), Mapping)
        return EventItem(
            id=event_id,
            event_type="IssueCommentEvent",
            action="created",
            number=number,
            title=_optional_short_text(issue.get("title"), _MAX_TITLE_BYTES),
            url=comment_url or safe_http_url(issue.get("html_url")),
            is_pull_request=is_pr,
            comment_id=comment_id,
            timestamp=timestamp,
            actor=actor,
        )

    if event_type == "PullRequestEvent":
        action = payload.get("action")
        pr = payload.get("pull_request")
        if action not in ("opened", "closed", "reopened", "ready_for_review") or not isinstance(
            pr, Mapping
        ):
            return None
        number = _positive_int(pr.get("number")) or _positive_int(payload.get("number"))
        if number is None:
            return None
        merged = pr.get("merged") is True
        merge_oid = _normalize_sha(pr.get("merge_commit_sha")) if merged else None
        normalized_action = "merged" if (action == "closed" and merged) else action
        return EventItem(
            id=event_id,
            event_type="PullRequestEvent",
            action=normalized_action,
            number=number,
            title=_optional_short_text(pr.get("title"), _MAX_TITLE_BYTES),
            url=safe_http_url(pr.get("html_url")),
            merge_commit_sha=merge_oid,
            is_pull_request=True,
            timestamp=timestamp,
            actor=actor,
        )

    if event_type == "PullRequestReviewCommentEvent":
        action = payload.get("action")
        comment = payload.get("comment")
        pr = payload.get("pull_request")
        if action != "created" or not isinstance(pr, Mapping):
            return None
        number = _positive_int(pr.get("number"))
        if number is None:
            return None
        comment_url = (
            safe_http_url(comment.get("html_url")) if isinstance(comment, Mapping) else None
        )
        comment_id = _positive_int(comment.get("id")) if isinstance(comment, Mapping) else None
        comment_path = (
            _optional_short_text(comment.get("path"), 512) if isinstance(comment, Mapping) else None
        )
        return EventItem(
            id=event_id,
            event_type="PullRequestReviewCommentEvent",
            action="created",
            number=number,
            title=_optional_short_text(pr.get("title"), _MAX_TITLE_BYTES),
            url=comment_url or safe_http_url(pr.get("html_url")),
            is_pull_request=True,
            comment_id=comment_id,
            path=comment_path,
            timestamp=timestamp,
            actor=actor,
        )

    if event_type == "PullRequestReviewEvent":
        action = payload.get("action")
        review = payload.get("review")
        pr = payload.get("pull_request")
        if action != "submitted" or not isinstance(review, Mapping) or not isinstance(pr, Mapping):
            return None
        number = _positive_int(pr.get("number"))
        raw_state = review.get("state")
        if number is None or not isinstance(raw_state, str):
            return None
        lowered = raw_state.lower()
        if lowered not in ("approved", "changes_requested", "commented"):
            return None
        if lowered == "commented":
            raw_body = review.get("body")
            if not isinstance(raw_body, str) or not raw_body.strip():
                return None
        review_state: Literal["approved", "changes_requested", "commented"] = lowered  # type: ignore[assignment]
        return EventItem(
            id=event_id,
            event_type="PullRequestReviewEvent",
            action="submitted",
            number=number,
            title=_optional_short_text(pr.get("title"), _MAX_TITLE_BYTES),
            url=safe_http_url(review.get("html_url")) or safe_http_url(pr.get("html_url")),
            review_state=review_state,
            is_pull_request=True,
            timestamp=timestamp,
            actor=actor,
        )

    if event_type == "ReleaseEvent":
        action = payload.get("action")
        rel = payload.get("release")
        if action != "published" or not isinstance(rel, Mapping):
            return None
        tag_name = _optional_short_text(rel.get("tag_name"), _MAX_REF_BYTES)
        if tag_name is None:
            return None
        title = _optional_short_text(rel.get("name"), _MAX_TITLE_BYTES) or tag_name
        return EventItem(
            id=event_id,
            event_type="ReleaseEvent",
            action="published",
            ref=tag_name,
            ref_type="tag",
            title=title,
            url=safe_http_url(rel.get("html_url")),
            is_prerelease=rel.get("prerelease") is True,
            timestamp=timestamp,
            actor=actor,
        )

    return None


def parse_event_items(raw_items: Sequence[object]) -> tuple[EventItem, ...]:
    """Validate, normalize, deduplicate, and bound high-signal rows from ``repos/{o}/{r}/events``."""
    by_id: dict[str, EventItem] = {}
    for raw in raw_items:
        parsed = _parse_single_event(raw)
        if parsed is not None:
            by_id[parsed.id] = parsed
    ordered = sorted(by_id.values(), key=lambda i: (i.timestamp, i.id), reverse=True)
    return tuple(ordered[:REPO_ACTIVITY_MAX_EVENTS])


def merge_activity_items(
    prior: Sequence[ActivityItem], incoming: Sequence[ActivityItem]
) -> tuple[ActivityItem, ...]:
    """Rolling-merge normalized ``/activity`` rows by ``id``, newest-first, capped."""
    by_id: dict[int, ActivityItem] = {item.id: item for item in prior}
    for item in incoming:
        by_id[item.id] = item
    ordered = sorted(by_id.values(), key=lambda i: (i.timestamp, i.id), reverse=True)
    return tuple(ordered[:REPO_ACTIVITY_MAX_ITEMS])


def merge_event_items(
    prior: Sequence[EventItem], incoming: Sequence[EventItem]
) -> tuple[EventItem, ...]:
    """Rolling-merge normalized ``/events`` rows by ``id``, newest-first, capped."""
    by_id: dict[str, EventItem] = {item.id: item for item in prior}
    for item in incoming:
        by_id[item.id] = item
    ordered = sorted(by_id.values(), key=lambda i: (i.timestamp, i.id), reverse=True)
    return tuple(ordered[:REPO_ACTIVITY_MAX_EVENTS])


def compute_activity_revision(
    activity_items: Sequence[ActivityItem],
    event_items: Sequence[EventItem],
) -> str:
    """Content-derived SHA-256 hex digest over normalized activity & event items alone."""
    canonical = {
        "activity_items": [item.model_dump(mode="json") for item in activity_items],
        "event_items": [item.model_dump(mode="json") for item in event_items],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _fit_payload(
    *,
    fetched_at: str,
    activity_checked_at: str | None,
    events_checked_at: str | None,
    events_poll_interval_s: int | None,
    activity_items: Sequence[ActivityItem],
    event_items: Sequence[EventItem],
) -> tuple[RepoActivityPayload, str]:
    """Build ``RepoActivityPayload`` bounded strictly inside ``REPO_ACTIVITY_MAX_PAYLOAD_BYTES``."""
    act = list(activity_items[:REPO_ACTIVITY_MAX_ITEMS])
    ev = list(event_items[:REPO_ACTIVITY_MAX_EVENTS])
    while True:
        act_covers = min((item.timestamp for item in act), default=None)
        ev_covers = min((item.timestamp for item in ev), default=None)
        payload = RepoActivityPayload(
            fetched_at=fetched_at,
            activity_checked_at=activity_checked_at,
            events_checked_at=events_checked_at,
            activity_covers_since=act_covers,
            events_covers_since=ev_covers,
            events_poll_interval_s=events_poll_interval_s,
            activity_items=tuple(act),
            event_items=tuple(ev),
        )
        encoded = payload.model_dump_json()
        if len(encoded.encode("utf-8")) <= REPO_ACTIVITY_MAX_PAYLOAD_BYTES:
            return payload, encoded
        if not act and not ev:
            raise ValueError("repository activity payload exceeds its cache bound")
        if len(ev) >= len(act) and ev:
            ev.pop()
        elif act:
            act.pop()


def _parse_poll_interval(headers: Mapping[str, str], prior: int | None) -> int | None:
    raw = headers.get("x-poll-interval", "").strip()
    if raw.isdigit():
        return max(_MIN_POLL_INTERVAL_S, min(_MAX_POLL_INTERVAL_S, int(raw)))
    return prior


# ── SQLite WAL storage, rate-hold safety, and RO snapshot projection ──────────


def _is_strictly_newer_timestamp(existing_at: str, incoming_at: str) -> bool:
    try:
        return pull_list.parse_stamp(existing_at) > pull_list.parse_stamp(incoming_at)
    except ValueError:
        return existing_at > incoming_at


def _activity_op_key(reader: str) -> str:
    """``repo_ops`` key for one reader's activity row (bare ``""`` for pre-account failures)."""
    return f"{_REPO_ACTIVITY_OP_PREFIX}{reader}"


def _valid_etag(value: object) -> str | None:
    """Return *value* when it matches ``gh_api``'s ETag grammar, else ``None``."""
    if (
        isinstance(value, str)
        and "\n" not in value
        and "\r" not in value
        and _ETAG_RE.fullmatch(value) is not None
    ):
        return value
    return None


def _row_order_key(row: RepoActivityRecord) -> tuple[str, str, int, int, int]:
    """Deterministic freshness order with monotonic ``seq``, SQLite ``rowid``, and authenticated tie-break."""
    return (
        row.observed_at,
        row.last_refresh.at,
        row.seq,
        row.rowid,
        1 if row.reader else 0,
    )


def _decode_op_row(
    key: object, body: object, rowid: object, *, source: str
) -> RepoActivityRecord | None:
    if (
        not isinstance(key, str)
        or not key.startswith(_REPO_ACTIVITY_OP_PREFIX)
        or not isinstance(body, str)
        or type(rowid) is not int
        or len(body.encode("utf-8")) > _REPO_ACTIVITY_ROW_MAX_BYTES
    ):
        return None
    key_reader = key.removeprefix(_REPO_ACTIVITY_OP_PREFIX)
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
        raw.get("schema_version") != REPO_ACTIVITY_SCHEMA_VERSION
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
    activity_etag = _valid_etag(raw.get("activity_etag"))
    events_etag = _valid_etag(raw.get("events_etag"))
    payload: RepoActivityPayload | None = None
    raw_payload = raw.get("payload")
    if raw_payload is not None:
        try:
            payload = RepoActivityPayload.model_validate(raw_payload)
        except (ValueError, ValidationError):
            payload = None
    return RepoActivityRecord(
        reader=reader,
        source=row_source,
        revision=revision if payload is not None else "",
        activity_etag=activity_etag,
        events_etag=events_etag,
        payload=payload,
        last_refresh=stamp,
        observed_at=observed_at,
        seq=seq,
        rowid=rowid,
    )


def _select_all_rows(db: sqlite3.Connection, *, source: str) -> list[RepoActivityRecord]:
    rows = db.execute(
        "SELECT key, body, rowid FROM repo_ops WHERE key >= ? AND key < ?",
        (_REPO_ACTIVITY_OP_PREFIX, _REPO_ACTIVITY_OP_UPPER),
    ).fetchall()
    parsed: list[RepoActivityRecord] = []
    for key, body, rowid in rows:
        decoded = _decode_op_row(key, body, rowid, source=source)
        if decoded is not None:
            parsed.append(decoded)
    return parsed


def _pick_longest_active_hold(
    stamps: Sequence[PullRefreshStamp], *, now: datetime
) -> PullRefreshStamp | None:
    """Return the active rate-limit hold with the latest ``reset_at``, or ``None``."""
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
    rows: Sequence[RepoActivityRecord], *, now: datetime
) -> PullRefreshStamp | None:
    return _pick_longest_active_hold([row.last_refresh for row in rows], now=now)


def _active_rate_hold(
    rows: Sequence[RepoActivityRecord],
    *,
    home: Path,
    source: str,
    now: datetime,
    catalog_stamp: PullRefreshStamp | None = None,
) -> PullRefreshStamp | None:
    """Check active rate-limit holds across ALL ``repo_activity:<reader>`` rows in ``repo_ops``
    (including bare ``""``), ``_UNWRITTEN``, and optionally the ``pulls`` catalog hold."""
    candidates = [row.last_refresh for row in rows]
    unwritten = _UNWRITTEN.last_refresh(home, source, None)
    if unwritten is not None:
        candidates.append(unwritten)
    if catalog_stamp is not None:
        candidates.append(catalog_stamp)
    return _pick_longest_active_hold(candidates, now=now)


def _read_list_refresh_in_tx(
    db: sqlite3.Connection, key: str = _LIST_REFRESH_ALL_KEY
) -> PullRefreshStamp | None:
    row = select_repo_op(db, key)
    if row is None:
        return None
    try:
        return parse_refresh_stamp_json(row.body)
    except (ValueError, ValidationError):
        return None


def _read_scan_stamp_in_tx(db: sqlite3.Connection) -> ScanStamp | None:
    row = select_repo_op(db, STATUSES_SCAN_OP_KEY)
    if row is None:
        return None
    try:
        return ScanStamp.model_validate_json(row.body)
    except (ValueError, ValidationError):
        return None


def _row_status(number: int, head: object, observed_at: object, body: object) -> PullStatus | None:
    if not isinstance(body, str):
        return None
    try:
        status = PullStatus.model_validate_json(body)
    except (ValueError, ValidationError):
        return None
    if (status.number, status.head, status.observed_at) != (number, head, observed_at):
        return None
    return status


def _read_repo_metadata_in_tx(
    db: sqlite3.Connection, *, reader: str, source: str
) -> tuple[tuple[ReleaseSummary, ...], int | None, int | None, bool, str]:
    row = db.execute(
        "SELECT revision, payload_json FROM repo_metadata WHERE reader = ? AND source = ?",
        (reader, source),
    ).fetchone()
    if row is None:
        return (), None, None, True, ""
    rev, payload_json = row
    if (
        not isinstance(rev, str)
        or not isinstance(payload_json, str)
        or not payload_json
        or len(payload_json.encode("utf-8")) > REPO_METADATA_MAX_PAYLOAD_BYTES
    ):
        return (), None, None, True, ""
    try:
        payload = RepoMetadataPayload.model_validate_json(payload_json)
    except (ValueError, ValidationError):
        return (), None, None, True, ""
    return (
        payload.releases,
        payload.releases_total,
        payload.repository.standing.open_issues,
        bool(payload.repository.standing.has_issues_enabled),
        rev,
    )


def _active_aliases(
    repository: ListedRepository | None,
    *,
    aliases: ResolvedContributorAliases | None = None,
) -> ResolvedContributorAliases:
    if aliases is not None:
        return aliases
    if repository is None:
        return EMPTY_CONTRIBUTOR_ALIASES
    repo_slug = f"{repository.owner}/{repository.repo}"
    try:
        return configured_contributor_aliases(repo=repo_slug)
    except (ConfigStorageError, ConfigSettingError) as exc:
        log.warning("ignoring unreadable contributor_aliases config: %s", type(exc).__name__)
        return EMPTY_CONTRIBUTOR_ALIASES


def _project_actor_maps(
    effective_by_git_id: Mapping[str, str],
    profiles_by_cf: Mapping[str, ContributorProfile],
) -> tuple[dict[str, Actor], dict[str, frozenset[str]]]:
    actor_map: dict[str, Actor] = {}
    aliases_mut: dict[str, set[str]] = {}
    for git_id, raw_login in sorted(effective_by_git_id.items()):
        profile = profiles_by_cf.get(raw_login.casefold())
        canonical_login = profile.login if profile is not None else raw_login
        actor_map[git_id] = Actor(
            name=(profile.name or canonical_login) if profile is not None else canonical_login,
            login=canonical_login,
            avatar_url=avatar_url(profile.avatar_url) if profile is not None else None,
            is_bot=(profile.is_bot if profile is not None else canonical_login.endswith("[bot]")),
            contributor_id=f"gh:{canonical_login}",
        )
        aliases_mut.setdefault(f"gh:{canonical_login}", set()).add(git_id)
    actor_aliases = {key: frozenset(values) for key, values in sorted(aliases_mut.items())}
    return actor_map, actor_aliases


def _read_contributors_in_tx(
    db: sqlite3.Connection,
    *,
    reader: str,
    source: str,
    aliases: ResolvedContributorAliases = EMPTY_CONTRIBUTOR_ALIASES,
) -> tuple[dict[str, Actor], dict[str, frozenset[str]], dict[str, ContributorProfile]]:
    profiles_by_cf: dict[str, ContributorProfile] = {}
    for (payload_json,) in db.execute(
        "SELECT payload_json FROM contributor_profiles "
        "WHERE reader = ? AND source = ? AND payload_json != ''",
        (reader, source),
    ).fetchall():
        if (
            not isinstance(payload_json, str)
            or len(payload_json.encode("utf-8")) > _MAX_PROFILE_PAYLOAD_BYTES
        ):
            continue
        try:
            profile = ContributorProfile.model_validate_json(payload_json)
        except (ValueError, ValidationError):
            continue
        profiles_by_cf[profile.login.casefold()] = profile

    effective_by_git_id: dict[str, str] = {}
    for attr_login, email_hash in db.execute(
        "SELECT login, email_hash FROM commit_attributions "
        "WHERE reader = ? AND source = ? AND status = 'resolved' "
        "AND login IS NOT NULL AND email_hash != '' "
        "ORDER BY resolved_at DESC, oid ASC",
        (reader, source),
    ).fetchall():
        if not isinstance(attr_login, str) or not attr_login or not isinstance(email_hash, str):
            continue
        git_id = git_id_from_email_hash(email_hash)
        if git_id is None:
            continue
        effective_by_git_id.setdefault(git_id, attr_login)

    # Precedence: repo alias > global alias > verified commit_attributions > local Git.
    for git_id, alias_login in aliases.by_git_id.items():
        effective_by_git_id[git_id] = alias_login

    actor_map, actor_aliases = _project_actor_maps(effective_by_git_id, profiles_by_cf)
    return actor_map, actor_aliases, profiles_by_cf


def _window_since_s(window: UpdatesWindow, now_s: int) -> int | None:
    duration = WINDOW_SECONDS[window]
    if duration is None:
        return None
    return max(0, now_s - duration)


def _empty_snapshot(
    aliases: ResolvedContributorAliases = EMPTY_CONTRIBUTOR_ALIASES,
) -> ActivitySnapshot:
    actor_map, actor_aliases = (
        _project_actor_maps(aliases.by_git_id, {}) if aliases.by_git_id else ({}, {})
    )
    return ActivitySnapshot(
        active_reader=None,
        activity_row=None,
        durable_stamp=None,
        active_hold=None,
        catalog_rate_hold=None,
        checkpoint=None,
        pulls_available=False,
        pulls_degraded=False,
        pulls_limited=False,
        pull_rows=(),
        open_ready=0,
        open_failing=0,
        releases=(),
        releases_total=None,
        open_issues=None,
        metadata_revision="",
        actor_map=actor_map,
        actor_aliases=actor_aliases,
        profiles_by_cf={},
        alias_digest=aliases.digest,
    )


def _read_snapshot_in_tx(
    db: sqlite3.Connection,
    version: int,
    checkpoint: CatalogState | None,
    *,
    home: Path,
    source: str,
    since_s: int | None,
    include_open_health: bool,
    include_contributors: bool,
    forced_reader: str | None = None,
    aliases: ResolvedContributorAliases = EMPTY_CONTRIBUTOR_ALIASES,
) -> ActivitySnapshot:
    now_dt = pull_list.utc_now()
    all_rows = _select_all_rows(db, source=source) if version >= 5 else []
    row_by_reader = {row.reader: row for row in all_rows}
    catalog_stamp = _read_list_refresh_in_tx(db) if version >= 5 else None
    catalog_hold = (
        catalog_stamp
        if catalog_stamp is not None and pull_list.rate_limit_holds(catalog_stamp, now=now_dt)
        else None
    )
    issue_list_stamp = (
        _read_list_refresh_in_tx(db, ISSUE_LIST_REFRESH_ALL_KEY) if version >= 5 else None
    )

    active_hold = _active_durable_hold(all_rows, now=now_dt)
    latest_row = max(all_rows, key=_row_order_key) if all_rows else None
    durable_stamp = (
        active_hold
        if active_hold is not None
        else (latest_row.last_refresh if latest_row is not None else None)
    )
    effective_stamp = _UNWRITTEN.last_refresh(home, source, durable_stamp)

    raw_issue_state: IssueCatalogState | None = select_issue_catalog(db) if version >= 9 else None

    active_reader: str | None = forced_reader
    activity_row: RepoActivityRecord | None = None
    if active_reader is not None:
        activity_row = row_by_reader.get(active_reader)
    elif effective_stamp is not None and effective_stamp.reader is not None:
        active_reader = effective_stamp.reader
        activity_row = row_by_reader.get(active_reader)
    else:
        payload_rows = [row for row in all_rows if row.reader and row.payload is not None]
        if payload_rows:
            activity_row = max(payload_rows, key=_row_order_key)
            active_reader = activity_row.reader
        elif checkpoint is not None and checkpoint.source == source:
            active_reader = checkpoint.reader
        elif version >= 7:
            meta_row = db.execute(
                "SELECT reader FROM repo_metadata WHERE source = ? AND reader != '' "
                "ORDER BY observed_at DESC, rowid DESC LIMIT 1",
                (source,),
            ).fetchone()
            if meta_row is not None and isinstance(meta_row[0], str) and meta_row[0]:
                active_reader = meta_row[0]
        if active_reader is None and version >= 8:
            attr_row = db.execute(
                "SELECT reader FROM commit_attributions WHERE source = ? AND reader != '' "
                "ORDER BY resolved_at DESC, rowid DESC LIMIT 1",
                (source,),
            ).fetchone()
            if attr_row is not None and isinstance(attr_row[0], str) and attr_row[0]:
                active_reader = attr_row[0]
        if (
            active_reader is None
            and raw_issue_state is not None
            and raw_issue_state.source == source
            and raw_issue_state.reader
        ):
            active_reader = raw_issue_state.reader

    releases: tuple[ReleaseSummary, ...] = ()
    releases_total: int | None = None
    open_issues: int | None = None
    has_issues_enabled = True
    metadata_revision = ""
    if version >= 7 and active_reader is not None:
        releases, releases_total, open_issues, has_issues_enabled, metadata_revision = (
            _read_repo_metadata_in_tx(db, reader=active_reader, source=source)
        )

    actor_map: dict[str, Actor] = {}
    actor_aliases: dict[str, frozenset[str]] = {}
    profiles_by_cf: dict[str, ContributorProfile] = {}
    if include_contributors:
        if version >= 8 and active_reader is not None:
            actor_map, actor_aliases, profiles_by_cf = _read_contributors_in_tx(
                db, reader=active_reader, source=source, aliases=aliases
            )
        elif aliases.by_git_id:
            actor_map, actor_aliases = _project_actor_maps(aliases.by_git_id, {})

    pulls_available = False
    pulls_degraded = False
    pulls_limited = False
    pulls_overflow_updated_at: str | None = None
    pull_rows: list[PullListRow] = []
    open_ready = 0
    open_failing = 0

    if (
        version >= 6
        and checkpoint is not None
        and checkpoint.source == source
        and active_reader is not None
        and checkpoint.reader == active_reader
    ):
        try:
            since_iso = None if since_s is None else format_utc_timestamp(since_s)
            if since_iso is not None:
                raw_pulls = db.execute(
                    "SELECT number, state, updated_at, body, merged_at "
                    "FROM pulls WHERE updated_at >= ? "
                    "ORDER BY updated_at DESC, number DESC LIMIT ?",
                    (since_iso, ACTIVITY_PULLS_SCAN_CAP + 1),
                ).fetchall()
            else:
                raw_pulls = db.execute(
                    "SELECT number, state, updated_at, body, merged_at "
                    "FROM pulls ORDER BY updated_at DESC, number DESC LIMIT ?",
                    (ACTIVITY_PULLS_SCAN_CAP + 1,),
                ).fetchall()
            pulls_limited = len(raw_pulls) > ACTIVITY_PULLS_SCAN_CAP
            if pulls_limited:
                overflow_ts = raw_pulls[ACTIVITY_PULLS_SCAN_CAP][2]
                if isinstance(overflow_ts, str):
                    pulls_overflow_updated_at = overflow_ts
            for number, _state, _updated_at, body, _merged_at in raw_pulls[
                :ACTIVITY_PULLS_SCAN_CAP
            ]:
                if not isinstance(body, str):
                    continue
                try:
                    parsed_row = PullListRow.model_validate_json(body)
                except (ValueError, ValidationError):
                    continue
                if parsed_row.number == number:
                    pull_rows.append(parsed_row)

            if include_open_health:
                scan_stamp = _read_scan_stamp_in_tx(db) if version >= 5 else None
                for number, body, head, obs_at, status_body in db.execute(
                    "SELECT p.number, p.body, s.head, s.observed_at, s.body "
                    "FROM pulls p JOIN pull_status s ON s.number = p.number "
                    "WHERE p.state = 'open' "
                    "ORDER BY p.updated_at DESC, p.number DESC LIMIT ?",
                    (_OPEN_STATUS_SCAN_CAP,),
                ):
                    if type(number) is not int or not isinstance(body, str):
                        continue
                    try:
                        pr_row = PullListRow.model_validate_json(body)
                    except (ValueError, ValidationError):
                        continue
                    if pr_row.number != number or pr_row.head_oid is None:
                        continue
                    kept_status = _row_status(number, head, obs_at, status_body)
                    if (
                        kept_status is None
                        or unscanned(kept_status, scan_stamp)
                        or not describes(
                            kept_status, head=pr_row.head_oid, base_ref=pr_row.base_ref
                        )
                    ):
                        continue
                    shown_state = derive_pull_request_state(
                        state=pr_row.state, draft=pr_row.draft, merged_at=pr_row.merged_at
                    )
                    verdict = readiness(
                        state=shown_state,
                        head=pr_row.head_oid,
                        base_ref=pr_row.base_ref,
                        status=kept_status,
                        html_url=f"{source}/pull/{pr_row.number}",
                    )
                    if verdict is None:
                        continue
                    if verdict.verdict == "ready":
                        open_ready += 1
                    elif verdict.verdict in ("checks_failing", "queue_failing") or any(
                        req.kind == "checks" and req.status == "unmet"
                        for req in verdict.requirements
                    ):
                        open_failing += 1
            pulls_available = True
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            # Degrade pulls stats gracefully rather than discarding cached repo_ops activity / metadata.
            pulls_available = False
            pulls_degraded = True
            pulls_limited = True
            pulls_overflow_updated_at = None
            pull_rows = []
            open_ready = 0
            open_failing = 0

    issues_checkpoint: IssueCatalogState | None = None
    issues_available = False
    issues_degraded = False
    issues_limited = False
    issues_overflow_updated_at: str | None = None
    issue_rows: list[IssueListRow] = []

    if (
        version >= 9
        and raw_issue_state is not None
        and raw_issue_state.source == source
        and (active_reader is None or raw_issue_state.reader == active_reader)
    ):
        issues_checkpoint = raw_issue_state
        if not raw_issue_state.has_issues_enabled:
            has_issues_enabled = False
        try:
            since_iso = None if since_s is None else format_utc_timestamp(since_s)
            if since_iso is not None:
                raw_issues = db.execute(
                    "SELECT number, updated_at, body FROM issues WHERE updated_at >= ? "
                    "ORDER BY updated_at DESC, number DESC LIMIT ?",
                    (since_iso, ACTIVITY_PULLS_SCAN_CAP + 1),
                ).fetchall()
            else:
                raw_issues = db.execute(
                    "SELECT number, updated_at, body FROM issues "
                    "ORDER BY updated_at DESC, number DESC LIMIT ?",
                    (ACTIVITY_PULLS_SCAN_CAP + 1,),
                ).fetchall()
            issues_limited = len(raw_issues) > ACTIVITY_PULLS_SCAN_CAP
            if issues_limited:
                overflow_ts = raw_issues[ACTIVITY_PULLS_SCAN_CAP][1]
                if isinstance(overflow_ts, str):
                    issues_overflow_updated_at = overflow_ts
            for number, _updated_at, body in raw_issues[:ACTIVITY_PULLS_SCAN_CAP]:
                if not isinstance(body, str):
                    continue
                try:
                    parsed_issue = IssueListRow.model_validate_json(body)
                except (ValueError, ValidationError):
                    continue
                if parsed_issue.number == number:
                    issue_rows.append(parsed_issue)
            issues_available = True
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            issues_available = False
            issues_degraded = True
            issues_limited = True
            issues_overflow_updated_at = None
            issue_rows = []

    return ActivitySnapshot(
        active_reader=active_reader,
        activity_row=activity_row,
        durable_stamp=durable_stamp,
        active_hold=active_hold,
        catalog_rate_hold=catalog_hold,
        checkpoint=checkpoint if (checkpoint is not None and checkpoint.source == source) else None,
        pulls_available=pulls_available,
        pulls_degraded=pulls_degraded,
        pulls_limited=pulls_limited,
        pull_rows=tuple(pull_rows),
        open_ready=open_ready,
        open_failing=open_failing,
        releases=releases,
        releases_total=releases_total,
        open_issues=open_issues,
        metadata_revision=metadata_revision,
        actor_map=actor_map,
        actor_aliases=actor_aliases,
        profiles_by_cf=profiles_by_cf,
        alias_digest=aliases.digest if include_contributors else "",
        pulls_overflow_updated_at=pulls_overflow_updated_at,
        has_issues_enabled=has_issues_enabled,
        issues_checkpoint=issues_checkpoint,
        issues_available=issues_available,
        issues_degraded=issues_degraded,
        issues_limited=issues_limited,
        issues_overflow_updated_at=issues_overflow_updated_at,
        issue_rows=tuple(issue_rows),
        catalog_stamp=catalog_stamp,
        issue_list_stamp=issue_list_stamp,
    )


def read_activity_snapshot(
    repository: ListedRepository | None,
    *,
    since_s: int | None = None,
    include_open_health: bool = True,
    include_contributors: bool = False,
    include_stacks: bool = False,
    reader: str | None = None,
    aliases: ResolvedContributorAliases | None = None,
) -> ActivitySnapshot:
    """Read activity, pulls velocity, metadata releases, and optional contributor/stack maps offline."""
    if repository is None:
        return _empty_snapshot()
    effective_aliases = (
        _active_aliases(repository, aliases=aliases)
        if include_contributors
        else EMPTY_CONTRIBUTOR_ALIASES
    )
    snap = catalog_read_snapshot(
        repository.home,
        repository.slug,
        lambda db, version, state: _read_snapshot_in_tx(
            db,
            version,
            state,
            home=repository.home,
            source=repository.source,
            since_s=since_s,
            include_open_health=include_open_health,
            include_contributors=include_contributors,
            forced_reader=reader,
            aliases=effective_aliases,
        ),
        default=_empty_snapshot(effective_aliases),
        read_opcodes=ACTIVITY_READ_OPCODES,
    )
    if include_stacks and snap.active_reader is not None:
        stack_cache = read_stacks(repository)
        if (
            stack_cache is not None
            and stack_cache.snapshot is not None
            and stack_cache.source == repository.source
            and stack_cache.snapshot.reader == snap.active_reader
        ):
            stacks = tuple(stack for page in stack_cache.snapshot.pages for stack in page.stacks)
            snap = replace(snap, stacks=stacks, stacks_available=True)
    return snap


def read_repo_activity(
    home: Path,
    slug: str,
    source: str,
    *,
    reader: str | None = None,
) -> RepoActivityRecord | None:
    """Read one ``repo_activity:<reader>`` row strictly read-only with zero filesystem side effects."""

    def query(
        db: sqlite3.Connection, version: int, _state: CatalogState | None
    ) -> RepoActivityRecord | None:
        if version < 5:
            return None
        rows = _select_all_rows(db, source=source)
        if reader is not None:
            return next((r for r in rows if r.reader == reader), None)
        if not rows:
            return None
        return max(rows, key=_row_order_key)

    return catalog_read_snapshot(home, slug, query, default=None)


def last_refresh(
    home: Path, source: str, snapshot: ActivitySnapshot | None = None
) -> PullRefreshStamp | None:
    durable = snapshot.durable_stamp if snapshot is not None else None
    return _UNWRITTEN.last_refresh(home, source, durable)


def effective_freshness_s(payload: RepoActivityPayload | None) -> float:
    if payload is not None and payload.events_poll_interval_s is not None:
        return max(REPO_ACTIVITY_FRESH_FOR_S, float(payload.events_poll_interval_s))
    return REPO_ACTIVITY_FRESH_FOR_S


def remaining_freshness(
    stamp: PullRefreshStamp | None, payload: RepoActivityPayload | None = None
) -> float:
    if stamp is not None and gh_budget.network_error_recovered(stamp.outcome, stamp.at):
        return 0.0
    return snapshot_freshness(stamp, effective_freshness_s(payload))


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
    repository: ListedRepository, snapshot: ActivitySnapshot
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
    snapshot: ActivitySnapshot,
    *,
    retry: bool = False,
    speculative: bool = False,
) -> RefreshVerdict:
    """What an ask gets now, from an already-read snapshot (zero extra SQLite reads)."""
    payload = snapshot.activity_row.payload if snapshot.activity_row is not None else None
    return snapshot_verdict(
        held=_rate_hold_from_snapshot(repository, snapshot),
        retry=retry,
        stamp=last_refresh(repository.home, repository.source, snapshot),
        fresh_for_s=effective_freshness_s(payload),
        resources=("core",),
        speculative=speculative,
    )


def refresh_wanted_from_snapshot(
    repository: ListedRepository,
    snapshot: ActivitySnapshot,
    *,
    retry: bool = False,
    speculative: bool = False,
) -> bool:
    """Decide whether a refresh is due using an already-read snapshot (zero extra SQLite reads)."""
    verdict = refresh_verdict_from_snapshot(
        repository, snapshot, retry=retry, speculative=speculative
    )
    return verdict == "due"


def envelope_hold(view: ActivityView, snapshot: ActivitySnapshot) -> RefreshHold | None:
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
    """Whether an ask reads repository activity from GitHub now. Blocking, never calls ``gh``."""
    snapshot = read_activity_snapshot(
        repository, since_s=None, include_open_health=False, include_contributors=False
    )
    return refresh_wanted_from_snapshot(repository, snapshot, retry=retry, speculative=speculative)


def publish_repo_activity(
    repository: ListedRepository,
    *,
    reader: str | None,
    payload: RepoActivityPayload | None,
    revision: str,
    activity_etag: str | None,
    events_etag: str | None,
    stamp: PullRefreshStamp,
) -> bool:
    """Commit ``repo_activity:<reader>`` in ``repo_ops`` atomically under WAL ``BEGIN IMMEDIATE``
    with cross-key rate-hold safety, monotonic ``observed_at`` and ``seq``, and last-known-good
    preservation."""
    source_matches(repository)
    payload_dict: dict[str, Any] | None = None
    if payload is not None:
        if not reader:
            raise ValueError("a successful repository activity payload requires a reader")
        if len(payload.model_dump_json().encode("utf-8")) > REPO_ACTIVITY_MAX_PAYLOAD_BYTES:
            raise ValueError("repository activity exceeds its cache bound")
        payload_dict = payload.model_dump(mode="json")
    clean_activity_etag = _valid_etag(activity_etag)
    clean_events_etag = _valid_etag(events_etag)
    target_reader = reader if reader is not None else ""
    home, slug = repository.home, repository.slug

    def apply(db: sqlite3.Connection) -> bool:
        source_matches(repository)
        all_rows = _select_all_rows(db, source=repository.source)
        existing_target = next((row for row in all_rows if row.reader == target_reader), None)
        next_seq = max((row.seq for row in all_rows), default=0) + 1
        now_utc = pull_list.utc_now()
        active_rate_hold = stamp.outcome == "rate_limited" and pull_list.rate_limit_holds(
            stamp, now=now_utc
        )
        # Check ALL repo_activity:* rows (bare "" AND reader-scoped keys) + _UNWRITTEN so no
        # writer can ever shadow an active rate-limit hold.
        existing_any_hold = _active_rate_hold(
            all_rows, home=home, source=repository.source, now=now_utc
        )
        if existing_any_hold is not None and not active_rate_hold:
            return False
        if (
            active_rate_hold
            and existing_target is not None
            and pull_list.rate_limit_holds(existing_target.last_refresh, now=now_utc)
            and existing_target.last_refresh.reset_at is not None
            and stamp.reset_at is not None
            and _is_strictly_newer_timestamp(existing_target.last_refresh.reset_at, stamp.reset_at)
        ):
            # Never shorten an existing active rate-limit hold on the same key.
            return False
        if (
            existing_target is not None
            and not active_rate_hold
            and _is_strictly_newer_timestamp(existing_target.observed_at, stamp.at)
        ):
            return False

        if payload_dict is not None:
            final_revision = revision
            final_activity_etag = clean_activity_etag
            final_events_etag = clean_events_etag
            final_payload_dict: dict[str, Any] | None = payload_dict
        elif existing_target is not None and existing_target.payload is not None:
            # Preserve last-known-good payload, revision, and validated ETags on failure.
            final_revision = existing_target.revision
            final_activity_etag = _valid_etag(existing_target.activity_etag)
            final_events_etag = _valid_etag(existing_target.events_etag)
            final_payload_dict = existing_target.payload.model_dump(mode="json")
        else:
            final_revision = ""
            final_activity_etag = None
            final_events_etag = None
            final_payload_dict = None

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
                "schema_version": REPO_ACTIVITY_SCHEMA_VERSION,
                "reader": target_reader,
                "source": repository.source,
                "revision": final_revision,
                "activity_etag": final_activity_etag,
                "events_etag": final_events_etag,
                "payload": final_payload_dict,
                "last_refresh": stamp.model_dump(mode="json"),
                "observed_at": observed_at,
                "seq": next_seq,
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )
        if len(encoded_body.encode("utf-8")) > _REPO_ACTIVITY_ROW_MAX_BYTES:
            raise ValueError("repository activity exceeds its cache bound")

        upsert_repo_op(db, _activity_op_key(target_reader), encoded_body, updated_at=observed_at)
        if target_reader and payload_dict is not None and not active_rate_hold:
            # Prune non-rate-limiting bare "" failure rows once an authenticated payload commits
            # (active holds were already checked above).
            db.execute("DELETE FROM repo_ops WHERE key = ?", (_activity_op_key(""),))
        return True

    committed = catalog_write_tx(home, slug, apply, source_label=repository.source)
    if committed:
        _UNWRITTEN.written(repository)
    return committed


async def _check_hold(repository: ListedRepository) -> None:
    await check_hold(partial(_rate_hold, repository))


async def _fetch_bounded_rest_page(
    repository: ListedRepository,
    endpoint: str,
    *,
    etag: str | None,
    subject: str,
) -> tuple[GhResponse, bool]:
    """Fetch page 1 of a REST list endpoint, stepping down ``per_page`` on :class:`PageTooLargeError`.

    Sends ``If-None-Match`` only on the full ``per_page=100`` attempt; if even ``per_page=1``
    exceeds ``GH_API_MAX_BYTES``, raises :class:`PullDataError` (``record_too_large``) so the
    caller records a backoff stamp and preserves the last-known-good snapshot.
    """
    for per_page in _ACTIVITY_PAGE_SIZES:
        await _check_hold(repository)
        full_page = per_page == _ACTIVITY_PAGE_SIZES[0]
        try:
            resp = await get_response(
                f"repos/{repository.owner}/{repository.repo}/{endpoint}?per_page={per_page}",
                etag=etag if full_page else None,
                now=pull_list.utc_now(),
            )
        except PageTooLargeError as exc:
            if per_page == _ACTIVITY_PAGE_SIZES[-1]:
                raise PullDataError(
                    "record_too_large",
                    f"GitHub's {subject} response is larger than Metabrowser can read",
                ) from exc
            continue
        return resp, full_page
    raise AssertionError("unreachable")


async def refresh_repo_activity(
    repository: ListedRepository,
    *,
    slot: contextlib.AbstractAsyncContextManager[None] | None = None,
    retry: bool = False,
    speculative: bool = False,
) -> None:
    """Refresh repository ``/activity`` and ``/events`` via conditional-ETag REST calls."""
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

            prior = await asyncio.to_thread(
                read_repo_activity,
                repository.home,
                repository.slug,
                repository.source,
                reader=reader,
            )
            prior_payload = prior.payload if prior is not None else None
            prior_act_etag = (
                _valid_etag(prior.activity_etag)
                if (prior is not None and prior_payload is not None)
                else None
            )
            prior_ev_etag = (
                _valid_etag(prior.events_etag)
                if (prior is not None and prior_payload is not None)
                else None
            )

            async def _fetch_endpoint(
                endpoint: str, etag: str | None, subject: str
            ) -> tuple[GhResponse, bool, str]:
                resp, full_page = await _fetch_bounded_rest_page(
                    repository, endpoint, etag=etag, subject=subject
                )
                return resp, full_page, utc_stamp(pull_list.utc_now())

            act_task = asyncio.ensure_future(
                _fetch_endpoint("activity", prior_act_etag, "repository activity")
            )
            ev_task = asyncio.ensure_future(
                _fetch_endpoint("events", prior_ev_etag, "repository events")
            )
            fetches = (act_task, ev_task)
            try:
                await asyncio.gather(*fetches, return_exceptions=True)
            except BaseException:
                for task in fetches:
                    task.cancel()
                await asyncio.gather(*fetches, return_exceptions=True)
                raise
            # Surface any rate-limit refusal first so a secondary error never hides a hold;
            # otherwise preserve deterministic activity-then-events failure precedence.
            exceptions = [exc for task in fetches if (exc := task.exception()) is not None]
            rate_exc = next(
                (
                    exc
                    for exc in exceptions
                    if isinstance(exc, PullDataError) and exc.state == "rate_limited"
                ),
                None,
            )
            if rate_exc is not None:
                raise rate_exc
            act_resp, act_full_page, act_checked_at = act_task.result()
            ev_resp, ev_full_page, ev_checked_at = ev_task.result()

            if act_resp.status == 304:
                if not act_full_page or prior_act_etag is None:
                    raise unconditional_304()
                merged_activity = prior_payload.activity_items if prior_payload is not None else ()
                new_act_etag: str | None = prior_act_etag
            else:
                act_raw = response_json(act_resp)
                if not isinstance(act_raw, list):
                    raise PullDataError(
                        "gh_failed", "GitHub answered with an activity list Metabrowser cannot read"
                    )
                incoming_activity = parse_activity_items(act_raw)
                merged_activity = merge_activity_items(
                    prior_payload.activity_items if prior_payload is not None else (),
                    incoming_activity,
                )
                new_act_etag = _valid_etag(act_resp.etag) if act_full_page else None

            poll_interval = _parse_poll_interval(
                ev_resp.headers,
                prior_payload.events_poll_interval_s if prior_payload is not None else None,
            )
            if ev_resp.status == 304:
                if not ev_full_page or prior_ev_etag is None:
                    raise unconditional_304()
                merged_events = prior_payload.event_items if prior_payload is not None else ()
                new_ev_etag: str | None = prior_ev_etag
            else:
                ev_raw = response_json(ev_resp)
                if not isinstance(ev_raw, list):
                    raise PullDataError(
                        "gh_failed", "GitHub answered with an events list Metabrowser cannot read"
                    )
                incoming_events = parse_event_items(ev_raw)
                merged_events = merge_event_items(
                    prior_payload.event_items if prior_payload is not None else (),
                    incoming_events,
                )
                new_ev_etag = _valid_etag(ev_resp.etag) if ev_full_page else None

            # Verify no account switch occurred during the REST reads; within the short TTL
            # on unchanged gh config/hosts.yml this returns immediately without spawning gh.
            with reuse_verified_account(now=pull_list.utc_now()):
                if await active_account() != login:
                    invalidate_account_cache()
                    raise PullDataError(
                        "account_changed",
                        "GitHub account changed while reading repository activity",
                    )

        now = utc_stamp(pull_list.utc_now())
        payload, _encoded = _fit_payload(
            fetched_at=now,
            activity_checked_at=act_checked_at,
            events_checked_at=ev_checked_at,
            events_poll_interval_s=poll_interval,
            activity_items=merged_activity,
            event_items=merged_events,
        )
        revision = compute_activity_revision(payload.activity_items, payload.event_items)
        stamp = PullRefreshStamp(outcome="succeeded", at=now, reader=reader)
        await run_lock_section(
            partial(
                publish_repo_activity,
                repository,
                reader=reader,
                payload=payload,
                revision=revision,
                activity_etag=new_act_etag,
                events_etag=new_ev_etag,
                stamp=stamp,
            )
        )
        return
    except FAILURES as exc:
        stamp = failure_stamp(
            exc,
            repository,
            reader=reader,
            subject="the repository's activity",
            unavailable="The repository's activity is unavailable",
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
            publish_repo_activity,
            repository,
            reader=reader,
            payload=None,
            revision="",
            activity_etag=None,
            events_etag=None,
            stamp=stamp,
        ),
        repository,
        stamp,
        _UNWRITTEN,
    )


# ── Envelope builders & coordinator helpers ───────────────────────────────────


def _epoch_of(timestamp: str) -> int:
    return int(parse_utc_timestamp(timestamp).timestamp())


def _in_window(ts_iso: str | None, *, since_s: int | None, now_s: int, unbounded: bool) -> bool:
    if ts_iso is None:
        return False
    try:
        ts = _epoch_of(ts_iso)
    except ValueError:
        return False
    if since_s is not None and ts < since_s:
        return False
    return not (not unbounded and ts > now_s)


def _in_query_bounds(ts: int, query: UpdateSourceRequest) -> bool:
    if query.since_s is not None and ts < query.since_s:
        return False
    if query.until_s is not None:
        return ts < query.until_s
    return not (query.window is not UpdatesWindow.all and ts > query.now_s)


def _project_release_wire(release: ReleaseSummary) -> dict[str, Any]:
    dumped = release.model_dump(mode="json")
    clean_url = safe_http_url(dumped.get("url"))
    clean_href = safe_http_url(dumped.get("href")) or "/view/"
    clean_actor = _sanitize_actor(release.actor)
    dumped["url"] = clean_url
    dumped["href"] = clean_href
    dumped["actor"] = clean_actor.model_dump(mode="json") if clean_actor is not None else None
    dumped["has_notes"] = bool(release.notes_excerpt or release.notes_blob_key)
    dumped["notes_spilled"] = bool(release.notes_blob_key)
    return dumped


def activity_view(app: Any) -> ActivityView:
    repository, coordinator = pull_list_route.served_repository(app), refresh_coordinator(app)
    refreshing = bool(
        repository is not None
        and coordinator is not None
        and coordinator.running(activity_job_key(repository.source))
    )
    catalog_refreshing = bool(
        repository is not None
        and coordinator is not None
        and coordinator.running(pull_list_route.catalog_job_key(repository.source))
    )
    return ActivityView(repository, coordinator, refreshing, catalog_refreshing)


def _empty_commit_groups() -> dict[str, Any]:
    return {
        "available": False,
        "pulls": [],
        "stacks": [],
        "stacks_available": False,
        "truncated": False,
    }


def _activity_merge_oids(
    pull_rows: Sequence[PullListRow],
    payload: RepoActivityPayload | None,
    *,
    existing: Mapping[int, str],
) -> dict[int, str]:
    """Combine exact ``PullRequestEvent`` merge OIDs with unambiguous 1-to-1 ``/activity`` merges."""
    merge_oids = dict(existing)
    if payload is None:
        return merge_oids
    claimed_oids = set(merge_oids.values())
    activity_merges: list[tuple[int, str, str]] = []
    for item in payload.activity_items:
        if (
            item.activity_type in ("pr_merge", "merge_queue_merge")
            and item.after is not None
            and item.after not in claimed_oids
        ):
            try:
                act_epoch = _epoch_of(item.timestamp)
            except ValueError:
                continue
            activity_merges.append((act_epoch, item.ref, item.after))
    if not activity_merges:
        return merge_oids

    candidates_by_pr: dict[int, list[int]] = {}
    candidates_by_act: dict[int, list[int]] = {}
    for row in pull_rows:
        if row.merged_at is None or row.number in merge_oids:
            continue
        try:
            merged_epoch = _epoch_of(row.merged_at)
        except ValueError:
            continue
        expected_ref = f"refs/heads/{row.base_ref}"
        for act_idx, (act_epoch, act_ref, _after) in enumerate(activity_merges):
            if act_ref != expected_ref:
                continue
            if abs(act_epoch - merged_epoch) <= SQUASH_PAIR_WINDOW_S:
                candidates_by_pr.setdefault(row.number, []).append(act_idx)
                candidates_by_act.setdefault(act_idx, []).append(row.number)

    for pr_number, act_indices in candidates_by_pr.items():
        if len(act_indices) != 1:
            continue
        act_idx = act_indices[0]
        if len(candidates_by_act.get(act_idx, ())) == 1:
            merge_oids[pr_number] = activity_merges[act_idx][2]
    return merge_oids


def _build_commit_groups(
    snapshot: ActivitySnapshot,
    payload: RepoActivityPayload | None,
    *,
    since_s: int | None,
    now_s: int,
    unbounded: bool,
) -> dict[str, Any]:
    """Project offline PR and PR-stack grouping brackets for bounded per-commit bar timelines."""
    if not snapshot.pulls_available:
        return _empty_commit_groups()

    window_rows: list[PullListRow] = []
    for row in snapshot.pull_rows:
        if (
            _in_window(row.merged_at, since_s=since_s, now_s=now_s, unbounded=unbounded)
            or _in_window(row.created_at, since_s=since_s, now_s=now_s, unbounded=unbounded)
            or _in_window(row.closed_at, since_s=since_s, now_s=now_s, unbounded=unbounded)
            or _in_window(row.updated_at, since_s=since_s, now_s=now_s, unbounded=unbounded)
        ):
            window_rows.append(row)

    window_rows.sort(key=lambda r: (r.merged_at or r.updated_at, r.number), reverse=True)
    truncated = snapshot.pulls_limited or len(window_rows) > REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS
    # Check 1-to-1 `/activity` merge collisions across ALL cached pull rows BEFORE slicing
    # to `selected[:REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS]` so burst merges (`gh stack merge`)
    # straddling the slice boundary never produce false 1-to-1 pairings.
    merge_oids = _activity_merge_oids(
        snapshot.pull_rows, payload, existing=_event_merge_oids(payload)
    )
    selected = window_rows[:REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS]

    pr_to_stack: dict[int, NativeStack] = {}
    if snapshot.stacks_available:
        for stack in sorted(snapshot.stacks, key=lambda s: (not s.open, -s.number)):
            for pr_num in stack.pulls:
                pr_to_stack.setdefault(pr_num, stack)

    referenced_stacks: dict[int, NativeStack] = {}
    for row in selected:
        stack = pr_to_stack.get(row.number)
        if stack is not None:
            referenced_stacks[stack.number] = stack

    ordered_stacks = sorted(referenced_stacks.values(), key=lambda s: s.number, reverse=True)
    if len(ordered_stacks) > REPO_ACTIVITY_COMMIT_GROUPS_MAX_STACKS:
        truncated = True
        ordered_stacks = ordered_stacks[:REPO_ACTIVITY_COMMIT_GROUPS_MAX_STACKS]
    kept_stack_numbers = {stack.number for stack in ordered_stacks}

    pulls_wire: list[dict[str, Any]] = []
    for row in selected:
        stack = pr_to_stack.get(row.number)
        stack_num = (
            stack.number if (stack is not None and stack.number in kept_stack_numbers) else None
        )
        pulls_wire.append(
            {
                "number": row.number,
                "title": row.title,
                "state": derive_pull_request_state(
                    state=row.state, draft=row.draft, merged_at=row.merged_at
                ),
                "href": f"/pull/{row.number}",
                "merged_at": row.merged_at,
                "head_oid": row.head_oid,
                "merge_commit_oid": merge_oids.get(row.number),
                "base_ref": row.base_ref,
                "head_ref": row.head_ref,
                "stack_number": stack_num,
            }
        )
    stacks_wire = [
        {
            "number": stack.number,
            "title": f"Stack #{stack.number}",
            "href": f"/stack/{stack.number}",
            "base_ref": stack.base_ref,
            "open": stack.open,
            "pull_numbers": list(stack.pulls),
        }
        for stack in ordered_stacks
    ]
    return {
        "available": True,
        "pulls": pulls_wire,
        "stacks": stacks_wire,
        "stacks_available": snapshot.stacks_available,
        "truncated": truncated,
    }


def _compute_envelope_revision(
    *,
    activity_items: Sequence[Mapping[str, Any]],
    event_items: Sequence[Mapping[str, Any]],
    releases: Sequence[Mapping[str, Any]],
    releases_total: int | None,
    pull_velocity: Mapping[str, Any],
    issue_velocity: Mapping[str, Any],
    branch_pulls: Mapping[str, Sequence[Mapping[str, Any]]],
    commit_groups: Mapping[str, Any],
) -> str:
    canonical = {
        "activity_items": list(activity_items),
        "event_items": list(event_items),
        "releases": list(releases),
        "releases_total": releases_total,
        "pull_velocity": dict(pull_velocity),
        "issue_velocity": dict(issue_velocity),
        "branch_pulls": {k: list(v) for k, v in sorted(branch_pulls.items())},
        "commit_groups": dict(commit_groups),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_activity_envelope(
    view: ActivityView,
    snapshot: ActivitySnapshot,
    *,
    window: UpdatesWindow = UpdatesWindow.d30,
    now_s: int | None = None,
    branches: Sequence[str] = (),
) -> ActivityEnvelope:
    """Project a pre-read :class:`ActivitySnapshot` into ``GET /api/plugin/github/activity``.

    Its ``hold`` is the page's own automatic ask's (:func:`envelope_hold`).
    """
    repository = view.repository
    empty_pull_velocity: dict[str, Any] = {
        "available": False,
        "opened": 0,
        "merged": 0,
        "closed": 0,
        "open_total": 0,
        "open_ready": 0,
        "open_failing": 0,
        "limited": False,
    }
    empty_issue_velocity: dict[str, Any] = {
        "open_total": None,
        "opened": 0,
        "closed": 0,
        "bounded": True,
        "covers_since": None,
    }
    if repository is None:
        return ActivityEnvelope(
            state="not_github",
            reason="not_github",
            freshness="absent",
            source=None,
            reader=None,
            window=window.value,
            fetched_at=None,
            fresh_for_s=0.0,
            revision=None,
            refreshing=False,
            hold=None,
            last_refresh=None,
            covers_since={"activity": None, "events": None},
            activity_items=[],
            event_items=[],
            releases=[],
            releases_total=None,
            pull_velocity=empty_pull_velocity,
            issue_velocity=empty_issue_velocity,
            branch_pulls={},
            commit_groups=_empty_commit_groups(),
        )

    effective_now = now_s if now_s is not None else int(pull_list.utc_now().timestamp())
    since_s = _window_since_s(window, effective_now)
    unbounded = window is UpdatesWindow.all

    stamp = last_refresh(repository.home, repository.source, snapshot)
    last_refresh_wire = stamp.model_dump(exclude={"reader"}) if stamp is not None else None
    payload = snapshot.activity_row.payload if snapshot.activity_row is not None else None
    fresh_s = remaining_freshness(stamp, payload)

    filtered_activity: list[dict[str, Any]] = []
    filtered_events: list[dict[str, Any]] = []
    issues_opened = 0
    issues_closed = 0
    if payload is not None:
        for act_item in payload.activity_items:
            if _in_window(
                act_item.timestamp, since_s=since_s, now_s=effective_now, unbounded=unbounded
            ):
                filtered_activity.append(act_item.model_dump(mode="json"))
        for ev_item in payload.event_items:
            if _in_window(
                ev_item.timestamp, since_s=since_s, now_s=effective_now, unbounded=unbounded
            ):
                filtered_events.append(ev_item.model_dump(mode="json"))
                if ev_item.event_type == "IssuesEvent":
                    if ev_item.action == "opened":
                        issues_opened += 1
                    elif ev_item.action == "closed":
                        issues_closed += 1

    releases_wire = [_project_release_wire(rel) for rel in snapshot.releases]

    pr_opened = 0
    pr_merged = 0
    pr_closed = 0
    if snapshot.pulls_available:
        for row in snapshot.pull_rows:
            if _in_window(
                row.created_at, since_s=since_s, now_s=effective_now, unbounded=unbounded
            ):
                pr_opened += 1
            if row.merged_at is not None and _in_window(
                row.merged_at, since_s=since_s, now_s=effective_now, unbounded=unbounded
            ):
                pr_merged += 1
            elif (
                row.state == "closed"
                and row.merged_at is None
                and _in_window(
                    row.closed_at, since_s=since_s, now_s=effective_now, unbounded=unbounded
                )
            ):
                pr_closed += 1

    open_total = (
        snapshot.checkpoint.totals["open"]
        if (snapshot.pulls_available and snapshot.checkpoint is not None)
        else 0
    )
    pulls_partial = (
        snapshot.pulls_available
        and snapshot.checkpoint is not None
        and not snapshot.checkpoint.done["all"]
    )
    pull_velocity: dict[str, Any] = {
        "available": snapshot.pulls_available,
        "opened": pr_opened,
        "merged": pr_merged,
        "closed": pr_closed,
        "open_total": open_total,
        "open_ready": snapshot.open_ready if snapshot.pulls_available else 0,
        "open_failing": snapshot.open_failing if snapshot.pulls_available else 0,
        "limited": snapshot.pulls_limited or pulls_partial,
    }
    if snapshot.issues_available and snapshot.issues_checkpoint is not None:
        cat_issues_opened = 0
        cat_issues_closed = 0
        for irow in snapshot.issue_rows:
            if _in_window(
                irow.created_at, since_s=since_s, now_s=effective_now, unbounded=unbounded
            ):
                cat_issues_opened += 1
            if (
                irow.state == "closed"
                and irow.closed_at is not None
                and _in_window(
                    irow.closed_at, since_s=since_s, now_s=effective_now, unbounded=unbounded
                )
            ):
                cat_issues_closed += 1
        issues_partial = (
            not snapshot.issues_checkpoint.done["all"] or snapshot.issues_checkpoint.backfill_capped
        )
        issue_velocity: dict[str, Any] = {
            "available": True,
            "has_issues_enabled": snapshot.has_issues_enabled,
            "open_total": (
                snapshot.issues_checkpoint.totals["open"] if snapshot.has_issues_enabled else 0
            ),
            "opened": cat_issues_opened,
            "closed": cat_issues_closed,
            "bounded": snapshot.issues_limited or issues_partial,
            "covers_since": None,
        }
    else:
        issue_velocity = {
            "available": False,
            "has_issues_enabled": snapshot.has_issues_enabled,
            "open_total": snapshot.open_issues if snapshot.has_issues_enabled else 0,
            "opened": issues_opened,
            "closed": issues_closed,
            "bounded": True,
            "covers_since": payload.events_covers_since if payload is not None else None,
        }

    branch_pulls: dict[str, list[dict[str, Any]]] = {}
    if branches:
        if snapshot.pulls_available:
            rp = ref_pulls_of(repository, refreshing=view.catalog_refreshing)
            for name in branches:
                branch_pulls[name] = [dict(entry) for entry in rp.pulls(name)]
        else:
            for name in branches:
                branch_pulls[name] = []

    commit_groups = _build_commit_groups(
        snapshot,
        payload,
        since_s=since_s,
        now_s=effective_now,
        unbounded=unbounded,
    )

    covers_since: dict[str, str | None] = {
        "activity": payload.activity_covers_since if payload is not None else None,
        "events": payload.events_covers_since if payload is not None else None,
    }

    has_any_data = (
        payload is not None
        or snapshot.pulls_available
        or snapshot.issues_available
        or bool(releases_wire)
        or snapshot.open_issues is not None
    )
    if not has_any_data:
        reason = (
            stamp.outcome if (stamp is not None and stamp.outcome != "succeeded") else "not_cached"
        )
        return ActivityEnvelope(
            state="absent",
            reason=reason,
            freshness="absent",
            source=repository.source,
            reader=None,
            window=window.value,
            fetched_at=None,
            fresh_for_s=fresh_s,
            revision=None,
            refreshing=view.refreshing,
            hold=envelope_hold(view, snapshot),
            last_refresh=last_refresh_wire,
            covers_since=covers_since,
            activity_items=[],
            event_items=[],
            releases=[],
            releases_total=None,
            pull_velocity=pull_velocity,
            issue_velocity=issue_velocity,
            branch_pulls=branch_pulls,
            commit_groups=commit_groups,
        )

    is_current = (
        payload is not None and fresh_s > 0 and stamp is not None and stamp.outcome == "succeeded"
    )
    freshness: Literal["current", "stale"] = "current" if is_current else "stale"
    revision = _compute_envelope_revision(
        activity_items=filtered_activity,
        event_items=filtered_events,
        releases=releases_wire,
        releases_total=snapshot.releases_total,
        pull_velocity=pull_velocity,
        issue_velocity=issue_velocity,
        branch_pulls=branch_pulls,
        commit_groups=commit_groups,
    )
    return ActivityEnvelope(
        state=freshness,
        reason=None,
        freshness=freshness,
        source=repository.source,
        reader=snapshot.active_reader,
        window=window.value,
        fetched_at=payload.fetched_at if payload is not None else None,
        fresh_for_s=fresh_s,
        revision=revision,
        refreshing=view.refreshing,
        hold=envelope_hold(view, snapshot),
        last_refresh=last_refresh_wire,
        covers_since=covers_since,
        activity_items=filtered_activity,
        event_items=filtered_events,
        releases=releases_wire,
        releases_total=snapshot.releases_total,
        pull_velocity=pull_velocity,
        issue_velocity=issue_velocity,
        branch_pulls=branch_pulls,
        commit_groups=commit_groups,
    )


def activity_envelope(
    view: ActivityView,
    *,
    window: UpdatesWindow = UpdatesWindow.d30,
    now_s: int | None = None,
    branches: Sequence[str] = (),
) -> ActivityEnvelope:
    """Read one RO snapshot and project the ``GET /api/plugin/github/activity`` envelope."""
    effective_now = now_s if now_s is not None else int(pull_list.utc_now().timestamp())
    since_s = _window_since_s(window, effective_now)
    snapshot = read_activity_snapshot(
        view.repository,
        since_s=since_s,
        include_open_health=True,
        include_contributors=False,
        include_stacks=True,
    )
    return build_activity_envelope(
        view, snapshot, window=window, now_s=effective_now, branches=branches
    )


def envelope_etag(envelope: ActivityEnvelope) -> str:
    """Scoped ETag omitting the ``fresh_for_s`` countdown (expiry moves ``state``)."""
    stable = {key: value for key, value in envelope.items() if key != "fresh_for_s"}
    digest = hashlib.sha256(
        json.dumps(stable, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return build_scoped_etag(f"activity-{digest[:32]}")


_TOKEN_READ_OPCODES: Final[int] = 50_000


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


def _parse_activity_probe_row(
    key: object,
    op_ver: object,
    op_upd: object,
    body_len: object,
    rowid: object,
    body: object,
    *,
    source: str,
) -> tuple[list[object], _ActProbeRow | None]:
    """Extract metadata and reader-filtered freshness fields in one JSON parse."""
    if (
        not isinstance(key, str)
        or not key.startswith(_REPO_ACTIVITY_OP_PREFIX)
        or not isinstance(body, str)
        or type(rowid) is not int
        or len(body.encode("utf-8")) > _REPO_ACTIVITY_ROW_MAX_BYTES
    ):
        return [key, op_ver, op_upd, body_len, rowid, None, None, None, False], None
    key_reader = key.removeprefix(_REPO_ACTIVITY_OP_PREFIX)
    try:
        raw = json.loads(body)
    except ValueError:
        return [key, op_ver, op_upd, body_len, rowid, None, None, None, False], None
    if not isinstance(raw, dict):
        return [key, op_ver, op_upd, body_len, rowid, None, None, None, False], None
    reader = raw.get("reader")
    row_source = raw.get("source")
    revision = raw.get("revision")
    observed_at = raw.get("observed_at")
    if (
        raw.get("schema_version") != REPO_ACTIVITY_SCHEMA_VERSION
        or not isinstance(reader, str)
        or reader != key_reader
        or not isinstance(row_source, str)
        or row_source != source
        or not isinstance(revision, str)
        or not isinstance(observed_at, str)
    ):
        return [key, op_ver, op_upd, body_len, rowid, None, None, None, False], None
    try:
        parsed_stamp = PullRefreshStamp.model_validate(
            normalize_persisted_stamp_outcome(raw.get("last_refresh"))
        )
    except (ValueError, ValidationError):
        return [key, op_ver, op_upd, body_len, rowid, None, None, None, False], None
    raw_seq = raw.get("seq", 0)
    seq = raw_seq if (type(raw_seq) is int and raw_seq >= 0) else 0
    raw_payload = raw.get("payload")
    has_payload = isinstance(raw_payload, dict)
    poll_s: int | None = None
    if has_payload:
        raw_poll = raw_payload.get("events_poll_interval_s")
        if type(raw_poll) is int and _MIN_POLL_INTERVAL_S <= raw_poll <= _MAX_POLL_INTERVAL_S:
            poll_s = raw_poll
    order_key = (observed_at, parsed_stamp.at, seq, rowid, 1 if reader else 0)
    meta = [key, op_ver, op_upd, body_len, rowid, revision, observed_at, seq, has_payload]
    return meta, _ActProbeRow(
        reader=reader,
        order_key=order_key,
        stamp=parsed_stamp,
        poll_s=poll_s,
        has_payload=has_payload,
    )


def _read_catalog_cache_token(
    repository: ListedRepository,
    *,
    include_open_health: bool,
    include_contributors: bool,
    include_stacks: bool,
    catalog_refreshing: bool = False,
    branches: Sequence[str] = (),
    now: datetime | None = None,
) -> str | None:
    """Lightweight, strictly read-only token of every input read for *repository*.

    Uses O(1) indexed SQLite probes cached per ``(PRAGMA data_version, file stats)``
    inside :func:`catalog_read_snapshot` (zero full-table scans, zero writes, zero schema
    changes) combined with fresh file stats (including Tier 2 stack blobs), in-memory
    unwritten outcomes, live freshness/hold transition flags, and optional alias/branch-pull
    tokens. Returns ``None`` on transient/unreadable SQLite errors so callers safely bypass
    memoization.
    """
    db_path = repository.home / source_pulls_catalog(repository.slug)
    wal_path = Path(f"{db_path}-wal")
    shm_path = Path(f"{db_path}-shm")
    db_stat = _stat_pair(db_path)
    wal_stat = _stat_pair(wal_path)
    shm_stat = _stat_pair(shm_path)
    cache_epoch = cache_use_epoch(repository.home)
    now_dt = now if now is not None else pull_list.utc_now()
    unwritten = _UNWRITTEN.last_refresh(repository.home, repository.source, None)
    unwritten_sig = _stamp_signature(unwritten)
    meta_unwritten_sig = _stamp_signature(
        repo_metadata._UNWRITTEN.last_refresh(  # pyright: ignore[reportPrivateUsage]
            repository.home, repository.source, None
        )
    )
    unwritten_fresh = _freshness_at(unwritten, REPO_ACTIVITY_FRESH_FOR_S, now=now_dt) > 0
    unwritten_hold = (
        unwritten
        if unwritten is not None and pull_list.rate_limit_holds(unwritten, now=now_dt)
        else None
    )
    alias_digest = _active_aliases(repository).digest if include_contributors else ""
    ref_pulls_token = (
        ref_pulls_of(repository, refreshing=catalog_refreshing).token if branches else ""
    )

    def probe(
        db: sqlite3.Connection, version: int, checkpoint: CatalogState | None
    ) -> _CatalogDbProbeSummary:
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
            include_open_health,
            include_contributors,
            include_stacks,
            repository.source,
        )
        with _CATALOG_PROBE_CACHE_LOCK:
            cached_summary = _CATALOG_PROBE_CACHE.get(probe_key)
            if cached_summary is not None:
                _CATALOG_PROBE_CACHE.move_to_end(probe_key)
                return cached_summary

        cp_sig: object = None
        if checkpoint is not None and checkpoint.source == repository.source:
            cp_sig = [
                checkpoint.reader,
                checkpoint.epoch,
                checkpoint.revision,
                checkpoint.watermark,
                bool(checkpoint.done["all"]),
                checkpoint.totals["open"],
                checkpoint.cached["all"],
            ]

        act_rows_meta: list[list[object]] = []
        act_rows: list[_ActProbeRow] = []
        catalog_stamp: PullRefreshStamp | None = None
        side_ops: list[list[object]] = []
        if version >= 5:
            raw_act = db.execute(
                "SELECT key, version, updated_at, length(body), rowid, "
                "CASE WHEN length(body) <= ? THEN body ELSE NULL END "
                "FROM repo_ops WHERE key >= ? AND key < ? ORDER BY key",
                (_REPO_ACTIVITY_ROW_MAX_BYTES, _REPO_ACTIVITY_OP_PREFIX, _REPO_ACTIVITY_OP_UPPER),
            ).fetchall()
            for key, op_ver, op_upd, body_len, rowid, body in raw_act:
                meta, parsed_row = _parse_activity_probe_row(
                    key, op_ver, op_upd, body_len, rowid, body, source=repository.source
                )
                act_rows_meta.append(meta)
                if parsed_row is not None:
                    act_rows.append(parsed_row)

            op_keys = (
                (_LIST_REFRESH_ALL_KEY, ISSUE_LIST_REFRESH_ALL_KEY, STATUSES_SCAN_OP_KEY)
                if include_open_health
                else (_LIST_REFRESH_ALL_KEY, ISSUE_LIST_REFRESH_ALL_KEY)
            )
            placeholders = ",".join("?" for _ in op_keys)
            for op_key, op_ver, op_upd, body_len, op_body in db.execute(
                f"SELECT key, version, updated_at, length(body), "
                f"CASE WHEN key = ? THEN body ELSE NULL END "
                f"FROM repo_ops WHERE key IN ({placeholders}) ORDER BY key",
                (_LIST_REFRESH_ALL_KEY, *op_keys),
            ).fetchall():
                side_ops.append([op_key, op_ver, op_upd, body_len])
                if op_key == _LIST_REFRESH_ALL_KEY and isinstance(op_body, str):
                    with contextlib.suppress(ValueError, ValidationError):
                        catalog_stamp = parse_refresh_stamp_json(op_body)

        pulls_sig: object = None
        if version >= 6 and cp_sig is not None:
            latest_updated = db.execute(
                "SELECT updated_at, number FROM pulls ORDER BY updated_at DESC, number DESC LIMIT 1"
            ).fetchone()
            latest_number = db.execute(
                "SELECT number FROM pulls ORDER BY number DESC LIMIT 1"
            ).fetchone()
            latest_open = db.execute(
                "SELECT updated_at, number FROM pulls WHERE state = 'open' "
                "ORDER BY updated_at DESC, number DESC LIMIT 1"
            ).fetchone()
            pulls_sig = [
                list(latest_updated) if latest_updated is not None else None,
                latest_number[0] if latest_number is not None else None,
                list(latest_open) if latest_open is not None else None,
            ]

        status_sig: object = None
        if include_open_health and version >= 3 and cp_sig is not None:
            max_status = db.execute(
                "SELECT number, head, observed_at FROM pull_status ORDER BY number DESC LIMIT 1"
            ).fetchone()
            min_status = db.execute(
                "SELECT number, head, observed_at FROM pull_status ORDER BY number ASC LIMIT 1"
            ).fetchone()
            status_sig = [
                list(max_status) if max_status is not None else None,
                list(min_status) if min_status is not None else None,
            ]

        meta_sig: list[list[object]] = []
        if version >= 7:
            meta_sig = [
                list(row)
                for row in db.execute(
                    "SELECT reader, revision, observed_at, rowid FROM repo_metadata "
                    "WHERE source = ? ORDER BY reader",
                    (repository.source,),
                ).fetchall()
            ]

        contrib_sig: object = None
        if include_contributors and version >= 8:
            latest_prof = db.execute(
                "SELECT rowid, reader, login, revision, observed_at "
                "FROM contributor_profiles ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            latest_attr = db.execute(
                "SELECT rowid, reader, oid, login, status, resolved_at "
                "FROM commit_attributions ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            contrib_ops = [
                list(row)
                for row in db.execute(
                    "SELECT key, version, updated_at, length(body) FROM repo_ops "
                    "WHERE key >= 'contributors_refresh' AND key < 'contributors_refresi' "
                    "ORDER BY key"
                ).fetchall()
            ]
            contrib_sig = [
                list(latest_prof) if latest_prof is not None else None,
                list(latest_attr) if latest_attr is not None else None,
                contrib_ops,
            ]

        stack_blobs: tuple[tuple[object, ...], ...] = ()
        if include_stacks and version >= 5:
            stack_blobs = tuple(
                tuple(row)
                for row in db.execute(
                    "SELECT entity_key, revision, blob_sha256, byte_size, observed_at "
                    "FROM blob_meta WHERE kind = ? ORDER BY entity_key",
                    (STACKS_BLOB_KIND,),
                ).fetchall()
            )

        issue_cp_sig: object = None
        issues_sig: object = None
        if version >= 9:
            raw_issue_cp = db.execute(
                "SELECT version, updated_at, length(body), "
                "CASE WHEN length(body) <= ? THEN body ELSE NULL END "
                "FROM repo_ops WHERE key = ?",
                (_REPO_ACTIVITY_ROW_MAX_BYTES, ISSUE_CHECKPOINT_OP_KEY),
            ).fetchone()
            if raw_issue_cp is not None:
                issue_cp_sig = list(raw_issue_cp)
                latest_issue_updated = db.execute(
                    "SELECT updated_at, number FROM issues "
                    "ORDER BY updated_at DESC, number DESC LIMIT 1"
                ).fetchone()
                latest_issue_number = db.execute(
                    "SELECT number FROM issues ORDER BY number DESC LIMIT 1"
                ).fetchone()
                latest_issue_open = db.execute(
                    "SELECT updated_at, number FROM issues WHERE state = 'open' "
                    "ORDER BY updated_at DESC, number DESC LIMIT 1"
                ).fetchone()
                issues_sig = [
                    list(latest_issue_updated) if latest_issue_updated is not None else None,
                    latest_issue_number[0] if latest_issue_number is not None else None,
                    list(latest_issue_open) if latest_issue_open is not None else None,
                ]

        summary = _CatalogDbProbeSummary(
            static_part={
                "v": version,
                "cp": cp_sig,
                "act": act_rows_meta,
                "ops": side_ops,
                "pulls": pulls_sig,
                "status": status_sig,
                "meta": meta_sig,
                "contrib": contrib_sig,
                "issue_cp": issue_cp_sig,
                "issues": issues_sig,
            },
            act_rows=tuple(act_rows),
            catalog_stamp=catalog_stamp,
            stack_blobs=stack_blobs,
        )
        with _CATALOG_PROBE_CACHE_LOCK:
            _CATALOG_PROBE_CACHE[probe_key] = summary
            _CATALOG_PROBE_CACHE.move_to_end(probe_key)
            while len(_CATALOG_PROBE_CACHE) > _CATALOG_PROBE_CACHE_MAX_ENTRIES:
                _CATALOG_PROBE_CACHE.popitem(last=False)
        return summary

    try:
        summary_or_absent: object = catalog_read_snapshot(
            repository.home,
            repository.slug,
            probe,
            default=_ABSENT_CATALOG,
            strict=True,
            read_opcodes=_TOKEN_READ_OPCODES,
        )
    except (PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None

    shared_holds = _shared_hold_stamps(repository, now=now_dt)
    if summary_or_absent is _ABSENT_CATALOG:
        absent_candidates = [
            *([unwritten_hold] if unwritten_hold is not None else []),
            *shared_holds,
        ]
        db_part: dict[str, Any] = {
            "absent": True,
            "fresh": unwritten_fresh,
            "hold": _stamp_signature(_pick_longest_active_hold(absent_candidates, now=now_dt)),
        }
    else:
        assert isinstance(summary_or_absent, _CatalogDbProbeSummary)
        summary = summary_or_absent
        row_by_reader = {row.reader: row for row in summary.act_rows}
        active_hold = _pick_longest_active_hold([row.stamp for row in summary.act_rows], now=now_dt)
        latest_row = (
            max(summary.act_rows, key=lambda row: row.order_key) if summary.act_rows else None
        )
        durable_stamp = (
            active_hold
            if active_hold is not None
            else (latest_row.stamp if latest_row is not None else None)
        )
        effective_stamp = _UNWRITTEN.last_refresh(repository.home, repository.source, durable_stamp)
        # Mirror _read_snapshot_in_tx reader selection so a reader without a payload row
        # never inherits another reader's events_poll_interval_s.
        active_row: _ActProbeRow | None = None
        if effective_stamp is not None and effective_stamp.reader is not None:
            active_row = row_by_reader.get(effective_stamp.reader)
        else:
            payload_rows = [row for row in summary.act_rows if row.reader and row.has_payload]
            if payload_rows:
                active_row = max(payload_rows, key=lambda row: row.order_key)
        active_poll_s = (
            active_row.poll_s if (active_row is not None and active_row.has_payload) else None
        )
        freshness_window = (
            max(REPO_ACTIVITY_FRESH_FOR_S, float(active_poll_s))
            if active_poll_s is not None
            else REPO_ACTIVITY_FRESH_FOR_S
        )
        is_fresh = _freshness_at(effective_stamp, freshness_window, now=now_dt) > 0
        hold_candidates = [row.stamp for row in summary.act_rows]
        if unwritten is not None:
            hold_candidates.append(unwritten)
        if summary.catalog_stamp is not None:
            hold_candidates.append(summary.catalog_stamp)
        hold_candidates.extend(shared_holds)
        combined_hold = _pick_longest_active_hold(hold_candidates, now=now_dt)

        stacks_sig: list[list[object]] | None = None
        if include_stacks:
            blobs_dir = source_pulls_blobs(repository.slug)
            stacks_sig = []
            for entity_key, rev, sha, size, obs_at in summary.stack_blobs:
                blob_stat = (
                    _stat_pair(repository.home / blob_relative_path(blobs_dir, sha))
                    if isinstance(sha, str) and len(sha) == 64
                    else None
                )
                stacks_sig.append([entity_key, rev, sha, size, obs_at, blob_stat])

        db_part = {
            **summary.static_part,
            "stacks": stacks_sig,
            "fresh": is_fresh,
            "hold": _stamp_signature(combined_hold),
        }

    full = {
        "db_stat": db_stat,
        "wal_stat": wal_stat,
        "shm_stat": shm_stat,
        "db": db_part,
        "unwritten": unwritten_sig,
        "meta_unwritten": meta_unwritten_sig,
        "aliases": alias_digest,
        "ref_pulls": ref_pulls_token,
        "budget": budget_signature(("core",), now_dt),
    }
    encoded = json.dumps(full, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:32]


def _window_validity_bounds(
    snapshot: ActivitySnapshot,
    window: UpdatesWindow,
    effective_now: int,
) -> tuple[int, int]:
    """Exact ``[valid_min_s, valid_max_s]`` range where ``now_s`` yields identical window filtering."""
    duration = WINDOW_SECONDS[window]
    if duration is None:
        return 0, _MAX_NOW_EPOCH
    since_s = max(0, effective_now - duration)
    # Never reuse a narrower SQLite ``updated_at >= since_s`` scan if a clock moves backwards.
    valid_min = effective_now
    valid_max = _MAX_NOW_EPOCH

    def _bound(ts_iso: str | None) -> None:
        nonlocal valid_min, valid_max
        if ts_iso is None:
            return
        try:
            ts = _epoch_of(ts_iso)
        except ValueError:
            return
        if ts > effective_now:
            valid_max = min(valid_max, ts - 1)
        elif ts >= since_s:
            valid_min = max(valid_min, ts)
            valid_max = min(valid_max, ts + duration)
        else:
            valid_min = max(valid_min, ts + duration + 1)

    payload = snapshot.activity_row.payload if snapshot.activity_row is not None else None
    if payload is not None:
        for act_item in payload.activity_items:
            _bound(act_item.timestamp)
        for ev_item in payload.event_items:
            _bound(ev_item.timestamp)
    if snapshot.pulls_available:
        for row in snapshot.pull_rows:
            _bound(row.created_at)
            _bound(row.merged_at)
            _bound(row.closed_at)
            _bound(row.updated_at)
    if snapshot.pulls_limited:
        if snapshot.pulls_overflow_updated_at is not None:
            try:
                overflow_ts = _epoch_of(snapshot.pulls_overflow_updated_at)
            except ValueError:
                valid_max = effective_now
            else:
                if overflow_ts > effective_now:
                    valid_max = min(valid_max, overflow_ts - 1)
                elif overflow_ts >= since_s:
                    valid_max = min(valid_max, overflow_ts + duration)
                else:
                    valid_max = effective_now
        else:
            valid_max = effective_now
    if snapshot.issues_available:
        for issue_row in snapshot.issue_rows:
            _bound(issue_row.created_at)
            _bound(issue_row.closed_at)
            _bound(issue_row.updated_at)
    if snapshot.issues_limited:
        if snapshot.issues_overflow_updated_at is not None:
            try:
                overflow_ts = _epoch_of(snapshot.issues_overflow_updated_at)
            except ValueError:
                valid_max = effective_now
            else:
                if overflow_ts > effective_now:
                    valid_max = min(valid_max, overflow_ts - 1)
                elif overflow_ts >= since_s:
                    valid_max = min(valid_max, overflow_ts + duration)
                else:
                    valid_max = effective_now
        else:
            valid_max = effective_now
    return valid_min, valid_max


def cached_activity_response(
    view: ActivityView,
    *,
    window: UpdatesWindow = UpdatesWindow.d30,
    now_s: int | None = None,
    branches: Sequence[str] = (),
) -> CachedActivityAnswer:
    """Return a memoized ``GET /api/plugin/github/activity`` answer (ETag + encoded body)."""
    repository = view.repository
    now_dt = pull_list.utc_now()
    effective_now = now_s if now_s is not None else int(now_dt.timestamp())
    branch_tuple = tuple(branches)
    if repository is None:
        env = build_activity_envelope(
            view, _empty_snapshot(), window=window, now_s=effective_now, branches=branch_tuple
        )
        etag = envelope_etag(env)
        body = json.dumps(dict(env), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return CachedActivityAnswer(
            etag=etag,
            fresh_s=env["fresh_for_s"],
            cached_fresh_s=env["fresh_for_s"],
            cached_body=body,
            envelope=env,
        )

    token = _read_catalog_cache_token(
        repository,
        include_open_health=True,
        include_contributors=False,
        include_stacks=True,
        catalog_refreshing=view.catalog_refreshing,
        branches=branch_tuple,
        now=now_dt,
    )
    memo_key: tuple[object, ...] | None = None
    if token is not None:
        memo_key = (
            str(repository.home),
            repository.slug,
            repository.source,
            window.value,
            branch_tuple,
            view.refreshing,
            view.catalog_refreshing,
            f"now:{now_s}" if now_s is not None else "live",
            token,
        )
        with _ACTIVITY_MEMO_LOCK:
            entry = _ACTIVITY_MEMO.get(memo_key)
            if entry is not None and (
                now_s is not None or (entry.valid_min_s <= effective_now <= entry.valid_max_s)
            ):
                fresh_s = _freshness_at(entry.stamp, entry.freshness_window_s, now=now_dt)
                if not (entry.envelope["state"] == "current" and fresh_s <= 0.0):
                    _ACTIVITY_MEMO.move_to_end(memo_key)
                    return CachedActivityAnswer(
                        etag=entry.etag,
                        fresh_s=fresh_s,
                        cached_fresh_s=entry.cached_fresh_s,
                        cached_body=entry.cached_body,
                        envelope=entry.envelope,
                    )

    since_s = _window_since_s(window, effective_now)
    snapshot = read_activity_snapshot(
        repository,
        since_s=since_s,
        include_open_health=True,
        include_contributors=False,
        include_stacks=True,
    )
    env = build_activity_envelope(
        view, snapshot, window=window, now_s=effective_now, branches=branch_tuple
    )
    etag = envelope_etag(env)
    body = json.dumps(dict(env), separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    if memo_key is not None and not snapshot.pulls_degraded:
        after_token = _read_catalog_cache_token(
            repository,
            include_open_health=True,
            include_contributors=False,
            include_stacks=True,
            catalog_refreshing=view.catalog_refreshing,
            branches=branch_tuple,
        )
        if after_token == token:
            stamp = last_refresh(repository.home, repository.source, snapshot)
            payload = snapshot.activity_row.payload if snapshot.activity_row is not None else None
            freshness_window_s = effective_freshness_s(payload)
            valid_min_s, valid_max_s = (
                (0, _MAX_NOW_EPOCH)
                if now_s is not None
                else _window_validity_bounds(snapshot, window, effective_now)
            )
            entry = _ActivityMemoEntry(
                envelope=env,
                etag=etag,
                stamp=stamp,
                freshness_window_s=freshness_window_s,
                cached_fresh_s=env["fresh_for_s"],
                cached_body=body,
                valid_min_s=valid_min_s,
                valid_max_s=valid_max_s,
            )
            with _ACTIVITY_MEMO_LOCK:
                _ACTIVITY_MEMO[memo_key] = entry
                _ACTIVITY_MEMO.move_to_end(memo_key)
                while len(_ACTIVITY_MEMO) > _ACTIVITY_MEMO_MAX_ENTRIES:
                    _ACTIVITY_MEMO.popitem(last=False)

    return CachedActivityAnswer(
        etag=etag,
        fresh_s=env["fresh_for_s"],
        cached_fresh_s=env["fresh_for_s"],
        cached_body=body,
        envelope=env,
    )


def start_refresh(
    view: ActivityView,
    ask: ActivityRefreshRequest,
    *,
    wanted: bool,
) -> Literal["started", "joined", "not_due"]:
    """Start or join the single-flight repository activity refresh job."""
    repository, coordinator = view.repository, view.coordinator
    assert repository is not None and coordinator is not None
    key = activity_job_key(repository.source)
    if coordinator.running(key):
        return "joined"
    if not wanted:
        return "not_due"
    slot = coordinator.selected_pulse_slot() if ask.retry else coordinator.pulse_slot()
    return coordinator.start(
        key,
        partial(
            refresh_repo_activity,
            repository,
            slot=slot,
            retry=ask.retry,
            speculative=ask.speculative,
        ),
        network=False,
    )


# ── Offline Release Notes Inert Markdown ──────────────────────────────────────


async def render_release_markdown(
    repository: ListedRepository | None,
    release_id: str,
) -> tuple[int, dict[str, Any], str | None]:
    """Render one cached release's Markdown notes offline as inert HTML.

    Reads strictly from ``repo_releases``, ``repo_metadata``, and Tier 2
    ``ProviderBlobStore`` with zero disk writes and never invokes ``gh``.
    Returns ``(status_code, payload, scoped_etag)``.
    """
    if repository is None:
        return (
            409,
            {"error": "this server serves no GitHub repository", "code": "not_github"},
            None,
        )

    from metabrowser.builtin_plugins.github.releases import find_cached_release

    loaded = await asyncio.to_thread(find_cached_release, repository, release_id)
    if loaded is None:
        return (
            404,
            {
                "error": "Release not found.",
                "code": "release_not_found",
            },
            None,
        )

    release, revision, text, truncated = loaded
    encoded_tag = urllib.parse.quote(release.tag_name, safe="/")
    link_base = safe_http_url(release.url) or f"{repository.source}/releases/tag/{encoded_tag}"
    if text.strip():
        try:
            html = await render_inert_markdown(
                text,
                source_path=f"release-{release.id}.md",
                cache_scope=f"release:{release.id}",
                link_base=link_base,
                mark_path_relative=True,
            )
        except InertRenderRefused as refused:
            return refused.http_status, {**refused.payload(), "release_id": release.id}, None
        except (kpress_adapter.KPressInvalidRequestError, kpress_adapter.KPressRenderError) as exc:
            return (
                422,
                {"error": f"the text could not be rendered: {exc}", "code": "render_failed"},
                None,
            )
    else:
        html = ""

    assets = await asyncio.to_thread(kpress_adapter.document_stylesheets)
    body: dict[str, Any] = {
        "release_id": release.id,
        "tag_name": release.tag_name,
        "revision": revision,
        "truncated": truncated,
        "html": html,
        "assets": assets,
    }
    digest = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    etag = build_scoped_etag(f"release-markdown-{digest[:32]}")
    return 200, body, etag


# ── /api/updates Provider Sources ─────────────────────────────────────────────


class _SharedUpdatesSnapshot:
    """Request-scoped RO snapshot shared by ``PullRequestsUpdateSource`` and ``GithubActivityUpdateSource``."""

    def __init__(self, repository: ListedRepository) -> None:
        self._repository = repository
        self._lock = asyncio.Lock()
        self._key: tuple[int | None, int | None, int, UpdatesWindow] | None = None
        self._snapshot: ActivitySnapshot | None = None
        self._token_task: asyncio.Task[str | None] | None = None

    @property
    def repository(self) -> ListedRepository:
        return self._repository

    async def cache_token(self) -> str | None:
        """Share one lightweight read-only catalog probe across concurrent callers in a wave."""
        task = self._token_task
        if task is None or task.done():
            task = asyncio.create_task(
                asyncio.to_thread(
                    _read_catalog_cache_token,
                    self._repository,
                    include_open_health=False,
                    include_contributors=True,
                    include_stacks=True,
                )
            )
            self._token_task = task
        try:
            return await asyncio.shield(task)
        finally:
            if task.done() and self._token_task is task:
                self._token_task = None

    async def read(self, query: UpdateSourceRequest) -> ActivitySnapshot:
        key = (query.since_s, query.until_s, query.now_s, query.window)
        async with self._lock:
            if self._snapshot is not None and self._key == key:
                return self._snapshot
            snap = await asyncio.to_thread(
                read_activity_snapshot,
                self._repository,
                since_s=query.since_s,
                include_open_health=False,
                include_contributors=True,
                include_stacks=True,
            )
            self._key = key
            self._snapshot = snap
            return snap


def _pr_actor(row: PullListRow, profiles_by_cf: Mapping[str, ContributorProfile]) -> Actor | None:
    if not row.author:
        return None
    profile = profiles_by_cf.get(row.author.casefold())
    if profile is not None:
        return Actor(
            name=profile.name or profile.login,
            login=profile.login,
            avatar_url=avatar_url(profile.avatar_url),
            is_bot=profile.is_bot,
            contributor_id=f"gh:{profile.login}",
        )
    clean_avatar = avatar_url(row.author_avatar_url)
    return Actor(
        name=row.author,
        login=row.author,
        avatar_url=clean_avatar,
        is_bot=row.author.endswith("[bot]")
        or (clean_avatar is not None and "/in/" in clean_avatar),
        contributor_id=f"gh:{row.author}",
    )


def _event_merge_oids(payload: RepoActivityPayload | None) -> dict[int, str]:
    if payload is None:
        return {}
    mapping: dict[int, str] = {}
    for item in payload.event_items:
        if (
            item.event_type == "PullRequestEvent"
            and item.action == "merged"
            and item.number is not None
            and item.merge_commit_sha is not None
            and item.number not in mapping
        ):
            mapping[item.number] = item.merge_commit_sha
    return mapping


def _enrich_event_actor(
    actor: Actor | None, profiles_by_cf: Mapping[str, ContributorProfile]
) -> Actor | None:
    clean = _sanitize_actor(actor)
    if clean is None or not clean.login:
        return clean
    profile = profiles_by_cf.get(clean.login.casefold())
    if profile is None:
        return clean
    return Actor(
        name=profile.name or profile.login,
        login=profile.login,
        avatar_url=avatar_url(profile.avatar_url) or clean.avatar_url,
        is_bot=profile.is_bot,
        contributor_id=f"gh:{profile.login}",
    )


def _event_issue_closers(
    payload: RepoActivityPayload | None,
    profiles_by_cf: Mapping[str, ContributorProfile],
) -> dict[int, list[tuple[int, Actor]]]:
    """Index ``IssuesEvent(action="closed")`` actors by issue number for closer enrichment."""
    if payload is None:
        return {}
    closers: dict[int, list[tuple[int, Actor]]] = {}
    for item in payload.event_items:
        if (
            item.event_type != "IssuesEvent"
            or item.action != "closed"
            or item.number is None
            or item.actor is None
        ):
            continue
        try:
            ev_ts = _epoch_of(item.timestamp)
        except ValueError:
            continue
        enriched = _enrich_event_actor(item.actor, profiles_by_cf)
        if enriched is not None:
            closers.setdefault(item.number, []).append((ev_ts, enriched))
    return closers


def _match_issue_closer(
    closers: Mapping[int, Sequence[tuple[int, Actor]]],
    issue_number: int,
    closed_at_s: int,
    *,
    window_s: int = SQUASH_PAIR_WINDOW_S,
) -> Actor | None:
    candidates = closers.get(issue_number)
    if not candidates:
        return None
    within = [
        (abs(ev_ts - closed_at_s), ev_ts, actor.login or "", actor)
        for ev_ts, actor in candidates
        if abs(ev_ts - closed_at_s) <= window_s
    ]
    if not within:
        return None
    within.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
    return within[0][3]


def _short_token(prefix: str, payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"{prefix}:{hashlib.sha256(encoded).hexdigest()[:16]}"


def _actor_token(snap: ActivitySnapshot) -> str:
    payload: dict[str, Any] = {
        "map": {k: v.model_dump(mode="json") for k, v in snap.actor_map.items()},
        "aliases": {k: sorted(v) for k, v in snap.actor_aliases.items()},
    }
    if snap.alias_digest:
        payload["alias_digest"] = snap.alias_digest
    return _short_token("actors", payload)


class PullRequestsUpdateSource:
    """``pull-requests`` source for ``GET /api/updates`` backed by cached WAL ``pulls`` + contributor maps."""

    def __init__(self, shared: _SharedUpdatesSnapshot) -> None:
        self._shared = shared

    @property
    def id(self) -> str:
        return "pull-requests"

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset({"opened", "merged", "closed", "stack-opened", "stack-merged"})

    async def cache_token(self, query: UpdateSourceRequest) -> str | None:
        del query
        return await self._shared.cache_token()

    async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
        snap = await self._shared.read(query)
        actor_token = _actor_token(snap)
        if snap.pulls_degraded:
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="failed", reason="query_interrupted"),
                token=f"failed:query_interrupted:{actor_token}",
                actor_map=snap.actor_map,
                actor_aliases=snap.actor_aliases,
                memoizable=False,
            )
        if not snap.pulls_available or snap.checkpoint is None:
            if snap.catalog_stamp is not None and snap.catalog_stamp.outcome != "succeeded":
                reason = snap.catalog_stamp.outcome
                return UpdateSourceResult(
                    coverage=SourceCoverage(id=self.id, state="failed", reason=reason),
                    token=f"failed:{reason}:{actor_token}",
                    actor_map=snap.actor_map,
                    actor_aliases=snap.actor_aliases,
                )
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="pending", reason="not_cached"),
                token=f"pending:{actor_token}",
                actor_map=snap.actor_map,
                actor_aliases=snap.actor_aliases,
            )

        activity_payload = snap.activity_row.payload if snap.activity_row is not None else None
        merge_oids = _event_merge_oids(activity_payload)

        stack_by_pr: dict[int, NativeStack] = {}
        for stack in snap.stacks:
            for pr_num in stack.pulls:
                stack_by_pr.setdefault(pr_num, stack)

        repo_full_name = (
            f"{self._shared.repository.owner}/{self._shared.repository.repo}".casefold()
        )
        changes: list[UpdateChange] = []
        pull_contexts: list[PullContext] = []
        for row in snap.pull_rows:
            actor = _pr_actor(row, snap.profiles_by_cf)
            subject = Reference(type="pull-request", id=str(row.number))
            href = f"/pull/{row.number}"
            is_fork = (
                row.head_repository is None or row.head_repository.casefold() != repo_full_name
            )
            stack = stack_by_pr.get(row.number)
            stack_num = stack.number if stack is not None else None
            stack_pulls = stack.pulls if stack is not None else ()
            stack_open = stack.open if stack is not None else None
            stack_base = stack.base_ref if stack is not None else None

            try:
                created_at_s = _epoch_of(row.created_at)
            except ValueError:
                created_at_s = None

            merged_at_s: int | None = None
            if row.merged_at is not None:
                try:
                    merged_at_s = _epoch_of(row.merged_at)
                except ValueError:
                    merged_at_s = None

            closed_at_s: int | None = None
            if row.state == "closed" and row.closed_at is not None:
                try:
                    closed_at_s = _epoch_of(row.closed_at)
                except ValueError:
                    closed_at_s = None

            ended_at_s = merged_at_s if merged_at_s is not None else closed_at_s
            if not is_fork and row.head_ref and created_at_s is not None:
                pull_contexts.append(
                    PullContext(
                        number=row.number,
                        title=row.title,
                        head_ref=row.head_ref,
                        created_at=created_at_s,
                        ended_at=ended_at_s,
                        head_oid=row.head_oid,
                    )
                )

            if created_at_s is not None and _in_query_bounds(created_at_s, query):
                changes.append(
                    UpdateChange(
                        source_id=self.id,
                        subject=subject,
                        at=created_at_s,
                        kind="opened",
                        title=row.title,
                        href=href,
                        actor=actor,
                        clumping=False,
                        detail={
                            "number": row.number,
                            "base_ref": row.base_ref,
                            "head_ref": row.head_ref,
                            "draft": row.draft,
                            "comments_count": row.comments_count,
                        },
                        tie_key=f"pr:{row.number}:opened",
                        pull_number=row.number,
                        pull_head_oid=row.head_oid,
                        pull_base_ref=row.base_ref,
                        head_ref=row.head_ref,
                        is_draft=row.draft,
                        is_fork_head=is_fork,
                        pull_created_at=created_at_s,
                        pull_closed_at=ended_at_s,
                        stack_number=stack_num,
                        stack_pulls=stack_pulls,
                        stack_open=stack_open,
                        stack_base_ref=stack_base,
                        comments_count=row.comments_count,
                    )
                )

            if merged_at_s is not None and _in_query_bounds(merged_at_s, query):
                changes.append(
                    UpdateChange(
                        source_id=self.id,
                        subject=subject,
                        at=merged_at_s,
                        kind="merged",
                        title=row.title,
                        href=href,
                        actor=actor,
                        clumping=False,
                        detail={
                            "number": row.number,
                            "base_ref": row.base_ref,
                            "head_ref": row.head_ref,
                            "comments_count": row.comments_count,
                        },
                        tie_key=f"pr:{row.number}:merged",
                        merge_commit_oid=merge_oids.get(row.number),
                        pull_number=row.number,
                        pull_head_oid=row.head_oid,
                        pull_base_ref=row.base_ref,
                        head_ref=row.head_ref,
                        is_fork_head=is_fork,
                        pull_created_at=created_at_s,
                        pull_closed_at=merged_at_s,
                        stack_number=stack_num,
                        stack_pulls=stack_pulls,
                        stack_open=stack_open,
                        stack_base_ref=stack_base,
                        comments_count=row.comments_count,
                    )
                )
            elif (
                row.merged_at is None
                and row.state == "closed"
                and closed_at_s is not None
                and _in_query_bounds(closed_at_s, query)
            ):
                changes.append(
                    UpdateChange(
                        source_id=self.id,
                        subject=subject,
                        at=closed_at_s,
                        kind="closed",
                        title=row.title,
                        href=href,
                        actor=actor,
                        clumping=False,
                        detail={
                            "number": row.number,
                            "base_ref": row.base_ref,
                            "head_ref": row.head_ref,
                            "comments_count": row.comments_count,
                        },
                        tie_key=f"pr:{row.number}:closed",
                        pull_number=row.number,
                        pull_head_oid=row.head_oid,
                        pull_base_ref=row.base_ref,
                        head_ref=row.head_ref,
                        is_fork_head=is_fork,
                        pull_created_at=created_at_s,
                        pull_closed_at=closed_at_s,
                        stack_number=stack_num,
                        stack_pulls=stack_pulls,
                        stack_open=stack_open,
                        stack_base_ref=stack_base,
                        comments_count=row.comments_count,
                    )
                )

        catalog_incomplete = not snap.checkpoint.done["all"]
        covers_since: str | None = None
        if snap.pulls_limited or catalog_incomplete:
            if snap.pull_rows:
                covers_since = min(row.updated_at for row in snap.pull_rows)
            elif catalog_incomplete:
                covers_since = snap.checkpoint.watermark

        pr_state: SourceState = "ready"
        pr_reason: str | None = None
        if snap.catalog_stamp is not None and snap.catalog_stamp.outcome != "succeeded":
            pr_state = "stale"
            pr_reason = snap.catalog_stamp.outcome

        token = _short_token(
            "prs",
            {
                "state": pr_state,
                "reason": pr_reason,
                "done_all": bool(snap.checkpoint.done["all"]),
                "limited": snap.pulls_limited,
                "watermark": snap.checkpoint.watermark,
                "rows": [
                    [
                        row.number,
                        row.state,
                        row.draft,
                        row.title,
                        row.author,
                        row.created_at,
                        row.updated_at,
                        row.merged_at,
                        row.closed_at,
                        row.head_oid,
                        row.base_ref,
                        row.head_ref,
                        row.comments_count,
                    ]
                    for row in snap.pull_rows
                ],
                "stacks": [
                    [stack.number, stack.base_ref, stack.open, list(stack.pulls)]
                    for stack in snap.stacks
                ],
                "merge_oids": sorted(merge_oids.items()),
                "actors": actor_token,
            },
        )
        return UpdateSourceResult(
            coverage=SourceCoverage(
                id=self.id,
                state=pr_state,
                covers_since=covers_since,
                reason=pr_reason,
            ),
            changes=tuple(changes),
            truncated=snap.pulls_limited or catalog_incomplete,
            token=token,
            actor_map=snap.actor_map,
            actor_aliases=snap.actor_aliases,
            pull_contexts=tuple(pull_contexts),
        )


class GithubActivityUpdateSource:
    """``github-activity`` source for ``GET /api/updates`` backed by ``repo_ops``
    (``repo_activity:<reader>``) + ``repo_metadata``."""

    def __init__(self, shared: _SharedUpdatesSnapshot) -> None:
        self._shared = shared

    @property
    def id(self) -> str:
        return "github-activity"

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset(
            {
                "push",
                "force-push",
                "branch-created",
                "branch-deleted",
                "merged",
                "opened",
                "ready-for-review",
                "closed",
                "tag-created",
                "release",
                "issue-opened",
                "issue-closed",
                "issue-comment",
                "comment",
                "approved",
                "changes-requested",
            }
        )

    async def cache_token(self, query: UpdateSourceRequest) -> str | None:
        del query
        return await self._shared.cache_token()

    async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
        snap = await self._shared.read(query)
        repo = self._shared.repository
        stamp = last_refresh(repo.home, repo.source, snap)
        payload = snap.activity_row.payload if snap.activity_row is not None else None
        fresh_s = remaining_freshness(stamp, payload)

        changes: list[UpdateChange] = []
        seen_release_tags: set[str] = set()

        # 1. Releases from repo_metadata (non-draft).
        for rel in snap.releases:
            if rel.is_draft or rel.published_at is None:
                continue
            seen_release_tags.add(rel.tag_name)
            try:
                published_s = _epoch_of(rel.published_at)
            except ValueError:
                continue
            if not _in_query_bounds(published_s, query):
                continue
            clean_url = safe_http_url(rel.url)
            rel_href = clean_url or "/view/"
            changes.append(
                UpdateChange(
                    source_id=self.id,
                    subject=Reference(type="release", id=rel.id),
                    at=published_s,
                    kind="release",
                    title=rel.title,
                    href=rel_href,
                    actor=_sanitize_actor(rel.actor),
                    clumping=False,
                    detail={
                        "release_id": rel.id,
                        "tag_name": rel.tag_name,
                        "is_prerelease": rel.is_prerelease,
                        "has_notes": bool(rel.notes_excerpt or rel.notes_blob_key),
                        **({"url": clean_url} if clean_url is not None else {}),
                    },
                    tie_key=f"release:{rel.id}",
                    tag_name=rel.tag_name,
                    is_draft=rel.is_draft,
                )
            )

        # 2. Activity and event items from cached repo_activity:<reader> in repo_ops.
        if payload is not None:
            for item in payload.activity_items:
                try:
                    at_s = _epoch_of(item.timestamp)
                except ValueError:
                    continue
                if not _in_query_bounds(at_s, query):
                    continue
                ref_id = item.ref if item.ref.startswith("refs/") else f"refs/heads/{item.ref}"
                branch = ref_id.removeprefix("refs/heads/")
                commit_href = f"/commit/{item.after}" if item.after else "/view/"

                if item.activity_type == "push":
                    member = (
                        Reference(type="commit", id=item.after)
                        if item.after is not None
                        else Reference(type="ref", id=f"{ref_id}@{item.id}")
                    )
                    summary = (
                        ObjectHeader(
                            type="commit",
                            id=item.after,
                            href=commit_href,
                            title=f"{branch} ({short_commit(item.after)})",
                            updated_at=item.timestamp,
                            actor=item.actor,
                        )
                        if item.after is not None
                        else None
                    )
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="ref", id=ref_id),
                            at=at_s,
                            kind="push",
                            title=branch,
                            update_title=branch,
                            href=commit_href,
                            update_href=commit_href,
                            actor=item.actor,
                            clumping=True,
                            gap_s=UPDATES_GAP_S,
                            count_key="pushes",
                            member=member,
                            member_summary=summary,
                            detail={
                                "ref": ref_id,
                                "branch": branch,
                                "before": item.before,
                                "after": item.after,
                                "activity_id": item.id,
                            },
                            tie_key=f"activity:{item.id}",
                            head_ref=branch,
                            before_oid=item.before,
                            after_oid=item.after,
                        )
                    )
                elif item.activity_type == "force_push":
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="ref", id=ref_id),
                            at=at_s,
                            kind="force-push",
                            title=branch,
                            href=commit_href,
                            actor=item.actor,
                            clumping=False,
                            detail={
                                "ref": ref_id,
                                "branch": branch,
                                "before": item.before,
                                "after": item.after,
                                "activity_id": item.id,
                            },
                            tie_key=f"activity:{item.id}",
                            head_ref=branch,
                            before_oid=item.before,
                            after_oid=item.after,
                        )
                    )
                elif item.activity_type == "branch_creation":
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="ref", id=ref_id),
                            at=at_s,
                            kind="branch-created",
                            title=branch,
                            href=commit_href,
                            actor=item.actor,
                            clumping=False,
                            detail={
                                "ref": ref_id,
                                "branch": branch,
                                "after": item.after,
                                "activity_id": item.id,
                            },
                            tie_key=f"activity:{item.id}",
                            head_ref=branch,
                            after_oid=item.after,
                        )
                    )
                elif item.activity_type == "branch_deletion":
                    del_href = f"/commit/{item.before}" if item.before else "/view/"
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="ref", id=ref_id),
                            at=at_s,
                            kind="branch-deleted",
                            title=branch,
                            href=del_href,
                            actor=item.actor,
                            clumping=False,
                            detail={
                                "ref": ref_id,
                                "branch": branch,
                                "before": item.before,
                                "activity_id": item.id,
                            },
                            tie_key=f"activity:{item.id}",
                            head_ref=branch,
                            before_oid=item.before,
                        )
                    )
                elif item.activity_type in ("pr_merge", "merge_queue_merge"):
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="ref", id=ref_id),
                            at=at_s,
                            kind="merged",
                            title=branch,
                            href=commit_href,
                            actor=item.actor,
                            clumping=False,
                            detail={
                                "ref": ref_id,
                                "branch": branch,
                                "before": item.before,
                                "after": item.after,
                                "activity_type": item.activity_type,
                                "activity_id": item.id,
                            },
                            tie_key=f"activity:{item.id}",
                            merge_commit_oid=item.after,
                            pull_base_ref=branch,
                            is_activity_merge=True,
                            before_oid=item.before,
                            after_oid=item.after,
                        )
                    )

            for ev in payload.event_items:
                try:
                    at_s = _epoch_of(ev.timestamp)
                except ValueError:
                    continue
                if not _in_query_bounds(at_s, query):
                    continue
                if ev.event_type == "CreateEvent" and ev.ref_type == "tag" and ev.ref:
                    tag_ref = f"refs/tags/{ev.ref}"
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="ref", id=tag_ref),
                            at=at_s,
                            kind="tag-created",
                            title=ev.ref,
                            href=ev.url or "/view/",
                            actor=ev.actor,
                            clumping=False,
                            detail={
                                "ref": tag_ref,
                                "tag_name": ev.ref,
                                "event_id": ev.id,
                            },
                            tie_key=f"event:{ev.id}",
                            tag_name=ev.ref,
                        )
                    )
                elif (
                    ev.event_type == "IssuesEvent"
                    and ev.action in ("opened", "closed", "reopened")
                    and ev.number is not None
                ):
                    issue_kind = "issue-closed" if ev.action == "closed" else "issue-opened"
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="issue", id=str(ev.number)),
                            at=at_s,
                            kind=issue_kind,
                            title=ev.title or f"Issue #{ev.number}",
                            href=f"/issue/{ev.number}",
                            actor=ev.actor,
                            clumping=False,
                            detail={
                                "number": ev.number,
                                "action": ev.action,
                                **(
                                    {"state_reason": ev.state_reason}
                                    if ev.state_reason is not None
                                    else {}
                                ),
                                **({"url": ev.url} if ev.url is not None else {}),
                            },
                            tie_key=f"event:{ev.id}",
                        )
                    )
                elif (
                    ev.event_type == "IssueCommentEvent"
                    and ev.action == "created"
                    and ev.number is not None
                ):
                    comment_ref_id = f"comment/{ev.comment_id or ev.id}"
                    actor_label = (
                        ev.actor.login
                        if (ev.actor is not None and ev.actor.login)
                        else "contributor"
                    )
                    if ev.is_pull_request:
                        subj = Reference(type="pull-request", id=str(ev.number))
                        c_kind = "comment"
                        c_href = f"/pull/{ev.number}"
                        m_href = (
                            f"/pull/{ev.number}#issuecomment-{ev.comment_id}"
                            if ev.comment_id
                            else c_href
                        )
                        c_title = ev.title or f"Pull request #{ev.number}"
                    else:
                        subj = Reference(type="issue", id=str(ev.number))
                        c_kind = "issue-comment"
                        c_href = f"/issue/{ev.number}"
                        m_href = (
                            f"/issue/{ev.number}#issuecomment-{ev.comment_id}"
                            if ev.comment_id
                            else c_href
                        )
                        c_title = ev.title or f"Issue #{ev.number}"
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=subj,
                            at=at_s,
                            kind=c_kind,
                            title=c_title,
                            update_title=c_title,
                            href=c_href,
                            update_href=c_href,
                            actor=ev.actor,
                            clumping=True,
                            gap_s=UPDATES_COMMENT_GAP_S,
                            count_key="comments",
                            member=Reference(type="event", id=comment_ref_id),
                            member_summary=ObjectHeader(
                                type="event",
                                id=comment_ref_id,
                                href=m_href,
                                title=f"Comment by {actor_label}",
                                updated_at=ev.timestamp,
                                actor=ev.actor,
                            ),
                            detail={
                                "number": ev.number,
                                **({"url": ev.url} if ev.url is not None else {}),
                            },
                            tie_key=f"event:{ev.id}",
                        )
                    )
                elif (
                    ev.event_type == "PullRequestReviewCommentEvent"
                    and ev.action == "created"
                    and ev.number is not None
                ):
                    rc_ref_id = f"review-comment/{ev.comment_id or ev.id}"
                    actor_label = (
                        ev.actor.login
                        if (ev.actor is not None and ev.actor.login)
                        else "contributor"
                    )
                    pr_subj = Reference(type="pull-request", id=str(ev.number))
                    pr_href = f"/pull/{ev.number}"
                    m_href = (
                        f"/pull/{ev.number}#discussion_r{ev.comment_id}"
                        if ev.comment_id
                        else (ev.url or pr_href)
                    )
                    pr_title = ev.title or f"Pull request #{ev.number}"
                    summary_title = (
                        f"Review comment by {actor_label} on {ev.path}"
                        if ev.path
                        else f"Review comment by {actor_label}"
                    )
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=pr_subj,
                            at=at_s,
                            kind="comment",
                            title=pr_title,
                            update_title=pr_title,
                            href=pr_href,
                            update_href=pr_href,
                            actor=ev.actor,
                            clumping=True,
                            gap_s=UPDATES_COMMENT_GAP_S,
                            count_key="comments",
                            member=Reference(type="event", id=rc_ref_id),
                            member_summary=ObjectHeader(
                                type="event",
                                id=rc_ref_id,
                                href=m_href,
                                title=summary_title,
                                updated_at=ev.timestamp,
                                actor=ev.actor,
                            ),
                            detail={
                                "number": ev.number,
                                **({"path": ev.path} if ev.path is not None else {}),
                                **({"url": ev.url} if ev.url is not None else {}),
                            },
                            tie_key=f"event:{ev.id}",
                            pull_number=ev.number,
                        )
                    )
                elif (
                    ev.event_type == "PullRequestReviewEvent"
                    and ev.action == "submitted"
                    and ev.number is not None
                    and ev.review_state is not None
                ):
                    pr_subj = Reference(type="pull-request", id=str(ev.number))
                    pr_href = f"/pull/{ev.number}"
                    pr_title = ev.title or f"Pull request #{ev.number}"
                    if ev.review_state in ("approved", "changes_requested"):
                        rev_kind = (
                            "approved" if ev.review_state == "approved" else "changes-requested"
                        )
                        changes.append(
                            UpdateChange(
                                source_id=self.id,
                                subject=pr_subj,
                                at=at_s,
                                kind=rev_kind,
                                title=pr_title,
                                href=pr_href,
                                actor=ev.actor,
                                clumping=False,
                                detail={"number": ev.number, "review_state": ev.review_state},
                                tie_key=f"event:{ev.id}",
                                pull_number=ev.number,
                            )
                        )
                    else:
                        changes.append(
                            UpdateChange(
                                source_id=self.id,
                                subject=pr_subj,
                                at=at_s,
                                kind="comment",
                                title=pr_title,
                                update_title=pr_title,
                                href=pr_href,
                                update_href=pr_href,
                                actor=ev.actor,
                                clumping=True,
                                gap_s=UPDATES_COMMENT_GAP_S,
                                count_key="comments",
                                member=Reference(type="event", id=f"review/{ev.id}"),
                                member_summary=ObjectHeader(
                                    type="event",
                                    id=f"review/{ev.id}",
                                    href=ev.url or pr_href,
                                    title=f"Review comment on #{ev.number}",
                                    updated_at=ev.timestamp,
                                    actor=ev.actor,
                                ),
                                detail={"number": ev.number, "review_state": "commented"},
                                tie_key=f"event:{ev.id}",
                                pull_number=ev.number,
                            )
                        )
                elif (
                    ev.event_type == "PullRequestEvent"
                    and ev.action == "ready_for_review"
                    and ev.number is not None
                ):
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="pull-request", id=str(ev.number)),
                            at=at_s,
                            kind="ready-for-review",
                            title=ev.title or f"Pull request #{ev.number}",
                            href=f"/pull/{ev.number}",
                            actor=ev.actor,
                            clumping=False,
                            detail={
                                "number": ev.number,
                                **({"url": ev.url} if ev.url is not None else {}),
                            },
                            tie_key=f"event:{ev.id}",
                            pull_number=ev.number,
                        )
                    )
                elif (
                    ev.event_type == "PullRequestEvent"
                    and not snap.pulls_available
                    and ev.number is not None
                    and ev.action in ("opened", "merged", "closed", "reopened")
                ):
                    pr_kind = "opened" if ev.action == "reopened" else ev.action
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="pull-request", id=str(ev.number)),
                            at=at_s,
                            kind=pr_kind,
                            title=ev.title or f"Pull request #{ev.number}",
                            href=f"/pull/{ev.number}",
                            actor=ev.actor,
                            clumping=False,
                            detail={
                                "number": ev.number,
                                **({"action": "reopened"} if ev.action == "reopened" else {}),
                            },
                            tie_key=f"event:{ev.id}",
                            merge_commit_oid=ev.merge_commit_sha,
                            pull_number=ev.number,
                        )
                    )
                elif (
                    ev.event_type == "ReleaseEvent"
                    and ev.action == "published"
                    and ev.ref is not None
                    and ev.ref not in seen_release_tags
                ):
                    seen_release_tags.add(ev.ref)
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=Reference(type="release", id=ev.ref),
                            at=at_s,
                            kind="release",
                            title=ev.title or ev.ref,
                            href=ev.url or "/view/",
                            actor=ev.actor,
                            clumping=False,
                            detail={
                                "tag_name": ev.ref,
                                "is_prerelease": ev.is_prerelease,
                                "has_notes": False,
                                **({"url": ev.url} if ev.url is not None else {}),
                            },
                            tie_key=f"event:{ev.id}",
                            tag_name=ev.ref,
                            is_draft=False,
                        )
                    )

        covers_since: str | None = None
        if payload is not None:
            bounds = [
                ts
                for ts in (payload.activity_covers_since, payload.events_covers_since)
                if ts is not None
            ]
            if bounds:
                covers_since = max(bounds)

        state: SourceState
        reason: str | None = None
        supersedes: frozenset[tuple[str, str]] = frozenset()
        hold = verdict_hold(refresh_verdict_from_snapshot(repo, snap))
        if payload is None:
            if stamp is not None and stamp.outcome != "succeeded":
                state = "failed"
                reason = stamp.outcome
            elif hold is not None:
                # An ask would be refused: the work is held, not on its way.
                state = "held"
                reason = hold["reason"]
            else:
                state = "pending"
                reason = "not_cached"
        elif fresh_s > 0 and (stamp is None or stamp.outcome == "succeeded"):
            state = "ready"
            supersedes = frozenset({("refs", "ref-moved")})
        else:
            state = "stale"
            reason = (
                stamp.outcome if (stamp is not None and stamp.outcome != "succeeded") else "stale"
            )

        actor_token = _actor_token(snap)
        activity_rev = snap.activity_row.revision if snap.activity_row is not None else ""
        token = _short_token(
            "gh-activity",
            {
                "state": state,
                "activity_rev": activity_rev,
                "metadata_rev": snap.metadata_revision,
                "actors": actor_token,
            },
        )
        return UpdateSourceResult(
            coverage=SourceCoverage(
                id=self.id,
                state=state,
                covers_since=covers_since,
                reason=reason,
            ),
            changes=tuple(changes),
            truncated=False,
            token=token,
            actor_map=snap.actor_map,
            actor_aliases=snap.actor_aliases,
            supersedes_kinds=supersedes,
            # Stamped provider failures are keyed by repo_ops + unwritten stamps in cache_token(),
            # so opt into memoization explicitly rather than inheriting the failed-state default.
            memoizable=True,
        )


def _issue_actor(
    row: IssueListRow, profiles_by_cf: Mapping[str, ContributorProfile]
) -> Actor | None:
    if not row.author:
        return None
    profile = profiles_by_cf.get(row.author.casefold())
    if profile is not None:
        return Actor(
            name=profile.name or profile.login,
            login=profile.login,
            avatar_url=avatar_url(profile.avatar_url),
            is_bot=profile.is_bot,
            contributor_id=f"gh:{profile.login}",
        )
    clean_avatar = avatar_url(row.author_avatar_url)
    return Actor(
        name=row.author,
        login=row.author,
        avatar_url=clean_avatar,
        is_bot=row.author_is_bot
        or row.author.endswith("[bot]")
        or (clean_avatar is not None and "/in/" in clean_avatar),
        contributor_id=f"gh:{row.author}",
    )


class IssuesUpdateSource:
    """``issues`` source for ``GET /api/updates`` backed by cached WAL ``issues`` + contributors."""

    def __init__(self, shared: _SharedUpdatesSnapshot) -> None:
        self._shared = shared

    @property
    def id(self) -> str:
        return "issues"

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset({"issue-opened", "issue-closed"})

    async def cache_token(self, query: UpdateSourceRequest) -> str | None:
        del query
        return await self._shared.cache_token()

    async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
        snap = await self._shared.read(query)
        actor_token = _actor_token(snap)
        if not snap.has_issues_enabled:
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready", reason="issues_disabled"),
                token=f"disabled:{actor_token}",
                actor_map=snap.actor_map,
                actor_aliases=snap.actor_aliases,
            )
        if snap.issues_degraded:
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="failed", reason="query_interrupted"),
                token=f"failed:query_interrupted:{actor_token}",
                actor_map=snap.actor_map,
                actor_aliases=snap.actor_aliases,
                memoizable=False,
            )
        if not snap.issues_available or snap.issues_checkpoint is None:
            stamp = snap.issue_list_stamp
            if stamp is not None and stamp.outcome != "succeeded":
                # Nothing is saved, and the last refresh failed: not on its way to loading.
                return UpdateSourceResult(
                    coverage=SourceCoverage(id=self.id, state="failed", reason=stamp.outcome),
                    token=f"failed:{stamp.outcome}:{actor_token}",
                    actor_map=snap.actor_map,
                    actor_aliases=snap.actor_aliases,
                )
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="pending", reason="not_cached"),
                token=f"pending:{actor_token}",
                actor_map=snap.actor_map,
                actor_aliases=snap.actor_aliases,
            )

        activity_payload = snap.activity_row.payload if snap.activity_row is not None else None
        issue_closers = _event_issue_closers(activity_payload, snap.profiles_by_cf)
        matched_closers_sig: list[tuple[int, str | None]] = []

        changes: list[UpdateChange] = []
        for row in snap.issue_rows:
            actor = _issue_actor(row, snap.profiles_by_cf)
            subject = Reference(type="issue", id=str(row.number))
            href = f"/issue/{row.number}"

            try:
                created_at_s = _epoch_of(row.created_at)
            except ValueError:
                created_at_s = None
            if created_at_s is not None and _in_query_bounds(created_at_s, query):
                changes.append(
                    UpdateChange(
                        source_id=self.id,
                        subject=subject,
                        at=created_at_s,
                        kind="issue-opened",
                        title=row.title,
                        href=href,
                        actor=actor,
                        clumping=False,
                        detail={"number": row.number, "comments_count": row.comments_count},
                        tie_key=f"issue:{row.number}:opened",
                        comments_count=row.comments_count,
                    )
                )

            if row.state == "closed" and row.closed_at is not None:
                try:
                    closed_at_s = _epoch_of(row.closed_at)
                except ValueError:
                    closed_at_s = None
                if closed_at_s is not None and _in_query_bounds(closed_at_s, query):
                    closer = _match_issue_closer(issue_closers, row.number, closed_at_s)
                    if closer is not None:
                        matched_closers_sig.append((row.number, closer.contributor_id))
                    changes.append(
                        UpdateChange(
                            source_id=self.id,
                            subject=subject,
                            at=closed_at_s,
                            kind="issue-closed",
                            title=row.title,
                            href=href,
                            # Enriched from cached IssuesEvent(action="closed") when within
                            # window; falls back to None for older historical closes.
                            actor=closer,
                            clumping=False,
                            detail={
                                "number": row.number,
                                "comments_count": row.comments_count,
                                **(
                                    {"state_reason": row.state_reason}
                                    if row.state_reason is not None
                                    else {}
                                ),
                            },
                            tie_key=f"issue:{row.number}:closed",
                            comments_count=row.comments_count,
                        )
                    )

        checkpoint = snap.issues_checkpoint
        limited = snap.issues_limited or checkpoint.backfill_capped or not checkpoint.done["all"]
        covers_since: str | None = None
        if limited and snap.issue_rows:
            covers_since = min(row.updated_at for row in snap.issue_rows)
        token = _short_token(
            "issues",
            {
                "epoch": checkpoint.epoch,
                "rev": checkpoint.revision,
                "count": len(changes),
                "closers": sorted(matched_closers_sig),
                "actors": actor_token,
            },
        )
        return UpdateSourceResult(
            coverage=SourceCoverage(
                id=self.id,
                state="ready",
                covers_since=covers_since,
                reason="partial" if limited else None,
            ),
            changes=tuple(changes),
            truncated=snap.issues_limited,
            token=token,
            actor_map=snap.actor_map,
            actor_aliases=snap.actor_aliases,
            supersedes_kinds=frozenset(
                {("github-activity", "issue-opened"), ("github-activity", "issue-closed")}
            ),
        )


async def github_update_sources(app: Any) -> tuple[UpdateSource, ...]:
    """Return ``(PullRequestsUpdateSource, IssuesUpdateSource, GithubActivityUpdateSource)``."""
    await ensure_resolved(app)
    repository = pull_list_route.served_repository(app)
    if repository is None:
        return ()
    shared = _SharedUpdatesSnapshot(repository)
    return (
        PullRequestsUpdateSource(shared),
        IssuesUpdateSource(shared),
        GithubActivityUpdateSource(shared),
    )


__all__ = [
    "ACTIVITY_PULLS_SCAN_CAP",
    "ACTIVITY_READ_OPCODES",
    "ACTIVITY_ROUTE",
    "REPO_ACTIVITY_FRESH_FOR_S",
    "REPO_ACTIVITY_MAX_EVENTS",
    "REPO_ACTIVITY_MAX_PAYLOAD_BYTES",
    "REPO_ACTIVITY_SCHEMA_VERSION",
    "ActivityEnvelope",
    "ActivityItem",
    "ActivityQuery",
    "ActivityRefreshRequest",
    "ActivityRequestError",
    "ActivitySnapshot",
    "ActivityType",
    "ActivityView",
    "CachedActivityAnswer",
    "EventItem",
    "GithubActivityUpdateSource",
    "IssuesUpdateSource",
    "NormalizedEventType",
    "PullRequestsUpdateSource",
    "RepoActivityPayload",
    "RepoActivityRecord",
    "SafeHttpUrl",
    "activity_envelope",
    "activity_job_key",
    "activity_refresh_request",
    "activity_view",
    "build_activity_envelope",
    "cached_activity_response",
    "compute_activity_revision",
    "effective_freshness_s",
    "envelope_etag",
    "envelope_hold",
    "forget",
    "github_update_sources",
    "last_refresh",
    "merge_activity_items",
    "merge_event_items",
    "parse_activity_items",
    "parse_activity_query",
    "parse_event_items",
    "parse_release_markdown_query",
    "publish_repo_activity",
    "read_activity_snapshot",
    "read_repo_activity",
    "refresh_repo_activity",
    "refresh_wanted",
    "refresh_verdict_from_snapshot",
    "refresh_wanted_from_snapshot",
    "remaining_freshness",
    "render_release_markdown",
    "start_refresh",
]
