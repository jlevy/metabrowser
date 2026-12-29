"""Cached GitHub repository standing and recent release summaries (``RepoPulseMeta``).

One 1-point GraphQL query (``RepoPulseMeta``) fetches the repository's standing metadata
(stars, forks, watchers, visibility, archived/template/fork/parent, description,
homepage URL, license, topics, exact open issue and pull-request counts, default branch
commit and CI rollup state, latest release, and recent releases) into the ``repo_metadata``
table of the unified per-source WAL database, the catalog of this build's provider store
(:func:`~metabrowser.cache.paths.source_pulls_catalog`). Oversized release descriptions
(``>= 4096`` JSON-escaped UTF-8 bytes) spill their full text to Tier 2
:class:`~metabrowser.cache.provider_blobs.ProviderBlobStore` under
``kind="release-notes"``, reader-scoped ``entity_key="<reader>:release-<safe_id>"``,
committed atomically pointer-last inside the same SQLite ``BEGIN IMMEDIATE`` transaction
(pruning retired or shrunk release-notes rows for that reader) while keeping a compact
excerpt inline in ``repo_metadata``.

``GET /api/plugin/github/repo-metadata`` reads strictly from disk/memory with zero
filesystem side effects and never calls ``gh``. ``POST /api/plugin/github/repo-metadata-refresh``
starts or joins a single-flight refresh behind :class:`~metabrowser.mirror_refresh.RefreshCoordinator`
and :mod:`.gh_budget`, honoring shared :func:`.repository_snapshot.rate_hold` and preserving
last-known-good metadata on failure.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal, TypedDict
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from metabrowser.builtin_plugins.github import (
    gh_budget,
    provider_format,
    pull_list,
    pull_list_route,
)
from metabrowser.builtin_plugins.github.avatars import avatar_url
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
from metabrowser.builtin_plugins.github.pull_catalog import (
    catalog_blob_store,
    catalog_read_v5,
    catalog_read_v7,
    catalog_write_tx,
    read_catalog,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PullRefreshStamp,
    cut_escaped,
    escaped_size,
    note_refresh_outcome,
    parse_refresh_stamp_json,
)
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
from metabrowser.builtin_plugins.github.repository_snapshot import (
    remaining_freshness as snapshot_freshness,
)
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import source_pulls_blobs
from metabrowser.cache.provider_blobs import (
    BlobMeta,
    StagedBlob,
    blob_is_referenced,
    blob_still_staged,
    select_blob_meta,
    stat_blob_mtime_ns,
    unlink_unreferenced_blob_best_effort,
    upsert_blob_meta,
)
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import RefreshCoordinator, refresh_coordinator
from metabrowser.objects.common import (
    Actor,
    CommitSha,
    IssueTypeSummary,
    MilestoneSummary,
    UtcTimestamp,
    format_utc_timestamp,
)

REPO_METADATA_ROUTE: Final = "/api/plugin/github/repo-metadata"
# Matches repository-wide optional snapshot TTLs (``pull_labels.LABEL_FRESHNESS_S`` and
# ``pull_stacks.STACK_FRESHNESS_S``): repository standing metadata changes slowly and a
# reader's explicit retry still refreshes immediately when no rate-limit hold applies.
REPO_METADATA_FRESH_FOR_S: Final = 300.0
# Matches the GraphQL query bounds ``releases(first: 10)``, ``repositoryTopics(first: 20)``,
# ``issueTypes(first: 20)``, and ``milestones(first: 20, states: OPEN)``.
REPO_METADATA_MAX_RELEASES: Final = 10
REPO_METADATA_MAX_TOPICS: Final = 20
REPO_METADATA_MAX_ISSUE_TYPES: Final = 20
REPO_METADATA_MAX_MILESTONES: Final = 20
# Model 3 hybrid blob spillover threshold (spec: 4-16 KiB). Release descriptions at or
# above 4 KiB (JSON-escaped UTF-8 bytes) spill their full text into ProviderBlobStore so
# the SQLite row stays well below ``pull_catalog._CATALOG_VALUE_MAX_BYTES`` (160 KiB) even
# with 10 verbose, heavily escaped releases.
REPO_METADATA_INLINE_RELEASE_NOTES_BYTES: Final = 4096
# Compact excerpt retained inline in ``repo_metadata`` when a release's notes spill.
REPO_METADATA_EXCERPT_BYTES: Final = 512
# Hard cap on one spilled release-notes description (JSON-escaped UTF-8 bytes; GitHub caps
# release bodies at 125,000 chars).
REPO_METADATA_MAX_RELEASE_NOTES_BYTES: Final = 256 * 1024
# Shared write/read byte cap on one serialized ``ReleaseNotesBlob`` JSON file (description
# budget plus 4 KiB JSON wrapper headroom for ``schema_version``, ``release_id``, ``tag_name``,
# and ``truncated``).
RELEASE_NOTES_BLOB_MAX_BYTES: Final = REPO_METADATA_MAX_RELEASE_NOTES_BYTES + 4096
_RELEASE_NOTES_BLOB_MAX_BYTES: Final = RELEASE_NOTES_BLOB_MAX_BYTES
# Hard cap on the serialized ``repo_metadata.payload_json`` column (leaves headroom under
# ``pull_catalog._CATALOG_VALUE_MAX_BYTES = 160 * 1024``).
REPO_METADATA_MAX_PAYLOAD_BYTES: Final = 128 * 1024
# Text field bounds for single-row repository metadata (JSON-escaped UTF-8 bytes).
_MAX_DESCRIPTION_BYTES: Final = 4096
_MAX_TITLE_BYTES: Final = 512
_MAX_URL_LENGTH: Final = 2048
_MAX_TOPIC_LENGTH: Final = 128
_MAX_LICENSE_SPDX_BYTES: Final = 128
_COMMIT_MAX_ATTEMPTS: Final = 4

RELEASE_NOTES_BLOB_KIND: Final = "release-notes"
RELEASE_NOTES_OWNER_METADATA: Final = "repo_metadata"
RELEASE_NOTES_OWNER_RELEASES: Final = "repo_releases"
REPO_METADATA_SCHEMA_VERSION: Final = provider_format.REPO_METADATA_SCHEMA_VERSION

_COMMIT_SHA_RE: Final = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
_SAFE_ID_RE: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAFE_BLOB_KEY_RE: Final = re.compile(r"^release-[A-Za-z0-9_-]{1,64}$")
_ISSUE_TYPE_COLOR_RE: Final = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_MILESTONE_STATES: Final[dict[str, Literal["open", "closed"]]] = {
    "OPEN": "open",
    "CLOSED": "closed",
}
_CI_STATES: Final[dict[str, Literal["success", "failure", "pending", "error", "expected"]]] = {
    "SUCCESS": "success",
    "FAILURE": "failure",
    "PENDING": "pending",
    "ERROR": "error",
    "EXPECTED": "expected",
}
_VISIBILITIES: Final[dict[str, Literal["public", "private", "internal"]]] = {
    "PUBLIC": "public",
    "PRIVATE": "private",
    "INTERNAL": "internal",
}

REPO_PULSE_META_QUERY: Final = """\
query RepoPulseMeta($owner: String!, $name: String!) {
  rateLimit { cost }
  viewer { login }
  repository(owner: $owner, name: $name) {
    id
    nameWithOwner
    description
    homepageUrl
    url
    visibility
    isPrivate
    isArchived
    isTemplate
    isFork
    hasIssuesEnabled
    parent { nameWithOwner url }
    stargazerCount
    forkCount
    watchers { totalCount }
    licenseInfo { spdxId key name }
    repositoryTopics(first: 20) { nodes { topic { name } } }
    issueTypes(first: 20) { nodes { name color description } }
    milestones(first: 20, states: OPEN) {
      totalCount
      nodes {
        number
        title
        state
        dueOn
        openIssues: issues(states: OPEN) { totalCount }
        closedIssues: issues(states: CLOSED) { totalCount }
      }
    }
    openIssues: issues(states: OPEN) { totalCount }
    openPullRequests: pullRequests(states: OPEN) { totalCount }
    defaultBranchRef {
      name
      target {
        ... on Commit {
          oid
          committedDate
          statusCheckRollup { state }
        }
      }
    }
    latestRelease {
      id
      tagName
      name
      isPrerelease
      isDraft
      publishedAt
      url
      author { login avatarUrl(size: 40) }
    }
    releases(first: 10, orderBy: { field: CREATED_AT, direction: DESC }) {
      totalCount
      nodes {
        id
        tagName
        name
        isPrerelease
        isDraft
        publishedAt
        url
        description
        author { login avatarUrl(size: 40) }
      }
    }
  }
}
"""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RepositoryParent(_Model):
    """Upstream repository when this repository is a fork."""

    name: str = Field(min_length=1, max_length=256)
    url: str | None = None


class RepositoryLicense(_Model):
    """Repository license summary from GitHub's ``licenseInfo``."""

    spdx_id: str | None = Field(default=None, max_length=_MAX_LICENSE_SPDX_BYTES)
    name: str = Field(min_length=1, max_length=256)


class ReleaseSummary(_Model):
    """Canonical ``release`` object summary carried by ``repo-metadata``."""

    type: Literal["release"] = "release"
    id: str = Field(min_length=1, max_length=128)
    href: str = Field(min_length=1, max_length=_MAX_URL_LENGTH)
    title: str = Field(min_length=1, max_length=_MAX_TITLE_BYTES)
    updated_at: UtcTimestamp | None = None
    actor: Actor | None = None
    tag_name: str = Field(min_length=1, max_length=256)
    is_prerelease: StrictBool = False
    is_draft: StrictBool = False
    published_at: UtcTimestamp | None = None
    url: str | None = None
    notes_excerpt: str | None = None
    notes_blob_key: str | None = None


class RepositoryStanding(_Model):
    """Provider-supplied standing facet for ``{type: "repository", id: "root"}``."""

    stars: int = Field(ge=0)
    forks: int = Field(ge=0)
    watchers: int = Field(ge=0)
    visibility: Literal["public", "private", "internal"]
    is_private: StrictBool
    is_archived: StrictBool
    is_template: StrictBool
    is_fork: StrictBool
    has_issues_enabled: StrictBool = True
    parent: RepositoryParent | None = None
    description: str | None = None
    homepage_url: str | None = None
    license: RepositoryLicense | None = None
    topics: tuple[str, ...] = Field(default=(), max_length=REPO_METADATA_MAX_TOPICS)
    issue_types: tuple[IssueTypeSummary, ...] = Field(
        default=(), max_length=REPO_METADATA_MAX_ISSUE_TYPES
    )
    milestones: tuple[MilestoneSummary, ...] = Field(
        default=(), max_length=REPO_METADATA_MAX_MILESTONES
    )
    milestones_total: int = Field(default=0, ge=0)
    open_issues: int = Field(ge=0)
    open_pull_requests: int = Field(ge=0)
    default_branch: str | None = None
    default_branch_head_oid: CommitSha | None = None
    default_branch_ci_state: (
        Literal["success", "failure", "pending", "error", "expected"] | None
    ) = None
    latest_release: ReleaseSummary | None = None
    releases_total: int = Field(ge=0)


class RepositoryMetadataObject(_Model):
    """Canonical ``repository`` object carrying the ``standing`` facet."""

    type: Literal["repository"] = "repository"
    id: Literal["root"] = "root"
    href: Literal["/view/"] = "/view/"
    title: str = Field(min_length=1, max_length=256)
    updated_at: UtcTimestamp | None = None
    actor: Actor | None = None
    url: str | None = None
    standing: RepositoryStanding


class RepoMetadataPayload(_Model):
    """Serialized JSON payload persisted in ``repo_metadata.payload_json``."""

    schema_version: Literal[1] = REPO_METADATA_SCHEMA_VERSION
    fetched_at: UtcTimestamp
    repository: RepositoryMetadataObject
    releases: tuple[ReleaseSummary, ...] = Field(default=(), max_length=REPO_METADATA_MAX_RELEASES)
    releases_total: int = Field(ge=0)


class ReleaseNotesBlob(_Model):
    """Tier 2 ``ProviderBlobStore`` payload for oversized release descriptions."""

    schema_version: Literal[1] = 1
    release_id: str = Field(min_length=1, max_length=128)
    tag_name: str = Field(min_length=1, max_length=256)
    description: str
    truncated: StrictBool = False


@dataclass(frozen=True, slots=True)
class RepoMetadataRecord:
    """One persisted row from ``repo_metadata``, decoded and validated."""

    reader: str
    source: str
    revision: str
    payload: RepoMetadataPayload | None
    last_refresh: PullRefreshStamp
    observed_at: str


class RepoMetadataEnvelope(TypedDict):
    state: Literal["current", "stale", "absent", "not_github"]
    reason: str | None
    freshness: Literal["current", "stale", "absent"]
    source: str | None
    reader: str | None
    fetched_at: str | None
    fresh_for_s: float
    revision: str | None
    refreshing: bool
    hold: RefreshHold | None
    last_refresh: dict[str, Any] | None
    repository: dict[str, Any] | None
    releases: list[dict[str, Any]]
    releases_total: int | None


@dataclass(frozen=True, slots=True)
class RepoMetadataView:
    repository: ListedRepository | None
    coordinator: RefreshCoordinator | None
    refreshing: bool


# A refused cache write still backs off in this process (:class:`.Unwritten`).
_UNWRITTEN: Final = Unwritten()


def _clear_caches_for_source(home: str, _slug: str) -> None:
    _UNWRITTEN.clear_home(home)


def forget() -> None:
    """Forget every unwritten outcome remembered by this process; for tests."""
    _UNWRITTEN.clear()


def repo_metadata_job_key(source: str) -> str:
    """The refresh coordinator key for a repository's metadata snapshot."""
    return f"{source}:repo-metadata"


def safe_http_url(value: object) -> str | None:
    """Validate an external HTTP(S) URL strictly; strip unsafe or malformed schemes to ``None``."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > _MAX_URL_LENGTH or escaped_size(text) > _MAX_URL_LENGTH:
        return None
    if any(ord(ch) < 33 or ord(ch) == 127 or ch == "\\" for ch in text):
        return None
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except ValueError:
        return None
    if port == 0:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if not text.startswith(f"{scheme}:"):
        return scheme + text[len(scheme) :]
    return text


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


def _non_negative_int(value: object) -> int:
    if type(value) is not int or value < 0:
        raise UnreadableItemError
    return value


def _strict_bool(value: object) -> bool:
    if type(value) is not bool:
        raise UnreadableItemError
    return value


def _optional_text(value: object, max_bytes: int) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return cut_escaped(stripped, max_bytes)[0]


def _safe_release_id(raw_id: object, tag_name: str) -> str:
    if isinstance(raw_id, str) and _SAFE_ID_RE.fullmatch(raw_id):
        return raw_id
    seed = raw_id if isinstance(raw_id, str) and raw_id else tag_name
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def release_notes_entity_key(reader: str, blob_key: str) -> str:
    """Build the reader-scoped ``blob_meta.entity_key`` for one spilled release-notes blob."""
    if not reader or not _SAFE_BLOB_KEY_RE.fullmatch(blob_key):
        raise ValueError("invalid reader or release-notes blob key")
    return f"{reader}:{blob_key}"


def release_notes_owners(meta_json: str) -> set[str]:
    """Decode owner tags from ``blob_meta.meta_json`` (legacy ``{}`` defaults to ``repo_metadata``)."""
    try:
        raw = json.loads(meta_json)
    except ValueError:
        return {RELEASE_NOTES_OWNER_METADATA}
    if isinstance(raw, dict):
        owners = raw.get("owners")
        if isinstance(owners, list) and all(isinstance(item, str) and item for item in owners):
            return set(owners)
    return {RELEASE_NOTES_OWNER_METADATA}


def encode_release_notes_owners(owners: set[str]) -> str:
    """Encode sorted owner tags into ``blob_meta.meta_json``."""
    return json.dumps({"owners": sorted(owners)}, separators=(",", ":"))


def _parse_actor(raw: object) -> Actor | None:
    if not isinstance(raw, Mapping):
        return None
    login = login_of(raw)
    if login is None:
        return None
    avatar = avatar_url(raw.get("avatarUrl"))
    is_bot = login.endswith("[bot]") or (avatar is not None and "/in/" in avatar)
    return Actor(
        name=login,
        login=login,
        avatar_url=avatar,
        is_bot=is_bot,
        contributor_id=f"gh:{login}",
    )


def _parse_release(
    raw: object,
    *,
    allow_spill: bool,
    spilled: list[tuple[str, bytes]],
) -> ReleaseSummary | None:
    if not isinstance(raw, Mapping):
        return None
    raw_tag = raw.get("tagName")
    if not isinstance(raw_tag, str) or not raw_tag.strip():
        return None
    tag_name = cut_escaped(raw_tag.strip(), 256)[0]
    release_id = _safe_release_id(raw.get("id"), tag_name)
    raw_name = raw.get("name")
    title = (
        cut_escaped(raw_name.strip(), _MAX_TITLE_BYTES)[0]
        if isinstance(raw_name, str) and raw_name.strip()
        else tag_name
    )
    published_at = _normalize_timestamp(raw.get("publishedAt"))
    url = safe_http_url(raw.get("url"))
    href = url if url is not None else "/view/"
    is_prerelease = raw.get("isPrerelease") is True
    is_draft = raw.get("isDraft") is True
    actor = _parse_actor(raw.get("author"))

    notes_excerpt: str | None = None
    notes_blob_key: str | None = None
    raw_description = raw.get("description")
    if isinstance(raw_description, str) and raw_description.strip():
        if (
            allow_spill
            and escaped_size(raw_description) >= REPO_METADATA_INLINE_RELEASE_NOTES_BYTES
        ):
            body, was_cut = cut_escaped(raw_description, REPO_METADATA_MAX_RELEASE_NOTES_BYTES)
            notes_excerpt = cut_escaped(raw_description, REPO_METADATA_EXCERPT_BYTES)[0]
            notes_blob_key = f"release-{release_id}"
            blob = ReleaseNotesBlob(
                release_id=release_id,
                tag_name=tag_name,
                description=body,
                truncated=was_cut,
            )
            blob_bytes = blob.model_dump_json().encode("utf-8")
            if len(blob_bytes) > _RELEASE_NOTES_BLOB_MAX_BYTES:
                raise ValueError("release notes blob exceeds its cache bound")
            spilled.append((notes_blob_key, blob_bytes))
        else:
            notes_excerpt = cut_escaped(
                raw_description, REPO_METADATA_INLINE_RELEASE_NOTES_BYTES - 1
            )[0]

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


def compute_content_revision(
    repository: RepositoryMetadataObject,
    releases: Sequence[ReleaseSummary],
    releases_total: int,
    spilled_notes: Sequence[tuple[str, bytes]] = (),
) -> str:
    """Deterministic SHA-256 hex digest of normalized metadata content (excluding fetch times)."""
    spilled_digests = {
        blob_key: hashlib.sha256(blob_bytes).hexdigest()
        for blob_key, blob_bytes in sorted(spilled_notes, key=lambda pair: pair[0])
    }
    canonical = {
        "repository": repository.model_dump(mode="json"),
        "releases": [release.model_dump(mode="json") for release in releases],
        "releases_total": releases_total,
        "spilled_notes": spilled_digests,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def parse_repo_pulse_meta(
    data: Mapping[str, Any],
    *,
    expected_login: str,
    fetched_at: str,
    repository_id: str | None = None,
) -> tuple[RepoMetadataPayload, str, list[tuple[str, bytes]]]:
    """Validate and project a ``RepoPulseMeta`` GraphQL ``data`` payload."""
    viewer = login_of(data.get("viewer"))
    if viewer is None:
        raise UnreadableItemError
    if viewer != expected_login:
        invalidate_account_cache()
        raise PullDataError(
            "account_changed",
            "GitHub account changed while reading repository metadata",
        )
    raw_repo = data.get("repository")
    if raw_repo is None:
        raise PullDataError("not_found_or_private", "GitHub has no readable repository here")
    repo = as_dict(raw_repo)
    if not asked_repository(repo, repository_id):
        raise UnreadableItemError

    name_with_owner = repo.get("nameWithOwner")
    if not isinstance(name_with_owner, str) or not name_with_owner.strip():
        raise UnreadableItemError
    title = cut_escaped(name_with_owner.strip(), 256)[0]

    is_private = _strict_bool(repo.get("isPrivate"))
    is_archived = _strict_bool(repo.get("isArchived"))
    is_template = _strict_bool(repo.get("isTemplate"))
    is_fork = _strict_bool(repo.get("isFork"))
    raw_has_issues = repo.get("hasIssuesEnabled")
    has_issues_enabled = True if raw_has_issues is None else _strict_bool(raw_has_issues)
    raw_visibility = repo.get("visibility")
    visibility: Literal["public", "private", "internal"] = (
        _VISIBILITIES[raw_visibility]
        if isinstance(raw_visibility, str) and raw_visibility in _VISIBILITIES
        else ("private" if is_private else "public")
    )

    parent: RepositoryParent | None = None
    raw_parent = repo.get("parent")
    if isinstance(raw_parent, Mapping):
        parent_name = raw_parent.get("nameWithOwner")
        if isinstance(parent_name, str) and parent_name.strip():
            parent = RepositoryParent(
                name=cut_escaped(parent_name.strip(), 256)[0],
                url=safe_http_url(raw_parent.get("url")),
            )

    stars = _non_negative_int(repo.get("stargazerCount"))
    forks = _non_negative_int(repo.get("forkCount"))
    watchers = _non_negative_int(as_dict(repo.get("watchers")).get("totalCount"))
    open_issues = _non_negative_int(as_dict(repo.get("openIssues")).get("totalCount"))
    open_pull_requests = _non_negative_int(as_dict(repo.get("openPullRequests")).get("totalCount"))

    license_obj: RepositoryLicense | None = None
    raw_license = repo.get("licenseInfo")
    if isinstance(raw_license, Mapping):
        raw_spdx = raw_license.get("spdxId")
        spdx_id = (
            cut_escaped(raw_spdx.strip(), _MAX_LICENSE_SPDX_BYTES)[0]
            if isinstance(raw_spdx, str) and raw_spdx.strip()
            else None
        )
        raw_lic_name = raw_license.get("name")
        lic_name = (
            raw_lic_name.strip() if isinstance(raw_lic_name, str) and raw_lic_name.strip() else None
        )
        raw_key = raw_license.get("key")
        key_fallback = raw_key.strip() if isinstance(raw_key, str) and raw_key.strip() else None
        final_name = lic_name or spdx_id or key_fallback
        if final_name is not None:
            license_obj = RepositoryLicense(
                spdx_id=spdx_id,
                name=cut_escaped(final_name, 256)[0],
            )

    topics: list[str] = []
    seen_topics: set[str] = set()
    raw_topics = repo.get("repositoryTopics")
    if isinstance(raw_topics, Mapping):
        topic_nodes = raw_topics.get("nodes")
        if isinstance(topic_nodes, list):
            for node in topic_nodes:
                if len(topics) >= REPO_METADATA_MAX_TOPICS:
                    break
                if not isinstance(node, Mapping):
                    continue
                topic = node.get("topic")
                if not isinstance(topic, Mapping):
                    continue
                topic_name = topic.get("name")
                if isinstance(topic_name, str):
                    cleaned = topic_name.strip()
                    if (
                        cleaned
                        and len(cleaned) <= _MAX_TOPIC_LENGTH
                        and escaped_size(cleaned) <= _MAX_TOPIC_LENGTH
                        and cleaned not in seen_topics
                    ):
                        seen_topics.add(cleaned)
                        topics.append(cleaned)

    issue_types: list[IssueTypeSummary] = []
    seen_issue_types: set[str] = set()
    raw_issue_types = repo.get("issueTypes")
    if isinstance(raw_issue_types, Mapping):
        type_nodes = raw_issue_types.get("nodes")
        if isinstance(type_nodes, list):
            for node in type_nodes:
                if len(issue_types) >= REPO_METADATA_MAX_ISSUE_TYPES:
                    break
                if not isinstance(node, Mapping):
                    continue
                raw_type_name = node.get("name")
                if not isinstance(raw_type_name, str) or not raw_type_name.strip():
                    continue
                type_name = cut_escaped(raw_type_name.strip(), 128)[0]
                type_key = type_name.casefold()
                if type_key in seen_issue_types:
                    continue
                seen_issue_types.add(type_key)
                raw_color = node.get("color")
                type_color: str | None = None
                if isinstance(raw_color, str):
                    candidate = raw_color.strip().lower()
                    if _ISSUE_TYPE_COLOR_RE.fullmatch(candidate):
                        type_color = candidate
                issue_types.append(
                    IssueTypeSummary(
                        name=type_name,
                        color=type_color,
                        description=_optional_text(node.get("description"), 512),
                    )
                )

    milestones: list[MilestoneSummary] = []
    seen_milestones: set[int] = set()
    milestones_total = 0
    raw_milestones = repo.get("milestones")
    if isinstance(raw_milestones, Mapping):
        raw_total = raw_milestones.get("totalCount")
        if raw_total is not None:
            milestones_total = _non_negative_int(raw_total)
        milestone_nodes = raw_milestones.get("nodes")
        if isinstance(milestone_nodes, list):
            for node in milestone_nodes:
                if len(milestones) >= REPO_METADATA_MAX_MILESTONES:
                    break
                if not isinstance(node, Mapping):
                    continue
                raw_num = node.get("number")
                raw_ms_title = node.get("title")
                raw_ms_state = node.get("state")
                if (
                    type(raw_num) is not int
                    or raw_num < 1
                    or raw_num in seen_milestones
                    or not isinstance(raw_ms_title, str)
                    or not raw_ms_title.strip()
                    or not isinstance(raw_ms_state, str)
                    or raw_ms_state.upper() not in _MILESTONE_STATES
                ):
                    continue
                seen_milestones.add(raw_num)
                raw_open = node.get("openIssues")
                raw_closed = node.get("closedIssues")
                ms_open = (
                    raw_open.get("totalCount")
                    if isinstance(raw_open, Mapping)
                    and type(raw_open.get("totalCount")) is int
                    and raw_open["totalCount"] >= 0
                    else None
                )
                ms_closed = (
                    raw_closed.get("totalCount")
                    if isinstance(raw_closed, Mapping)
                    and type(raw_closed.get("totalCount")) is int
                    and raw_closed["totalCount"] >= 0
                    else None
                )
                milestones.append(
                    MilestoneSummary(
                        number=raw_num,
                        title=cut_escaped(raw_ms_title.strip(), 256)[0],
                        state=_MILESTONE_STATES[raw_ms_state.upper()],
                        due_on=_normalize_timestamp(node.get("dueOn")),
                        open_issues=ms_open,
                        closed_issues=ms_closed,
                    )
                )

    default_branch: str | None = None
    default_branch_head_oid: str | None = None
    default_branch_ci_state: (
        Literal["success", "failure", "pending", "error", "expected"] | None
    ) = None
    default_branch_committed_at: str | None = None
    raw_branch = repo.get("defaultBranchRef")
    if isinstance(raw_branch, Mapping):
        raw_branch_name = raw_branch.get("name")
        if isinstance(raw_branch_name, str) and raw_branch_name.strip():
            default_branch = cut_escaped(raw_branch_name.strip(), 256)[0]
        raw_target = raw_branch.get("target")
        if isinstance(raw_target, Mapping):
            raw_oid = raw_target.get("oid")
            if isinstance(raw_oid, str):
                candidate_oid = raw_oid.lower()
                if _COMMIT_SHA_RE.fullmatch(candidate_oid):
                    default_branch_head_oid = candidate_oid
            default_branch_committed_at = _normalize_timestamp(raw_target.get("committedDate"))
            raw_rollup = raw_target.get("statusCheckRollup")
            if isinstance(raw_rollup, Mapping):
                raw_state = raw_rollup.get("state")
                if isinstance(raw_state, str) and raw_state in _CI_STATES:
                    default_branch_ci_state = _CI_STATES[raw_state]

    spilled_notes: list[tuple[str, bytes]] = []
    releases: list[ReleaseSummary] = []
    releases_by_id: dict[str, ReleaseSummary] = {}
    raw_releases = repo.get("releases")
    releases_total = 0
    if isinstance(raw_releases, Mapping):
        releases_total = _non_negative_int(raw_releases.get("totalCount"))
        nodes = raw_releases.get("nodes")
        if isinstance(nodes, list):
            for node in nodes:
                if len(releases) >= REPO_METADATA_MAX_RELEASES:
                    break
                parsed_release = _parse_release(node, allow_spill=True, spilled=spilled_notes)
                if parsed_release is not None:
                    releases.append(parsed_release)
                    releases_by_id.setdefault(parsed_release.id, parsed_release)

    latest_release: ReleaseSummary | None = None
    raw_latest = repo.get("latestRelease")
    if isinstance(raw_latest, Mapping):
        parsed_latest = _parse_release(raw_latest, allow_spill=False, spilled=[])
        if parsed_latest is not None:
            matched = releases_by_id.get(parsed_latest.id)
            latest_release = matched if matched is not None else parsed_latest

    repo_updated_at = default_branch_committed_at or (
        latest_release.published_at if latest_release is not None else None
    )
    standing = RepositoryStanding(
        stars=stars,
        forks=forks,
        watchers=watchers,
        visibility=visibility,
        is_private=is_private,
        is_archived=is_archived,
        is_template=is_template,
        is_fork=is_fork,
        has_issues_enabled=has_issues_enabled,
        parent=parent,
        description=_optional_text(repo.get("description"), _MAX_DESCRIPTION_BYTES),
        homepage_url=safe_http_url(repo.get("homepageUrl")),
        license=license_obj,
        topics=tuple(topics),
        issue_types=tuple(issue_types),
        milestones=tuple(milestones),
        milestones_total=milestones_total,
        open_issues=open_issues,
        open_pull_requests=open_pull_requests,
        default_branch=default_branch,
        default_branch_head_oid=default_branch_head_oid,
        default_branch_ci_state=default_branch_ci_state,
        latest_release=latest_release,
        releases_total=releases_total,
    )
    repository_obj = RepositoryMetadataObject(
        title=title,
        updated_at=repo_updated_at,
        url=safe_http_url(repo.get("url")),
        standing=standing,
    )
    releases_tuple = tuple(releases)
    deduped_spilled = list(dict(spilled_notes).items())
    revision = compute_content_revision(
        repository_obj, releases_tuple, releases_total, deduped_spilled
    )
    payload = RepoMetadataPayload(
        fetched_at=fetched_at,
        repository=repository_obj,
        releases=releases_tuple,
        releases_total=releases_total,
    )
    return payload, revision, deduped_spilled


# ── SQLite WAL storage and Model 3 blob spillover ─────────────────────────────


def _decode_row(row: tuple[object, ...] | None, *, source: str) -> RepoMetadataRecord | None:
    if row is None:
        return None
    reader, row_source, revision, payload_json, stamp_json, observed_at = row
    if (
        not isinstance(reader, str)
        or not isinstance(row_source, str)
        or row_source != source
        or not isinstance(revision, str)
        or not isinstance(payload_json, str)
        or not isinstance(stamp_json, str)
        or not isinstance(observed_at, str)
    ):
        return None
    from metabrowser.builtin_plugins.github.pull_record import parse_refresh_stamp_json

    try:
        stamp = parse_refresh_stamp_json(stamp_json)
    except ValueError:
        return None
    payload: RepoMetadataPayload | None = None
    if payload_json:
        if len(payload_json.encode("utf-8")) > REPO_METADATA_MAX_PAYLOAD_BYTES:
            return None
        try:
            payload = RepoMetadataPayload.model_validate_json(payload_json)
        except ValueError:
            payload = None
    return RepoMetadataRecord(
        reader=reader,
        source=row_source,
        revision=revision if payload is not None else "",
        payload=payload,
        last_refresh=stamp,
        observed_at=observed_at,
    )


def _select_row_by_reader(
    db: sqlite3.Connection, *, reader: str, source: str
) -> tuple[str, str, str, str, str, str] | None:
    row = db.execute(
        "SELECT reader, source, revision, payload_json, stamp_json, observed_at "
        "FROM repo_metadata WHERE reader = ? AND source = ?",
        (reader, source),
    ).fetchone()
    if row is None:
        return None
    return (str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4]), str(row[5]))


def _select_latest_row(
    db: sqlite3.Connection, *, source: str
) -> tuple[str, str, str, str, str, str] | None:
    row = db.execute(
        "SELECT reader, source, revision, payload_json, stamp_json, observed_at "
        "FROM repo_metadata WHERE source = ? ORDER BY observed_at DESC, rowid DESC LIMIT 1",
        (source,),
    ).fetchone()
    if row is None:
        return None
    return (str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4]), str(row[5]))


def read_repo_metadata(
    home: Path,
    slug: str,
    source: str,
    *,
    reader: str | None = None,
) -> RepoMetadataRecord | None:
    """Read one ``repo_metadata`` row strictly read-only with zero filesystem side effects."""

    def query(db: sqlite3.Connection) -> tuple[object, ...] | None:
        if reader is not None:
            return db.execute(
                "SELECT reader, source, revision, payload_json, stamp_json, observed_at "
                "FROM repo_metadata WHERE reader = ? AND source = ?",
                (reader, source),
            ).fetchone()
        return db.execute(
            "SELECT reader, source, revision, payload_json, stamp_json, observed_at "
            "FROM repo_metadata WHERE source = ? ORDER BY observed_at DESC, rowid DESC LIMIT 1",
            (source,),
        ).fetchone()

    raw = catalog_read_v7(home, slug, query, default=None)
    return _decode_row(raw, source=source)


def cached_has_issues_enabled(
    home: Path,
    slug: str,
    source: str,
    *,
    reader: str | None = None,
) -> bool | None:
    """Return cached ``has_issues_enabled`` with zero disk side effects, or ``None`` if uncached."""
    record = read_repo_metadata(home, slug, source, reader=reader)
    if record is None or record.payload is None:
        return None
    stamp = last_refresh(home, source, record)
    if stamp is not None and stamp.reader is not None and stamp.reader != record.reader:
        return None
    return bool(record.payload.repository.standing.has_issues_enabled)


def read_release_notes(
    home: Path, slug: str, blob_key: str, *, reader: str
) -> ReleaseNotesBlob | None:
    """Read spilled release notes for *reader* from Tier 2 ``ProviderBlobStore`` with zero side effects."""
    if not reader or not _SAFE_BLOB_KEY_RE.fullmatch(blob_key):
        return None
    entity_key = release_notes_entity_key(reader, blob_key)
    found = catalog_blob_store(home, slug).read_bytes(
        RELEASE_NOTES_BLOB_KIND,
        entity_key,
        max_bytes=_RELEASE_NOTES_BLOB_MAX_BYTES,
        shared="refuse",
    )
    if found.status != "ok" or found.data is None or found.meta is None:
        return None
    if found.meta.reader != reader:
        return None
    try:
        return ReleaseNotesBlob.model_validate_json(found.data)
    except (ValueError, ValidationError):
        return None


def last_refresh(
    home: Path, source: str, record: RepoMetadataRecord | None
) -> PullRefreshStamp | None:
    durable = record.last_refresh if record is not None else None
    return _UNWRITTEN.last_refresh(home, source, durable)


def remaining_freshness(stamp: PullRefreshStamp | None) -> float:
    if stamp is not None and gh_budget.network_error_recovered(stamp.outcome, stamp.at):
        return 0.0
    return snapshot_freshness(stamp, REPO_METADATA_FRESH_FOR_S)


def _rate_hold(repository: ListedRepository) -> PullRefreshStamp | None:
    now = pull_list.utc_now()
    record = read_repo_metadata(repository.home, repository.slug, repository.source)
    candidates: list[PullRefreshStamp] = []
    if (
        local := rate_hold(repository, last_refresh(repository.home, repository.source, record))
    ) is not None:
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
    if not candidates:
        return None
    return max(candidates, key=lambda stamp: stamp.reset_at or "")


def refresh_verdict(repository: ListedRepository, *, retry: bool = False) -> RefreshVerdict:
    """What an ask for repository metadata gets now. Blocking, never calls ``gh``."""
    record = read_repo_metadata(repository.home, repository.slug, repository.source)
    return _verdict_at(repository, last_refresh(repository.home, repository.source, record), retry)


def _verdict_at(
    repository: ListedRepository, stamp: PullRefreshStamp | None, retry: bool
) -> RefreshVerdict:
    return snapshot_verdict(
        held=_rate_hold(repository),
        retry=retry,
        stamp=stamp,
        fresh_for_s=REPO_METADATA_FRESH_FOR_S,
        resources=("graphql",),
    )


def refresh_wanted(repository: ListedRepository, *, retry: bool = False) -> bool:
    """Whether an ask reads repository metadata from GitHub now. Blocking, never calls ``gh``."""
    return refresh_verdict(repository, retry=retry) == "due"


def _is_strictly_newer_timestamp(existing_at: str, incoming_at: str) -> bool:
    try:
        return pull_list.parse_stamp(existing_at) > pull_list.parse_stamp(incoming_at)
    except ValueError:
        return existing_at > incoming_at


def _known_repository_id(repository: ListedRepository) -> str | None:
    catalog = read_catalog(repository.home, repository.slug)
    return (
        catalog.repository_id
        if catalog is not None and catalog.source == repository.source
        else None
    )


def publish_repo_metadata(
    repository: ListedRepository,
    *,
    reader: str | None,
    payload: RepoMetadataPayload | None,
    revision: str,
    stamp: PullRefreshStamp,
    spilled_notes: Sequence[tuple[str, bytes]] = (),
) -> bool:
    """Commit ``repo_metadata`` and any spilled release-notes blobs atomically via WAL + Model 3.

    Staging blobs happens lock-free outside SQLite. Step 2 verifies source identity, rate
    holds, monotonic observation time, and staged blob liveness inside one short
    ``BEGIN IMMEDIATE`` transaction, upserting every reader-scoped ``blob_meta`` pointer
    and pruning retired or shrunk release-notes rows for that reader alongside the
    ``repo_metadata`` row.
    """
    source_matches(repository)
    payload_json = ""
    scoped_spilled: list[tuple[str, bytes]] = []
    if payload is not None:
        if not reader:
            raise ValueError("a successful repository metadata payload requires a reader")
        payload_json = payload.model_dump_json()
        if len(payload_json.encode("utf-8")) > REPO_METADATA_MAX_PAYLOAD_BYTES:
            raise ValueError("repository metadata exceeds its cache bound")
        for blob_key, blob_bytes in dict(spilled_notes).items():
            scoped_key = release_notes_entity_key(reader, blob_key)
            if len(blob_bytes) > _RELEASE_NOTES_BLOB_MAX_BYTES:
                raise ValueError("release notes blob exceeds its cache bound")
            scoped_spilled.append((scoped_key, blob_bytes))
    elif spilled_notes:
        raise ValueError("spilled release notes require a repository metadata payload")
    stamp_json = stamp.model_dump_json()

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
        staged_pairs: list[tuple[str, StagedBlob]] = [
            (scoped_key, store.stage(blob_bytes)) for scoped_key, blob_bytes in scoped_spilled
        ]

        def apply(
            db: sqlite3.Connection,
            current_staged: list[tuple[str, StagedBlob]] = staged_pairs,
        ) -> tuple[bool, bool, list[tuple[str, int | None]]]:
            source_matches(repository)
            for _key, staged in current_staged:
                if not blob_still_staged(home, blobs_relative, staged):
                    return False, True, []
            existing_raw = (
                _select_row_by_reader(db, reader=reader, source=repository.source)
                if reader is not None
                else _select_latest_row(db, source=repository.source)
            )
            existing_stamp: PullRefreshStamp | None = None
            if existing_raw is not None:
                with contextlib.suppress(ValueError):
                    existing_stamp = parse_refresh_stamp_json(existing_raw[4])
            held = _UNWRITTEN.last_refresh(home, repository.source, existing_stamp)
            now_utc = pull_list.utc_now()
            active_rate_hold = stamp.outcome == "rate_limited" and pull_list.rate_limit_holds(
                stamp, now=now_utc
            )
            if pull_list.rate_limit_holds(held, now=now_utc) and not active_rate_hold:
                return False, False, []
            if (
                existing_raw is not None
                and not active_rate_hold
                and _is_strictly_newer_timestamp(existing_raw[5], stamp.at)
            ):
                return False, False, []

            replaced: list[tuple[str, int | None]] = []
            if payload is not None:
                assert reader is not None
                target_reader = reader
                final_revision = revision
                final_payload_json = payload_json
                active_keys: set[str] = set()
                for scoped_key, staged in current_staged:
                    active_keys.add(scoped_key)
                    prior_meta = select_blob_meta(db, RELEASE_NOTES_BLOB_KIND, scoped_key)
                    old_mtime = (
                        stat_blob_mtime_ns(home, blobs_relative, prior_meta.blob_sha256)
                        if prior_meta is not None and prior_meta.blob_sha256 != staged.blob_sha256
                        else None
                    )
                    owners = (
                        release_notes_owners(prior_meta.meta_json) | {RELEASE_NOTES_OWNER_METADATA}
                        if prior_meta is not None
                        else {RELEASE_NOTES_OWNER_METADATA}
                    )
                    new_meta = BlobMeta(
                        kind=RELEASE_NOTES_BLOB_KIND,
                        entity_key=scoped_key,
                        revision=revision,
                        blob_sha256=staged.blob_sha256,
                        byte_size=staged.byte_size,
                        reader=reader,
                        observed_at=stamp.at,
                        meta_json=encode_release_notes_owners(owners),
                    )
                    replaced_sha = upsert_blob_meta(db, new_meta)
                    if replaced_sha is not None:
                        replaced.append((replaced_sha, old_mtime))
                stale_rows = db.execute(
                    "SELECT entity_key, blob_sha256, meta_json "
                    "FROM blob_meta WHERE kind = ? AND reader = ?",
                    (RELEASE_NOTES_BLOB_KIND, reader),
                ).fetchall()
                for stale_key, stale_sha, stale_meta_json in stale_rows:
                    if not isinstance(stale_key, str) or stale_key in active_keys:
                        continue
                    existing_owners = (
                        release_notes_owners(stale_meta_json)
                        if isinstance(stale_meta_json, str)
                        else {RELEASE_NOTES_OWNER_METADATA}
                    )
                    if RELEASE_NOTES_OWNER_METADATA not in existing_owners:
                        continue
                    remaining_owners = existing_owners - {RELEASE_NOTES_OWNER_METADATA}
                    if remaining_owners:
                        db.execute(
                            "UPDATE blob_meta SET meta_json = ? WHERE kind = ? AND entity_key = ?",
                            (
                                encode_release_notes_owners(remaining_owners),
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
            elif reader is not None:
                target_reader = reader
                if existing_raw is not None:
                    final_revision = existing_raw[2]
                    final_payload_json = existing_raw[3]
                else:
                    final_revision = ""
                    final_payload_json = ""
            elif existing_raw is not None:
                target_reader = existing_raw[0]
                final_revision = existing_raw[2]
                final_payload_json = existing_raw[3]
            else:
                target_reader = ""
                final_revision = ""
                final_payload_json = ""

            observed_at = (
                existing_raw[5]
                if existing_raw is not None
                and _is_strictly_newer_timestamp(existing_raw[5], stamp.at)
                else stamp.at
            )
            db.execute(
                "INSERT OR REPLACE INTO repo_metadata("
                "reader, source, revision, payload_json, stamp_json, observed_at"
                ") VALUES(?, ?, ?, ?, ?, ?)",
                (
                    target_reader,
                    repository.source,
                    final_revision,
                    final_payload_json,
                    stamp_json,
                    observed_at,
                ),
            )
            return True, False, replaced

        committed, retry_stage, replaced_blobs = catalog_write_tx(
            home, slug, apply, source_label=repository.source
        )
        if retry_stage:
            continue
        if committed:
            _UNWRITTEN.written(repository)
            from metabrowser.builtin_plugins.github.catalog_query import _clear_caches_for_source

            _clear_caches_for_source(str(home), slug)
            for replaced_sha, old_mtime in replaced_blobs:
                unlink_unreferenced_blob_best_effort(
                    home,
                    blobs_relative,
                    replaced_sha,
                    expected_mtime_ns=old_mtime,
                    is_referenced=_is_referenced,
                )
        else:
            for _key, staged in staged_pairs:
                if staged.created_new:
                    unlink_unreferenced_blob_best_effort(
                        home,
                        blobs_relative,
                        staged.blob_sha256,
                        expected_mtime_ns=staged.mtime_ns,
                        is_referenced=_is_referenced,
                    )
        return committed

    raise OSError("could not commit repository metadata after concurrent blob sweeps")


async def _check_hold(repository: ListedRepository) -> None:
    await check_hold(partial(_rate_hold, repository))


async def refresh_repo_metadata(
    repository: ListedRepository,
    *,
    slot: contextlib.AbstractAsyncContextManager[None] | None = None,
    retry: bool = False,
) -> None:
    """Refresh repository standing and recent releases via one 1-point GraphQL query."""
    if not await decide_again(partial(refresh_wanted, repository, retry=retry)):
        return
    if gh_budget.connectivity_defer(retry=retry):
        return
    reader: str | None = None
    try:
        repository = await claim_source(repository)
        async with slot if slot is not None else contextlib.nullcontext():
            await _check_hold(repository)
            with reuse_verified_account(now=pull_list.utc_now()):
                login = await active_account()
            reader = f"gh:{login}"
            await _check_hold(repository)
            data = await gh_graphql(
                REPO_PULSE_META_QUERY,
                {"owner": repository.owner, "name": repository.repo},
                now=pull_list.utc_now(),
            )
        now = utc_stamp(pull_list.utc_now())
        known_id = await asyncio.to_thread(_known_repository_id, repository)
        payload, revision, spilled_notes = parse_repo_pulse_meta(
            data, expected_login=login, fetched_at=now, repository_id=known_id
        )
        stamp = PullRefreshStamp(outcome="succeeded", at=now, reader=reader)
        await run_lock_section(
            partial(
                publish_repo_metadata,
                repository,
                reader=reader,
                payload=payload,
                revision=revision,
                stamp=stamp,
                spilled_notes=spilled_notes,
            )
        )
        return
    except FAILURES as exc:
        stamp = failure_stamp(
            exc,
            repository,
            reader=reader,
            subject="the repository's metadata",
            unavailable="The repository's metadata is unavailable",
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
            publish_repo_metadata,
            repository,
            reader=reader,
            payload=None,
            revision="",
            stamp=stamp,
        ),
        repository,
        stamp,
        _UNWRITTEN,
    )


# ── Route helpers ─────────────────────────────────────────────────────────────


def repo_metadata_view(app: Any) -> RepoMetadataView:
    repository, coordinator = pull_list_route.served_repository(app), refresh_coordinator(app)
    return RepoMetadataView(
        repository,
        coordinator,
        bool(
            repository is not None
            and coordinator is not None
            and coordinator.running(repo_metadata_job_key(repository.source))
        ),
    )


def read_view_record(view: RepoMetadataView) -> RepoMetadataRecord | None:
    if view.repository is None:
        return None
    return read_repo_metadata(view.repository.home, view.repository.slug, view.repository.source)


def repo_metadata_envelope(
    view: RepoMetadataView,
    *,
    record: RepoMetadataRecord | None = None,
    read_cache: bool = True,
) -> RepoMetadataEnvelope:
    """Build the canonical ``GET /api/plugin/github/repo-metadata`` envelope.

    Its ``hold`` is what the page's own automatic ask meets now, from the stamp this
    envelope reads, whichever ask it answers: a reader's retry learns its own verdict from
    the POST's ``refresh``, and never leaves the page a hold its automatic ask would not
    meet.
    """
    repository = view.repository
    if repository is None:
        return RepoMetadataEnvelope(
            state="not_github",
            reason="not_github",
            freshness="absent",
            source=None,
            reader=None,
            fetched_at=None,
            fresh_for_s=0.0,
            revision=None,
            refreshing=False,
            hold=None,
            last_refresh=None,
            repository=None,
            releases=[],
            releases_total=None,
        )
    loaded = (
        read_repo_metadata(repository.home, repository.slug, repository.source)
        if read_cache
        else record
    )
    stamp = last_refresh(repository.home, repository.source, loaded)
    fresh_s = remaining_freshness(stamp)
    last_refresh_wire = stamp.model_dump(exclude={"reader"}) if stamp is not None else None
    reader_mismatch = (
        loaded is not None
        and stamp is not None
        and stamp.reader is not None
        and stamp.reader != loaded.reader
    )
    hold = None if view.refreshing else verdict_hold(_verdict_at(repository, stamp, False))
    if loaded is None or loaded.payload is None or reader_mismatch:
        return RepoMetadataEnvelope(
            state="absent",
            reason=stamp.outcome if stamp is not None else "not_cached",
            freshness="absent",
            source=repository.source,
            reader=None,
            fetched_at=None,
            fresh_for_s=fresh_s,
            revision=None,
            refreshing=view.refreshing,
            hold=hold,
            last_refresh=last_refresh_wire,
            repository=None,
            releases=[],
            releases_total=None,
        )
    is_current = fresh_s > 0 and stamp is not None and stamp.outcome == "succeeded"
    freshness: Literal["current", "stale"] = "current" if is_current else "stale"
    return RepoMetadataEnvelope(
        state=freshness,
        reason=None,
        freshness=freshness,
        source=repository.source,
        reader=loaded.reader or None,
        fetched_at=loaded.payload.fetched_at,
        fresh_for_s=fresh_s,
        revision=loaded.revision or None,
        refreshing=view.refreshing,
        hold=hold,
        last_refresh=last_refresh_wire,
        repository=loaded.payload.repository.model_dump(mode="json"),
        releases=[release.model_dump(mode="json") for release in loaded.payload.releases],
        releases_total=loaded.payload.releases_total,
    )


def envelope_etag(envelope: RepoMetadataEnvelope) -> str:
    """Scoped ETag omitting the ``fresh_for_s`` countdown (expiry moves ``state``)."""
    stable = {key: value for key, value in envelope.items() if key != "fresh_for_s"}
    digest = hashlib.sha256(json.dumps(stable, sort_keys=True).encode("utf-8")).hexdigest()
    return build_scoped_etag(f"repo-metadata-{digest[:32]}")


def start_refresh(
    view: RepoMetadataView, *, retry: bool, wanted: bool
) -> Literal["started", "joined", "not_due"]:
    repository, coordinator = view.repository, view.coordinator
    assert repository is not None and coordinator is not None
    key = repo_metadata_job_key(repository.source)
    if coordinator.running(key):
        return "joined"
    if not wanted:
        return "not_due"
    slot = coordinator.selected_pulse_slot() if retry else coordinator.pulse_slot()
    return coordinator.start(
        key,
        partial(refresh_repo_metadata, repository, slot=slot, retry=retry),
        network=False,
    )


__all__ = [
    "RELEASE_NOTES_BLOB_KIND",
    "RELEASE_NOTES_BLOB_MAX_BYTES",
    "RELEASE_NOTES_OWNER_METADATA",
    "RELEASE_NOTES_OWNER_RELEASES",
    "REPO_METADATA_EXCERPT_BYTES",
    "REPO_METADATA_FRESH_FOR_S",
    "REPO_METADATA_INLINE_RELEASE_NOTES_BYTES",
    "REPO_METADATA_MAX_ISSUE_TYPES",
    "REPO_METADATA_MAX_MILESTONES",
    "REPO_METADATA_MAX_PAYLOAD_BYTES",
    "REPO_METADATA_MAX_RELEASES",
    "REPO_METADATA_MAX_RELEASE_NOTES_BYTES",
    "REPO_METADATA_MAX_TOPICS",
    "REPO_METADATA_ROUTE",
    "REPO_METADATA_SCHEMA_VERSION",
    "REPO_PULSE_META_QUERY",
    "ReleaseNotesBlob",
    "ReleaseSummary",
    "RepoMetadataEnvelope",
    "RepoMetadataPayload",
    "RepoMetadataRecord",
    "RepoMetadataView",
    "RepositoryLicense",
    "RepositoryMetadataObject",
    "RepositoryParent",
    "RepositoryStanding",
    "cached_has_issues_enabled",
    "compute_content_revision",
    "encode_release_notes_owners",
    "envelope_etag",
    "forget",
    "last_refresh",
    "parse_repo_pulse_meta",
    "publish_repo_metadata",
    "read_release_notes",
    "read_repo_metadata",
    "read_view_record",
    "refresh_repo_metadata",
    "refresh_verdict",
    "refresh_wanted",
    "release_notes_entity_key",
    "release_notes_owners",
    "remaining_freshness",
    "repo_metadata_envelope",
    "repo_metadata_job_key",
    "repo_metadata_view",
    "safe_http_url",
    "start_refresh",
]
