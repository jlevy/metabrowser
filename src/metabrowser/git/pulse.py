"""Single-pass Git history analytics and background indexing for Repository Pulse.

Computes repository-wide commit totals, timeframes, cadence histograms, weekday
distributions, active branches, tag counts, local Git contributor previews, and
bounded net default-branch code churn from local checkouts, linked worktrees, and
pinned repository stores.

Design rules:
* Every Git subprocess runs strictly through :func:`~metabrowser.git.process.spawn_git_at`
  (for streaming ``git log`` walks) or :func:`~metabrowser.git.process.run_git_at`
  (for ``for-each-ref``, ``diff``, ``merge-base``, ``rev-list``, and ``rev-parse``).
* Mailmap is disabled uniformly across both working trees and bare stores via
  :data:`~metabrowser.git.process.GIT_DISABLE_MAILMAP_ARGS`.
* ``log`` and ``diff`` always pass :data:`~metabrowser.git.process.GIT_NO_DRIVER_ARGS`
  after the subcommand, never use named formats or signature atoms, and ``diff`` pins
  ``--no-renames`` and ``--submodule=short`` under ``LC_ALL=C``.
* ``scope=all`` feeds :func:`~metabrowser.git.history.current_history_scope` targets
  over ``--stdin`` rather than bare ``--all`` so other worktrees' detached ``HEAD``
  commits outside :func:`~metabrowser.git.ref_state.ref_state` never leak.
* All pulse state stays strictly in memory (zero application-cache writes on local
  folders) while keeping :class:`PulseIndex` cleanly JSON-serializable.
"""

from __future__ import annotations

import array
import asyncio
import contextlib
import hashlib
import logging
import math
import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from metabrowser import event_log
from metabrowser.git.history import current_history_scope
from metabrowser.git.log import PUBLIC_REF_NAMESPACES
from metabrowser.git.process import (
    GIT_DISABLE_MAILMAP_ARGS,
    GIT_NO_DRIVER_ARGS,
    READ_POLICY,
    GitCommandError,
    GitError,
    GitLocation,
    GitTimeoutError,
    ObjectFormat,
    RepositoryStoreTarget,
    empty_tree_oid,
    failure_detail,
    run_git_at,
    spawn_git_at,
    terminate_git_process,
)
from metabrowser.git.ref_state import ref_state
from metabrowser.git.repo import RepoContext
from metabrowser.git.shallow import read_boundary
from metabrowser.git.wire import is_full_revision
from metabrowser.objects.common import (
    Actor,
    CommitSha,
    ContributorId,
    ObjectHeader,
    ObjectTypeToken,
    UtcTimestamp,
    format_utc_timestamp,
)
from metabrowser.paths_safe import register_root_callback
from metabrowser.settings import (
    GIT_SUBPROCESS_TIMEOUT_S,
    OVERVIEW_TOP_CONTRIBUTORS,
    PULSE_CHURN_MAX_COMMITS,
    PULSE_MAX_COMMITS,
    PULSE_MAX_CONCURRENT_READS,
    PULSE_PREFIX_COMMITS,
    PULSE_RETRY_AFTER_S,
)

log = logging.getLogger(__name__)

# Field separator inside one commit / ref record (C0 Unit Separator).
_FIELD_SEP: Final = "\x1f"
# Single-pass streaming log format: %H (oid), %P (parents), %at (author unix),
# %ct (committer unix), %an (author name), %ae (author email), %s (subject, last).
# Uses explicit `%` atoms and zero signature (`%G`) atoms.
_PULSE_LOG_FORMAT: Final = _FIELD_SEP.join(("%H", "%P", "%at", "%ct", "%an", "%ae", "%s"))
_PULSE_LOG_FIELD_COUNT: Final = 7

# Streaming pipe chunk size (64 KiB, matching the 2026-12-20 streaming benchmark).
_STREAM_CHUNK_BYTES: Final = 64 * 1024
# Bound on one NUL-delimited commit record so a pathological subject cannot exhaust RAM.
_MAX_RECORD_BYTES: Final = 1024 * 1024
# Bound on retained stderr bytes per streaming child.
_STDERR_MAX_BYTES: Final = 64 * 1024
# Maximum active branches listed in ``active_branches`` (``totals.branches`` stays exact).
PULSE_ACTIVE_BRANCHES_LIMIT: Final[int] = 20
# Maximum buckets emitted for ``window=all`` so Overview's sparkline stays compact.
_ALL_WINDOW_MAX_BUCKETS: Final[int] = 52
# Maximum UTC epoch seconds accepted by ``format_utc_timestamp`` (9999-12-31T23:59:59Z).
_MAX_UTC_EPOCH: Final[int] = 253_402_300_799
# Maximum ready indexes, churn measurements, and failure records retained per service.
_MAX_READY_ENTRIES: Final[int] = 16
_MAX_CHURN_ENTRIES: Final[int] = 64
_MAX_FAILURE_ENTRIES: Final[int] = 32
_MISSING_OBJECT_MARKERS: Final = (
    "bad object",
    "not a valid object name",
    "unknown revision",
    "missing blob",
    "missing tree",
    "missing commit",
    "unable to read",
    "could not read",
    "bad revision",
)
# Known automation accounts beyond the explicit ``[bot]`` suffix.
_KNOWN_BOT_HANDLES: Final[frozenset[str]] = frozenset(
    {
        "allcontributors",
        "codecov",
        "dependabot",
        "dependabot-preview",
        "github-actions",
        "greenkeeper",
        "mergify",
        "pre-commit-ci",
        "renovate",
        "renovate-bot",
        "snyk-bot",
    }
)
_SHORTSTAT_FILES_RE: Final = re.compile(r"(\d+)\s+files?\s+changed")
_SHORTSTAT_INSERTIONS_RE: Final = re.compile(r"(\d+)\s+insertions?\(\+\)")
_SHORTSTAT_DELETIONS_RE: Final = re.compile(r"(\d+)\s+deletions?\(-\)")
_DEFAULT_TRUNK_NAMES: Final[tuple[str, ...]] = ("main", "master")
_NO_NAME_TS: Final[int] = -(1 << 62)

# Bounded window geometry: (duration_seconds, cadence_unit, bucket_count, step_seconds).
_BOUNDED_WINDOWS: Final[dict[str, tuple[int, str, int, int]]] = {
    "24h": (24 * 3600, "hour", 24, 3600),
    "7d": (7 * 86400, "day", 7, 86400),
    "30d": (30 * 86400, "day", 30, 86400),
    "90d": (90 * 86400, "day", 90, 86400),
    "1y": (52 * 7 * 86400, "week", 52, 7 * 86400),
}


# ── Closed Wire Models (Pydantic v2, extra="forbid", frozen) ─────────────────


class PulseScope(StrEnum):
    """Branch scope for ``GET /api/git/pulse``."""

    default = "default"
    all = "all"


class PulseWindow(StrEnum):
    """Time window for ``GET /api/git/pulse``."""

    h24 = "24h"
    d7 = "7d"
    d30 = "30d"
    d90 = "90d"
    y1 = "1y"
    all = "all"


class PulseProgressState(StrEnum):
    """Lifecycle state of a pulse index snapshot."""

    indexing = "indexing"
    ready = "ready"
    failed = "failed"


class PulseCadenceUnit(StrEnum):
    """Time granularity of commit cadence histogram buckets."""

    hour = "hour"
    day = "day"
    week = "week"
    month = "month"


class PulseChurnState(StrEnum):
    """Whether net default-branch code churn was measured, skipped, or unavailable."""

    ready = "ready"
    skipped = "skipped"
    unknown = "unknown"


class PulseChurnReason(StrEnum):
    """Why net window churn was not measured."""

    not_requested = "not_requested"
    unbounded_window = "unbounded_window"
    indexing = "indexing"
    too_many_commits = "too_many_commits"
    history_unavailable = "history_unavailable"
    too_costly = "too_costly"
    objects_unavailable = "objects_unavailable"
    git_failed = "git_failed"


class _PulseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PulseProgress(_PulseModel):
    """Background history walk status and truncation bound."""

    state: PulseProgressState
    commits_scanned: int = Field(ge=0)
    truncated: bool = False
    covers_since: UtcTimestamp | None = None
    reason: str | None = None


class PulseTotals(_PulseModel):
    """Repository and window counts; fields stay ``None`` while indexing or failed."""

    commits_default: int | None = Field(default=None, ge=0)
    commits_all: int | None = Field(default=None, ge=0)
    commits_window: int | None = Field(default=None, ge=0)
    non_merge_window: int | None = Field(default=None, ge=0)
    branches: int | None = Field(default=None, ge=0)
    tags: int | None = Field(default=None, ge=0)
    contributors_total: int | None = Field(default=None, ge=0)
    contributors_window: int | None = Field(default=None, ge=0)


class PulseTimeframe(_PulseModel):
    """UTC timestamp span of the scanned scope."""

    first_commit_at: UtcTimestamp | None = None
    last_commit_at: UtcTimestamp | None = None


class PulseCommitSummary(ObjectHeader):
    """Canonical ``commit`` object header for ``latest_commit``."""

    type: ObjectTypeToken = Field(default="commit", pattern=r"^commit$")
    id: CommitSha


class PulseCadenceBucket(_PulseModel):
    """One time-aligned commit-activity bucket."""

    start: UtcTimestamp
    end: UtcTimestamp
    commits: int = Field(ge=0)
    authors: int = Field(ge=0)


class PulseCadence(_PulseModel):
    """Commit cadence histogram over the requested window."""

    unit: PulseCadenceUnit
    buckets: tuple[PulseCadenceBucket, ...] = ()


class PulseBranchSummary(_PulseModel):
    """One recently updated repository branch."""

    name: str = Field(min_length=1)
    oid: CommitSha
    updated_at: UtcTimestamp | None = None
    is_default: bool = False


class PulseContributorSummary(ObjectHeader):
    """Canonical local-Git ``contributor`` preview row (zero raw emails exposed)."""

    type: ObjectTypeToken = Field(default="contributor", pattern=r"^contributor$")
    id: ContributorId
    commits: int = Field(ge=0)
    share: float = Field(ge=0.0, le=1.0)
    first_commit_at: UtcTimestamp
    last_commit_at: UtcTimestamp
    is_bot: bool = False
    emails_count: int = Field(default=1, ge=1)
    sample_commit_oid: CommitSha

    @model_validator(mode="after")
    def _require_actor(self) -> PulseContributorSummary:
        if self.actor is None:
            raise ValueError("contributor summary requires an actor")
        return self


class PulseChurn(_PulseModel):
    """Bounded net default-branch code churn for one window."""

    state: PulseChurnState
    files: int | None = Field(default=None, ge=0)
    additions: int | None = Field(default=None, ge=0)
    deletions: int | None = Field(default=None, ge=0)
    exact: bool = False
    reason: PulseChurnReason | None = None

    @model_validator(mode="after")
    def _validate_state_fields(self) -> PulseChurn:
        if self.state is PulseChurnState.ready:
            if self.files is None or self.additions is None or self.deletions is None:
                raise ValueError("ready churn requires integer files, additions, and deletions")
            if self.reason is not None:
                raise ValueError("ready churn must not carry a refusal reason")
        else:
            if self.files is not None or self.additions is not None or self.deletions is not None:
                raise ValueError("non-ready churn must keep files, additions, and deletions null")
            if self.exact:
                raise ValueError("non-ready churn cannot claim exact=True")
            if self.reason is None:
                raise ValueError("non-ready churn requires a reason")
        return self


class GitPulseResponse(_PulseModel):
    """Response envelope for ``GET /api/git/pulse`` when ``is_repo`` is true."""

    is_repo: Literal[True] = True
    generation: str = Field(min_length=1)
    scope: PulseScope
    window: PulseWindow
    default_branch: str | None = None
    served_ref: str | None = None
    shallow: bool = False
    shallow_since: UtcTimestamp | None = None
    progress: PulseProgress
    totals: PulseTotals
    timeframe: PulseTimeframe
    latest_commit: PulseCommitSummary | None = None
    cadence: PulseCadence
    by_weekday: tuple[int, int, int, int, int, int, int] | None = None
    active_branches: tuple[PulseBranchSummary, ...] = ()
    top_contributors: tuple[PulseContributorSummary, ...] = ()
    churn: PulseChurn

    @model_validator(mode="after")
    def _validate_progress_honesty(self) -> GitPulseResponse:
        if self.progress.state is PulseProgressState.ready:
            if self.by_weekday is None:
                raise ValueError("ready pulse response requires 7 weekday counts")
            if any(count < 0 for count in self.by_weekday):
                raise ValueError("by_weekday counts must be non-negative")
            for name in (
                "commits_window",
                "non_merge_window",
                "branches",
                "tags",
                "contributors_total",
                "contributors_window",
            ):
                if getattr(self.totals, name) is None:
                    raise ValueError(f"ready pulse response requires totals.{name}")
        else:
            if self.by_weekday is not None:
                raise ValueError("non-ready pulse response must not fabricate by_weekday counts")
            for field_name in PulseTotals.model_fields:
                if getattr(self.totals, field_name) is not None:
                    raise ValueError(
                        f"non-ready pulse response must not fabricate totals.{field_name}"
                    )
        return self


# ── Internal Index Representation (JSON-Serializable) ────────────────────────


@dataclass(frozen=True, slots=True)
class _AuthorRecord:
    key: str
    contributor_id: str
    display_name: str
    display_name_ts: int
    display_name_oid: str
    sample_commit_oid: str
    sample_commit_ts: int
    is_bot: bool
    commits: int
    first_commit_at: int
    last_commit_at: int

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "contributor_id": self.contributor_id,
            "display_name": self.display_name,
            "display_name_ts": self.display_name_ts,
            "display_name_oid": self.display_name_oid,
            "sample_commit_oid": self.sample_commit_oid,
            "sample_commit_ts": self.sample_commit_ts,
            "is_bot": self.is_bot,
            "commits": self.commits,
            "first_commit_at": self.first_commit_at,
            "last_commit_at": self.last_commit_at,
        }

    @classmethod
    def from_json_dict(cls, raw: Mapping[str, Any]) -> _AuthorRecord:
        return cls(
            key=str(raw["key"]),
            contributor_id=str(raw["contributor_id"]),
            display_name=str(raw["display_name"]),
            display_name_ts=int(raw["display_name_ts"]),
            display_name_oid=str(raw["display_name_oid"]),
            sample_commit_oid=str(raw["sample_commit_oid"]),
            sample_commit_ts=int(raw["sample_commit_ts"]),
            is_bot=bool(raw["is_bot"]),
            commits=int(raw["commits"]),
            first_commit_at=int(raw["first_commit_at"]),
            last_commit_at=int(raw["last_commit_at"]),
        )


@dataclass(frozen=True, slots=True)
class _CommitHead:
    oid: str
    authored_at: int
    committed_at: int
    author_idx: int
    subject: str

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "oid": self.oid,
            "authored_at": self.authored_at,
            "committed_at": self.committed_at,
            "author_idx": self.author_idx,
            "subject": self.subject,
        }

    @classmethod
    def from_json_dict(cls, raw: Mapping[str, Any]) -> _CommitHead:
        return cls(
            oid=str(raw["oid"]),
            authored_at=int(raw["authored_at"]),
            committed_at=int(raw["committed_at"]),
            author_idx=int(raw["author_idx"]),
            subject=str(raw["subject"]),
        )


@dataclass(frozen=True, slots=True)
class _RefSnapshot:
    default_branch: str | None
    branches_count: int
    tags_count: int
    active_branches: tuple[PulseBranchSummary, ...]
    has_replace_refs: bool = False

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "default_branch": self.default_branch,
            "branches_count": self.branches_count,
            "tags_count": self.tags_count,
            "active_branches": [b.model_dump(mode="json") for b in self.active_branches],
            "has_replace_refs": self.has_replace_refs,
        }

    @classmethod
    def from_json_dict(cls, raw: Mapping[str, Any]) -> _RefSnapshot:
        return cls(
            default_branch=raw.get("default_branch"),
            branches_count=int(raw["branches_count"]),
            tags_count=int(raw["tags_count"]),
            active_branches=tuple(
                PulseBranchSummary.model_validate(item) for item in raw.get("active_branches", ())
            ),
            has_replace_refs=bool(raw.get("has_replace_refs", False)),
        )


@dataclass(frozen=True, slots=True)
class PulseIndex:
    """In-memory, JSON-serializable pulse snapshot for one ``(location, scope)``."""

    schema_version: int
    scope: PulseScope
    generation: str
    state_token: str | None
    head_oid: str | None
    object_format: ObjectFormat
    shallow: bool
    shallow_boundary: frozenset[str] | None
    shallow_since: int | None
    truncated: bool
    covers_since: int | None
    commits_default: int | None
    commits_all: int | None
    first_commit_at: int | None
    last_commit_at: int | None
    latest_commit: _CommitHead | None
    commit_timestamps: array.array[int]
    commit_authors: array.array[int]
    commit_is_merge: bytearray
    authors: tuple[_AuthorRecord, ...]
    first_parent_chain: tuple[tuple[str, int], ...]
    first_parent_complete: bool
    refs: _RefSnapshot
    graph_clean: bool = False

    def to_json_dict(self) -> dict[str, Any]:
        """Serialize cleanly to JSON primitives for future disk persistence."""
        return {
            "schema_version": self.schema_version,
            "scope": self.scope.value,
            "generation": self.generation,
            "state_token": self.state_token,
            "head_oid": self.head_oid,
            "object_format": self.object_format,
            "shallow": self.shallow,
            "shallow_boundary": (
                None if self.shallow_boundary is None else sorted(self.shallow_boundary)
            ),
            "shallow_since": self.shallow_since,
            "truncated": self.truncated,
            "covers_since": self.covers_since,
            "commits_default": self.commits_default,
            "commits_all": self.commits_all,
            "first_commit_at": self.first_commit_at,
            "last_commit_at": self.last_commit_at,
            "latest_commit": (
                None if self.latest_commit is None else self.latest_commit.to_json_dict()
            ),
            "commit_timestamps": list(self.commit_timestamps),
            "commit_authors": list(self.commit_authors),
            "commit_is_merge": list(self.commit_is_merge),
            "authors": [author.to_json_dict() for author in self.authors],
            "first_parent_chain": [[oid, ts] for oid, ts in self.first_parent_chain],
            "first_parent_complete": self.first_parent_complete,
            "refs": self.refs.to_json_dict(),
            "graph_clean": self.graph_clean,
        }

    @classmethod
    def from_json_dict(cls, raw: Mapping[str, Any]) -> PulseIndex:
        """Restore a :class:`PulseIndex` serialized by :meth:`to_json_dict`."""
        boundary_raw = raw.get("shallow_boundary")
        boundary = None if boundary_raw is None else frozenset(str(x) for x in boundary_raw)
        latest_raw = raw.get("latest_commit")
        obj_fmt: ObjectFormat = "sha256" if raw.get("object_format") == "sha256" else "sha1"
        return cls(
            schema_version=int(raw["schema_version"]),
            scope=PulseScope(str(raw["scope"])),
            generation=str(raw["generation"]),
            state_token=raw.get("state_token"),
            head_oid=raw.get("head_oid"),
            object_format=obj_fmt,
            shallow=bool(raw["shallow"]),
            shallow_boundary=boundary,
            shallow_since=raw.get("shallow_since"),
            truncated=bool(raw["truncated"]),
            covers_since=raw.get("covers_since"),
            commits_default=raw.get("commits_default"),
            commits_all=raw.get("commits_all"),
            first_commit_at=raw.get("first_commit_at"),
            last_commit_at=raw.get("last_commit_at"),
            latest_commit=(None if latest_raw is None else _CommitHead.from_json_dict(latest_raw)),
            commit_timestamps=array.array("q", (int(x) for x in raw["commit_timestamps"])),
            commit_authors=array.array("I", (int(x) for x in raw["commit_authors"])),
            commit_is_merge=bytearray(int(x) for x in raw["commit_is_merge"]),
            authors=tuple(_AuthorRecord.from_json_dict(a) for a in raw["authors"]),
            first_parent_chain=tuple((str(oid), int(ts)) for oid, ts in raw["first_parent_chain"]),
            first_parent_complete=bool(raw["first_parent_complete"]),
            refs=_RefSnapshot.from_json_dict(raw["refs"]),
            graph_clean=bool(raw.get("graph_clean", False)),
        )


@dataclass(slots=True)
class _InProgress:
    target_token: str | None
    head_oid: str | None
    commits_scanned: int = 0
    latest_commit: PulseCommitSummary | None = None
    has_async_poller: bool = False
    replaced_by: tuple[asyncio.Task[PulseIndex | None], _InProgress] | None = None


@dataclass(slots=True)
class _MutableAuthor:
    key: str
    contributor_id: str
    display_name: str
    display_name_ts: int
    display_name_oid: str
    sample_commit_oid: str
    sample_commit_ts: int
    is_bot: bool
    commits: int
    first_commit_at: int
    last_commit_at: int

    def freeze(self) -> _AuthorRecord:
        return _AuthorRecord(
            key=self.key,
            contributor_id=self.contributor_id,
            display_name=self.display_name,
            display_name_ts=self.display_name_ts,
            display_name_oid=self.display_name_oid,
            sample_commit_oid=self.sample_commit_oid,
            sample_commit_ts=self.sample_commit_ts,
            is_bot=self.is_bot,
            commits=self.commits,
            first_commit_at=self.first_commit_at,
            last_commit_at=self.last_commit_at,
        )


@dataclass(slots=True)
class _WalkResult:
    commit_timestamps: array.array[int]
    commit_authors: array.array[int]
    commit_is_merge: bytearray
    authors: tuple[_AuthorRecord, ...]
    parent_map: dict[str, tuple[str | None, int]]
    head_commit: _CommitHead | None
    newest_commit: _CommitHead | None
    first_commit_at: int | None
    last_commit_at: int | None
    truncated: bool
    covers_since: int | None
    min_boundary_ts: int | None


# ── Pure Helpers: Normalization, Identity, Generation, Bucketing ─────────────


def _mailmap_args(location: GitLocation) -> tuple[str, ...]:
    """Explicitly disable mailmap on local checkouts; stores already carry it."""
    return () if location.target is not None else GIT_DISABLE_MAILMAP_ARGS


def short_ref_name(ref: str | None) -> str | None:
    """Short human display name for a branch or tag ref, or ``None`` when detached."""
    if not ref:
        return None
    for prefix in ("refs/heads/", "refs/remotes/origin/", "refs/tags/"):
        if ref.startswith(prefix) and len(ref) > len(prefix):
            return ref.removeprefix(prefix)
    return ref


def _parse_git_timestamp(raw: str) -> int:
    """Parse a Git Unix epoch string into a bounded integer UTC second."""
    try:
        value = int(raw.strip())
    except ValueError:
        return 0
    if value < 0:
        return 0
    if value > _MAX_UTC_EPOCH:
        return _MAX_UTC_EPOCH
    return value


def _contributor_key(author_name: str, author_email: str) -> str:
    """Normalized identity key: lowercased email, falling back to lowercased name."""
    email = author_email.strip().lower()
    if email:
        return email
    name = author_name.strip().lower()
    if name:
        return name
    return "unknown"


def contributor_id_for(author_name: str, author_email: str) -> str:
    """Deterministic local-Git contributor ID ``git:<12-hex>``."""
    key = _contributor_key(author_name, author_email)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"git:{digest}"


def is_bot_author(author_name: str, author_email: str) -> bool:
    """Classify automated bot authors conservatively (never matching human surnames)."""
    lower_name = author_name.strip().lower()
    lower_email = author_email.strip().lower()
    local_part = lower_email.partition("@")[0]
    if lower_name.endswith("[bot]") or local_part.endswith("[bot]"):
        return True
    if lower_email.endswith("@bots.github.com") or lower_email == "action@github.com":
        return True
    handle = local_part
    if "+" in local_part:
        prefix, _, rest = local_part.partition("+")
        if prefix.isdigit() and rest:
            handle = rest
    return lower_name in _KNOWN_BOT_HANDLES or handle in _KNOWN_BOT_HANDLES


def _make_commit_summary(head: _CommitHead, author: _AuthorRecord) -> PulseCommitSummary:
    return PulseCommitSummary(
        type="commit",
        id=head.oid,
        href=f"/commit/{head.oid}",
        title=head.subject,
        updated_at=format_utc_timestamp(head.authored_at),
        actor=Actor(
            name=author.display_name,
            login=None,
            avatar_url=None,
            is_bot=author.is_bot,
            contributor_id=author.contributor_id,
        ),
    )


def _compute_generation(*parts: object) -> str:
    """Content-derived opaque 16-hex generation token (deterministic across checkouts)."""
    digest = hashlib.sha256()
    digest.update(b"git-pulse-v1")
    for part in parts:
        digest.update(b"\0")
        digest.update(str(part).encode("utf-8"))
    return digest.hexdigest()[:16]


def _default_cadence_unit(window: PulseWindow) -> PulseCadenceUnit:
    if window is PulseWindow.all:
        return PulseCadenceUnit.week
    return PulseCadenceUnit(_BOUNDED_WINDOWS[window.value][1])


def _weekday_index(epoch_s: int) -> int:
    """UTC weekday index (Mon=0 .. Sun=6). Epoch day 0 (1970-01-01) was Thursday (3)."""
    return ((epoch_s // 86400) + 3) % 7


def _utc_monday_floor(epoch_s: int) -> int:
    """Start of the UTC ISO week (Monday 00:00:00Z) containing *epoch_s*."""
    day = epoch_s // 86400
    weekday = (day + 3) % 7
    return (day - weekday) * 86400


def _month_start_epoch(year: int, month: int) -> int:
    if (year, month) > (9999, 12):
        return _MAX_UTC_EPOCH
    return int(datetime(year, month, 1, tzinfo=UTC).timestamp())


def _add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


def _build_all_cadence_grid(
    first_ts: int, last_ts: int
) -> tuple[PulseCadenceUnit, list[tuple[int, int]]]:
    """Build compact adaptive ``week`` or ``month`` UTC boundaries covering ``[first_ts, last_ts]``."""
    week_start = _utc_monday_floor(first_ts)
    week_end = _utc_monday_floor(last_ts) + 7 * 86400
    num_weeks = max(1, (week_end - week_start) // (7 * 86400))
    if num_weeks <= _ALL_WINDOW_MAX_BUCKETS:
        step = 7 * 86400
        return (
            PulseCadenceUnit.week,
            [
                (
                    max(0, week_start + i * step),
                    min(_MAX_UTC_EPOCH, week_start + (i + 1) * step),
                )
                for i in range(num_weeks)
            ],
        )

    first_dt = datetime.fromtimestamp(first_ts, tz=UTC)
    last_dt = datetime.fromtimestamp(last_ts, tz=UTC)
    total_months = (last_dt.year - first_dt.year) * 12 + (last_dt.month - first_dt.month) + 1
    months_per_bucket = max(1, math.ceil(total_months / _ALL_WINDOW_MAX_BUCKETS))
    buckets: list[tuple[int, int]] = []
    cur_year, cur_month = first_dt.year, first_dt.month
    end_limit_year, end_limit_month = _add_months(last_dt.year, last_dt.month, 1)
    while (cur_year, cur_month) < (end_limit_year, end_limit_month):
        nxt_year, nxt_month = _add_months(cur_year, cur_month, months_per_bucket)
        buckets.append(
            (_month_start_epoch(cur_year, cur_month), _month_start_epoch(nxt_year, nxt_month))
        )
        cur_year, cur_month = nxt_year, nxt_month
    return PulseCadenceUnit.month, buckets


def _parse_shortstat(raw: bytes) -> tuple[int, int, int]:
    """Parse ``git diff --shortstat`` output (under ``LC_ALL=C``) into ``(files, +, -)``."""
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        return 0, 0, 0
    files_m = _SHORTSTAT_FILES_RE.search(text)
    ins_m = _SHORTSTAT_INSERTIONS_RE.search(text)
    del_m = _SHORTSTAT_DELETIONS_RE.search(text)
    files = int(files_m.group(1)) if files_m else 0
    additions = int(ins_m.group(1)) if ins_m else 0
    deletions = int(del_m.group(1)) if del_m else 0
    return files, additions, deletions


def _build_first_parent_chain(
    head_oid: str | None, parent_map: Mapping[str, tuple[str | None, int]]
) -> tuple[tuple[tuple[str, int], ...], bool]:
    """Trace first-parent chain from *head_oid* regardless of log traversal order."""
    if head_oid is None:
        return (), True
    chain: list[tuple[str, int]] = []
    cursor = head_oid
    seen: set[str] = set()
    complete = False
    while cursor not in seen:
        entry = parent_map.get(cursor)
        if entry is None:
            break
        seen.add(cursor)
        first_parent, committed_at = entry
        chain.append((cursor, committed_at))
        if first_parent is None:
            complete = True
            break
        cursor = first_parent
    return tuple(chain), complete


# ── Git Subprocess Operations (Strictly via run_git_at / spawn_git_at) ───────


async def _read_stderr(stream: asyncio.StreamReader | None) -> bytes:
    """Drain *stream* concurrently so Git never blocks on a full stderr pipe."""
    if stream is None:
        return b""
    kept = bytearray()
    while chunk := await stream.read(_STREAM_CHUNK_BYTES):
        if len(kept) < _STDERR_MAX_BYTES:
            kept += chunk[: _STDERR_MAX_BYTES - len(kept)]
    return bytes(kept)


async def _write_stdin(stream: asyncio.StreamWriter | None, payload: bytes) -> None:
    """Write revision arguments to ``--stdin`` and close cleanly."""
    if stream is None:
        return
    try:
        stream.write(payload)
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            await stream.drain()
    finally:
        stream.close()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            await stream.wait_closed()


async def _resolve_common_git_dir(location: GitLocation) -> Path | None:
    """Resolve the common Git directory (supports linked worktrees and bare stores)."""
    if isinstance(location.target, RepositoryStoreTarget):
        return location.target.git_dir
    if location.cwd is None:
        return None
    raw = await run_git_at(["rev-parse", "--git-common-dir"], location)
    rel = os.fsdecode(raw).strip()
    if not rel:
        return None
    return (location.cwd / rel).resolve()


async def _resolve_object_format(location: GitLocation) -> ObjectFormat:
    if isinstance(location.target, RepositoryStoreTarget):
        return location.target.object_format
    raw = await run_git_at(["rev-parse", "--show-object-format"], location)
    return "sha256" if raw.strip() == b"sha256" else "sha1"


def _has_grafts_file(common_dir: Path | None) -> bool:
    """Return True when ``info/grafts`` exists or cannot be confirmed absent (fail-closed)."""
    if common_dir is None:
        return True
    path = common_dir / "info" / "grafts"
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    return True


def _read_boundary_and_grafts(common_dir: Path | None) -> tuple[frozenset[str] | None, bool]:
    """Read shallow boundary and check for ``info/grafts`` in one thread hop."""
    if common_dir is None:
        return frozenset(), True
    return read_boundary(common_dir), _has_grafts_file(common_dir)


async def _read_refs_snapshot(location: GitLocation, *, served_ref: str | None) -> _RefSnapshot:
    """Read branches, tags, default branch, active branches, and replace presence in one call."""
    raw = await run_git_at(
        [
            *_mailmap_args(location),
            "for-each-ref",
            "--sort=-committerdate",
            "--format=%(refname)\x1f%(objecttype)\x1f%(objectname)\x1f%(*objectname)\x1f%(committerdate:unix)\x1f%(symref)",
            *PUBLIC_REF_NAMESPACES,
            "refs/replace",
        ],
        location,
    )

    local_branches: list[tuple[str, str, int | None]] = []
    origin_branches: list[tuple[str, str, int | None]] = []
    other_remote_branches: list[tuple[str, str, int | None]] = []
    tags_count = 0
    origin_head_target: str | None = None
    has_replace_refs = False

    for line in raw.decode("utf-8", errors="replace").splitlines():
        parts = line.split(_FIELD_SEP)
        if len(parts) != 6:
            continue
        full_name, _obj_type, obj_name, peeled, committer_ts_raw, symref = parts
        if full_name == "refs/replace" or full_name.startswith("refs/replace/"):
            has_replace_refs = True
            continue
        if symref:
            if full_name == "refs/remotes/origin/HEAD" and symref.startswith(
                "refs/remotes/origin/"
            ):
                origin_head_target = symref.removeprefix("refs/remotes/origin/")
            continue

        revision = peeled or obj_name
        if not is_full_revision(revision):
            continue

        updated_ts: int | None = None
        if committer_ts_raw.strip():
            updated_ts = _parse_git_timestamp(committer_ts_raw)

        if full_name.startswith("refs/heads/"):
            name = full_name.removeprefix("refs/heads/")
            if name:
                local_branches.append((name, revision, updated_ts))
        elif full_name.startswith("refs/tags/"):
            tags_count += 1
        elif full_name.startswith("refs/remotes/origin/"):
            name = full_name.removeprefix("refs/remotes/origin/")
            if name:
                origin_branches.append((name, revision, updated_ts))
        elif full_name.startswith("refs/remotes/"):
            name = full_name.removeprefix("refs/remotes/")
            if name:
                other_remote_branches.append((name, revision, updated_ts))

    chosen = (
        local_branches
        if local_branches
        else origin_branches
        if origin_branches
        else other_remote_branches
    )
    branch_names = {name for name, _oid, _ts in chosen}

    default_branch: str | None = None
    if origin_head_target and origin_head_target in branch_names:
        default_branch = origin_head_target
    else:
        for trunk in _DEFAULT_TRUNK_NAMES:
            if trunk in branch_names:
                default_branch = trunk
                break
    if default_branch is None and served_ref and served_ref in branch_names:
        default_branch = served_ref
    if default_branch is None and chosen:
        default_branch = chosen[0][0]
    if default_branch is None and served_ref:
        default_branch = served_ref

    # Deterministic sort: newest committer date first, default branch first on tie, then name.
    chosen_sorted = sorted(
        chosen,
        key=lambda item: (
            -(item[2] if item[2] is not None else -1),
            item[0] != default_branch,
            item[0],
        ),
    )
    active = tuple(
        PulseBranchSummary(
            name=name,
            oid=oid,
            updated_at=None if ts is None else format_utc_timestamp(ts),
            is_default=(name == default_branch),
        )
        for name, oid, ts in chosen_sorted[:PULSE_ACTIVE_BRANCHES_LIMIT]
    )
    return _RefSnapshot(
        default_branch=default_branch,
        branches_count=len(chosen),
        tags_count=tags_count,
        active_branches=active,
        has_replace_refs=has_replace_refs,
    )


async def _rev_list_count(location: GitLocation, revisions: Sequence[str]) -> int | None:
    """Count reachable commits via ``git rev-list --count --stdin``, or ``None`` on error."""
    if not revisions:
        return 0
    stdin_payload = ("\n".join(revisions) + "\n").encode("ascii")
    try:
        raw = await run_git_at(
            [*_mailmap_args(location), "rev-list", "--count", "--stdin"],
            location,
            stdin_bytes=stdin_payload,
        )
    except GitError as exc:
        log.debug("pulse rev-list --count failed: %s", failure_detail(exc))
        return None
    text = raw.decode("ascii", errors="replace").strip()
    try:
        return int(text)
    except ValueError:
        return None


async def _is_ancestor(location: GitLocation, old_tip: str, new_tip: str) -> bool:
    """Return True iff *old_tip* is an ancestor of *new_tip* (fast-forward check)."""
    if not (is_full_revision(old_tip) and is_full_revision(new_tip)):
        return False
    try:
        await run_git_at(["merge-base", "--is-ancestor", old_tip, new_tip], location)
    except GitCommandError as exc:
        if exc.returncode == 1:
            return False
        log.debug("pulse merge-base --is-ancestor failed: %s", failure_detail(exc))
        return False
    except GitError as exc:
        log.debug("pulse merge-base --is-ancestor error: %s", failure_detail(exc))
        return False
    return True


async def _probe_shallow_since(location: GitLocation, boundary: frozenset[str]) -> int | None:
    """Fallback timestamp lookup when shallow boundary OIDs were not seen in the walk."""
    if not boundary or len(boundary) > 256:
        return None
    stdin_payload = ("\n".join(sorted(boundary)) + "\n").encode("ascii")
    try:
        raw = await run_git_at(
            [
                *_mailmap_args(location),
                "log",
                *GIT_NO_DRIVER_ARGS,
                "--no-walk",
                "--ignore-missing",
                "--format=%at",
                "--stdin",
            ],
            location,
            stdin_bytes=stdin_payload,
        )
    except GitError:
        return None
    timestamps = [
        _parse_git_timestamp(line)
        for line in raw.decode("ascii", errors="replace").splitlines()
        if line.strip()
    ]
    return min(timestamps) if timestamps else None


async def _stream_log_walk(
    location: GitLocation,
    *,
    stdin_revisions: Sequence[str],
    head_oid: str | None,
    max_commits: int,
    prefix_stride: int,
    timeout_s: float,
    boundary: frozenset[str] | None,
    on_first_commit: Callable[[PulseCommitSummary], None] | None = None,
    on_checkpoint: Callable[[int], None] | None = None,
) -> _WalkResult:
    """Stream one ``git log`` header walk via ``spawn_git_at`` in bounded 64 KiB chunks."""
    if not stdin_revisions:
        return _WalkResult(
            commit_timestamps=array.array("q"),
            commit_authors=array.array("I"),
            commit_is_merge=bytearray(),
            authors=(),
            parent_map={},
            head_commit=None,
            newest_commit=None,
            first_commit_at=None,
            last_commit_at=None,
            truncated=False,
            covers_since=None,
            min_boundary_ts=None,
        )

    args = [
        *_mailmap_args(location),
        "log",
        *GIT_NO_DRIVER_ARGS,
        "-z",
        f"-n{max_commits + 1}",
        f"--format={_PULSE_LOG_FORMAT}",
        "--stdin",
    ]
    stdin_payload = ("\n".join(stdin_revisions) + "\n").encode("ascii")

    timestamps: array.array[int] = array.array("q")
    author_indices: array.array[int] = array.array("I")
    is_merges = bytearray()
    authors_by_key: dict[str, int] = {}
    authors_list: list[_MutableAuthor] = []
    parent_map: dict[str, tuple[str | None, int]] = {}
    head_commit: _CommitHead | None = None
    newest_commit: _CommitHead | None = None
    first_commit_at: int | None = None
    last_commit_at: int | None = None
    min_boundary_ts: int | None = None
    truncated = False
    scanned = 0
    published_first = False

    def consume(raw_record: bytes) -> None:
        nonlocal head_commit, newest_commit, first_commit_at, last_commit_at
        nonlocal min_boundary_ts, truncated, scanned, published_first

        if not raw_record:
            return
        text = raw_record.decode("utf-8", errors="replace")
        fields = text.split(_FIELD_SEP, _PULSE_LOG_FIELD_COUNT - 1)
        if len(fields) != _PULSE_LOG_FIELD_COUNT:
            return
        oid, parents_raw, authored_raw, committed_raw, author_name, author_email, subject = fields
        if not is_full_revision(oid):
            return

        if scanned >= max_commits:
            truncated = True
            return

        scanned += 1
        authored_at = _parse_git_timestamp(authored_raw)
        committed_at = _parse_git_timestamp(committed_raw)

        parent_tokens = [p for p in parents_raw.split(" ") if is_full_revision(p)]
        first_parent = parent_tokens[0] if parent_tokens else None
        is_merge = 1 if len(parent_tokens) > 1 else 0
        # Record committed_at (%ct) on the first-parent spine so rebased/cherry-picked
        # commits whose author dates predate a window cutoff still measure landed net churn.
        parent_map[oid] = (first_parent, committed_at)

        key = _contributor_key(author_name, author_email)
        cleaned_name = author_name.strip()
        bot = is_bot_author(author_name, author_email)
        idx = authors_by_key.get(key)
        if idx is None:
            idx = len(authors_list)
            authors_by_key[key] = idx
            cid = f"git:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"
            authors_list.append(
                _MutableAuthor(
                    key=key,
                    contributor_id=cid,
                    display_name=cleaned_name if cleaned_name else "Unknown",
                    display_name_ts=authored_at if cleaned_name else _NO_NAME_TS,
                    display_name_oid=oid if cleaned_name else "",
                    sample_commit_oid=oid,
                    sample_commit_ts=authored_at,
                    is_bot=bot,
                    commits=1,
                    first_commit_at=authored_at,
                    last_commit_at=authored_at,
                )
            )
        else:
            entry = authors_list[idx]
            entry.commits += 1
            if authored_at < entry.first_commit_at:
                entry.first_commit_at = authored_at
            if authored_at > entry.last_commit_at:
                entry.last_commit_at = authored_at
            if (authored_at, oid) > (entry.sample_commit_ts, entry.sample_commit_oid):
                entry.sample_commit_ts = authored_at
                entry.sample_commit_oid = oid
            if cleaned_name and (authored_at, oid) > (
                entry.display_name_ts,
                entry.display_name_oid,
            ):
                entry.display_name = cleaned_name
                entry.display_name_ts = authored_at
                entry.display_name_oid = oid
            if bot:
                entry.is_bot = True

        timestamps.append(authored_at)
        author_indices.append(idx)
        is_merges.append(is_merge)

        if first_commit_at is None or authored_at < first_commit_at:
            first_commit_at = authored_at
        if last_commit_at is None or authored_at > last_commit_at:
            last_commit_at = authored_at
        if (
            boundary
            and oid in boundary
            and (min_boundary_ts is None or authored_at < min_boundary_ts)
        ):
            min_boundary_ts = authored_at

        commit_head = _CommitHead(
            oid=oid,
            authored_at=authored_at,
            committed_at=committed_at,
            author_idx=idx,
            subject=subject,
        )
        if head_oid is not None and oid == head_oid:
            head_commit = commit_head
        if newest_commit is None or (committed_at, authored_at, oid) > (
            newest_commit.committed_at,
            newest_commit.authored_at,
            newest_commit.oid,
        ):
            newest_commit = commit_head

        if not published_first and on_first_commit is not None:
            published_first = True
            on_first_commit(_make_commit_summary(commit_head, authors_list[idx].freeze()))
        if prefix_stride > 0 and scanned % prefix_stride == 0 and on_checkpoint is not None:
            on_checkpoint(scanned)

    proc = await spawn_git_at(args, location, pipe_stdin=True)
    returncode = 0
    stderr = b""
    try:
        async with asyncio.timeout(timeout_s):
            stderr_task = asyncio.create_task(_read_stderr(proc.stderr))
            stdin_task = asyncio.create_task(_write_stdin(proc.stdin, stdin_payload))
            try:
                assert proc.stdout is not None
                pending = bytearray()
                while chunk := await proc.stdout.read(_STREAM_CHUNK_BYTES):
                    start = 0
                    while True:
                        nul = chunk.find(b"\x00", start)
                        if nul == -1:
                            tail = chunk[start:]
                            if len(pending) + len(tail) > _MAX_RECORD_BYTES:
                                raise GitError("git log commit record exceeded safety limit")
                            pending.extend(tail)
                            break
                        if pending:
                            pending.extend(chunk[start:nul])
                            consume(bytes(pending))
                            pending.clear()
                        else:
                            consume(chunk[start:nul])
                        start = nul + 1
                if pending:
                    consume(bytes(pending))
                    pending.clear()
                await stdin_task
                returncode = await proc.wait()
                stderr = await stderr_task
            finally:
                for task in (stdin_task, stderr_task):
                    if not task.done():
                        task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await task
    except TimeoutError:
        raise GitTimeoutError("git pulse history walk timed out and was terminated") from None
    finally:
        await terminate_git_process(proc)

    if returncode != 0:
        raise GitCommandError(args, returncode, stderr.decode("utf-8", errors="replace"))

    frozen_authors = tuple(author.freeze() for author in authors_list)
    covers_since = first_commit_at if truncated else None
    return _WalkResult(
        commit_timestamps=timestamps,
        commit_authors=author_indices,
        commit_is_merge=is_merges,
        authors=frozen_authors,
        parent_map=parent_map,
        head_commit=head_commit,
        newest_commit=newest_commit,
        first_commit_at=first_commit_at,
        last_commit_at=last_commit_at,
        truncated=truncated,
        covers_since=covers_since,
        min_boundary_ts=min_boundary_ts,
    )


async def _measure_window_churn(
    location: GitLocation, *, base_oid: str, head_oid: str
) -> PulseChurn:
    """Compute net window churn via ONE ``git diff --shortstat --no-renames``."""
    args = [
        *_mailmap_args(location),
        "diff",
        *GIT_NO_DRIVER_ARGS,
        "--shortstat",
        "--no-renames",
        "--submodule=short",
        base_oid,
        head_oid,
        "--",
    ]
    # Pin LC_ALL=C on local checkouts so --shortstat stays English in every locale;
    # STORE_READ_POLICY already pins LC_ALL=C on repository stores.
    policy = (
        None
        if location.target is not None
        else replace(READ_POLICY, extra_env={**(READ_POLICY.extra_env or {}), "LC_ALL": "C"})
    )
    try:
        raw = await run_git_at(args, location, policy=policy)
    except GitTimeoutError:
        return PulseChurn(state=PulseChurnState.unknown, reason=PulseChurnReason.too_costly)
    except GitCommandError as exc:
        summary = exc.stderr_summary.lower()
        if any(marker in summary for marker in _MISSING_OBJECT_MARKERS):
            return PulseChurn(
                state=PulseChurnState.unknown, reason=PulseChurnReason.objects_unavailable
            )
        log.warning("pulse window churn diff failed: %s", failure_detail(exc))
        return PulseChurn(state=PulseChurnState.unknown, reason=PulseChurnReason.git_failed)
    except GitError as exc:
        log.warning("pulse window churn error: %s", failure_detail(exc))
        return PulseChurn(state=PulseChurnState.unknown, reason=PulseChurnReason.git_failed)

    files, additions, deletions = _parse_shortstat(raw)
    return PulseChurn(
        state=PulseChurnState.ready,
        files=files,
        additions=additions,
        deletions=deletions,
        exact=True,
        reason=None,
    )


# ── Index Assembly, Fast-Forward Merge, and Window Projection ────────────────


def _merge_authors(
    base: Sequence[_AuthorRecord], delta: Sequence[_AuthorRecord]
) -> tuple[tuple[_AuthorRecord, ...], dict[int, int]]:
    """Merge *delta* author table into *base* with exact cold-walk parity."""
    merged: list[_AuthorRecord] = list(base)
    by_key: dict[str, int] = {author.key: i for i, author in enumerate(merged)}
    delta_remap: dict[int, int] = {}

    for delta_idx, incoming in enumerate(delta):
        existing_idx = by_key.get(incoming.key)
        if existing_idx is None:
            new_idx = len(merged)
            by_key[incoming.key] = new_idx
            merged.append(incoming)
            delta_remap[delta_idx] = new_idx
        else:
            existing = merged[existing_idx]
            if (incoming.sample_commit_ts, incoming.sample_commit_oid) > (
                existing.sample_commit_ts,
                existing.sample_commit_oid,
            ):
                sample_oid = incoming.sample_commit_oid
                sample_ts = incoming.sample_commit_ts
            else:
                sample_oid = existing.sample_commit_oid
                sample_ts = existing.sample_commit_ts

            if (incoming.display_name_ts, incoming.display_name_oid) > (
                existing.display_name_ts,
                existing.display_name_oid,
            ):
                display_name = incoming.display_name
                display_name_ts = incoming.display_name_ts
                display_name_oid = incoming.display_name_oid
            else:
                display_name = existing.display_name
                display_name_ts = existing.display_name_ts
                display_name_oid = existing.display_name_oid

            merged[existing_idx] = _AuthorRecord(
                key=existing.key,
                contributor_id=existing.contributor_id,
                display_name=display_name,
                display_name_ts=display_name_ts,
                display_name_oid=display_name_oid,
                sample_commit_oid=sample_oid,
                sample_commit_ts=sample_ts,
                is_bot=existing.is_bot or incoming.is_bot,
                commits=existing.commits + incoming.commits,
                first_commit_at=min(existing.first_commit_at, incoming.first_commit_at),
                last_commit_at=max(existing.last_commit_at, incoming.last_commit_at),
            )
            delta_remap[delta_idx] = existing_idx

    return tuple(merged), delta_remap


def _splice_first_parent_chain(
    new_tip: str,
    delta_parent_map: Mapping[str, tuple[str | None, int]],
    old_chain: Sequence[tuple[str, int]],
    old_complete: bool,
) -> tuple[tuple[tuple[str, int], ...], bool] | None:
    """Splice *new_tip*'s first-parent prefix onto *old_chain*, or return ``None`` to fall back."""
    old_pos = {oid: i for i, (oid, _ts) in enumerate(old_chain)}
    prefix: list[tuple[str, int]] = []
    seen: set[str] = set()
    cursor = new_tip

    while cursor not in seen:
        if cursor in old_pos:
            return tuple(prefix) + tuple(old_chain[old_pos[cursor] :]), old_complete
        entry = delta_parent_map.get(cursor)
        if entry is None:
            # First-parent chain entered old_tip's reachability off old_tip's first-parent spine.
            return None
        seen.add(cursor)
        first_parent, committed_at = entry
        prefix.append((cursor, committed_at))
        if first_parent is None:
            return tuple(prefix), True
        cursor = first_parent
    return None


def _index_generation(
    *,
    scope: PulseScope,
    head_oid: str | None,
    commits_default: int | None,
    commits_all: int | None,
    first_commit_at: int | None,
    last_commit_at: int | None,
    truncated: bool,
    shallow: bool,
    shallow_since: int | None,
    refs: _RefSnapshot,
) -> str:
    return _compute_generation(
        "ready",
        scope.value,
        head_oid or "",
        commits_default,
        commits_all,
        first_commit_at,
        last_commit_at,
        truncated,
        shallow,
        shallow_since,
        refs.default_branch or "",
        refs.branches_count,
        refs.tags_count,
        ",".join(f"{b.name}:{b.oid}" for b in refs.active_branches),
    )


def _find_window_base(
    index: PulseIndex, *, cutoff: int, now: int
) -> tuple[str | None, str | None, int, PulseChurnReason | None]:
    """Resolve ``(base_oid, tip_oid)`` on the default/served branch first-parent chain.

    Uses committer timestamps (``%ct``) stored on :attr:`PulseIndex.first_parent_chain` so
    rebased, cherry-picked, and fast-forwarded commits whose author dates predate *cutoff*
    still measure the net change that landed during ``[cutoff, now]``.

    Returns ``(base_oid, tip_oid, spine_commits, None)`` when diffable (where
    ``base_oid == tip_oid`` means zero commits landed on the first-parent chain inside
    ``[cutoff, now]``), or ``(None, None, 0, reason)`` when churn cannot be computed
    honestly.
    """
    if index.head_oid is None:
        return None, None, 0, None
    if index.shallow:
        return None, None, 0, PulseChurnReason.history_unavailable
    if not index.first_parent_chain:
        return None, None, 0, PulseChurnReason.history_unavailable

    first_in_window: int | None = None
    last_in_window: int | None = None
    for idx, (_oid, ts) in enumerate(index.first_parent_chain):
        if cutoff <= ts <= now:
            if first_in_window is None:
                first_in_window = idx
            last_in_window = idx

    if first_in_window is None or last_in_window is None:
        if not index.first_parent_complete and index.first_parent_chain[-1][1] > now:
            return None, None, 0, PulseChurnReason.history_unavailable
        return index.head_oid, index.head_oid, 0, None

    tip_oid = index.first_parent_chain[first_in_window][0]
    spine_commits = last_in_window - first_in_window + 1
    if last_in_window + 1 < len(index.first_parent_chain):
        return index.first_parent_chain[last_in_window + 1][0], tip_oid, spine_commits, None
    if not index.first_parent_complete:
        return None, None, spine_commits, PulseChurnReason.history_unavailable
    return empty_tree_oid(index.object_format), tip_oid, spine_commits, None


def project_pulse(
    index: PulseIndex,
    *,
    window: PulseWindow,
    now: int,
    served_ref: str | None,
    churn: PulseChurn,
) -> GitPulseResponse:
    """Project a settled :class:`PulseIndex` into one windowed :class:`GitPulseResponse`."""
    total_scanned = len(index.commit_timestamps)
    timestamps = index.commit_timestamps
    author_ids = index.commit_authors
    merges = index.commit_is_merge

    latest_commit = (
        None
        if index.latest_commit is None
        else _make_commit_summary(
            index.latest_commit, index.authors[index.latest_commit.author_idx]
        )
    )
    timeframe = PulseTimeframe(
        first_commit_at=(
            None if index.first_commit_at is None else format_utc_timestamp(index.first_commit_at)
        ),
        last_commit_at=(
            None if index.last_commit_at is None else format_utc_timestamp(index.last_commit_at)
        ),
    )

    weekday_counts = [0, 0, 0, 0, 0, 0, 0]
    commits_window = 0
    non_merge_window = 0
    window_author_commits: dict[int, int] = {}
    window_author_first: dict[int, int] = {}
    window_author_last: dict[int, int] = {}

    if window is PulseWindow.all:
        if total_scanned == 0 or index.first_commit_at is None or index.last_commit_at is None:
            cadence = PulseCadence(unit=PulseCadenceUnit.week, buckets=())
        else:
            unit, grid = _build_all_cadence_grid(index.first_commit_at, index.last_commit_at)
            bucket_commits = [0] * len(grid)
            bucket_authors: list[set[int]] = [set() for _ in range(len(grid))]
            # Precompute start timestamps for binary search (<= 52 entries).
            starts = [s for s, _e in grid]
            n_buckets = len(grid)

            for i in range(total_scanned):
                ts = timestamps[i]
                aidx = author_ids[i]
                commits_window += 1
                if not merges[i]:
                    non_merge_window += 1
                weekday_counts[_weekday_index(ts)] += 1

                # Find bucket via binary search over starts (grid <= 52 buckets).
                lo, hi = 0, n_buckets - 1
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if starts[mid] <= ts:
                        lo = mid
                    else:
                        hi = mid - 1
                bucket_commits[lo] += 1
                bucket_authors[lo].add(aidx)

            cadence = PulseCadence(
                unit=unit,
                buckets=tuple(
                    PulseCadenceBucket(
                        start=format_utc_timestamp(start_s),
                        end=format_utc_timestamp(end_s),
                        commits=bucket_commits[b],
                        authors=len(bucket_authors[b]),
                    )
                    for b, (start_s, end_s) in enumerate(grid)
                ),
            )

        # Lifetime contributor tallies are already exact on ``index.authors``.
        contributors_window = len(index.authors)
        ranked_all = sorted(
            index.authors,
            key=lambda a: (-a.commits, -a.last_commit_at, a.contributor_id),
        )[:OVERVIEW_TOP_CONTRIBUTORS]
        top_contributors = tuple(
            PulseContributorSummary(
                type="contributor",
                id=a.contributor_id,
                href=f"/view/#contributor={a.contributor_id}",
                title=a.display_name,
                updated_at=format_utc_timestamp(a.last_commit_at),
                actor=Actor(
                    name=a.display_name,
                    login=None,
                    avatar_url=None,
                    is_bot=a.is_bot,
                    contributor_id=a.contributor_id,
                ),
                commits=a.commits,
                share=round(a.commits / commits_window, 4) if commits_window > 0 else 0.0,
                first_commit_at=format_utc_timestamp(a.first_commit_at),
                last_commit_at=format_utc_timestamp(a.last_commit_at),
                is_bot=a.is_bot,
                emails_count=1,
                sample_commit_oid=a.sample_commit_oid,
            )
            for a in ranked_all
        )
    else:
        duration_s, unit_name, bucket_count, step_s = _BOUNDED_WINDOWS[window.value]
        cutoff = max(0, now - duration_s)
        unit = PulseCadenceUnit(unit_name)
        if now >= duration_s:
            grid = [(cutoff + b * step_s, cutoff + (b + 1) * step_s) for b in range(bucket_count)]
        elif now == 0:
            grid = [(0, 0)]
        else:
            effective_count = min(bucket_count, math.ceil(now / step_s))
            grid = [(b * step_s, min(now, (b + 1) * step_s)) for b in range(effective_count)]
        effective_buckets = len(grid)
        bucket_commits = [0] * effective_buckets
        bucket_authors = [set() for _ in range(effective_buckets)]

        for i in range(total_scanned):
            ts = timestamps[i]
            if ts < cutoff or ts > now:
                continue
            aidx = author_ids[i]
            commits_window += 1
            if not merges[i]:
                non_merge_window += 1
            weekday_counts[_weekday_index(ts)] += 1

            bidx = (ts - cutoff) // step_s
            if bidx >= effective_buckets:
                bidx = effective_buckets - 1
            bucket_commits[bidx] += 1
            bucket_authors[bidx].add(aidx)

            prev = window_author_commits.get(aidx)
            if prev is None:
                window_author_commits[aidx] = 1
                window_author_first[aidx] = ts
                window_author_last[aidx] = ts
            else:
                window_author_commits[aidx] = prev + 1
                if ts < window_author_first[aidx]:
                    window_author_first[aidx] = ts
                if ts > window_author_last[aidx]:
                    window_author_last[aidx] = ts

        if total_scanned == 0:
            cadence = PulseCadence(unit=unit, buckets=())
        else:
            cadence = PulseCadence(
                unit=unit,
                buckets=tuple(
                    PulseCadenceBucket(
                        start=format_utc_timestamp(start_s),
                        end=format_utc_timestamp(end_s),
                        commits=bucket_commits[b],
                        authors=len(bucket_authors[b]),
                    )
                    for b, (start_s, end_s) in enumerate(grid)
                ),
            )

        contributors_window = len(window_author_commits)
        ranked_window = sorted(
            window_author_commits.items(),
            key=lambda item: (
                -item[1],
                -window_author_last[item[0]],
                index.authors[item[0]].contributor_id,
            ),
        )[:OVERVIEW_TOP_CONTRIBUTORS]
        top_contributors = tuple(
            PulseContributorSummary(
                type="contributor",
                id=index.authors[aidx].contributor_id,
                href=f"/view/#contributor={index.authors[aidx].contributor_id}",
                title=index.authors[aidx].display_name,
                updated_at=format_utc_timestamp(window_author_last[aidx]),
                actor=Actor(
                    name=index.authors[aidx].display_name,
                    login=None,
                    avatar_url=None,
                    is_bot=index.authors[aidx].is_bot,
                    contributor_id=index.authors[aidx].contributor_id,
                ),
                commits=c_count,
                share=round(c_count / commits_window, 4) if commits_window > 0 else 0.0,
                first_commit_at=format_utc_timestamp(window_author_first[aidx]),
                last_commit_at=format_utc_timestamp(window_author_last[aidx]),
                is_bot=index.authors[aidx].is_bot,
                emails_count=1,
                sample_commit_oid=index.authors[aidx].sample_commit_oid,
            )
            for aidx, c_count in ranked_window
        )

    return GitPulseResponse(
        is_repo=True,
        generation=index.generation,
        scope=index.scope,
        window=window,
        default_branch=index.refs.default_branch,
        served_ref=served_ref,
        shallow=index.shallow,
        shallow_since=(
            None if index.shallow_since is None else format_utc_timestamp(index.shallow_since)
        ),
        progress=PulseProgress(
            state=PulseProgressState.ready,
            commits_scanned=total_scanned,
            truncated=index.truncated,
            covers_since=(
                None if index.covers_since is None else format_utc_timestamp(index.covers_since)
            ),
            reason=None,
        ),
        totals=PulseTotals(
            commits_default=index.commits_default,
            commits_all=index.commits_all,
            commits_window=commits_window,
            non_merge_window=non_merge_window,
            branches=index.refs.branches_count,
            tags=index.refs.tags_count,
            contributors_total=len(index.authors),
            contributors_window=contributors_window,
        ),
        timeframe=timeframe,
        latest_commit=latest_commit,
        cadence=cadence,
        by_weekday=(
            weekday_counts[0],
            weekday_counts[1],
            weekday_counts[2],
            weekday_counts[3],
            weekday_counts[4],
            weekday_counts[5],
            weekday_counts[6],
        ),
        active_branches=index.refs.active_branches,
        top_contributors=top_contributors,
        churn=churn,
    )


def _provisional_response(
    *,
    state: PulseProgressState,
    scope: PulseScope,
    window: PulseWindow,
    served_ref: str | None,
    head_oid: str | None,
    commits_scanned: int,
    latest_commit: PulseCommitSummary | None,
    include_churn: bool,
    reason: str | None = None,
) -> GitPulseResponse:
    """Honest provisional envelope while indexing or after failure (zero fabricated counts)."""
    if not include_churn:
        churn = PulseChurn(state=PulseChurnState.skipped, reason=PulseChurnReason.not_requested)
    elif window is PulseWindow.all:
        churn = PulseChurn(state=PulseChurnState.skipped, reason=PulseChurnReason.unbounded_window)
    elif state is PulseProgressState.failed:
        churn = PulseChurn(state=PulseChurnState.unknown, reason=PulseChurnReason.git_failed)
    else:
        churn = PulseChurn(state=PulseChurnState.skipped, reason=PulseChurnReason.indexing)

    generation = _compute_generation(
        state.value,
        scope.value,
        head_oid or "",
        commits_scanned,
        reason or "",
    )
    return GitPulseResponse(
        is_repo=True,
        generation=generation,
        scope=scope,
        window=window,
        default_branch=served_ref,
        served_ref=served_ref,
        shallow=False,
        shallow_since=None,
        progress=PulseProgress(
            state=state,
            commits_scanned=commits_scanned,
            truncated=False,
            covers_since=None,
            reason=reason,
        ),
        totals=PulseTotals(),
        timeframe=PulseTimeframe(),
        latest_commit=latest_commit,
        cadence=PulseCadence(unit=_default_cadence_unit(window), buckets=()),
        by_weekday=None,
        active_branches=(),
        top_contributors=(),
        churn=churn,
    )


async def build_unborn_pulse(
    location: GitLocation,
    *,
    scope: PulseScope,
    window: PulseWindow,
    include_churn: bool,
    served_ref: str | None,
    state: str | None = None,
) -> GitPulseResponse:
    """Ready empty pulse envelope for a repository whose HEAD is unborn."""
    refs = await _read_refs_snapshot(location, served_ref=served_ref)
    commits_all: int | None = 0
    if refs.branches_count > 0 or refs.tags_count > 0:
        try:
            all_scope = await current_history_scope(location, wants_all=True, state=state)
        except GitError:
            commits_all = None
        else:
            commits_all = await _rev_list_count(location, all_scope.arguments)
    if not include_churn:
        churn = PulseChurn(state=PulseChurnState.skipped, reason=PulseChurnReason.not_requested)
    elif window is PulseWindow.all:
        churn = PulseChurn(state=PulseChurnState.skipped, reason=PulseChurnReason.unbounded_window)
    else:
        churn = PulseChurn(
            state=PulseChurnState.ready,
            files=0,
            additions=0,
            deletions=0,
            exact=True,
            reason=None,
        )
    gen_parts: list[object] = [
        "unborn",
        scope.value,
        refs.default_branch or "",
        refs.branches_count,
        refs.tags_count,
    ]
    if commits_all:
        gen_parts.append(commits_all)
    generation = _compute_generation(*gen_parts)
    return GitPulseResponse(
        is_repo=True,
        generation=generation,
        scope=scope,
        window=window,
        default_branch=refs.default_branch,
        served_ref=served_ref,
        shallow=False,
        shallow_since=None,
        progress=PulseProgress(
            state=PulseProgressState.ready,
            commits_scanned=0,
            truncated=False,
            covers_since=None,
            reason=None,
        ),
        totals=PulseTotals(
            commits_default=0,
            commits_all=commits_all,
            commits_window=0,
            non_merge_window=0,
            branches=refs.branches_count,
            tags=refs.tags_count,
            contributors_total=0,
            contributors_window=0,
        ),
        timeframe=PulseTimeframe(),
        latest_commit=None,
        cadence=PulseCadence(unit=_default_cadence_unit(window), buckets=()),
        by_weekday=(0, 0, 0, 0, 0, 0, 0),
        active_branches=refs.active_branches,
        top_contributors=(),
        churn=churn,
    )


# ── Background Single-Flight Service & Lifespan Management ───────────────────

type _SlotKey = tuple[str, PulseScope]
type _ChurnKey = tuple[str, str, str]


def _cancel_task(task: asyncio.Task[Any]) -> None:
    """Cancel *task* safely whether called from its owning event loop or another thread."""
    if task.done():
        return
    loop = task.get_loop()
    if loop.is_closed():
        return
    try:
        if asyncio.get_running_loop() is loop:
            task.cancel()
            return
    except RuntimeError:
        pass
    with contextlib.suppress(RuntimeError):
        loop.call_soon_threadsafe(task.cancel)


def _can_reuse_prior(
    prior: PulseIndex | None,
    *,
    shallow: bool,
    boundary: frozenset[str] | None,
    graph_clean: bool,
) -> bool:
    """Return True iff *prior*'s commit graph is provably valid to reuse or extend.

    Rejects reuse when shallow boundaries failed closed (``None``) or when ``info/grafts``
    or ``refs/replace/*`` are present (or were present on *prior*).
    """
    return (
        prior is not None
        and graph_clean
        and prior.graph_clean
        and boundary is not None
        and prior.shallow_boundary is not None
        and prior.shallow == shallow
        and prior.shallow_boundary == boundary
    )


class PulseIndexService:
    """Bounded, single-flight background history indexer for ``GET /api/git/pulse``."""

    def __init__(
        self,
        *,
        max_commits: int = PULSE_MAX_COMMITS,
        prefix_commits: int = PULSE_PREFIX_COMMITS,
        churn_max_commits: int = PULSE_CHURN_MAX_COMMITS,
        max_reads: int = PULSE_MAX_CONCURRENT_READS,
        retry_after_s: float = PULSE_RETRY_AFTER_S,
        walk_timeout_s: float = GIT_SUBPROCESS_TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_commits = max_commits
        self._prefix_commits = prefix_commits
        self._churn_max_commits = churn_max_commits
        self._max_reads = max_reads
        self._retry_after_s = retry_after_s
        self._walk_timeout_s = walk_timeout_s
        self._clock = clock
        self._gate: asyncio.Semaphore | None = None
        self._ready: OrderedDict[_SlotKey, PulseIndex] = OrderedDict()
        # Most recent completed default-scope index per location identity for fast-forward bases.
        self._prior_default: OrderedDict[str, PulseIndex] = OrderedDict()
        # One-shot settled result for uncached (ref_state=None) sync=0 polling convergence.
        self._ephemeral_ready: OrderedDict[_SlotKey, PulseIndex] = OrderedDict()
        self._jobs: dict[_SlotKey, asyncio.Task[PulseIndex | None]] = {}
        self._in_progress: dict[_SlotKey, _InProgress] = {}
        # (failed_monotonic, state_token, reason)
        self._failures: OrderedDict[_SlotKey, tuple[float, str | None, str]] = OrderedDict()
        self._churn_cache: OrderedDict[_ChurnKey, PulseChurn] = OrderedDict()

    def _semaphore(self) -> asyncio.Semaphore:
        if self._gate is None:
            self._gate = asyncio.Semaphore(self._max_reads)
        return self._gate

    def _failed_recently(self, slot: _SlotKey, state: str | None) -> str | None:
        failure = self._failures.get(slot)
        if failure is None:
            return None
        failed_at, failed_token, reason = failure
        # If ref_state moved away from the state that failed, retry immediately.
        if failed_token != state:
            self._failures.pop(slot, None)
            return None
        if self._clock() - failed_at < self._retry_after_s:
            return reason
        self._failures.pop(slot, None)
        return None

    def _record_failure(self, slot: _SlotKey, state: str | None, reason: str) -> None:
        self._failures[slot] = (self._clock(), state, reason)
        self._failures.move_to_end(slot)
        while len(self._failures) > _MAX_FAILURE_ENTRIES:
            self._failures.popitem(last=False)

    def _store_ready(self, slot: _SlotKey, index: PulseIndex) -> None:
        self._ready[slot] = index
        self._ready.move_to_end(slot)
        while len(self._ready) > _MAX_READY_ENTRIES:
            self._ready.popitem(last=False)
        if slot[1] is PulseScope.default:
            self._prior_default[slot[0]] = index
            self._prior_default.move_to_end(slot[0])
            while len(self._prior_default) > _MAX_READY_ENTRIES:
                self._prior_default.popitem(last=False)

    def _store_ephemeral_ready(self, slot: _SlotKey, index: PulseIndex) -> None:
        self._ephemeral_ready[slot] = index
        self._ephemeral_ready.move_to_end(slot)
        while len(self._ephemeral_ready) > _MAX_READY_ENTRIES:
            self._ephemeral_ready.popitem(last=False)

    def cancel_location(self, identity: str) -> None:
        """Cancel any in-flight pulse walks for *identity* (e.g., when switching a pin)."""
        for slot in [k for k in list(self._jobs) if k[0] == identity]:
            task = self._jobs.pop(slot, None)
            self._in_progress.pop(slot, None)
            if task is not None:
                _cancel_task(task)

    def clear_sync(self) -> None:
        """Synchronously drop caches and signal running tasks to cancel (root-swap hook)."""
        tasks = list(self._jobs.values())
        self._jobs.clear()
        self._in_progress.clear()
        self._ready.clear()
        self._prior_default.clear()
        self._ephemeral_ready.clear()
        self._failures.clear()
        self._churn_cache.clear()
        self._gate = None
        for task in tasks:
            _cancel_task(task)

    async def close_all(self) -> None:
        """Cancel and await every in-flight walk so every Git child is reaped cleanly."""
        tasks = list(self._jobs.values())
        self._jobs.clear()
        self._in_progress.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._ready.clear()
        self._prior_default.clear()
        self._ephemeral_ready.clear()
        self._failures.clear()
        self._churn_cache.clear()
        self._gate = None

    async def get_pulse(
        self,
        *,
        location: GitLocation,
        context: RepoContext,
        scope: PulseScope,
        window: PulseWindow,
        include_churn: bool,
        sync: bool,
        now: int,
        state: str | None,
        served_ref: str | None,
    ) -> GitPulseResponse:
        """Return a ready, indexing, or failed pulse snapshot for the active location."""
        head_oid = context.head["revision"]
        slot: _SlotKey = (location.identity, scope)

        # 1. Exact warm hit when ref_state is named and matches.
        if state is not None:
            ready = self._ready.get(slot)
            if ready is not None and ready.state_token == state and ready.head_oid == head_oid:
                self._ready.move_to_end(slot)
                return await self._project_with_churn(
                    location=location,
                    index=ready,
                    window=window,
                    include_churn=include_churn,
                    now=now,
                    served_ref=served_ref,
                )
        elif not sync:
            # One-shot convergence delivery for uncached (ref_state=None) sync=0 pollers.
            ephemeral = self._ephemeral_ready.pop(slot, None)
            if ephemeral is not None and ephemeral.head_oid == head_oid:
                return await self._project_with_churn(
                    location=location,
                    index=ephemeral,
                    window=window,
                    include_churn=include_churn,
                    now=now,
                    served_ref=served_ref,
                )

        # 2. Failure cooldown check (only skip respawn while state matches failed state).
        recent_failure = self._failed_recently(slot, state)
        if recent_failure is not None:
            return _provisional_response(
                state=PulseProgressState.failed,
                scope=scope,
                window=window,
                served_ref=served_ref,
                head_oid=head_oid,
                commits_scanned=0,
                latest_commit=None,
                include_churn=include_churn,
                reason=recent_failure,
            )

        # 3. Single-flight job management: join matching task or cancel superseded one.
        task = self._jobs.get(slot)
        progress = self._in_progress.get(slot)
        replaced_progress: _InProgress | None = None
        if task is not None and not task.done():
            same_target = (
                progress is not None
                and progress.target_token == state
                and progress.head_oid == head_oid
            )
            if not same_target:
                replaced_progress = progress
                _cancel_task(task)
                self._jobs.pop(slot, None)
                self._in_progress.pop(slot, None)
                task = None
                progress = None

        if task is None or task.done():
            progress = _InProgress(target_token=state, head_oid=head_oid)
            self._in_progress[slot] = progress
            task = asyncio.create_task(
                self._run_job(
                    slot=slot,
                    location=location,
                    head_oid=head_oid,
                    state=state,
                    served_ref=served_ref,
                    progress=progress,
                ),
                name=f"metabrowser-git-pulse-{scope.value}",
            )
            self._jobs[slot] = task
            if replaced_progress is not None:
                replaced_progress.replaced_by = (task, progress)

            def _cleanup(done: asyncio.Task[PulseIndex | None]) -> None:
                if self._jobs.get(slot) is done:
                    del self._jobs[slot]
                if self._in_progress.get(slot) is progress:
                    del self._in_progress[slot]

            task.add_done_callback(_cleanup)

        if not sync:
            assert progress is not None
            progress.has_async_poller = True
            return _provisional_response(
                state=PulseProgressState.indexing,
                scope=scope,
                window=window,
                served_ref=served_ref,
                head_oid=head_oid,
                commits_scanned=progress.commits_scanned,
                latest_commit=progress.latest_commit,
                include_churn=include_churn,
            )

        # sync=1: await the shared task through asyncio.shield so cancelling one caller
        # never kills the walk for concurrent waiters or sync=0 pollers.
        current_task = asyncio.current_task()
        index: PulseIndex | None = None
        for _attempt in range(3):
            try:
                index = await asyncio.shield(task)
            except asyncio.CancelledError:
                if (
                    current_task is not None and current_task.cancelling() > 0
                ) or not task.cancelled():
                    raise
                replacement = progress.replaced_by if progress is not None else None
                if replacement is not None:
                    task, progress = replacement
                    continue
                return _provisional_response(
                    state=PulseProgressState.failed,
                    scope=scope,
                    window=window,
                    served_ref=served_ref,
                    head_oid=head_oid,
                    commits_scanned=0,
                    latest_commit=None,
                    include_churn=include_churn,
                    reason="cancelled",
                )
            else:
                break
        else:
            active_progress = self._in_progress.get(slot)
            if active_progress is not None:
                return _provisional_response(
                    state=PulseProgressState.indexing,
                    scope=scope,
                    window=window,
                    served_ref=served_ref,
                    head_oid=active_progress.head_oid,
                    commits_scanned=active_progress.commits_scanned,
                    latest_commit=active_progress.latest_commit,
                    include_churn=include_churn,
                )
            return _provisional_response(
                state=PulseProgressState.failed,
                scope=scope,
                window=window,
                served_ref=served_ref,
                head_oid=head_oid,
                commits_scanned=0,
                latest_commit=None,
                include_churn=include_churn,
                reason="cancelled",
            )

        if index is None:
            active_state = progress.target_token if progress is not None else state
            active_head = progress.head_oid if progress is not None else head_oid
            reason = self._failed_recently(slot, active_state) or "git_failed"
            return _provisional_response(
                state=PulseProgressState.failed,
                scope=scope,
                window=window,
                served_ref=served_ref,
                head_oid=active_head,
                commits_scanned=0,
                latest_commit=None,
                include_churn=include_churn,
                reason=reason,
            )
        return await self._project_with_churn(
            location=location,
            index=index,
            window=window,
            include_churn=include_churn,
            now=now,
            served_ref=served_ref,
        )

    async def _project_with_churn(
        self,
        *,
        location: GitLocation,
        index: PulseIndex,
        window: PulseWindow,
        include_churn: bool,
        now: int,
        served_ref: str | None,
    ) -> GitPulseResponse:
        if not include_churn:
            churn = PulseChurn(state=PulseChurnState.skipped, reason=PulseChurnReason.not_requested)
            return project_pulse(index, window=window, now=now, served_ref=served_ref, churn=churn)
        if window is PulseWindow.all:
            churn = PulseChurn(
                state=PulseChurnState.skipped, reason=PulseChurnReason.unbounded_window
            )
            return project_pulse(index, window=window, now=now, served_ref=served_ref, churn=churn)

        # First project with a placeholder skipped churn to inspect exact commits_window.
        provisional_churn = PulseChurn(
            state=PulseChurnState.skipped, reason=PulseChurnReason.not_requested
        )
        projected = project_pulse(
            index, window=window, now=now, served_ref=served_ref, churn=provisional_churn
        )
        commits_window = projected.totals.commits_window or 0

        if index.shallow:
            churn = PulseChurn(
                state=PulseChurnState.unknown, reason=PulseChurnReason.history_unavailable
            )
        elif index.head_oid is None:
            churn = PulseChurn(
                state=PulseChurnState.ready,
                files=0,
                additions=0,
                deletions=0,
                exact=True,
                reason=None,
            )
        elif commits_window > self._churn_max_commits:
            churn = PulseChurn(
                state=PulseChurnState.skipped, reason=PulseChurnReason.too_many_commits
            )
        else:
            duration_s = _BOUNDED_WINDOWS[window.value][0]
            cutoff = max(0, now - duration_s)
            base_oid, tip_oid, spine_commits, refusal = _find_window_base(
                index, cutoff=cutoff, now=now
            )
            if spine_commits > self._churn_max_commits:
                churn = PulseChurn(
                    state=PulseChurnState.skipped, reason=PulseChurnReason.too_many_commits
                )
            elif refusal is not None or base_oid is None or tip_oid is None:
                churn = PulseChurn(
                    state=PulseChurnState.unknown,
                    reason=refusal or PulseChurnReason.history_unavailable,
                )
            elif base_oid == tip_oid:
                churn = PulseChurn(
                    state=PulseChurnState.ready,
                    files=0,
                    additions=0,
                    deletions=0,
                    exact=True,
                    reason=None,
                )
            else:
                churn_key: _ChurnKey = (location.identity, base_oid, tip_oid)
                cached = self._churn_cache.get(churn_key) if index.graph_clean else None
                if cached is not None:
                    self._churn_cache.move_to_end(churn_key)
                    churn = cached
                else:
                    churn = await _measure_window_churn(
                        location, base_oid=base_oid, head_oid=tip_oid
                    )
                    if churn.state is PulseChurnState.ready and index.graph_clean:
                        self._churn_cache[churn_key] = churn
                        self._churn_cache.move_to_end(churn_key)
                        while len(self._churn_cache) > _MAX_CHURN_ENTRIES:
                            self._churn_cache.popitem(last=False)

        return projected.model_copy(update={"churn": churn})

    async def _run_job(
        self,
        *,
        slot: _SlotKey,
        location: GitLocation,
        head_oid: str | None,
        state: str | None,
        served_ref: str | None,
        progress: _InProgress,
    ) -> PulseIndex | None:
        async with self._semaphore():
            return await self._build_index(
                slot=slot,
                location=location,
                head_oid=head_oid,
                state=state,
                served_ref=served_ref,
                progress=progress,
            )

    async def _build_index(
        self,
        *,
        slot: _SlotKey,
        location: GitLocation,
        head_oid: str | None,
        state: str | None,
        served_ref: str | None,
        progress: _InProgress,
    ) -> PulseIndex | None:
        _identity, scope = slot
        with event_log.span(
            "job",
            "git_pulse.read",
            attrs={"scope": scope.value, "head": head_oid or ""},
            announce=True,
        ) as span:
            try:
                index, derived = await self._compute_index(
                    location=location,
                    scope=scope,
                    head_oid=head_oid,
                    state=state,
                    served_ref=served_ref,
                    progress=progress,
                )
            except asyncio.CancelledError:
                span.end("cancelled")
                raise
            except GitTimeoutError as exc:
                log.warning("git pulse walk timed out: %s", failure_detail(exc))
                span.end("failed", reason="timeout")
                self._record_failure(slot, state, "timeout")
                return None
            except GitCommandError as exc:
                log.warning("git pulse walk failed: %s", failure_detail(exc))
                span.end(
                    "failed",
                    reason="git_failed",
                    stderr_tail=event_log.redact(exc.stderr_summary),
                    returncode=exc.returncode,
                )
                self._record_failure(slot, state, "git_failed")
                return None
            except GitError as exc:
                log.warning("git pulse walk error: %s", failure_detail(exc))
                span.end("failed", reason="git_failed", error=event_log.describe_error(exc))
                self._record_failure(slot, state, "git_failed")
                return None
            except Exception as exc:
                log.warning("git pulse walk error: %s", event_log.describe_error(exc))
                span.end("failed", reason="git_failed", error=event_log.describe_error(exc))
                self._record_failure(slot, state, "git_failed")
                return None
            else:
                self._failures.pop(slot, None)
                if state is not None:
                    # Only retain under *state* if refs did not move mid-walk.
                    after = await ref_state(location)
                    if after == state:
                        self._store_ready(slot, index)
                elif progress.has_async_poller:
                    self._store_ephemeral_ready(slot, index)
                span.end(
                    "ok",
                    commits=len(index.commit_timestamps),
                    truncated=index.truncated,
                    shallow=index.shallow,
                    derived=derived,
                )
                return index

    async def _compute_index(
        self,
        *,
        location: GitLocation,
        scope: PulseScope,
        head_oid: str | None,
        state: str | None,
        served_ref: str | None,
        progress: _InProgress,
    ) -> tuple[PulseIndex, bool]:
        common_dir = await _resolve_common_git_dir(location)
        boundary, has_grafts = await asyncio.to_thread(_read_boundary_and_grafts, common_dir)
        shallow = boundary is None or len(boundary) > 0
        object_format = await _resolve_object_format(location)
        refs = await _read_refs_snapshot(location, served_ref=served_ref)
        graph_clean = boundary is not None and not has_grafts and not refs.has_replace_refs

        def on_first(summary: PulseCommitSummary) -> None:
            progress.latest_commit = summary

        def on_checkpoint(count: int) -> None:
            progress.commits_scanned = count

        if scope is PulseScope.default:
            return await self._compute_default_index(
                location=location,
                head_oid=head_oid,
                state=state,
                object_format=object_format,
                shallow=shallow,
                boundary=boundary,
                graph_clean=graph_clean,
                refs=refs,
                on_first=on_first,
                on_checkpoint=on_checkpoint,
            )

        return await self._compute_all_index(
            location=location,
            head_oid=head_oid,
            state=state,
            object_format=object_format,
            shallow=shallow,
            boundary=boundary,
            graph_clean=graph_clean,
            refs=refs,
            on_first=on_first,
            on_checkpoint=on_checkpoint,
        )

    async def _compute_default_index(
        self,
        *,
        location: GitLocation,
        head_oid: str | None,
        state: str | None,
        object_format: ObjectFormat,
        shallow: bool,
        boundary: frozenset[str] | None,
        graph_clean: bool,
        refs: _RefSnapshot,
        on_first: Callable[[PulseCommitSummary], None],
        on_checkpoint: Callable[[int], None],
    ) -> tuple[PulseIndex, bool]:
        prior = self._prior_default.get(location.identity)
        derived = False

        # Reuse prior default commit index directly when HEAD, shallow boundary, and graph
        # overrides did not change (for example, when a tag or unrelated branch moved ref_state).
        if (
            _can_reuse_prior(prior, shallow=shallow, boundary=boundary, graph_clean=graph_clean)
            and prior is not None
            and head_oid is not None
            and prior.head_oid == head_oid
        ):
            commits_all = await self._resolve_commits_all(
                location=location,
                head_oid=head_oid,
                commits_default=prior.commits_default,
                state=state,
            )
            generation = _index_generation(
                scope=PulseScope.default,
                head_oid=head_oid,
                commits_default=prior.commits_default,
                commits_all=commits_all,
                first_commit_at=prior.first_commit_at,
                last_commit_at=prior.last_commit_at,
                truncated=prior.truncated,
                shallow=shallow,
                shallow_since=prior.shallow_since,
                refs=refs,
            )
            return (
                PulseIndex(
                    schema_version=1,
                    scope=PulseScope.default,
                    generation=generation,
                    state_token=state,
                    head_oid=head_oid,
                    object_format=object_format,
                    shallow=shallow,
                    shallow_boundary=boundary,
                    shallow_since=prior.shallow_since,
                    truncated=prior.truncated,
                    covers_since=prior.covers_since,
                    commits_default=prior.commits_default,
                    commits_all=commits_all,
                    first_commit_at=prior.first_commit_at,
                    last_commit_at=prior.last_commit_at,
                    latest_commit=prior.latest_commit,
                    commit_timestamps=prior.commit_timestamps,
                    commit_authors=prior.commit_authors,
                    commit_is_merge=prior.commit_is_merge,
                    authors=prior.authors,
                    first_parent_chain=prior.first_parent_chain,
                    first_parent_complete=prior.first_parent_complete,
                    refs=refs,
                    graph_clean=graph_clean,
                ),
                True,
            )

        # Try fast-forward incremental delta walk ``old_tip..new_tip`` when eligible.
        if (
            _can_reuse_prior(prior, shallow=shallow, boundary=boundary, graph_clean=graph_clean)
            and prior is not None
            and prior.head_oid is not None
            and head_oid is not None
            and prior.head_oid != head_oid
            and not prior.truncated
            and await _is_ancestor(location, prior.head_oid, head_oid)
        ):
            remaining = self._max_commits - len(prior.commit_timestamps)
            if remaining > 0:
                delta = await _stream_log_walk(
                    location,
                    stdin_revisions=(head_oid, f"^{prior.head_oid}"),
                    head_oid=head_oid,
                    max_commits=remaining,
                    prefix_stride=self._prefix_commits,
                    timeout_s=self._walk_timeout_s,
                    boundary=boundary,
                    on_first_commit=on_first,
                    on_checkpoint=on_checkpoint,
                )
                if not delta.truncated:
                    spliced = _splice_first_parent_chain(
                        head_oid,
                        delta.parent_map,
                        prior.first_parent_chain,
                        prior.first_parent_complete,
                    )
                    if spliced is not None:
                        fp_chain, fp_complete = spliced
                        merged_authors, remap = _merge_authors(prior.authors, delta.authors)
                        merged_ts = array.array("q", prior.commit_timestamps)
                        merged_ts.extend(delta.commit_timestamps)
                        merged_auth = array.array("I", prior.commit_authors)
                        merged_auth.extend(remap[idx] for idx in delta.commit_authors)
                        merged_merges = bytearray(prior.commit_is_merge)
                        merged_merges.extend(delta.commit_is_merge)

                        head_commit = (
                            None
                            if delta.head_commit is None
                            else _CommitHead(
                                oid=delta.head_commit.oid,
                                authored_at=delta.head_commit.authored_at,
                                committed_at=delta.head_commit.committed_at,
                                author_idx=remap[delta.head_commit.author_idx],
                                subject=delta.head_commit.subject,
                            )
                        )
                        if head_commit is None:
                            head_commit = prior.latest_commit

                        ts_candidates = [
                            t
                            for t in (prior.first_commit_at, delta.first_commit_at)
                            if t is not None
                        ]
                        first_at = min(ts_candidates) if ts_candidates else None
                        last_candidates = [
                            t for t in (prior.last_commit_at, delta.last_commit_at) if t is not None
                        ]
                        last_at = max(last_candidates) if last_candidates else None

                        shallow_candidates = [
                            t for t in (prior.shallow_since, delta.min_boundary_ts) if t is not None
                        ]
                        shallow_since = min(shallow_candidates) if shallow_candidates else None
                        commits_default = len(merged_ts)
                        commits_all = await self._resolve_commits_all(
                            location=location,
                            head_oid=head_oid,
                            commits_default=commits_default,
                            state=state,
                        )
                        generation = _index_generation(
                            scope=PulseScope.default,
                            head_oid=head_oid,
                            commits_default=commits_default,
                            commits_all=commits_all,
                            first_commit_at=first_at,
                            last_commit_at=last_at,
                            truncated=False,
                            shallow=shallow,
                            shallow_since=shallow_since,
                            refs=refs,
                        )
                        return (
                            PulseIndex(
                                schema_version=1,
                                scope=PulseScope.default,
                                generation=generation,
                                state_token=state,
                                head_oid=head_oid,
                                object_format=object_format,
                                shallow=shallow,
                                shallow_boundary=boundary,
                                shallow_since=shallow_since,
                                truncated=False,
                                covers_since=None,
                                commits_default=commits_default,
                                commits_all=commits_all,
                                first_commit_at=first_at,
                                last_commit_at=last_at,
                                latest_commit=head_commit,
                                commit_timestamps=merged_ts,
                                commit_authors=merged_auth,
                                commit_is_merge=merged_merges,
                                authors=merged_authors,
                                first_parent_chain=fp_chain,
                                first_parent_complete=fp_complete,
                                refs=refs,
                                graph_clean=graph_clean,
                            ),
                            True,
                        )

        # Cold single-pass streaming walk of ``[head_oid]``.
        walk = await _stream_log_walk(
            location,
            stdin_revisions=(head_oid,) if head_oid is not None else (),
            head_oid=head_oid,
            max_commits=self._max_commits,
            prefix_stride=self._prefix_commits,
            timeout_s=self._walk_timeout_s,
            boundary=boundary,
            on_first_commit=on_first,
            on_checkpoint=on_checkpoint,
        )
        fp_chain, fp_complete = _build_first_parent_chain(head_oid, walk.parent_map)
        shallow_since = walk.min_boundary_ts
        if shallow and shallow_since is None and boundary:
            shallow_since = await _probe_shallow_since(location, boundary)

        if walk.truncated and head_oid is not None:
            commits_default = await _rev_list_count(location, (head_oid,))
        else:
            commits_default = len(walk.commit_timestamps)

        commits_all = await self._resolve_commits_all(
            location=location,
            head_oid=head_oid,
            commits_default=commits_default,
            state=state,
        )
        latest = walk.head_commit or walk.newest_commit
        generation = _index_generation(
            scope=PulseScope.default,
            head_oid=head_oid,
            commits_default=commits_default,
            commits_all=commits_all,
            first_commit_at=walk.first_commit_at,
            last_commit_at=walk.last_commit_at,
            truncated=walk.truncated,
            shallow=shallow,
            shallow_since=shallow_since,
            refs=refs,
        )
        return (
            PulseIndex(
                schema_version=1,
                scope=PulseScope.default,
                generation=generation,
                state_token=state,
                head_oid=head_oid,
                object_format=object_format,
                shallow=shallow,
                shallow_boundary=boundary,
                shallow_since=shallow_since,
                truncated=walk.truncated,
                covers_since=walk.covers_since,
                commits_default=commits_default,
                commits_all=commits_all,
                first_commit_at=walk.first_commit_at,
                last_commit_at=walk.last_commit_at,
                latest_commit=latest,
                commit_timestamps=walk.commit_timestamps,
                commit_authors=walk.commit_authors,
                commit_is_merge=walk.commit_is_merge,
                authors=walk.authors,
                first_parent_chain=fp_chain,
                first_parent_complete=fp_complete,
                refs=refs,
                graph_clean=graph_clean,
            ),
            derived,
        )

    async def _compute_all_index(
        self,
        *,
        location: GitLocation,
        head_oid: str | None,
        state: str | None,
        object_format: ObjectFormat,
        shallow: bool,
        boundary: frozenset[str] | None,
        graph_clean: bool,
        refs: _RefSnapshot,
        on_first: Callable[[PulseCommitSummary], None],
        on_checkpoint: Callable[[int], None],
    ) -> tuple[PulseIndex, bool]:
        all_scope = await current_history_scope(location, wants_all=True, state=state)
        targets = all_scope.arguments
        walk = await _stream_log_walk(
            location,
            stdin_revisions=targets,
            head_oid=head_oid,
            max_commits=self._max_commits,
            prefix_stride=self._prefix_commits,
            timeout_s=self._walk_timeout_s,
            boundary=boundary,
            on_first_commit=on_first,
            on_checkpoint=on_checkpoint,
        )
        fp_chain, fp_complete = _build_first_parent_chain(head_oid, walk.parent_map)
        shallow_since = walk.min_boundary_ts
        if shallow and shallow_since is None and boundary:
            shallow_since = await _probe_shallow_since(location, boundary)

        if walk.truncated:
            commits_all = await _rev_list_count(location, targets)
        else:
            commits_all = len(walk.commit_timestamps)

        commits_default = await self._resolve_commits_default(
            location=location,
            head_oid=head_oid,
            all_targets=targets,
            commits_all=commits_all,
            shallow=shallow,
            boundary=boundary,
            graph_clean=graph_clean,
        )
        latest = walk.newest_commit or walk.head_commit
        generation = _index_generation(
            scope=PulseScope.all,
            head_oid=head_oid,
            commits_default=commits_default,
            commits_all=commits_all,
            first_commit_at=walk.first_commit_at,
            last_commit_at=walk.last_commit_at,
            truncated=walk.truncated,
            shallow=shallow,
            shallow_since=shallow_since,
            refs=refs,
        )
        return (
            PulseIndex(
                schema_version=1,
                scope=PulseScope.all,
                generation=generation,
                state_token=state,
                head_oid=head_oid,
                object_format=object_format,
                shallow=shallow,
                shallow_boundary=boundary,
                shallow_since=shallow_since,
                truncated=walk.truncated,
                covers_since=walk.covers_since,
                commits_default=commits_default,
                commits_all=commits_all,
                first_commit_at=walk.first_commit_at,
                last_commit_at=walk.last_commit_at,
                latest_commit=latest,
                commit_timestamps=walk.commit_timestamps,
                commit_authors=walk.commit_authors,
                commit_is_merge=walk.commit_is_merge,
                authors=walk.authors,
                first_parent_chain=fp_chain,
                first_parent_complete=fp_complete,
                refs=refs,
                graph_clean=graph_clean,
            ),
            False,
        )

    async def _resolve_commits_all(
        self,
        *,
        location: GitLocation,
        head_oid: str | None,
        commits_default: int | None,
        state: str | None,
    ) -> int | None:
        if state is not None:
            existing_all = self._ready.get((location.identity, PulseScope.all))
            if existing_all is not None and existing_all.state_token == state:
                return existing_all.commits_all
        try:
            all_scope = await current_history_scope(location, wants_all=True, state=state)
        except GitError:
            return None
        targets = all_scope.arguments
        if not targets:
            return 0
        if head_oid is not None and set(targets) == {head_oid}:
            return commits_default
        return await _rev_list_count(location, targets)

    async def _resolve_commits_default(
        self,
        *,
        location: GitLocation,
        head_oid: str | None,
        all_targets: Sequence[str],
        commits_all: int | None,
        shallow: bool,
        boundary: frozenset[str] | None,
        graph_clean: bool,
    ) -> int | None:
        if head_oid is None:
            return 0
        existing_default = self._prior_default.get(location.identity)
        if (
            _can_reuse_prior(
                existing_default, shallow=shallow, boundary=boundary, graph_clean=graph_clean
            )
            and existing_default is not None
            and existing_default.head_oid == head_oid
        ):
            return existing_default.commits_default
        if set(all_targets) == {head_oid}:
            return commits_all
        return await _rev_list_count(location, (head_oid,))


@dataclass
class _ServingPulse:
    service: PulseIndexService
    lifespans: int = 0


# Direct handler calls without ASGI startup use this fallback service.
PULSE_SERVICE = PulseIndexService()
_SERVING_PULSE: dict[asyncio.AbstractEventLoop, _ServingPulse] = {}
_PULSE_LOCK = threading.Lock()


def current_pulse_service(fallback: PulseIndexService | None = None) -> PulseIndexService:
    """The pulse indexer owned by the current application lifespan."""
    loop = asyncio.get_running_loop()
    with _PULSE_LOCK:
        serving = _SERVING_PULSE.get(loop)
        if serving is not None:
            return serving.service
        return PULSE_SERVICE if fallback is None else fallback


@contextlib.asynccontextmanager
async def lifespan_pulse_service() -> AsyncGenerator[None]:
    """Share pulse indexing until the last serving lifespan on the loop exits."""
    loop = asyncio.get_running_loop()
    with _PULSE_LOCK:
        serving = _SERVING_PULSE.get(loop)
        if serving is None:
            serving = _SERVING_PULSE[loop] = _ServingPulse(PulseIndexService())
        serving.lifespans += 1
    try:
        yield
    finally:
        with _PULSE_LOCK:
            serving.lifespans -= 1
            last_lifespan = serving.lifespans == 0
            if last_lifespan:
                del _SERVING_PULSE[loop]
        if last_lifespan:
            await serving.service.close_all()


def cancel_pulse_location(identity: str) -> None:
    """Cancel any in-flight pulse jobs for *identity* on active services."""
    PULSE_SERVICE.cancel_location(identity)
    with _PULSE_LOCK:
        services = [serving.service for serving in _SERVING_PULSE.values()]
    for service in services:
        service.cancel_location(identity)


def clear_pulse_cache() -> None:
    """Drop every cached pulse index and cancel in-flight jobs on root switches."""
    PULSE_SERVICE.clear_sync()
    with _PULSE_LOCK:
        services = [serving.service for serving in _SERVING_PULSE.values()]
    for service in services:
        service.clear_sync()


register_root_callback(clear_pulse_cache)


__all__ = [
    "PULSE_ACTIVE_BRANCHES_LIMIT",
    "PULSE_SERVICE",
    "GitPulseResponse",
    "PulseBranchSummary",
    "PulseCadence",
    "PulseCadenceBucket",
    "PulseCadenceUnit",
    "PulseChurn",
    "PulseChurnReason",
    "PulseChurnState",
    "PulseCommitSummary",
    "PulseContributorSummary",
    "PulseIndex",
    "PulseIndexService",
    "PulseProgress",
    "PulseProgressState",
    "PulseScope",
    "PulseTimeframe",
    "PulseTotals",
    "PulseWindow",
    "build_unborn_pulse",
    "cancel_pulse_location",
    "clear_pulse_cache",
    "contributor_id_for",
    "current_pulse_service",
    "is_bot_author",
    "lifespan_pulse_service",
    "project_pulse",
    "short_ref_name",
]
