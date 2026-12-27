"""Cache-only GitHub Issues catalog windows and single-flight resumable refresh job.

Parallel to :mod:`.pull_list_route`: ``GET /api/plugin/github/issues`` reads strictly from
``catalog.sqlite3`` with zero filesystem side effects and never calls ``gh``;
``POST /api/plugin/github/issues-refresh`` shares :mod:`.pull_list_probe`'s conditional
``/issues?per_page=1`` probe (zero duplicate probe calls) and runs a decoupled
``RefreshCoordinator`` job under ``<source>:issue-catalog``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from time import monotonic
from typing import Any, Final, NotRequired, TypedDict
from weakref import WeakKeyDictionary

from metabrowser import event_log
from metabrowser.builtin_plugins.github import gh_budget, gh_lanes, pull_list, pull_list_route
from metabrowser.builtin_plugins.github.catalog_query import (
    CatalogFacets,
    CatalogFilterQuery,
    CatalogQueryError,
    empty_facets,
    query_issues_catalog,
)
from metabrowser.builtin_plugins.github.catalog_wait import one_wait
from metabrowser.builtin_plugins.github.gh_lists import PullDataError, utc_stamp
from metabrowser.builtin_plugins.github.issue_catalog import (
    IssueCatalogState,
    read_issue_catalog,
    read_issue_catalog_refresh_timing,
)
from metabrowser.builtin_plugins.github.issue_list import (
    read_issue_list_refresh,
    write_issue_list_refresh,
)
from metabrowser.builtin_plugins.github.pull_catalog import CatalogRefreshTiming
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    rate_limit_holds,
    refresh_is_due,
)
from metabrowser.builtin_plugins.github.pull_list_probe import LIST_PROBE_S, ListProbe, list_probe
from metabrowser.builtin_plugins.github.pull_list_route import (
    ASK_LANES,
    DEFAULT_LIST,
    DEFAULT_TARGET,
    LastRefresh,
    ListAbsence,
    ListRefreshStart,
    ListRefreshWanted,
    ListState,
    RefreshRequest,
)
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.builtin_plugins.github.refresh_metrics import RefreshTiming
from metabrowser.builtin_plugins.github.repo_metadata import cached_has_issues_enabled
from metabrowser.builtin_plugins.github.served_pull import FULL_REFRESH_S
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER, PULL_LIST_NAMES, PullListName
from metabrowser.connectivity import is_manual_offline
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import (
    FRESHNESS_WINDOW_S,
    RefreshCoordinator,
    refresh_coordinator,
)

log = logging.getLogger(__name__)

ISSUES_ROUTE: Final = "/api/plugin/github/issues"
_MAX_TARGET: Final = MAX_PULL_REQUEST_NUMBER
_JOB_STOPPED: Final = "the refresh stopped on an unexpected error, which the server log names"


class IssueListEnvelope(TypedDict):
    state: ListState
    reason: ListAbsence | None
    source: str | None
    list: PullListName
    fetched_at: str | None
    checked_at: str | None
    reader: str | None
    fresh_for_s: float
    probe_every_s: float | None
    refreshing: bool
    last_refresh: LastRefresh | None
    refresh_timing: NotRequired[RefreshTiming]
    has_issues_enabled: bool
    total: int | None
    repository_total: int | None
    filter_totals: dict[str, int] | None
    totals: dict[str, int] | None
    cached: dict[str, int] | None
    matched: int
    count_at: str | None
    catalog_fetched: int
    generation: str | None
    fetched: int
    complete: bool
    backfill_capped: bool
    truncated: bool
    limit: int
    next_after: str | None
    facets: NotRequired[CatalogFacets]
    rows: list[dict[str, Any]]


def issue_catalog_job_key(source: str) -> str:
    """Coordinator key for one repository's Issues catalog job."""
    return f"{source}:issue-catalog"


def _job_key(repository: ListedRepository) -> str:
    return issue_catalog_job_key(repository.source)


@dataclass(frozen=True, slots=True)
class IssueListView:
    repository: ListedRepository | None
    coordinator: RefreshCoordinator | None
    refreshing: bool
    probe: ListProbe | None = None
    checked_at: str | None = None


def issue_list_view(app: Any) -> IssueListView:
    repository, coordinator = pull_list_route.served_repository(app), refresh_coordinator(app)
    probe = (
        list_probe(coordinator, repository.source)
        if repository is not None and coordinator is not None
        else None
    )
    return IssueListView(
        repository,
        coordinator,
        bool(
            repository is not None
            and coordinator is not None
            and coordinator.running(_job_key(repository))
        ),
        probe,
        probe.issue_checked_at if probe is not None else None,
    )


def issue_refresh_request(body: Mapping[str, object]) -> RefreshRequest:
    if set(body) - {"state", "target", "retry", "background", "reconnect", "lane"}:
        raise CatalogQueryError(
            'an issue catalog request names only "state", "target", "retry", "background", '
            '"reconnect", and "lane"'
        )
    raw_state = body.get("state", DEFAULT_LIST)
    if raw_state not in PULL_LIST_NAMES:
        raise CatalogQueryError('"state" is all, open, or closed')
    retry = body.get("retry", False)
    background, reconnect = body.get("background", False), body.get("reconnect", False)
    target = body.get("target", DEFAULT_TARGET)
    named = body.get("lane", "visible")
    lane: gh_lanes.Lane | None = None
    for each in ASK_LANES:
        if named == each:
            lane = each
    if not isinstance(background, bool):
        raise CatalogQueryError('"background" is boolean')
    if not isinstance(retry, bool) or type(target) is not int or not 1 <= target <= _MAX_TARGET:
        raise CatalogQueryError('"retry" is boolean and "target" is a positive issue count')
    if not isinstance(reconnect, bool) or (retry and reconnect):
        raise CatalogQueryError('"reconnect" is boolean and cannot be combined with "retry"')
    if lane is None:
        raise CatalogQueryError('"lane" is "visible" or "attended"')
    return RefreshRequest(raw_state, target, retry, background, reconnect, lane)


@dataclass(frozen=True, slots=True)
class IssueListFound:
    stamp: PullRefreshStamp | None
    listed: IssueCatalogState | None
    rows: list[dict[str, Any]]
    following: str | None
    matched: int
    facets: CatalogFacets | None
    has_issues_enabled: bool
    refresh_timing: CatalogRefreshTiming | None = None


@one_wait()
def read_issue_catalog_window(
    view: IssueListView, query: CatalogFilterQuery
) -> IssueListFound | None:
    """Read one filtered/sorted Issues window strictly read-only with zero disk writes.

    :class:`~.catalog_wait.CatalogBusyError` when the catalog was in use for as long as
    an answer waits, as the pull requests' :func:`~.pull_list_route.read_catalog_window`
    raises it.
    """
    repository = view.repository
    if repository is None:
        return None
    stamp = read_issue_list_refresh(repository.home, repository.slug, "all")
    listed, result = query_issues_catalog(
        repository.home, repository.slug, repository.source, query
    )
    if listed is None or result is None:
        meta_enabled = cached_has_issues_enabled(
            repository.home, repository.slug, repository.source
        )
        return IssueListFound(
            stamp=stamp,
            listed=None,
            rows=[],
            following=None,
            matched=0,
            facets=empty_facets("issue"),
            has_issues_enabled=True if meta_enabled is None else meta_enabled,
        )
    timing = read_issue_catalog_refresh_timing(repository.home, repository.slug)
    if timing is not None and timing.epoch != listed.epoch:
        timing = None
    next_after = str(result.next_after) if result.next_after is not None else None
    return IssueListFound(
        stamp=stamp,
        listed=listed,
        rows=result.rows,
        following=next_after,
        matched=result.matched,
        facets=result.facets,
        has_issues_enabled=listed.has_issues_enabled,
        refresh_timing=timing,
    )


def _checked_at(listed: IssueCatalogState, view: IssueListView) -> str | None:
    checked = view.checked_at
    return checked if checked is not None and checked > listed.fetched_at else None


def _state(
    listed: IssueCatalogState, stamp: PullRefreshStamp | None, checked_at: str | None
) -> ListState:
    fresh = pull_list.utc_now() - pull_list.parse_stamp(
        checked_at or listed.fetched_at
    ) <= timedelta(seconds=FRESHNESS_WINDOW_S)
    other = (
        stamp is not None
        and stamp.at >= listed.fetched_at
        and (stamp.outcome == "account_changed" or stamp.reader not in (None, listed.reader))
    )
    return "current" if fresh and not other else "stale"


def issue_list_envelope(
    view: IssueListView, found: IssueListFound | None, query: CatalogFilterQuery
) -> IssueListEnvelope:
    """Build the canonical ``GET /api/plugin/github/issues`` response envelope."""
    empty = IssueListEnvelope(
        state="absent",
        reason="not_github",
        source=None,
        list=query.state,
        fetched_at=None,
        checked_at=None,
        reader=None,
        fresh_for_s=FRESHNESS_WINDOW_S,
        probe_every_s=None,
        refreshing=view.refreshing,
        last_refresh=None,
        has_issues_enabled=True,
        total=None,
        repository_total=None,
        filter_totals=None,
        totals=None,
        cached=None,
        matched=0,
        count_at=None,
        catalog_fetched=0,
        generation=None,
        fetched=0,
        complete=False,
        backfill_capped=False,
        truncated=False,
        limit=query.limit,
        next_after=None,
        rows=[],
    )
    if query.limit > 0:
        empty["facets"] = empty_facets("issue")
    repository = view.repository
    if repository is None or found is None:
        return empty
    stamp, listed = found.stamp, found.listed
    empty.update(
        source=repository.source,
        has_issues_enabled=found.has_issues_enabled,
        last_refresh=LastRefresh(
            outcome=stamp.outcome, message=stamp.message, reset_at=stamp.reset_at, at=stamp.at
        )
        if stamp
        else None,
    )
    if listed is None:
        empty.update(
            state="pending" if view.refreshing else "absent",
            reason=None if view.refreshing else "not_cached",
        )
        return empty
    if found.refresh_timing is not None:
        empty["refresh_timing"] = found.refresh_timing.wire()
    checked_at = _checked_at(listed, view)
    envelope: IssueListEnvelope = {
        **empty,
        "state": _state(listed, stamp, checked_at),
        "reason": None,
        "fetched_at": listed.fetched_at,
        "checked_at": checked_at,
        "reader": listed.reader,
        "probe_every_s": LIST_PROBE_S if view.probe is not None else None,
        "has_issues_enabled": listed.has_issues_enabled,
        "total": listed.totals[query.state],
        "repository_total": listed.totals["all"],
        "filter_totals": listed.totals,
        "totals": listed.totals,
        "cached": listed.cached,
        "matched": found.matched,
        "count_at": listed.count_at,
        "catalog_fetched": listed.cached["all"],
        "generation": listed.generation(query.state),
        "fetched": listed.cached[query.state],
        "complete": listed.done["all"] and not listed.backfill_capped,
        "backfill_capped": listed.backfill_capped,
        "truncated": listed.truncated,
        "next_after": found.following,
        "rows": found.rows,
    }
    if query.limit > 0:
        envelope["facets"] = found.facets if found.facets is not None else empty_facets("issue")
    return envelope


def envelope_etag(envelope: IssueListEnvelope, query: CatalogFilterQuery) -> str:
    stable_query = {
        "state": query.state,
        "substate": query.substate,
        "q": query.q,
        "author": query.author,
        "labels": list(query.labels),
        "assignee": query.assignee,
        "milestone": query.milestone,
        "type": query.issue_type,
        "sort": query.sort,
        "order": query.order,
        "limit": query.limit,
        "after": query.after,
    }
    digest = hashlib.sha256(
        json.dumps(
            {**envelope, "checked_at": None, "_query": stable_query}, sort_keys=True
        ).encode()
    ).hexdigest()
    return build_scoped_etag(f"issues-{digest[:32]}")


# ── Single-flight refresh demand and shared probe coordination ────────────────


@dataclass(slots=True)
class _Demand:
    name: PullListName
    target: int
    retry: bool

    def take_retry(self) -> bool:
        requested, self.retry = self.retry, False
        return requested


_DEMANDS: dict[tuple[int, str], _Demand] = {}
_RECONNECTS: WeakKeyDictionary[RefreshCoordinator, dict[str, float]] = WeakKeyDictionary()


def _demand_key(repository: ListedRepository, coordinator: RefreshCoordinator) -> tuple[int, str]:
    return id(coordinator), repository.source


async def _run_refresh(repository: ListedRepository, coordinator: RefreshCoordinator) -> None:
    from metabrowser.builtin_plugins.github.issue_list_refresh import refresh_issue_list

    key = _demand_key(repository, coordinator)
    span = event_log.current()
    span.set(action="refresh", scope="github.issues")
    try:
        demand = _DEMANDS[key]
        await refresh_issue_list(
            repository,
            demand.name,
            target=demand.target,
            take_retry=demand.take_retry,
            slot=coordinator.slot(),
            demand=lambda: (demand.name, demand.target),
        )
    except PullDataError as exc:
        span.set(refresh_outcome=exc.state)
        return
    except asyncio.CancelledError:
        span.set(refresh_outcome="cancelled")
        raise
    except Exception:
        span.set(refresh_outcome="gh_failed")
        await run_lock_section(
            partial(
                write_issue_list_refresh,
                repository.home,
                repository.slug,
                "all",
                PullRefreshStamp(
                    outcome="gh_failed",
                    message=_JOB_STOPPED,
                    at=utc_stamp(pull_list.utc_now()),
                ),
            )
        )
        raise
    else:
        span.set(refresh_outcome="succeeded")
    finally:
        _DEMANDS.pop(key, None)


def scan_is_due(stamp: PullRefreshStamp | None, probe: ListProbe | None, *, now: datetime) -> bool:
    if stamp is None:
        return True
    window = (
        FULL_REFRESH_S if probe is not None and probe.issue_vouches(now) else FRESHNESS_WINDOW_S
    )
    window = gh_budget.full_read_interval(window, now=now, resource="graphql")
    return not rate_limit_holds(stamp, now=now) and now - pull_list.parse_stamp(
        stamp.at
    ) > timedelta(seconds=window)


@one_wait()
def refresh_wanted(view: IssueListView, ask: RefreshRequest) -> ListRefreshWanted:
    """Decide whether an Issues catalog job or shared probe is due. Never contacts GitHub.

    Nothing is while manual offline mode is active, a reader's own *retry* included, or while
    GitHub's limit holds. An automatic ask defers when
    :class:`~metabrowser.connectivity.ConnectivityCoordinator` holds ``api.github.com`` offline.

    Raises :class:`~.catalog_wait.CatalogBusyError` for a catalog in use that was not
    read, as the pull requests' :func:`~.pull_list_route.refresh_wanted` does.
    """
    repository = view.repository
    if repository is None:
        return True
    if gh_budget.connectivity_would_defer(retry=ask.retry):
        return False
    now = pull_list.utc_now()
    stamp = read_issue_list_refresh(repository.home, repository.slug, "all")
    if rate_limit_holds(stamp, now=now) or (
        stamp is not None
        and stamp.outcome == "rate_limited"
        and stamp.reset_at is None
        and not refresh_is_due(stamp, now=now)
    ):
        return False
    if ask.retry:
        return True
    if stamp is not None and stamp.outcome != "succeeded":
        if gh_budget.network_error_recovered(stamp.outcome, stamp.at):
            return True
        if refresh_is_due(stamp, now=now):
            return True
        return "reconnect" if ask.reconnect and stamp.outcome == "network_error" else False
    listed = read_issue_catalog(repository.home, repository.slug)
    probe = view.probe
    if listed is None or listed.source != repository.source:
        return True
    if probe is not None and probe.issue_saw is not None:
        return "changed"
    admitted = gh_budget.admission(("graphql", "core"), now=now, ceiling=False).admitted
    scan_due = admitted and scan_is_due(stamp, probe, now=now)
    if listed.has_issues_enabled and not listed.done["all"]:
        from metabrowser.builtin_plugins.github.issue_list_refresh import (
            backfill_admitted,
            prefix_wanted,
        )

        if prefix_wanted(listed, ask.name, ask.target):
            return True
        if not scan_due and backfill_admitted():
            return "backfill"
    if scan_due:
        return "scan"
    due = (
        probe is not None
        and listed.has_issues_enabled
        and listed.source == repository.source
        and probe.issue_due(now)
    )
    return "probe" if due else False


async def probe_issue_list(view: IssueListView) -> ListRefreshWanted:
    """Run the shared ``/issues?per_page=1`` probe when due."""
    repository, probe = view.repository, view.probe
    assert repository is not None and probe is not None
    now = pull_list.utc_now()
    if not probe.issue_due(now):
        return False
    if not probe.may_start(now):
        return False
    try:
        await probe.run(repository, coordinator=view.coordinator)
    except TimeoutError:
        return False
    return "changed" if probe.issue_saw is not None else False


def start_refresh(
    view: IssueListView, ask: RefreshRequest, *, wanted: ListRefreshWanted
) -> ListRefreshStart:
    repository, coordinator = view.repository, view.coordinator
    assert repository is not None and coordinator is not None and wanted != "probe"
    key = _job_key(repository)
    changed = wanted == "changed"
    if (changed or ask.retry) and view.probe is not None:
        view.probe.issue_scan_started()
    if coordinator.running(key):
        if wanted and not (ask.background or ask.reconnect):
            demand = _DEMANDS[_demand_key(repository, coordinator)]
            demand.name, demand.target = ask.name, ask.target
            demand.retry = demand.retry or ask.retry
        if changed:
            _DEMANDS[_demand_key(repository, coordinator)].retry = True
        return "joined"
    if not wanted or is_manual_offline():
        return "not_due"
    reconnect = wanted == "reconnect"
    if reconnect:
        starts = _RECONNECTS.setdefault(coordinator, {})
        now = monotonic()
        previous = starts.get(repository.source)
        if previous is not None and now - previous < FRESHNESS_WINDOW_S:
            return "not_due"
        starts[repository.source] = now
    _DEMANDS[_demand_key(repository, coordinator)] = _Demand(
        ask.name, ask.target, ask.retry or reconnect or changed
    )
    lane = "background" if wanted in ("scan", "backfill") else ask.lane
    with gh_lanes.serving(lane):
        return coordinator.start(key, partial(_run_refresh, repository, coordinator), network=False)


def status_route(name: PullListName) -> str:
    return f"{ISSUES_ROUTE}?state={name}&limit=0"


__all__ = [
    "ISSUES_ROUTE",
    "IssueListEnvelope",
    "IssueListFound",
    "IssueListView",
    "envelope_etag",
    "issue_catalog_job_key",
    "issue_list_envelope",
    "issue_list_view",
    "issue_refresh_request",
    "probe_issue_list",
    "read_issue_catalog_window",
    "refresh_wanted",
    "scan_is_due",
    "start_refresh",
    "status_route",
]
