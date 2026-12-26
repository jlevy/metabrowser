"""Shared object-model primitives: header, sub-objects, timestamps, and PR state.

Every top-level entity in Metabrowser shares one canonical header, one type vocabulary
(lowercase hyphenated tokens such as ``pull-request``), fixed-width UTC-second
timestamps (``YYYY-MM-DDTHH:MM:SSZ``), and closed Pydantic v2 models
(``extra="forbid"``). Schema libraries (``softschema``, ``jsonschema``) are never
imported here.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any, Final, Literal, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

if TYPE_CHECKING:
    from metabrowser.builtin_plugins.github.pull_change_sums import ChangeSums
    from metabrowser.diff.format import Totals
    from metabrowser.git.wire import GitCommitStats

# Canonical lowercase hyphenated object type tokens (docs/project/specs/active/
# plan-2026-11-14-object-data-model-and-views.md, "Type Vocabulary").
CORE_OBJECT_TYPES: Final[tuple[str, ...]] = (
    "file",
    "folder",
    "commit",
    "ref",
    "contributor",
    "repository",
    "working-tree-changes",
    "update",
    "event",
)

GITHUB_OBJECT_TYPES: Final[tuple[str, ...]] = (
    "pull-request",
    "pull-stack",
    "issue",
    "release",
)

OBJECT_TYPES: Final[tuple[str, ...]] = (*CORE_OBJECT_TYPES, *GITHUB_OBJECT_TYPES)

# Closed host-owned rendering shapes.
VIEW_SHAPES: Final[tuple[str, ...]] = ("nav-row", "wide-row", "card", "page")

type ObjectType = Literal[
    "file",
    "folder",
    "commit",
    "ref",
    "contributor",
    "repository",
    "working-tree-changes",
    "update",
    "event",
    "pull-request",
    "pull-stack",
    "issue",
    "release",
]
type ViewShape = Literal["nav-row", "wide-row", "card", "page"]
type PullRequestState = Literal["open", "draft", "merged", "closed"]
type IssueState = Literal["open", "closed"]
type IssueStateReason = Literal["completed", "not_planned", "reopened", "duplicate"]
type IssueDisplayState = Literal["open", "completed", "not_planned"]
type ReviewDecision = Literal["approved", "changes_requested", "review_required"]
type AuthorAssociation = Literal[
    "owner",
    "member",
    "collaborator",
    "contributor",
    "first_timer",
    "first_time_contributor",
    "mannequin",
    "none",
]
type ReactionContent = Literal["+1", "-1", "laugh", "hooray", "confused", "heart", "rocket", "eyes"]

_TOKEN_PATTERN: Final = r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$"
_UTC_TIMESTAMP_PATTERN: Final = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
_COMMIT_SHA_PATTERN: Final = r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$"
# Matches GitHub logins (`pull_record.Login`) and verified local Git author hashes.
_CONTRIBUTOR_ID_PATTERN: Final = r"^(?:gh:[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}|git:[0-9a-f]{8,64})$"
_LABEL_COLOR_PATTERN: Final = r"^[0-9a-f]{6}$"
# GitHub GraphQL `IssueTypeColor` enum values normalized to lowercase tokens (e.g. "yellow").
_ISSUE_TYPE_COLOR_PATTERN: Final = r"^[a-z][a-z0-9_-]{0,31}$"
_UTC_FORMAT: Final = "%Y-%m-%dT%H:%M:%SZ"
_KNOWN_PR_STATES: Final[frozenset[str]] = frozenset(get_args(PullRequestState.__value__))
_KNOWN_ISSUE_STATES: Final[frozenset[str]] = frozenset(get_args(IssueState.__value__))
_KNOWN_ISSUE_STATE_REASONS: Final[frozenset[str]] = frozenset(get_args(IssueStateReason.__value__))


def parse_utc_timestamp(value: str) -> datetime:
    """Parse a strict fixed-width UTC-second timestamp into an aware UTC ``datetime``."""

    if len(value) != 20 or not value.endswith("Z") or value[10] != "T":
        raise ValueError(f"expected UTC timestamp YYYY-MM-DDTHH:MM:SSZ, got {value!r}")
    try:
        parsed = datetime.strptime(value, _UTC_FORMAT).replace(tzinfo=UTC)
    except ValueError as exc:
        raise ValueError(f"invalid UTC timestamp {value!r}") from exc
    if format_utc_timestamp(parsed) != value:
        raise ValueError(f"non-canonical UTC timestamp {value!r}")
    return parsed


def format_utc_timestamp(value: datetime | float | int) -> str:
    """Format an aware ``datetime`` or finite POSIX epoch seconds as ``YYYY-MM-DDTHH:MM:SSZ``.

    Naive datetimes, non-finite floats, and out-of-range timestamps are refused so
    timezone, NaN, or range bugs cannot silently emit bogus wire timestamps.
    """

    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("datetime must be timezone-aware")
        try:
            utc = value.astimezone(UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError(f"timestamp out of range: {value!r}") from exc
    elif isinstance(value, bool):
        raise TypeError("bool is not a valid timestamp")
    else:
        if isinstance(value, int):
            whole_seconds = value
        else:
            epoch = float(value)
            if not math.isfinite(epoch):
                raise ValueError(f"timestamp must be finite, got {value!r}")
            # Truncate sub-second fractions toward -inf so epoch seconds floor deterministically.
            whole_seconds = math.floor(epoch)
        try:
            utc = datetime.fromtimestamp(whole_seconds, tz=UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError(f"timestamp out of range: {value!r}") from exc
    return f"{utc.year:04d}-{utc.month:02d}-{utc.day:02d}T{utc.hour:02d}:{utc.minute:02d}:{utc.second:02d}Z"


def _validate_utc_timestamp(value: str) -> str:
    parse_utc_timestamp(value)
    return value


type ObjectTypeToken = Annotated[str, StringConstraints(pattern=_TOKEN_PATTERN, max_length=64)]
type UtcTimestamp = Annotated[
    str,
    StringConstraints(pattern=_UTC_TIMESTAMP_PATTERN),
    AfterValidator(_validate_utc_timestamp),
]
type CommitSha = Annotated[str, StringConstraints(pattern=_COMMIT_SHA_PATTERN)]
type ContributorId = Annotated[str, StringConstraints(pattern=_CONTRIBUTOR_ID_PATTERN)]
type LabelColor = Annotated[str, StringConstraints(pattern=_LABEL_COLOR_PATTERN)]
type IssueTypeColor = Annotated[str, StringConstraints(pattern=_ISSUE_TYPE_COLOR_PATTERN)]


def derive_pull_request_state(
    *,
    state: str,
    draft: bool = False,
    merged: bool = False,
    merged_at: str | None = None,
) -> PullRequestState:
    """Derive Metabrowser's single four-valued pull-request state.

    Precedence matches GitHub badges: ``merged`` before ``draft`` (for open PRs) before
    ``open`` and ``closed``. Accepts uppercase or lowercase wire strings (such as GraphQL
    ``OPEN``/``CLOSED``/``MERGED`` or REST ``open``/``closed``) and refuses unknown values.
    """

    normalized = state.lower()
    if normalized not in _KNOWN_PR_STATES:
        raise ValueError(f"unknown pull-request state: {state!r}")
    has_merged_at = bool(merged_at and merged_at.strip())
    if merged or has_merged_at or normalized == "merged":
        return "merged"
    if normalized == "draft":
        return "draft"
    if normalized == "open":
        return "draft" if draft else "open"
    return "closed"


def derive_issue_display_state(
    *,
    state: str,
    state_reason: str | None = None,
) -> IssueDisplayState:
    """Derive Metabrowser's three-valued visual issue state.

    Matches GitHub issue badges: ``open`` stays ``open``; closed issues with reason
    ``not_planned`` or ``duplicate`` render as ``not_planned``; all other closed issues
    (``completed``, ``reopened``, or omitted reason) render as ``completed``.
    """

    normalized = state.lower()
    if normalized not in _KNOWN_ISSUE_STATES:
        raise ValueError(f"unknown issue state: {state!r}")
    reason: str | None = None
    if state_reason is not None and state_reason.strip():
        reason = state_reason.strip().lower()
        if reason not in _KNOWN_ISSUE_STATE_REASONS:
            raise ValueError(f"unknown issue state reason: {state_reason!r}")
    if normalized == "open":
        return "open"
    if reason in ("not_planned", "duplicate"):
        return "not_planned"
    return "completed"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Reference(_Model):
    """Addressable pointer to one object (and optional enclosing parent object)."""

    type: ObjectTypeToken
    id: str
    parent: Reference | None = None


class CollectionRef(_Model):
    """Addressable pointer to one ordered collection, excluding pagination cursors."""

    name: ObjectTypeToken
    params: dict[str, str] = Field(default_factory=dict)
    parent: Reference | None = None

    @model_validator(mode="after")
    def _forbid_cursor_param(self) -> CollectionRef:
        if "after" in self.params:
            raise ValueError("CollectionRef.params must not include pagination cursor 'after'")
        return self


class Actor(_Model):
    """Responsible person or bot with optional Contributor Profile link."""

    name: str
    login: str | None = None
    avatar_url: str | None = None
    is_bot: bool = False
    contributor_id: ContributorId | None = None


class ChangeTotals(_Model):
    """Lossless change-size summary shared across commits, diffs, and pull requests.

    Nullable counts preserve unknown values (such as shallow-boundary commits or binary
    files whose line counts are undefined) instead of fabricating zeros. When present,
    ``statuses`` maps canonical file-status tokens (``added``, ``deleted``, ``modified``,
    ``renamed``, ``copied``, ``type_changed``, ``unmerged``) to non-negative file counts;
    :meth:`from_change_sums` normalizes GitHub's ``removed`` token to ``deleted``.
    """

    files: int | None = Field(default=None, ge=0)
    additions: int | None = Field(default=None, ge=0)
    deletions: int | None = Field(default=None, ge=0)
    exact: bool = True
    statuses: dict[str, int] | None = None
    short: bool = False

    @model_validator(mode="after")
    def _validate_statuses(self) -> ChangeTotals:
        if self.statuses is not None:
            for status, count in self.statuses.items():
                if not status or count < 0:
                    raise ValueError(f"invalid status count {status!r}: {count!r}")
        return self

    @classmethod
    def from_change_sums(cls, sums: ChangeSums) -> ChangeTotals:
        """Project a GitHub :class:`~metabrowser.builtin_plugins.github.pull_change_sums.ChangeSums`.

        GitHub's ``"removed"`` file status is normalized to ``"deleted"`` so
        :attr:`statuses` shares one vocabulary with :class:`~metabrowser.diff.format.ChangeKind`
        and :class:`~metabrowser.git.wire.GitFileChange`.
        """

        if sums.short:
            return cls(
                files=None,
                additions=None,
                deletions=None,
                exact=False,
                statuses=None,
                short=True,
            )
        statuses: dict[str, int] = {}
        for status, count in sums.statuses:
            normalized = "deleted" if status == "removed" else status
            statuses[normalized] = statuses.get(normalized, 0) + count
        return cls(
            files=sums.files,
            additions=sums.additions,
            deletions=sums.deletions,
            exact=sums.exact,
            statuses=statuses,
            short=False,
        )

    @classmethod
    def from_git_commit_stats(cls, stats: GitCommitStats) -> ChangeTotals:
        """Project a Git :class:`~metabrowser.git.wire.GitCommitStats`."""

        files = stats["files_changed"]
        additions = stats["additions"]
        deletions = stats["deletions"]
        if files is None:
            return cls(files=None, additions=None, deletions=None, exact=False)
        statuses: dict[str, int] = {}
        for status, count in (
            ("added", stats["files_added"]),
            ("modified", stats["files_modified"]),
            ("deleted", stats["files_deleted"]),
        ):
            if count is not None and count > 0:
                statuses[status] = count
        exact = additions is not None and deletions is not None
        return cls(
            files=files,
            additions=additions,
            deletions=deletions,
            exact=exact,
            statuses=statuses,
            short=False,
        )

    @classmethod
    def from_diff_totals(cls, totals: Totals) -> ChangeTotals:
        """Project a File Diff Format v1 :class:`~metabrowser.diff.format.Totals`."""

        return cls(
            files=totals.files,
            additions=totals.additions,
            deletions=totals.deletions,
            exact=totals.exact,
            statuses=None,
            short=False,
        )


class BranchSide(_Model):
    """One branch endpoint (base or head) of a pull request or comparison."""

    ref: str
    sha: CommitSha | None = None
    repository: str | None = None


class FolderTotals(_Model):
    """Directory rollup totals shared by folder summaries."""

    files: int = Field(ge=0)
    bytes: int = Field(ge=0)
    unignored_files: int = Field(ge=0)
    unignored_bytes: int = Field(ge=0)
    complete: bool

    @model_validator(mode="after")
    def _unignored_within_totals(self) -> FolderTotals:
        if self.unignored_files > self.files:
            raise ValueError("unignored_files cannot exceed files")
        if self.unignored_bytes > self.bytes:
            raise ValueError("unignored_bytes cannot exceed bytes")
        return self


class Label(_Model):
    """Normalized label object shared by list summaries and full records."""

    name: str = Field(min_length=1)
    color: LabelColor | None = None
    description: str | None = None


class MilestoneSummary(_Model):
    """Normalized milestone summary shared by repository metadata, lists, and detail rails."""

    number: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=256)
    state: Literal["open", "closed"]
    due_on: UtcTimestamp | None = None
    open_issues: int | None = Field(default=None, ge=0)
    closed_issues: int | None = Field(default=None, ge=0)


class IssueTypeSummary(_Model):
    """Normalized GitHub issue type summary (e.g. ``Bug``, ``Feature``, ``Task``)."""

    name: str = Field(min_length=1, max_length=128)
    color: IssueTypeColor | None = None
    description: str | None = Field(default=None, max_length=512)


class SubIssuesSummary(_Model):
    """Sub-issue completion counts carried on issue summaries and records."""

    total: int = Field(ge=0)
    completed: int = Field(ge=0)
    percent_completed: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _completed_within_total(self) -> SubIssuesSummary:
        if self.completed > self.total:
            raise ValueError("completed cannot exceed total")
        return self


class ReactionGroup(_Model):
    """Non-empty count for one of GitHub's eight standard reactions."""

    content: ReactionContent
    count: int = Field(ge=1)


class LinkedEntityRef(_Model):
    """Compact cross-reference to a pull request or issue (Development / Relationships)."""

    type: Literal["pull-request", "issue"]
    number: int = Field(ge=1)
    title: str
    state: str
    state_reason: IssueStateReason | None = None
    href: str = Field(min_length=1)
    repository: str | None = None

    @model_validator(mode="after")
    def _validate_state_by_type(self) -> LinkedEntityRef:
        if self.type == "pull-request":
            if self.state not in _KNOWN_PR_STATES:
                raise ValueError(f"unknown pull-request state: {self.state!r}")
            if self.state_reason is not None:
                raise ValueError("state_reason applies only to issues")
        elif self.state not in _KNOWN_ISSUE_STATES:
            raise ValueError(f"unknown issue state: {self.state!r}")
        return self


class ObjectHeader(_Model):
    """The six header fields every top-level object carries."""

    type: ObjectTypeToken
    id: str
    href: str = Field(min_length=1)
    title: str
    updated_at: UtcTimestamp | None = None
    actor: Actor | None = None

    def reference(self, *, parent: Reference | None = None) -> Reference:
        """Return the minimal :class:`Reference` addressing this object."""

        return Reference(type=self.type, id=self.id, parent=parent)


Reference.model_rebuild()
CollectionRef.model_rebuild()


def collection_envelope(
    *,
    rows: Sequence[Mapping[str, Any]],
    next_after: str | None,
    complete: bool,
    truncated: bool,
    generation: str | int,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a collection response following the shared five-key envelope convention."""

    if isinstance(generation, bool):
        raise TypeError("bool is not a valid collection generation")
    payload: dict[str, Any] = {
        "rows": list(rows),
        "next_after": next_after,
        "complete": complete,
        "truncated": truncated,
        "generation": generation,
    }
    if extra:
        overlap = set(payload) & set(extra)
        if overlap:
            names = ", ".join(sorted(overlap))
            raise ValueError(f"extra collection fields collide with envelope keys: {names}")
        payload.update(extra)
    return payload
