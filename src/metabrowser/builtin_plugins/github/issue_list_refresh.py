"""Resumable GitHub Issues catalog backfill and incremental delta scan.

Mirrors :mod:`.pull_list_refresh` while keeping its checkpoint, rows, and refresh timing
strictly decoupled from pull-request refreshes. Syncs every open issue plus a bounded
newest-first window of closed issues (:data:`MAX_BACKFILL_ISSUES`); older closed issues
open on demand through ``/issue/<n>``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from time import monotonic_ns
from typing import Any, Final, Literal

from metabrowser import event_log
from metabrowser.builtin_plugins.github import (
    gh_budget,
    gh_lanes,
    issue_catalog,
    pull_catalog,
    pull_list,
)
from metabrowser.builtin_plugins.github.avatars import avatar_of
from metabrowser.builtin_plugins.github.catalog_wait import CatalogBusyError, as_a_write
from metabrowser.builtin_plugins.github.checkout import claim_source
from metabrowser.builtin_plugins.github.gh import (
    GhCursorError,
    GhError,
    GhServerError,
    gh_graphql,
    reuse_verified_account,
)
from metabrowser.builtin_plugins.github.gh_lists import (
    READ_FAILURES,
    PullDataError,
    active_account,
    as_dict,
    cache_unwritable,
    login_of,
    newer_cache,
    readable_items,
    refresh_outcome_for_error,
    unknown_cache,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.issue_catalog import (
    ISSUE_CATALOG_PROJECTION,
    IssueCatalogState,
    publish_issue_page,
    read_issue_catalog,
    write_issue_catalog_refresh_timing,
)
from metabrowser.builtin_plugins.github.issue_list import (
    IssueListRow,
    read_issue_list_refresh,
    write_issue_list_refresh,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    PAGE_SIZE,
    CatalogRefreshTiming,
    CatalogUnusableError,
    NewerCatalogError,
    UnknownCatalogError,
    bear_store,
    catalog_refusal,
    failure_line,
    upgrade_catalog,
)
from metabrowser.builtin_plugins.github.pull_list import (
    MAX_ROW_TITLE_BYTES,
    ListedRepository,
    is_bot_user,
    non_negative_count,
    normalize_author_association,
    normalize_issue_state_reason,
    parse_catalog_assignees,
    parse_catalog_issue_type,
    parse_catalog_labels,
    parse_catalog_milestone,
    parse_catalog_sub_issues,
    rate_limit_holds,
)
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp, cut_escaped
from metabrowser.builtin_plugins.github.refresh_metrics import begin_counting, finish_counting
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER, PULL_LIST_NAMES, PullListName
from metabrowser.connectivity import is_manual_offline
from metabrowser.home import PrivateStorageError
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S

log = logging.getLogger(__name__)
_MAX_RATE_HOLD_S: Final = 15 * 60
_LIST: Final = "the issue list"

# Settled decision ID-2 (2026-12-24): always sync all open issues, plus a bounded
# newest-first window of closed issues so repositories with tens of thousands of historical
# issues do not exhaust GraphQL quota. Measured 2026-12-24 on jlevy/metabrowser: 100 issue
# rows cost 2 GraphQL points, so 2,000 closed issues cost at most 40 points once per epoch.
MAX_BACKFILL_ISSUES: Final = 2_000

_QUERY = """query IssuesCatalog($owner:String!,$name:String!,$cursor:String) {
  viewer { login }
  rateLimit { cost }
  repository(owner:$owner,name:$name) {
    id
    hasIssuesEnabled
    all:issues(first:1) { totalCount }
    open:issues(first:1,states:OPEN) { totalCount }
    closed:issues(first:1,states:CLOSED) { totalCount }
    latest:issues(first:1,orderBy:{field:UPDATED_AT,direction:DESC}) { nodes { updatedAt } }
    PREFIX_HEAD
    page:issues(first:100,after:$cursor,orderBy:{field:ORDER,direction:DESC} FILTER) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title state stateReason locked
        createdAt updatedAt closedAt
        authorAssociation
        author { __typename login avatar_url:avatarUrl(size:40) }
        labels(first:100) { nodes { name color description } pageInfo { hasNextPage } }
        assignees(first:10) { nodes { __typename login avatar_url:avatarUrl(size:40) } }
        milestone { number title state dueOn }
        issueType { name color description }
        subIssuesSummary { total completed percentCompleted }
        comments { totalCount }
        reactions { totalCount }
      }
    }
  }
}"""
_FILTERS: Final[dict[PullListName, str]] = {
    "all": "",
    "open": ",states:OPEN",
    "closed": ",states:CLOSED",
}
_PREFIX_HEAD: Final = (
    "prefixHead:issues(first:1,orderBy:{field:UPDATED_AT,direction:DESC} FILTER)"
    " { nodes { number updatedAt } }"
)


def _row(value: object) -> tuple[IssueListRow, bool]:
    """Build one validated :class:`IssueListRow` from a normalized item mapping."""
    item = as_dict(value)
    raw_title = item.get("title")
    title, title_cut = cut_escaped(
        raw_title if isinstance(raw_title, str) else "", MAX_ROW_TITLE_BYTES
    )
    labels, labels_cut = parse_catalog_labels(item.get("labels"))
    user = item.get("user")
    comments_raw = item.get("comments_count")
    if comments_raw is None:
        comments_raw = item.get("comments")
    reactions_raw = item.get("reactions_count")
    if reactions_raw is None:
        reactions_raw = item.get("reactions")
    row = IssueListRow(
        number=item["number"],
        title=title,
        state=item["state"],
        state_reason=normalize_issue_state_reason(item.get("state_reason")),
        author=login_of(user),
        author_avatar_url=avatar_of(user),
        author_is_bot=is_bot_user(user),
        author_association=normalize_author_association(item.get("author_association")),
        created_at=item["created_at"],
        updated_at=item["updated_at"],
        closed_at=item.get("closed_at"),
        labels=labels,
        assignees=parse_catalog_assignees(item.get("assignees")),
        milestone=parse_catalog_milestone(item.get("milestone")),
        issue_type=parse_catalog_issue_type(item.get("issue_type")),
        comments_count=non_negative_count(comments_raw),
        reactions_count=non_negative_count(reactions_raw),
        sub_issues=parse_catalog_sub_issues(item.get("sub_issues")),
        locked=item.get("locked") is True,
        pinned=item.get("pinned") is True,
    )
    return row, title_cut or labels_cut


def _rows(values: Sequence[object]) -> tuple[tuple[IssueListRow, ...], bool]:
    cut_any = False

    def build(value: object) -> IssueListRow:
        nonlocal cut_any
        row, cut = _row(value)
        cut_any = cut_any or cut
        return row

    rows, dropped = readable_items(values, build)
    return rows, dropped or cut_any


@dataclass(frozen=True, slots=True)
class IssueCatalogPage:
    repository_id: str
    has_issues_enabled: bool
    rows: tuple[IssueListRow, ...]
    totals: dict[str, int]
    cursor: str | None
    done: bool
    latest: str | None
    prefix_head: tuple[str, int] | None
    truncated: bool


def _graph_row(value: object) -> dict[str, Any]:
    raw = as_dict(value)
    state = raw["state"]
    if state not in {"OPEN", "CLOSED"}:
        raise ValueError("invalid issue state")
    return {
        "number": raw["number"],
        "title": raw["title"],
        "state": "open" if state == "OPEN" else "closed",
        "state_reason": raw.get("stateReason"),
        "locked": raw.get("locked") is True,
        "pinned": False,
        "created_at": raw["createdAt"],
        "updated_at": raw["updatedAt"],
        "closed_at": raw.get("closedAt"),
        "user": raw.get("author"),
        "author_association": raw.get("authorAssociation"),
        "labels": raw.get("labels"),
        "assignees": raw.get("assignees"),
        "milestone": raw.get("milestone"),
        "issue_type": raw.get("issueType"),
        "sub_issues": raw.get("subIssuesSummary"),
        "comments_count": raw.get("comments"),
        "reactions_count": raw.get("reactions"),
    }


async def _read_page(
    repository: ListedRepository,
    name: PullListName,
    cursor: str | None,
    *,
    login: str,
    updated: bool = False,
    backfill: bool = False,
) -> IssueCatalogPage:
    foreground = not updated and not backfill
    # Only closed-issue backfill uses CREATED_AT (via ``state.backfill_cursor``); open-issue
    # continuation shares ``state.cursors["open"]`` with the foreground open scan, so both
    # MUST query in UPDATED_AT order to keep GraphQL cursors valid across >target open issues.
    order_field = "CREATED_AT" if (backfill and name == "closed") else "UPDATED_AT"
    query = (
        _QUERY.replace("PREFIX_HEAD", _PREFIX_HEAD if foreground else "")
        .replace("ORDER", order_field)
        .replace("FILTER", _FILTERS[name])
    )
    if foreground:
        query = query.replace("query IssuesCatalog(", "query IssuesCatalogActivity(", 1)
    try:
        data = await gh_graphql(
            query,
            {
                "owner": repository.owner,
                "name": repository.repo,
                "cursor": cursor,
            },
            now=pull_list.utc_now(),
        )
    except GhCursorError:
        raise
    except GhError as exc:
        message = (
            "GitHub has no readable repository here"
            if exc.state == "not_found_or_private"
            else str(exc)
        )
        raise PullDataError(
            refresh_outcome_for_error(exc),
            message,
            reset_at=exc.reset_at,
            connectivity_recorded=exc.connectivity_recorded,
        ) from exc
    try:
        if as_dict(data["viewer"])["login"] != login:
            raise PullDataError("account_changed", "the active gh account changed during the read")
        raw = data["repository"]
        if raw is None:
            raise PullDataError("not_found_or_private", "GitHub has no readable repository here")
        repo = as_dict(raw)
        repository_id = repo["id"]
        if not isinstance(repository_id, str) or not 1 <= len(repository_id) <= 256:
            raise ValueError("invalid repository identity")
        raw_enabled = repo.get("hasIssuesEnabled")
        has_issues_enabled = True if raw_enabled is None else bool(raw_enabled)
        if raw_enabled is not None and type(raw_enabled) is not bool:
            raise ValueError("invalid hasIssuesEnabled flag")
        totals = {key: as_dict(repo[key])["totalCount"] for key in _FILTERS}
        if any(type(value) is not int or value < 0 for value in totals.values()):
            raise ValueError("invalid repository count")
        page = as_dict(repo["page"])
        values = page["nodes"]
        if not isinstance(values, list) or len(values) > PAGE_SIZE:
            raise ValueError("invalid metadata page")
        rows, truncated = _rows([_graph_row(value) for value in values])
        if len(rows) != len(values):
            raise ValueError("unreadable issue metadata row")
        info = as_dict(page["pageInfo"])
        more = info["hasNextPage"]
        following = info["endCursor"]
        if not isinstance(more, bool) or (
            following is not None
            and (not isinstance(following, str) or not 1 <= len(following) <= 1024)
        ):
            raise ValueError("invalid metadata cursor")
        if more and (not rows or following is None or following == cursor):
            raise ValueError("metadata cursor did not advance")
        latest_rows = as_dict(repo["latest"])["nodes"]
        latest = as_dict(latest_rows[0])["updatedAt"] if latest_rows else None
        if latest is not None:
            pull_list.parse_stamp(latest)
        prefix_head = None
        if foreground:
            prefix_rows = as_dict(repo["prefixHead"])["nodes"]
            if prefix_rows:
                head = as_dict(prefix_rows[0])
                number, stamp = head["number"], head["updatedAt"]
                if type(number) is not int or not 1 <= number <= MAX_PULL_REQUEST_NUMBER:
                    raise ValueError("invalid issue activity prefix head")
                pull_list.parse_stamp(stamp)
                prefix_head = (stamp, number)
        return IssueCatalogPage(
            repository_id=repository_id,
            has_issues_enabled=has_issues_enabled,
            rows=rows,
            totals=totals,
            cursor=following,
            done=not more,
            latest=latest,
            prefix_head=prefix_head,
            truncated=truncated,
        )
    except (*READ_FAILURES, ValueError, IndexError) as exc:
        raise PullDataError(
            "gh_failed", "GitHub answered with an unreadable issue metadata page"
        ) from exc


def prefix_wanted(state: IssueCatalogState, name: PullListName, target: int) -> bool:
    """Whether *name*'s first *target* rows asked by a reader are not all cached."""
    if not state.has_issues_enabled:
        return False
    cap = state.totals[name]
    if name == "closed":
        cap = min(cap, MAX_BACKFILL_ISSUES)
    return (
        not state.done["all"]
        and not state.done[name]
        and min(state.covered[name], state.cached[name]) < min(target, cap)
    )


def backfill_admitted() -> bool:
    """Whether GitHub's GraphQL budget admits background Issues backfill work."""
    return gh_budget.admission(("graphql",), now=pull_list.utc_now(), speculative=True).admitted


def _next_scan(
    state: IssueCatalogState | None, name: PullListName, target: int
) -> tuple[Literal["all", "open", "closed", "updated"] | None, bool]:
    """Return ``(scan, is_backfill)`` for the next Issues page to fetch."""
    if state is None:
        return name, False
    if not state.has_issues_enabled:
        if pull_list.utc_now() - pull_list.parse_stamp(state.fetched_at) > timedelta(
            seconds=FRESHNESS_WINDOW_S
        ):
            return "updated", False
        return None, False
    if state.delta_started or (
        pull_list.utc_now() - pull_list.parse_stamp(state.fetched_at)
        > timedelta(seconds=FRESHNESS_WINDOW_S)
    ):
        return "updated", False
    if prefix_wanted(state, name, target):
        return name, False
    # Always finish syncing all open issues before starting bounded closed-issue backfill.
    if not state.done["open"]:
        return "open", True
    if not state.done["all"] and not state.done["closed"]:
        return "closed", True
    return None, False


async def _at_catalog[T](repository: ListedRepository, step: Callable[[], T]) -> T:
    """:func:`.pull_list_refresh._at_catalog`, for the list of issues."""
    try:
        return await as_a_write(step)
    except NewerCatalogError as exc:
        raise newer_cache(
            _LIST, str(exc), source=repository.source, checkout=repository.checkout
        ) from exc
    except UnknownCatalogError as exc:
        raise unknown_cache(
            _LIST, str(exc), source=repository.source, checkout=repository.checkout
        ) from exc
    except (
        PrivateStorageError,
        OSError,
        sqlite3.Error,
        CatalogUnusableError,
        CatalogBusyError,
    ) as exc:
        log.warning(
            "the issue catalog of %s could not be written: %s",
            repository.source,
            failure_line(exc),
        )
        raise cache_unwritable(
            _LIST, exc, source=repository.source, checkout=repository.checkout
        ) from exc


async def _publish(
    repository: ListedRepository,
    previous: IssueCatalogState | None,
    proposed: IssueCatalogState,
    rows: tuple[IssueListRow, ...],
    *,
    clear_rows: bool = False,
) -> bool:
    return await _at_catalog(
        repository,
        partial(publish_issue_page, repository, previous, proposed, rows, clear_rows=clear_rows),
    )


async def _stop_at_kept_catalog(repository: ListedRepository) -> None:
    refusal = await _at_catalog(
        repository, partial(catalog_refusal, repository.home, repository.slug)
    )
    if refusal is None:
        return
    kind, why = refusal
    refuse = newer_cache if kind == "newer" else unknown_cache
    raise refuse(_LIST, why, source=repository.source, checkout=repository.checkout)


def _rate_limit_retry_at(now: datetime, previous: PullRefreshStamp | None) -> str:
    delay = FRESHNESS_WINDOW_S
    if previous is not None and previous.outcome == "rate_limited" and previous.reset_at:
        reset = pull_list.parse_stamp(previous.reset_at)
        if 0 <= (now - reset).total_seconds() <= FRESHNESS_WINDOW_S:
            previous_delay = (reset - pull_list.parse_stamp(previous.at)).total_seconds()
            delay = min(_MAX_RATE_HOLD_S, max(delay, 2 * previous_delay))
    deadline = now + timedelta(seconds=delay)
    if deadline.microsecond:
        deadline += timedelta(seconds=1)
    return utc_stamp(deadline)


async def refresh_issue_list(
    repository: ListedRepository,
    name: PullListName,
    *,
    target: int = 500,
    slot: contextlib.AbstractAsyncContextManager[None] | None = None,
    demand: Callable[[], tuple[PullListName, int]] | None = None,
    retry: bool = False,
    take_retry: Callable[[], bool] | None = None,
) -> IssueCatalogState:
    """Warm the requested Issues prefix, sync all open issues, then backfill bounded closed issues."""
    started_ns = monotonic_ns()
    answers, measurement = begin_counting()
    published_epoch: str | None = None
    published_pages = 0
    reader: str | None = None
    last_refresh: PullRefreshStamp | None = None
    source_claimed = False
    state: IssueCatalogState | None = None
    try:
        repository = await claim_source(repository)
        source_claimed = True
        await _at_catalog(repository, partial(bear_store, repository))
        await _stop_at_kept_catalog(repository)
        await _at_catalog(repository, partial(upgrade_catalog, repository))
        initial_retry = retry or (take_retry() if take_retry else False)
        if initial_retry:
            login = await active_account()
            retry = True
        else:
            with reuse_verified_account(now=pull_list.utc_now()):
                login = await active_account()
        reader = f"gh:{login}"
        restarted: set[tuple[str, bool]] = set()
        activity_restarted: set[PullListName] = set()
        activity_deferred: set[PullListName] = set()
        asked_lane = gh_lanes.current_lane()
        delta_asked = False
        while True:
            previous = await _at_catalog(
                repository, partial(read_issue_catalog, repository.home, repository.slug)
            )
            state = (
                previous
                if previous is not None
                and previous.reader == reader
                and previous.source == repository.source
                else None
            )
            if state is not None and state.projection_version < ISSUE_CATALOG_PROJECTION:
                upgraded = state.model_copy(
                    update={
                        "projection_version": ISSUE_CATALOG_PROJECTION,
                        "backfill_cursor": None,
                        "backfill_capped": False,
                        "done": dict.fromkeys(PULL_LIST_NAMES, False),
                        "cursors": dict.fromkeys(PULL_LIST_NAMES),
                        "covered": dict.fromkeys(PULL_LIST_NAMES, 0),
                    }
                )
                await _publish(repository, previous, upgraded, ())
                continue
            selected, wanted = demand() if demand else (name, target)
            force = take_retry() if take_retry else False
            asked = (retry or force) and state is not None
            scan, backfill = ("updated", False) if asked else _next_scan(state, selected, wanted)
            retry = False
            if scan is None:
                break
            updated = scan == "updated"
            if updated:
                delta_asked = asked or (delta_asked and state is not None and state.delta_started)
            lane: gh_lanes.Lane = (
                "background" if backfill or (updated and not delta_asked) else asked_lane
            )
            cursor: str | None = None
            if state is not None:
                if backfill and scan == "closed":
                    cursor = state.backfill_cursor
                elif scan == "updated":
                    cursor = state.delta_cursor
                elif scan in activity_deferred:
                    return state
                else:
                    cursor = state.cursors[scan]
            try:
                async with slot if slot is not None else contextlib.nullcontext():
                    last_refresh = await _at_catalog(
                        repository,
                        partial(read_issue_list_refresh, repository.home, repository.slug, "all"),
                    )
                    if rate_limit_holds(last_refresh, now=pull_list.utc_now()):
                        assert last_refresh is not None
                        raise PullDataError(
                            "rate_limited",
                            "GitHub's API rate limit is exhausted",
                            reset_at=last_refresh.reset_at,
                        )
                    if backfill and not backfill_admitted():
                        break
                    asked_at = utc_stamp(pull_list.utc_now())
                    with (
                        gh_budget.speculative() if backfill else contextlib.nullcontext(),
                        gh_lanes.serving(lane),
                    ):
                        page = await _read_page(
                            repository,
                            "all" if updated else scan,
                            cursor,
                            login=login,
                            updated=updated,
                            backfill=backfill,
                        )
            except GhCursorError as exc:
                key = (scan, backfill)
                if state is None or cursor is None or key in restarted:
                    raise PullDataError("gh_failed", str(exc)) from exc
                restarted.add(key)
                if updated:
                    retry_state = state.model_copy(
                        update={
                            "delta_cursor": None,
                            "delta_started": False,
                            "delta_started_at": None,
                        }
                    )
                    retry = True
                elif backfill and scan == "closed":
                    retry_state = state.model_copy(update={"backfill_cursor": None})
                else:
                    retry_state = state.model_copy(
                        update={
                            "cursors": {**state.cursors, scan: None},
                            "covered": {**state.covered, scan: 0},
                        }
                    )
                await _publish(repository, previous, retry_state, ())
                continue

            now = utc_stamp(pull_list.utc_now())
            if state is None or state.repository_id != page.repository_id:
                state = IssueCatalogState(
                    projection_version=ISSUE_CATALOG_PROJECTION,
                    source=repository.source,
                    repository_id=page.repository_id,
                    reader=reader,
                    has_issues_enabled=page.has_issues_enabled,
                    fetched_at=now,
                    count_at=now,
                    watermark=page.latest,
                    totals=page.totals,
                )
                if cursor is not None:
                    await _publish(repository, previous, state, ())
                    continue

            changes: dict[str, Any] = {
                "has_issues_enabled": page.has_issues_enabled,
                "totals": page.totals,
                "count_at": now,
                "truncated": state.truncated or page.truncated,
            }
            if not page.has_issues_enabled:
                changes.update(
                    fetched_at=now,
                    watermark=None,
                    totals=dict.fromkeys(PULL_LIST_NAMES, 0),
                    done=dict.fromkeys(PULL_LIST_NAMES, True),
                    cursors=dict.fromkeys(PULL_LIST_NAMES),
                    covered=dict.fromkeys(PULL_LIST_NAMES, 0),
                    prefix_heads=dict.fromkeys(PULL_LIST_NAMES),
                    backfill_cursor=None,
                    backfill_capped=False,
                    delta_started=False,
                    delta_cursor=None,
                    delta_watermark=None,
                    delta_started_at=None,
                )
                proposed = state.model_copy(update=changes)
                accepted = await _publish(repository, previous, proposed, (), clear_rows=True)
                if not accepted:
                    continue
                published_epoch = proposed.epoch
                published_pages += 1
                reloaded = await asyncio.to_thread(
                    read_issue_catalog, repository.home, repository.slug
                )
                state = (
                    reloaded
                    if reloaded is not None
                    else proposed.model_copy(update={"cached": dict.fromkeys(PULL_LIST_NAMES, 0)})
                )
                await run_lock_section(
                    partial(
                        write_issue_list_refresh,
                        repository.home,
                        repository.slug,
                        "all",
                        PullRefreshStamp(outcome="succeeded", at=now, reader=reader),
                    )
                )
                break

            if not state.has_issues_enabled and page.has_issues_enabled:
                # Re-enabling Issues after a disabled snapshot must reset to a fresh
                # catalog state so normal open + bounded-closed backfill runs instead of
                # keeping disabled done=True or paging uncapped in updated mode.
                re_enabled = IssueCatalogState(
                    projection_version=ISSUE_CATALOG_PROJECTION,
                    source=repository.source,
                    repository_id=page.repository_id,
                    reader=reader,
                    has_issues_enabled=True,
                    fetched_at=asked_at,
                    count_at=now,
                    watermark=page.latest,
                    totals=page.totals,
                    done=dict.fromkeys(PULL_LIST_NAMES, page.done),
                    truncated=page.truncated,
                )
                accepted = await _publish(repository, previous, re_enabled, page.rows)
                if not accepted:
                    continue
                published_epoch = re_enabled.epoch
                published_pages += 1
                await run_lock_section(
                    partial(
                        write_issue_list_refresh,
                        repository.home,
                        repository.slug,
                        "all",
                        PullRefreshStamp(
                            outcome="succeeded", at=re_enabled.fetched_at, reader=reader
                        ),
                    )
                )
                reloaded = await asyncio.to_thread(
                    read_issue_catalog, repository.home, repository.slug
                )
                state = reloaded if reloaded is not None else re_enabled
                continue

            if updated:
                watermark = state.delta_watermark if state.delta_started else page.latest
                started_at = (
                    state.delta_started_at
                    if state.delta_started and state.delta_started_at is not None
                    else asked_at
                )
                reached = page.done or any(
                    state.watermark is not None and row.updated_at < state.watermark
                    for row in page.rows
                )
                changes.update(
                    delta_started=not reached,
                    delta_cursor=None if reached else page.cursor,
                    delta_watermark=None if reached else watermark,
                    delta_started_at=None if reached else started_at,
                )
                if reached:
                    changes.update(fetched_at=started_at, watermark=watermark or state.watermark)
            elif backfill and scan == "closed":
                projected_closed = state.cached["closed"] + sum(
                    row.state == "closed" for row in page.rows
                )
                hit_cap = not page.done and projected_closed >= MAX_BACKFILL_ISSUES
                closed_finished = page.done or hit_cap
                done_map = dict(state.done)
                if closed_finished:
                    done_map["closed"] = True
                    done_map["all"] = done_map["open"]
                changes.update(
                    backfill_cursor=None if closed_finished else page.cursor,
                    backfill_capped=state.backfill_capped or hit_cap,
                    done=done_map,
                )
            elif backfill and scan == "open":
                cursors = dict(state.cursors)
                covered = dict(state.covered)
                done_map = dict(state.done)
                cursors["open"] = None if page.done else page.cursor
                covered["open"] = covered["open"] + len(page.rows)
                done_map["open"] = page.done
                if page.done and done_map["closed"]:
                    done_map["all"] = True
                changes.update(cursors=cursors, covered=covered, done=done_map)
            elif cursor is not None and state.prefix_heads[scan] != page.prefix_head:
                changes.update(
                    cursors={**state.cursors, scan: None},
                    covered={**state.covered, scan: 0},
                )
                if scan in activity_restarted:
                    activity_deferred.add(scan)
                activity_restarted.add(scan)
            else:
                cursors, covered, done_map = (
                    dict(state.cursors),
                    dict(state.covered),
                    dict(state.done),
                )
                new_covered = covered[scan] + len(page.rows)
                hit_closed_cap = (
                    scan == "closed" and not page.done and new_covered >= MAX_BACKFILL_ISSUES
                )
                scan_done = page.done or hit_closed_cap
                cursors[scan] = None if scan_done else page.cursor
                covered[scan] = new_covered
                done_map[scan] = scan_done
                if scan == "all" and page.done:
                    done_map = dict.fromkeys(PULL_LIST_NAMES, True)
                elif done_map["open"] and done_map["closed"]:
                    done_map["all"] = True
                changes.update(
                    cursors=cursors,
                    covered=covered,
                    done=done_map,
                    backfill_capped=state.backfill_capped or hit_closed_cap,
                    prefix_heads={**state.prefix_heads, scan: page.prefix_head},
                )

            proposed = state.model_copy(update=changes)
            accepted = await _publish(repository, previous, proposed, page.rows)
            if accepted:
                published_epoch = proposed.epoch
                published_pages += 1
                await run_lock_section(
                    partial(
                        write_issue_list_refresh,
                        repository.home,
                        repository.slug,
                        "all",
                        PullRefreshStamp(
                            outcome="succeeded",
                            at=proposed.fetched_at,
                            reader=reader,
                        ),
                    )
                )
            await asyncio.sleep(0)
    except PullDataError as exc:
        now = pull_list.utc_now()
        outcome = refresh_outcome_for_error(exc)
        message, reset_at = str(exc), exc.reset_at
        if exc.state == "rate_limited" and reset_at is None:
            message = "GitHub reached its API rate limit without reporting a reset time"
            reset_at = _rate_limit_retry_at(now, last_refresh)
        failed = PullRefreshStamp(
            outcome=outcome,
            message=message[:1000],
            reset_at=reset_at,
            at=utc_stamp(now),
            reader=reader,
        )
        span = event_log.current()
        if isinstance(exc.__cause__, GhError) and exc.__cause__.cause is not None:
            span.set(cause=exc.__cause__.cause)
        if isinstance(exc.__cause__, GhServerError):
            span.set(status=exc.__cause__.status)
        if failed.reset_at is not None:
            span.set(reset_at=failed.reset_at)
        if not (is_manual_offline() and outcome == "network_error"):
            await run_lock_section(
                partial(
                    write_issue_list_refresh,
                    repository.home,
                    repository.slug,
                    "all",
                    failed,
                    persist=source_claimed,
                )
            )
        if outcome != exc.state:
            raise PullDataError(outcome, message, reset_at=reset_at) from exc
        raise
    finally:
        finish_counting(measurement)
        github = answers.snapshot()
        if github is not None:
            event_log.current().set(
                provider="github_cli",
                request_count=github.request_count,
                response_body_bytes=github.response_body_bytes,
            )
        finished_at = pull_list.utc_now()
        duration_ms = round((monotonic_ns() - started_ns) / 1_000_000)
        event_log.current().set(
            refresh_finished_at=finished_at.isoformat().replace("+00:00", "Z"),
            refresh_duration_ms=duration_ms,
            refresh_pages=published_pages,
        )

    assert state is not None
    if state.epoch == published_epoch:
        if state.done["all"] and state.cached["all"] >= pull_catalog.POST_BACKFILL_VACUUM_MIN_ROWS:
            await run_lock_section(
                partial(issue_catalog.vacuum_issue_catalog_after_backfill, repository)
            )
        timing = CatalogRefreshTiming(
            epoch=state.epoch, finished_at=finished_at, duration_ms=duration_ms, github=github
        )
        await run_lock_section(partial(write_issue_catalog_refresh_timing, repository, timing))
    return state


__all__ = [
    "MAX_BACKFILL_ISSUES",
    "backfill_admitted",
    "prefix_wanted",
    "refresh_issue_list",
]
