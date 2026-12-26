"""Bounded PR catalog rows, file lists, and their refresh outcomes.

The GitHub plugin stores repository metadata in :mod:`.pull_catalog`. This module
also owns the independently bounded changed-file list beside each PR record. Neither
metadata representation requires a repository store or runs Git.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, ClassVar, Final, Literal, Self, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from metabrowser.builtin_plugins.github.avatars import AvatarUrl, avatar_of
from metabrowser.builtin_plugins.github.pull_record import (
    API_PAGE_SIZE,
    MAX_LABELS,
    MAX_PULL_REFRESH_BYTES,
    Login,
    PullRefreshStamp,
    Reader,
    RecordAbsence,
    RecordTooLargeError,
    Sha,
    Timestamp,
    Url,
    cut_escaped,
    label_color,
    label_description,
    note_refresh_outcome,
)
from metabrowser.cache.paths import (
    MAX_PULL_REQUEST_NUMBER,
    PullListName,
)
from metabrowser.cache.provider_blobs import BlobStamp
from metabrowser.home import (
    PrivateStorageError,
    SharedEntryPolicy,
)
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S
from metabrowser.objects.common import (
    Actor,
    AuthorAssociation,
    BranchSide,
    IssueStateReason,
    IssueTypeSummary,
    Label,
    MilestoneSummary,
    ObjectHeader,
    ObjectTypeToken,
    PullRequestState,
    ReviewDecision,
    SubIssuesSummary,
    UtcTimestamp,
    derive_pull_request_state,
    format_utc_timestamp,
)

log = logging.getLogger(__name__)

# Text in a row, in bytes as written, since JSON escaping counts: a title of control
# characters costs six bytes a character. Measured: the longest title 162 bytes (GitHub
# refuses more than 256 characters), the longest label name 41 (it refuses more than 50),
# the longest head branch 100, and the most labels on a row 43 (kubernetes). A row with
# more labels than MAX_LABELS, GitHub's own limit, is not expected either.
MAX_ROW_TITLE_BYTES: Final = 1024
MAX_ROW_REF_BYTES: Final = 256
MAX_ROW_LABEL_BYTES: Final = 64
# Matches GitHub's GraphQL `assignees(first: 10)` cap on list rows.
MAX_ROW_ASSIGNEES: Final = 10

_AUTHOR_ASSOCIATIONS: Final[frozenset[str]] = frozenset(get_args(AuthorAssociation.__value__))
_REVIEW_DECISIONS: Final[frozenset[str]] = frozenset(get_args(ReviewDecision.__value__))
_ISSUE_STATE_REASONS: Final[frozenset[str]] = frozenset(get_args(IssueStateReason.__value__))
_ISSUE_TYPE_COLOR_RE: Final = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_LOGIN_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}$")

# What ``gh_api`` will send as ``If-None-Match``, the same as ``gh.py``'s, which this module
# does not load. It raises on anything else, which is no failure a job names, so a file
# holding anything else is refused where it is read.
ETAG_PATTERN: Final = r'^(?:W/)?"[\x21\x23-\x7e]{1,256}"$'

type PullNumber = Annotated[int, Field(ge=1, le=MAX_PULL_REQUEST_NUMBER)]
type _RowText = Annotated[str, StringConstraints(max_length=MAX_ROW_REF_BYTES)]
type _LabelName = Annotated[str, StringConstraints(max_length=MAX_ROW_LABEL_BYTES)]


PULL_FILES_BLOB_KIND: Final = "pull_files"
FILES_REFRESH_OP_KIND: Final = "files_refresh"
_UNWRITTEN_STAMPS: dict[str, PullRefreshStamp] = {}
# Three lists and as many file lists as a server's job bound lets fail at once, with room.
_MAX_UNWRITTEN_STAMPS: Final = 64


def _list_refresh_op_key(name: PullListName) -> str:
    return f"list_refresh:{name}"


def _unwritten_key(home: Path, slug: str, label: str) -> str:
    return f"{home}\0{slug}\0{label}"


def _clear_unwritten_for_source(home: str, slug: str) -> None:
    prefix = f"{home}\0{slug}\0"
    for key in [k for k in _UNWRITTEN_STAMPS if k.startswith(prefix)]:
        _UNWRITTEN_STAMPS.pop(key, None)


def _parse_stamp_body(body: str) -> PullRefreshStamp | None:
    if len(body.encode("utf-8")) > MAX_PULL_REFRESH_BYTES:
        return None
    from metabrowser.builtin_plugins.github.pull_record import parse_refresh_stamp_json

    try:
        return parse_refresh_stamp_json(body)
    except ValueError:
        return None


def utc_now() -> datetime:
    """The clock lists and their stamps are read and written by; a seam for transcripts."""

    return datetime.now(UTC)


def parse_stamp(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _normalize_optional_utc(value: object) -> str | None:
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


def _login_of_mapping(user: object) -> str | None:
    if not isinstance(user, Mapping):
        return None
    login = user.get("login")
    return login if isinstance(login, str) and _LOGIN_RE.fullmatch(login) else None


def is_bot_user(user: object) -> bool:
    """Detect GitHub bots across GraphQL (``__typename: "Bot"``), REST (``type: "Bot"``), and login."""
    if not isinstance(user, Mapping):
        return False
    if user.get("__typename") == "Bot" or user.get("type") == "Bot":
        return True
    login = user.get("login")
    if isinstance(login, str) and login.endswith("[bot]"):
        return True
    avatar = user.get("avatar_url") or user.get("avatarUrl")
    return isinstance(avatar, str) and "/in/" in avatar


def normalize_author_association(value: object) -> AuthorAssociation | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if normalized in _AUTHOR_ASSOCIATIONS:
        return normalized  # type: ignore[return-value]
    return None


def normalize_review_decision(value: object) -> ReviewDecision | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if normalized in _REVIEW_DECISIONS:
        return normalized  # type: ignore[return-value]
    return None


def normalize_issue_state_reason(value: object) -> IssueStateReason | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if normalized in _ISSUE_STATE_REASONS:
        return normalized  # type: ignore[return-value]
    return None


def parse_catalog_labels(raw: object) -> tuple[tuple[Label, ...], bool]:
    """Parse bounded ``Label`` objects from REST arrays or GraphQL ``labels`` connections."""
    has_next = False
    if isinstance(raw, Mapping):
        nodes = raw.get("nodes")
        page_info = raw.get("pageInfo")
        if isinstance(page_info, Mapping) and page_info.get("hasNextPage") is True:
            has_next = True
        listed: list[object] = nodes if isinstance(nodes, list) else []
    elif isinstance(raw, list):
        listed = raw
    else:
        return (), False

    truncated = has_next or len(listed) > MAX_LABELS
    labels: list[Label] = []
    seen: set[str] = set()
    for item in listed[:MAX_LABELS]:
        if isinstance(item, str):
            raw_name: object = item
            raw_color: object = None
            raw_desc: object = None
        elif isinstance(item, Mapping):
            raw_name = item.get("name")
            raw_color = item.get("color")
            raw_desc = item.get("description")
        else:
            truncated = True
            continue
        if not isinstance(raw_name, str) or not raw_name:
            truncated = True
            continue
        name, cut = cut_escaped(raw_name, MAX_ROW_LABEL_BYTES)
        if cut:
            truncated = True
        if not name or name in seen:
            continue
        seen.add(name)
        color = label_color(raw_color) if raw_color is not None else None
        raw_parsed_desc = label_description(raw_desc) if raw_desc is not None else None
        description = cut_escaped(raw_parsed_desc, 512)[0] if raw_parsed_desc else None
        labels.append(Label(name=name, color=color, description=description))
    return tuple(labels), truncated


def parse_catalog_assignees(raw: object) -> tuple[Actor, ...]:
    """Parse bounded ``Actor`` assignees from REST arrays or GraphQL ``assignees`` connections."""
    if isinstance(raw, Mapping):
        nodes = raw.get("nodes")
        listed: list[object] = nodes if isinstance(nodes, list) else []
    elif isinstance(raw, list):
        listed = raw
    else:
        return ()

    actors: list[Actor] = []
    seen: set[str] = set()
    for user in listed[:MAX_ROW_ASSIGNEES]:
        login = _login_of_mapping(user)
        if login is None:
            continue
        key = login.casefold()
        if key in seen:
            continue
        seen.add(key)
        actors.append(
            Actor(
                name=login,
                login=login,
                avatar_url=avatar_of(user),
                is_bot=is_bot_user(user),
                contributor_id=f"gh:{login}",
            )
        )
    return tuple(actors)


def parse_catalog_milestone(raw: object) -> MilestoneSummary | None:
    """Parse a GitHub REST or GraphQL milestone node into a :class:`MilestoneSummary`."""
    if not isinstance(raw, Mapping):
        return None
    raw_num = raw.get("number")
    raw_title = raw.get("title")
    raw_state = raw.get("state")
    if (
        type(raw_num) is not int
        or raw_num < 1
        or not isinstance(raw_title, str)
        or not raw_title.strip()
        or not isinstance(raw_state, str)
    ):
        return None
    state = raw_state.strip().lower()
    if state not in ("open", "closed"):
        return None
    due_on = _normalize_optional_utc(raw.get("dueOn") or raw.get("due_on"))
    open_issues = raw.get("open_issues")
    closed_issues = raw.get("closed_issues")
    return MilestoneSummary(
        number=raw_num,
        title=cut_escaped(raw_title.strip(), 256)[0],
        state=state,  # type: ignore[arg-type]
        due_on=due_on,
        open_issues=open_issues if type(open_issues) is int and open_issues >= 0 else None,
        closed_issues=closed_issues if type(closed_issues) is int and closed_issues >= 0 else None,
    )


def parse_catalog_issue_type(raw: object) -> IssueTypeSummary | None:
    """Parse a GitHub GraphQL ``issueType`` node into an :class:`IssueTypeSummary`."""
    if not isinstance(raw, Mapping):
        return None
    raw_name = raw.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None
    name = cut_escaped(raw_name.strip(), 128)[0]
    raw_color = raw.get("color")
    color: str | None = None
    if isinstance(raw_color, str):
        candidate = raw_color.strip().lower()
        if _ISSUE_TYPE_COLOR_RE.fullmatch(candidate):
            color = candidate
    raw_desc = raw.get("description")
    description = (
        cut_escaped(raw_desc.strip(), 512)[0]
        if isinstance(raw_desc, str) and raw_desc.strip()
        else None
    )
    return IssueTypeSummary(name=name, color=color, description=description)


def parse_catalog_sub_issues(raw: object) -> SubIssuesSummary | None:
    """Parse a GraphQL ``subIssuesSummary`` node; omit empty ``total == 0`` summaries."""
    if not isinstance(raw, Mapping):
        return None
    total = raw.get("total")
    completed = raw.get("completed")
    percent = raw.get("percentCompleted")
    if percent is None:
        percent = raw.get("percent_completed")
    if (
        type(total) is not int
        or total <= 0
        or type(completed) is not int
        or not 0 <= completed <= total
        or type(percent) is not int
        or not 0 <= percent <= 100
    ):
        return None
    return SubIssuesSummary(total=total, completed=completed, percent_completed=percent)


def non_negative_count(raw: object) -> int:
    """Extract a non-negative integer count from a scalar or ``{"totalCount": n}`` mapping."""
    if isinstance(raw, Mapping):
        raw = raw.get("totalCount")
    if type(raw) is int and raw >= 0:
        return raw
    return 0


class PullListRow(_Model):
    """One pull request as a list shows it.

    ``head_repository`` is ``owner/name``, or ``None`` when a fork was deleted.
    ``head_oid`` is the head commit GitHub reported with the row, or ``None`` for a row
    written before the catalog read it, which the next projection upgrade rewrites.
    Projection 3 adds colored :class:`Label` entries, ``author_is_bot``,
    ``author_association``, ``comments_count``, ``reactions_count``, ``assignees``,
    ``milestone``, and ``review_decision``; rows cached under projection 2 decode
    cleanly offline until enriched.
    """

    number: PullNumber
    title: Annotated[str, StringConstraints(max_length=MAX_ROW_TITLE_BYTES)]
    state: Literal["open", "closed"]
    draft: bool
    merged_at: Timestamp | None
    author: Login | None
    author_avatar_url: AvatarUrl = None
    author_is_bot: bool = False
    author_association: AuthorAssociation | None = None
    created_at: Timestamp
    updated_at: Timestamp
    closed_at: Timestamp | None
    base_ref: _RowText
    head_ref: _RowText
    head_repository: _RowText | None
    labels: tuple[Label, ...] = Field(default=(), max_length=MAX_LABELS)
    head_oid: Sha | None = None
    comments_count: int = Field(default=0, ge=0)
    reactions_count: int = Field(default=0, ge=0)
    assignees: tuple[Actor, ...] = Field(default=(), max_length=MAX_ROW_ASSIGNEES)
    milestone: MilestoneSummary | None = None
    review_decision: ReviewDecision | None = None

    @field_validator("labels", mode="before")
    @classmethod
    def _coerce_legacy_labels(cls, value: object) -> object:
        if not isinstance(value, (list, tuple)):
            return value
        coerced: list[object] = []
        for item in value:
            if isinstance(item, str):
                if item:
                    coerced.append({"name": item, "color": None, "description": None})
            else:
                coerced.append(item)
        return coerced

    @property
    def merged(self) -> bool:
        return self.merged_at is not None

    @property
    def label_names(self) -> tuple[str, ...]:
        return tuple(label.name for label in self.labels)


class PullRequestSummary(ObjectHeader):
    """Canonical ``pull-request`` object summary served by ``/api/plugin/github/pulls``."""

    type: ObjectTypeToken = Field(default="pull-request", pattern=r"^pull-request$")
    number: PullNumber
    state: PullRequestState
    created_at: UtcTimestamp
    closed_at: UtcTimestamp | None = None
    merged_at: UtcTimestamp | None = None
    base: BranchSide
    head: BranchSide
    labels: tuple[Label, ...] = ()
    assignees: tuple[Actor, ...] = ()
    milestone: MilestoneSummary | None = None
    comments_count: int = Field(default=0, ge=0)
    reactions_count: int = Field(default=0, ge=0)
    review_decision: ReviewDecision | None = None
    author_association: AuthorAssociation | None = None


def project_pull_list_row(row: PullListRow) -> dict[str, Any]:
    """Project one cached :class:`PullListRow` to a canonical ``pull-request`` object summary.

    Constructs the exact wire representation validated by :class:`PullRequestSummary` without
    per-row Pydantic overhead on the hot catalog-window read path.
    """

    actor: dict[str, Any] | None = (
        None
        if row.author is None
        else {
            "name": row.author,
            "login": row.author,
            "avatar_url": row.author_avatar_url,
            "is_bot": row.author_is_bot or row.author.endswith("[bot]"),
            "contributor_id": f"gh:{row.author}",
        }
    )
    milestone = (
        None
        if row.milestone is None
        else {
            "number": row.milestone.number,
            "title": row.milestone.title,
            "state": row.milestone.state,
            "due_on": row.milestone.due_on,
            "open_issues": row.milestone.open_issues,
            "closed_issues": row.milestone.closed_issues,
        }
    )
    return {
        "type": "pull-request",
        "id": str(row.number),
        "href": f"/pull/{row.number}",
        "title": row.title,
        "updated_at": row.updated_at,
        "actor": actor,
        "number": row.number,
        "state": derive_pull_request_state(
            state=row.state, draft=row.draft, merged_at=row.merged_at
        ),
        "created_at": row.created_at,
        "closed_at": row.closed_at,
        "merged_at": row.merged_at,
        "base": {"ref": row.base_ref, "sha": None, "repository": None},
        "head": {
            "ref": row.head_ref,
            "sha": row.head_oid,
            "repository": row.head_repository,
        },
        "labels": [
            {
                "name": label.name,
                "color": label.color,
                "description": label.description,
            }
            for label in row.labels
            if label.name
        ],
        "assignees": [
            {
                "name": assignee.name,
                "login": assignee.login,
                "avatar_url": assignee.avatar_url,
                "is_bot": assignee.is_bot,
                "contributor_id": assignee.contributor_id,
            }
            for assignee in row.assignees
        ],
        "milestone": milestone,
        "comments_count": row.comments_count,
        "reactions_count": row.reactions_count,
        "review_decision": row.review_decision,
        "author_association": row.author_association,
    }


@dataclass(frozen=True, slots=True)
class ListedRepository:
    """The repository a list is of: where its files are, and what to ask GitHub for."""

    home: Path
    slug: str
    owner: str
    repo: str
    # Whether a checkout is what the server serves, so a command a message names serves
    # the checkout rather than the repository's address.
    checkout: ClassVar[bool] = False

    @property
    def source(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"


@dataclass(frozen=True, slots=True)
class LocalComparison:
    """A store that holds both of a comparison's commits, and those commits.

    ``base`` is the comparison's merge base, so the two name the page's Files changed. It is
    the record's comparison, or, with ``base_ref``, the base branch it was computed from, one
    the prefetch computed from the list of pull requests' head and base branch before any
    record was read (:mod:`.pull_prefetch`).
    """

    git_dir: Path
    base: str
    head: str
    base_ref: str | None = None


def write_list_refresh(
    home: Path,
    slug: str,
    name: PullListName,
    stamp: PullRefreshStamp,
    *,
    persist: bool = True,
) -> None:
    """Keep how the list's refresh ended in ``repo_ops``. Blocking; run it off the loop.

    A cache that will not take the stamp is the failure the stamp may be reporting, so
    this process remembers it instead: the route still says why, and the next automatic
    attempt still waits. Publishers serialize via SQLite WAL ``BEGIN IMMEDIATE`` without
    touching ``checkpoint`` and preserve another worker's unexpired rate hold. Async
    callers use ``run_lock_section`` for cancellable waits. Until the source claim admits
    the cache, ``persist=False`` records the failure only in memory.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import (
        NewerCatalogError,
        OpRow,
        UnknownCatalogError,
        update_repo_op,
    )

    note_refresh_outcome(stamp)
    op_key = _list_refresh_op_key(name)
    mem_key = _unwritten_key(home, slug, op_key)
    if persist:
        stamp_body = stamp.model_dump_json()

        def update(_db: sqlite3.Connection, held_row: OpRow | None) -> tuple[str | None, bool]:
            durable = _parse_stamp_body(held_row.body) if held_row is not None else None
            held = _merge_list_stamps(_UNWRITTEN_STAMPS.get(mem_key), durable)
            if _preserves_hold(held, stamp):
                return None, False
            return stamp_body, True

        try:
            _, wrote = update_repo_op(home, slug, op_key, update)
            if wrote:
                _UNWRITTEN_STAMPS.pop(mem_key, None)
            return
        except (
            PrivateStorageError,
            OSError,
            sqlite3.Error,
            NewerCatalogError,
            UnknownCatalogError,
        ) as exc:
            log.debug("could not keep how the list's refresh ended: %s", exc)
    held = read_list_refresh(home, slug, name)
    _remember_unwritten(
        mem_key,
        held if held is not None and _preserves_hold(held, stamp) else stamp,
    )


def _merge_list_stamps(
    memory: PullRefreshStamp | None, durable: PullRefreshStamp | None
) -> PullRefreshStamp | None:
    candidates = [stamp for stamp in (memory, durable) if stamp is not None]
    holds = [stamp for stamp in candidates if rate_limit_holds(stamp, now=utc_now())]
    return (
        max(holds, key=lambda stamp: stamp.reset_at or "")
        if holds
        else max(candidates, key=lambda stamp: stamp.at, default=None)
    )


def read_list_refresh(home: Path, slug: str, name: PullListName) -> PullRefreshStamp | None:
    """How the list's last refresh ended, in any process, or ``None``. Blocking."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_repo_op

    op_key = _list_refresh_op_key(name)
    row = read_repo_op(home, slug, op_key)
    durable = _parse_stamp_body(row.body) if row is not None else None
    return _merge_list_stamps(_UNWRITTEN_STAMPS.get(_unwritten_key(home, slug, op_key)), durable)


def _preserves_hold(held: PullRefreshStamp | None, incoming: PullRefreshStamp) -> bool:
    return (
        held is not None
        and rate_limit_holds(held, now=utc_now())
        and (incoming.reset_at is None or incoming.reset_at <= (held.reset_at or ""))
    )


def rate_limit_holds(stamp: PullRefreshStamp | None, *, now: datetime) -> bool:
    """Whether GitHub's reset time still holds, even after a successful local refresh."""

    return stamp is not None and stamp.reset_at is not None and now < parse_stamp(stamp.reset_at)


def refresh_is_due(stamp: PullRefreshStamp | None, *, now: datetime) -> bool:
    """Whether an automatic refresh may start: not tried within the window, or before a limit lifts.

    A refresh that succeeded or failed within :data:`FRESHNESS_WINDOW_S` counts the same,
    so a failing ``gh`` is asked once a window rather than on every poll, and after
    ``rate_limited`` no attempt runs before ``reset_at``.
    """

    if stamp is None:
        return True
    if rate_limit_holds(stamp, now=now):
        return False
    return now - parse_stamp(stamp.at) > timedelta(seconds=FRESHNESS_WINDOW_S)


# ── A pull request's changed files ──────────────────────────────
#
# Two sources list the same comparison. When the store has both of the pull request's
# commits, the local comparison's manifest, which needs no network: ``listed_from`` is
# ``comparison`` and ``head`` the commit it belongs to. Otherwise GitHub's list, one ``gh
# api repos/<owner>/<repo>/pulls/<n>/files`` request per hundred files, read by the account
# ``reader`` names, with one mark per page held. A row keeps the path, the path before a
# rename or copy, the status, and the line counts; GitHub's embedded patch is dropped before
# anything is kept. The path is the row's identity, a rename's new path, since the diff view
# jumps to a file by its path. It is text a pull request's author wrote: it reaches no
# filesystem call and no markup. A list GitHub gave names the head commit and base branch it
# describes, ``head`` and ``base_ref``, as the record or the catalog knew them just before
# its first page was read, or ``None`` when neither did.
#
# Measured 2026-11-03 with gh 2.98.0, at a load average of 4 to 7, first each page by ``gh
# api --include`` and then the whole job, ``refresh_pull_files``, on a source with no store:
#
# - nodejs/node#65161, which GitHub counts 8,161 files: 30 full pages, and page 30 names no
#   next page, so GitHub's limit is where the list ends. A page was 0.86 to 2.01 s and at most
#   985 KB with its patches, of which 15 KB is kept; the job took 27.0 s, each page 0.72 to 1.20
#   s and each account read about 0.5 s. django/django#15387, 2,003 files: 21 pages of at most
#   973 KB, 0.84 to 1.69 s each by hand, and 17.2 s for the job. pallets/click#2800, 4 files: one
#   page, and 1.3 s for the job. A 304 to a conditional page took 0.51 to 0.83 s. So a page is
#   about a second, a long list is published as each arrives, and no page came within a factor
#   of 8 of ``GH_API_MAX_BYTES``.
# - The local manifest of django/django#15387, ``GitDiffSource.manifest`` on a mirror (``git
#   diff --raw`` and ``--numstat``, copies detected, no patch), took 0.26 s, five runs. It is cut
#   at ``MAX_MANIFEST_FILES``, 2,000, and a cut one is not used, since GitHub's lists 3,000.
#
# GitHub lists at most 3,000 files of a pull request; the list holds them all.
MAX_PULL_FILES: Final = 3000
MAX_FILE_PAGES: Final = MAX_PULL_FILES // API_PAGE_SIZE
# A path, in bytes as written, since JSON escaping counts. The longest measured was 105 bytes
# (django/django#15387; 95 on nodejs/node#65161). A longer one is left out, never cut, since a
# cut path names another file, and the list then says it is incomplete.
MAX_FILE_PATH_BYTES: Final = 1024
# The read bound. nodejs/node#65161's 3,000 rows were written at 378 KB. The worst row these
# bounds allow is 2,124 bytes, and ``tests/test_github_pull_files.py`` writes 3,000 of them and
# reads them back: 6.38 MB. So every list written can be read.
MAX_PULL_FILES_BYTES: Final = 8 * 1024 * 1024
PULL_FILES_SCHEMA: Final = 2

type FileStatus = Literal[
    "added", "removed", "modified", "renamed", "copied", "changed", "unchanged"
]
type FileListSource = Literal["github", "comparison"]
# The head commit and base branch name a pull request has as last known, either ``None``.
type KnownHead = tuple[str | None, str | None]
type _FilePath = Annotated[str, StringConstraints(min_length=1, max_length=MAX_FILE_PATH_BYTES)]
type _LineCount = Annotated[int, Field(ge=0)]


class PullFileRow(_Model):
    """One changed file, in GitHub's words: ``status`` is one of GitHub's statuses.

    ``previous_path`` is the path before a rename or a copy. A count is ``None`` where the
    local comparison has none, for a binary file.
    """

    path: _FilePath
    previous_path: _FilePath | None
    status: FileStatus
    additions: _LineCount | None
    deletions: _LineCount | None


class FilePageMark(_Model):
    """What a refresh needs of one page of GitHub's list it holds.

    ``etag`` is ``None`` for a page read in smaller pieces, which is asked again in full;
    ``rows`` is how many of the list's rows came from it, in order, which a ``304`` reuses.
    ``places`` is how many items GitHub listed on it, read or not, so a full page is told
    from a short one, and ``truncated`` whether an item on it could not be read.
    """

    etag: Annotated[str, StringConstraints(pattern=ETAG_PATTERN)] | None
    rows: int = Field(ge=0, le=API_PAGE_SIZE)
    places: int = Field(ge=0, le=API_PAGE_SIZE)
    truncated: bool


class PullFileList(_Model):
    """The changed files of one pull request, from one of two sources.

    ``generation`` identifies one refresh, shared by all its progressive publications.
    It is persisted, never inferred from timestamps or minted on read.
    ``complete`` is false while GitHub has pages not yet read, which is the state a list is
    published in while it fills. ``last_page`` is the page count the first page's ``Link``
    header gave, which counts pages and not files. ``capped`` says GitHub stopped at the
    most files it lists, :data:`MAX_PULL_FILES`, so the pull request may have more.
    ``truncated`` says an item could not be read or had a path past
    :data:`MAX_FILE_PATH_BYTES`, and was left out. ``head`` is the comparison's head for a
    local list and the pull request's head as last known before the read for GitHub's.
    ``base_ref`` is the base branch's name then for GitHub's, and for a local list computed
    from the list of pull requests' head rather than a record's comparison, the branch its
    merge base was computed from; a record's local list has none.
    """

    schema_version: int
    source: Url
    number: PullNumber
    listed_from: FileListSource
    generation: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$", max_length=32)]
    fetched_at: Timestamp
    reader: Reader | None
    head: Sha | None
    # A comparison without a base cannot prove freshness; the route calls it stale.
    base: Sha | None = None
    base_ref: _RowText | None = None
    pages: int = Field(ge=0, le=MAX_FILE_PAGES)
    last_page: Annotated[int, Field(ge=1)] | None
    complete: bool
    capped: bool
    truncated: bool
    marks: tuple[FilePageMark, ...] = Field(max_length=MAX_FILE_PAGES)
    rows: tuple[PullFileRow, ...] = Field(max_length=MAX_PULL_FILES)

    @field_validator("fetched_at")
    @classmethod
    def _a_real_moment(cls, value: str) -> str:
        parse_stamp(value)
        return value

    @model_validator(mode="after")
    def _is_one_list(self) -> Self:
        if len({row.path for row in self.rows}) != len(self.rows):
            raise ValueError("a file list names each path once")
        if self.listed_from == "comparison":
            if (
                self.reader is not None
                or self.head is None
                or (self.base is None and self.base_ref is not None)
                or self.marks
                or self.pages
            ):
                raise ValueError("a comparison's list names its head, and no reader or pages")
            if not self.complete or self.capped:
                raise ValueError("a comparison's list is whole")
            return self
        if self.reader is None or self.base is not None or self.pages < 1:
            raise ValueError("GitHub's list names its reader and pages, not a merge base")
        if len(self.marks) != self.pages:
            raise ValueError("GitHub's list has one mark per page it holds")
        if sum(mark.rows for mark in self.marks) != len(self.rows):
            raise ValueError("GitHub's list holds exactly the rows its marks count")
        return self

    def page_rows(self, number: int) -> tuple[PullFileRow, ...]:
        """The rows page *number* of GitHub's list gave, in order."""

        start = sum(mark.rows for mark in self.marks[: number - 1])
        return self.rows[start : start + self.marks[number - 1].rows]


def serialize_pull_files(listed: PullFileList) -> bytes:
    """Validate *listed* again and serialize it, refusing one past the read bound."""

    data = PullFileList.model_validate(listed.model_dump()).model_dump_json().encode("utf-8")
    if len(data) > MAX_PULL_FILES_BYTES:
        raise RecordTooLargeError(
            f"the list of changed files would be {len(data):,} bytes, more than "
            f"{MAX_PULL_FILES_BYTES:,}"
        )
    return data


def write_pull_files(home: Path, slug: str, listed: PullFileList) -> None:
    """Publish *listed* via Model 3 :class:`ProviderBlobStore`. Blocking; run off loop.

    Raises :class:`RecordTooLargeError`, or the home's ``PrivateStorageError``, an
    ``OSError``, or a catalog refusal when the cache cannot take it.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    data = serialize_pull_files(listed)
    # Progressive pages of one refresh share ``listed.generation``; mint a unique revision
    # per publication so route memos and ETags advance on every page.
    revision = f"{listed.generation}:{uuid.uuid4().hex[:8]}"
    catalog_blob_store(home, slug, source_label=listed.source).put(
        PULL_FILES_BLOB_KIND,
        str(listed.number),
        data,
        revision=revision,
        reader=listed.reader or "",
        observed_at=listed.fetched_at,
    )


def pull_files_stamp(home: Path, slug: str, number: int) -> BlobStamp | None:
    """Return ``(revision, blob_sha256, byte_size)`` of *number*'s cached file list."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    return catalog_blob_store(home, slug).read_stamp(PULL_FILES_BLOB_KIND, str(number))


def pull_files_stamps(home: Path, slug: str, numbers: Sequence[int]) -> dict[int, BlobStamp]:
    """Batch-read verified ``(revision, blob_sha256, byte_size)`` for *numbers* in one SQLite read."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    if not numbers:
        return {}
    stamps = catalog_blob_store(home, slug).read_stamps(
        PULL_FILES_BLOB_KIND, [str(number) for number in numbers]
    )
    return {number: stamps[str(number)] for number in numbers if str(number) in stamps}


def read_pull_files(
    home: Path, slug: str, number: int, *, shared: SharedEntryPolicy = "refuse"
) -> PullFileList | RecordAbsence:
    """The cached list of changed files, or why there is none. Blocking and bounded.

    The absences are a list of pull requests': ``schema_mismatch`` for another schema's, and
    ``unreadable`` for one too large, malformed, outside the model, failing SHA-256
    verification, or another pull request's; the next refresh replaces it either way.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    found = catalog_blob_store(home, slug).read_bytes(
        PULL_FILES_BLOB_KIND,
        str(number),
        max_bytes=MAX_PULL_FILES_BYTES,
        shared=shared,
    )
    if found.status == "missing":
        return "not_cached"
    if found.status != "ok" or found.data is None:
        return "unreadable"
    try:
        payload = json.loads(found.data)
    except ValueError:
        return "unreadable"
    if not isinstance(payload, dict) or payload.get("schema_version") != PULL_FILES_SCHEMA:
        return "schema_mismatch"
    try:
        listed = PullFileList.model_validate(payload)
    except ValidationError:
        return "unreadable"
    return listed if listed.number == number else "unreadable"


def write_files_refresh(
    home: Path, slug: str, number: int, stamp: PullRefreshStamp, *, persist: bool = True
) -> None:
    """Keep the outcome in ``pull_ops``, or only in memory before cache admission.

    ``persist=False`` attempts no directory creation or database write. The bounded
    fallback still reports the refusal and holds automatic retries; it cannot shorten
    an existing network rate-limit deadline.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import (
        NewerCatalogError,
        UnknownCatalogError,
        write_pull_op,
    )

    note_refresh_outcome(stamp)
    mem_key = _unwritten_key(home, slug, f"{FILES_REFRESH_OP_KIND}:{number}")
    if not persist:
        held = read_files_refresh(home, slug, number)
        if held is not None and rate_limit_holds(held, now=utc_now()):
            stamp = stamp.model_copy(
                update={"reset_at": max(held.reset_at or "", stamp.reset_at or "")}
            )
        _remember_unwritten(mem_key, stamp)
        return
    try:
        write_pull_op(home, slug, FILES_REFRESH_OP_KIND, number, stamp.model_dump_json())
    except (
        PrivateStorageError,
        OSError,
        sqlite3.Error,
        NewerCatalogError,
        UnknownCatalogError,
    ) as exc:
        log.debug("could not keep how the file list's refresh ended: %s", exc)
        _remember_unwritten(mem_key, stamp)
    else:
        _UNWRITTEN_STAMPS.pop(mem_key, None)


def read_files_refresh(home: Path, slug: str, number: int) -> PullRefreshStamp | None:
    """How the file list's last refresh ended, in any process, or ``None``. Blocking."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_pull_op

    mem_key = _unwritten_key(home, slug, f"{FILES_REFRESH_OP_KIND}:{number}")
    row = read_pull_op(home, slug, FILES_REFRESH_OP_KIND, number)
    durable = _parse_stamp_body(row.body) if row is not None else None
    candidates = [
        stamp
        for stamp in (
            _UNWRITTEN_STAMPS.get(mem_key),
            durable,
        )
        if stamp is not None
    ]
    holds = [stamp for stamp in candidates if rate_limit_holds(stamp, now=utc_now())]
    if not holds:
        return max(candidates, key=lambda stamp: stamp.at, default=None)
    # Outcome time and the provider's retry deadline are independent. Equal-second
    # outcomes keep the existing stronger-hold precedence; exact ties prefer memory.
    latest = max(candidates, key=lambda stamp: (stamp.at, stamp.reset_at or ""))
    return latest.model_copy(update={"reset_at": max(stamp.reset_at or "" for stamp in holds)})


def _remember_unwritten(key: str, stamp: PullRefreshStamp) -> None:
    # File lists are per pull request, and numbers are request text, so this is bounded:
    # the oldest is forgotten first, and its list's next automatic attempt is not held.
    if key not in _UNWRITTEN_STAMPS and len(_UNWRITTEN_STAMPS) >= _MAX_UNWRITTEN_STAMPS:
        _UNWRITTEN_STAMPS.pop(next(iter(_UNWRITTEN_STAMPS)))
    _UNWRITTEN_STAMPS[key] = stamp


__all__ = [
    "ETAG_PATTERN",
    "FILES_REFRESH_OP_KIND",
    "MAX_FILE_PAGES",
    "MAX_FILE_PATH_BYTES",
    "MAX_PULL_FILES",
    "MAX_PULL_FILES_BYTES",
    "MAX_ROW_ASSIGNEES",
    "MAX_ROW_LABEL_BYTES",
    "MAX_ROW_REF_BYTES",
    "MAX_ROW_TITLE_BYTES",
    "PULL_FILES_BLOB_KIND",
    "PULL_FILES_SCHEMA",
    "FilePageMark",
    "FileListSource",
    "FileStatus",
    "KnownHead",
    "ListedRepository",
    "LocalComparison",
    "PullFileList",
    "PullFileRow",
    "PullListRow",
    "PullRequestSummary",
    "is_bot_user",
    "non_negative_count",
    "normalize_author_association",
    "normalize_issue_state_reason",
    "normalize_review_decision",
    "parse_catalog_assignees",
    "parse_catalog_issue_type",
    "parse_catalog_labels",
    "parse_catalog_milestone",
    "parse_catalog_sub_issues",
    "parse_stamp",
    "project_pull_list_row",
    "pull_files_stamp",
    "pull_files_stamps",
    "rate_limit_holds",
    "read_files_refresh",
    "read_list_refresh",
    "read_pull_files",
    "refresh_is_due",
    "serialize_pull_files",
    "utc_now",
    "write_files_refresh",
    "write_list_refresh",
    "write_pull_files",
]
