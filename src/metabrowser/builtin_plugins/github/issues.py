"""Read a GitHub issue with ``gh api``, optionally enrich relationships, and keep its record.

:func:`refresh_issue` is the network job for one GitHub issue:

1. the active github.com account, via conditional ``gh api user`` (:func:`~.gh_lists.active_account`);
2. conditional REST reads of ``repos/<o>/<r>/issues/<n>`` and
   ``repos/<o>/<r>/issues/<n>/comments`` (100 per page up to :data:`MAX_ISSUE_RECORD_COMMENTS`),
   reusing previous parts on ``304``;
3. optional 1-point GraphQL enrichment (``IssueEnrichment``) for issue type, pinned state,
   edit/minimized metadata, parent/sub-issues, linked pull requests, and participants when
   not speculating (degrades cleanly on unsupported fields or partial failure without
   failing the record);
4. the account check again (discards if the active account switched mid-read);
5. atomic Model 3 :class:`~metabrowser.cache.provider_blobs.ProviderBlobStore` write and
   ``issue_ops`` refresh stamp + timing receipt.

Issues need no Git repository store, so mirrors and served checkouts run the exact same path.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from time import monotonic_ns
from typing import TYPE_CHECKING, Any, Final, Literal

from pydantic import ValidationError

from metabrowser import event_log
from metabrowser.builtin_plugins.github import gh_budget
from metabrowser.builtin_plugins.github.avatars import avatar_of
from metabrowser.builtin_plugins.github.checkout import claim_source
from metabrowser.builtin_plugins.github.gh import GhError, gh_graphql
from metabrowser.builtin_plugins.github.gh_lists import (
    READ_FAILURES,
    PageTooLargeError,
    PullDataError,
    UnreadableItemError,
    active_account,
    as_dict,
    asked_repository,
    cache_unwritable,
    get_response,
    login_of,
    newer_cache,
    read_list,
    readable_items,
    refresh_outcome_for_error,
    response_json,
    unconditional_304,
    unknown_cache,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.issue_catalog import read_issue_catalog
from metabrowser.builtin_plugins.github.issue_record import (
    API_PAGE_SIZE,
    ISSUE_RECORD_PROJECTION,
    ISSUE_RECORD_SCHEMA,
    MAX_BODY_BYTES,
    MAX_ISSUE_RECORD_COMMENTS,
    MAX_ISSUE_RECORD_LINKED_PRS,
    MAX_ISSUE_RECORD_SUB_ISSUES,
    MAX_LABELS,
    MAX_TITLE_BYTES,
    IssueDetail,
    IssueObservationSuperseded,
    IssueRecord,
    IssueRecordComment,
    IssueTruncation,
    SubIssueItem,
    fit_issue_record,
    issue_observation_key,
    read_issue_record,
    read_issue_refresh,
    write_issue_record,
    write_issue_refresh,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    UnknownCatalogError,
)
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    normalize_issue_state_reason,
    parse_catalog_issue_type,
)
from metabrowser.builtin_plugins.github.pull_record import (
    ActorSummary,
    PullLabel,
    PullRefreshStamp,
    PullRefreshTiming,
    RecordAbsence,
    RecordTooLargeError,
    actor_is_bot,
    collect_participants,
    cut_text,
    github_https_url,
    label_color,
    label_description,
    normalize_actor_list,
    normalize_association,
    normalize_milestone,
    normalize_reactions,
    valid_github_repo,
)
from metabrowser.builtin_plugins.github.refresh_metrics import begin_counting, finish_counting
from metabrowser.builtin_plugins.github.urls import parse_repository_url
from metabrowser.cache.locks import run_lock_section
from metabrowser.connectivity import is_manual_offline
from metabrowser.home import PrivateStorageError
from metabrowser.objects.common import (
    IssueState,
    IssueTypeSummary,
    LinkedEntityRef,
    derive_pull_request_state,
)

if TYPE_CHECKING:
    from metabrowser.cache.acquire import PublishedSource

log = logging.getLogger(__name__)

_SHORT_BYTES: Final = 1024
_TIMESTAMP_RE: Final = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
_ID_RE: Final = re.compile(r"^[1-9][0-9]{0,19}$")
_ENRICHMENT_MAX_BYTES: Final = 256 * 1024

_ISSUE_ENRICHMENT_QUERY: Final = """\
query IssueEnrichment($owner: String!, $name: String!, $number: Int!) {
  viewer { login }
  rateLimit { cost }
  repository(owner: $owner, name: $name) {
    id
    nameWithOwner
    issue(number: $number) {
      number
      isPinned
      lastEditedAt
      issueType { name color description }
      parent { number title state stateReason url }
      subIssuesSummary { total completed }
      subIssues(first: 50) { nodes { number title state stateReason url } }
      closedByPullRequestsReferences(first: 20) {
        nodes {
          number title state isDraft merged url
          repository { nameWithOwner }
        }
      }
      participants(first: 30) { nodes { __typename login avatar_url:avatarUrl(size:40) } }
      comments(first: 100) {
        nodes { fullDatabaseId lastEditedAt isMinimized minimizedReason }
      }
    }
  }
}
"""


def utc_now() -> datetime:
    """Clock seam for tests and transcripts."""

    return datetime.now(UTC)


def _owner_and_repo(published: PublishedSource | ListedRepository) -> tuple[str, str]:
    if isinstance(published, ListedRepository):
        return published.owner, published.repo
    parsed = parse_repository_url(published.source.normalized)
    if parsed is None:
        raise PullDataError(
            "not_github", f"{published.source.normalized} is not a GitHub repository"
        )
    return parsed


def _short(value: object) -> str | None:
    return cut_text(value, _SHORT_BYTES)[0] if isinstance(value, str) and value.strip() else None


def _url(value: object) -> str | None:
    return github_https_url(value)


def _stamp(value: object) -> str | None:
    return value if isinstance(value, str) and _TIMESTAMP_RE.fullmatch(value) else None


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _required_int(value: object) -> int:
    num = _int(value)
    if num is None:
        raise UnreadableItemError
    return num


def _text(value: object, limit: int = MAX_BODY_BYTES) -> tuple[str, bool]:
    return cut_text(value if isinstance(value, str) else "", limit)


def _label(value: object) -> PullLabel | None:
    label = as_dict(value)
    name = _short(label.get("name"))
    if name is None:
        return None
    return PullLabel(
        name=name,
        color=label_color(label.get("color")),
        description=label_description(_short(label.get("description"))),
    )


def _unreadable_issue() -> PullDataError:
    return PullDataError("gh_failed", "GitHub answered with an issue Metabrowser cannot read")


def _first_page(path: str) -> str:
    return f"{path}?per_page={API_PAGE_SIZE}&page=1"


def _issue_detail(value: object, number: int) -> IssueDetail:
    item = as_dict(value)
    if item.get("number") != number:
        raise UnreadableItemError
    if isinstance(item.get("pull_request"), dict):
        raise PullDataError(
            "is_pull_request",
            f"#{number} is a pull request, not an issue; open /pull/{number} instead",
        )
    raw_state = str(item.get("state") or "").lower()
    if raw_state not in ("open", "closed"):
        raise UnreadableItemError
    state: IssueState = "closed" if raw_state == "closed" else "open"
    body, body_cut = _text(item.get("body"))
    title, _cut = _text(item.get("title"), MAX_TITLE_BYTES)
    labels_raw = item.get("labels")
    listed: list[object] = labels_raw[:MAX_LABELS] if isinstance(labels_raw, list) else []  # pyright: ignore[reportUnknownVariableType]
    parsed_labels = [_label(label) for label in listed]
    user = item.get("user")
    closed_by = item.get("closed_by")
    comments_count = _int(item.get("comments"))
    sub_summary = item.get("sub_issues_summary")
    sub_total = _int(sub_summary.get("total")) if isinstance(sub_summary, dict) else None
    sub_completed = _int(sub_summary.get("completed")) if isinstance(sub_summary, dict) else None
    issue_type: IssueTypeSummary | None = parse_catalog_issue_type(item.get("type"))
    html_url = _url(item.get("html_url"))
    if html_url is None:
        raise UnreadableItemError
    return IssueDetail(
        number=number,
        title=title,
        body=body,
        body_truncated=body_cut,
        state=state,
        state_reason=normalize_issue_state_reason(item.get("state_reason")),
        labels=tuple(label for label in parsed_labels if label is not None),
        author=login_of(user),
        author_avatar_url=avatar_of(user),
        author_association=normalize_association(item.get("author_association")),
        author_is_bot=actor_is_bot(user),
        assignees=normalize_actor_list(item.get("assignees")),
        milestone=normalize_milestone(item.get("milestone")),
        issue_type=issue_type,
        reactions=normalize_reactions(item.get("reactions")),
        comments_count=comments_count if comments_count is not None and comments_count >= 0 else 0,
        locked=item.get("locked") is True,
        active_lock_reason=_short(item.get("active_lock_reason")),
        created_at=item["created_at"],
        updated_at=item["updated_at"],
        closed_at=_stamp(item.get("closed_at")),
        closed_by=login_of(closed_by),
        closed_by_avatar_url=avatar_of(closed_by),
        sub_issues_total=sub_total if sub_total is not None and sub_total >= 0 else 0,
        sub_issues_completed=(
            min(sub_completed, sub_total)
            if sub_completed is not None and sub_total is not None and sub_completed >= 0
            else 0
        ),
        html_url=html_url,
    )


def _issue_comment(value: object) -> IssueRecordComment:
    item = as_dict(value)
    body, cut = _text(item.get("body"))
    user = item.get("user")
    return IssueRecordComment(
        id=_required_int(item.get("id")),
        author=login_of(user),
        author_avatar_url=avatar_of(user),
        author_association=normalize_association(item.get("author_association")),
        author_is_bot=actor_is_bot(user),
        body=body,
        body_truncated=cut,
        reactions=normalize_reactions(item.get("reactions")),
        html_url=_url(item.get("html_url")),
        created_at=item["created_at"],
        updated_at=item["updated_at"],
    )


def _parse_sub_issue_item(raw: object) -> SubIssueItem | None:
    if not isinstance(raw, dict):
        return None
    number = _int(raw.get("number"))
    title_raw = raw.get("title")
    if number is None or number < 1 or not isinstance(title_raw, str):
        return None
    title, _ = _text(title_raw, MAX_TITLE_BYTES)
    raw_state = str(raw.get("state") or "OPEN").lower()
    state: IssueState = "closed" if raw_state == "closed" else "open"
    try:
        return SubIssueItem(
            number=number,
            title=title,
            state=state,
            state_reason=normalize_issue_state_reason(raw.get("stateReason")),
            html_url=_url(raw.get("url")),
        )
    except ValidationError:
        return None


def _parse_linked_prs(raw: object, *, same_repo: str) -> tuple[LinkedEntityRef, ...]:
    nodes: object = raw.get("nodes") if isinstance(raw, dict) else raw  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(nodes, list):
        return ()
    out: list[LinkedEntityRef] = []
    seen: set[tuple[str | None, int]] = set()
    for item in nodes:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(item, dict):
            continue
        num = _int(item.get("number"))
        title_raw = item.get("title")
        if num is None or num < 1 or not isinstance(title_raw, str):
            continue
        title, _ = _text(title_raw, MAX_TITLE_BYTES)
        repo_raw = item.get("repository")
        repo_name = _short(repo_raw.get("nameWithOwner")) if isinstance(repo_raw, dict) else None
        key = (repo_name.casefold() if repo_name else None, num)
        if key in seen:
            continue
        seen.add(key)
        is_same = repo_name is None or repo_name.casefold() == same_repo.casefold()
        if is_same:
            href: str | None = f"/pull/{num}"
        else:
            href = _url(item.get("url"))
            if href is None:
                safe_repo = valid_github_repo(repo_name)
                href = f"https://github.com/{safe_repo}/pull/{num}" if safe_repo else None
        if href is None:
            continue
        try:
            state = derive_pull_request_state(
                state=str(item.get("state") or "OPEN"),
                draft=item.get("isDraft") is True,
                merged=item.get("merged") is True,
            )
            out.append(
                LinkedEntityRef(
                    type="pull-request",
                    number=num,
                    title=title,
                    state=state,
                    href=href,
                    repository=None if is_same else repo_name,
                )
            )
        except (ValueError, ValidationError):
            continue
        if len(out) >= MAX_ISSUE_RECORD_LINKED_PRS:
            break
    return tuple(out)


async def _enrich_issue_graphql(
    owner: str,
    repo: str,
    number: int,
    *,
    reader: str,
    issue: IssueDetail,
    comments: tuple[IssueRecordComment, ...],
    repository_id: str | None = None,
) -> tuple[IssueDetail, tuple[IssueRecordComment, ...], bool]:
    """Best-effort 1-point GraphQL enrichment for relationships, edit/minimized state, and pinned."""

    try:
        data = await gh_graphql(
            _ISSUE_ENRICHMENT_QUERY,
            {"owner": owner, "name": repo, "number": number},
            max_bytes=_ENRICHMENT_MAX_BYTES,
            now=utc_now(),
        )
    except (GhError, TimeoutError, ValueError):
        return issue, comments, False

    try:
        viewer = login_of(as_dict(data.get("viewer")))
        if viewer is None or f"gh:{viewer}" != reader:
            return issue, comments, False
        repo_data = as_dict(data.get("repository"))
        if not asked_repository(repo_data, repository_id):
            return issue, comments, False
        raw_issue = repo_data.get("issue")
        if not isinstance(raw_issue, dict) or raw_issue.get("number") != number:
            return issue, comments, False

        issue_type = parse_catalog_issue_type(raw_issue.get("issueType")) or issue.issue_type
        parent_issue = _parse_sub_issue_item(raw_issue.get("parent"))
        sub_nodes_raw = raw_issue.get("subIssues")
        sub_nodes: object = (
            sub_nodes_raw.get("nodes") if isinstance(sub_nodes_raw, dict) else sub_nodes_raw
        )
        sub_issues: tuple[SubIssueItem, ...] = (
            tuple(
                parsed
                for raw_sub in sub_nodes[:MAX_ISSUE_RECORD_SUB_ISSUES]  # pyright: ignore[reportUnknownVariableType]
                if (parsed := _parse_sub_issue_item(raw_sub)) is not None
            )
            if isinstance(sub_nodes, list)
            else ()
        )
        sub_summary = raw_issue.get("subIssuesSummary")
        sub_total = _int(sub_summary.get("total")) if isinstance(sub_summary, dict) else None
        sub_completed = (
            _int(sub_summary.get("completed")) if isinstance(sub_summary, dict) else None
        )
        if sub_total is None or sub_total < 0:
            sub_total = max(issue.sub_issues_total, len(sub_issues))
        if sub_completed is None or sub_completed < 0:
            sub_completed = max(
                issue.sub_issues_completed,
                sum(1 for item in sub_issues if item.state == "closed"),
            )
        sub_completed = min(sub_completed, sub_total)
        linked_prs = _parse_linked_prs(
            raw_issue.get("closedByPullRequestsReferences"),
            same_repo=f"{owner}/{repo}",
        )
        gql_participants = normalize_actor_list(raw_issue.get("participants"))
        last_edited = _stamp(raw_issue.get("lastEditedAt"))
        pinned = raw_issue.get("isPinned") is True

        # Merge per-comment edit / minimized metadata by database ID.
        comment_meta_by_id: dict[int, tuple[str | None, bool, str | None]] = {}
        comments_raw = raw_issue.get("comments")
        comment_nodes = comments_raw.get("nodes") if isinstance(comments_raw, dict) else None
        if isinstance(comment_nodes, list):
            for raw_c in comment_nodes:  # pyright: ignore[reportUnknownVariableType]
                if not isinstance(raw_c, dict):
                    continue
                raw_id = raw_c.get("fullDatabaseId")
                if type(raw_id) is int and raw_id > 0:
                    cid: int | None = raw_id
                elif (
                    isinstance(raw_id, str)
                    and raw_id.isascii()
                    and raw_id.isdigit()
                    and _ID_RE.fullmatch(raw_id)
                ):
                    cid = int(raw_id)
                else:
                    cid = None
                if cid is None:
                    continue
                edited = _stamp(raw_c.get("lastEditedAt"))
                minimized = raw_c.get("isMinimized") is True
                reason = _short(raw_c.get("minimizedReason")) if minimized else None
                comment_meta_by_id[cid] = (edited, minimized, reason)

        enriched_comments = tuple(
            comment.model_copy(
                update={
                    "last_edited_at": comment_meta_by_id[comment.id][0],
                    "is_minimized": comment_meta_by_id[comment.id][1],
                    "minimized_reason": comment_meta_by_id[comment.id][2],
                }
            )
            if comment.id in comment_meta_by_id
            else comment
            for comment in comments
        )
        enriched_issue = issue.model_copy(
            update={
                "issue_type": issue_type,
                "pinned": pinned,
                "last_edited_at": last_edited,
                "parent_issue": parent_issue,
                "sub_issues": sub_issues,
                "sub_issues_total": sub_total,
                "sub_issues_completed": sub_completed,
                "linked_prs": linked_prs,
                "participants": gql_participants if gql_participants else issue.participants,
            }
        )
        return enriched_issue, enriched_comments, True
    except (*READ_FAILURES, ValueError):
        return issue, comments, False


async def _read_issue_api(
    owner: str,
    repo: str,
    number: int,
    *,
    previous: IssueRecord | None,
    reader: str,
    repository_id: str | None = None,
) -> IssueRecord:
    if previous is not None and previous.projection_version < ISSUE_RECORD_PROJECTION:
        previous = previous.model_copy(update={"etags": {}})
    base = f"repos/{owner}/{repo}"
    etags: dict[str, str] = {}
    issue_path = f"{base}/issues/{number}"
    issue_etag = previous.etags.get(issue_path) if previous is not None else None
    try:
        response = await get_response(issue_path, etag=issue_etag, now=utc_now())
    except PageTooLargeError as exc:
        raise _unreadable_issue() from exc
    if response.status == 304:
        if previous is None or issue_etag is None:
            raise unconditional_304()
        issue = previous.issue
        etags[issue_path] = issue_etag
        issue_reused = True
    else:
        try:
            issue = _issue_detail(response_json(response), number)
        except PullDataError:
            raise
        except READ_FAILURES as exc:
            raise _unreadable_issue() from exc
        if response.etag is not None:
            etags[issue_path] = response.etag
        issue_reused = False

    comments_path = f"{base}/issues/{number}/comments"
    comments_etag: str | None = None
    if (
        previous is not None
        and not previous.truncated.comments
        and len(previous.comments) < API_PAGE_SIZE
    ):
        comments_etag = previous.etags.get(_first_page(comments_path))
    listed = await read_list(
        comments_path,
        key=None,
        cap=MAX_ISSUE_RECORD_COMMENTS,
        etag=comments_etag,
        now=lambda: utc_now(),
    )
    if listed.etag is not None:
        etags[_first_page(comments_path)] = listed.etag
    if listed.items is None:
        assert previous is not None
        comments = previous.comments
        comments_incomplete = previous.truncated.comments
        comments_reused = True
    else:
        comments, dropped = readable_items(listed.items, _issue_comment)
        comments_incomplete = listed.incomplete or dropped
        comments_reused = False

    already_enriched = previous is not None and previous.enriched
    enriched_now = False
    if not gh_budget.speculating() and (
        not issue_reused or not comments_reused or not already_enriched
    ):
        issue, comments, enriched_now = await _enrich_issue_graphql(
            owner,
            repo,
            number,
            reader=reader,
            issue=issue,
            comments=comments,
            repository_id=repository_id,
        )
    enriched = enriched_now or (issue_reused and comments_reused and already_enriched)

    if not enriched_now and (not issue.participants or not comments_reused):
        participants = collect_participants(
            (
                *issue.participants,
                ActorSummary(
                    login=issue.author,
                    avatar_url=issue.author_avatar_url,
                    is_bot=issue.author_is_bot,
                )
                if issue.author
                else None,
                *issue.assignees,
                *(
                    ActorSummary(
                        login=comment.author,
                        avatar_url=comment.author_avatar_url,
                        is_bot=comment.author_is_bot,
                    )
                    for comment in comments
                    if comment.author
                ),
            )
        )
        issue = issue.model_copy(update={"participants": participants})

    return IssueRecord(
        schema_version=ISSUE_RECORD_SCHEMA,
        projection_version=ISSUE_RECORD_PROJECTION,
        source=f"https://github.com/{owner}/{repo}",
        number=number,
        fetched_at=utc_stamp(utc_now()),
        reader=reader,
        etags=etags,
        enriched=enriched,
        issue=issue,
        comments=comments,
        truncated=IssueTruncation(
            comments=comments_incomplete,
            text=previous is not None
            and previous.truncated.text
            and (issue_reused or comments_reused),
        ),
    )


def _keep_issue_stamp(
    published: PublishedSource | ListedRepository,
    number: int,
    fields: dict[str, Any],
    expected: IssueRecord | RecordAbsence,
    timing: PullRefreshTiming | None = None,
) -> None:
    try:
        stamp = PullRefreshStamp.model_validate(fields)
        write_issue_refresh(
            published.home, published.slug, number, stamp, expected=expected, timing=timing
        )
    except (
        PrivateStorageError,
        OSError,
        ValidationError,
        sqlite3.Error,
        NewerCatalogError,
        UnknownCatalogError,
    ) as exc:
        log.debug("could not keep how issue %s's refresh ended: %s", number, exc)


async def refresh_issue(
    published: PublishedSource | ListedRepository,
    number: int,
    *,
    adopt_current: bool = True,
) -> IssueRecord:
    """Read issue *number* from GitHub and persist its validated Model 3 record."""

    owner, repo = _owner_and_repo(published)
    cached: IssueRecord | RecordAbsence = "not_cached"
    try:
        if isinstance(published, ListedRepository):
            published = await claim_source(published)
        cached = await asyncio.to_thread(read_issue_record, published.home, published.slug, number)
        catalog_state = await asyncio.to_thread(read_issue_catalog, published.home, published.slug)
        expected_repository_id = catalog_state.repository_id if catalog_state is not None else None
        started_ns = monotonic_ns()
        answers, measurement = begin_counting()
        try:
            login = await active_account()
            reader = f"gh:{login}"
            previous = (
                cached if isinstance(cached, IssueRecord) and cached.reader == reader else None
            )
            record = await _read_issue_api(
                owner,
                repo,
                number,
                previous=previous,
                reader=reader,
                repository_id=expected_repository_id,
            )
            final_login = await active_account()
            if final_login != login:
                raise PullDataError(
                    "account_changed",
                    "the active gh account changed during the read, so what was read is "
                    "discarded; open it again",
                )
            try:
                final = fit_issue_record(record)
                written = await run_lock_section(
                    partial(
                        write_issue_record,
                        published.home,
                        published.slug,
                        final,
                        expected=cached,
                    )
                )
            except RecordTooLargeError as exc:
                raise PullDataError("record_too_large", str(exc)) from exc
            except NewerCatalogError as exc:
                raise newer_cache(
                    f"the record of issue #{number}",
                    str(exc),
                    source=f"https://github.com/{owner}/{repo}",
                    checkout=isinstance(published, ListedRepository) and published.checkout,
                ) from exc
            except UnknownCatalogError as exc:
                raise unknown_cache(
                    f"the record of issue #{number}",
                    str(exc),
                    source=f"https://github.com/{owner}/{repo}",
                    checkout=isinstance(published, ListedRepository) and published.checkout,
                ) from exc
            except (PrivateStorageError, OSError, sqlite3.Error) as exc:
                raise cache_unwritable(
                    f"the record of issue #{number}",
                    exc,
                    source=f"https://github.com/{owner}/{repo}",
                    checkout=isinstance(published, ListedRepository) and published.checkout,
                ) from exc
        finally:
            finish_counting(measurement)
            finished_at = utc_now()
            duration_ms = round((monotonic_ns() - started_ns) / 1_000_000)
            github = answers.snapshot()
            if github is not None:
                event_log.current().set(
                    provider="github_cli",
                    request_count=github.request_count,
                    response_body_bytes=github.response_body_bytes,
                    refresh_finished_at=finished_at.isoformat().replace("+00:00", "Z"),
                    refresh_duration_ms=duration_ms,
                )
    except IssueObservationSuperseded as exc:
        if adopt_current:
            return exc.current
        raise
    except PullDataError as exc:
        outcome = refresh_outcome_for_error(exc)
        if not (is_manual_offline() and outcome == "network_error"):
            stamp = {
                "outcome": outcome,
                "message": str(exc)[:1000],
                "reset_at": exc.reset_at,
                "at": utc_stamp(utc_now()),
            }
            await run_lock_section(partial(_keep_issue_stamp, published, number, stamp, cached))
        raise

    succeeded = {"outcome": "succeeded", "at": written.fetched_at}
    timing = (
        None
        if github is None
        else PullRefreshTiming(
            observation=issue_observation_key(written),
            finished_at=finished_at,
            duration_ms=duration_ms,
            github=github,
        )
    )
    await run_lock_section(
        partial(_keep_issue_stamp, published, number, succeeded, written, timing)
    )
    return written


type IssueProbeOutcome = Literal["unchanged", "changed", "behind"]


@dataclass(frozen=True, slots=True)
class IssueRecordSeen:
    """Conditional REST probe state for one issue."""

    updated_at: str
    etag: str


@dataclass(frozen=True, slots=True)
class IssueProbe:
    outcome: IssueProbeOutcome
    seen: IssueRecordSeen | None = None
    updated_at: str | None = None


async def probe_issue(
    published: PublishedSource | ListedRepository,
    record: IssueRecord,
    *,
    seen: IssueRecordSeen | None = None,
) -> IssueProbe:
    """Conditionally probe ``repos/<o>/<r>/issues/<n>`` for changes since *record*."""

    owner, repo = _owner_and_repo(published)
    path = f"repos/{owner}/{repo}/issues/{record.number}"
    etag = seen.etag if seen is not None else record.etags.get(path)
    try:
        response = await get_response(path, etag=etag, now=utc_now())
    except PageTooLargeError as exc:
        raise _unreadable_issue() from exc
    if response.status == 304:
        if seen is not None:
            updated_at = seen.updated_at
            found: IssueRecordSeen | None = seen
        elif etag is not None:
            updated_at = record.issue.updated_at
            found = IssueRecordSeen(updated_at, etag)
        else:
            raise unconditional_304()
    else:
        try:
            item = as_dict(response_json(response))
            updated_at = _stamp(item.get("updated_at"))
            if item.get("number") != record.number or updated_at is None:
                raise UnreadableItemError
        except READ_FAILURES as exc:
            raise _unreadable_issue() from exc
        found = IssueRecordSeen(updated_at, response.etag) if response.etag is not None else None
    if updated_at < record.issue.updated_at:
        return IssueProbe("behind", found, updated_at)
    if updated_at != record.issue.updated_at:
        return IssueProbe("changed", found, updated_at)
    return IssueProbe("unchanged", found, updated_at)


def last_issue_refresh(
    published: PublishedSource | ListedRepository, number: int
) -> PullRefreshStamp | None:
    """Read the last refresh outcome for issue *number*, strictly read-only."""

    return read_issue_refresh(published.home, published.slug, number)


__all__ = [
    "IssueProbe",
    "IssueProbeOutcome",
    "IssueRecordSeen",
    "last_issue_refresh",
    "probe_issue",
    "refresh_issue",
    "utc_now",
]
