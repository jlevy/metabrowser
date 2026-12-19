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
from typing import TYPE_CHECKING, Annotated, Any, Final, Literal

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

_TOKEN_PATTERN: Final = r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$"
_UTC_TIMESTAMP_PATTERN: Final = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
_COMMIT_SHA_PATTERN: Final = r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$"
# Matches GitHub logins (`pull_record.Login`) and verified local Git author hashes.
_CONTRIBUTOR_ID_PATTERN: Final = r"^(?:gh:[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}|git:[0-9a-f]{8,64})$"
_LABEL_COLOR_PATTERN: Final = r"^[0-9a-f]{6}$"
_UTC_FORMAT: Final = "%Y-%m-%dT%H:%M:%SZ"


def parse_utc_timestamp(value: str) -> datetime:
    """Parse a strict fixed-width UTC-second timestamp into an aware UTC ``datetime``."""

    if len(value) != 20 or not value.endswith("Z") or value[10] != "T":
        raise ValueError(f"expected UTC timestamp YYYY-MM-DDTHH:MM:SSZ, got {value!r}")
    try:
        parsed = datetime.strptime(value, _UTC_FORMAT).replace(tzinfo=UTC)
    except ValueError as exc:
        raise ValueError(f"invalid UTC timestamp {value!r}") from exc
    if parsed.strftime(_UTC_FORMAT) != value:
        raise ValueError(f"non-canonical UTC timestamp {value!r}")
    return parsed


def format_utc_timestamp(value: datetime | float | int) -> str:
    """Format an aware ``datetime`` or finite POSIX epoch seconds as ``YYYY-MM-DDTHH:MM:SSZ``.

    Naive datetimes and non-finite floats are refused so timezone or NaN bugs cannot
    silently emit bogus wire timestamps.
    """

    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("datetime must be timezone-aware")
        utc = value.astimezone(UTC)
    elif isinstance(value, bool):
        raise TypeError("bool is not a valid timestamp")
    else:
        epoch = float(value)
        if not math.isfinite(epoch):
            raise ValueError(f"timestamp must be finite, got {value!r}")
        # Truncate sub-second fractions toward -inf so epoch seconds floor deterministically.
        utc = datetime.fromtimestamp(math.floor(epoch), tz=UTC)
    if utc.year < 1 or utc.year > 9999:
        raise ValueError(f"timestamp year out of range: {utc.year}")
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
    if merged or merged_at is not None or normalized == "merged":
        return "merged"
    if normalized == "draft":
        return "draft"
    if normalized == "open":
        return "draft" if draft else "open"
    if normalized == "closed":
        return "closed"
    raise ValueError(f"unknown pull-request state: {state!r}")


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
    files whose line counts are undefined) instead of fabricating zeros.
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
        """Project a GitHub :class:`~metabrowser.builtin_plugins.github.pull_change_sums.ChangeSums`."""

        if sums.short:
            return cls(
                files=None,
                additions=None,
                deletions=None,
                exact=False,
                statuses=None,
                short=True,
            )
        return cls(
            files=sums.files,
            additions=sums.additions,
            deletions=sums.deletions,
            exact=sums.exact,
            statuses=dict(sums.statuses) if sums.statuses else {},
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
