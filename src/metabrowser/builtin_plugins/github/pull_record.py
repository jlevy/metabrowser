"""The pull-request record: one validated JSON blob per pull request, and its bounds.

A record holds what ``gh api`` said about one pull request, as the reader it names saw
it at ``fetched_at``: the pull request, its issue comments, reviews, and review comments,
plus the comparison endpoints Git computed from it. Whether it conflicts and how its
checks stand are its operational status, which changes without anyone touching the pull
request and is kept apart from the record (:mod:`.pull_status`), so a check that
finishes gives the record no new revision.
It lives in the source's Model 3 :class:`~metabrowser.cache.provider_blobs.ProviderBlobStore`
(``blobs/<h[:2]>/<h>.json`` in the provider store, indexed by ``blob_meta`` in its
``catalog.sqlite3``), staged lock-free and committed via SQLite WAL ``BEGIN IMMEDIATE``
with zero source-alias lock contention. Pydantic validates it on write and parses it
on read; a record whose ``schema_version`` is not :data:`PULL_RECORD_SCHEMA` is
refetched, never migrated.

Every list and every free-text field is bounded, and a bound that cut something says so
in ``truncated`` or in the item's own ``*_truncated`` flag. The bounds are measured
below, on public pull requests read with ``gh api`` on 2026-09-23.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Final, Literal, get_args
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from metabrowser import event_log
from metabrowser.builtin_plugins.github import provider_seed
from metabrowser.builtin_plugins.github.avatars import AvatarUrl, avatar_of
from metabrowser.builtin_plugins.github.refresh_metrics import GitHubAnswers, RefreshTiming
from metabrowser.cache.paths import (
    source_pulls_birth,
    source_pulls_blobs,
    source_pulls_catalog,
    source_pulls_directory,
    source_record,
)
from metabrowser.cache.provider_blobs import (
    BlobMeta,
    BlobStamp,
    BlobTxResult,
    StagedBlob,
    blob_relative_path,
    select_blob_meta,
    stat_blob_mtime_ns,
    upsert_blob_meta,
)
from metabrowser.home import (
    SharedEntryPolicy,
    ensure_private_directory,
)
from metabrowser.objects.common import (
    AuthorAssociation,
    MilestoneSummary,
    ReactionContent,
    ReactionGroup,
)

log = logging.getLogger(__name__)

# 2 added the pull request's commit count and who merged it; 3 took out ``mergeable``,
# the check runs, and the combined status, which are the operational status's
# (:mod:`.pull_status`).
PULL_RECORD_SCHEMA: Final = 3
# 1 added each actor's avatar; 2 each label's color and description (:class:`PullLabel`);
# 3 added assignees, requested reviewers/teams, milestone, lock state, author
# associations, bot markers, comment reactions, comment permalinks, and participants from
# the existing REST reads (PR-body reactions come from GraphQL ``reactionGroups`` in
# ``PullCore`` and ``MetabrowserPullTimeline``). A record of an earlier projection is
# still shown, but the catalog never vouches for it
# (:func:`.pull_freshness.record_freshness`), so once its window has passed it is stale,
# and the next page that shows it refreshes it, closed or open, asking GitHub for every
# part again, without the ETags that would let a 304 keep what it lacks.
PULL_RECORD_PROJECTION: Final = 3

# Measured on ten public pull requests (octocat/Hello-World#1, cli/cli#14462,
# kubernetes/kubernetes#18085 and #102884, rust-lang/rust#69864, #137944, and #162519,
# microsoft/vscode#52707, python/cpython#118450, pytorch/pytorch#196374):
#
# - issue comments: Hello-World#1 has 2,498 and kubernetes#18085 908; the rest 262 or
#   fewer. 1,000 (ten pages) keeps every real discussion and cuts the spam magnet.
# - reviews: Hello-World#1 has 1,437 and kubernetes#102884 408; 500 (five pages).
# - review comments: kubernetes#102884 has 593, cpython#118450 275; 1,000 (ten pages).
MAX_ISSUE_COMMENTS: Final = 1000
MAX_REVIEWS: Final = 500
MAX_REVIEW_COMMENTS: Final = 1000
MAX_LABELS: Final = 100
# A commit count past this is not a real pull request's: GitHub lists at most 250 of a
# pull request's commits but counts them all, and no cap on that count is documented.
# A larger or negative count from the API is left out rather than refused.
MAX_PULL_COMMITS: Final = 1_000_000
API_PAGE_SIZE: Final = 100

# Text, in UTF-8 bytes. The largest body measured was a 60,830-byte bot comment
# (rust#69864) and the largest description 13,082 bytes (kubernetes#102884); GitHub
# itself refuses bodies over 65,536 characters, so 64 KiB cuts nothing a person wrote.
# Diff hunks reach 61,562 bytes (kubernetes#102884, 95th percentile 12,475); a review
# comment's line is at the hunk's end, so 16 KiB of its tail is kept.
MAX_BODY_BYTES: Final = 64 * 1024
MAX_DIFF_HUNK_BYTES: Final = 16 * 1024
MAX_TITLE_BYTES: Final = 1024
# All bodies and hunks of one record together, as written: JSON escaping counts, so a
# body of control characters costs six bytes a character. The most measured was about
# 2.0 MB (kubernetes#102884: 1.72 MB of hunks before the hunk cap, 0.23 MB of bodies);
# 4 MiB leaves about twice that. Past it, later text is cut, in record order.
MAX_TEXT_BYTES: Final = 4 * 1024 * 1024
# The read bound. The text budget shrinks when the other fields leave less than it of
# this, so every record written can be read back.
MAX_PULL_RECORD_BYTES: Final = 16 * 1024 * 1024
# A cut flag written as ``false`` is one byte longer than ``true``, and a record carries
# about 3,500 of them.
_FLAG_SLACK_BYTES: Final = 16 * 1024

_GITHUB_URL_HOSTS: Final = frozenset({"github.com", "www.github.com"})
_GITHUB_REPO_RE: Final = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")


def github_https_url(value: object) -> str | None:
    """Validate an ``https://github.com/...`` entity URL, rejecting unsafe or foreign URLs."""

    if not isinstance(value, str) or not value.startswith("https://") or len(value) > 4096:
        return None
    if any(ord(ch) < 33 or ord(ch) == 127 or ch == "\\" for ch in value):
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.hostname not in _GITHUB_URL_HOSTS
    ):
        return None
    return value


def valid_github_repo(value: object) -> str | None:
    """Return *value* when it is a valid GitHub ``owner/repo`` slug excluding ``.`` / ``..``."""

    if not isinstance(value, str) or _GITHUB_REPO_RE.fullmatch(value) is None:
        return None
    _, _, repo = value.partition("/")
    if repo in {".", ".."}:
        return None
    return value


def _require_github_https_url(value: str) -> str:
    validated = github_https_url(value)
    if validated is None:
        raise ValueError("expected a valid https://github.com/ URL")
    return validated


type Sha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")]
type Timestamp = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")]
type Login = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}$")]
type Short = Annotated[str, StringConstraints(max_length=1024)]
type Url = Annotated[str, StringConstraints(pattern=r"^https://", max_length=4096)]
type GitHubUrl = Annotated[str, AfterValidator(_require_github_https_url)]
type Reader = Annotated[str, StringConstraints(pattern=r"^gh:[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")]
type UnavailablePart = Literal["comparison"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# GitHub's color for a label: six hex digits and no ``#``, which the API gives in either
# case. Of the 2,846 labels of cli/cli, kubernetes/kubernetes, rust-lang/rust,
# microsoft/vscode, python/cpython, and pytorch/pytorch (``gh api repos/<r>/labels``,
# 2026-11-15), every color was six hex digits and 556 were upper case; a record keeps it
# lower case.
type LabelColor = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{6}$")]
_LABEL_COLOR: Final = re.compile(r"[0-9A-Fa-f]{6}")


def label_color(value: object) -> str | None:
    """GitHub's color for a label, lower case, or ``None`` for anything but six hex digits.

    A label without one is drawn neutral, never guessed at.
    """

    return value.lower() if isinstance(value, str) and _LABEL_COLOR.fullmatch(value) else None


def label_description(value: object) -> str | None:
    """A label's description, or ``None`` for none: GitHub answers ``null`` or ``""``."""

    return value if isinstance(value, str) and value.strip() else None


def bare_labels(value: object) -> object:
    """Labels an earlier projection wrote as bare names, each read as one without a color.

    A record of projection 1 or earlier, and a core (:mod:`.pull_core_cache`), which has no
    projection, written by Metabrowser 0.12.0 or a build since, hold a label as its name.
    Each reads as a label whose color and description are ``None``, so it is drawn neutral
    until a refresh rewrites it. Anything else is left for the model to validate.
    """

    if not isinstance(value, list | tuple):
        return value
    items: list[object] = list(value)  # pyright: ignore[reportUnknownArgumentType]
    return [
        {"name": item, "color": None, "description": None} if isinstance(item, str) else item
        for item in items
    ]


class PullLabel(_Model):
    """A label on the pull request: its name, GitHub's color for it, and its description.

    ``color`` is ``None`` when GitHub gave no six hex digits, and the chip is drawn
    neutral; ``description`` is ``None`` when the label has none, and the chip has no
    tooltip.
    """

    name: Short
    color: LabelColor | None
    description: Short | None


class PullSide(_Model):
    """One end of a pull request: the branch name, its commit, and its repository.

    ``repository`` is ``owner/name``, or ``None`` when a fork was deleted.
    """

    ref: Short
    sha: Sha
    repository: Short | None


class ActorSummary(_Model):
    """A compact GitHub actor carried on pull-request and issue records."""

    login: Login
    avatar_url: AvatarUrl = None
    is_bot: bool = False


class TeamSummary(_Model):
    """A GitHub review team requested on a pull request."""

    name: Short
    slug: Short


_REACTION_ORDER: Final[tuple[ReactionContent, ...]] = (
    "+1",
    "-1",
    "laugh",
    "hooray",
    "confused",
    "heart",
    "rocket",
    "eyes",
)
_GRAPHQL_REACTION_MAP: Final[dict[str, ReactionContent]] = {
    "THUMBS_UP": "+1",
    "THUMBS_DOWN": "-1",
    "LAUGH": "laugh",
    "HOORAY": "hooray",
    "CONFUSED": "confused",
    "HEART": "heart",
    "ROCKET": "rocket",
    "EYES": "eyes",
}
_VALID_ASSOCIATIONS: Final[dict[str, AuthorAssociation]] = {
    "OWNER": "owner",
    "MEMBER": "member",
    "COLLABORATOR": "collaborator",
    "CONTRIBUTOR": "contributor",
    "FIRST_TIMER": "first_timer",
    "FIRST_TIME_CONTRIBUTOR": "first_time_contributor",
    "MANNEQUIN": "mannequin",
    "NONE": "none",
}
MAX_ACTORS: Final = 50


def normalize_association(value: object) -> AuthorAssociation:
    """Normalize a GitHub ``author_association`` / ``authorAssociation`` token."""

    if isinstance(value, str):
        hit = _VALID_ASSOCIATIONS.get(value.strip().upper())
        if hit is not None:
            return hit
    return "none"


def normalize_reactions(value: object) -> tuple[ReactionGroup, ...]:
    """Normalize REST ``reactions`` dict or GraphQL ``reactionGroups`` list into ordered groups."""

    counts: dict[ReactionContent, int] = {}
    if isinstance(value, dict):
        for content in _REACTION_ORDER:
            raw = value.get(content)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                counts[content] = raw
    elif isinstance(value, list):
        for item in value:  # pyright: ignore[reportUnknownVariableType]
            if not isinstance(item, dict):
                continue
            token = item.get("content")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            mapped = _GRAPHQL_REACTION_MAP.get(token.upper()) if isinstance(token, str) else None
            if mapped is None and isinstance(token, str) and token in _REACTION_ORDER:
                mapped = token  # type: ignore[assignment]
            if mapped is None:
                continue
            reactors = item.get("reactors")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if not isinstance(reactors, dict):
                reactors = item.get("users")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            total = (
                reactors.get("totalCount")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                if isinstance(reactors, dict)
                else item.get("count")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            )
            if isinstance(total, int) and not isinstance(total, bool) and total > 0:
                counts[mapped] = total
    return tuple(
        ReactionGroup(content=content, count=counts[content])
        for content in _REACTION_ORDER
        if content in counts
    )


def actor_is_bot(raw: object) -> bool:
    """Whether a REST or GraphQL user object represents a bot account."""

    if not isinstance(raw, dict):
        return False
    user_type = raw.get("type")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    typename = raw.get("__typename")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    login = raw.get("login")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if isinstance(user_type, str) and user_type.casefold() == "bot":
        return True
    if isinstance(typename, str) and typename == "Bot":
        return True
    return isinstance(login, str) and login.endswith("[bot]")


def normalize_actor_summary(raw: object) -> ActorSummary | None:
    """Extract a validated :class:`ActorSummary` from a REST or GraphQL user object."""

    if not isinstance(raw, dict):
        return None
    login = raw.get("login")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(login, str) or not login:
        return None
    try:
        return ActorSummary(
            login=login,
            avatar_url=avatar_of(raw),
            is_bot=actor_is_bot(raw),
        )
    except ValidationError:
        return None


def normalize_actor_list(raw: object, *, limit: int = MAX_ACTORS) -> tuple[ActorSummary, ...]:
    """Normalize a REST list or GraphQL ``{nodes: [...]}`` actor collection, deduplicated."""

    nodes: object = raw.get("nodes") if isinstance(raw, dict) else raw  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(nodes, list):
        return ()
    out: list[ActorSummary] = []
    seen: set[str] = set()
    for item in nodes:  # pyright: ignore[reportUnknownVariableType]
        actor = normalize_actor_summary(item)
        if actor is None:
            continue
        key = actor.login.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(actor)
        if len(out) >= limit:
            break
    return tuple(out)


def normalize_team_list(raw: object, *, limit: int = MAX_ACTORS) -> tuple[TeamSummary, ...]:
    """Normalize REST ``requested_teams`` into bounded :class:`TeamSummary` items."""

    if not isinstance(raw, list):
        return ()
    out: list[TeamSummary] = []
    seen: set[str] = set()
    for item in raw:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(item, dict):
            continue
        name = item.get("name")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        slug = item.get("slug")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if not isinstance(slug, str) or not slug.strip():
            continue
        clean_slug = cut_text(slug.strip(), 1024)[0]
        clean_name = (
            cut_text(name.strip(), 1024)[0]
            if isinstance(name, str) and name.strip()
            else clean_slug
        )
        key = clean_slug.casefold()
        if key in seen:
            continue
        seen.add(key)
        try:
            out.append(TeamSummary(name=clean_name, slug=clean_slug))
        except ValidationError:
            continue
        if len(out) >= limit:
            break
    return tuple(out)


def normalize_milestone(raw: object) -> MilestoneSummary | None:
    """Normalize a REST or GraphQL milestone object into :class:`MilestoneSummary`."""

    if not isinstance(raw, dict):
        return None
    number = raw.get("number")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    title = raw.get("title")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    state = raw.get("state")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if (
        type(number) is not int
        or number < 1
        or not isinstance(title, str)
        or not title.strip()
        or not isinstance(state, str)
    ):
        return None
    norm_state = state.strip().lower()
    if norm_state not in ("open", "closed"):
        return None
    due_raw = raw.get("due_on") if "due_on" in raw else raw.get("dueOn")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    due_on: str | None = due_raw if isinstance(due_raw, str) and due_raw.endswith("Z") else None
    open_issues = raw.get("open_issues")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    closed_issues = raw.get("closed_issues")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    try:
        return MilestoneSummary(
            number=number,
            title=cut_text(title.strip(), 256)[0],
            state="open" if norm_state == "open" else "closed",
            due_on=due_on,
            open_issues=open_issues if type(open_issues) is int and open_issues >= 0 else None,
            closed_issues=closed_issues
            if type(closed_issues) is int and closed_issues >= 0
            else None,
        )
    except ValidationError:
        return None


def collect_participants(
    actors: tuple[ActorSummary | None, ...], *, limit: int = MAX_ACTORS
) -> tuple[ActorSummary, ...]:
    """Deduplicate participant actors preserving first-seen order and best avatar."""

    ordered: list[ActorSummary] = []
    index_by_key: dict[str, int] = {}
    for actor in actors:
        if actor is None:
            continue
        key = actor.login.casefold()
        existing_idx = index_by_key.get(key)
        if existing_idx is not None:
            if ordered[existing_idx].avatar_url is None and actor.avatar_url is not None:
                ordered[existing_idx] = actor
            continue
        if len(ordered) >= limit:
            break
        index_by_key[key] = len(ordered)
        ordered.append(actor)
    return tuple(ordered)


class PullRequest(_Model):
    """The pull request itself: its core, which changes when a person changes it.

    ``commits`` is how many commits GitHub counts in it and ``merged_by`` who merged it,
    which the page's header names as github.com's does; either is ``None`` when the
    API's answer lacks it. Whether it conflicts is its operational status's
    (:class:`~.pull_status.PullStatus`), never the core's.
    """

    number: int = Field(ge=1)
    title: str
    body: str
    body_truncated: bool
    state: Literal["open", "closed"]
    draft: bool
    merged: bool
    merged_by: Login | None
    merged_by_avatar_url: AvatarUrl = None
    commits: Annotated[int, Field(ge=0, le=MAX_PULL_COMMITS)] | None
    merge_commit_sha: Sha | None
    labels: Annotated[tuple[PullLabel, ...], BeforeValidator(bare_labels)] = Field(
        max_length=MAX_LABELS
    )
    author: Login | None
    author_avatar_url: AvatarUrl = None
    author_association: AuthorAssociation = "none"
    author_is_bot: bool = False
    assignees: tuple[ActorSummary, ...] = ()
    requested_reviewers: tuple[ActorSummary, ...] = ()
    requested_teams: tuple[TeamSummary, ...] = ()
    milestone: MilestoneSummary | None = None
    locked: bool = False
    active_lock_reason: Short | None = None
    reactions: tuple[ReactionGroup, ...] = ()
    participants: tuple[ActorSummary, ...] = ()
    created_at: Timestamp
    updated_at: Timestamp
    merged_at: Timestamp | None
    closed_at: Timestamp | None
    base: PullSide
    head: PullSide
    html_url: Url


class IssueComment(_Model):
    """A comment in the pull request's conversation."""

    id: int
    author: Login | None
    author_avatar_url: AvatarUrl = None
    author_association: AuthorAssociation = "none"
    author_is_bot: bool = False
    body: str
    body_truncated: bool
    reactions: tuple[ReactionGroup, ...] = ()
    html_url: GitHubUrl | None = None
    created_at: Timestamp
    updated_at: Timestamp


class Review(_Model):
    """A review. ``submitted_at`` is ``None`` for one still pending."""

    id: int
    state: Short
    author: Login | None
    author_avatar_url: AvatarUrl = None
    author_association: AuthorAssociation = "none"
    author_is_bot: bool = False
    body: str
    body_truncated: bool
    html_url: GitHubUrl | None = None
    submitted_at: Timestamp | None
    commit_id: Sha | None


class ReviewComment(_Model):
    """A review comment. ``line`` is ``None`` when the comment is outdated."""

    id: int
    review_id: int | None
    in_reply_to: int | None
    path: Annotated[str, StringConstraints(max_length=4096)]
    line: int | None
    original_line: int | None
    start_line: int | None
    original_start_line: int | None
    side: Literal["LEFT", "RIGHT"] | None
    commit_id: Sha
    original_commit_id: Sha
    diff_hunk: str
    diff_hunk_truncated: bool
    author: Login | None
    author_avatar_url: AvatarUrl = None
    author_association: AuthorAssociation = "none"
    author_is_bot: bool = False
    body: str
    body_truncated: bool
    reactions: tuple[ReactionGroup, ...] = ()
    html_url: GitHubUrl | None = None
    created_at: Timestamp
    updated_at: Timestamp


class Comparison(_Model):
    """The pinned endpoints of the pull request's Files changed.

    ``base`` is the merge base of ``base_commit`` and ``head``; ``base_commit`` is the
    mirror's base branch for an open pull request and the API's ``base.sha`` otherwise.
    """

    base: Sha
    head: Sha
    base_commit: Sha
    base_from: Literal["base_branch", "base_sha"]


class Truncation(_Model):
    """Which lists are incomplete, and whether the text budget cut anything.

    A list is incomplete when it reached its cap or its page cap, or when GitHub sent an
    item too large to read or one Metabrowser could not read, which is left out.
    """

    issue_comments: bool
    reviews: bool
    review_comments: bool
    text: bool


class PullRecord(_Model):
    """Everything cached about one pull request."""

    schema_version: int
    projection_version: int = Field(default=0, ge=0, le=PULL_RECORD_PROJECTION)
    source: Url
    number: int = Field(ge=1)
    fetched_at: Timestamp
    reader: Reader
    etags: dict[
        Annotated[str, StringConstraints(max_length=512)],
        Annotated[str, StringConstraints(max_length=300)],
    ] = Field(max_length=64)
    pull: PullRequest
    issue_comments: tuple[IssueComment, ...] = Field(max_length=MAX_ISSUE_COMMENTS)
    reviews: tuple[Review, ...] = Field(max_length=MAX_REVIEWS)
    review_comments: tuple[ReviewComment, ...] = Field(max_length=MAX_REVIEW_COMMENTS)
    comparison: Comparison | None
    truncated: Truncation
    unavailable: dict[UnavailablePart, Short]
    """Parts that could not be read, each with the typed state that said why.

    ``comparison`` when the base could not be fetched
    (``not_found_or_private``, ``network_error``, ``fetch_failed``), shares no history
    with the head (``no_merge_base``, Git's own answer and nothing else), cannot be known
    because the store's history is shallow (``base_uncertain``), or needs a commit the
    store cannot read, an ancestor the checkout it borrows from has collected
    (``commits_unavailable``). A history check that exceeds its deadline or output bound
    records ``comparison_timeout`` or ``comparison_too_large``. The rest of the record stands.
    """


type RecordAbsence = Literal["not_cached", "schema_mismatch", "unreadable"]


class PullObservationSuperseded(Exception):
    """A different process published the record first."""

    def __init__(self, current: PullRecord) -> None:
        super().__init__("a newer pull-request observation is already cached")
        self.current = current


class RecordTooLargeError(Exception):
    """A record would be larger than :data:`MAX_PULL_RECORD_BYTES`; nothing was written."""


def cut_text(text: str, limit: int, *, keep: Literal["head", "tail"] = "head") -> tuple[str, bool]:
    """*text* cut to at most *limit* UTF-8 bytes on a character boundary; whether it was.

    ``tail`` keeps the end and starts it at a line boundary, for a diff hunk whose
    commented line is last.
    """

    data = text.encode("utf-8")
    if len(data) <= limit:
        return text, False
    if keep == "head":
        return data[:limit].decode("utf-8", errors="ignore"), True
    tail = data[len(data) - limit :].decode("utf-8", errors="ignore")
    newline = tail.find("\n")
    return (tail[newline + 1 :] if newline >= 0 else tail), True


_JSON_SHORT_ESCAPES: Final = frozenset('"\\\b\f\n\r\t')


def _escaped_char_size(char: str) -> int:
    if char in _JSON_SHORT_ESCAPES:
        return 2
    if ord(char) < 0x20:
        return 6
    return len(char.encode("utf-8", errors="surrogatepass"))


def escaped_size(text: str) -> int:
    """The bytes *text* takes inside a JSON string of the written record.

    Control characters escape to six bytes and quotes and backslashes to two, so a
    budget on raw bytes could be exceeded several times over.
    """

    return len(json.dumps(text, ensure_ascii=False).encode("utf-8", errors="surrogatepass")) - 2


def cut_escaped(
    text: str, limit: int, *, keep: Literal["head", "tail"] = "head"
) -> tuple[str, bool]:
    """*text* cut so its :func:`escaped_size` is at most *limit*; whether it was.

    ``tail`` keeps the end and starts it at a line boundary, as :func:`cut_text` does.
    """

    if escaped_size(text) <= limit:
        return text, False
    chars = reversed(text) if keep == "tail" else iter(text)
    kept: list[str] = []
    used = 0
    for char in chars:
        size = _escaped_char_size(char)
        if used + size > limit:
            break
        kept.append(char)
        used += size
    if keep == "head":
        return "".join(kept), True
    tail = "".join(reversed(kept))
    newline = tail.find("\n")
    return (tail[newline + 1 :] if newline >= 0 else tail), True


def apply_text_budget(record: PullRecord, budget: int = MAX_TEXT_BYTES) -> PullRecord:
    """Cut bodies and hunks, in record order, once they pass *budget* written bytes."""

    remaining = budget
    cut_any = False

    def take(
        text: str, truncated: bool, *, keep: Literal["head", "tail"] = "head"
    ) -> tuple[str, bool]:
        nonlocal remaining, cut_any
        kept, cut = cut_escaped(text, max(remaining, 0), keep=keep)
        remaining -= escaped_size(kept)
        cut_any = cut_any or cut
        return kept, truncated or cut

    body, body_cut = take(record.pull.body, record.pull.body_truncated)
    pull = record.pull.model_copy(update={"body": body, "body_truncated": body_cut})
    comments: list[IssueComment] = []
    for comment in record.issue_comments:
        text, cut = take(comment.body, comment.body_truncated)
        comments.append(comment.model_copy(update={"body": text, "body_truncated": cut}))
    reviews: list[Review] = []
    for review in record.reviews:
        text, cut = take(review.body, review.body_truncated)
        reviews.append(review.model_copy(update={"body": text, "body_truncated": cut}))
    review_comments: list[ReviewComment] = []
    for comment in record.review_comments:
        text, cut = take(comment.body, comment.body_truncated)
        hunk, hunk_cut = take(comment.diff_hunk, comment.diff_hunk_truncated, keep="tail")
        review_comments.append(
            comment.model_copy(
                update={
                    "body": text,
                    "body_truncated": cut,
                    "diff_hunk": hunk,
                    "diff_hunk_truncated": hunk_cut,
                }
            )
        )
    truncated = record.truncated.model_copy(update={"text": record.truncated.text or cut_any})
    return record.model_copy(
        update={
            "pull": pull,
            "issue_comments": tuple(comments),
            "reviews": tuple(reviews),
            "review_comments": tuple(review_comments),
            "truncated": truncated,
        }
    )


def fit_record(record: PullRecord) -> PullRecord:
    """*record* with its text budgeted so the written record fits the read bound.

    The budget is :data:`MAX_TEXT_BYTES`, or what the record's other fields leave of
    :data:`MAX_PULL_RECORD_BYTES` when that is less.
    """

    fixed = len(apply_text_budget(record, 0).model_dump_json().encode("utf-8"))
    budget = min(MAX_TEXT_BYTES, MAX_PULL_RECORD_BYTES - fixed - _FLAG_SLACK_BYTES)
    if budget < 0:
        raise RecordTooLargeError(
            f"the pull-request record would be {fixed:,} bytes without any text, more than "
            f"{MAX_PULL_RECORD_BYTES:,}"
        )
    return apply_text_budget(record, budget)


def serialize_pull_record(record: PullRecord) -> bytes:
    """Validate *record* again and serialize it, refusing one past the read bound."""

    data = PullRecord.model_validate(record.model_dump()).model_dump_json().encode("utf-8")
    if len(data) > MAX_PULL_RECORD_BYTES:
        raise RecordTooLargeError(
            f"the pull-request record would be {len(data):,} bytes, more than "
            f"{MAX_PULL_RECORD_BYTES:,}"
        )
    return data


def ensure_pulls_directory(home: Path, slug: str) -> None:
    """Create or verify this build's provider store, inside a published source only.

    A source directory is published whole, with its ``source.yml``, by a mirror's
    acquisition or a checkout's first write (:mod:`.checkout`). So a write under a slug no
    source holds raises ``FileNotFoundError`` and creates nothing: not the home, and not a
    directory the cache would report as a damaged source. Blocking.
    """

    _require_published_source(home, slug)
    ensure_private_directory(home, source_pulls_directory(slug))


def _require_published_source(home: Path, slug: str) -> None:
    try:
        status = os.lstat(home / source_record(slug, "source.yml"))
    except FileNotFoundError:
        raise FileNotFoundError("no source is published under this slug") from None
    if not stat.S_ISREG(status.st_mode):
        raise FileNotFoundError("no source is published under this slug")


def _clear_process_caches(home: Path, slug: str) -> None:
    """Drop in-process unwritten refresh stamps and route memos for ``(home, slug)``."""
    import sys

    prefix = (str(home), slug)
    for module_name, hook in (
        ("metabrowser.builtin_plugins.github.pull_catalog", "_clear_warm_overlay_for_source"),
        ("metabrowser.builtin_plugins.github.issue_catalog", "_clear_warm_overlay_for_source"),
        ("metabrowser.builtin_plugins.github.catalog_query", "_clear_caches_for_source"),
        ("metabrowser.builtin_plugins.github.pull_list", "_clear_unwritten_for_source"),
        ("metabrowser.builtin_plugins.github.pull_commits", "_clear_unwritten_for_source"),
        ("metabrowser.builtin_plugins.github.issue_list", "_clear_unwritten_for_source"),
        ("metabrowser.builtin_plugins.github.pull_status_store", "_clear_unwritten_for_source"),
        ("metabrowser.builtin_plugins.github.pull_stacks", "_clear_unwritten_for_source"),
        ("metabrowser.builtin_plugins.github.pull_labels", "_clear_caches_for_source"),
        ("metabrowser.builtin_plugins.github.repo_metadata", "_clear_caches_for_source"),
        ("metabrowser.builtin_plugins.github.contributors", "_clear_caches_for_source"),
        ("metabrowser.builtin_plugins.github.activity", "_clear_caches_for_source"),
        ("metabrowser.builtin_plugins.github.releases", "_clear_caches_for_source"),
        ("metabrowser.builtin_plugins.github.pull_route", "_clear_parsed_for_source"),
        ("metabrowser.builtin_plugins.github.issue_route", "_clear_parsed_for_source"),
        ("metabrowser.builtin_plugins.github.pull_files_route", "_clear_parsed_for_source"),
        ("metabrowser.builtin_plugins.github.pull_files_summary", "_clear_kept_for_source"),
        ("metabrowser.builtin_plugins.github.pull_snapshot", "_clear_admitted_for_source"),
        ("metabrowser.builtin_plugins.github.pull_stack", "_clear_snapshots_for_source"),
        ("metabrowser.builtin_plugins.github.pull_stack_retained", "_clear_last_for_source"),
        ("metabrowser.builtin_plugins.github.pull_timeline", "clear_states"),
    ):
        module = sys.modules.get(module_name)
        if module is not None:
            fn = getattr(module, hook, None)
            if callable(fn):
                fn(*prefix)


def _remove_entries(directory: int, wanted: Callable[[str], bool]) -> int:
    """Remove the entries of the open *directory* whose names are *wanted*; how many."""
    with os.scandir(directory) as listed:
        entries = [
            (entry.name, entry.is_dir(follow_symlinks=False))
            for entry in listed
            if wanted(entry.name)
        ]
    for name, is_directory in entries:
        if is_directory:
            shutil.rmtree(name, dir_fd=directory)
        else:
            os.unlink(name, dir_fd=directory)
    return len(entries)


def clear_pulls(home: Path, slug: str) -> int:
    """Remove every entry of this build's provider store of the source; how many. Blocking.

    That directory (:func:`~metabrowser.cache.paths.source_pulls_directory`) is this
    build's whole cache of the repository: ``catalog.sqlite3`` (with its WAL sidecars,
    statuses, operational tables, and ``blob_meta``) and ``blobs/`` (records,
    changed-file lists, checks, cores, timelines, stacks, and labels), each fetched again
    when it is next wanted. What another version of Metabrowser keeps for the repository
    is in another directory and stays, as do the source's own records and its Git store,
    which are the cache's. A slug no source holds has nothing to clear, and nothing is
    created for it.

    What stays in the store is the record that it was cleared
    (:func:`~.provider_seed.record_reset`), written before anything is removed. A store
    with that record is born, so what an earlier version kept is never carried into it:
    the repository stays empty until this build fetches. For that reason a store that
    does not exist yet is created to hold the record wherever an earlier version keeps a
    catalog for the source; with none, there is nothing to clear or to keep out, and
    nothing is created. The record is not counted.

    It runs under the source's maintenance :class:`DirLock`, closing pooled SQLite
    connections first so no handle pins files. A writer takes no such lock, so this
    process or another can open the catalog again before it is removed, and make a log
    beside it. So the catalog goes first and what else is there is listed after it: with
    the catalog's name gone SQLite makes no log, and the listing has the last one. A log
    left behind would be saved data still on the disk, and SQLite would apply it to the
    next catalog. The other way round is worse: a clear can stop halfway, as when a
    payload is written into a folder it is removing, and a catalog that then stays
    without its log is damaged by whoever has it open. Entries are removed through the
    directory's descriptor, so a link is removed, never followed.

    Every wait it makes ends by one time, ``DIR_LOCK_TIMEOUT_S`` after it began: for this
    process's own uses of the store's databases to end, before the lock and under it
    (:class:`~metabrowser.cache.local_sqlite.PoolCloseTimeoutError`), and for the lock
    (:class:`~metabrowser.cache.local_sqlite.DirLockTimeoutError`). Each wait for those
    uses is no longer than ``SLOT_WAIT_S`` as well: a use that has not ended by then is
    stuck, and every other use of the store waits for the clear meanwhile. A clear that
    could not wait them out removed nothing.
    """

    try:
        _require_published_source(home, slug)
    except FileNotFoundError:
        return 0
    relative = source_pulls_directory(slug)
    from metabrowser.cache.local_sqlite import (
        DIR_LOCK_TIMEOUT_S,
        LOCAL_SQLITE_POOL,
        MAINTENANCE_LOCK_NAME,
        SLOT_WAIT_S,
        DirLock,
    )

    until = time.monotonic() + DIR_LOCK_TIMEOUT_S

    def close() -> None:
        LOCAL_SQLITE_POOL.close_prefix(
            home, relative, until=min(until, time.monotonic() + SLOT_WAIT_S)
        )

    close()
    try:
        os.lstat(home / relative)
    except FileNotFoundError:
        if not provider_seed.candidates(home, slug):
            _clear_process_caches(home, slug)
            return 0
    directory = ensure_private_directory(home, relative)
    catalog = Path(source_pulls_catalog(slug)).name
    kept = {MAINTENANCE_LOCK_NAME, Path(source_pulls_birth(slug)).name}
    with DirLock(directory, MAINTENANCE_LOCK_NAME, timeout_s=max(0.0, until - time.monotonic())):
        close()
        provider_seed.record_reset(home, slug)
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            cleared = _remove_entries(fd, lambda name: name == catalog)
            cleared += _remove_entries(fd, lambda name: name not in kept)
        finally:
            os.close(fd)
            # Where it stopped halfway too: the catalog these are about went first.
            _clear_process_caches(home, slug)
        return cleared


def _metadata_record(record: PullRecord, current: PullRecord | RecordAbsence) -> PullRecord:
    """Retain only the latest shared comparison whose reader and inputs still match."""
    comparison = None
    if (
        isinstance(current, PullRecord)
        and current.comparison is not None
        and current.source == record.source
        and current.reader == record.reader
        and current.pull.head.sha == record.pull.head.sha
        and current.comparison.head == record.pull.head.sha
        and current.pull.base.sha == record.pull.base.sha
        and current.pull.base.ref == record.pull.base.ref
        and current.pull.state == record.pull.state
    ):
        comparison = current.comparison
    unavailable = dict(record.unavailable)
    if comparison is None:
        unavailable["comparison"] = "no_store"
    else:
        unavailable.pop("comparison", None)
    return record.model_copy(update={"comparison": comparison, "unavailable": unavailable})


PULL_RECORD_BLOB_KIND: Final = "pull_record"
RECORD_REFRESH_OP_KIND: Final = "record_refresh"
RECORD_TIMING_OP_KIND: Final = "record_timing"
_RECORD_CAS_ATTEMPTS: Final = 6


def _parse_pull_record_bytes(data: bytes, number: int) -> PullRecord | RecordAbsence:
    try:
        payload = json.loads(data)
    except ValueError:
        return "unreadable"
    if not isinstance(payload, dict) or payload.get("schema_version") != PULL_RECORD_SCHEMA:
        return "schema_mismatch"
    try:
        record = PullRecord.model_validate(payload)
    except ValidationError:
        return "unreadable"
    if record.number != number:
        return "unreadable"
    return record


def _check_record_superseded(
    observed: PullRecord | Literal["not_cached"] | None,
    current: PullRecord | RecordAbsence,
    record: PullRecord,
) -> None:
    if (
        observed is not None
        and isinstance(current, PullRecord)
        and current != observed
        and (
            not same_observation(current, observed)
            # A writer that changes only the comparison of the same read loses
            # to one that computed it: it adopts that comparison rather than
            # replacing it with its own failure or pending base.
            or (current.comparison is not None and same_observation(record, observed))
        )
    ):
        raise PullObservationSuperseded(current)


def write_pull_record(
    home: Path,
    slug: str,
    record: PullRecord,
    *,
    metadata_only: bool = False,
    store_id: str | None = None,
    expected: PullRecord | RecordAbsence | None = None,
) -> PullRecord:
    """Publish *record* via Model 3 :class:`ProviderBlobStore` and return what was written.

    Writes stage the content-addressed blob lock-free outside SQLite, then verify
    preconditions and commit ``blob_meta`` atomically alongside ``pull_ops('pull_snapshots')``
    inside a short SQLite WAL ``BEGIN IMMEDIATE`` transaction. A metadata-only writer merges
    a compatible comparison from the latest committed record and retries if another writer
    wins first. Async callers use ``run_lock_section`` so cancellation abandons a queued wait.

    *expected* is what the caller read of the record before the work that produced
    *record*: a record, or ``"not_cached"`` for no cached record. When the committed
    record differs, another writer published first, nothing is committed, and this raises
    :class:`PullObservationSuperseded` with that record. A read that failed
    (``"unreadable"``, ``"schema_mismatch"``) observed nothing usable, so it is no
    expectation, and neither is ``None``.

    *store_id* names the store a mirror computed *record*'s comparison in. The pair it
    replaces and its own pair are kept in ``pull_ops('pull_snapshots')`` inside the same
    SQLite transaction as the record's pointer row (:mod:`.pull_snapshot_cache`).
    """
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store
    from metabrowser.builtin_plugins.github.pull_snapshot_cache import (
        retain_reader_in_tx,
        retain_replaced_pair_in_tx,
        retain_snapshot_binding_in_tx,
    )

    serialize_pull_record(record)
    _require_published_source(home, slug)
    observed: PullRecord | Literal["not_cached"] | None = (
        expected if isinstance(expected, PullRecord) or expected == "not_cached" else None
    )
    needs_current = observed is not None or metadata_only or store_id is not None
    entity_key = str(record.number)
    store = catalog_blob_store(home, slug, source_label=record.source)

    for _ in range(_RECORD_CAS_ATTEMPTS):
        current: PullRecord | RecordAbsence = "not_cached"
        pre_meta: BlobMeta | None = None
        if needs_current:
            found = store.read_bytes(
                PULL_RECORD_BLOB_KIND,
                entity_key,
                max_bytes=MAX_PULL_RECORD_BYTES,
                shared="keep",
            )
            pre_meta = found.meta
            if found.status == "ok" and found.data is not None:
                current = _parse_pull_record_bytes(found.data, record.number)
            elif found.status == "unreadable":
                current = "unreadable"
            else:
                current = "not_cached"
            _check_record_superseded(observed, current, record)

        candidate = fit_record(_metadata_record(record, current)) if metadata_only else record
        data = serialize_pull_record(candidate)
        meta_json = json.dumps(
            {"observation": pull_observation_key(candidate)}, separators=(",", ":")
        )
        revision = uuid.uuid4().hex
        pre_key = (pre_meta.revision, pre_meta.blob_sha256) if pre_meta is not None else None

        def tx(
            db: sqlite3.Connection,
            staged: StagedBlob,
            *,
            _candidate: PullRecord = candidate,
            _current: PullRecord | RecordAbsence = current,
            _meta_json: str = meta_json,
            _revision: str = revision,
            _pre_key: tuple[str, str] | None = pre_key,
        ) -> BlobTxResult[PullRecord | None]:
            live_meta = select_blob_meta(db, PULL_RECORD_BLOB_KIND, entity_key)
            live_key = (
                (live_meta.revision, live_meta.blob_sha256) if live_meta is not None else None
            )
            if needs_current and live_key != _pre_key:
                return BlobTxResult(committed=False, value=None)
            if store_id is not None:
                retain_replaced_pair_in_tx(db, store_id, _current, _candidate)
                if _candidate.comparison is not None:
                    retain_snapshot_binding_in_tx(db, store_id, _candidate)
            else:
                retain_reader_in_tx(db, _candidate.number, _candidate.reader)
            old_mtime = (
                stat_blob_mtime_ns(home, source_pulls_blobs(slug), live_meta.blob_sha256)
                if live_meta is not None and live_meta.blob_sha256 != staged.blob_sha256
                else None
            )
            new_meta = BlobMeta(
                kind=PULL_RECORD_BLOB_KIND,
                entity_key=entity_key,
                revision=_revision,
                blob_sha256=staged.blob_sha256,
                byte_size=staged.byte_size,
                reader=_candidate.reader,
                observed_at=_candidate.fetched_at,
                meta_json=_meta_json,
            )
            replaced_sha = upsert_blob_meta(db, new_meta)
            return BlobTxResult(
                committed=True,
                value=_candidate,
                replaced_sha256=replaced_sha,
                replaced_mtime_ns=old_mtime,
            )

        _, outcome = store.commit(data, tx)
        if outcome.committed and outcome.value is not None:
            return outcome.value

    raise OSError("could not publish pull-request record after concurrent updates")


def pull_record_stamp(home: Path, slug: str, number: int) -> BlobStamp | None:
    """Return ``(revision, blob_sha256, byte_size)`` of cached record *number*, or ``None``."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    return catalog_blob_store(home, slug).read_stamp(PULL_RECORD_BLOB_KIND, str(number))


def read_pull_record(
    home: Path,
    slug: str,
    number: int,
    *,
    shared: SharedEntryPolicy = "refuse",
    initial_meta: BlobMeta | None = None,
) -> PullRecord | RecordAbsence:
    """The cached record, or why there is none. Blocking and bounded; run it off the loop.

    A record another schema wrote is ``schema_mismatch``. One that is too large,
    malformed, outside the model, fails SHA-256 verification, or is not a private regular
    file is ``unreadable``; a missing pointer row or missing blob file is ``not_cached``.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    found = catalog_blob_store(home, slug).read_bytes(
        PULL_RECORD_BLOB_KIND,
        str(number),
        max_bytes=MAX_PULL_RECORD_BYTES,
        shared=shared,
        initial_meta=initial_meta,
    )
    if found.status == "missing":
        return "not_cached"
    if found.status != "ok" or found.data is None:
        return "unreadable"
    return _parse_pull_record_bytes(found.data, number)


# How a refresh last ended, kept beside what it refreshes (a pull request's record, or a
# list of pull requests) so a later command can report it and not ask gh again within
# the freshness window. One small object; the message is the user-facing one, which names
# no path, token, or gh output.
MAX_PULL_REFRESH_BYTES: Final = 4096


# The most a refresh outcome's message keeps; every message a stamp records fits it.
MAX_REFRESH_MESSAGE_CHARS: Final = 1000


type PullDataState = Literal[
    "object_corrupt",
    "commits_unavailable",
    "comparison_too_large",
    "gh_missing",
    "gh_stack_missing",
    "gh_too_old",
    "not_logged_in",
    "rate_limited",
    "not_found_or_private",
    "is_pull_request",
    "network_error",
    "github_unavailable",
    "gh_failed",
    "account_changed",
    "head_mismatch",
    "fetch_failed",
    "refreshing_elsewhere",
    "lender_missing",
    "git_failed",
    "record_too_large",
    "cache_unwritable",
    "newer_cache",
    "unknown_cache",
    "not_github",
]
type RefreshFailureOutcome = PullDataState | Literal["unreadable"]
type RefreshOutcome = Literal["succeeded"] | RefreshFailureOutcome

REFRESH_FAILURE_OUTCOMES: Final[frozenset[str]] = frozenset(get_args(PullDataState.__value__)) | {
    "unreadable"
}
REFRESH_OUTCOMES: Final[frozenset[str]] = REFRESH_FAILURE_OUTCOMES | {"succeeded"}


class PullRefreshStamp(_Model):
    """``succeeded`` or a failure state, why, when GitHub's limit lifts, and when.

    ``reader`` is the account it ran as, when it got as far as asking; a list says by it
    that the account has changed since the list was fetched. ``reset_at`` is the network
    hold, independent of the latest outcome: a local-only file refresh can succeed
    without lifting GitHub's limit.
    """

    outcome: RefreshOutcome
    message: Annotated[str, StringConstraints(max_length=MAX_REFRESH_MESSAGE_CHARS)] | None = None
    reset_at: Timestamp | None = None
    at: Timestamp
    reader: Reader | None = None

    @field_validator("reset_at", "at")
    @classmethod
    def _a_real_moment(cls, value: str | None) -> str | None:
        # The pattern admits a month 13 or a minute 61; only a real moment is kept.
        if value is not None:
            datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        return value


def normalize_persisted_stamp_outcome(data: object) -> object:
    """Normalize an unrecognized persisted ``outcome`` string on disk to ``"gh_failed"``.

    Direct :class:`PullRefreshStamp` construction stays strict for writes; on-disk
    readers pass decoded dicts through this helper so a legacy stamp (such as
    ``"failed"``) or a future release's outcome code never discards an entire cached
    payload or drops an active rate-limit hold.
    """

    if isinstance(data, dict):
        outcome = data.get("outcome")
        if isinstance(outcome, str) and outcome not in REFRESH_OUTCOMES:
            return {**data, "outcome": "gh_failed"}
    return data


def parse_refresh_stamp_json(body: str | bytes) -> PullRefreshStamp:
    """Decode a persisted :class:`PullRefreshStamp` JSON payload tolerating unknown outcomes."""

    import json

    return PullRefreshStamp.model_validate(normalize_persisted_stamp_outcome(json.loads(body)))


def note_refresh_outcome(stamp: PullRefreshStamp) -> None:
    """Make a failure *stamp* records the failure of the job that keeps it, in the event
    log (:mod:`metabrowser.event_log`), whether or not the stamp is written: a cache that
    refuses it, or a hold kept in its place, does not make the refresh succeed."""

    if stamp.outcome != "succeeded":
        event_log.current().note_failure(stamp.outcome, stamp.message)


def same_observation(current: PullRecord, observed: PullRecord | RecordAbsence | None) -> bool:
    """Whether *current* is the *observed* read, only with its comparison changed since.

    A comparison prepared from a cached record, or refused, adds no newer observation, so
    a refresh that read GitHub after it is not superseded by it, and the refresh's newer
    read is kept.
    """
    if not isinstance(observed, PullRecord):
        return False
    if current == observed:
        return True

    def bare(record: PullRecord) -> PullRecord:
        unavailable = {
            part: state for part, state in record.unavailable.items() if part != "comparison"
        }
        return record.model_copy(update={"comparison": None, "unavailable": unavailable})

    return bare(current) == bare(observed)


class PullRefreshTiming(_Model):
    """The successful metadata read for a particular cached full observation."""

    observation: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    finished_at: AwareDatetime
    duration_ms: int = Field(ge=0)
    github: GitHubAnswers

    def wire(self) -> RefreshTiming:
        timing: RefreshTiming = {
            "finished_at": self.finished_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "duration_ms": self.duration_ms,
        }
        self.github.add_to(timing)
        return timing


def pull_observation_key(record: PullRecord) -> str:
    """Identify the read without Git-only changes to the comparison it names."""

    data = record.model_dump_json(exclude={"comparison": True, "unavailable": {"comparison"}})
    return hashlib.sha256(data.encode()).hexdigest()


def _parse_pull_timing(body: str) -> PullRefreshTiming | None:
    if len(body.encode("utf-8")) > MAX_PULL_REFRESH_BYTES:
        return None
    try:
        return PullRefreshTiming.model_validate_json(body)
    except ValueError:
        return None


def read_pull_refresh_timing(
    home: Path, slug: str, record: PullRecord, *, observation: str | None = None
) -> PullRefreshTiming | None:
    """Read the last-success receipt from ``pull_ops`` only if it matches *record*."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_pull_op

    row = read_pull_op(home, slug, RECORD_TIMING_OP_KIND, record.number)
    if row is None:
        return None
    timing = _parse_pull_timing(row.body)
    if timing is None:
        return None
    identity = observation if observation is not None else pull_observation_key(record)
    return timing if timing.observation == identity else None


def _meta_observation_key(meta: BlobMeta) -> str | None:
    try:
        parsed = json.loads(meta.meta_json)
    except ValueError:
        return None
    if isinstance(parsed, dict):
        obs = parsed.get("observation")
        if isinstance(obs, str):
            return obs
    return None


def write_pull_refresh(
    home: Path,
    slug: str,
    number: int,
    stamp: PullRefreshStamp,
    *,
    expected: PullRecord | RecordAbsence | None = None,
    timing: PullRefreshTiming | None = None,
) -> bool:
    """Keep the outcome in ``pull_ops`` only while the observation it describes is current.

    *expected* is the record the outcome describes, or ``"not_cached"`` when there was
    none. As for :func:`write_pull_record`, only those observe the cache; another absence,
    such as an unreadable record, checks nothing. A different record committed now refuses
    the stamp, and the answer is ``False``.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import (
        catalog_write_tx,
        select_pull_op,
        upsert_pull_op,
    )

    note_refresh_outcome(stamp)
    _require_published_source(home, slug)
    observed = expected if isinstance(expected, PullRecord) or expected == "not_cached" else None
    observed_key = pull_observation_key(observed) if isinstance(observed, PullRecord) else None
    stamp_body = stamp.model_dump_json()

    def apply(db: sqlite3.Connection) -> bool:
        if observed is not None:
            live_meta = select_blob_meta(db, PULL_RECORD_BLOB_KIND, str(number))
            if live_meta is not None:
                blob_path = home / blob_relative_path(
                    source_pulls_blobs(slug), live_meta.blob_sha256
                )
                try:
                    blob_present = stat.S_ISREG(os.stat(blob_path, follow_symlinks=False).st_mode)
                except OSError:
                    blob_present = False
                if blob_present:
                    live_obs = _meta_observation_key(live_meta)
                    if observed_key is None or (live_obs is not None and live_obs != observed_key):
                        return False
        upsert_pull_op(db, RECORD_REFRESH_OP_KIND, number, stamp_body)
        if timing is not None and stamp.outcome == "succeeded":
            prev_row = select_pull_op(db, RECORD_TIMING_OP_KIND, number)
            previous = _parse_pull_timing(prev_row.body) if prev_row is not None else None
            if (
                previous is None
                or previous.observation != timing.observation
                or previous.finished_at <= timing.finished_at
            ):
                upsert_pull_op(db, RECORD_TIMING_OP_KIND, number, timing.model_dump_json())
        return True

    return catalog_write_tx(home, slug, apply)


def read_pull_refresh(home: Path, slug: str, number: int) -> PullRefreshStamp | None:
    """The last refresh's stamp from ``pull_ops``, or ``None``. Blocking, read-only."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_pull_op

    row = read_pull_op(home, slug, RECORD_REFRESH_OP_KIND, number)
    if row is None or len(row.body.encode("utf-8")) > MAX_PULL_REFRESH_BYTES:
        return None
    try:
        return parse_refresh_stamp_json(row.body)
    except ValueError:
        return None


__all__ = [
    "API_PAGE_SIZE",
    "MAX_BODY_BYTES",
    "MAX_DIFF_HUNK_BYTES",
    "MAX_ISSUE_COMMENTS",
    "MAX_LABELS",
    "MAX_PULL_RECORD_BYTES",
    "MAX_PULL_REFRESH_BYTES",
    "MAX_REVIEWS",
    "MAX_REVIEW_COMMENTS",
    "MAX_TEXT_BYTES",
    "MAX_TITLE_BYTES",
    "MAX_REFRESH_MESSAGE_CHARS",
    "PULL_RECORD_BLOB_KIND",
    "PULL_RECORD_SCHEMA",
    "REFRESH_FAILURE_OUTCOMES",
    "REFRESH_OUTCOMES",
    "PullDataState",
    "PullObservationSuperseded",
    "PullRefreshStamp",
    "RefreshFailureOutcome",
    "RefreshOutcome",
    "RECORD_REFRESH_OP_KIND",
    "RECORD_TIMING_OP_KIND",
    "Reader",
    "ActorSummary",
    "Comparison",
    "GitHubUrl",
    "IssueComment",
    "LabelColor",
    "MAX_ACTORS",
    "PullLabel",
    "PullRecord",
    "PullRequest",
    "PullSide",
    "RecordAbsence",
    "RecordTooLargeError",
    "Review",
    "ReviewComment",
    "TeamSummary",
    "Truncation",
    "UnavailablePart",
    "actor_is_bot",
    "apply_text_budget",
    "bare_labels",
    "clear_pulls",
    "collect_participants",
    "cut_escaped",
    "cut_text",
    "ensure_pulls_directory",
    "escaped_size",
    "fit_record",
    "github_https_url",
    "label_color",
    "label_description",
    "normalize_actor_list",
    "normalize_actor_summary",
    "normalize_association",
    "normalize_milestone",
    "normalize_reactions",
    "normalize_team_list",
    "note_refresh_outcome",
    "pull_record_stamp",
    "read_pull_record",
    "read_pull_refresh",
    "same_observation",
    "serialize_pull_record",
    "valid_github_repo",
    "write_pull_record",
    "write_pull_refresh",
]
