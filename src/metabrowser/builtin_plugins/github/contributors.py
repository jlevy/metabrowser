"""Cached GitHub contributor identity unification, user profiles, and SQLite PR stats.

Two 1-point batched GraphQL queries (``ContributorCommitProfiles`` and
``ContributorUserProfiles``, sharing ``fragment ContributorUserFields on User``) resolve
up to :data:`~metabrowser.settings.CONTRIBUTOR_PROFILE_BATCH_SIZE` commit OIDs or logins
per query into ``commit_attributions`` and ``contributor_profiles`` inside the unified
per-source WAL database, the catalog of this build's provider store
(:func:`~metabrowser.cache.paths.source_pulls_catalog`).
``ContributorUserProfiles`` uses ``repositoryOwner(login:)`` rather than top-level
``user(login:)`` so deleted, renamed, or bot handles return ``null`` without raising a
batch-aborting GraphQL ``NOT_FOUND`` error.

``commit_attributions`` stores only a SHA-256 hash of normalized commit author email
(``email_hash``) — never raw personal emails — and emits both ``attributions_by_oid`` and
``attributions_by_git_id`` (``git:<12-hex-digest>``, matching
:func:`~metabrowser.git.pulse.contributor_id_for`) so identity unification survives newer
commits without spending additional GraphQL points.

``GET /api/plugin/github/contributors`` reads strictly from disk/memory in one read-only
SQLite snapshot with zero filesystem side effects, never calls ``gh``, and joins
``pulls`` directly — via ``pulls_author_number`` for targeted ``?login=`` queries and via
a bounded primary-key-descending scan (``ORDER BY number DESC LIMIT ?``,
``read_opcodes = 2_000_000``) for unscoped queries — when the catalog checkpoint belongs
to the same ``(source, reader)``.
``POST /api/plugin/github/contributors-refresh`` starts or joins single-flight refresh
jobs behind :class:`~metabrowser.mirror_refresh.RefreshCoordinator`, :mod:`.gh_budget`,
and :mod:`.gh_lanes`, using dedicated per-login coordinator keys (capped at
:data:`MAX_CONTRIBUTOR_LOGIN_JOBS`) for targeted single-profile clicks, which the request
states as ``selected``, so user clicks never starve behind background batches.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import json
import logging
import re
import sqlite3
import weakref
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Final, Literal, TypedDict
from weakref import WeakKeyDictionary

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, ValidationError

from metabrowser.builtin_plugins.github import gh_budget, pull_list, pull_list_route
from metabrowser.builtin_plugins.github.avatars import AvatarUrl, AvatarUrl80, avatar_url
from metabrowser.builtin_plugins.github.catalog_wait import decide_again
from metabrowser.builtin_plugins.github.checkout import claim_source
from metabrowser.builtin_plugins.github.gh import (
    gh_graphql,
    invalidate_account_cache,
    reuse_verified_account,
)
from metabrowser.builtin_plugins.github.gh_lists import (
    PullDataError,
    UnreadableItemError,
    as_dict,
    asked_repository,
    login_of,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.gh_lists import active_account as active_account
from metabrowser.builtin_plugins.github.issue_catalog import (
    ISSUE_CHECKPOINT_OP_KEY,
    IssueCatalogState,
)
from metabrowser.builtin_plugins.github.issue_list import IssueListRow
from metabrowser.builtin_plugins.github.pull_catalog import (
    CatalogState,
    NewerCatalogError,
    UnknownCatalogError,
    catalog_read_snapshot,
    catalog_refusal,
    catalog_write_tx,
    read_catalog,
    select_repo_op,
    upsert_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository, PullListRow
from metabrowser.builtin_plugins.github.pull_readiness import readiness
from metabrowser.builtin_plugins.github.pull_record import (
    Login,
    PullRefreshStamp,
    cut_escaped,
    note_refresh_outcome,
)
from metabrowser.builtin_plugins.github.pull_status import PullStatus, describes
from metabrowser.builtin_plugins.github.pull_status_scan import STATUSES_SCAN_OP_KEY, ScanStamp
from metabrowser.builtin_plugins.github.pull_statuses_route import unscanned
from metabrowser.builtin_plugins.github.repo_metadata import safe_http_url
from metabrowser.builtin_plugins.github.repository_snapshot import (
    FAILURES,
    RefreshHold,
    RefreshVerdict,
    Unwritten,
    check_hold,
    failure_stamp,
    rate_hold,
    record_failure,
    snapshot_verdict,
    source_matches,
    verdict_hold,
)
from metabrowser.cache.locks import run_lock_section
from metabrowser.config_file import (
    EMPTY_CONTRIBUTOR_ALIASES,
    ConfigSettingError,
    ConfigStorageError,
    ResolvedContributorAliases,
    configured_contributor_aliases,
)
from metabrowser.git.wire import is_full_revision
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import (
    FRESHNESS_WINDOW_S,
    RefreshCoordinator,
    refresh_coordinator,
)
from metabrowser.objects.common import (
    UtcTimestamp,
    derive_pull_request_state,
    format_utc_timestamp,
)
from metabrowser.settings import CONTRIBUTOR_PROFILE_BATCH_SIZE, CONTRIBUTOR_PROFILES_TTL_S

log = logging.getLogger(__name__)

CONTRIBUTORS_ROUTE: Final = "/api/plugin/github/contributors"
# 20 SHA-256 commit OIDs + 20 logins + flags reach ~2.5 KiB JSON, exceeding the default
# 1024-byte ``MAX_REFRESH_REQUEST_BYTES`` cap in ``sidekick.py``.
MAX_CONTRIBUTORS_REFRESH_REQUEST_BYTES: Final = 4096
# Concurrent targeted single-login contributor jobs per ``(coordinator, source)``, matching
# :data:`~metabrowser.mirror_refresh.MAX_PULL_JOBS`. Past this bound a new targeted login
# click is refused ``too_many`` (429) so request-supplied logins cannot spawn unbounded
# concurrent ``readers_own`` tasks while already-running logins still join cleanly.
MAX_CONTRIBUTOR_LOGIN_JOBS: Final = 8
# How long GitHub's answer that it has no such commit is kept before the commit is asked
# for again (an ``absent`` row of ``commit_attributions``). A sample commit GitHub lacks is
# one not pushed yet, and without the answer every view of a page asked for it again:
# opening Overview and then Contributors on a six-author fixture sent four queries that
# named one unpushed commit, a GraphQL point and a job each, and the tab's other authors
# waited behind them (real server, fake ``gh``, 2026-12-25). The answer changes when the
# commit is pushed, the event ``FRESHNESS_WINDOW_S`` is sized for, so that window bounds
# it: inside one the views of a page share one answer, and a reader who pushes and looks
# again a minute later is asked for afresh. The hour a profile tombstone lasts
# (``CONTRIBUTOR_PROFILES_TTL_S``) would leave a pushed author unnamed that long.
ABSENT_COMMIT_FRESH_FOR_S: Final = FRESHNESS_WINDOW_S
# Bounded repository-wide scan over ``pulls`` matching ``pull_catalog._HEADS_SCAN_ROWS`` and
# ``_HEADS_READ_OPCODES`` (measured 2026-12-21 on a 250,000-PR SQLite catalog: scanning the
# newest 50,000 rows via ``ORDER BY number DESC LIMIT ?`` takes ~433k opcodes and ~29 ms,
# ``O(_CONTRIBUTOR_PULLS_SCAN_ROWS)`` independent of total catalog size).
_CONTRIBUTOR_PULLS_SCAN_ROWS: Final = 50_000
_CONTRIBUTOR_READ_OPCODES: Final = 2_000_000
_RECENT_PULLS_DEFAULT_LIMIT: Final = 10
_RECENT_PULLS_MAX_LIMIT: Final = 50
# Bound on one serialized ``ContributorProfile`` payload in ``contributor_profiles``.
_MAX_PROFILE_PAYLOAD_BYTES: Final = 16 * 1024
# Text field bounds (JSON-escaped UTF-8 bytes) for cached contributor profiles.
_MAX_BIO_BYTES: Final = 2048
_MAX_SHORT_TEXT_BYTES: Final = 256
# ``repo_ops`` key prefix for contributor refresh outcome/backoff stamps (decoupled from
# ``checkpoint.revision``). Per-reader rows use ``contributors_refresh:<reader>``;
# pre-account failures use bare ``contributors_refresh``.
_CONTRIBUTORS_OP_PREFIX: Final = "contributors_refresh"

_STRICT_LOGIN_RE: Final = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}\Z")
_INT_PARAM_RE: Final = re.compile(r"\A-?[0-9]{1,9}\Z")
_SHA256_HEX_RE: Final = re.compile(r"\A[0-9a-f]{64}\Z")
_REFRESH_BODY_KEYS: Final = frozenset({"sample_oids", "logins", "retry", "speculative", "selected"})
_QUERY_KEYS: Final = frozenset({"login", "recent_limit"})
_SELECTED_SHAPE: Final = (
    '"selected" asks for one contributor: exactly one login, no "sample_oids", '
    'and not "speculative"'
)

_CONTRIBUTOR_USER_FRAGMENT: Final = """\
fragment ContributorUserFields on User {
  id
  login
  name
  avatarUrl(size: 80)
  bio
  company
  location
  websiteUrl
  url
  followers { totalCount }
  repositories(privacy: PUBLIC) { totalCount }
  createdAt
}
"""


class ContributorsRequestError(ValueError):
    """Raised when query parameters or a POST refresh body fail strict validation."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


type SafeHttpUrl = Annotated[str | None, BeforeValidator(safe_http_url)]


class ContributorProfile(_Model):
    """Normalized GitHub user profile persisted in ``contributor_profiles.payload_json``."""

    schema_version: Literal[1] = 1
    login: Login
    name: str | None = None
    avatar_url: AvatarUrl = None
    avatar_url_large: AvatarUrl80 = None
    is_bot: StrictBool = False
    bio: str | None = None
    company: str | None = None
    location: str | None = None
    website_url: SafeHttpUrl = None
    html_url: SafeHttpUrl = None
    followers: int | None = Field(default=None, ge=0)
    public_repos: int | None = Field(default=None, ge=0)
    created_at: UtcTimestamp | None = None


class _ContributorsRefreshOp(_Model):
    """One refresh outcome record stored in ``repo_ops`` under ``contributors_refresh*``."""

    schema_version: Literal[1] = 1
    source: str
    stamp: PullRefreshStamp
    observed_at: str
    seq: int = Field(default=0, ge=0)


@dataclass(frozen=True, slots=True)
class CommitAttributionWrite:
    """What GitHub answered for one commit, ready to upsert.

    ``resolved`` names the author's account and ``unlinked`` says GitHub knows the commit
    and links its author to none. ``absent`` says GitHub has no such commit, which says
    nothing of its author: it carries no login and no email hash, is kept for
    :data:`ABSENT_COMMIT_FRESH_FOR_S`, and never reaches the envelope.
    """

    oid: str
    login: str | None
    email_hash: str
    status: Literal["resolved", "unlinked", "absent"]
    resolved_at: str


@dataclass(frozen=True, slots=True)
class ContributorsQuery:
    """Validated query parameters for ``GET /api/plugin/github/contributors``."""

    login: str | None = None
    recent_limit: int = _RECENT_PULLS_DEFAULT_LIMIT


@dataclass(frozen=True, slots=True)
class ContributorsRefreshRequest:
    """Validated JSON body for ``POST /api/plugin/github/contributors-refresh``.

    ``selected`` says a reader chose this one contributor, as by opening their profile.
    It is stated, never read off the shape of a request: a view's automatic batch can
    hold one login and no commit, and that ask has to wait for the holds a reader's
    choice passes. Only a request for exactly one login and nothing else can carry it.
    """

    sample_oids: tuple[str, ...] = ()
    logins: tuple[str, ...] = ()
    retry: bool = False
    speculative: bool = False
    selected: bool = False

    def __post_init__(self) -> None:
        if self.selected and (self.speculative or self.sample_oids or len(self.logins) != 1):
            raise ValueError(_SELECTED_SHAPE)

    @property
    def is_targeted_login(self) -> bool:
        """Whether this request is a reader's choice of a single contributor."""
        return self.selected

    @property
    def bypasses_floor(self) -> bool:
        """Whether this request runs as a reader's own action (bypasses floor & ceiling)."""
        return self.retry or self.is_targeted_login


@dataclass(frozen=True, slots=True)
class ContributorsSnapshot:
    """Consistent read-only snapshot of contributor tables, ``pulls``/``issues`` stats, and stamps."""

    active_reader: str | None
    durable_reader: str | None
    durable_stamp: PullRefreshStamp | None
    attributions_by_oid: dict[str, str | None]
    attributions_by_git_id: dict[str, str]
    profiles: dict[str, tuple[ContributorProfile, str]]
    pulls_by_login: dict[str, dict[str, int | None]]
    pulls_limited: bool
    recent_pulls: list[dict[str, Any]]
    issues_by_login: dict[str, dict[str, int]]
    issues_limited: bool
    recent_issues: list[dict[str, Any]]
    alias_digest: str = ""


@dataclass(frozen=True, slots=True)
class ContributorsView:
    repository: ListedRepository | None
    coordinator: RefreshCoordinator | None
    refreshing: bool


class ContributorsEnvelope(TypedDict):
    state: Literal["current", "stale", "absent", "not_github"]
    reason: str | None
    freshness: Literal["current", "stale", "absent"]
    source: str | None
    reader: str | None
    revision: str | None
    refreshing: bool
    hold: RefreshHold | None
    last_refresh: dict[str, Any] | None
    attributions_by_oid: dict[str, str | None]
    attributions_by_git_id: dict[str, str]
    profiles: dict[str, dict[str, Any]]
    pulls_by_login: dict[str, dict[str, int | None]]
    pulls_limited: bool
    recent_pulls: list[dict[str, Any]]
    issues_by_login: dict[str, dict[str, int]]
    issues_limited: bool
    recent_issues: list[dict[str, Any]]


# A refused cache write still backs off in this process (:class:`.Unwritten`).
_UNWRITTEN: Final = Unwritten()
# What a page's own visit asks, the ask a ``GET`` envelope's ``hold`` answers for.
_AUTOMATIC_ASK: Final = ContributorsRefreshRequest()
# Tracks live per-login coordinator keys and their owning tasks per coordinator/source
# so ``GET /api/plugin/github/contributors`` reports ``refreshing: true`` accurately and
# an older task's done callback never removes a newer task's entry.
_ACTIVE_LOGIN_KEYS: Final[
    WeakKeyDictionary[RefreshCoordinator, dict[str, dict[str, asyncio.Task[None]]]]
] = WeakKeyDictionary()


def _clear_caches_for_source(home: str, _slug: str) -> None:
    _UNWRITTEN.clear_home(home)


def forget() -> None:
    """Forget every unwritten outcome and tracked login key remembered by this process; for tests."""
    _UNWRITTEN.clear()
    _ACTIVE_LOGIN_KEYS.clear()


def contributors_job_key(source: str) -> str:
    """Coordinator key for a repository's batch contributor refresh job."""
    return f"{source}:contributors"


def contributors_login_job_key(source: str, login: str) -> str:
    """Coordinator key for an explicit single-profile contributor refresh job."""
    return f"{source}:contributors:login:{login.casefold()}"


def _op_key(reader: str | None) -> str:
    return f"{_CONTRIBUTORS_OP_PREFIX}:{reader}" if reader else _CONTRIBUTORS_OP_PREFIX


def hash_email(email: object) -> str:
    """Return the SHA-256 hex digest of a normalized email, or ``""`` when absent."""
    if not isinstance(email, str):
        return ""
    cleaned = email.strip().lower()
    if not cleaned:
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def git_id_from_email_hash(email_hash: str) -> str | None:
    """Derive ``git:<12-hex>`` matching :func:`~metabrowser.git.pulse.contributor_id_for`."""
    if not _SHA256_HEX_RE.fullmatch(email_hash):
        return None
    digest = email_hash
    return f"git:{digest[:12]}"


def _active_aliases(
    repository: ListedRepository | None,
    *,
    aliases: ResolvedContributorAliases | None = None,
) -> ResolvedContributorAliases:
    """Read hashed ``contributor_aliases`` for *repository* without leaking raw emails."""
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


def _matching_commit_attribution_email_hashes(
    repository: ListedRepository,
    email_hashes: Sequence[str],
) -> frozenset[str]:
    """Return the subset of *email_hashes* present in *repository*'s ``commit_attributions``."""
    unique = tuple(sorted({h for h in email_hashes if h}))
    if not unique:
        return frozenset()

    def query(db: sqlite3.Connection, version: int, _state: object) -> frozenset[str]:
        if version < 8:
            return frozenset()
        placeholders = ",".join("?" for _ in unique)
        rows = db.execute(
            "SELECT DISTINCT email_hash FROM commit_attributions "
            f"WHERE source = ? AND email_hash IN ({placeholders})",
            (repository.source, *unique),
        ).fetchall()
        return frozenset(str(row[0]) for row in rows if isinstance(row[0], str) and row[0])

    return catalog_read_snapshot(
        repository.home,
        repository.slug,
        query,
        default=frozenset(),
    )


def _effective_batch_logins(
    repository: ListedRepository,
    ask: ContributorsRefreshRequest,
    *,
    aliases: ResolvedContributorAliases | None = None,
    matched_email_hashes: Collection[str] | None = None,
) -> tuple[str, ...]:
    """Merge scoped alias logins into batch refreshes (never altering targeted clicks).

    Includes every repo-scoped alias for *repository* plus only those global aliases
    whose ``email_hash`` matches a commit attribution observed in *repository*, so
    unrelated global aliases never trigger GitHub profile fetches on other repositories.
    """
    if ask.is_targeted_login:
        return ask.logins
    effective_aliases = _active_aliases(repository, aliases=aliases)
    if not effective_aliases.by_email_hash:
        return ask.logins
    repo_hashes = effective_aliases.repo_email_hashes
    global_only_hashes = tuple(h for h in effective_aliases.by_email_hash if h not in repo_hashes)
    if global_only_hashes:
        observed_hashes = _matching_commit_attribution_email_hashes(repository, global_only_hashes)
        if matched_email_hashes:
            observed_hashes = observed_hashes | frozenset(matched_email_hashes)
    else:
        observed_hashes = frozenset()
    scoped_logins = [
        candidate
        for email_hash, candidate in effective_aliases.by_email_hash.items()
        if email_hash in repo_hashes or email_hash in observed_hashes
    ]
    combined: list[str] = list(ask.logins)
    seen: set[str] = {candidate.casefold() for candidate in combined}
    for candidate in sorted(scoped_logins, key=str.casefold):
        cf = candidate.casefold()
        if cf not in seen and _STRICT_LOGIN_RE.fullmatch(candidate):
            seen.add(cf)
            combined.append(candidate)
    return tuple(combined)


# ── Query & body validation ───────────────────────────────────────────────────


def parse_contributors_query(params: Any) -> ContributorsQuery:
    """Validate ``GET /api/plugin/github/contributors`` query parameters strictly."""
    keys = set(params.keys())
    unknown = sorted(keys - _QUERY_KEYS)
    if unknown:
        raise ContributorsRequestError(
            f'unknown query parameter "{unknown[0]}"; only "login" and "recent_limit" are accepted'
        )
    if hasattr(params, "getlist"):
        for name in _QUERY_KEYS:
            if len(params.getlist(name)) > 1:
                raise ContributorsRequestError(f'"{name}" may be named only once')
    raw_login = params.get("login")
    login: str | None = None
    if raw_login is not None:
        if not isinstance(raw_login, str) or not _STRICT_LOGIN_RE.fullmatch(raw_login):
            raise ContributorsRequestError('"login" must be a valid GitHub login')
        login = raw_login
    raw_limit = params.get("recent_limit")
    recent_limit = _RECENT_PULLS_DEFAULT_LIMIT
    if raw_limit is not None:
        if not isinstance(raw_limit, str) or not _INT_PARAM_RE.fullmatch(raw_limit):
            raise ContributorsRequestError('"recent_limit" must be an integer')
        recent_limit = max(1, min(_RECENT_PULLS_MAX_LIMIT, int(raw_limit)))
    return ContributorsQuery(login=login, recent_limit=recent_limit)


def contributors_refresh_request(body: Mapping[str, object]) -> ContributorsRefreshRequest:
    """Validate ``POST /api/plugin/github/contributors-refresh`` JSON request body."""
    unknown = sorted(set(body) - _REFRESH_BODY_KEYS)
    if unknown:
        raise ContributorsRequestError(
            'a contributors refresh accepts only "sample_oids", "logins", "retry", '
            '"speculative", and "selected"'
        )
    retry = body.get("retry", False)
    if type(retry) is not bool:
        raise ContributorsRequestError('"retry" must be a boolean')
    speculative = body.get("speculative", False)
    if type(speculative) is not bool:
        raise ContributorsRequestError('"speculative" must be a boolean')
    selected = body.get("selected", False)
    if type(selected) is not bool:
        raise ContributorsRequestError('"selected" must be a boolean')

    raw_oids = body.get("sample_oids", [])
    if not isinstance(raw_oids, list):
        raise ContributorsRequestError('"sample_oids" must be a list of full commit IDs')
    oids: list[str] = []
    seen_oids: set[str] = set()
    for item in raw_oids:
        if not isinstance(item, str) or not is_full_revision(item):
            raise ContributorsRequestError('"sample_oids" entries must be full commit IDs')
        if item not in seen_oids:
            seen_oids.add(item)
            oids.append(item)
    capped_oids = tuple(oids[:CONTRIBUTOR_PROFILE_BATCH_SIZE])

    raw_logins = body.get("logins", [])
    if not isinstance(raw_logins, list):
        raise ContributorsRequestError('"logins" must be a list of GitHub logins')
    logins: list[str] = []
    seen_logins: set[str] = set()
    for item in raw_logins:
        if not isinstance(item, str) or not _STRICT_LOGIN_RE.fullmatch(item):
            raise ContributorsRequestError('"logins" entries must be valid GitHub logins')
        cf = item.casefold()
        if cf not in seen_logins:
            seen_logins.add(cf)
            logins.append(item)
    capped_logins = tuple(logins[:CONTRIBUTOR_PROFILE_BATCH_SIZE])

    if selected and (speculative or capped_oids or len(capped_logins) != 1):
        raise ContributorsRequestError(_SELECTED_SHAPE)
    return ContributorsRefreshRequest(
        sample_oids=capped_oids,
        logins=capped_logins,
        retry=retry,
        speculative=speculative,
        selected=selected,
    )


# ── GraphQL query builders & parsers ──────────────────────────────────────────


@functools.lru_cache(maxsize=32)
def build_commit_profiles_query(count: int) -> str:
    """Build a 1-point batched ``ContributorCommitProfiles`` query for *count* OIDs."""
    if not 1 <= count <= CONTRIBUTOR_PROFILE_BATCH_SIZE:
        raise ValueError(f"commit batch size must be 1..{CONTRIBUTOR_PROFILE_BATCH_SIZE}")
    var_defs = ", ".join(f"$o{i}: GitObjectID!" for i in range(count))
    aliases = "\n".join(
        f"    c{i}: object(oid: $o{i}) {{ ... on Commit {{ oid author {{ email user {{ ...ContributorUserFields }} }} }} }}"
        for i in range(count)
    )
    return (
        f"query ContributorCommitProfiles($owner: String!, $name: String!, {var_defs}) {{\n"
        "  rateLimit { cost }\n"
        "  viewer { login }\n"
        "  repository(owner: $owner, name: $name) {\n"
        "    id\n"
        "    nameWithOwner\n"
        f"{aliases}\n"
        "  }\n"
        "}\n"
        f"{_CONTRIBUTOR_USER_FRAGMENT}"
    )


@functools.lru_cache(maxsize=32)
def build_user_profiles_query(count: int) -> str:
    """Build a 1-point batched ``ContributorUserProfiles`` query via ``repositoryOwner``."""
    if not 1 <= count <= CONTRIBUTOR_PROFILE_BATCH_SIZE:
        raise ValueError(f"user batch size must be 1..{CONTRIBUTOR_PROFILE_BATCH_SIZE}")
    var_defs = ", ".join(f"$l{i}: String!" for i in range(count))
    aliases = "\n".join(
        f"  u{i}: repositoryOwner(login: $l{i}) {{ __typename ... on User {{ ...ContributorUserFields }} }}"
        for i in range(count)
    )
    return (
        f"query ContributorUserProfiles($owner: String!, $name: String!, {var_defs}) {{\n"
        "  rateLimit { cost }\n"
        "  viewer { login }\n"
        "  repository(owner: $owner, name: $name) { id nameWithOwner }\n"
        f"{aliases}\n"
        "}\n"
        f"{_CONTRIBUTOR_USER_FRAGMENT}"
    )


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


def _optional_text(value: object, max_bytes: int) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return cut_escaped(stripped, max_bytes)[0]


def _optional_total_count(value: object) -> int | None:
    if not isinstance(value, Mapping):
        return None
    count = value.get("totalCount")
    return count if type(count) is int and count >= 0 else None


def compute_profile_revision(profile: ContributorProfile) -> str:
    """Deterministic SHA-256 hex digest of one normalized profile (excluding fetch times)."""
    encoded = json.dumps(
        profile.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def parse_user_profile(raw: object) -> ContributorProfile | None:
    """Normalize and bound one ``ContributorUserFields`` GraphQL object."""
    if not isinstance(raw, Mapping):
        return None
    login = login_of(raw)
    if login is None:
        return None
    raw_avatar = raw.get("avatarUrl")
    avatar_40 = avatar_url(raw_avatar, size=40)
    avatar_80 = avatar_url(raw_avatar, size=80)
    is_bot = login.endswith("[bot]") or (avatar_40 is not None and "/in/" in avatar_40)
    return ContributorProfile(
        login=login,
        name=_optional_text(raw.get("name"), _MAX_SHORT_TEXT_BYTES),
        avatar_url=avatar_40,
        avatar_url_large=avatar_80,
        is_bot=is_bot,
        bio=_optional_text(raw.get("bio"), _MAX_BIO_BYTES),
        company=_optional_text(raw.get("company"), _MAX_SHORT_TEXT_BYTES),
        location=_optional_text(raw.get("location"), _MAX_SHORT_TEXT_BYTES),
        website_url=safe_http_url(raw.get("websiteUrl")),
        html_url=safe_http_url(raw.get("url")),
        followers=_optional_total_count(raw.get("followers")),
        public_repos=_optional_total_count(raw.get("repositories")),
        created_at=_normalize_timestamp(raw.get("createdAt")),
    )


def _verify_viewer_and_repository(
    data: Mapping[str, Any], *, expected_login: str, repository_id: str | None
) -> dict[str, Any]:
    viewer = login_of(data.get("viewer"))
    if viewer is None:
        raise UnreadableItemError
    if viewer != expected_login:
        invalidate_account_cache()
        raise PullDataError(
            "account_changed",
            "GitHub account changed while reading contributor profiles",
        )
    raw_repo = data.get("repository")
    if raw_repo is None:
        raise PullDataError("not_found_or_private", "GitHub has no readable repository here")
    repo = as_dict(raw_repo)
    if not asked_repository(repo, repository_id):
        raise UnreadableItemError
    return repo


def parse_commit_profiles(
    data: Mapping[str, Any],
    *,
    requested_oids: Sequence[str],
    expected_login: str,
    fetched_at: str,
    repository_id: str | None = None,
) -> tuple[list[CommitAttributionWrite], dict[str, tuple[ContributorProfile, str, str]]]:
    """Validate and project a ``ContributorCommitProfiles`` GraphQL ``data`` payload."""
    repo = _verify_viewer_and_repository(
        data, expected_login=expected_login, repository_id=repository_id
    )
    attributions: list[CommitAttributionWrite] = []
    profiles_by_cf: dict[str, tuple[ContributorProfile, str, str]] = {}
    for idx, oid in enumerate(requested_oids):
        alias = f"c{idx}"
        if alias not in repo:
            # GitHub did not answer for this commit, so nothing is learned of it.
            continue
        raw_commit = repo[alias]
        if raw_commit is None:
            # GitHub has no such commit, as one not pushed yet: remembered as absent, never
            # as unlinked, so it is not asked for again until the answer can have changed.
            attributions.append(
                CommitAttributionWrite(
                    oid=oid,
                    login=None,
                    email_hash="",
                    status="absent",
                    resolved_at=fetched_at,
                )
            )
            continue
        if not isinstance(raw_commit, Mapping):
            continue
        returned_oid = raw_commit.get("oid")
        if not isinstance(returned_oid, str) or returned_oid.lower() != oid:
            continue
        raw_author = raw_commit.get("author")
        raw_email = raw_author.get("email") if isinstance(raw_author, Mapping) else None
        email_hash = hash_email(raw_email)
        raw_user = raw_author.get("user") if isinstance(raw_author, Mapping) else None
        if raw_user is None:
            attributions.append(
                CommitAttributionWrite(
                    oid=oid,
                    login=None,
                    email_hash=email_hash,
                    status="unlinked",
                    resolved_at=fetched_at,
                )
            )
            continue
        profile = parse_user_profile(raw_user)
        if profile is None:
            continue
        attributions.append(
            CommitAttributionWrite(
                oid=oid,
                login=profile.login,
                email_hash=email_hash,
                status="resolved",
                resolved_at=fetched_at,
            )
        )
        profiles_by_cf[profile.login.casefold()] = (
            profile,
            compute_profile_revision(profile),
            fetched_at,
        )
    return attributions, profiles_by_cf


def parse_user_profiles(
    data: Mapping[str, Any],
    *,
    requested_logins: Sequence[str],
    expected_login: str,
    fetched_at: str,
    repository_id: str | None = None,
) -> tuple[dict[str, tuple[ContributorProfile, str, str]], dict[str, tuple[str, str]]]:
    """Validate and project a ``ContributorUserProfiles`` GraphQL ``data`` payload.

    Returns ``(profiles_by_cf, absent_by_cf)`` where *absent_by_cf* holds requested logins
    that GitHub resolved to ``null`` or a non-``User`` ``repositoryOwner`` (deleted accounts,
    bots, organizations, or renamed handles) so callers can persist TTL'd negative-cache
    tombstones (``payload_json = ""``) and avoid burning GraphQL points on repeat visits.
    """
    _verify_viewer_and_repository(data, expected_login=expected_login, repository_id=repository_id)
    profiles_by_cf: dict[str, tuple[ContributorProfile, str, str]] = {}
    absent_by_cf: dict[str, tuple[str, str]] = {}
    for idx, req_login in enumerate(requested_logins):
        alias = f"u{idx}"
        if alias not in data:
            continue
        raw_owner = data.get(alias)
        if raw_owner is None:
            # Deleted, renamed, bot, or unknown handle: negative-cache with TTL.
            absent_by_cf[req_login.casefold()] = (req_login, fetched_at)
            continue
        if not isinstance(raw_owner, Mapping):
            continue
        typename = raw_owner.get("__typename")
        if typename is not None and typename != "User":
            absent_by_cf[req_login.casefold()] = (req_login, fetched_at)
            continue
        profile = parse_user_profile(raw_owner)
        if profile is None:
            continue
        profile_cf = profile.login.casefold()
        profiles_by_cf[profile_cf] = (
            profile,
            compute_profile_revision(profile),
            fetched_at,
        )
        if profile_cf != req_login.casefold():
            absent_by_cf[req_login.casefold()] = (req_login, fetched_at)
    return profiles_by_cf, absent_by_cf


# ── SQLite WAL storage and read-only snapshot projection ──────────────────────


def _is_strictly_newer_timestamp(existing_at: str, incoming_at: str) -> bool:
    try:
        return pull_list.parse_stamp(existing_at) > pull_list.parse_stamp(incoming_at)
    except ValueError:
        return existing_at > incoming_at


def _is_profile_stale(fetched_at: str, *, now: datetime) -> bool:
    try:
        age = (now - pull_list.parse_stamp(fetched_at)).total_seconds()
    except ValueError:
        return True
    return age >= CONTRIBUTOR_PROFILES_TTL_S


def _is_absent_answer_stale(resolved_at: str, *, now: datetime) -> bool:
    """Whether GitHub's answer that it has no such commit is old enough to ask again."""
    try:
        age = (now - pull_list.parse_stamp(resolved_at)).total_seconds()
    except ValueError:
        return True
    return age >= ABSENT_COMMIT_FRESH_FOR_S


def _select_refresh_ops(db: sqlite3.Connection, *, source: str) -> list[_ContributorsRefreshOp]:
    rows = db.execute(
        "SELECT body FROM repo_ops WHERE key = ? OR key LIKE ?",
        (_CONTRIBUTORS_OP_PREFIX, f"{_CONTRIBUTORS_OP_PREFIX}:%"),
    ).fetchall()
    parsed: list[_ContributorsRefreshOp] = []
    for (body,) in rows:
        if not isinstance(body, str):
            continue
        try:
            op = _ContributorsRefreshOp.model_validate_json(body)
        except (ValueError, ValidationError):
            continue
        if op.source == source:
            parsed.append(op)
    return parsed


def _select_refresh_op(
    db: sqlite3.Connection, *, key: str, source: str
) -> _ContributorsRefreshOp | None:
    row = select_repo_op(db, key)
    if row is None:
        return None
    try:
        op = _ContributorsRefreshOp.model_validate_json(row.body)
    except (ValueError, ValidationError):
        return None
    return op if op.source == source else None


def _latest_op(ops: Sequence[_ContributorsRefreshOp]) -> _ContributorsRefreshOp | None:
    if not ops:
        return None
    return max(ops, key=lambda op: (op.observed_at, op.seq, op.stamp.at))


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
    ops: Sequence[_ContributorsRefreshOp], *, now: datetime
) -> PullRefreshStamp | None:
    return _pick_longest_active_hold([op.stamp for op in ops], now=now)


def _active_rate_hold(
    ops: Sequence[_ContributorsRefreshOp], *, home: Path, source: str, now: datetime
) -> PullRefreshStamp | None:
    candidates = [op.stamp for op in ops]
    unwritten = _UNWRITTEN.last_refresh(home, source, None)
    if unwritten is not None:
        candidates.append(unwritten)
    return _pick_longest_active_hold(candidates, now=now)


def _row_status(number: int, head: object, observed_at: object, body: object) -> PullStatus | None:
    if not isinstance(body, str):
        return None
    try:
        status = PullStatus.model_validate_json(body)
    except ValueError:
        return None
    if (status.number, status.head, status.observed_at) != (number, head, observed_at):
        return None
    return status


def _read_scan_stamp_in_tx(db: sqlite3.Connection) -> ScanStamp | None:
    row = select_repo_op(db, STATUSES_SCAN_OP_KEY)
    if row is None:
        return None
    try:
        return ScanStamp.model_validate_json(row.body)
    except (ValueError, ValidationError):
        return None


def _resolve_active_reader(
    db: sqlite3.Connection,
    version: int,
    checkpoint: CatalogState | None,
    *,
    home: Path,
    source: str,
    forced_reader: str | None = None,
) -> tuple[str | None, str | None, PullRefreshStamp | None, IssueCatalogState | None]:
    ops = _select_refresh_ops(db, source=source) if version >= 5 else []
    latest_op = _latest_op(ops)
    active_hold = _active_durable_hold(ops, now=pull_list.utc_now())
    durable_stamp = (
        active_hold
        if active_hold is not None
        else (latest_op.stamp if latest_op is not None else None)
    )
    latest_reader_op = _latest_op([op for op in ops if op.stamp.reader is not None])
    durable_reader = latest_reader_op.stamp.reader if latest_reader_op is not None else None

    issue_checkpoint: IssueCatalogState | None = None
    if version >= 9:
        raw_icp = select_repo_op(db, ISSUE_CHECKPOINT_OP_KEY)
        if raw_icp is not None:
            try:
                parsed_icp = IssueCatalogState.model_validate_json(raw_icp.body)
            except (ValueError, ValidationError):
                parsed_icp = None
            if parsed_icp is not None and parsed_icp.source == source:
                issue_checkpoint = parsed_icp

    effective_stamp = _UNWRITTEN.last_refresh(home, source, durable_stamp)
    active_reader: str | None = forced_reader
    if active_reader is None:
        if (
            effective_stamp is not None
            and effective_stamp is not durable_stamp
            and effective_stamp.reader is not None
        ):
            active_reader = effective_stamp.reader
        elif durable_reader is not None:
            active_reader = durable_reader
        elif version >= 8:
            row = db.execute(
                "SELECT reader FROM contributor_profiles WHERE source = ? "
                "ORDER BY observed_at DESC, rowid DESC LIMIT 1",
                (source,),
            ).fetchone()
            if row is not None and isinstance(row[0], str) and row[0]:
                active_reader = row[0]
            else:
                attr_row = db.execute(
                    "SELECT reader FROM commit_attributions WHERE source = ? "
                    "ORDER BY resolved_at DESC, rowid DESC LIMIT 1",
                    (source,),
                ).fetchone()
                if attr_row is not None and isinstance(attr_row[0], str) and attr_row[0]:
                    active_reader = attr_row[0]
        if active_reader is None and checkpoint is not None and checkpoint.source == source:
            active_reader = checkpoint.reader
        if active_reader is None and issue_checkpoint is not None:
            active_reader = issue_checkpoint.reader
    return active_reader, durable_reader, durable_stamp, issue_checkpoint


def _read_snapshot_in_tx(
    db: sqlite3.Connection,
    version: int,
    checkpoint: CatalogState | None,
    *,
    home: Path,
    source: str,
    login: str | None,
    recent_limit: int,
    forced_reader: str | None = None,
    aliases: ResolvedContributorAliases = EMPTY_CONTRIBUTOR_ALIASES,
) -> ContributorsSnapshot:
    active_reader, durable_reader, durable_stamp, issue_checkpoint = _resolve_active_reader(
        db,
        version,
        checkpoint,
        home=home,
        source=source,
        forced_reader=forced_reader,
    )

    attributions_by_oid: dict[str, str | None] = {}
    attributions_by_git_id: dict[str, str] = {}
    profiles: dict[str, tuple[ContributorProfile, str]] = {}
    canonical_case: dict[str, str] = {}
    target_cf = login.casefold() if login is not None else None

    if version >= 8 and active_reader is not None:
        if login is not None:
            profile_rows = db.execute(
                "SELECT login, payload_json, fetched_at "
                "FROM contributor_profiles "
                "WHERE reader = ? AND login = ? COLLATE NOCASE AND source = ?",
                (active_reader, login, source),
            ).fetchall()
        else:
            profile_rows = db.execute(
                "SELECT login, payload_json, fetched_at "
                "FROM contributor_profiles "
                "WHERE reader = ? AND source = ? "
                "ORDER BY login COLLATE NOCASE ASC",
                (active_reader, source),
            ).fetchall()
        for _row_login, payload_json, fetched_at in profile_rows:
            if (
                not isinstance(payload_json, str)
                or not payload_json
                or not isinstance(fetched_at, str)
                or len(payload_json.encode("utf-8")) > _MAX_PROFILE_PAYLOAD_BYTES
            ):
                continue
            try:
                profile = ContributorProfile.model_validate_json(payload_json)
            except (ValueError, ValidationError):
                continue
            profiles[profile.login] = (profile, fetched_at)
            canonical_case[profile.login.casefold()] = profile.login

        if login is not None:
            alias_hashes = sorted(
                h
                for h, alias_login in aliases.by_email_hash.items()
                if alias_login.casefold() == target_cf
            )
            attr_rows = db.execute(
                "SELECT oid, login, email_hash, status, resolved_at "
                "FROM commit_attributions "
                "WHERE reader = ? AND login = ? COLLATE NOCASE AND source = ? "
                "ORDER BY resolved_at DESC, oid ASC",
                (active_reader, login, source),
            ).fetchall()
            if alias_hashes:
                placeholders = ",".join("?" for _ in alias_hashes)
                alias_attr_rows = db.execute(
                    "SELECT oid, login, email_hash, status, resolved_at "
                    "FROM commit_attributions "
                    f"WHERE reader = ? AND source = ? AND email_hash IN ({placeholders}) "
                    "ORDER BY resolved_at DESC, oid ASC",
                    (active_reader, source, *alias_hashes),
                ).fetchall()
                seen_oids = {row[0] for row in attr_rows}
                for extra_row in alias_attr_rows:
                    if extra_row[0] not in seen_oids:
                        seen_oids.add(extra_row[0])
                        attr_rows.append(extra_row)
        else:
            attr_rows = db.execute(
                "SELECT oid, login, email_hash, status, resolved_at "
                "FROM commit_attributions "
                "WHERE reader = ? AND source = ? "
                "ORDER BY resolved_at DESC, oid ASC",
                (active_reader, source),
            ).fetchall()
        for oid, attr_login, email_hash, status, _resolved_at in attr_rows:
            if not isinstance(oid, str) or not isinstance(status, str):
                continue
            override_login = (
                aliases.by_email_hash.get(email_hash) if isinstance(email_hash, str) else None
            )
            if override_login is not None:
                if target_cf is not None and override_login.casefold() != target_cf:
                    continue
                canonical_login = canonical_case.get(override_login.casefold(), override_login)
                attributions_by_oid[oid] = canonical_login
                canonical_case.setdefault(canonical_login.casefold(), canonical_login)
                if isinstance(email_hash, str):
                    git_id = git_id_from_email_hash(email_hash)
                    if git_id is not None:
                        attributions_by_git_id[git_id] = canonical_login
            elif status == "resolved" and isinstance(attr_login, str) and attr_login:
                if target_cf is not None and attr_login.casefold() != target_cf:
                    continue
                canonical_login = canonical_case.get(attr_login.casefold(), attr_login)
                attributions_by_oid[oid] = canonical_login
                canonical_case.setdefault(canonical_login.casefold(), canonical_login)
                if isinstance(email_hash, str):
                    git_id = git_id_from_email_hash(email_hash)
                    if git_id is not None and git_id not in attributions_by_git_id:
                        attributions_by_git_id[git_id] = canonical_login
            elif status == "unlinked" and login is None:
                attributions_by_oid[oid] = None
            # An ``absent`` row is what the next refresh consults (``filter_due_targets``):
            # the envelope has no key for its commit, as for one never asked for.

    # Precedence: repo alias > global alias > verified commit_attributions > local Git.
    for git_id, alias_login in aliases.by_git_id.items():
        if target_cf is not None and alias_login.casefold() != target_cf:
            continue
        canonical_login = canonical_case.get(alias_login.casefold(), alias_login)
        attributions_by_git_id[git_id] = canonical_login
        canonical_case.setdefault(canonical_login.casefold(), canonical_login)

    pulls_by_login: dict[str, dict[str, int | None]] = {}
    pulls_limited = False
    recent_pulls: list[dict[str, Any]] = []

    if (
        version >= 6
        and checkpoint is not None
        and checkpoint.source == source
        and active_reader is not None
        and checkpoint.reader == active_reader
    ):
        try:
            if login is not None:
                # Collation MUST sit on the column (``author COLLATE NOCASE IN (?)``) so SQLite
                # uses ``SEARCH pulls USING INDEX pulls_author_number (author=?)``.
                count_rows = db.execute(
                    "SELECT "
                    "  MIN(author), "
                    "  COUNT(*), "
                    "  SUM(CASE WHEN state = 'open' THEN 1 ELSE 0 END), "
                    "  SUM(CASE WHEN state = 'closed' AND merged_at IS NOT NULL THEN 1 ELSE 0 END), "
                    "  SUM(CASE WHEN state = 'closed' AND merged_at IS NULL THEN 1 ELSE 0 END) "
                    "FROM pulls "
                    "WHERE author COLLATE NOCASE IN (?) "
                    "GROUP BY author COLLATE NOCASE",
                    (login,),
                ).fetchall()
                for author, total_c, open_c, merged_c, closed_c in count_rows:
                    if not isinstance(author, str) or not author:
                        continue
                    key = canonical_case.get(author.casefold(), author)
                    pulls_by_login[key] = {
                        "open": int(open_c or 0),
                        "merged": int(merged_c or 0),
                        "closed": int(closed_c or 0),
                        "total": int(total_c or 0),
                        "reviews": None,
                    }
            else:
                # Strictly O(_CONTRIBUTOR_PULLS_SCAN_ROWS) reverse primary-key scan:
                # avoids SQLite's O(N) full scan over ``pulls_author_number`` on GROUP BY.
                pulls_limited = checkpoint.cached["all"] > _CONTRIBUTOR_PULLS_SCAN_ROWS
                counts_by_cf: dict[str, list[int]] = {}
                fallback_case: dict[str, str] = {}
                for author, state, is_merged in db.execute(
                    "SELECT author, state, merged_at IS NOT NULL "
                    "FROM pulls "
                    "ORDER BY number DESC LIMIT ?",
                    (_CONTRIBUTOR_PULLS_SCAN_ROWS,),
                ):
                    if not isinstance(author, str) or not author:
                        continue
                    cf = author.casefold()
                    bucket = counts_by_cf.get(cf)
                    if bucket is None:
                        bucket = [0, 0, 0, 0]
                        counts_by_cf[cf] = bucket
                        fallback_case[cf] = author
                    elif author < fallback_case[cf]:
                        fallback_case[cf] = author
                    bucket[0] += 1
                    if state == "open":
                        bucket[1] += 1
                    elif state == "closed":
                        if is_merged:
                            bucket[2] += 1
                        else:
                            bucket[3] += 1
                for cf, (total_c, open_c, merged_c, closed_c) in counts_by_cf.items():
                    key = canonical_case.get(cf, fallback_case[cf])
                    pulls_by_login[key] = {
                        "open": open_c,
                        "merged": merged_c,
                        "closed": closed_c,
                        "total": total_c,
                        "reviews": None,
                    }

            if login is not None:
                recent_raw = db.execute(
                    "SELECT number, body FROM pulls "
                    "WHERE author = ? COLLATE NOCASE "
                    "ORDER BY number DESC LIMIT ?",
                    (login, recent_limit),
                ).fetchall()
                parsed_rows: list[PullListRow] = []
                for number, body in recent_raw:
                    if not isinstance(body, str):
                        continue
                    try:
                        row = PullListRow.model_validate_json(body)
                    except (ValueError, ValidationError):
                        continue
                    if row.number == number:
                        parsed_rows.append(row)

                statuses: dict[int, PullStatus] = {}
                scan_stamp = _read_scan_stamp_in_tx(db) if version >= 5 and parsed_rows else None
                if parsed_rows:
                    numbers = tuple(row.number for row in parsed_rows)
                    placeholders = ",".join("?" for _ in numbers)
                    for num, head, obs_at, status_body in db.execute(
                        "SELECT number, head, observed_at, body FROM pull_status "
                        f"WHERE number IN ({placeholders})",
                        numbers,
                    ):
                        if type(num) is int:
                            parsed_status = _row_status(num, head, obs_at, status_body)
                            if parsed_status is not None:
                                statuses[num] = parsed_status

                for row in parsed_rows:
                    shown_state = derive_pull_request_state(
                        state=row.state, draft=row.draft, merged_at=row.merged_at
                    )
                    readiness_wire: dict[str, Any] | None = None
                    kept_status = statuses.get(row.number)
                    if (
                        kept_status is not None
                        and not unscanned(kept_status, scan_stamp)
                        and row.head_oid is not None
                        and describes(kept_status, head=row.head_oid, base_ref=row.base_ref)
                    ):
                        verdict = readiness(
                            state=shown_state,
                            head=row.head_oid,
                            base_ref=row.base_ref,
                            status=kept_status,
                            html_url=f"{source}/pull/{row.number}",
                        )
                        if verdict is not None:
                            readiness_wire = verdict.model_dump(mode="json")
                    recent_pulls.append(
                        {
                            "number": row.number,
                            "title": row.title,
                            "state": shown_state,
                            "href": f"/pull/{row.number}",
                            "created_at": row.created_at,
                            "updated_at": row.updated_at,
                            "merged_at": row.merged_at,
                            "readiness": readiness_wire,
                        }
                    )
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            # Degrade pulls stats gracefully rather than discarding cached profiles/attributions.
            pulls_by_login = {}
            pulls_limited = True
            recent_pulls = []

    issues_by_login: dict[str, dict[str, int]] = {}
    issues_limited = False
    recent_issues: list[dict[str, Any]] = []

    if (
        version >= 9
        and issue_checkpoint is not None
        and issue_checkpoint.has_issues_enabled is not False
        and active_reader is not None
        and issue_checkpoint.reader == active_reader
    ):
        try:
            if login is not None:
                # Collation sits on the column so SQLite uses ``issues_author_number``.
                issue_count_rows = db.execute(
                    "SELECT "
                    "  MIN(author), "
                    "  COUNT(*), "
                    "  SUM(CASE WHEN state = 'open' THEN 1 ELSE 0 END), "
                    "  SUM(CASE WHEN state = 'closed' AND (state_reason IS NULL OR state_reason NOT IN ('not_planned', 'duplicate')) THEN 1 ELSE 0 END), "
                    "  SUM(CASE WHEN state = 'closed' AND state_reason IN ('not_planned', 'duplicate') THEN 1 ELSE 0 END) "
                    "FROM issues "
                    "WHERE author COLLATE NOCASE IN (?) "
                    "GROUP BY author COLLATE NOCASE",
                    (login,),
                ).fetchall()
                for author, total_c, open_c, completed_c, not_planned_c in issue_count_rows:
                    if not isinstance(author, str) or not author:
                        continue
                    key = canonical_case.get(author.casefold(), author)
                    completed_n = int(completed_c or 0)
                    not_planned_n = int(not_planned_c or 0)
                    issues_by_login[key] = {
                        "open": int(open_c or 0),
                        "completed": completed_n,
                        "not_planned": not_planned_n,
                        "closed": completed_n + not_planned_n,
                        "total": int(total_c or 0),
                    }
                recent_issue_raw = db.execute(
                    "SELECT number, body FROM issues "
                    "WHERE author = ? COLLATE NOCASE "
                    "ORDER BY number DESC LIMIT ?",
                    (login, recent_limit),
                ).fetchall()
                for number, body in recent_issue_raw:
                    if not isinstance(body, str):
                        continue
                    try:
                        issue_row = IssueListRow.model_validate_json(body)
                    except (ValueError, ValidationError):
                        continue
                    if issue_row.number != number:
                        continue
                    recent_issues.append(
                        {
                            "number": issue_row.number,
                            "title": issue_row.title,
                            "state": issue_row.state,
                            "state_reason": issue_row.state_reason,
                            "href": f"/issue/{issue_row.number}",
                            "created_at": issue_row.created_at,
                            "updated_at": issue_row.updated_at,
                            "closed_at": issue_row.closed_at,
                            "comments_count": issue_row.comments_count,
                        }
                    )
            else:
                issues_limited = issue_checkpoint.cached["all"] > _CONTRIBUTOR_PULLS_SCAN_ROWS
                issue_counts_by_cf: dict[str, list[int]] = {}
                issue_fallback_case: dict[str, str] = {}
                for author, state, state_reason in db.execute(
                    "SELECT author, state, state_reason FROM issues ORDER BY number DESC LIMIT ?",
                    (_CONTRIBUTOR_PULLS_SCAN_ROWS,),
                ):
                    if not isinstance(author, str) or not author:
                        continue
                    cf = author.casefold()
                    bucket = issue_counts_by_cf.get(cf)
                    if bucket is None:
                        bucket = [0, 0, 0, 0]
                        issue_counts_by_cf[cf] = bucket
                        issue_fallback_case[cf] = author
                    elif author < issue_fallback_case[cf]:
                        issue_fallback_case[cf] = author
                    bucket[0] += 1
                    if state == "open":
                        bucket[1] += 1
                    elif state == "closed":
                        if state_reason in ("not_planned", "duplicate"):
                            bucket[3] += 1
                        else:
                            bucket[2] += 1
                for cf, (total_c, open_c, completed_c, not_planned_c) in issue_counts_by_cf.items():
                    key = canonical_case.get(cf, issue_fallback_case[cf])
                    issues_by_login[key] = {
                        "open": open_c,
                        "completed": completed_c,
                        "not_planned": not_planned_c,
                        "closed": completed_c + not_planned_c,
                        "total": total_c,
                    }
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            issues_by_login = {}
            issues_limited = True
            recent_issues = []

    return ContributorsSnapshot(
        active_reader=active_reader,
        durable_reader=durable_reader,
        durable_stamp=durable_stamp,
        attributions_by_oid=dict(sorted(attributions_by_oid.items())),
        attributions_by_git_id=dict(sorted(attributions_by_git_id.items())),
        profiles=dict(sorted(profiles.items())),
        pulls_by_login=dict(sorted(pulls_by_login.items())),
        pulls_limited=pulls_limited,
        recent_pulls=recent_pulls,
        issues_by_login=dict(sorted(issues_by_login.items())),
        issues_limited=issues_limited,
        recent_issues=recent_issues,
        alias_digest=aliases.digest,
    )


def _empty_snapshot(
    aliases: ResolvedContributorAliases = EMPTY_CONTRIBUTOR_ALIASES,
    *,
    login: str | None = None,
) -> ContributorsSnapshot:
    target_cf = login.casefold() if login is not None else None
    attributions_by_git_id = {
        git_id: alias_login
        for git_id, alias_login in sorted(aliases.by_git_id.items())
        if target_cf is None or alias_login.casefold() == target_cf
    }
    return ContributorsSnapshot(
        active_reader=None,
        durable_reader=None,
        durable_stamp=None,
        attributions_by_oid={},
        attributions_by_git_id=attributions_by_git_id,
        profiles={},
        pulls_by_login={},
        pulls_limited=False,
        recent_pulls=[],
        issues_by_login={},
        issues_limited=False,
        recent_issues=[],
        alias_digest=aliases.digest,
    )


def read_contributors_snapshot(
    repository: ListedRepository | None,
    *,
    login: str | None = None,
    recent_limit: int = _RECENT_PULLS_DEFAULT_LIMIT,
    reader: str | None = None,
    aliases: ResolvedContributorAliases | None = None,
) -> ContributorsSnapshot:
    """Read contributors data strictly read-only with zero filesystem side effects."""
    if repository is None:
        return _empty_snapshot()
    effective_aliases = _active_aliases(repository, aliases=aliases)
    return catalog_read_snapshot(
        repository.home,
        repository.slug,
        lambda db, version, state: _read_snapshot_in_tx(
            db,
            version,
            state,
            home=repository.home,
            source=repository.source,
            login=login,
            recent_limit=recent_limit,
            forced_reader=reader,
            aliases=effective_aliases,
        ),
        default=_empty_snapshot(effective_aliases, login=login),
        read_opcodes=_CONTRIBUTOR_READ_OPCODES,
    )


def read_commit_attributions_and_profiles(
    repository: ListedRepository | None,
    *,
    oids: Sequence[str],
    logins: Sequence[str] = (),
    reader: str | None = None,
) -> tuple[dict[str, str], dict[str, ContributorProfile]]:
    """Read only the requested commit OID attributions and contributor profiles (read-only).

    Uses primary-key lookups against ``commit_attributions(reader, oid)`` and
    ``contributor_profiles(reader, login)`` without scanning ``pulls`` or ``issues``.
    Returns ``(attributions_by_oid_lower, profiles_by_login_casefold)``.
    """
    if repository is None:
        return {}, {}
    unique_oids = sorted({o.lower() for o in oids if o})
    unique_logins = sorted({lg for lg in logins if lg})
    if not unique_oids and not unique_logins:
        return {}, {}
    aliases = _active_aliases(repository)

    def _query(
        db: sqlite3.Connection, version: int, checkpoint: CatalogState | None
    ) -> tuple[dict[str, str], dict[str, ContributorProfile]]:
        if version < 8:
            return {}, {}
        active_reader, _durable_reader, _durable_stamp, _issue_cp = _resolve_active_reader(
            db,
            version,
            checkpoint,
            home=repository.home,
            source=repository.source,
            forced_reader=reader,
        )
        if active_reader is None:
            return {}, {}

        attributions: dict[str, str] = {}
        wanted_logins: dict[str, str] = {lg.casefold(): lg for lg in unique_logins}
        if unique_oids:
            for offset in range(0, len(unique_oids), 500):
                batch = unique_oids[offset : offset + 500]
                placeholders = ",".join("?" for _ in batch)
                rows = db.execute(
                    "SELECT oid, login, email_hash, status "
                    "FROM commit_attributions "
                    f"WHERE reader = ? AND source = ? AND oid IN ({placeholders})",
                    (active_reader, repository.source, *batch),
                ).fetchall()
                for oid, attr_login, email_hash, status in rows:
                    if not isinstance(oid, str) or not isinstance(status, str):
                        continue
                    override = (
                        aliases.by_email_hash.get(email_hash)
                        if isinstance(email_hash, str)
                        else None
                    )
                    resolved_login: str | None = None
                    if override is not None:
                        resolved_login = override
                    elif status == "resolved" and isinstance(attr_login, str) and attr_login:
                        resolved_login = attr_login
                    if resolved_login is not None:
                        attributions[oid.lower()] = resolved_login
                        wanted_logins.setdefault(resolved_login.casefold(), resolved_login)

        profiles: dict[str, ContributorProfile] = {}
        if wanted_logins:
            login_list = list(wanted_logins.values())
            for offset in range(0, len(login_list), 500):
                batch = login_list[offset : offset + 500]
                placeholders = ",".join("?" for _ in batch)
                rows = db.execute(
                    "SELECT payload_json "
                    "FROM contributor_profiles "
                    f"WHERE reader = ? AND source = ? AND login COLLATE NOCASE IN ({placeholders})",
                    (active_reader, repository.source, *batch),
                ).fetchall()
                for (payload_json,) in rows:
                    if (
                        not isinstance(payload_json, str)
                        or not payload_json
                        or len(payload_json.encode("utf-8")) > _MAX_PROFILE_PAYLOAD_BYTES
                    ):
                        continue
                    try:
                        profile = ContributorProfile.model_validate_json(payload_json)
                    except (ValueError, ValidationError):
                        continue
                    profiles[profile.login.casefold()] = profile

        if profiles:
            for oid, attributed in list(attributions.items()):
                prof = profiles.get(attributed.casefold())
                if prof is not None:
                    attributions[oid] = prof.login
        return attributions, profiles

    return catalog_read_snapshot(
        repository.home,
        repository.slug,
        _query,
        default=({}, {}),
        read_opcodes=_CONTRIBUTOR_READ_OPCODES,
    )


def last_refresh(
    home: Path, source: str, snapshot: ContributorsSnapshot | None = None
) -> PullRefreshStamp | None:
    durable = snapshot.durable_stamp if snapshot is not None else None
    return _UNWRITTEN.last_refresh(home, source, durable)


def _read_refresh_ops(repository: ListedRepository) -> list[_ContributorsRefreshOp]:
    def query(
        db: sqlite3.Connection, version: int, _state: CatalogState | None
    ) -> list[_ContributorsRefreshOp]:
        if version < 5:
            return []
        return _select_refresh_ops(db, source=repository.source)

    return catalog_read_snapshot(repository.home, repository.slug, query, default=[])


def _rate_hold(repository: ListedRepository) -> PullRefreshStamp | None:
    now = pull_list.utc_now()
    ops = _read_refresh_ops(repository)
    own_hold = _active_rate_hold(ops, home=repository.home, source=repository.source, now=now)
    candidates: list[PullRefreshStamp] = []
    if (local := rate_hold(repository, own_hold)) is not None:
        candidates.append(local)
    if (
        persisted := gh_budget.read_persisted_rate_hold(repository.home, repository.slug, now=now)
    ) is not None:
        candidates.append(
            PullRefreshStamp(
                outcome="rate_limited",
                message="GitHub's API rate limit is exhausted",
                reset_at=persisted.reset_at,
                at=persisted.observed_at,
            )
        )
    return _pick_longest_active_hold(candidates, now=now)


def _read_latest_stamp(repository: ListedRepository) -> PullRefreshStamp | None:
    ops = _read_refresh_ops(repository)
    active = _active_durable_hold(ops, now=pull_list.utc_now())
    if active is not None:
        return active
    op = _latest_op(ops)
    return op.stamp if op is not None else None


def filter_due_targets(
    repository: ListedRepository,
    *,
    sample_oids: Sequence[str],
    logins: Sequence[str],
    retry: bool,
    reader: str | None = None,
    now: datetime | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(due_oids, due_logins)`` not already satisfied by cached v8 tables.

    Always skips ``'resolved'`` commit attributions (immutable); skips ``'unlinked'``
    attributions unless *retry* is True; skips ``'absent'`` ones, commits GitHub answered
    it does not have, younger than :data:`ABSENT_COMMIT_FRESH_FOR_S` unless *retry* is
    True; skips profiles whose ``fetched_at`` age is below
    :data:`~metabrowser.settings.CONTRIBUTOR_PROFILES_TTL_S` unless *retry* is True.
    """
    if not sample_oids and not logins:
        return (), ()
    moment = now if now is not None else pull_list.utc_now()

    def query(
        db: sqlite3.Connection, version: int, _checkpoint: CatalogState | None
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        if version < 8:
            return tuple(sample_oids), tuple(logins)
        target_reader = reader
        if target_reader is None:
            ops = _select_refresh_ops(db, source=repository.source)
            latest_op = _latest_op(ops)
            durable = latest_op.stamp if latest_op is not None else None
            latest_reader_op = _latest_op([op for op in ops if op.stamp.reader is not None])
            durable_reader = latest_reader_op.stamp.reader if latest_reader_op is not None else None
            effective = _UNWRITTEN.last_refresh(repository.home, repository.source, durable)
            if effective is not None and effective is not durable and effective.reader is not None:
                target_reader = effective.reader
            elif durable_reader is not None:
                target_reader = durable_reader
            else:
                row = db.execute(
                    "SELECT reader FROM contributor_profiles WHERE source = ? "
                    "ORDER BY observed_at DESC, rowid DESC LIMIT 1",
                    (repository.source,),
                ).fetchone()
                if row is not None and isinstance(row[0], str) and row[0]:
                    target_reader = row[0]
                else:
                    attr_row = db.execute(
                        "SELECT reader FROM commit_attributions WHERE source = ? "
                        "ORDER BY resolved_at DESC, rowid DESC LIMIT 1",
                        (repository.source,),
                    ).fetchone()
                    if attr_row is not None and isinstance(attr_row[0], str) and attr_row[0]:
                        target_reader = attr_row[0]
        if target_reader is None:
            return tuple(sample_oids), tuple(logins)

        due_oids: list[str] = []
        if sample_oids:
            placeholders = ",".join("?" for _ in sample_oids)
            existing_oids = {
                str(oid): (str(status), str(resolved_at))
                for oid, status, resolved_at in db.execute(
                    "SELECT oid, status, resolved_at FROM commit_attributions "
                    f"WHERE reader = ? AND source = ? AND oid IN ({placeholders})",
                    (target_reader, repository.source, *sample_oids),
                ).fetchall()
            }
            for oid in sample_oids:
                status, answered_at = existing_oids.get(oid, ("", ""))
                if status == "resolved":
                    continue
                if status == "unlinked" and not retry:
                    continue
                if (
                    status == "absent"
                    and not retry
                    and not _is_absent_answer_stale(answered_at, now=moment)
                ):
                    continue
                due_oids.append(oid)

        due_logins: list[str] = []
        if logins:
            if retry:
                due_logins.extend(logins)
            else:
                placeholders = ",".join("?" for _ in logins)
                existing_profiles = {
                    str(row_login).casefold(): str(fetched_at)
                    for row_login, fetched_at in db.execute(
                        "SELECT login, fetched_at FROM contributor_profiles "
                        f"WHERE reader = ? AND source = ? AND login COLLATE NOCASE IN ({placeholders})",
                        (target_reader, repository.source, *logins),
                    ).fetchall()
                }
                for candidate in logins:
                    fetched_at = existing_profiles.get(candidate.casefold())
                    if fetched_at is not None and not _is_profile_stale(fetched_at, now=moment):
                        continue
                    due_logins.append(candidate)

        return tuple(due_oids), tuple(due_logins)

    return catalog_read_snapshot(
        repository.home,
        repository.slug,
        query,
        default=(tuple(sample_oids), tuple(logins)),
    )


def refresh_hold(
    repository: ListedRepository, ask: ContributorsRefreshRequest = _AUTOMATIC_ASK
) -> RefreshHold | None:
    """The hold *ask*, an automatic one unless named, meets now, whatever its targets.

    Blocking, never calls ``gh``. A refresh that succeeded backs nothing off: which targets
    are due says whether one runs (:func:`filter_due_targets`).
    """
    stamp: PullRefreshStamp | None = None
    if not ask.bypasses_floor:
        durable = _read_latest_stamp(repository)
        latest = _UNWRITTEN.last_refresh(repository.home, repository.source, durable)
        stamp = latest if latest is not None and latest.outcome != "succeeded" else None
    return verdict_hold(
        snapshot_verdict(
            held=_rate_hold(repository),
            retry=ask.bypasses_floor,
            stamp=stamp,
            fresh_for_s=FRESHNESS_WINDOW_S,
            resources=("graphql",),
            speculative=ask.speculative,
        )
    )


def refresh_verdict(
    repository: ListedRepository, ask: ContributorsRefreshRequest
) -> RefreshVerdict:
    """What *ask* gets now. Blocking, never calls ``gh``."""
    effective_logins = _effective_batch_logins(repository, ask)
    if not ask.sample_oids and not effective_logins:
        return "not_due"
    if gh_budget.connectivity_would_defer(retry=ask.bypasses_floor):
        return "not_due"
    hold = refresh_hold(repository, ask)
    if hold is not None:
        return hold
    due_oids, due_logins = filter_due_targets(
        repository,
        sample_oids=ask.sample_oids,
        logins=effective_logins,
        retry=ask.retry,
        now=pull_list.utc_now(),
    )
    return "due" if due_oids or due_logins else "not_due"


def refresh_wanted(repository: ListedRepository, ask: ContributorsRefreshRequest) -> bool:
    """Whether *ask* needs to contact GitHub now. Blocking, never calls ``gh``."""
    return refresh_verdict(repository, ask) == "due"


def _known_repository_id(repository: ListedRepository) -> str | None:
    catalog = read_catalog(repository.home, repository.slug)
    return (
        catalog.repository_id
        if catalog is not None and catalog.source == repository.source
        else None
    )


def publish_contributors(
    repository: ListedRepository,
    *,
    reader: str | None,
    attributions: Sequence[CommitAttributionWrite],
    profiles: Sequence[tuple[ContributorProfile, str, str]],
    absent_logins: Sequence[tuple[str, str]] = (),
    stamp: PullRefreshStamp,
) -> bool:
    """Commit attributions, profiles, negative-cache tombstones, and refresh stamp atomically."""
    source_matches(repository)
    serialized_profiles: list[tuple[str, str, str, str]] = []
    seen_profile_cf: set[str] = set()
    if profiles:
        if not reader:
            raise ValueError("contributor profiles require an authenticated reader")
        for profile, rev, fetched_at in profiles:
            payload_json = profile.model_dump_json()
            if len(payload_json.encode("utf-8")) > _MAX_PROFILE_PAYLOAD_BYTES:
                raise ValueError("contributor profile exceeds its cache bound")
            serialized_profiles.append((profile.login, rev, payload_json, fetched_at))
            seen_profile_cf.add(profile.login.casefold())
    if absent_logins:
        if not reader:
            raise ValueError("contributor profile tombstones require an authenticated reader")
        for login, fetched_at in absent_logins:
            cf = login.casefold()
            if cf in seen_profile_cf:
                continue
            seen_profile_cf.add(cf)
            serialized_profiles.append((login, "", "", fetched_at))
    if attributions and not reader:
        raise ValueError("commit attributions require an authenticated reader")

    home, slug = repository.home, repository.slug
    op_key = _op_key(reader)

    def apply(db: sqlite3.Connection) -> tuple[bool, bool]:
        source_matches(repository)
        all_ops = _select_refresh_ops(db, source=repository.source)
        max_seq = max((op.seq for op in all_ops), default=0)
        existing_op = _select_refresh_op(db, key=op_key, source=repository.source)
        now_utc = pull_list.utc_now()
        active_rate_hold = stamp.outcome == "rate_limited" and pull_list.rate_limit_holds(
            stamp, now=now_utc
        )
        # Refuse non-rate-limit writes while ANY contributors_refresh* op (including bare
        # reader=None holds) or _UNWRITTEN carries an active rate-limit hold.
        existing_active_hold = _active_rate_hold(
            all_ops, home=home, source=repository.source, now=now_utc
        )
        if existing_active_hold is not None and not active_rate_hold:
            return False, False
        if (
            active_rate_hold
            and existing_op is not None
            and pull_list.rate_limit_holds(existing_op.stamp, now=now_utc)
            and existing_op.stamp.reset_at is not None
            and stamp.reset_at is not None
            and _is_strictly_newer_timestamp(existing_op.stamp.reset_at, stamp.reset_at)
        ):
            # Never shorten an existing active rate-limit hold on the same op key.
            return False, False

        rows_written = 0
        if reader is not None:
            for attr in attributions:
                prior_attr = db.execute(
                    "SELECT source, status, resolved_at FROM commit_attributions "
                    "WHERE reader = ? AND oid = ?",
                    (reader, attr.oid),
                ).fetchone()
                if prior_attr is not None and prior_attr[0] == repository.source:
                    prior_status, prior_at = str(prior_attr[1]), str(prior_attr[2])
                    if prior_status == "resolved" and attr.status != "resolved":
                        continue
                    if attr.status == "absent" and prior_status == "unlinked":
                        # GitHub no longer has the commit, which says nothing new of its
                        # author: what it answered while it had the commit stands.
                        continue
                    if _is_strictly_newer_timestamp(prior_at, attr.resolved_at):
                        continue
                db.execute(
                    "INSERT OR REPLACE INTO commit_attributions("
                    "reader, oid, source, login, email_hash, status, resolved_at"
                    ") VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (
                        reader,
                        attr.oid,
                        repository.source,
                        attr.login,
                        attr.email_hash,
                        attr.status,
                        attr.resolved_at,
                    ),
                )
                rows_written += 1

            for login, rev, payload_json, fetched_at in serialized_profiles:
                prior_profile = db.execute(
                    "SELECT source, observed_at, payload_json FROM contributor_profiles "
                    "WHERE reader = ? AND login = ? COLLATE NOCASE",
                    (reader, login),
                ).fetchone()
                if prior_profile is not None and prior_profile[0] == repository.source:
                    prior_at = str(prior_profile[1])
                    prior_payload = str(prior_profile[2])
                    if _is_strictly_newer_timestamp(prior_at, fetched_at):
                        continue
                    if not payload_json and prior_payload and prior_at == fetched_at:
                        continue
                db.execute(
                    "INSERT OR REPLACE INTO contributor_profiles("
                    "reader, login, source, revision, payload_json, fetched_at, observed_at"
                    ") VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (
                        reader,
                        login,
                        repository.source,
                        rev,
                        payload_json,
                        fetched_at,
                        fetched_at,
                    ),
                )
                rows_written += 1

        op_updated = False
        if (
            existing_op is None
            or active_rate_hold
            or not _is_strictly_newer_timestamp(existing_op.observed_at, stamp.at)
        ):
            observed_at = stamp.at
            if active_rate_hold:
                for op in all_ops:
                    if _is_strictly_newer_timestamp(op.observed_at, observed_at):
                        observed_at = op.observed_at
            new_op = _ContributorsRefreshOp(
                source=repository.source,
                stamp=stamp,
                observed_at=observed_at,
                seq=max_seq + 1,
            )
            upsert_repo_op(db, op_key, new_op.model_dump_json())
            op_updated = True

        return (op_updated or rows_written > 0), op_updated

    committed, op_updated = catalog_write_tx(home, slug, apply, source_label=repository.source)
    if op_updated:
        _UNWRITTEN.written(repository)
    return committed


async def _check_hold(repository: ListedRepository) -> None:
    await check_hold(partial(_rate_hold, repository))


async def refresh_contributors(
    repository: ListedRepository,
    *,
    sample_oids: Sequence[str] = (),
    logins: Sequence[str] = (),
    retry: bool = False,
    speculative: bool = False,
    selected: bool = False,
    slot: contextlib.AbstractAsyncContextManager[None] | None = None,
) -> None:
    """Resolve due commit OIDs and user profiles via 1-point batched GraphQL queries."""
    ask = ContributorsRefreshRequest(
        sample_oids=tuple(sample_oids)[:CONTRIBUTOR_PROFILE_BATCH_SIZE],
        logins=tuple(logins)[:CONTRIBUTOR_PROFILE_BATCH_SIZE],
        retry=retry,
        speculative=speculative,
        selected=selected,
    )

    def decide() -> tuple[str, ...] | None:
        effective = _effective_batch_logins(repository, ask)
        if not ask.sample_oids and not effective:
            return None
        due = _rate_hold(repository) is None if retry else refresh_wanted(repository, ask)
        return effective if due else None

    effective_logins = await decide_again(decide)
    if effective_logins is None:
        return
    if gh_budget.connectivity_defer(retry=ask.bypasses_floor):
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
            due_oids, due_logins = await asyncio.to_thread(
                filter_due_targets,
                repository,
                sample_oids=ask.sample_oids,
                logins=effective_logins,
                retry=ask.retry,
                reader=reader,
            )
            if not due_oids and not due_logins:
                return
            known_id = await asyncio.to_thread(_known_repository_id, repository)
            attributions: list[CommitAttributionWrite] = []
            profiles_by_cf: dict[str, tuple[ContributorProfile, str, str]] = {}
            absent_by_cf: dict[str, tuple[str, str]] = {}

            if due_oids:
                await _check_hold(repository)
                commit_vars: dict[str, str | int | bool | None] = {
                    "owner": repository.owner,
                    "name": repository.repo,
                    **{f"o{i}": oid for i, oid in enumerate(due_oids)},
                }
                commit_data = await gh_graphql(
                    build_commit_profiles_query(len(due_oids)),
                    commit_vars,
                    now=pull_list.utc_now(),
                )
                commit_now = utc_stamp(pull_list.utc_now())
                parsed_attrs, inline_profiles = parse_commit_profiles(
                    commit_data,
                    requested_oids=due_oids,
                    expected_login=login,
                    fetched_at=commit_now,
                    repository_id=known_id,
                )
                attributions.extend(parsed_attrs)
                profiles_by_cf.update(inline_profiles)

            extra_due_logins: list[str] = list(due_logins)
            newly_matched_hashes = {item.email_hash for item in attributions if item.email_hash}
            if newly_matched_hashes and not ask.is_targeted_login:
                post_oid_logins = await asyncio.to_thread(
                    _effective_batch_logins,
                    repository,
                    ask,
                    matched_email_hashes=newly_matched_hashes,
                )
                seen_due = {candidate.casefold() for candidate in extra_due_logins}
                added_candidates = tuple(
                    candidate
                    for candidate in post_oid_logins
                    if candidate.casefold() not in seen_due
                )
                if added_candidates:
                    _unused_oids, newly_due = await asyncio.to_thread(
                        filter_due_targets,
                        repository,
                        sample_oids=(),
                        logins=added_candidates,
                        retry=ask.retry,
                        reader=reader,
                    )
                    extra_due_logins.extend(newly_due)

            remaining_logins = tuple(
                candidate
                for candidate in extra_due_logins
                if candidate.casefold() not in profiles_by_cf
            )[:CONTRIBUTOR_PROFILE_BATCH_SIZE]
            if remaining_logins:
                await _check_hold(repository)
                user_vars: dict[str, str | int | bool | None] = {
                    "owner": repository.owner,
                    "name": repository.repo,
                    **{f"l{i}": handle for i, handle in enumerate(remaining_logins)},
                }
                user_data = await gh_graphql(
                    build_user_profiles_query(len(remaining_logins)),
                    user_vars,
                    now=pull_list.utc_now(),
                )
                user_now = utc_stamp(pull_list.utc_now())
                fetched_profiles, fetched_absent = parse_user_profiles(
                    user_data,
                    requested_logins=remaining_logins,
                    expected_login=login,
                    fetched_at=user_now,
                    repository_id=known_id,
                )
                profiles_by_cf.update(fetched_profiles)
                absent_by_cf.update(fetched_absent)

        now = utc_stamp(pull_list.utc_now())
        stamp = PullRefreshStamp(outcome="succeeded", at=now, reader=reader)
        await run_lock_section(
            partial(
                publish_contributors,
                repository,
                reader=reader,
                attributions=attributions,
                profiles=list(profiles_by_cf.values()),
                absent_logins=list(absent_by_cf.values()),
                stamp=stamp,
            )
        )
        return
    except FAILURES as exc:
        stamp = failure_stamp(
            exc,
            repository,
            reader=reader,
            subject="the repository's contributors",
            unavailable="The repository's contributors are unavailable",
        )
        note_refresh_outcome(stamp)
        if stamp.outcome == "rate_limited":
            await asyncio.to_thread(
                gh_budget.write_persisted_rate_hold,
                repository.home,
                repository.slug,
                resource="graphql",
                reset_at=stamp.reset_at,
                observed_at=stamp.at,
                unknown_reset=stamp.reset_at is None,
            )
    await record_failure(
        partial(
            publish_contributors,
            repository,
            reader=reader,
            attributions=(),
            profiles=(),
            stamp=stamp,
        ),
        repository,
        stamp,
        _UNWRITTEN,
    )


# ── Envelope builders & coordinator helpers ───────────────────────────────────


def compute_contributors_revision(
    *,
    attributions_by_oid: Mapping[str, str | None],
    attributions_by_git_id: Mapping[str, str],
    profiles: Mapping[str, Mapping[str, Any]],
    pulls_by_login: Mapping[str, Mapping[str, Any]],
    pulls_limited: bool,
    recent_pulls: Sequence[Mapping[str, Any]],
    issues_by_login: Mapping[str, Mapping[str, Any]] | None = None,
    issues_limited: bool = False,
    recent_issues: Sequence[Mapping[str, Any]] = (),
    alias_digest: str = "",
) -> str:
    """Deterministic SHA-256 hex digest excluding ``fetched_at`` and ``stale``."""
    stable_profiles = {
        login: {k: v for k, v in profile.items() if k not in {"fetched_at", "stale"}}
        for login, profile in sorted(profiles.items())
    }
    canonical: dict[str, Any] = {
        "attributions_by_oid": dict(sorted(attributions_by_oid.items())),
        "attributions_by_git_id": dict(sorted(attributions_by_git_id.items())),
        "profiles": stable_profiles,
        "pulls_by_login": dict(sorted(pulls_by_login.items())),
        "pulls_limited": pulls_limited,
        "recent_pulls": list(recent_pulls),
    }
    if issues_by_login or issues_limited or recent_issues:
        canonical["issues_by_login"] = dict(sorted((issues_by_login or {}).items()))
        canonical["issues_limited"] = issues_limited
        canonical["recent_issues"] = list(recent_issues)
    if alias_digest:
        canonical["alias_digest"] = alias_digest
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _prune_live_login_keys(
    coordinator: RefreshCoordinator, source: str
) -> dict[str, asyncio.Task[None]]:
    tracked = _ACTIVE_LOGIN_KEYS.get(coordinator)
    if not tracked:
        return {}
    jobs = tracked.get(source)
    if not jobs:
        return {}
    live = {
        key: task for key, task in jobs.items() if not task.done() and coordinator.job(key) is task
    }
    if live:
        tracked[source] = live
        return live
    tracked.pop(source, None)
    if not tracked:
        _ACTIVE_LOGIN_KEYS.pop(coordinator, None)
    return {}


def _release_login_key(
    coordinator: RefreshCoordinator,
    source: str,
    key: str,
    done: asyncio.Task[None],
) -> None:
    tracked = _ACTIVE_LOGIN_KEYS.get(coordinator)
    if not tracked:
        return
    jobs = tracked.get(source)
    if not jobs:
        return
    if jobs.get(key) is not done:
        return
    del jobs[key]
    if not jobs:
        tracked.pop(source, None)
    if not tracked:
        _ACTIVE_LOGIN_KEYS.pop(coordinator, None)


def _is_refreshing(
    coordinator: RefreshCoordinator | None, source: str, *, login: str | None = None
) -> bool:
    if coordinator is None:
        return False
    if coordinator.running(contributors_job_key(source)):
        return True
    if login is not None:
        return coordinator.running(contributors_login_job_key(source, login))
    return bool(_prune_live_login_keys(coordinator, source))


def contributors_view(app: Any, *, login: str | None = None) -> ContributorsView:
    repository, coordinator = pull_list_route.served_repository(app), refresh_coordinator(app)
    refreshing = bool(
        repository is not None and _is_refreshing(coordinator, repository.source, login=login)
    )
    return ContributorsView(repository, coordinator, refreshing)


def build_contributors_envelope(
    view: ContributorsView, snapshot: ContributorsSnapshot
) -> ContributorsEnvelope:
    """Project a pre-read :class:`ContributorsSnapshot` into the canonical wire envelope.

    Its ``hold`` is the one the page's own automatic ask meets now (:func:`refresh_hold`),
    whichever ask it answers: a speculative or targeted ask, or a reader's retry, learns
    its verdict from the POST's ``refresh``. None while a job runs. Blocking, never calls
    ``gh``.
    """
    repository = view.repository
    hold = None if repository is None or view.refreshing else refresh_hold(repository)
    if repository is None:
        return ContributorsEnvelope(
            state="not_github",
            reason="not_github",
            freshness="absent",
            source=None,
            reader=None,
            revision=None,
            refreshing=False,
            hold=None,
            last_refresh=None,
            attributions_by_oid={},
            attributions_by_git_id={},
            profiles={},
            pulls_by_login={},
            pulls_limited=False,
            recent_pulls=[],
            issues_by_login={},
            issues_limited=False,
            recent_issues=[],
        )

    stamp = last_refresh(repository.home, repository.source, snapshot)
    last_refresh_wire = stamp.model_dump(exclude={"reader"}) if stamp is not None else None
    now = pull_list.utc_now()

    profiles_wire: dict[str, dict[str, Any]] = {}
    any_profile_stale = False
    for login_key, (profile, fetched_at) in sorted(snapshot.profiles.items()):
        stale = _is_profile_stale(fetched_at, now=now)
        if stale:
            any_profile_stale = True
        dumped = profile.model_dump(mode="json", exclude={"schema_version"})
        dumped["fetched_at"] = fetched_at
        dumped["stale"] = stale
        profiles_wire[login_key] = dumped

    has_contributor_rows = bool(snapshot.attributions_by_oid or profiles_wire)
    has_data = bool(
        has_contributor_rows
        or snapshot.attributions_by_git_id
        or snapshot.pulls_by_login
        or snapshot.recent_pulls
        or snapshot.issues_by_login
        or snapshot.recent_issues
    )
    if not has_data:
        reason = (
            stamp.outcome if stamp is not None and stamp.outcome != "succeeded" else "not_cached"
        )
        return ContributorsEnvelope(
            state="absent",
            reason=reason,
            freshness="absent",
            source=repository.source,
            reader=None,
            revision=None,
            refreshing=view.refreshing,
            hold=hold,
            last_refresh=last_refresh_wire,
            attributions_by_oid={},
            attributions_by_git_id={},
            profiles={},
            pulls_by_login={},
            pulls_limited=False,
            recent_pulls=[],
            issues_by_login={},
            issues_limited=False,
            recent_issues=[],
        )

    last_failed = stamp is not None and stamp.outcome != "succeeded"
    is_current = has_contributor_rows and not any_profile_stale and not last_failed
    freshness: Literal["current", "stale"] = "current" if is_current else "stale"
    revision = compute_contributors_revision(
        attributions_by_oid=snapshot.attributions_by_oid,
        attributions_by_git_id=snapshot.attributions_by_git_id,
        profiles=profiles_wire,
        pulls_by_login=snapshot.pulls_by_login,
        pulls_limited=snapshot.pulls_limited,
        recent_pulls=snapshot.recent_pulls,
        issues_by_login=snapshot.issues_by_login,
        issues_limited=snapshot.issues_limited,
        recent_issues=snapshot.recent_issues,
        alias_digest=snapshot.alias_digest,
    )
    return ContributorsEnvelope(
        state=freshness,
        reason=None,
        freshness=freshness,
        source=repository.source,
        reader=snapshot.active_reader,
        revision=revision,
        refreshing=view.refreshing,
        hold=hold,
        last_refresh=last_refresh_wire,
        attributions_by_oid=snapshot.attributions_by_oid,
        attributions_by_git_id=snapshot.attributions_by_git_id,
        profiles=profiles_wire,
        pulls_by_login=snapshot.pulls_by_login,
        pulls_limited=snapshot.pulls_limited,
        recent_pulls=snapshot.recent_pulls,
        issues_by_login=snapshot.issues_by_login,
        issues_limited=snapshot.issues_limited,
        recent_issues=snapshot.recent_issues,
    )


def contributors_envelope(
    view: ContributorsView,
    *,
    login: str | None = None,
    recent_limit: int = _RECENT_PULLS_DEFAULT_LIMIT,
) -> ContributorsEnvelope:
    """Build the canonical ``GET /api/plugin/github/contributors`` envelope from disk."""
    snapshot = read_contributors_snapshot(view.repository, login=login, recent_limit=recent_limit)
    return build_contributors_envelope(view, snapshot)


def envelope_etag(envelope: ContributorsEnvelope) -> str:
    """Scoped ETag over the serialized envelope."""
    digest = hashlib.sha256(
        json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return build_scoped_etag(f"contributors-{digest[:32]}")


def start_refresh(
    view: ContributorsView, ask: ContributorsRefreshRequest, *, wanted: bool
) -> Literal["started", "joined", "not_due", "too_many"]:
    """Start or join the single-flight contributor refresh job in the coordinator."""
    repository, coordinator = view.repository, view.coordinator
    assert repository is not None and coordinator is not None
    if not ask.sample_oids and not ask.logins and not wanted:
        return "not_due"
    is_targeted = ask.is_targeted_login
    key = (
        contributors_login_job_key(repository.source, ask.logins[0])
        if is_targeted
        else contributors_job_key(repository.source)
    )
    if coordinator.running(key):
        return "joined"
    if not wanted:
        return "not_due"
    if is_targeted:
        live = _prune_live_login_keys(coordinator, repository.source)
        if len(live) >= MAX_CONTRIBUTOR_LOGIN_JOBS:
            return "too_many"
    slot = coordinator.selected_pulse_slot() if ask.bypasses_floor else coordinator.pulse_slot()
    started = coordinator.start(
        key,
        partial(
            refresh_contributors,
            repository,
            sample_oids=ask.sample_oids,
            logins=ask.logins,
            retry=ask.retry,
            speculative=ask.speculative,
            selected=ask.selected,
            slot=slot,
        ),
        network=False,
    )
    if started == "started" and is_targeted:
        task = coordinator.job(key)
        if task is not None:
            _ACTIVE_LOGIN_KEYS.setdefault(coordinator, {}).setdefault(repository.source, {})[
                key
            ] = task
            coord_ref = weakref.ref(coordinator)

            def _on_done(
                done: asyncio.Task[None],
                *,
                ref: weakref.ReferenceType[RefreshCoordinator] = coord_ref,
                src: str = repository.source,
                job_key: str = key,
            ) -> None:
                live_coord = ref()
                if live_coord is not None:
                    _release_login_key(live_coord, src, job_key, done)

            task.add_done_callback(_on_done)
    return started


__all__ = [
    "ABSENT_COMMIT_FRESH_FOR_S",
    "CONTRIBUTORS_ROUTE",
    "MAX_CONTRIBUTORS_REFRESH_REQUEST_BYTES",
    "MAX_CONTRIBUTOR_LOGIN_JOBS",
    "CommitAttributionWrite",
    "ContributorProfile",
    "ContributorsEnvelope",
    "ContributorsQuery",
    "ContributorsRefreshRequest",
    "ContributorsRequestError",
    "ContributorsSnapshot",
    "ContributorsView",
    "SafeHttpUrl",
    "build_commit_profiles_query",
    "build_contributors_envelope",
    "build_user_profiles_query",
    "compute_contributors_revision",
    "compute_profile_revision",
    "contributors_envelope",
    "contributors_job_key",
    "contributors_login_job_key",
    "contributors_refresh_request",
    "contributors_view",
    "envelope_etag",
    "filter_due_targets",
    "forget",
    "git_id_from_email_hash",
    "hash_email",
    "last_refresh",
    "parse_commit_profiles",
    "parse_contributors_query",
    "parse_user_profile",
    "parse_user_profiles",
    "publish_contributors",
    "read_contributors_snapshot",
    "refresh_contributors",
    "refresh_hold",
    "refresh_verdict",
    "refresh_wanted",
    "start_refresh",
]
