"""Bounded GitHub Issue catalog rows, canonical ``IssueSummary`` projection, and refresh stamps.

Mirrors :mod:`.pull_list` for GitHub Issues while storing its refresh outcomes in
``repo_ops`` under ``issue_list_refresh:<name>``, strictly decoupled from pull-request
catalog refreshes and ``checkpoint.revision``.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Annotated, Any, Final

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from metabrowser.builtin_plugins.github import pull_list
from metabrowser.builtin_plugins.github.avatars import AvatarUrl
from metabrowser.builtin_plugins.github.pull_list import (
    MAX_ROW_ASSIGNEES,
    MAX_ROW_TITLE_BYTES,
    PullNumber,
    rate_limit_holds,
)
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_LABELS,
    MAX_PULL_REFRESH_BYTES,
    Login,
    PullRefreshStamp,
    Timestamp,
    note_refresh_outcome,
    parse_refresh_stamp_json,
)
from metabrowser.cache.paths import PullListName
from metabrowser.home import PrivateStorageError
from metabrowser.objects.common import (
    Actor,
    AuthorAssociation,
    IssueState,
    IssueStateReason,
    IssueTypeSummary,
    Label,
    MilestoneSummary,
    ObjectHeader,
    ObjectTypeToken,
    SubIssuesSummary,
    UtcTimestamp,
)

log = logging.getLogger(__name__)

_UNWRITTEN_ISSUE_STAMPS: dict[str, PullRefreshStamp] = {}
_MAX_UNWRITTEN_ISSUE_STAMPS: Final = 64


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IssueListRow(_Model):
    """One GitHub issue as the Issues catalog stores it."""

    number: PullNumber
    title: Annotated[str, StringConstraints(max_length=MAX_ROW_TITLE_BYTES)]
    state: IssueState
    state_reason: IssueStateReason | None = None
    author: Login | None = None
    author_avatar_url: AvatarUrl = None
    author_is_bot: bool = False
    author_association: AuthorAssociation | None = None
    created_at: Timestamp
    updated_at: Timestamp
    closed_at: Timestamp | None = None
    labels: tuple[Label, ...] = Field(default=(), max_length=MAX_LABELS)
    assignees: tuple[Actor, ...] = Field(default=(), max_length=MAX_ROW_ASSIGNEES)
    milestone: MilestoneSummary | None = None
    issue_type: IssueTypeSummary | None = None
    comments_count: int = Field(default=0, ge=0)
    reactions_count: int = Field(default=0, ge=0)
    sub_issues: SubIssuesSummary | None = None
    locked: bool = False
    pinned: bool = False


class IssueSummary(ObjectHeader):
    """Canonical ``issue`` object summary served by ``/api/plugin/github/issues``."""

    type: ObjectTypeToken = Field(default="issue", pattern=r"^issue$")
    number: PullNumber
    state: IssueState
    state_reason: IssueStateReason | None = None
    created_at: UtcTimestamp
    closed_at: UtcTimestamp | None = None
    labels: tuple[Label, ...] = ()
    assignees: tuple[Actor, ...] = ()
    milestone: MilestoneSummary | None = None
    issue_type: IssueTypeSummary | None = None
    comments_count: int = Field(default=0, ge=0)
    reactions_count: int = Field(default=0, ge=0)
    sub_issues: SubIssuesSummary | None = None
    locked: bool = False
    pinned: bool = False
    author_association: AuthorAssociation | None = None


def project_issue_list_row(row: IssueListRow) -> dict[str, Any]:
    """Project one cached :class:`IssueListRow` to a canonical ``issue`` object summary.

    Constructs the exact wire representation validated by :class:`IssueSummary` without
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
    issue_type = (
        None
        if row.issue_type is None
        else {
            "name": row.issue_type.name,
            "color": row.issue_type.color,
            "description": row.issue_type.description,
        }
    )
    sub_issues = (
        None
        if row.sub_issues is None
        else {
            "total": row.sub_issues.total,
            "completed": row.sub_issues.completed,
            "percent_completed": row.sub_issues.percent_completed,
        }
    )
    return {
        "type": "issue",
        "id": str(row.number),
        "href": f"/issue/{row.number}",
        "title": row.title,
        "updated_at": row.updated_at,
        "actor": actor,
        "number": row.number,
        "state": row.state,
        "state_reason": row.state_reason,
        "created_at": row.created_at,
        "closed_at": row.closed_at,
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
        "issue_type": issue_type,
        "comments_count": row.comments_count,
        "reactions_count": row.reactions_count,
        "sub_issues": sub_issues,
        "locked": row.locked,
        "pinned": row.pinned,
        "author_association": row.author_association,
    }


def _issue_list_refresh_op_key(name: PullListName) -> str:
    return f"issue_list_refresh:{name}"


#: Where how the Issues catalog's last refresh ended is kept: its jobs write each outcome
#: for the list ``all`` (``issue_list_refresh.py``), as the Pulls catalog's do.
ISSUE_LIST_REFRESH_ALL_KEY: Final = _issue_list_refresh_op_key("all")


def _unwritten_key(home: Path, slug: str, label: str) -> str:
    return f"{home}\0{slug}\0{label}"


def _clear_unwritten_for_source(home: str, slug: str) -> None:
    prefix = f"{home}\0{slug}\0"
    for key in [k for k in _UNWRITTEN_ISSUE_STAMPS if k.startswith(prefix)]:
        _UNWRITTEN_ISSUE_STAMPS.pop(key, None)


def _parse_stamp_body(body: str) -> PullRefreshStamp | None:
    if len(body.encode("utf-8")) > MAX_PULL_REFRESH_BYTES:
        return None
    try:
        return parse_refresh_stamp_json(body)
    except ValueError:
        return None


def _merge_stamps(
    memory: PullRefreshStamp | None, durable: PullRefreshStamp | None
) -> PullRefreshStamp | None:
    candidates = [stamp for stamp in (memory, durable) if stamp is not None]
    holds = [stamp for stamp in candidates if rate_limit_holds(stamp, now=pull_list.utc_now())]
    return (
        max(holds, key=lambda stamp: stamp.reset_at or "")
        if holds
        else max(candidates, key=lambda stamp: stamp.at, default=None)
    )


def _preserves_hold(held: PullRefreshStamp | None, incoming: PullRefreshStamp) -> bool:
    return (
        held is not None
        and rate_limit_holds(held, now=pull_list.utc_now())
        and (incoming.reset_at is None or incoming.reset_at <= (held.reset_at or ""))
    )


def _remember_unwritten(key: str, stamp: PullRefreshStamp) -> None:
    if (
        key not in _UNWRITTEN_ISSUE_STAMPS
        and len(_UNWRITTEN_ISSUE_STAMPS) >= _MAX_UNWRITTEN_ISSUE_STAMPS
    ):
        _UNWRITTEN_ISSUE_STAMPS.pop(next(iter(_UNWRITTEN_ISSUE_STAMPS)))
    _UNWRITTEN_ISSUE_STAMPS[key] = stamp


def write_issue_list_refresh(
    home: Path,
    slug: str,
    name: PullListName,
    stamp: PullRefreshStamp,
    *,
    persist: bool = True,
) -> None:
    """Keep how the Issues list refresh ended in ``repo_ops``. Blocking; run off the loop."""
    from metabrowser.builtin_plugins.github.pull_catalog import (
        NewerCatalogError,
        OpRow,
        UnknownCatalogError,
        update_repo_op,
    )

    note_refresh_outcome(stamp)
    op_key = _issue_list_refresh_op_key(name)
    mem_key = _unwritten_key(home, slug, op_key)
    if persist:
        stamp_body = stamp.model_dump_json()

        def update(_db: sqlite3.Connection, held_row: OpRow | None) -> tuple[str | None, bool]:
            durable = _parse_stamp_body(held_row.body) if held_row is not None else None
            held = _merge_stamps(_UNWRITTEN_ISSUE_STAMPS.get(mem_key), durable)
            if _preserves_hold(held, stamp):
                return None, False
            return stamp_body, True

        try:
            _, wrote = update_repo_op(home, slug, op_key, update)
            if wrote:
                _UNWRITTEN_ISSUE_STAMPS.pop(mem_key, None)
            return
        except (
            PrivateStorageError,
            OSError,
            sqlite3.Error,
            NewerCatalogError,
            UnknownCatalogError,
        ) as exc:
            log.debug("could not keep how the issue list refresh ended: %s", exc)
    held = read_issue_list_refresh(home, slug, name)
    _remember_unwritten(
        mem_key,
        held if held is not None and _preserves_hold(held, stamp) else stamp,
    )


def read_issue_list_refresh(home: Path, slug: str, name: PullListName) -> PullRefreshStamp | None:
    """How the Issues list's last refresh ended, in any process, or ``None``. Blocking."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_repo_op

    op_key = _issue_list_refresh_op_key(name)
    row = read_repo_op(home, slug, op_key)
    durable = _parse_stamp_body(row.body) if row is not None else None
    return _merge_stamps(_UNWRITTEN_ISSUE_STAMPS.get(_unwritten_key(home, slug, op_key)), durable)


__all__ = [
    "ISSUE_LIST_REFRESH_ALL_KEY",
    "IssueListRow",
    "IssueSummary",
    "project_issue_list_row",
    "read_issue_list_refresh",
    "write_issue_list_refresh",
]
