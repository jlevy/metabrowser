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
from metabrowser.commit_ids import short_commit
from metabrowser.git import shallow as git_shallow
from metabrowser.git.history import current_history_scope
from metabrowser.git.log import PUBLIC_REF_NAMESPACES
from metabrowser.git.process import (
    GIT_DISABLE_MAILMAP_ARGS,
    GIT_NO_DRIVER_ARGS,
    OBJECT_FORMATS,
    READ_POLICY,
    GitCommandError,
    GitError,
    GitLocation,
    GitOutputTooLargeError,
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
from metabrowser.git.wire import (
    contributor_id_for as contributor_id_for,
)
from metabrowser.git.wire import (
    contributor_key as _contributor_key,
)
from metabrowser.git.wire import (
    is_full_revision,
)
from metabrowser.git.wire import (
    is_local_contributor_id as is_local_contributor_id,
)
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
    CONTRIBUTOR_AREAS_MAX_COMMITS,
    CONTRIBUTOR_AREAS_TOP_LIMIT,
    CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT,
    GIT_SUBPROCESS_TIMEOUT_S,
    OVERVIEW_TOP_CONTRIBUTORS,
    PULSE_CHURN_MAX_COMMITS,
    PULSE_COMMIT_BARS_MAX_COMMITS,
    PULSE_CONTRIBUTORS_DEFAULT_LIMIT,
    PULSE_MAX_COMMITS,
    PULSE_MAX_CONCURRENT_READS,
    PULSE_PREFIX_COMMITS,
    PULSE_RETRY_AFTER_S,
)

log = logging.getLogger(__name__)

# Current PulseIndex serialization schema version (v2: packed first-parent columns + co-authors).
PULSE_INDEX_SCHEMA_VERSION: Final[int] = 2

# Field separator inside one commit / ref record (C0 Unit Separator).
_FIELD_SEP: Final = "\x1f"
# Separator between multiple ``Co-authored-by:`` trailer values and between area commit headers.
_TRAILER_SEP: Final = "\x1e"
_AREA_RECORD_SEP: Final = "\x1e"
# Single-pass streaming log format: %H (oid), %P (parents), %at (author unix),
# %ct (committer unix), %an (author name), %ae (author email), Co-authored-by trailers,
# %s (subject, last so literal \x1f inside subjects stays intact).
# Uses explicit `%` atoms and zero signature (`%G`) atoms.
_PULSE_LOG_FORMAT: Final = _FIELD_SEP.join(
    (
        "%H",
        "%P",
        "%at",
        "%ct",
        "%an",
        "%ae",
        "%(trailers:key=Co-authored-by,valueonly=true,unfold=true,separator=%x1e)",
        "%s",
    )
)
_PULSE_LOG_FIELD_COUNT: Final = 8
# Bounded per-contributor recent-commit log format (subject last).
_RECENT_COMMIT_FORMAT: Final = _FIELD_SEP.join(("%H", "%P", "%at", "%ct", "%an", "%ae", "%s"))
_RECENT_COMMIT_FIELD_COUNT: Final = 7
# Bounded per-commit numstat bar log format (prefixed by \x1e so header tokens never collide
# with numstat lines; subject last so literal \x1f inside subjects stays intact).
_COMMIT_BAR_FORMAT: Final = f"{_AREA_RECORD_SEP}{_RECENT_COMMIT_FORMAT}"
PULSE_COMMIT_BAR_SUBJECT_MAX_CHARS: Final[int] = 240
_SUBJECT_PR_SUFFIX_RE: Final = re.compile(r" \(#([1-9][0-9]{0,9})\)\Z")
_MERGE_PR_SUBJECT_RE: Final = re.compile(r"\AMerge pull request #([1-9][0-9]{0,9})(?:\s|$)")
_MAX_COMMIT_BARS_ENTRIES: Final[int] = 32
_COAUTHOR_RE: Final = re.compile(r"^(?P<name>.*?)\s*<(?P<email>[^<>]*)>$")
_CONTRIBUTOR_CURSOR_RE: Final = re.compile(r"\Av1:([0-9a-f]{16}):([1-9][0-9]{0,8})\Z")
MAX_CONTRIBUTOR_DETAIL_IDS: Final[int] = 16
MAX_CONTRIBUTOR_QUERY_LEN: Final[int] = 200
_ACTIVE_30D_SECONDS: Final[int] = 30 * 86400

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


class ContributorWindow(StrEnum):
    """Time window for ``GET /api/git/contributors``."""

    all = "all"
    y1 = "1y"
    d90 = "90d"
    d30 = "30d"


class ContributorSort(StrEnum):
    """Sort order for ``GET /api/git/contributors``."""

    commits = "commits"
    recent = "recent"
    # `name_` because a StrEnum member named `name` shadows Enum.name;
    # the wire value is still "name".
    name_ = "name"


class InvalidContributorsCursorError(ValueError):
    """Raised when an ``after`` cursor on ``GET /api/git/contributors`` is malformed."""


class StaleContributorsCursorError(ValueError):
    """Raised when an ``after`` cursor names a superseded contributor generation."""


def parse_contributors_cursor(raw: str) -> tuple[str, int]:
    """Decode ``v1:<16-hex-generation>:<positive-offset>``, or raise on malformed input."""
    match = _CONTRIBUTOR_CURSOR_RE.match(raw)
    if match is None:
        raise InvalidContributorsCursorError("invalid contributors cursor")
    return match.group(1), int(match.group(2))


def format_contributors_cursor(generation: str, offset: int) -> str:
    """Encode an opaque pagination cursor for ``GET /api/git/contributors``."""
    if offset <= 0:
        raise ValueError("cursor offset must be positive")
    return f"v1:{generation}:{offset}"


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
    bucket_step: int = Field(default=1, ge=1)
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


class PulseCommitBarsReason(StrEnum):
    """Why per-commit ``--numstat`` bars were not returned for a pulse window."""

    over_cap = "over_cap"
    shallow = "shallow"
    indexing = "indexing"
    too_costly = "too_costly"
    objects_unavailable = "objects_unavailable"
    git_failed = "git_failed"


class PulseCommitBar(_PulseModel):
    """One bounded per-commit bar for ``GET /api/git/pulse/commits`` (zero raw emails)."""

    oid: CommitSha
    short_oid: str = Field(min_length=7, max_length=12)
    authored_at: int = Field(ge=0)
    committed_at: int = Field(ge=0)
    subject: str = Field(max_length=PULSE_COMMIT_BAR_SUBJECT_MAX_CHARS)
    author_name: str = Field(min_length=1)
    contributor_id: ContributorId
    is_bot: bool = False
    additions: int = Field(ge=0)
    deletions: int = Field(ge=0)
    files_changed: int = Field(ge=0)
    is_merge: bool = False
    parent_count: int = Field(ge=0)
    merge_parent_oid: CommitSha | None = None
    pr_number: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _validate_merge_fields(self) -> PulseCommitBar:
        if self.is_merge != (self.parent_count > 1):
            raise ValueError("is_merge must equal parent_count > 1")
        if self.is_merge and self.merge_parent_oid is None:
            raise ValueError("merge commit bar requires merge_parent_oid")
        if not self.is_merge and self.merge_parent_oid is not None:
            raise ValueError("non-merge commit bar must keep merge_parent_oid null")
        return self


class GitPulseCommitsResponse(_PulseModel):
    """Response envelope for ``GET /api/git/pulse/commits`` when ``is_repo`` is true."""

    is_repo: Literal[True] = True
    generation: str = Field(min_length=1)
    scope: PulseScope
    window: PulseWindow
    default_branch: str | None = None
    served_ref: str | None = None
    shallow: bool = False
    shallow_since: UtcTimestamp | None = None
    progress: PulseProgress
    available: bool
    reason: PulseCommitBarsReason | None = None
    total_commits: int | None = Field(default=None, ge=0)
    cap: int = Field(ge=1)
    commits: tuple[PulseCommitBar, ...] = ()

    @model_validator(mode="after")
    def _validate_commit_bars_honesty(self) -> GitPulseCommitsResponse:
        if self.available:
            if self.progress.state is not PulseProgressState.ready:
                raise ValueError("available commit bars require ready progress")
            if self.reason is not None:
                raise ValueError("available commit bars must keep reason null")
            if self.total_commits != len(self.commits):
                raise ValueError("available commit bars total_commits must equal len(commits)")
            if len(self.commits) > self.cap:
                raise ValueError("available commit bars cannot exceed cap")
        else:
            if self.reason is None:
                raise ValueError("unavailable commit bars require a reason")
            if self.commits:
                raise ValueError("unavailable commit bars must emit an empty commits tuple")
            if self.reason is PulseCommitBarsReason.over_cap and (
                self.total_commits is None or self.total_commits <= self.cap
            ):
                raise ValueError("over_cap commit bars require total_commits > cap")
        return self


class ContributorAxis(_PulseModel):
    """Shared time axis for ``GET /api/git/contributors`` timeline and per-row sparklines."""

    start: UtcTimestamp | None = None
    end: UtcTimestamp | None = None
    unit: PulseCadenceUnit
    bucket_step: int = Field(default=1, ge=1)
    bucket_count: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> ContributorAxis:
        if self.bucket_count == 0:
            if self.start is not None or self.end is not None:
                raise ValueError("empty contributor axis must keep start and end null")
        else:
            if self.start is None or self.end is None:
                raise ValueError("non-empty contributor axis requires start and end")
        return self


class GitContributorsTotals(_PulseModel):
    """Repository and filter counts for ``GET /api/git/contributors`` (null while indexing)."""

    contributors_total: int | None = Field(default=None, ge=0)
    contributors_matching: int | None = Field(default=None, ge=0)
    contributors_active_30d: int | None = Field(default=None, ge=0)
    commits_default: int | None = Field(default=None, ge=0)
    commits_all: int | None = Field(default=None, ge=0)
    commits_window: int | None = Field(default=None, ge=0)


class GitContributorRow(ObjectHeader):
    """Canonical ``contributor`` directory row with shared-axis sparkline (zero raw emails)."""

    type: ObjectTypeToken = Field(default="contributor", pattern=r"^contributor$")
    id: ContributorId
    commits: int = Field(ge=0)
    coauthored_commits: int = Field(default=0, ge=0)
    share: float = Field(ge=0.0, le=1.0)
    first_commit_at: UtcTimestamp
    last_commit_at: UtcTimestamp
    is_bot: bool = False
    emails_count: int = Field(default=1, ge=1)
    sample_commit_oid: CommitSha
    sparkline: tuple[int, ...] = ()

    @model_validator(mode="after")
    def _validate_row(self) -> GitContributorRow:
        if self.actor is None:
            raise ValueError("contributor row requires an actor")
        if any(count < 0 for count in self.sparkline):
            raise ValueError("contributor sparkline counts must be non-negative")
        return self


class GitContributorsResponse(_PulseModel):
    """Collection envelope response for ``GET /api/git/contributors`` when ``is_repo`` is true."""

    # Five canonical collection envelope keys.
    rows: tuple[GitContributorRow, ...] = ()
    next_after: str | None = None
    complete: bool
    truncated: bool = False
    generation: str = Field(min_length=1)
    # Route metadata beside the collection envelope.
    is_repo: Literal[True] = True
    scope: PulseScope
    window: ContributorWindow
    default_branch: str | None = None
    served_ref: str | None = None
    shallow: bool = False
    shallow_since: UtcTimestamp | None = None
    progress: PulseProgress
    totals: GitContributorsTotals
    axis: ContributorAxis
    timeline: tuple[PulseCadenceBucket, ...] = ()

    @model_validator(mode="after")
    def _validate_invariants(self) -> GitContributorsResponse:
        if len(self.timeline) != self.axis.bucket_count:
            raise ValueError("timeline length must match axis.bucket_count")
        for row in self.rows:
            if len(row.sparkline) != self.axis.bucket_count:
                raise ValueError("every contributor row sparkline must match axis.bucket_count")
        if self.progress.state is PulseProgressState.ready:
            if not self.complete:
                raise ValueError("ready contributors response must set complete=True")
            for name in (
                "contributors_total",
                "contributors_matching",
                "contributors_active_30d",
                "commits_window",
            ):
                if getattr(self.totals, name) is None:
                    raise ValueError(f"ready contributors response requires totals.{name}")
        else:
            if self.complete:
                raise ValueError("non-ready contributors response must set complete=False")
            if self.rows or self.next_after is not None:
                raise ValueError("non-ready contributors response must not emit rows or cursors")
            for field_name in GitContributorsTotals.model_fields:
                if getattr(self.totals, field_name) is not None:
                    raise ValueError(
                        f"non-ready contributors response must not fabricate totals.{field_name}"
                    )
        return self


class GitAuthorIdentityDisclosure(_PulseModel):
    """Explicit opt-in Git author identity disclosure (only when ``include_identities=1``)."""

    contributor_id: ContributorId
    name: str
    email: str | None = None
    commits: int = Field(ge=0)


class ContributorArea(_PulseModel):
    """One top-level directory touched by a contributor's non-merge commits."""

    path: str = Field(min_length=1)
    commits: int = Field(ge=1)
    share: float = Field(ge=0.0, le=1.0)


class GitContributorDetail(ObjectHeader):
    """Single (or multi-ID merged) ``contributor`` summary for ``GET /api/git/contributor``."""

    type: ObjectTypeToken = Field(default="contributor", pattern=r"^contributor$")
    id: ContributorId
    commits: int = Field(ge=0)
    coauthored_commits: int = Field(default=0, ge=0)
    commits_default: int | None = Field(default=None, ge=0)
    commits_all: int | None = Field(default=None, ge=0)
    share: float = Field(ge=0.0, le=1.0)
    first_commit_at: UtcTimestamp
    last_commit_at: UtcTimestamp
    is_bot: bool = False
    emails_count: int = Field(default=1, ge=1)
    sample_commit_oid: CommitSha
    identities: tuple[GitAuthorIdentityDisclosure, ...] = ()

    @model_validator(mode="after")
    def _require_actor(self) -> GitContributorDetail:
        if self.actor is None:
            raise ValueError("contributor detail requires an actor")
        return self


class GitContributorDetailResponse(_PulseModel):
    """Response envelope for ``GET /api/git/contributor`` when ``is_repo`` is true."""

    is_repo: Literal[True] = True
    generation: str = Field(min_length=1)
    scope: PulseScope
    default_branch: str | None = None
    served_ref: str | None = None
    shallow: bool = False
    shallow_since: UtcTimestamp | None = None
    progress: PulseProgress
    contributor: GitContributorDetail | None = None
    recent_commits: tuple[PulseCommitSummary, ...] = ()
    areas: tuple[ContributorArea, ...] = ()
    areas_commits_scanned: int = Field(default=0, ge=0)
    areas_truncated: bool = False
    areas_unavailable_reason: str | None = None

    @model_validator(mode="after")
    def _validate_state_honesty(self) -> GitContributorDetailResponse:
        if self.progress.state is PulseProgressState.ready:
            if self.contributor is None:
                raise ValueError("ready contributor detail response requires a contributor")
        else:
            if self.contributor is not None:
                raise ValueError("non-ready contributor detail response must keep contributor null")
            if (
                self.recent_commits
                or self.areas
                or self.areas_commits_scanned
                or self.areas_truncated
            ):
                raise ValueError("non-ready contributor detail must not emit commits or areas")
        return self


# ── Internal Index Representation (JSON-Serializable) ────────────────────────


def _oid_stride(object_format: ObjectFormat) -> int:
    """Raw byte width of one object ID: 20 for SHA-1, 32 for SHA-256."""
    return 32 if object_format == "sha256" else 20


def _first_parent_oid_at(oids: bytes, stride: int, idx: int) -> str:
    start = idx * stride
    return oids[start : start + stride].hex()


@dataclass(frozen=True, slots=True)
class _AuthorRecord:
    key: str
    contributor_id: str
    has_email: bool
    display_name: str
    display_name_ts: int
    display_name_oid: str
    coauthor_display_name: str
    coauthor_display_name_ts: int
    coauthor_display_name_oid: str
    sample_commit_oid: str
    sample_commit_ts: int
    coauthor_sample_oid: str
    coauthor_sample_ts: int
    is_bot: bool
    commits: int
    first_commit_at: int | None
    last_commit_at: int | None
    coauthored_commits: int = 0
    first_coauthored_at: int | None = None
    last_coauthored_at: int | None = None
    coauthor_has_email: bool = False
    coauthor_is_bot: bool = False
    primary_needs_full_scan: bool = False

    @property
    def primary_name(self) -> str:
        return self.display_name or "Unknown"

    @property
    def effective_name(self) -> str:
        return self.display_name or self.coauthor_display_name or "Unknown"

    @property
    def effective_sample_oid(self) -> str:
        return self.sample_commit_oid or self.coauthor_sample_oid

    @property
    def effective_is_bot(self) -> bool:
        """Primary bot classification takes precedence over co-author trailers."""
        return self.is_bot if self.commits > 0 else self.coauthor_is_bot

    @property
    def effective_has_email(self) -> bool:
        """Primary email presence takes precedence over co-author trailers."""
        return self.has_email if self.commits > 0 else self.coauthor_has_email

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "contributor_id": self.contributor_id,
            "has_email": self.has_email,
            "coauthor_has_email": self.coauthor_has_email,
            "primary_needs_full_scan": self.primary_needs_full_scan,
            "display_name": self.display_name,
            "display_name_ts": self.display_name_ts,
            "display_name_oid": self.display_name_oid,
            "coauthor_display_name": self.coauthor_display_name,
            "coauthor_display_name_ts": self.coauthor_display_name_ts,
            "coauthor_display_name_oid": self.coauthor_display_name_oid,
            "sample_commit_oid": self.sample_commit_oid,
            "sample_commit_ts": self.sample_commit_ts,
            "coauthor_sample_oid": self.coauthor_sample_oid,
            "coauthor_sample_ts": self.coauthor_sample_ts,
            "is_bot": self.is_bot,
            "coauthor_is_bot": self.coauthor_is_bot,
            "commits": self.commits,
            "first_commit_at": self.first_commit_at,
            "last_commit_at": self.last_commit_at,
            "coauthored_commits": self.coauthored_commits,
            "first_coauthored_at": self.first_coauthored_at,
            "last_coauthored_at": self.last_coauthored_at,
        }

    @classmethod
    def from_json_dict(cls, raw: Mapping[str, Any]) -> _AuthorRecord:
        first_at = raw.get("first_commit_at")
        last_at = raw.get("last_commit_at")
        first_co = raw.get("first_coauthored_at")
        last_co = raw.get("last_coauthored_at")
        return cls(
            key=str(raw["key"]),
            contributor_id=str(raw["contributor_id"]),
            has_email=bool(raw["has_email"]),
            coauthor_has_email=bool(raw["coauthor_has_email"]),
            primary_needs_full_scan=bool(raw["primary_needs_full_scan"]),
            display_name=str(raw["display_name"]),
            display_name_ts=int(raw["display_name_ts"]),
            display_name_oid=str(raw["display_name_oid"]),
            coauthor_display_name=str(raw["coauthor_display_name"]),
            coauthor_display_name_ts=int(raw["coauthor_display_name_ts"]),
            coauthor_display_name_oid=str(raw["coauthor_display_name_oid"]),
            sample_commit_oid=str(raw["sample_commit_oid"]),
            sample_commit_ts=int(raw["sample_commit_ts"]),
            coauthor_sample_oid=str(raw["coauthor_sample_oid"]),
            coauthor_sample_ts=int(raw["coauthor_sample_ts"]),
            is_bot=bool(raw["is_bot"]),
            coauthor_is_bot=bool(raw["coauthor_is_bot"]),
            commits=int(raw["commits"]),
            first_commit_at=None if first_at is None else int(first_at),
            last_commit_at=None if last_at is None else int(last_at),
            coauthored_commits=int(raw.get("coauthored_commits", 0)),
            first_coauthored_at=None if first_co is None else int(first_co),
            last_coauthored_at=None if last_co is None else int(last_co),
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
    """In-memory, JSON-serializable pulse snapshot for one ``(location, scope)``.

    First-parent spine entries are stored as two packed parallel columns
    (``first_parent_oids`` at 20 B for SHA-1 / 32 B for SHA-256 and
    ``first_parent_timestamps`` as ``array('q')``), reducing 100k-commit RAM by ~85%
    (17.9 MiB -> 2.7 MiB, measured 2026-12-20).
    """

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
    coauthor_commit_indices: array.array[int]
    coauthor_author_indices: array.array[int]
    authors: tuple[_AuthorRecord, ...]
    first_parent_oids: bytes
    first_parent_timestamps: array.array[int]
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
            "coauthor_commit_indices": list(self.coauthor_commit_indices),
            "coauthor_author_indices": list(self.coauthor_author_indices),
            "authors": [author.to_json_dict() for author in self.authors],
            "first_parent_oids": self.first_parent_oids.hex(),
            "first_parent_timestamps": list(self.first_parent_timestamps),
            "first_parent_complete": self.first_parent_complete,
            "refs": self.refs.to_json_dict(),
            "graph_clean": self.graph_clean,
        }

    @classmethod
    def from_json_dict(cls, raw: Mapping[str, Any]) -> PulseIndex:
        """Restore a :class:`PulseIndex` serialized by :meth:`to_json_dict`."""
        version = int(raw["schema_version"])
        if version != PULSE_INDEX_SCHEMA_VERSION:
            raise ValueError(f"unsupported PulseIndex schema_version: {version}")
        raw_obj_fmt = raw.get("object_format")
        if not isinstance(raw_obj_fmt, str) or raw_obj_fmt not in OBJECT_FORMATS:
            raise ValueError(f"unsupported PulseIndex object_format: {raw_obj_fmt!r}")
        obj_fmt: ObjectFormat = "sha256" if raw_obj_fmt == "sha256" else "sha1"
        raw_fp_oids = raw["first_parent_oids"]
        if not isinstance(raw_fp_oids, str):
            raise ValueError("first_parent_oids must be a hex string")
        fp_oids = bytes.fromhex(raw_fp_oids)
        fp_ts = array.array("q", (int(x) for x in raw["first_parent_timestamps"]))
        stride = _oid_stride(obj_fmt)
        if len(fp_oids) % stride != 0 or len(fp_oids) != len(fp_ts) * stride:
            raise ValueError(
                f"packed first_parent_oids length ({len(fp_oids)}) does not match "
                f"{len(fp_ts)} * {stride}"
            )
        commit_timestamps = array.array("q", (int(x) for x in raw["commit_timestamps"]))
        commit_authors = array.array("I", (int(x) for x in raw["commit_authors"]))
        commit_is_merge = bytearray(int(x) for x in raw["commit_is_merge"])
        commit_count = len(commit_timestamps)
        if len(commit_authors) != commit_count or len(commit_is_merge) != commit_count:
            raise ValueError(
                "commit column arrays must have identical length "
                f"({commit_count}, {len(commit_authors)}, {len(commit_is_merge)})"
            )
        co_commits = array.array("I", (int(x) for x in raw["coauthor_commit_indices"]))
        co_authors = array.array("I", (int(x) for x in raw["coauthor_author_indices"]))
        if len(co_commits) != len(co_authors):
            raise ValueError("coauthor index arrays must have identical length")
        authors = tuple(_AuthorRecord.from_json_dict(a) for a in raw["authors"])
        author_count = len(authors)
        if commit_authors and max(commit_authors) >= author_count:
            raise ValueError("commit_authors contains out-of-range author index")
        if co_commits and max(co_commits) >= commit_count:
            raise ValueError("coauthor_commit_indices contains out-of-range commit index")
        if co_authors and max(co_authors) >= author_count:
            raise ValueError("coauthor_author_indices contains out-of-range author index")
        boundary_raw = raw.get("shallow_boundary")
        boundary = None if boundary_raw is None else frozenset(str(x) for x in boundary_raw)
        latest_raw = raw.get("latest_commit")
        latest_commit = None if latest_raw is None else _CommitHead.from_json_dict(latest_raw)
        if latest_commit is not None and not (0 <= latest_commit.author_idx < author_count):
            raise ValueError("latest_commit.author_idx is out of range")
        return cls(
            schema_version=version,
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
            latest_commit=latest_commit,
            commit_timestamps=commit_timestamps,
            commit_authors=commit_authors,
            commit_is_merge=commit_is_merge,
            coauthor_commit_indices=co_commits,
            coauthor_author_indices=co_authors,
            authors=authors,
            first_parent_oids=fp_oids,
            first_parent_timestamps=fp_ts,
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
    has_email: bool
    display_name: str
    display_name_ts: int
    display_name_oid: str
    coauthor_display_name: str
    coauthor_display_name_ts: int
    coauthor_display_name_oid: str
    sample_commit_oid: str
    sample_commit_ts: int
    coauthor_sample_oid: str
    coauthor_sample_ts: int
    is_bot: bool
    commits: int
    first_commit_at: int | None
    last_commit_at: int | None
    coauthored_commits: int = 0
    first_coauthored_at: int | None = None
    last_coauthored_at: int | None = None
    coauthor_has_email: bool = False
    coauthor_is_bot: bool = False
    primary_needs_full_scan: bool = False

    def freeze(self) -> _AuthorRecord:
        return _AuthorRecord(
            key=self.key,
            contributor_id=self.contributor_id,
            has_email=self.has_email,
            coauthor_has_email=self.coauthor_has_email,
            primary_needs_full_scan=self.primary_needs_full_scan,
            display_name=self.display_name,
            display_name_ts=self.display_name_ts,
            display_name_oid=self.display_name_oid,
            coauthor_display_name=self.coauthor_display_name,
            coauthor_display_name_ts=self.coauthor_display_name_ts,
            coauthor_display_name_oid=self.coauthor_display_name_oid,
            sample_commit_oid=self.sample_commit_oid,
            sample_commit_ts=self.sample_commit_ts,
            coauthor_sample_oid=self.coauthor_sample_oid,
            coauthor_sample_ts=self.coauthor_sample_ts,
            is_bot=self.is_bot,
            coauthor_is_bot=self.coauthor_is_bot,
            commits=self.commits,
            first_commit_at=self.first_commit_at,
            last_commit_at=self.last_commit_at,
            coauthored_commits=self.coauthored_commits,
            first_coauthored_at=self.first_coauthored_at,
            last_coauthored_at=self.last_coauthored_at,
        )


@dataclass(slots=True)
class _WalkResult:
    commit_timestamps: array.array[int]
    commit_authors: array.array[int]
    commit_is_merge: bytearray
    coauthor_commit_indices: array.array[int]
    coauthor_author_indices: array.array[int]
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
            name=author.primary_name,
            login=None,
            avatar_url=None,
            is_bot=author.is_bot,
            contributor_id=author.contributor_id,
        ),
    )


def _parse_coauthors(raw: str) -> list[tuple[str, str]]:
    """Parse ``\\x1e``-delimited ``Co-authored-by:`` trailer values into ``(name, email)`` pairs."""
    if not raw:
        return []
    result: list[tuple[str, str]] = []
    for part in raw.split(_TRAILER_SEP):
        item = part.strip()
        if not item:
            continue
        match = _COAUTHOR_RE.match(item)
        if match is not None:
            name = match.group("name").strip()
            email = match.group("email").strip()
            if name or email:
                result.append((name, email))
        else:
            result.append((item, ""))
    return result


def _compute_generation(*parts: object) -> str:
    """Content-derived opaque 16-hex generation token (deterministic across checkouts)."""
    digest = hashlib.sha256()
    digest.update(b"git-pulse-v1")
    for part in parts:
        digest.update(b"\0")
        digest.update(str(part).encode("utf-8"))
    return digest.hexdigest()[:16]


def _default_cadence_unit(window: PulseWindow | ContributorWindow) -> PulseCadenceUnit:
    if window.value == "all":
        return PulseCadenceUnit.week
    return PulseCadenceUnit(_BOUNDED_WINDOWS[window.value][1])


@dataclass(frozen=True, slots=True)
class _WindowGrid:
    """Shared bucket grid used verbatim by ``project_pulse`` and ``project_contributors``."""

    unit: PulseCadenceUnit
    bucket_step: int
    buckets: tuple[tuple[int, int], ...]
    cutoff: int | None
    step_s: int | None
    starts: tuple[int, ...]


def _build_window_grid(
    index: PulseIndex,
    *,
    window: PulseWindow | ContributorWindow,
    now: int,
) -> _WindowGrid:
    """Build exact UTC bucket boundaries shared by ``/api/git/pulse`` and ``/api/git/contributors``."""
    total_scanned = len(index.commit_timestamps)
    if window.value == "all":
        if total_scanned == 0 or index.first_commit_at is None or index.last_commit_at is None:
            return _WindowGrid(
                unit=PulseCadenceUnit.week,
                bucket_step=1,
                buckets=(),
                cutoff=None,
                step_s=None,
                starts=(),
            )
        unit, bucket_step, grid = _build_all_cadence_grid(
            index.first_commit_at, index.last_commit_at
        )
        buckets = tuple(grid)
        return _WindowGrid(
            unit=unit,
            bucket_step=bucket_step,
            buckets=buckets,
            cutoff=None,
            step_s=None,
            starts=tuple(s for s, _e in buckets),
        )

    duration_s, unit_name, bucket_count, step_s = _BOUNDED_WINDOWS[window.value]
    cutoff = max(0, now - duration_s)
    unit = PulseCadenceUnit(unit_name)
    if total_scanned == 0:
        return _WindowGrid(
            unit=unit, bucket_step=1, buckets=(), cutoff=cutoff, step_s=step_s, starts=()
        )
    if now >= duration_s:
        buckets = tuple(
            (cutoff + b * step_s, cutoff + (b + 1) * step_s) for b in range(bucket_count)
        )
    elif now == 0:
        buckets = ((0, 0),)
    else:
        effective_count = min(bucket_count, math.ceil(now / step_s))
        buckets = tuple((b * step_s, min(now, (b + 1) * step_s)) for b in range(effective_count))
    return _WindowGrid(
        unit=unit,
        bucket_step=1,
        buckets=buckets,
        cutoff=cutoff,
        step_s=step_s,
        starts=tuple(s for s, _e in buckets),
    )


def _bucket_index(grid: _WindowGrid, ts: int) -> int:
    """Resolve the bucket index for *ts* inside a non-empty :class:`_WindowGrid`."""
    n_buckets = len(grid.buckets)
    if grid.step_s is not None and grid.cutoff is not None:
        bidx = (ts - grid.cutoff) // grid.step_s
        if bidx < 0:
            return 0
        if bidx >= n_buckets:
            return n_buckets - 1
        return bidx
    starts = grid.starts
    lo, hi = 0, n_buckets - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= ts:
            lo = mid
        else:
            hi = mid - 1
    return lo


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
) -> tuple[PulseCadenceUnit, int, list[tuple[int, int]]]:
    """Build compact adaptive ``week`` or ``month`` UTC boundaries covering ``[first_ts, last_ts]``."""
    week_start = _utc_monday_floor(first_ts)
    week_end = _utc_monday_floor(last_ts) + 7 * 86400
    num_weeks = max(1, (week_end - week_start) // (7 * 86400))
    if num_weeks <= _ALL_WINDOW_MAX_BUCKETS:
        step = 7 * 86400
        return (
            PulseCadenceUnit.week,
            1,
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
    return PulseCadenceUnit.month, months_per_bucket, buckets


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
) -> tuple[bytes, array.array[int], bool]:
    """Trace packed first-parent columns from *head_oid* regardless of log traversal order."""
    if head_oid is None:
        return b"", array.array("q"), True
    oids_buf = bytearray()
    ts_arr: array.array[int] = array.array("q")
    cursor = head_oid
    seen: set[str] = set()
    complete = False
    while cursor not in seen:
        entry = parent_map.get(cursor)
        if entry is None:
            break
        seen.add(cursor)
        first_parent, committed_at = entry
        oids_buf.extend(bytes.fromhex(cursor))
        ts_arr.append(committed_at)
        if first_parent is None:
            complete = True
            break
        cursor = first_parent
    return bytes(oids_buf), ts_arr, complete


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
    return git_shallow.read_boundary(common_dir), _has_grafts_file(common_dir)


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
            coauthor_commit_indices=array.array("I"),
            coauthor_author_indices=array.array("I"),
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
    coauthor_commit_indices: array.array[int] = array.array("I")
    coauthor_author_indices: array.array[int] = array.array("I")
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
        (
            oid,
            parents_raw,
            authored_raw,
            committed_raw,
            author_name,
            author_email,
            trailers_raw,
            subject,
        ) = fields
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
        cleaned_email = author_email.strip()
        has_email = bool(cleaned_email)
        needs_full_scan = not (
            has_email and cleaned_email == author_email and author_email.isascii()
        )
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
                    has_email=has_email,
                    coauthor_has_email=False,
                    primary_needs_full_scan=needs_full_scan,
                    display_name=cleaned_name,
                    display_name_ts=authored_at if cleaned_name else _NO_NAME_TS,
                    display_name_oid=oid if cleaned_name else "",
                    coauthor_display_name="",
                    coauthor_display_name_ts=_NO_NAME_TS,
                    coauthor_display_name_oid="",
                    sample_commit_oid=oid,
                    sample_commit_ts=authored_at,
                    coauthor_sample_oid="",
                    coauthor_sample_ts=_NO_NAME_TS,
                    is_bot=bot,
                    coauthor_is_bot=False,
                    commits=1,
                    first_commit_at=authored_at,
                    last_commit_at=authored_at,
                )
            )
        else:
            entry = authors_list[idx]
            entry.commits += 1
            if has_email:
                entry.has_email = True
            if needs_full_scan:
                entry.primary_needs_full_scan = True
            if entry.first_commit_at is None or authored_at < entry.first_commit_at:
                entry.first_commit_at = authored_at
            if entry.last_commit_at is None or authored_at > entry.last_commit_at:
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

        commit_idx = len(timestamps)
        timestamps.append(authored_at)
        author_indices.append(idx)
        is_merges.append(is_merge)

        if trailers_raw:
            seen_co_keys: set[str] = {key}
            for co_name, co_email in _parse_coauthors(trailers_raw):
                co_key = _contributor_key(co_name, co_email)
                if co_key in seen_co_keys:
                    continue
                seen_co_keys.add(co_key)
                co_cleaned = co_name.strip()
                co_has_email = bool(co_email.strip())
                co_bot = is_bot_author(co_name, co_email)
                co_idx = authors_by_key.get(co_key)
                if co_idx is None:
                    co_idx = len(authors_list)
                    authors_by_key[co_key] = co_idx
                    co_cid = f"git:{hashlib.sha256(co_key.encode('utf-8')).hexdigest()[:12]}"
                    authors_list.append(
                        _MutableAuthor(
                            key=co_key,
                            contributor_id=co_cid,
                            has_email=False,
                            coauthor_has_email=co_has_email,
                            primary_needs_full_scan=False,
                            display_name="",
                            display_name_ts=_NO_NAME_TS,
                            display_name_oid="",
                            coauthor_display_name=co_cleaned,
                            coauthor_display_name_ts=authored_at if co_cleaned else _NO_NAME_TS,
                            coauthor_display_name_oid=oid if co_cleaned else "",
                            sample_commit_oid="",
                            sample_commit_ts=_NO_NAME_TS,
                            coauthor_sample_oid=oid,
                            coauthor_sample_ts=authored_at,
                            is_bot=False,
                            coauthor_is_bot=co_bot,
                            commits=0,
                            first_commit_at=None,
                            last_commit_at=None,
                            coauthored_commits=1,
                            first_coauthored_at=authored_at,
                            last_coauthored_at=authored_at,
                        )
                    )
                else:
                    co_entry = authors_list[co_idx]
                    co_entry.coauthored_commits += 1
                    if co_has_email:
                        co_entry.coauthor_has_email = True
                    if (
                        co_entry.first_coauthored_at is None
                        or authored_at < co_entry.first_coauthored_at
                    ):
                        co_entry.first_coauthored_at = authored_at
                    if (
                        co_entry.last_coauthored_at is None
                        or authored_at > co_entry.last_coauthored_at
                    ):
                        co_entry.last_coauthored_at = authored_at
                    if (authored_at, oid) > (
                        co_entry.coauthor_sample_ts,
                        co_entry.coauthor_sample_oid,
                    ):
                        co_entry.coauthor_sample_ts = authored_at
                        co_entry.coauthor_sample_oid = oid
                    if co_cleaned and (authored_at, oid) > (
                        co_entry.coauthor_display_name_ts,
                        co_entry.coauthor_display_name_oid,
                    ):
                        co_entry.coauthor_display_name = co_cleaned
                        co_entry.coauthor_display_name_ts = authored_at
                        co_entry.coauthor_display_name_oid = oid
                    if co_bot:
                        co_entry.coauthor_is_bot = True
                coauthor_commit_indices.append(commit_idx)
                coauthor_author_indices.append(co_idx)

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
        coauthor_commit_indices=coauthor_commit_indices,
        coauthor_author_indices=coauthor_author_indices,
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


def _min_opt(a: int | None, b: int | None) -> int | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if a < b else b


def _max_opt(a: int | None, b: int | None) -> int | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if a > b else b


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

            if (incoming.coauthor_sample_ts, incoming.coauthor_sample_oid) > (
                existing.coauthor_sample_ts,
                existing.coauthor_sample_oid,
            ):
                co_sample_oid = incoming.coauthor_sample_oid
                co_sample_ts = incoming.coauthor_sample_ts
            else:
                co_sample_oid = existing.coauthor_sample_oid
                co_sample_ts = existing.coauthor_sample_ts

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

            if (incoming.coauthor_display_name_ts, incoming.coauthor_display_name_oid) > (
                existing.coauthor_display_name_ts,
                existing.coauthor_display_name_oid,
            ):
                co_display_name = incoming.coauthor_display_name
                co_display_name_ts = incoming.coauthor_display_name_ts
                co_display_name_oid = incoming.coauthor_display_name_oid
            else:
                co_display_name = existing.coauthor_display_name
                co_display_name_ts = existing.coauthor_display_name_ts
                co_display_name_oid = existing.coauthor_display_name_oid

            merged[existing_idx] = _AuthorRecord(
                key=existing.key,
                contributor_id=existing.contributor_id,
                has_email=existing.has_email or incoming.has_email,
                coauthor_has_email=existing.coauthor_has_email or incoming.coauthor_has_email,
                primary_needs_full_scan=(
                    existing.primary_needs_full_scan or incoming.primary_needs_full_scan
                ),
                display_name=display_name,
                display_name_ts=display_name_ts,
                display_name_oid=display_name_oid,
                coauthor_display_name=co_display_name,
                coauthor_display_name_ts=co_display_name_ts,
                coauthor_display_name_oid=co_display_name_oid,
                sample_commit_oid=sample_oid,
                sample_commit_ts=sample_ts,
                coauthor_sample_oid=co_sample_oid,
                coauthor_sample_ts=co_sample_ts,
                is_bot=existing.is_bot or incoming.is_bot,
                coauthor_is_bot=existing.coauthor_is_bot or incoming.coauthor_is_bot,
                commits=existing.commits + incoming.commits,
                first_commit_at=_min_opt(existing.first_commit_at, incoming.first_commit_at),
                last_commit_at=_max_opt(existing.last_commit_at, incoming.last_commit_at),
                coauthored_commits=existing.coauthored_commits + incoming.coauthored_commits,
                first_coauthored_at=_min_opt(
                    existing.first_coauthored_at, incoming.first_coauthored_at
                ),
                last_coauthored_at=_max_opt(
                    existing.last_coauthored_at, incoming.last_coauthored_at
                ),
            )
            delta_remap[delta_idx] = existing_idx

    return tuple(merged), delta_remap


def _find_packed_oid(oids: bytes, target: bytes, stride: int) -> int | None:
    """Return the stride-aligned index of *target* in packed *oids*, or ``None``."""
    if not oids or len(target) != stride:
        return None
    if oids[:stride] == target:
        return 0
    offset = stride
    while True:
        found = oids.find(target, offset)
        if found == -1:
            return None
        if found % stride == 0:
            return found // stride
        offset = ((found // stride) + 1) * stride


def _splice_first_parent_chain(
    new_tip: str,
    delta_parent_map: Mapping[str, tuple[str | None, int]],
    old_oids: bytes,
    old_timestamps: array.array[int],
    old_complete: bool,
    *,
    object_format: ObjectFormat,
) -> tuple[bytes, array.array[int], bool] | None:
    """Splice *new_tip*'s packed first-parent prefix onto *old_oids*/*old_timestamps*.

    Because *delta_parent_map* holds ``old_tip..new_tip``, it is disjoint from *old_oids*:
    ordinary fast-forwards land at ``pos == 0`` in O(1) with zero dict allocation, and a
    deeper join resolves once via stride-aligned ``bytes.find``.
    """
    stride = _oid_stride(object_format)
    old_head = old_oids[:stride] if len(old_oids) >= stride else b""
    prefix_oids = bytearray()
    prefix_ts: array.array[int] = array.array("q")
    seen: set[str] = set()
    cursor = new_tip

    while cursor not in seen:
        cursor_bytes = bytes.fromhex(cursor)
        if old_head and cursor_bytes == old_head:
            combined_oids = bytes(prefix_oids) + old_oids
            combined_ts = array.array("q", prefix_ts)
            combined_ts.extend(old_timestamps)
            return combined_oids, combined_ts, old_complete
        entry = delta_parent_map.get(cursor)
        if entry is None:
            pos = _find_packed_oid(old_oids, cursor_bytes, stride)
            if pos is None:
                # First-parent chain entered old_tip's reachability off old_tip's first-parent spine.
                return None
            combined_oids = bytes(prefix_oids) + old_oids[pos * stride :]
            combined_ts = array.array("q", prefix_ts)
            combined_ts.extend(old_timestamps[pos:])
            return combined_oids, combined_ts, old_complete
        seen.add(cursor)
        first_parent, committed_at = entry
        prefix_oids.extend(cursor_bytes)
        prefix_ts.append(committed_at)
        if first_parent is None:
            return bytes(prefix_oids), prefix_ts, True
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
    """Resolve ``(base_oid, tip_oid)`` on the default/served branch first-parent spine.

    Uses committer timestamps (``%ct``) stored in :attr:`PulseIndex.first_parent_timestamps`
    so rebased, cherry-picked, and fast-forwarded commits whose author dates predate
    *cutoff* still measure the net change that landed during ``[cutoff, now]``.

    Returns ``(base_oid, tip_oid, spine_commits, None)`` when diffable (where
    ``base_oid == tip_oid`` means zero commits landed on the first-parent chain inside
    ``[cutoff, now]``), or ``(None, None, 0, reason)`` when churn cannot be computed
    honestly.
    """
    if index.head_oid is None:
        return None, None, 0, None
    if index.shallow:
        return None, None, 0, PulseChurnReason.history_unavailable
    fp_timestamps = index.first_parent_timestamps
    fp_count = len(fp_timestamps)
    if fp_count == 0:
        return None, None, 0, PulseChurnReason.history_unavailable

    first_in_window: int | None = None
    last_in_window: int | None = None
    for idx, ts in enumerate(fp_timestamps):
        if cutoff <= ts <= now:
            if first_in_window is None:
                first_in_window = idx
            last_in_window = idx

    if first_in_window is None or last_in_window is None:
        if not index.first_parent_complete and fp_timestamps[-1] > now:
            return None, None, 0, PulseChurnReason.history_unavailable
        return index.head_oid, index.head_oid, 0, None

    stride = _oid_stride(index.object_format)
    tip_oid = _first_parent_oid_at(index.first_parent_oids, stride, first_in_window)
    spine_commits = last_in_window - first_in_window + 1
    if last_in_window + 1 < fp_count:
        base_oid = _first_parent_oid_at(index.first_parent_oids, stride, last_in_window + 1)
        return base_oid, tip_oid, spine_commits, None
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

    grid = _build_window_grid(index, window=window, now=now)
    n_buckets = len(grid.buckets)
    bucket_commits = [0] * n_buckets
    bucket_authors: list[set[int]] = [set() for _ in range(n_buckets)]
    weekday_counts = [0, 0, 0, 0, 0, 0, 0]
    commits_window = 0
    non_merge_window = 0
    window_author_commits: dict[int, int] = {}
    window_author_first: dict[int, int] = {}
    window_author_last: dict[int, int] = {}
    primary_authors = [a for a in index.authors if a.commits > 0]

    if window is PulseWindow.all:
        if n_buckets > 0:
            for i in range(total_scanned):
                ts = timestamps[i]
                aidx = author_ids[i]
                commits_window += 1
                if not merges[i]:
                    non_merge_window += 1
                weekday_counts[_weekday_index(ts)] += 1
                bidx = _bucket_index(grid, ts)
                bucket_commits[bidx] += 1
                bucket_authors[bidx].add(aidx)

        cadence = PulseCadence(
            unit=grid.unit,
            bucket_step=grid.bucket_step,
            buckets=tuple(
                PulseCadenceBucket(
                    start=format_utc_timestamp(start_s),
                    end=format_utc_timestamp(end_s),
                    commits=bucket_commits[b],
                    authors=len(bucket_authors[b]),
                )
                for b, (start_s, end_s) in enumerate(grid.buckets)
            ),
        )

        # Lifetime primary-author tallies stay strictly primary-only for /api/git/pulse parity.
        contributors_window = len(primary_authors)
        ranked_all = sorted(
            primary_authors,
            key=lambda a: (-a.commits, -(a.last_commit_at or 0), a.contributor_id),
        )[:OVERVIEW_TOP_CONTRIBUTORS]
        top_contributors = tuple(
            PulseContributorSummary(
                type="contributor",
                id=a.contributor_id,
                href=f"/view/#contributor={a.contributor_id}",
                title=a.primary_name,
                updated_at=format_utc_timestamp(a.last_commit_at or 0),
                actor=Actor(
                    name=a.primary_name,
                    login=None,
                    avatar_url=None,
                    is_bot=a.is_bot,
                    contributor_id=a.contributor_id,
                ),
                commits=a.commits,
                share=round(a.commits / commits_window, 4) if commits_window > 0 else 0.0,
                first_commit_at=format_utc_timestamp(a.first_commit_at or 0),
                last_commit_at=format_utc_timestamp(a.last_commit_at or 0),
                is_bot=a.is_bot,
                emails_count=1,
                sample_commit_oid=a.sample_commit_oid,
            )
            for a in ranked_all
        )
    else:
        assert grid.cutoff is not None
        cutoff = grid.cutoff
        if n_buckets > 0:
            for i in range(total_scanned):
                ts = timestamps[i]
                if ts < cutoff or ts > now:
                    continue
                aidx = author_ids[i]
                commits_window += 1
                if not merges[i]:
                    non_merge_window += 1
                weekday_counts[_weekday_index(ts)] += 1
                bidx = _bucket_index(grid, ts)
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

        cadence = PulseCadence(
            unit=grid.unit,
            bucket_step=grid.bucket_step,
            buckets=tuple(
                PulseCadenceBucket(
                    start=format_utc_timestamp(start_s),
                    end=format_utc_timestamp(end_s),
                    commits=bucket_commits[b],
                    authors=len(bucket_authors[b]),
                )
                for b, (start_s, end_s) in enumerate(grid.buckets)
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
                title=index.authors[aidx].primary_name,
                updated_at=format_utc_timestamp(window_author_last[aidx]),
                actor=Actor(
                    name=index.authors[aidx].primary_name,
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
            contributors_total=len(primary_authors),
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


def project_contributors(
    index: PulseIndex,
    *,
    window: ContributorWindow,
    sort: ContributorSort,
    q: str,
    include_bots: bool,
    include_coauthors: bool,
    after: str | None,
    limit: int,
    now: int,
    served_ref: str | None,
) -> GitContributorsResponse:
    """Project a settled :class:`PulseIndex` into one paginated :class:`GitContributorsResponse`."""
    offset = 0
    if after is not None:
        cursor_gen, offset = parse_contributors_cursor(after)
        if cursor_gen != index.generation:
            raise StaleContributorsCursorError("contributor index changed; refresh required")

    total_scanned = len(index.commit_timestamps)
    timestamps = index.commit_timestamps
    commit_authors = index.commit_authors
    co_commits = index.coauthor_commit_indices
    co_authors = index.coauthor_author_indices
    authors = index.authors

    grid = _build_window_grid(index, window=window, now=now)
    n_buckets = len(grid.buckets)
    bucket_commits = [0] * n_buckets
    bucket_authors: list[set[int]] = [set() for _ in range(n_buckets)]

    cutoff = grid.cutoff
    cutoff_30d = max(0, now - _ACTIVE_30D_SECONDS)
    commits_window = 0
    active_30d_indices: set[int] = set()

    # Window per-author tallies (for window=all we also verify exact totals in one pass).
    author_primary: dict[int, int] = {}
    author_coauthored: dict[int, int] = {}
    author_first: dict[int, int] = {}
    author_last: dict[int, int] = {}

    if cutoff is None:
        # window=all: scan primary commits once for timeline + 30d active set.
        if n_buckets > 0:
            for i in range(total_scanned):
                ts = timestamps[i]
                aidx = commit_authors[i]
                commits_window += 1
                bidx = _bucket_index(grid, ts)
                bucket_commits[bidx] += 1
                bucket_authors[bidx].add(aidx)
                if cutoff_30d <= ts <= now:
                    active_30d_indices.add(aidx)
        if include_coauthors:
            for j in range(len(co_commits)):
                ts = timestamps[co_commits[j]]
                if cutoff_30d <= ts <= now:
                    active_30d_indices.add(co_authors[j])
        for aidx, author in enumerate(authors):
            if author.commits > 0:
                author_primary[aidx] = author.commits
                assert author.first_commit_at is not None and author.last_commit_at is not None
                author_first[aidx] = author.first_commit_at
                author_last[aidx] = author.last_commit_at
            if include_coauthors and author.coauthored_commits > 0:
                author_coauthored[aidx] = author.coauthored_commits
                assert (
                    author.first_coauthored_at is not None and author.last_coauthored_at is not None
                )
                prev_first = author_first.get(aidx)
                author_first[aidx] = (
                    author.first_coauthored_at
                    if prev_first is None
                    else min(prev_first, author.first_coauthored_at)
                )
                prev_last = author_last.get(aidx)
                author_last[aidx] = (
                    author.last_coauthored_at
                    if prev_last is None
                    else max(prev_last, author.last_coauthored_at)
                )
    else:
        for i in range(total_scanned):
            ts = timestamps[i]
            aidx = commit_authors[i]
            if cutoff_30d <= ts <= now:
                active_30d_indices.add(aidx)
            if ts < cutoff or ts > now:
                continue
            commits_window += 1
            if n_buckets > 0:
                bidx = _bucket_index(grid, ts)
                bucket_commits[bidx] += 1
                bucket_authors[bidx].add(aidx)
            author_primary[aidx] = author_primary.get(aidx, 0) + 1
            prev_first = author_first.get(aidx)
            if prev_first is None or ts < prev_first:
                author_first[aidx] = ts
            prev_last = author_last.get(aidx)
            if prev_last is None or ts > prev_last:
                author_last[aidx] = ts

        if include_coauthors:
            for j in range(len(co_commits)):
                ts = timestamps[co_commits[j]]
                aidx = co_authors[j]
                if cutoff_30d <= ts <= now:
                    active_30d_indices.add(aidx)
                if ts < cutoff or ts > now:
                    continue
                author_coauthored[aidx] = author_coauthored.get(aidx, 0) + 1
                prev_first = author_first.get(aidx)
                if prev_first is None or ts < prev_first:
                    author_first[aidx] = ts
                prev_last = author_last.get(aidx)
                if prev_last is None or ts > prev_last:
                    author_last[aidx] = ts

    def _is_eligible(author: _AuthorRecord) -> bool:
        bot = author.effective_is_bot if include_coauthors else author.is_bot
        if not include_bots and bot:
            return False
        if not include_coauthors and author.commits <= 0:
            return False
        return (author.commits + (author.coauthored_commits if include_coauthors else 0)) > 0

    contributors_total = sum(1 for a in authors if _is_eligible(a))
    contributors_active_30d = sum(1 for aidx in active_30d_indices if _is_eligible(authors[aidx]))

    needle = q.strip().casefold()
    # Build matching candidate tuples: (aidx, display_name, commits, coauthored, first_ts, last_ts)
    candidates: list[tuple[int, str, int, int, int, int]] = []
    for aidx, author in enumerate(authors):
        if not _is_eligible(author):
            continue
        p_count = author_primary.get(aidx, 0)
        c_count = author_coauthored.get(aidx, 0) if include_coauthors else 0
        if p_count + c_count <= 0:
            continue
        display_name = author.effective_name if include_coauthors else author.primary_name
        if needle and not (
            needle in display_name.casefold()
            or needle in author.key.casefold()
            or needle in author.contributor_id.casefold()
        ):
            continue
        candidates.append(
            (aidx, display_name, p_count, c_count, author_first[aidx], author_last[aidx])
        )

    if sort is ContributorSort.commits:
        candidates.sort(
            key=lambda item: (
                -(item[2] + item[3]),
                -item[2],
                -item[5],
                authors[item[0]].contributor_id,
            )
        )
    elif sort is ContributorSort.recent:
        candidates.sort(
            key=lambda item: (
                -item[5],
                -(item[2] + item[3]),
                authors[item[0]].contributor_id,
            )
        )
    else:
        candidates.sort(key=lambda item: (item[1].casefold(), authors[item[0]].contributor_id))

    contributors_matching = len(candidates)
    page_items = candidates[offset : offset + limit]
    next_offset = offset + len(page_items)
    next_after = (
        format_contributors_cursor(index.generation, next_offset)
        if next_offset < contributors_matching
        else None
    )

    # Materialize per-row sparklines ONLY for the <= limit rows on this page.
    sparklines: list[list[int]] = [[0] * n_buckets for _ in range(len(page_items))]
    if page_items and n_buckets > 0:
        page_pos_by_author = {item[0]: pos for pos, item in enumerate(page_items)}
        for i in range(total_scanned):
            row_pos = page_pos_by_author.get(commit_authors[i])
            if row_pos is None:
                continue
            ts = timestamps[i]
            if cutoff is not None and (ts < cutoff or ts > now):
                continue
            sparklines[row_pos][_bucket_index(grid, ts)] += 1
        if include_coauthors:
            for j in range(len(co_commits)):
                row_pos = page_pos_by_author.get(co_authors[j])
                if row_pos is None:
                    continue
                ts = timestamps[co_commits[j]]
                if cutoff is not None and (ts < cutoff or ts > now):
                    continue
                sparklines[row_pos][_bucket_index(grid, ts)] += 1

    rows = tuple(
        GitContributorRow(
            type="contributor",
            id=authors[aidx].contributor_id,
            href=f"/view/#contributor={authors[aidx].contributor_id}",
            title=display_name,
            updated_at=format_utc_timestamp(last_ts),
            actor=Actor(
                name=display_name,
                login=None,
                avatar_url=None,
                is_bot=authors[aidx].effective_is_bot
                if include_coauthors
                else authors[aidx].is_bot,
                contributor_id=authors[aidx].contributor_id,
            ),
            commits=p_count,
            coauthored_commits=c_count,
            share=round(p_count / commits_window, 4) if commits_window > 0 else 0.0,
            first_commit_at=format_utc_timestamp(first_ts),
            last_commit_at=format_utc_timestamp(last_ts),
            is_bot=authors[aidx].effective_is_bot if include_coauthors else authors[aidx].is_bot,
            emails_count=1,
            sample_commit_oid=authors[aidx].effective_sample_oid,
            sparkline=tuple(sparklines[pos]),
        )
        for pos, (aidx, display_name, p_count, c_count, first_ts, last_ts) in enumerate(page_items)
    )

    timeline = tuple(
        PulseCadenceBucket(
            start=format_utc_timestamp(start_s),
            end=format_utc_timestamp(end_s),
            commits=bucket_commits[b],
            authors=len(bucket_authors[b]),
        )
        for b, (start_s, end_s) in enumerate(grid.buckets)
    )
    axis = ContributorAxis(
        start=None if n_buckets == 0 else format_utc_timestamp(grid.buckets[0][0]),
        end=None if n_buckets == 0 else format_utc_timestamp(grid.buckets[-1][1]),
        unit=grid.unit,
        bucket_step=grid.bucket_step,
        bucket_count=n_buckets,
    )

    return GitContributorsResponse(
        rows=rows,
        next_after=next_after,
        complete=True,
        truncated=index.truncated,
        generation=index.generation,
        is_repo=True,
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
        totals=GitContributorsTotals(
            contributors_total=contributors_total,
            contributors_matching=contributors_matching,
            contributors_active_30d=contributors_active_30d,
            commits_default=index.commits_default,
            commits_all=index.commits_all,
            commits_window=commits_window,
        ),
        axis=axis,
        timeline=timeline,
    )


def _provisional_contributors_response(
    *,
    state: PulseProgressState,
    scope: PulseScope,
    window: ContributorWindow,
    served_ref: str | None,
    head_oid: str | None,
    commits_scanned: int,
    reason: str | None = None,
) -> GitContributorsResponse:
    """Honest provisional envelope for ``GET /api/git/contributors`` while indexing or failed."""
    generation = _compute_generation(
        state.value,
        scope.value,
        head_oid or "",
        commits_scanned,
        reason or "",
    )
    return GitContributorsResponse(
        rows=(),
        next_after=None,
        complete=False,
        truncated=False,
        generation=generation,
        is_repo=True,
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
        totals=GitContributorsTotals(),
        axis=ContributorAxis(
            start=None,
            end=None,
            unit=_default_cadence_unit(window),
            bucket_count=0,
        ),
        timeline=(),
    )


def _provisional_contributor_detail_response(
    *,
    state: PulseProgressState,
    scope: PulseScope,
    served_ref: str | None,
    head_oid: str | None,
    commits_scanned: int,
    reason: str | None = None,
) -> GitContributorDetailResponse:
    """Honest provisional envelope for ``GET /api/git/contributor`` while indexing or failed."""
    generation = _compute_generation(
        state.value,
        scope.value,
        head_oid or "",
        commits_scanned,
        reason or "",
    )
    return GitContributorDetailResponse(
        is_repo=True,
        generation=generation,
        scope=scope,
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
        contributor=None,
        recent_commits=(),
        areas=(),
        areas_commits_scanned=0,
        areas_truncated=False,
        areas_unavailable_reason=None,
    )


async def build_unborn_contributors(
    location: GitLocation,
    *,
    scope: PulseScope,
    window: ContributorWindow,
    after: str | None,
    served_ref: str | None,
    state: str | None = None,
) -> GitContributorsResponse:
    """Ready empty contributors envelope for a repository whose HEAD is unborn."""
    refs = await _read_refs_snapshot(location, served_ref=served_ref)
    commits_all: int | None = 0
    if refs.branches_count > 0 or refs.tags_count > 0:
        try:
            all_scope = await current_history_scope(location, wants_all=True, state=state)
        except GitError:
            commits_all = None
        else:
            commits_all = await _rev_list_count(location, all_scope.arguments)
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
    if after is not None:
        cursor_gen, _offset = parse_contributors_cursor(after)
        if cursor_gen != generation:
            raise StaleContributorsCursorError("contributor index changed; refresh required")
    return GitContributorsResponse(
        rows=(),
        next_after=None,
        complete=True,
        truncated=False,
        generation=generation,
        is_repo=True,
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
        totals=GitContributorsTotals(
            contributors_total=0,
            contributors_matching=0,
            contributors_active_30d=0,
            commits_default=0,
            commits_all=commits_all,
            commits_window=0,
        ),
        axis=ContributorAxis(
            start=None,
            end=None,
            unit=_default_cadence_unit(window),
            bucket_count=0,
        ),
        timeline=(),
    )


def _author_filter_args(records: Sequence[_AuthorRecord]) -> list[str] | None:
    """Build exact ASCII ``--author=<email>`` pre-filters, or ``None`` when full scan is required.

    Returns ``[]`` when no record has primary commits. Returns ``None`` whenever any active
    primary record observed an email-less commit, padded email whitespace, or non-ASCII
    email bytes — Git's ``--fixed-strings -i`` under ``LC_ALL=C`` (used on every
    :class:`RepositoryStoreTarget`) only folds ASCII, and unbracketed patterns suffer
    substring false positives.
    """
    active = [record for record in records if record.commits > 0]
    if not active:
        return []
    if any(
        record.primary_needs_full_scan or not record.has_email or not record.key.isascii()
        for record in active
    ):
        return None
    patterns: list[str] = []
    seen: set[str] = set()
    for record in active:
        pat = f"<{record.key}>"
        if "\x00" in pat:
            return None
        if pat not in seen:
            seen.add(pat)
            patterns.append(f"--author={pat}")
    return patterns


async def _stream_git_nul_tokens(
    args: Sequence[str],
    location: GitLocation,
    *,
    stdin_payload: bytes,
    timeout_s: float,
    max_bytes: int | None,
    on_token: Callable[[bytes], bool],
) -> None:
    """Stream NUL-delimited stdout tokens from ``spawn_git_at`` with bounded memory.

    *on_token* receives each non-empty NUL-terminated token and returns ``True`` to stop
    early (terminating and reaping Git without treating its signal exit as a failure).
    """
    proc = await spawn_git_at(args, location, pipe_stdin=True)
    stopped_early = False
    returncode = 0
    stderr = b""
    total_bytes = 0
    stderr_task = asyncio.create_task(_read_stderr(proc.stderr))
    stdin_task = asyncio.create_task(_write_stdin(proc.stdin, stdin_payload))
    try:
        async with asyncio.timeout(timeout_s):
            assert proc.stdout is not None
            pending = bytearray()
            while chunk := await proc.stdout.read(_STREAM_CHUNK_BYTES):
                start = 0
                while True:
                    nul = chunk.find(b"\x00", start)
                    if nul == -1:
                        tail = chunk[start:]
                        total_bytes += len(tail)
                        if max_bytes is not None and total_bytes > max_bytes:
                            raise GitOutputTooLargeError("git log output exceeded safety limit")
                        if len(pending) + len(tail) > _MAX_RECORD_BYTES:
                            raise GitOutputTooLargeError("git log token exceeded safety limit")
                        pending.extend(tail)
                        break
                    total_bytes += (nul + 1) - start
                    if max_bytes is not None and total_bytes > max_bytes:
                        raise GitOutputTooLargeError("git log output exceeded safety limit")
                    if pending:
                        if len(pending) + (nul - start) > _MAX_RECORD_BYTES:
                            raise GitOutputTooLargeError("git log token exceeded safety limit")
                        pending.extend(chunk[start:nul])
                        token = bytes(pending)
                        pending.clear()
                    else:
                        token = chunk[start:nul]
                    start = nul + 1
                    if token and on_token(token):
                        stopped_early = True
                        break
                if stopped_early:
                    break
            if not stopped_early and pending:
                if on_token(bytes(pending)):
                    stopped_early = True
                pending.clear()
            if not stopped_early:
                await stdin_task
                returncode = await proc.wait()
                stderr = await stderr_task
    except TimeoutError:
        raise GitTimeoutError("git contributor log timed out and was terminated") from None
    finally:
        # Terminate Git before awaiting cancelled pipe tasks so an early stop or timeout
        # can never deadlock on a full stdin/stderr pipe buffer.
        await terminate_git_process(proc)
        for task in (stdin_task, stderr_task):
            if not task.done():
                task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    if not stopped_early and returncode != 0:
        raise GitCommandError(args, returncode, stderr.decode("utf-8", errors="replace"))


async def _read_contributor_recent_commits(
    location: GitLocation,
    *,
    stdin_revisions: Sequence[str],
    records: Sequence[_AuthorRecord],
    commits_limit: int,
) -> tuple[PulseCommitSummary, ...]:
    """Stream up to *commits_limit* recent commits strictly matching *records*' normalized keys."""
    if not stdin_revisions or commits_limit <= 0:
        return ()
    author_args = _author_filter_args(records)
    if author_args == []:
        return ()

    author_by_key = {r.key: r for r in records if r.commits > 0}
    target_keys = frozenset(author_by_key)
    filter_flags = ["--fixed-strings", "-i", *author_args] if author_args is not None else []
    args = [
        *_mailmap_args(location),
        "log",
        *GIT_NO_DRIVER_ARGS,
        "-z",
        *filter_flags,
        f"--format={_RECENT_COMMIT_FORMAT}",
        "--stdin",
    ]
    stdin_payload = ("\n".join(stdin_revisions) + "\n").encode("ascii")
    summaries: list[PulseCommitSummary] = []

    def on_token(raw_record: bytes) -> bool:
        text = raw_record.decode("utf-8", errors="replace")
        fields = text.split(_FIELD_SEP, _RECENT_COMMIT_FIELD_COUNT - 1)
        if len(fields) != _RECENT_COMMIT_FIELD_COUNT:
            return False
        oid, _parents, authored_raw, _committed_raw, author_name, author_email, subject = fields
        if not is_full_revision(oid):
            return False
        key = _contributor_key(author_name, author_email)
        if key not in target_keys:
            return False
        rec = author_by_key[key]
        authored_at = _parse_git_timestamp(authored_raw)
        summaries.append(
            PulseCommitSummary(
                type="commit",
                id=oid,
                href=f"/commit/{oid}",
                title=subject,
                updated_at=format_utc_timestamp(authored_at),
                actor=Actor(
                    name=rec.effective_name,
                    login=None,
                    avatar_url=None,
                    is_bot=rec.is_bot,
                    contributor_id=rec.contributor_id,
                ),
            )
        )
        return len(summaries) >= commits_limit

    await _stream_git_nul_tokens(
        args,
        location,
        stdin_payload=stdin_payload,
        timeout_s=location.read_policy.timeout_s,
        max_bytes=None,
        on_token=on_token,
    )
    return tuple(summaries)


def _parse_area_header(token: bytes) -> tuple[str, str, str] | None:
    if not token.startswith(b"\x1e"):
        return None
    parts = token[1:].decode("utf-8", errors="replace").split(_FIELD_SEP, 2)
    if len(parts) != 3 or not is_full_revision(parts[0]):
        return None
    return parts[0], parts[1], parts[2]


class _AreaStreamParser:
    """Incremental parser for ``git log -z --no-renames --name-only`` token streams."""

    __slots__ = (
        "_current_dirs",
        "_current_is_shallow",
        "_current_matched",
        "_dir_counts",
        "_expecting_first_path",
        "_max_commits",
        "_scanned",
        "_shallow_boundary",
        "_skipped_shallow",
        "_target_keys",
        "_top_limit",
        "_truncated",
    )

    def __init__(
        self,
        *,
        target_keys: frozenset[str],
        shallow_boundary: frozenset[str],
        max_commits: int,
        top_limit: int,
    ) -> None:
        self._target_keys = target_keys
        self._shallow_boundary = shallow_boundary
        self._max_commits = max_commits
        self._top_limit = top_limit
        self._dir_counts: dict[str, int] = {}
        self._scanned = 0
        self._truncated = False
        self._skipped_shallow = 0
        self._current_matched = False
        self._current_is_shallow = False
        self._expecting_first_path = False
        self._current_dirs: set[str] = set()

    def _flush_commit(self) -> None:
        if not self._current_matched:
            self._current_dirs.clear()
            return
        if self._current_is_shallow:
            self._skipped_shallow += 1
            self._current_dirs.clear()
            return
        if self._scanned >= self._max_commits:
            self._truncated = True
            self._current_dirs.clear()
            return
        self._scanned += 1
        for top_dir in self._current_dirs:
            self._dir_counts[top_dir] = self._dir_counts.get(top_dir, 0) + 1
        self._current_dirs.clear()

    def feed(self, token: bytes) -> bool:
        """Consume one non-empty NUL-delimited token; return ``True`` to stop streaming."""
        header = _parse_area_header(token)
        if header is not None:
            self._flush_commit()
            if self._truncated:
                self._current_matched = False
                return True
            oid, author_name, author_email = header
            matched = _contributor_key(author_name, author_email) in self._target_keys
            is_shallow = oid in self._shallow_boundary
            if matched and not is_shallow and self._scanned >= self._max_commits:
                self._truncated = True
                self._current_matched = False
                self._current_is_shallow = False
                self._expecting_first_path = False
                return True
            self._current_matched = matched
            self._current_is_shallow = is_shallow
            self._expecting_first_path = True
            return False
        if not self._current_matched or self._current_is_shallow:
            self._expecting_first_path = False
            return False
        if self._expecting_first_path:
            self._expecting_first_path = False
            if token.startswith(b"\n"):
                token = token[1:]
            if not token:
                return False
        path = token.decode("utf-8", errors="replace")
        top_dir = path.split("/", 1)[0] if "/" in path else "(root)"
        self._current_dirs.add(top_dir)
        return False

    def finish(
        self, *, truncated_override: bool = False
    ) -> tuple[tuple[ContributorArea, ...], int, bool, str | None]:
        if not self._truncated:
            self._flush_commit()
        truncated = self._truncated or truncated_override
        if self._scanned == 0 and self._skipped_shallow > 0:
            return (), 0, False, "history_unavailable"
        ranked = sorted(self._dir_counts.items(), key=lambda item: (-item[1], item[0]))[
            : self._top_limit
        ]
        areas = tuple(
            ContributorArea(
                path=path,
                commits=count,
                share=round(count / self._scanned, 4) if self._scanned > 0 else 0.0,
            )
            for path, count in ranked
        )
        return areas, self._scanned, truncated, None


async def _read_contributor_areas(
    location: GitLocation,
    *,
    stdin_revisions: Sequence[str],
    records: Sequence[_AuthorRecord],
    shallow_boundary: frozenset[str] | None,
    max_commits: int,
    top_limit: int = CONTRIBUTOR_AREAS_TOP_LIMIT,
) -> tuple[tuple[ContributorArea, ...], int, bool, str | None]:
    """Compute bounded top touched top-level directories for *records* via streaming ``git log``."""
    if shallow_boundary is None:
        return (), 0, False, "history_unavailable"
    if not stdin_revisions:
        return (), 0, False, None
    author_args = _author_filter_args(records)
    if author_args == []:
        return (), 0, False, None

    target_keys = frozenset(r.key for r in records if r.commits > 0)
    stdin_payload = ("\n".join(stdin_revisions) + "\n").encode("ascii")
    timeout_s = location.read_policy.timeout_s
    max_bytes = location.read_policy.max_bytes
    area_format = f"{_AREA_RECORD_SEP}%H{_FIELD_SEP}%an{_FIELD_SEP}%ae"

    try:
        if author_args is not None:
            # Fast path: every active primary record has exact ASCII email pre-filters, so Git
            # computes --name-only tree diffs only on matching commits while Python stops once
            # max_commits + 1 post-filtered non-shallow commits are observed.
            parser = _AreaStreamParser(
                target_keys=target_keys,
                shallow_boundary=shallow_boundary,
                max_commits=max_commits,
                top_limit=top_limit,
            )
            args = [
                *_mailmap_args(location),
                "log",
                *GIT_NO_DRIVER_ARGS,
                "-z",
                "--no-renames",
                "--name-only",
                "--no-merges",
                "--fixed-strings",
                "-i",
                *author_args,
                f"--format={area_format}",
                "--stdin",
            ]
            await _stream_git_nul_tokens(
                args,
                location,
                stdin_payload=stdin_payload,
                timeout_s=timeout_s,
                max_bytes=max_bytes,
                on_token=parser.feed,
            )
            return parser.finish()

        # Fallback path for non-ASCII / email-less / mixed primary identities:
        # 1) Stream header-only commits (zero tree diffs on unrelated authors) to collect up to
        #    max_commits matching non-shallow OIDs and exact truncation / shallow-skip state.
        # 2) Compute --name-only only for those <= max_commits OIDs via --no-walk=unsorted.
        matched_oids: list[str] = []
        step1_truncated = False
        skipped_shallow = 0

        def on_header_token(token: bytes) -> bool:
            nonlocal step1_truncated, skipped_shallow
            fields = token.decode("utf-8", errors="replace").split(_FIELD_SEP, 2)
            if len(fields) != 3:
                return False
            oid, author_name, author_email = fields
            if not is_full_revision(oid):
                return False
            if _contributor_key(author_name, author_email) not in target_keys:
                return False
            if oid in shallow_boundary:
                skipped_shallow += 1
                return False
            if len(matched_oids) >= max_commits:
                step1_truncated = True
                return True
            matched_oids.append(oid)
            return False

        header_args = [
            *_mailmap_args(location),
            "log",
            *GIT_NO_DRIVER_ARGS,
            "-z",
            "--no-merges",
            f"--format=%H{_FIELD_SEP}%an{_FIELD_SEP}%ae",
            "--stdin",
        ]
        await _stream_git_nul_tokens(
            header_args,
            location,
            stdin_payload=stdin_payload,
            timeout_s=timeout_s,
            max_bytes=None,
            on_token=on_header_token,
        )
        if not matched_oids:
            reason = "history_unavailable" if not step1_truncated and skipped_shallow > 0 else None
            return (), 0, step1_truncated, reason

        parser = _AreaStreamParser(
            target_keys=target_keys,
            shallow_boundary=shallow_boundary,
            max_commits=max_commits,
            top_limit=top_limit,
        )
        name_only_args = [
            *_mailmap_args(location),
            "log",
            *GIT_NO_DRIVER_ARGS,
            "-z",
            "--no-walk=unsorted",
            "--no-renames",
            "--name-only",
            f"--format={area_format}",
            "--stdin",
        ]
        oid_payload = ("\n".join(matched_oids) + "\n").encode("ascii")
        await _stream_git_nul_tokens(
            name_only_args,
            location,
            stdin_payload=oid_payload,
            timeout_s=timeout_s,
            max_bytes=max_bytes,
            on_token=parser.feed,
        )
        return parser.finish(truncated_override=step1_truncated)
    except (GitTimeoutError, GitOutputTooLargeError):
        return (), 0, False, "too_costly"
    except GitCommandError as exc:
        summary = exc.stderr_summary.lower()
        if any(marker in summary for marker in _MISSING_OBJECT_MARKERS):
            return (), 0, False, "objects_unavailable"
        log.warning("contributor areas log failed: %s", failure_detail(exc))
        return (), 0, False, "git_failed"
    except GitError as exc:
        log.warning("contributor areas log error: %s", failure_detail(exc))
        return (), 0, False, "git_failed"


def _extract_subject_pr_number(subject: str, *, is_merge: bool) -> int | None:
    """Extract an unambiguous PR number from a squash-merge `` (#N)`` or GitHub merge subject."""
    stripped = subject.rstrip()
    suffix = _SUBJECT_PR_SUFFIX_RE.search(stripped)
    if suffix is not None:
        return int(suffix.group(1))
    if is_merge:
        merge_match = _MERGE_PR_SUBJECT_RE.match(stripped)
        if merge_match is not None:
            return int(merge_match.group(1))
    return None


def _parse_commit_bar_header(
    token: bytes,
) -> tuple[str, list[str], int, int, str, str, str] | None:
    if not token.startswith(b"\x1e"):
        return None
    parts = (
        token[1:]
        .decode("utf-8", errors="replace")
        .split(_FIELD_SEP, _RECENT_COMMIT_FIELD_COUNT - 1)
    )
    if len(parts) != _RECENT_COMMIT_FIELD_COUNT:
        return None
    oid, parents_raw, authored_raw, committed_raw, author_name, author_email, subject = parts
    if not is_full_revision(oid):
        return None
    parents = [p for p in parents_raw.split(" ") if is_full_revision(p)]
    authored_at = _parse_git_timestamp(authored_raw)
    committed_at = _parse_git_timestamp(committed_raw)
    return oid, parents, authored_at, committed_at, author_name, author_email, subject


class _CommitBarStreamParser:
    """Incremental parser for ``git log -z --no-renames --numstat`` commit-bar streams."""

    __slots__ = (
        "_bars",
        "_cur_add",
        "_cur_author_name",
        "_cur_authored_at",
        "_cur_committed_at",
        "_cur_contributor_id",
        "_cur_del",
        "_cur_files",
        "_cur_included",
        "_cur_is_bot",
        "_cur_is_merge",
        "_cur_merge_parent_oid",
        "_cur_oid",
        "_cur_parent_count",
        "_cur_pr_number",
        "_cur_subject",
        "_cutoff",
        "_expecting_first_stat",
        "_hit_over_cap",
        "_hit_shallow",
        "_max_commits",
        "_now",
        "_shallow_boundary",
    )

    def __init__(
        self,
        *,
        cutoff: int | None,
        now: int,
        max_commits: int,
        shallow_boundary: frozenset[str],
    ) -> None:
        self._cutoff = cutoff
        self._now = now
        self._max_commits = max_commits
        self._shallow_boundary = shallow_boundary
        self._bars: list[PulseCommitBar] = []
        self._hit_shallow = False
        self._hit_over_cap = False
        self._cur_included = False
        self._expecting_first_stat = False
        self._cur_oid = ""
        self._cur_authored_at = 0
        self._cur_committed_at = 0
        self._cur_subject = ""
        self._cur_author_name = "Unknown"
        self._cur_contributor_id = ""
        self._cur_is_bot = False
        self._cur_is_merge = False
        self._cur_parent_count = 0
        self._cur_merge_parent_oid: str | None = None
        self._cur_pr_number: int | None = None
        self._cur_add = 0
        self._cur_del = 0
        self._cur_files = 0

    def _flush_commit(self) -> None:
        if not self._cur_included:
            return
        self._cur_included = False
        self._bars.append(
            PulseCommitBar(
                oid=self._cur_oid,
                short_oid=short_commit(self._cur_oid),
                authored_at=self._cur_authored_at,
                committed_at=self._cur_committed_at,
                subject=self._cur_subject,
                author_name=self._cur_author_name,
                contributor_id=self._cur_contributor_id,
                is_bot=self._cur_is_bot,
                additions=self._cur_add,
                deletions=self._cur_del,
                files_changed=self._cur_files,
                is_merge=self._cur_is_merge,
                parent_count=self._cur_parent_count,
                merge_parent_oid=self._cur_merge_parent_oid,
                pr_number=self._cur_pr_number,
            )
        )

    def feed(self, token: bytes) -> bool:
        """Consume one non-empty NUL-delimited token; return ``True`` to stop streaming."""
        header = _parse_commit_bar_header(token)
        if header is not None:
            self._flush_commit()
            oid, parents, authored_at, committed_at, author_name, author_email, raw_subject = header
            if self._cutoff is not None and (authored_at < self._cutoff or authored_at > self._now):
                self._cur_included = False
                self._expecting_first_stat = False
                return False
            if self._shallow_boundary and oid in self._shallow_boundary:
                self._hit_shallow = True
                self._cur_included = False
                return True
            if len(self._bars) >= self._max_commits:
                self._hit_over_cap = True
                self._cur_included = False
                return True
            parent_count = len(parents)
            is_merge = parent_count > 1
            cleaned_subject = raw_subject.strip("\r\n")
            pr_number = _extract_subject_pr_number(cleaned_subject, is_merge=is_merge)
            bounded_subject = cleaned_subject[:PULSE_COMMIT_BAR_SUBJECT_MAX_CHARS]
            self._cur_oid = oid
            self._cur_authored_at = authored_at
            self._cur_committed_at = committed_at
            self._cur_subject = bounded_subject
            self._cur_author_name = author_name.strip() or "Unknown"
            self._cur_contributor_id = contributor_id_for(author_name, author_email)
            self._cur_is_bot = is_bot_author(author_name, author_email)
            self._cur_is_merge = is_merge
            self._cur_parent_count = parent_count
            self._cur_merge_parent_oid = parents[1] if is_merge else None
            self._cur_pr_number = pr_number
            self._cur_add = 0
            self._cur_del = 0
            self._cur_files = 0
            self._cur_included = True
            self._expecting_first_stat = True
            return False

        if not self._cur_included:
            self._expecting_first_stat = False
            return False

        if self._expecting_first_stat:
            self._expecting_first_stat = False
            if token.startswith(b"\n"):
                token = token[1:]
        parts = token.split(b"\t", 2)
        if len(parts) == 3 and parts[2]:
            add_b, del_b, _path_b = parts
            self._cur_files += 1
            if add_b.isdigit():
                self._cur_add += int(add_b)
            if del_b.isdigit():
                self._cur_del += int(del_b)
        return False

    def finish(self) -> tuple[tuple[PulseCommitBar, ...], PulseCommitBarsReason | None]:
        if self._hit_shallow:
            return (), PulseCommitBarsReason.shallow
        if self._hit_over_cap:
            return (), PulseCommitBarsReason.over_cap
        self._flush_commit()
        self._bars.sort(key=lambda b: (b.authored_at, b.committed_at, b.oid))
        return tuple(self._bars), None


async def _read_window_commit_bars(
    location: GitLocation,
    *,
    stdin_revisions: Sequence[str],
    cutoff: int | None,
    now: int,
    expected_count: int,
    total_repo_commits: int,
    max_commits: int,
    max_header_scan: int,
    shallow_boundary: frozenset[str],
) -> tuple[tuple[PulseCommitBar, ...], PulseCommitBarsReason | None]:
    """Compute bounded per-commit ``--numstat`` bars strictly through ``spawn_git_at``.

    Small repositories (``total_repo_commits <= max_commits``) run one streaming
    ``git log -z --no-renames --numstat`` pass. Larger repositories with a bounded
    window run a fast header-only OID collect (stopping early once all *expected_count*
    commits in ``[cutoff, now]`` are gathered) followed by one
    ``git log -z --no-walk=unsorted --no-renames --numstat`` pass over only those
    ``<= max_commits`` OIDs so out-of-window commits never pay tree diffs.
    """
    if not stdin_revisions or expected_count <= 0:
        return (), None

    timeout_s = location.read_policy.timeout_s
    max_bytes = location.read_policy.max_bytes
    stdin_payload = ("\n".join(stdin_revisions) + "\n").encode("ascii")

    try:
        if cutoff is None or total_repo_commits <= max_commits:
            parser = _CommitBarStreamParser(
                cutoff=cutoff,
                now=now,
                max_commits=max_commits,
                shallow_boundary=shallow_boundary,
            )
            args = [
                *_mailmap_args(location),
                "log",
                *GIT_NO_DRIVER_ARGS,
                "-z",
                "--no-renames",
                "--numstat",
                f"--format={_COMMIT_BAR_FORMAT}",
                "--stdin",
            ]
            await _stream_git_nul_tokens(
                args,
                location,
                stdin_payload=stdin_payload,
                timeout_s=timeout_s,
                max_bytes=max_bytes,
                on_token=parser.feed,
            )
            return parser.finish()

        # Two-step large-history fast path: collect the exact <= max_commits window OIDs
        # with zero tree diffs, stopping early as soon as all expected_count commits land.
        matched_oids: list[str] = []
        hit_shallow = False
        hit_over_cap = False

        def on_header_token(token: bytes) -> bool:
            nonlocal hit_shallow, hit_over_cap
            fields = token.decode("utf-8", errors="replace").split(_FIELD_SEP, 1)
            if len(fields) != 2:
                return False
            oid, authored_raw = fields
            if not is_full_revision(oid):
                return False
            authored_at = _parse_git_timestamp(authored_raw)
            if authored_at < cutoff or authored_at > now:
                return False
            if shallow_boundary and oid in shallow_boundary:
                hit_shallow = True
                return True
            if len(matched_oids) >= max_commits:
                hit_over_cap = True
                return True
            matched_oids.append(oid)
            return len(matched_oids) >= expected_count

        header_args = [
            *_mailmap_args(location),
            "log",
            *GIT_NO_DRIVER_ARGS,
            "-z",
            f"-n{max_header_scan}",
            f"--format=%H{_FIELD_SEP}%at",
            "--stdin",
        ]
        await _stream_git_nul_tokens(
            header_args,
            location,
            stdin_payload=stdin_payload,
            timeout_s=timeout_s,
            max_bytes=None,
            on_token=on_header_token,
        )
        if hit_shallow:
            return (), PulseCommitBarsReason.shallow
        if hit_over_cap:
            return (), PulseCommitBarsReason.over_cap
        if not matched_oids:
            return (), None

        parser = _CommitBarStreamParser(
            cutoff=cutoff,
            now=now,
            max_commits=max_commits,
            shallow_boundary=shallow_boundary,
        )
        numstat_args = [
            *_mailmap_args(location),
            "log",
            *GIT_NO_DRIVER_ARGS,
            "-z",
            "--no-walk=unsorted",
            "--no-renames",
            "--numstat",
            f"--format={_COMMIT_BAR_FORMAT}",
            "--stdin",
        ]
        oid_payload = ("\n".join(matched_oids) + "\n").encode("ascii")
        await _stream_git_nul_tokens(
            numstat_args,
            location,
            stdin_payload=oid_payload,
            timeout_s=timeout_s,
            max_bytes=max_bytes,
            on_token=parser.feed,
        )
        return parser.finish()
    except (GitTimeoutError, GitOutputTooLargeError):
        return (), PulseCommitBarsReason.too_costly
    except GitCommandError as exc:
        summary = exc.stderr_summary.lower()
        if any(marker in summary for marker in _MISSING_OBJECT_MARKERS):
            return (), PulseCommitBarsReason.objects_unavailable
        log.warning("pulse commit bars log failed: %s", failure_detail(exc))
        return (), PulseCommitBarsReason.git_failed
    except GitError as exc:
        log.warning("pulse commit bars log error: %s", failure_detail(exc))
        return (), PulseCommitBarsReason.git_failed


def _provisional_commit_bars_response(
    *,
    state: PulseProgressState,
    scope: PulseScope,
    window: PulseWindow,
    served_ref: str | None,
    head_oid: str | None,
    commits_scanned: int,
    cap: int,
    reason: str | None = None,
) -> GitPulseCommitsResponse:
    """Honest provisional envelope for ``GET /api/git/pulse/commits`` while indexing or failed."""
    bar_reason = (
        PulseCommitBarsReason.git_failed
        if state is PulseProgressState.failed
        else PulseCommitBarsReason.indexing
    )
    generation = _compute_generation(
        state.value,
        scope.value,
        head_oid or "",
        commits_scanned,
        reason or "",
    )
    return GitPulseCommitsResponse(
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
        available=False,
        reason=bar_reason,
        total_commits=None,
        cap=cap,
        commits=(),
    )


async def build_unborn_pulse_commits(
    location: GitLocation,
    *,
    scope: PulseScope,
    window: PulseWindow,
    served_ref: str | None,
    state: str | None = None,
    cap: int = PULSE_COMMIT_BARS_MAX_COMMITS,
) -> GitPulseCommitsResponse:
    """Ready empty commit-bars envelope for a repository whose HEAD is unborn."""
    refs = await _read_refs_snapshot(location, served_ref=served_ref)
    commits_all: int | None = 0
    if refs.branches_count > 0 or refs.tags_count > 0:
        try:
            all_scope = await current_history_scope(location, wants_all=True, state=state)
        except GitError:
            commits_all = None
        else:
            commits_all = await _rev_list_count(location, all_scope.arguments)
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
    return GitPulseCommitsResponse(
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
        available=True,
        reason=None,
        total_commits=0,
        cap=cap,
        commits=(),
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
type _CommitBarsKey = tuple[str, str, str, str, int | None, int]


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


@dataclass(frozen=True, slots=True)
class _IndexLookup:
    """Result of one shared :meth:`PulseIndexService.get_index` probe."""

    index: PulseIndex | None
    state: PulseProgressState
    head_oid: str | None
    commits_scanned: int = 0
    latest_commit: PulseCommitSummary | None = None
    reason: str | None = None


class PulseIndexService:
    """Bounded, single-flight background history indexer for pulse and contributors routes."""

    def __init__(
        self,
        *,
        max_commits: int = PULSE_MAX_COMMITS,
        prefix_commits: int = PULSE_PREFIX_COMMITS,
        churn_max_commits: int = PULSE_CHURN_MAX_COMMITS,
        commit_bars_max_commits: int = PULSE_COMMIT_BARS_MAX_COMMITS,
        areas_max_commits: int = CONTRIBUTOR_AREAS_MAX_COMMITS,
        max_reads: int = PULSE_MAX_CONCURRENT_READS,
        retry_after_s: float = PULSE_RETRY_AFTER_S,
        walk_timeout_s: float = GIT_SUBPROCESS_TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_commits = max_commits
        self._prefix_commits = prefix_commits
        self._churn_max_commits = churn_max_commits
        self._commit_bars_max_commits = commit_bars_max_commits
        self._areas_max_commits = areas_max_commits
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
        self._commit_bars_cache: OrderedDict[_CommitBarsKey, tuple[PulseCommitBar, ...]] = (
            OrderedDict()
        )

    def ready_generation(self, identity: str, scope: PulseScope, state: str | None) -> str | None:
        """Return the generation of an untruncated ready index for ``(identity, scope, state)``."""
        if state is None:
            return None
        ready = self._ready.get((identity, scope))
        if ready is not None and ready.state_token == state and not ready.truncated:
            return ready.generation
        return None

    def cross_scope_generation(self, identity: str, scope: PulseScope, state: str | None) -> str:
        """Return the other-scope generation used by ``get_contributor_detail`` for memo keys."""
        if state is None:
            return ""
        primary = self._ready.get((identity, scope))
        if primary is not None and primary.state_token == state and primary.truncated:
            return ""
        other_scope = PulseScope.all if scope is PulseScope.default else PulseScope.default
        return self.ready_generation(identity, other_scope, state) or ""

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
        self._commit_bars_cache.clear()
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
        self._commit_bars_cache.clear()
        self._gate = None

    async def get_index(
        self,
        *,
        location: GitLocation,
        context: RepoContext,
        scope: PulseScope,
        sync: bool,
        state: str | None,
        served_ref: str | None,
    ) -> _IndexLookup:
        """Shared single-flight lookup/wait used by pulse, contributors, and detail routes."""
        head_oid = context.head["revision"]
        slot: _SlotKey = (location.identity, scope)

        # 1. Exact warm hit when ref_state is named and matches.
        if state is not None:
            ready = self._ready.get(slot)
            if ready is not None and ready.state_token == state and ready.head_oid == head_oid:
                self._ready.move_to_end(slot)
                return _IndexLookup(index=ready, state=PulseProgressState.ready, head_oid=head_oid)
        elif not sync:
            # One-shot convergence delivery for uncached (ref_state=None) sync=0 pollers.
            ephemeral = self._ephemeral_ready.pop(slot, None)
            if ephemeral is not None and ephemeral.head_oid == head_oid:
                return _IndexLookup(
                    index=ephemeral, state=PulseProgressState.ready, head_oid=head_oid
                )

        # 2. Failure cooldown check (only skip respawn while state matches failed state).
        recent_failure = self._failed_recently(slot, state)
        if recent_failure is not None:
            return _IndexLookup(
                index=None,
                state=PulseProgressState.failed,
                head_oid=head_oid,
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
            return _IndexLookup(
                index=None,
                state=PulseProgressState.indexing,
                head_oid=head_oid,
                commits_scanned=progress.commits_scanned,
                latest_commit=progress.latest_commit,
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
                return _IndexLookup(
                    index=None,
                    state=PulseProgressState.failed,
                    head_oid=head_oid,
                    reason="cancelled",
                )
            else:
                break
        else:
            active_progress = self._in_progress.get(slot)
            if active_progress is not None:
                return _IndexLookup(
                    index=None,
                    state=PulseProgressState.indexing,
                    head_oid=active_progress.head_oid,
                    commits_scanned=active_progress.commits_scanned,
                    latest_commit=active_progress.latest_commit,
                )
            return _IndexLookup(
                index=None,
                state=PulseProgressState.failed,
                head_oid=head_oid,
                reason="cancelled",
            )

        if index is None:
            active_state = progress.target_token if progress is not None else state
            active_head = progress.head_oid if progress is not None else head_oid
            reason = self._failed_recently(slot, active_state) or "git_failed"
            return _IndexLookup(
                index=None,
                state=PulseProgressState.failed,
                head_oid=active_head,
                reason=reason,
            )
        return _IndexLookup(index=index, state=PulseProgressState.ready, head_oid=index.head_oid)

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
        lookup = await self.get_index(
            location=location,
            context=context,
            scope=scope,
            sync=sync,
            state=state,
            served_ref=served_ref,
        )
        if lookup.index is None:
            return _provisional_response(
                state=lookup.state,
                scope=scope,
                window=window,
                served_ref=served_ref,
                head_oid=lookup.head_oid,
                commits_scanned=lookup.commits_scanned,
                latest_commit=lookup.latest_commit,
                include_churn=include_churn,
                reason=lookup.reason,
            )
        return await self._project_with_churn(
            location=location,
            index=lookup.index,
            window=window,
            include_churn=include_churn,
            now=now,
            served_ref=served_ref,
        )

    async def get_pulse_commits(
        self,
        *,
        location: GitLocation,
        context: RepoContext,
        scope: PulseScope,
        window: PulseWindow,
        sync: bool,
        now: int,
        state: str | None,
        served_ref: str | None,
    ) -> GitPulseCommitsResponse:
        """Return bounded per-commit ``--numstat`` bars or an honest degradation reason."""
        cap = self._commit_bars_max_commits
        lookup = await self.get_index(
            location=location,
            context=context,
            scope=scope,
            sync=sync,
            state=state,
            served_ref=served_ref,
        )
        if lookup.index is None:
            return _provisional_commit_bars_response(
                state=lookup.state,
                scope=scope,
                window=window,
                served_ref=served_ref,
                head_oid=lookup.head_oid,
                commits_scanned=lookup.commits_scanned,
                cap=cap,
                reason=lookup.reason,
            )

        index = lookup.index
        total_scanned = len(index.commit_timestamps)
        progress = PulseProgress(
            state=PulseProgressState.ready,
            commits_scanned=total_scanned,
            truncated=index.truncated,
            covers_since=(
                None if index.covers_since is None else format_utc_timestamp(index.covers_since)
            ),
            reason=None,
        )
        shallow_since_iso = (
            None if index.shallow_since is None else format_utc_timestamp(index.shallow_since)
        )

        cutoff: int | None
        if window is PulseWindow.all:
            cutoff = None
            scoped_total = (
                index.commits_default if scope is PulseScope.default else index.commits_all
            )
            window_commits = scoped_total if scoped_total is not None else total_scanned
        else:
            duration_s = _BOUNDED_WINDOWS[window.value][0]
            cutoff = max(0, now - duration_s)
            window_commits = sum(1 for ts in index.commit_timestamps if cutoff <= ts <= now)

        def _make_response(
            *,
            available: bool,
            reason: PulseCommitBarsReason | None,
            total_commits: int | None,
            commits: tuple[PulseCommitBar, ...],
        ) -> GitPulseCommitsResponse:
            return GitPulseCommitsResponse(
                is_repo=True,
                generation=index.generation,
                scope=index.scope,
                window=window,
                default_branch=index.refs.default_branch,
                served_ref=served_ref,
                shallow=index.shallow,
                shallow_since=shallow_since_iso,
                progress=progress,
                available=available,
                reason=reason,
                total_commits=total_commits,
                cap=cap,
                commits=commits,
            )

        shallow_truncated = index.shallow and (
            window is PulseWindow.all
            or index.shallow_boundary is None
            or index.shallow_since is None
            or cutoff is None
            or cutoff <= index.shallow_since
        )
        if shallow_truncated:
            return _make_response(
                available=False,
                reason=PulseCommitBarsReason.shallow,
                total_commits=window_commits,
                commits=(),
            )

        index_truncated_window = index.truncated and (
            window is PulseWindow.all
            or index.covers_since is None
            or cutoff is None
            or cutoff < index.covers_since
        )
        if index_truncated_window or window_commits > cap:
            reported_total = max(window_commits, cap + 1)
            return _make_response(
                available=False,
                reason=PulseCommitBarsReason.over_cap,
                total_commits=reported_total,
                commits=(),
            )

        if window_commits == 0:
            return _make_response(
                available=True,
                reason=None,
                total_commits=0,
                commits=(),
            )

        cache_key: _CommitBarsKey = (
            location.identity,
            scope.value,
            index.generation,
            window.value,
            cutoff,
            now if cutoff is not None else 0,
        )
        cached = self._commit_bars_cache.get(cache_key) if index.graph_clean else None
        if cached is not None:
            self._commit_bars_cache.move_to_end(cache_key)
            return _make_response(
                available=True,
                reason=None,
                total_commits=len(cached),
                commits=cached,
            )

        if scope is PulseScope.default:
            stdin_revisions: Sequence[str] = (index.head_oid,) if index.head_oid is not None else ()
        else:
            all_scope = await current_history_scope(location, wants_all=True, state=state)
            stdin_revisions = all_scope.arguments

        bars, refusal = await _read_window_commit_bars(
            location,
            stdin_revisions=stdin_revisions,
            cutoff=cutoff,
            now=now,
            expected_count=window_commits,
            total_repo_commits=total_scanned,
            max_commits=cap,
            max_header_scan=self._max_commits,
            shallow_boundary=index.shallow_boundary or frozenset(),
        )
        if refusal is not None:
            reported = (
                max(window_commits, cap + 1)
                if refusal is PulseCommitBarsReason.over_cap
                else window_commits
            )
            return _make_response(
                available=False,
                reason=refusal,
                total_commits=reported,
                commits=(),
            )

        if index.graph_clean:
            self._commit_bars_cache[cache_key] = bars
            self._commit_bars_cache.move_to_end(cache_key)
            while len(self._commit_bars_cache) > _MAX_COMMIT_BARS_ENTRIES:
                self._commit_bars_cache.popitem(last=False)

        return _make_response(
            available=True,
            reason=None,
            total_commits=len(bars),
            commits=bars,
        )

    async def get_contributors(
        self,
        *,
        location: GitLocation,
        context: RepoContext,
        scope: PulseScope,
        window: ContributorWindow,
        sort: ContributorSort,
        q: str,
        include_bots: bool,
        include_coauthors: bool,
        after: str | None,
        limit: int = PULSE_CONTRIBUTORS_DEFAULT_LIMIT,
        sync: bool,
        now: int,
        state: str | None,
        served_ref: str | None,
    ) -> GitContributorsResponse:
        """Return a ready, indexing, or failed paginated contributors snapshot."""
        lookup = await self.get_index(
            location=location,
            context=context,
            scope=scope,
            sync=sync,
            state=state,
            served_ref=served_ref,
        )
        if lookup.index is None:
            return _provisional_contributors_response(
                state=lookup.state,
                scope=scope,
                window=window,
                served_ref=served_ref,
                head_oid=lookup.head_oid,
                commits_scanned=lookup.commits_scanned,
                reason=lookup.reason,
            )
        return project_contributors(
            lookup.index,
            window=window,
            sort=sort,
            q=q,
            include_bots=include_bots,
            include_coauthors=include_coauthors,
            after=after,
            limit=limit,
            now=now,
            served_ref=served_ref,
        )

    async def get_contributor_detail(
        self,
        *,
        location: GitLocation,
        context: RepoContext,
        contributor_ids: Sequence[str],
        scope: PulseScope,
        commits_limit: int = CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT,
        include_identities: bool = False,
        sync: bool,
        state: str | None,
        served_ref: str | None,
    ) -> tuple[GitContributorDetailResponse, str] | None:
        """Return ``(detail_response, other_scope_generation)``, or ``None`` if unknown (404)."""
        lookup = await self.get_index(
            location=location,
            context=context,
            scope=scope,
            sync=sync,
            state=state,
            served_ref=served_ref,
        )
        if lookup.index is None:
            return (
                _provisional_contributor_detail_response(
                    state=lookup.state,
                    scope=scope,
                    served_ref=served_ref,
                    head_oid=lookup.head_oid,
                    commits_scanned=lookup.commits_scanned,
                    reason=lookup.reason,
                ),
                "",
            )

        index = lookup.index
        requested_set = frozenset(contributor_ids)
        matched_pairs = [
            (idx, a) for idx, a in enumerate(index.authors) if a.contributor_id in requested_set
        ]
        if not matched_pairs:
            return None

        # Sort deterministically so multi-ID merged queries are order-independent.
        matched_pairs.sort(
            key=lambda item: (
                -item[1].commits,
                -item[1].coauthored_commits,
                -(
                    item[1].last_commit_at
                    if item[1].last_commit_at is not None
                    else (item[1].last_coauthored_at or 0)
                ),
                item[1].contributor_id,
            )
        )
        matched = [a for _idx, a in matched_pairs]
        matched_indices = frozenset(idx for idx, _a in matched_pairs)
        rep = matched[0]
        total_primary = sum(a.commits for a in matched)
        if len(matched_indices) == 1:
            total_coauthored = rep.coauthored_commits
        else:
            # Deduplicate co-authored commits across merged identities and never count a commit
            # authored by any merged identity as its own co-authored commit.
            merged_co_commits: set[int] = set()
            for j in range(len(index.coauthor_commit_indices)):
                if index.coauthor_author_indices[j] in matched_indices:
                    cidx = index.coauthor_commit_indices[j]
                    if index.commit_authors[cidx] not in matched_indices:
                        merged_co_commits.add(cidx)
            total_coauthored = len(merged_co_commits)
        total_scope_commits = len(index.commit_timestamps)
        share = round(total_primary / total_scope_commits, 4) if total_scope_commits > 0 else 0.0

        if total_primary > 0:
            first_ts = min(a.first_commit_at for a in matched if a.first_commit_at is not None)
            last_ts = max(a.last_commit_at for a in matched if a.last_commit_at is not None)
        else:
            first_ts = min(
                a.first_coauthored_at for a in matched if a.first_coauthored_at is not None
            )
            last_ts = max(a.last_coauthored_at for a in matched if a.last_coauthored_at is not None)

        # Pick newest non-empty primary display name across merged IDs, then co-author fallback.
        best_primary_name = max(
            (a for a in matched if a.display_name),
            key=lambda a: (a.display_name_ts, a.display_name_oid),
            default=None,
        )
        if best_primary_name is not None:
            display_name = best_primary_name.display_name
        else:
            best_co_name = max(
                (a for a in matched if a.coauthor_display_name),
                key=lambda a: (a.coauthor_display_name_ts, a.coauthor_display_name_oid),
                default=None,
            )
            display_name = (
                best_co_name.coauthor_display_name if best_co_name is not None else "Unknown"
            )

        best_primary_sample = max(
            (a for a in matched if a.sample_commit_oid),
            key=lambda a: (a.sample_commit_ts, a.sample_commit_oid),
            default=None,
        )
        if best_primary_sample is not None:
            sample_oid = best_primary_sample.sample_commit_oid
        else:
            best_co_sample = max(
                (a for a in matched if a.coauthor_sample_oid),
                key=lambda a: (a.coauthor_sample_ts, a.coauthor_sample_oid),
                default=rep,
            )
            sample_oid = best_co_sample.effective_sample_oid

        is_bot = any(a.effective_is_bot for a in matched)
        identities: tuple[GitAuthorIdentityDisclosure, ...] = ()
        if include_identities:
            identities = tuple(
                GitAuthorIdentityDisclosure(
                    contributor_id=a.contributor_id,
                    name=a.effective_name,
                    email=a.key if a.effective_has_email else None,
                    commits=a.commits,
                )
                for a in matched
            )

        # Populate commits_default / commits_all honestly without spawning an extra full walk.
        # Never combine a truncated index with an untruncated cross-scope count (which could
        # report commits_all < commits_default).
        other_scope = PulseScope.all if index.scope is PulseScope.default else PulseScope.default
        other_index = (
            self._ready.get((location.identity, other_scope))
            if state is not None and not index.truncated
            else None
        )
        if other_index is not None and (other_index.state_token != state or other_index.truncated):
            other_index = None
        used_other_gen = other_index.generation if other_index is not None else ""
        scopes_equal = (
            not index.truncated
            and index.commits_default is not None
            and index.commits_all is not None
            and index.commits_default == index.commits_all
        )
        if index.scope is PulseScope.default:
            commits_default: int | None = total_primary
            if other_index is not None:
                commits_all: int | None = sum(
                    a.commits for a in other_index.authors if a.contributor_id in requested_set
                )
            elif scopes_equal:
                commits_all = total_primary
            else:
                commits_all = None
        else:
            commits_all = total_primary
            if other_index is not None:
                commits_default = sum(
                    a.commits for a in other_index.authors if a.contributor_id in requested_set
                )
            elif scopes_equal:
                commits_default = total_primary
            else:
                commits_default = None

        recent_commits: tuple[PulseCommitSummary, ...] = ()
        areas: tuple[ContributorArea, ...] = ()
        areas_commits_scanned = 0
        areas_truncated = False
        areas_unavailable_reason: str | None = (
            "history_unavailable" if index.shallow_boundary is None else None
        )

        if total_primary > 0:
            if index.scope is PulseScope.default:
                stdin_revisions: Sequence[str] = (
                    (index.head_oid,) if index.head_oid is not None else ()
                )
            else:
                all_scope = await current_history_scope(location, wants_all=True, state=state)
                stdin_revisions = all_scope.arguments

            try:
                async with asyncio.TaskGroup() as group:
                    recent_task = group.create_task(
                        _read_contributor_recent_commits(
                            location,
                            stdin_revisions=stdin_revisions,
                            records=matched,
                            commits_limit=commits_limit,
                        )
                    )
                    areas_task = group.create_task(
                        _read_contributor_areas(
                            location,
                            stdin_revisions=stdin_revisions,
                            records=matched,
                            shallow_boundary=index.shallow_boundary,
                            max_commits=self._areas_max_commits,
                            top_limit=CONTRIBUTOR_AREAS_TOP_LIMIT,
                        )
                    )
            except ExceptionGroup as exc_group:
                # Unwrap so api_git_contributor's GitError/GitTimeoutError 500/504 mapping
                # stays exact while TaskGroup has cancelled and reaped the sibling child.
                if len(exc_group.exceptions) == 1:
                    first = exc_group.exceptions[0]
                    raise first from first.__cause__
                for exc in exc_group.exceptions:
                    if isinstance(exc, GitError):
                        raise exc from exc.__cause__
                raise
            recent_commits = recent_task.result()
            areas, areas_commits_scanned, areas_truncated, areas_unavailable_reason = (
                areas_task.result()
            )

        detail = GitContributorDetail(
            type="contributor",
            id=rep.contributor_id,
            href=f"/view/#contributor={rep.contributor_id}",
            title=display_name,
            updated_at=format_utc_timestamp(last_ts),
            actor=Actor(
                name=display_name,
                login=None,
                avatar_url=None,
                is_bot=is_bot,
                contributor_id=rep.contributor_id,
            ),
            commits=total_primary,
            coauthored_commits=total_coauthored,
            commits_default=commits_default,
            commits_all=commits_all,
            share=share,
            first_commit_at=format_utc_timestamp(first_ts),
            last_commit_at=format_utc_timestamp(last_ts),
            is_bot=is_bot,
            emails_count=len(matched),
            sample_commit_oid=sample_oid,
            identities=identities,
        )
        response = GitContributorDetailResponse(
            is_repo=True,
            generation=index.generation,
            scope=index.scope,
            default_branch=index.refs.default_branch,
            served_ref=served_ref,
            shallow=index.shallow,
            shallow_since=(
                None if index.shallow_since is None else format_utc_timestamp(index.shallow_since)
            ),
            progress=PulseProgress(
                state=PulseProgressState.ready,
                commits_scanned=total_scope_commits,
                truncated=index.truncated,
                covers_since=(
                    None if index.covers_since is None else format_utc_timestamp(index.covers_since)
                ),
                reason=None,
            ),
            contributor=detail,
            recent_commits=recent_commits,
            areas=areas,
            areas_commits_scanned=areas_commits_scanned,
            areas_truncated=areas_truncated,
            areas_unavailable_reason=areas_unavailable_reason,
        )
        return response, used_other_gen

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
                    schema_version=PULSE_INDEX_SCHEMA_VERSION,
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
                    coauthor_commit_indices=prior.coauthor_commit_indices,
                    coauthor_author_indices=prior.coauthor_author_indices,
                    authors=prior.authors,
                    first_parent_oids=prior.first_parent_oids,
                    first_parent_timestamps=prior.first_parent_timestamps,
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
                delta_commits_all_task = asyncio.create_task(
                    self._resolve_commits_all_concurrent(
                        location=location,
                        head_oid=head_oid,
                        state=state,
                    )
                )
                try:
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
                            prior.first_parent_oids,
                            prior.first_parent_timestamps,
                            prior.first_parent_complete,
                            object_format=object_format,
                        )
                        if spliced is not None:
                            fp_oids, fp_ts, fp_complete = spliced
                            merged_authors, remap = _merge_authors(prior.authors, delta.authors)
                            base_commit_count = len(prior.commit_timestamps)
                            merged_ts = array.array("q", prior.commit_timestamps)
                            merged_ts.extend(delta.commit_timestamps)
                            merged_auth = array.array("I", prior.commit_authors)
                            merged_auth.extend(remap[idx] for idx in delta.commit_authors)
                            merged_merges = bytearray(prior.commit_is_merge)
                            merged_merges.extend(delta.commit_is_merge)
                            merged_co_commits = array.array("I", prior.coauthor_commit_indices)
                            merged_co_commits.extend(
                                base_commit_count + cidx for cidx in delta.coauthor_commit_indices
                            )
                            merged_co_authors = array.array("I", prior.coauthor_author_indices)
                            merged_co_authors.extend(
                                remap[aidx] for aidx in delta.coauthor_author_indices
                            )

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
                                t
                                for t in (prior.last_commit_at, delta.last_commit_at)
                                if t is not None
                            ]
                            last_at = max(last_candidates) if last_candidates else None

                            shallow_candidates = [
                                t
                                for t in (prior.shallow_since, delta.min_boundary_ts)
                                if t is not None
                            ]
                            shallow_since = min(shallow_candidates) if shallow_candidates else None
                            commits_default = len(merged_ts)
                            raw_delta_all = await delta_commits_all_task
                            commits_all = (
                                commits_default
                                if isinstance(raw_delta_all, _PulseSameAsDefault)
                                else raw_delta_all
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
                                    schema_version=PULSE_INDEX_SCHEMA_VERSION,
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
                                    coauthor_commit_indices=merged_co_commits,
                                    coauthor_author_indices=merged_co_authors,
                                    authors=merged_authors,
                                    first_parent_oids=fp_oids,
                                    first_parent_timestamps=fp_ts,
                                    first_parent_complete=fp_complete,
                                    refs=refs,
                                    graph_clean=graph_clean,
                                ),
                                True,
                            )
                finally:
                    if not delta_commits_all_task.done():
                        delta_commits_all_task.cancel()
                    with contextlib.suppress(BaseException):
                        await delta_commits_all_task

        # Cold single-pass streaming walk of ``[head_oid]``, overlapping ``git rev-list --count``
        # for ``commits_all`` so the two independent Git processes execute concurrently.
        commits_all_task = asyncio.create_task(
            self._resolve_commits_all_concurrent(
                location=location,
                head_oid=head_oid,
                state=state,
            )
        )
        try:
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
            fp_oids, fp_ts, fp_complete = _build_first_parent_chain(head_oid, walk.parent_map)
            shallow_since = walk.min_boundary_ts
            if shallow and shallow_since is None and boundary:
                shallow_since = await _probe_shallow_since(location, boundary)

            if walk.truncated and head_oid is not None:
                commits_default = await _rev_list_count(location, (head_oid,))
            else:
                commits_default = len(walk.commit_timestamps)

            raw_commits_all = await commits_all_task
        except BaseException:
            commits_all_task.cancel()
            with contextlib.suppress(BaseException):
                await commits_all_task
            raise

        commits_all = (
            commits_default if isinstance(raw_commits_all, _PulseSameAsDefault) else raw_commits_all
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
                schema_version=PULSE_INDEX_SCHEMA_VERSION,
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
                coauthor_commit_indices=walk.coauthor_commit_indices,
                coauthor_author_indices=walk.coauthor_author_indices,
                authors=walk.authors,
                first_parent_oids=fp_oids,
                first_parent_timestamps=fp_ts,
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
        fp_oids, fp_ts, fp_complete = _build_first_parent_chain(head_oid, walk.parent_map)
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
                schema_version=PULSE_INDEX_SCHEMA_VERSION,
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
                coauthor_commit_indices=walk.coauthor_commit_indices,
                coauthor_author_indices=walk.coauthor_author_indices,
                authors=walk.authors,
                first_parent_oids=fp_oids,
                first_parent_timestamps=fp_ts,
                first_parent_complete=fp_complete,
                refs=refs,
                graph_clean=graph_clean,
            ),
            False,
        )

    async def _resolve_commits_all_concurrent(
        self,
        *,
        location: GitLocation,
        head_oid: str | None,
        state: str | None,
    ) -> int | None | _PulseSameAsDefault:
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
            return _COMMITS_ALL_SAME_AS_DEFAULT
        return await _rev_list_count(location, targets)

    async def _resolve_commits_all(
        self,
        *,
        location: GitLocation,
        head_oid: str | None,
        commits_default: int | None,
        state: str | None,
    ) -> int | None:
        raw = await self._resolve_commits_all_concurrent(
            location=location, head_oid=head_oid, state=state
        )
        return commits_default if isinstance(raw, _PulseSameAsDefault) else raw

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


class _PulseSameAsDefault:
    """Sentinel indicating ``scope=all`` targets equal ``{head_oid}`` so ``commits_all == commits_default``."""


_COMMITS_ALL_SAME_AS_DEFAULT: Final = _PulseSameAsDefault()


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
    "MAX_CONTRIBUTOR_DETAIL_IDS",
    "MAX_CONTRIBUTOR_QUERY_LEN",
    "PULSE_ACTIVE_BRANCHES_LIMIT",
    "PULSE_COMMIT_BAR_SUBJECT_MAX_CHARS",
    "PULSE_INDEX_SCHEMA_VERSION",
    "PULSE_SERVICE",
    "ContributorArea",
    "ContributorAxis",
    "ContributorSort",
    "ContributorWindow",
    "GitAuthorIdentityDisclosure",
    "GitContributorDetail",
    "GitContributorDetailResponse",
    "GitContributorRow",
    "GitContributorsResponse",
    "GitContributorsTotals",
    "GitPulseCommitsResponse",
    "GitPulseResponse",
    "InvalidContributorsCursorError",
    "PulseBranchSummary",
    "PulseCadence",
    "PulseCadenceBucket",
    "PulseCadenceUnit",
    "PulseChurn",
    "PulseChurnReason",
    "PulseChurnState",
    "PulseCommitBar",
    "PulseCommitBarsReason",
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
    "StaleContributorsCursorError",
    "build_unborn_contributors",
    "build_unborn_pulse",
    "build_unborn_pulse_commits",
    "cancel_pulse_location",
    "clear_pulse_cache",
    "contributor_id_for",
    "current_pulse_service",
    "format_contributors_cursor",
    "is_bot_author",
    "is_local_contributor_id",
    "lifespan_pulse_service",
    "parse_contributors_cursor",
    "project_contributors",
    "project_pulse",
    "short_ref_name",
]
