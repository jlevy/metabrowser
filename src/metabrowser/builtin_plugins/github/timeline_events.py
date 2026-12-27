"""Shared GitHub Conversation timeline event models and GraphQL parsers.

Used by both :mod:`.pull_timeline` (``GET /api/plugin/github/pull-timeline`` and
``POST /api/plugin/github/pull-timeline-refresh``) and :mod:`.issue_timeline`
(``POST /api/plugin/github/issue-timeline``) so Pull Request and
Issue conversations render one consistent event vocabulary across labels, assignments,
milestones, renames, lifecycle transitions, cross-references, commit references, branch
mutations, review requests, locks, sub-issues, and comment edit/minimized metadata.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from metabrowser.builtin_plugins.github.avatars import AvatarUrl, avatar_of
from metabrowser.builtin_plugins.github.gh_lists import as_dict, login_of
from metabrowser.builtin_plugins.github.pull_record import (
    GitHubUrl,
    Login,
    PullLabel,
    Short,
    Timestamp,
    cut_text,
    github_https_url,
    label_color,
    label_description,
    valid_github_repo,
)
from metabrowser.objects.common import (
    IssueStateReason,
    LinkedEntityRef,
    derive_pull_request_state,
)

MAX_SUBJECT_BYTES: Final = 240
MAX_SHORT_TEXT_BYTES: Final = 512
_SHA_RE: Final = re.compile(r"^[0-9a-f]{40}$")
_ID_RE: Final = re.compile(r"^[1-9][0-9]{0,19}$")
_VALID_STATE_REASONS: Final[dict[str, IssueStateReason]] = {
    "COMPLETED": "completed",
    "NOT_PLANNED": "not_planned",
    "REOPENED": "reopened",
    "DUPLICATE": "duplicate",
}

PULL_TIMELINE_ITEM_TYPES: Final = (
    "PULL_REQUEST_COMMIT, ISSUE_COMMENT, PULL_REQUEST_REVIEW, "
    "CLOSED_EVENT, REOPENED_EVENT, MERGED_EVENT, "
    "CONVERT_TO_DRAFT_EVENT, READY_FOR_REVIEW_EVENT, "
    "LABELED_EVENT, UNLABELED_EVENT, ASSIGNED_EVENT, UNASSIGNED_EVENT, "
    "MILESTONED_EVENT, DEMILESTONED_EVENT, RENAMED_TITLE_EVENT, "
    "BASE_REF_CHANGED_EVENT, HEAD_REF_FORCE_PUSHED_EVENT, HEAD_REF_DELETED_EVENT, "
    "REVIEW_REQUESTED_EVENT, REVIEW_REQUEST_REMOVED_EVENT, REVIEW_DISMISSED_EVENT, "
    "CROSS_REFERENCED_EVENT, REFERENCED_EVENT, CONNECTED_EVENT, DISCONNECTED_EVENT, "
    "LOCKED_EVENT, UNLOCKED_EVENT, AUTO_MERGE_ENABLED_EVENT, AUTO_MERGE_DISABLED_EVENT"
)

ISSUE_TIMELINE_ITEM_TYPES: Final = (
    "ISSUE_COMMENT, CLOSED_EVENT, REOPENED_EVENT, "
    "LABELED_EVENT, UNLABELED_EVENT, ASSIGNED_EVENT, UNASSIGNED_EVENT, "
    "MILESTONED_EVENT, DEMILESTONED_EVENT, RENAMED_TITLE_EVENT, "
    "CROSS_REFERENCED_EVENT, REFERENCED_EVENT, CONNECTED_EVENT, DISCONNECTED_EVENT, "
    "LOCKED_EVENT, UNLOCKED_EVENT, PINNED_EVENT, UNPINNED_EVENT, "
    "ISSUE_TYPE_ADDED_EVENT, ISSUE_TYPE_CHANGED_EVENT, ISSUE_TYPE_REMOVED_EVENT, "
    "SUB_ISSUE_ADDED_EVENT, SUB_ISSUE_REMOVED_EVENT, "
    "PARENT_ISSUE_ADDED_EVENT, PARENT_ISSUE_REMOVED_EVENT"
)

SHARED_TIMELINE_NODES_FRAGMENT: Final = """
          __typename
          ... on IssueComment { fullDatabaseId lastEditedAt isMinimized minimizedReason }
          ... on ClosedEvent {
            id createdAt stateReason
            actor { __typename login avatar_url:avatarUrl(size:40) }
            closer { __typename ... on Commit { oid } ... on PullRequest { number title url state isDraft merged repository { nameWithOwner } } }
          }
          ... on ReopenedEvent {
            id createdAt stateReason
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on LabeledEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            label { name color description }
          }
          ... on UnlabeledEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            label { name color description }
          }
          ... on AssignedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            assignee { __typename ... on User { login avatar_url:avatarUrl(size:40) } ... on Bot { login avatar_url:avatarUrl(size:40) } ... on Mannequin { login avatar_url:avatarUrl(size:40) } }
          }
          ... on UnassignedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            assignee { __typename ... on User { login avatar_url:avatarUrl(size:40) } ... on Bot { login avatar_url:avatarUrl(size:40) } ... on Mannequin { login avatar_url:avatarUrl(size:40) } }
          }
          ... on MilestonedEvent {
            id createdAt milestoneTitle
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on DemilestonedEvent {
            id createdAt milestoneTitle
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on RenamedTitleEvent {
            id createdAt previousTitle currentTitle
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on CrossReferencedEvent {
            id createdAt willCloseTarget
            actor { __typename login avatar_url:avatarUrl(size:40) }
            source {
              __typename
              ... on PullRequest { number title state isDraft merged url repository { nameWithOwner } }
              ... on Issue { number title state stateReason url repository { nameWithOwner } }
            }
          }
          ... on ReferencedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            commit { oid messageHeadline url }
            commitRepository { nameWithOwner }
          }
          ... on ConnectedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            subject {
              __typename
              ... on PullRequest { number title state isDraft merged url repository { nameWithOwner } }
              ... on Issue { number title state stateReason url repository { nameWithOwner } }
            }
          }
          ... on DisconnectedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            subject {
              __typename
              ... on PullRequest { number title state isDraft merged url repository { nameWithOwner } }
              ... on Issue { number title state stateReason url repository { nameWithOwner } }
            }
          }
          ... on LockedEvent {
            id createdAt lockReason
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on UnlockedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
"""

PULL_ONLY_TIMELINE_NODES_FRAGMENT: Final = """
          ... on PullRequestCommit {
            commit {
              oid messageHeadline committedDate
              author { user { login avatar_url:avatarUrl(size:40) } name }
              statusCheckRollup { state }
            }
          }
          ... on PullRequestReview { fullDatabaseId state lastEditedAt isMinimized minimizedReason }
          ... on MergedEvent {
            id createdAt mergeRefName
            actor { __typename login avatar_url:avatarUrl(size:40) }
            commit { oid }
          }
          ... on ConvertToDraftEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on ReadyForReviewEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on BaseRefChangedEvent {
            id createdAt previousRefName currentRefName
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on HeadRefForcePushedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            beforeCommit { oid }
            afterCommit { oid }
            ref { name }
          }
          ... on HeadRefDeletedEvent {
            id createdAt headRefName
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on ReviewRequestedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            requestedReviewer {
              __typename
              ... on User { login avatar_url:avatarUrl(size:40) }
              ... on Bot { login avatar_url:avatarUrl(size:40) }
              ... on Team { name slug }
            }
          }
          ... on ReviewRequestRemovedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            requestedReviewer {
              __typename
              ... on User { login avatar_url:avatarUrl(size:40) }
              ... on Bot { login avatar_url:avatarUrl(size:40) }
              ... on Team { name slug }
            }
          }
          ... on ReviewDismissedEvent {
            id createdAt dismissalMessage
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on AutoMergeEnabledEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on AutoMergeDisabledEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
"""

ISSUE_ONLY_TIMELINE_NODES_FRAGMENT: Final = """
          ... on PinnedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on UnpinnedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
          }
          ... on IssueTypeAddedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            issueType { name }
          }
          ... on IssueTypeChangedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            prevIssueType { name }
            issueType { name }
          }
          ... on IssueTypeRemovedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            issueType { name }
          }
          ... on SubIssueAddedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            subIssue { number title state stateReason url }
          }
          ... on SubIssueRemovedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            subIssue { number title state stateReason url }
          }
          ... on ParentIssueAddedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            parent { number title state stateReason url }
          }
          ... on ParentIssueRemovedEvent {
            id createdAt
            actor { __typename login avatar_url:avatarUrl(size:40) }
            parent { number title state stateReason url }
          }
"""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


type _Oid = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
type _NumericId = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,19}$")]
type _EventId = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class TimelineCommitEvent(_Model):
    kind: Literal["commit"] = "commit"
    oid: _Oid
    subject: Annotated[str, StringConstraints(max_length=MAX_SUBJECT_BYTES)]
    committed_at: Timestamp | None
    author: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    author_avatar_url: AvatarUrl = Field(default=None, exclude_if=lambda value: value is None)
    status_state: Short | None = Field(default=None, exclude_if=lambda value: value is None)


class TimelineDiscussionEvent(_Model):
    kind: Literal["comment", "review"]
    id: _NumericId


class TimelineLifecycleEvent(_Model):
    kind: Literal[
        "closed",
        "reopened",
        "merged",
        "convert_to_draft",
        "ready_for_review",
        "locked",
        "unlocked",
        "pinned",
        "unpinned",
        "auto_merge_enabled",
        "auto_merge_disabled",
    ]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    state_reason: IssueStateReason | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    commit_oid: _Oid | None = Field(default=None, exclude_if=lambda value: value is None)
    merge_ref_name: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    lock_reason: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    closer_number: int | None = Field(default=None, exclude_if=lambda value: value is None)
    closer_title: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    closer_url: GitHubUrl | None = Field(default=None, exclude_if=lambda value: value is None)
    closer_repository: Short | None = Field(default=None, exclude_if=lambda value: value is None)


class TimelineLabelEvent(_Model):
    kind: Literal["labeled", "unlabeled"]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    label: PullLabel


class TimelineAssignEvent(_Model):
    kind: Literal["assigned", "unassigned"]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    assignee: Login | None = None
    assignee_avatar_url: AvatarUrl = None


class TimelineMilestoneEvent(_Model):
    kind: Literal["milestoned", "demilestoned"]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    milestone_title: Short


class TimelineRenameEvent(_Model):
    kind: Literal["renamed"] = "renamed"
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    previous_title: Short
    current_title: Short


class TimelineRefEvent(_Model):
    kind: Literal["base_ref_changed", "head_ref_force_pushed", "head_ref_deleted"]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    ref_name: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    previous_ref_name: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    current_ref_name: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    before_oid: _Oid | None = Field(default=None, exclude_if=lambda value: value is None)
    after_oid: _Oid | None = Field(default=None, exclude_if=lambda value: value is None)


class TimelineReviewRequestEvent(_Model):
    kind: Literal["review_requested", "review_request_removed", "review_dismissed"]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    requested_reviewer: Login | None = Field(default=None, exclude_if=lambda value: value is None)
    requested_reviewer_avatar_url: AvatarUrl = Field(
        default=None, exclude_if=lambda value: value is None
    )
    requested_team: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    dismissal_message: Short | None = Field(default=None, exclude_if=lambda value: value is None)


class TimelineCrossRefEvent(_Model):
    kind: Literal["cross_referenced", "connected", "disconnected"]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    source_kind: Literal["pull", "issue"]
    source_number: int = Field(ge=1)
    source_title: Short
    source_state: Short
    source_state_reason: IssueStateReason | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    source_repository: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    source_url: GitHubUrl | None = Field(default=None, exclude_if=lambda value: value is None)
    will_close_target: bool = Field(default=False, exclude_if=lambda value: not value)


class TimelineCommitRefEvent(_Model):
    kind: Literal["referenced"] = "referenced"
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    commit_oid: _Oid
    commit_message: Short = ""
    commit_repository: Short | None = Field(default=None, exclude_if=lambda value: value is None)
    commit_url: GitHubUrl | None = Field(default=None, exclude_if=lambda value: value is None)


class TimelineIssueTypeEvent(_Model):
    kind: Literal["issue_type_added", "issue_type_changed", "issue_type_removed"]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    issue_type_name: Short
    prev_issue_type_name: Short | None = Field(default=None, exclude_if=lambda value: value is None)


class TimelineSubIssueEvent(_Model):
    kind: Literal[
        "sub_issue_added",
        "sub_issue_removed",
        "parent_issue_added",
        "parent_issue_removed",
    ]
    id: _EventId
    actor: Login | None = None
    actor_avatar_url: AvatarUrl = None
    created_at: Timestamp | None = None
    subject_number: int = Field(ge=1)
    subject_title: Short
    subject_state: Short
    subject_state_reason: IssueStateReason | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    subject_url: GitHubUrl | None = Field(default=None, exclude_if=lambda value: value is None)


type TimelineEvent = Annotated[
    TimelineCommitEvent
    | TimelineDiscussionEvent
    | TimelineLifecycleEvent
    | TimelineLabelEvent
    | TimelineAssignEvent
    | TimelineMilestoneEvent
    | TimelineRenameEvent
    | TimelineRefEvent
    | TimelineReviewRequestEvent
    | TimelineCrossRefEvent
    | TimelineCommitRefEvent
    | TimelineIssueTypeEvent
    | TimelineSubIssueEvent,
    Field(discriminator="kind"),
]


class ReviewThreadState(_Model):
    """Resolution metadata for one pull-request review comment thread."""

    root_comment_id: _NumericId
    is_resolved: bool
    is_outdated: bool = False
    resolved_by: Login | None = None
    resolved_by_avatar_url: AvatarUrl = None


class CommentEnrichment(_Model):
    """GraphQL-only edit and moderation metadata for one comment or review."""

    last_edited_at: Timestamp | None = Field(default=None, exclude_if=lambda value: value is None)
    is_minimized: bool = Field(default=False, exclude_if=lambda value: not value)
    minimized_reason: Short | None = Field(default=None, exclude_if=lambda value: value is None)


def _short_str(value: object, limit: int = MAX_SHORT_TEXT_BYTES) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return cut_text(stripped, limit)[0]


def _https_url(value: object) -> str | None:
    return github_https_url(value)


def _oid(value: object) -> str | None:
    return value if isinstance(value, str) and _SHA_RE.fullmatch(value) else None


def _stamp(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    if len(value) == 20 and value.endswith("Z") and value[10] == "T":
        return value
    return None


def _numeric_id(value: object) -> str | None:
    if type(value) is int and value > 0:
        text = str(value)
        return text if _ID_RE.fullmatch(text) else None
    if isinstance(value, str) and _ID_RE.fullmatch(value):
        return value
    return None


def _event_id(node: dict[str, Any], fallback_prefix: str) -> str:
    raw = node.get("id")
    if isinstance(raw, str) and 1 <= len(raw) <= 128:
        return raw
    created = _stamp(node.get("createdAt")) or "0"
    return f"{fallback_prefix}:{created}"[:128]


def _state_reason(value: object) -> IssueStateReason | None:
    if isinstance(value, str):
        return _VALID_STATE_REASONS.get(value.strip().upper())
    return None


def _actor_fields(node: dict[str, Any]) -> tuple[str | None, str | None]:
    actor = node.get("actor")
    if not isinstance(actor, dict):
        return None, None
    login = login_of(actor)
    avatar = avatar_of(actor)
    return login, avatar


def _parse_entity_node(
    raw: object,
) -> (
    tuple[
        Literal["pull", "issue"],
        int,
        str,
        str,
        IssueStateReason | None,
        str | None,
        str | None,
    ]
    | None
):
    if not isinstance(raw, dict):
        return None
    typename = raw.get("__typename")
    number = raw.get("number")
    title = _short_str(raw.get("title"), MAX_SUBJECT_BYTES)
    if type(number) is not int or number < 1 or title is None:
        return None
    repo_raw = raw.get("repository")
    repo_name = _short_str(repo_raw.get("nameWithOwner")) if isinstance(repo_raw, dict) else None
    url = _https_url(raw.get("url"))
    if typename == "PullRequest":
        raw_state = str(raw.get("state") or "OPEN")
        try:
            state = derive_pull_request_state(
                state=raw_state,
                draft=raw.get("isDraft") is True,
                merged=raw.get("merged") is True,
            )
        except ValueError:
            state = "open"
        return ("pull", number, title, state, None, repo_name, url)
    if typename == "Issue":
        raw_state = str(raw.get("state") or "OPEN").lower()
        state = "closed" if raw_state == "closed" else "open"
        reason = _state_reason(raw.get("stateReason"))
        return ("issue", number, title, state, reason, repo_name, url)
    return None


def timeline_event_key(event: TimelineEvent) -> tuple[str, str]:
    """Deduplication key for one timeline event across pages."""

    if isinstance(event, TimelineCommitEvent):
        return ("commit", event.oid)
    return (event.kind, event.id)


def parse_timeline_node(
    raw: object,
    *,
    comment_meta: dict[str, CommentEnrichment] | None = None,
    strict_unknown: bool = False,
    same_repo: str | None = None,
) -> TimelineEvent | None:
    """Parse one GraphQL timeline node into a typed :data:`TimelineEvent`, or ``None``."""

    if raw is None:
        return None
    node = as_dict(raw)
    typename = node.get("__typename")
    if not isinstance(typename, str):
        if strict_unknown:
            raise ValueError("invalid timeline event")
        return None

    if typename == "PullRequestCommit":
        commit = as_dict(node["commit"])
        subject = commit["messageHeadline"]
        if not isinstance(subject, str):
            raise ValueError("invalid commit subject")
        subject, _ = cut_text(subject, MAX_SUBJECT_BYTES)
        author_obj = commit.get("author")
        author_login: str | None = None
        author_avatar: str | None = None
        if isinstance(author_obj, dict):
            user_obj = author_obj.get("user")
            if isinstance(user_obj, dict):
                author_login = login_of(user_obj)
                author_avatar = avatar_of(user_obj)
            if author_login is None:
                author_login = _short_str(author_obj.get("name"), 128)
        rollup = commit.get("statusCheckRollup")
        raw_state = _short_str(rollup.get("state"), 32) if isinstance(rollup, dict) else None
        status_state = raw_state.lower() if raw_state is not None else None
        return TimelineCommitEvent(
            oid=commit["oid"],
            subject=subject.partition("\n")[0],
            committed_at=_stamp(commit.get("committedDate")),
            author=author_login,
            author_avatar_url=author_avatar,
            status_state=status_state,
        )

    if typename == "PullRequestReview" and node.get("state") == "PENDING":
        return None

    if typename in ("IssueComment", "PullRequestReview"):
        ident = _numeric_id(node.get("fullDatabaseId"))
        if ident is None:
            raise ValueError("invalid timeline discussion id")
        kind: Literal["comment", "review"] = "comment" if typename == "IssueComment" else "review"
        if comment_meta is not None:
            last_edited = _stamp(node.get("lastEditedAt"))
            minimized = node.get("isMinimized") is True
            min_reason = _short_str(node.get("minimizedReason"), 128) if minimized else None
            if last_edited is not None or minimized:
                comment_meta[f"{kind}:{ident}"] = CommentEnrichment(
                    last_edited_at=last_edited,
                    is_minimized=minimized,
                    minimized_reason=min_reason,
                )
        return TimelineDiscussionEvent(kind=kind, id=ident)

    actor, actor_avatar = _actor_fields(node)
    created_at = _stamp(node.get("createdAt"))
    eid = _event_id(node, typename)

    try:
        if typename == "ClosedEvent":
            closer = node.get("closer")
            commit_oid: str | None = None
            closer_number: int | None = None
            closer_title: str | None = None
            closer_url: str | None = None
            closer_repository: str | None = None
            if isinstance(closer, dict):
                if closer.get("__typename") == "Commit":
                    commit_oid = _oid(closer.get("oid"))
                elif closer.get("__typename") == "PullRequest":
                    num = closer.get("number")
                    if type(num) is int and num >= 1:
                        closer_number = num
                    closer_title = _short_str(closer.get("title"), MAX_SUBJECT_BYTES)
                    closer_url = _https_url(closer.get("url"))
                    closer_repo_raw = closer.get("repository")
                    closer_repo = (
                        _short_str(closer_repo_raw.get("nameWithOwner"), 256)
                        if isinstance(closer_repo_raw, dict)
                        else None
                    )
                    is_same = closer_repo is None or (
                        same_repo is not None and closer_repo.casefold() == same_repo.casefold()
                    )
                    if not is_same:
                        closer_repository = closer_repo
                        if closer_url is None and closer_number is not None:
                            safe_repo = valid_github_repo(closer_repo)
                            if safe_repo is not None:
                                closer_url = f"https://github.com/{safe_repo}/pull/{closer_number}"
            return TimelineLifecycleEvent(
                kind="closed",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                state_reason=_state_reason(node.get("stateReason")),
                commit_oid=commit_oid,
                closer_number=closer_number,
                closer_title=closer_title,
                closer_url=closer_url,
                closer_repository=closer_repository,
            )

        if typename == "ReopenedEvent":
            return TimelineLifecycleEvent(
                kind="reopened",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                state_reason=_state_reason(node.get("stateReason")),
            )

        if typename == "MergedEvent":
            commit_raw = node.get("commit")
            return TimelineLifecycleEvent(
                kind="merged",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                commit_oid=_oid(commit_raw.get("oid")) if isinstance(commit_raw, dict) else None,
                merge_ref_name=_short_str(node.get("mergeRefName"), 256),
            )

        simple_lifecycle: dict[
            str,
            Literal[
                "convert_to_draft",
                "ready_for_review",
                "locked",
                "unlocked",
                "pinned",
                "unpinned",
                "auto_merge_enabled",
                "auto_merge_disabled",
            ],
        ] = {
            "ConvertToDraftEvent": "convert_to_draft",
            "ReadyForReviewEvent": "ready_for_review",
            "LockedEvent": "locked",
            "UnlockedEvent": "unlocked",
            "PinnedEvent": "pinned",
            "UnpinnedEvent": "unpinned",
            "AutoMergeEnabledEvent": "auto_merge_enabled",
            "AutoMergeDisabledEvent": "auto_merge_disabled",
        }
        if typename in simple_lifecycle:
            return TimelineLifecycleEvent(
                kind=simple_lifecycle[typename],
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                lock_reason=_short_str(node.get("lockReason"), 128)
                if typename == "LockedEvent"
                else None,
            )

        if typename in ("LabeledEvent", "UnlabeledEvent"):
            raw_label = node.get("label")
            if not isinstance(raw_label, dict):
                return None
            name = _short_str(raw_label.get("name"), 256)
            if name is None:
                return None
            return TimelineLabelEvent(
                kind="labeled" if typename == "LabeledEvent" else "unlabeled",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                label=PullLabel(
                    name=name,
                    color=label_color(raw_label.get("color")),
                    description=label_description(_short_str(raw_label.get("description"), 512)),
                ),
            )

        if typename in ("AssignedEvent", "UnassignedEvent"):
            raw_assignee = node.get("assignee")
            return TimelineAssignEvent(
                kind="assigned" if typename == "AssignedEvent" else "unassigned",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                assignee=login_of(raw_assignee) if isinstance(raw_assignee, dict) else None,
                assignee_avatar_url=avatar_of(raw_assignee)
                if isinstance(raw_assignee, dict)
                else None,
            )

        if typename in ("MilestonedEvent", "DemilestonedEvent"):
            title = _short_str(node.get("milestoneTitle"), 256)
            if title is None:
                return None
            return TimelineMilestoneEvent(
                kind="milestoned" if typename == "MilestonedEvent" else "demilestoned",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                milestone_title=title,
            )

        if typename == "RenamedTitleEvent":
            prev_title = _short_str(node.get("previousTitle"), MAX_SUBJECT_BYTES)
            curr_title = _short_str(node.get("currentTitle"), MAX_SUBJECT_BYTES)
            if prev_title is None or curr_title is None:
                return None
            return TimelineRenameEvent(
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                previous_title=prev_title,
                current_title=curr_title,
            )

        if typename == "BaseRefChangedEvent":
            return TimelineRefEvent(
                kind="base_ref_changed",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                previous_ref_name=_short_str(node.get("previousRefName"), 256),
                current_ref_name=_short_str(node.get("currentRefName"), 256),
            )

        if typename == "HeadRefForcePushedEvent":
            before_raw = node.get("beforeCommit")
            after_raw = node.get("afterCommit")
            ref_raw = node.get("ref")
            return TimelineRefEvent(
                kind="head_ref_force_pushed",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                ref_name=_short_str(ref_raw.get("name"), 256)
                if isinstance(ref_raw, dict)
                else None,
                before_oid=_oid(before_raw.get("oid")) if isinstance(before_raw, dict) else None,
                after_oid=_oid(after_raw.get("oid")) if isinstance(after_raw, dict) else None,
            )

        if typename == "HeadRefDeletedEvent":
            return TimelineRefEvent(
                kind="head_ref_deleted",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                ref_name=_short_str(node.get("headRefName"), 256),
            )

        if typename in ("ReviewRequestedEvent", "ReviewRequestRemovedEvent"):
            raw_rev = node.get("requestedReviewer")
            req_login: str | None = None
            req_avatar: str | None = None
            req_team: str | None = None
            if isinstance(raw_rev, dict):
                if raw_rev.get("__typename") == "Team":
                    req_team = _short_str(raw_rev.get("name") or raw_rev.get("slug"), 256)
                else:
                    req_login = login_of(raw_rev)
                    req_avatar = avatar_of(raw_rev)
            return TimelineReviewRequestEvent(
                kind="review_requested"
                if typename == "ReviewRequestedEvent"
                else "review_request_removed",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                requested_reviewer=req_login,
                requested_reviewer_avatar_url=req_avatar,
                requested_team=req_team,
            )

        if typename == "ReviewDismissedEvent":
            return TimelineReviewRequestEvent(
                kind="review_dismissed",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                dismissal_message=_short_str(node.get("dismissalMessage"), MAX_SUBJECT_BYTES),
            )

        if typename == "CrossReferencedEvent":
            parsed = _parse_entity_node(node.get("source"))
            if parsed is None:
                return None
            src_kind, src_num, src_title, src_state, src_reason, src_repo, src_url = parsed
            return TimelineCrossRefEvent(
                kind="cross_referenced",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                source_kind=src_kind,
                source_number=src_num,
                source_title=src_title,
                source_state=src_state,
                source_state_reason=src_reason,
                source_repository=src_repo,
                source_url=src_url,
                will_close_target=node.get("willCloseTarget") is True,
            )

        if typename in ("ConnectedEvent", "DisconnectedEvent"):
            parsed = _parse_entity_node(node.get("subject"))
            if parsed is None:
                return None
            src_kind, src_num, src_title, src_state, src_reason, src_repo, src_url = parsed
            return TimelineCrossRefEvent(
                kind="connected" if typename == "ConnectedEvent" else "disconnected",
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                source_kind=src_kind,
                source_number=src_num,
                source_title=src_title,
                source_state=src_state,
                source_state_reason=src_reason,
                source_repository=src_repo,
                source_url=src_url,
            )

        if typename == "ReferencedEvent":
            commit_raw = node.get("commit")
            if not isinstance(commit_raw, dict):
                return None
            oid = _oid(commit_raw.get("oid"))
            if oid is None:
                return None
            repo_raw = node.get("commitRepository")
            return TimelineCommitRefEvent(
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                commit_oid=oid,
                commit_message=_short_str(commit_raw.get("messageHeadline"), MAX_SUBJECT_BYTES)
                or "",
                commit_repository=_short_str(repo_raw.get("nameWithOwner"), 256)
                if isinstance(repo_raw, dict)
                else None,
                commit_url=_https_url(commit_raw.get("url")),
            )

        if typename in ("IssueTypeAddedEvent", "IssueTypeChangedEvent", "IssueTypeRemovedEvent"):
            raw_type = node.get("issueType")
            type_name = (
                _short_str(raw_type.get("name"), 128) if isinstance(raw_type, dict) else None
            )
            if type_name is None:
                return None
            prev_raw = node.get("prevIssueType")
            prev_name = (
                _short_str(prev_raw.get("name"), 128) if isinstance(prev_raw, dict) else None
            )
            type_kind: Literal["issue_type_added", "issue_type_changed", "issue_type_removed"] = (
                "issue_type_added"
                if typename == "IssueTypeAddedEvent"
                else "issue_type_changed"
                if typename == "IssueTypeChangedEvent"
                else "issue_type_removed"
            )
            return TimelineIssueTypeEvent(
                kind=type_kind,
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                issue_type_name=type_name,
                prev_issue_type_name=prev_name,
            )

        if typename in (
            "SubIssueAddedEvent",
            "SubIssueRemovedEvent",
            "ParentIssueAddedEvent",
            "ParentIssueRemovedEvent",
        ):
            subj_raw = node.get("subIssue") if "SubIssue" in typename else node.get("parent")
            if not isinstance(subj_raw, dict):
                return None
            num = subj_raw.get("number")
            title = _short_str(subj_raw.get("title"), MAX_SUBJECT_BYTES)
            if type(num) is not int or num < 1 or title is None:
                return None
            raw_state = str(subj_raw.get("state") or "OPEN").lower()
            sub_kind: Literal[
                "sub_issue_added",
                "sub_issue_removed",
                "parent_issue_added",
                "parent_issue_removed",
            ] = (
                "sub_issue_added"
                if typename == "SubIssueAddedEvent"
                else "sub_issue_removed"
                if typename == "SubIssueRemovedEvent"
                else "parent_issue_added"
                if typename == "ParentIssueAddedEvent"
                else "parent_issue_removed"
            )
            return TimelineSubIssueEvent(
                kind=sub_kind,
                id=eid,
                actor=actor,
                actor_avatar_url=actor_avatar,
                created_at=created_at,
                subject_number=num,
                subject_title=title,
                subject_state="closed" if raw_state == "closed" else "open",
                subject_state_reason=_state_reason(subj_raw.get("stateReason")),
                subject_url=_https_url(subj_raw.get("url")),
            )
    except ValidationError:
        return None

    if strict_unknown:
        raise ValueError(f"invalid timeline event: {typename}")
    return None


def parse_review_threads(raw: object) -> tuple[ReviewThreadState, ...]:
    """Parse GraphQL ``reviewThreads { nodes { ... } }`` into :class:`ReviewThreadState`."""

    nodes: object = raw.get("nodes") if isinstance(raw, dict) else raw  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(nodes, list):
        return ()
    out: list[ReviewThreadState] = []
    seen: set[str] = set()
    for item in nodes:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(item, dict):
            continue
        comments = item.get("comments")
        comment_nodes = comments.get("nodes") if isinstance(comments, dict) else None
        if not isinstance(comment_nodes, list) or not comment_nodes:
            continue
        first = comment_nodes[0]
        if not isinstance(first, dict):
            continue
        root_id = _numeric_id(first.get("fullDatabaseId"))
        if root_id is None or root_id in seen:
            continue
        seen.add(root_id)
        resolved_by_raw = item.get("resolvedBy")
        try:
            out.append(
                ReviewThreadState(
                    root_comment_id=root_id,
                    is_resolved=item.get("isResolved") is True,
                    is_outdated=item.get("isOutdated") is True,
                    resolved_by=login_of(resolved_by_raw)
                    if isinstance(resolved_by_raw, dict)
                    else None,
                    resolved_by_avatar_url=avatar_of(resolved_by_raw)
                    if isinstance(resolved_by_raw, dict)
                    else None,
                )
            )
        except ValidationError:
            continue
    return tuple(out)


def parse_closing_issues(raw: object, *, same_repo: str) -> tuple[LinkedEntityRef, ...]:
    """Parse GraphQL ``closingIssuesReferences`` into :class:`LinkedEntityRef` items."""

    nodes: object = raw.get("nodes") if isinstance(raw, dict) else raw  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(nodes, list):
        return ()
    out: list[LinkedEntityRef] = []
    seen: set[tuple[str | None, int]] = set()
    for item in nodes:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(item, dict):
            continue
        num = item.get("number")
        title = _short_str(item.get("title"), MAX_SUBJECT_BYTES)
        if type(num) is not int or num < 1 or title is None:
            continue
        repo_raw = item.get("repository")
        repo_name = (
            _short_str(repo_raw.get("nameWithOwner"), 256) if isinstance(repo_raw, dict) else None
        )
        key = (repo_name.casefold() if repo_name else None, num)
        if key in seen:
            continue
        seen.add(key)
        is_same = repo_name is None or repo_name.casefold() == same_repo.casefold()
        if is_same:
            href: str | None = f"/issue/{num}"
        else:
            href = _https_url(item.get("url"))
            if href is None:
                safe_repo = valid_github_repo(repo_name)
                href = f"https://github.com/{safe_repo}/issues/{num}" if safe_repo else None
        if href is None:
            continue
        raw_state = str(item.get("state") or "OPEN").lower()
        try:
            out.append(
                LinkedEntityRef(
                    type="issue",
                    number=num,
                    title=title,
                    state="closed" if raw_state == "closed" else "open",
                    state_reason=_state_reason(item.get("stateReason")),
                    href=href,
                    repository=None if is_same else repo_name,
                )
            )
        except ValidationError:
            continue
    return tuple(out)


__all__ = [
    "ISSUE_ONLY_TIMELINE_NODES_FRAGMENT",
    "ISSUE_TIMELINE_ITEM_TYPES",
    "MAX_SUBJECT_BYTES",
    "PULL_ONLY_TIMELINE_NODES_FRAGMENT",
    "PULL_TIMELINE_ITEM_TYPES",
    "SHARED_TIMELINE_NODES_FRAGMENT",
    "CommentEnrichment",
    "ReviewThreadState",
    "TimelineAssignEvent",
    "TimelineCommitEvent",
    "TimelineCommitRefEvent",
    "TimelineCrossRefEvent",
    "TimelineDiscussionEvent",
    "TimelineEvent",
    "TimelineIssueTypeEvent",
    "TimelineLabelEvent",
    "TimelineLifecycleEvent",
    "TimelineMilestoneEvent",
    "TimelineRefEvent",
    "TimelineRenameEvent",
    "TimelineReviewRequestEvent",
    "TimelineSubIssueEvent",
    "parse_closing_issues",
    "parse_review_threads",
    "parse_timeline_node",
    "timeline_event_key",
]
