"""Background issue prefetch: refresh visible or recently viewed issues within a budget.

Parallel to :mod:`.pull_prefetch`:

- ``GET /api/plugin/github/issues-prefetch`` reports the in-memory lane (running item,
  queue, hourly/scan caps, governor, and recent outcomes) strictly without touching disk
  or contacting GitHub.
- ``POST /api/plugin/github/issues-prefetch`` replaces the queue with up to
  :data:`MAX_ISSUE_PREFETCH_NUMBERS` distinct issue numbers (and optional ``changed: true``
  for recently viewed issues whose catalog row moved) and runs one speculative background
  job at a time behind :mod:`.gh_budget` (``speculative``) and
  :class:`~metabrowser.mirror_refresh.RefreshCoordinator`.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict, deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Final, Literal, TypedDict
from weakref import WeakKeyDictionary

from metabrowser.builtin_plugins.github import gh_budget, gh_lanes, issues
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.issue_catalog import (
    issue_catalog_member,
    read_issue_catalog,
)
from metabrowser.builtin_plugins.github.issue_freshness import issue_record_freshness
from metabrowser.builtin_plugins.github.issue_record import IssueRecord, read_issue_record
from metabrowser.builtin_plugins.github.issue_route import issue_job_key, start_issue_job
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.mirror_refresh import RefreshCoordinator

log = logging.getLogger(__name__)

ISSUE_PREFETCH_ROUTE: Final = "/api/plugin/github/issues-prefetch"
MAX_ISSUE_PREFETCH_NUMBERS: Final = 16
# Bounded speculative caps matching pull_prefetch.py's budget philosophy: one speculative
# issue record refresh skips GraphQL enrichment and costs at most 2 core points (issue +
# page 1 of comments, or 0 on 304), so 16/hour is at most 32 core points inside
# gh_budget.SPECULATIVE_CORE_PER_HOUR (100).
ISSUE_RECORDS_PER_SCAN: Final = 8
ISSUE_RECORDS_PER_HOUR: Final = 16
MAX_RECENT: Final = 16
MAX_VIEWED: Final = 16
_HOUR: Final = timedelta(hours=1)
_FIELDS: Final = frozenset({"records", "changed"})

type IssuePrefetchStart = Literal["started", "joined", "not_due", "deferred"]


class IssuePrefetchRequestError(Exception):
    """Refusal of an invalid ``POST issues-prefetch`` body."""


@dataclass(frozen=True, slots=True)
class IssuePrefetchRequest:
    records: tuple[int, ...] = ()
    changed: bool = False


class IssueOutcomeWire(TypedDict):
    number: int
    outcome: str
    at: str


def issue_prefetch_request(body: Mapping[str, object]) -> IssuePrefetchRequest:
    if set(body) - _FIELDS:
        raise IssuePrefetchRequestError(
            'an issue prefetch request names only "records" and "changed"'
        )
    raw = body.get("records", [])
    if (
        not isinstance(raw, list)
        or len(raw) > MAX_ISSUE_PREFETCH_NUMBERS  # pyright: ignore[reportUnknownArgumentType]
        or any(
            type(n) is not int or not 1 <= n <= MAX_PULL_REQUEST_NUMBER
            for n in raw  # pyright: ignore[reportUnknownVariableType]
        )
        or len(set(raw)) != len(raw)  # pyright: ignore[reportUnknownArgumentType]
    ):
        raise IssuePrefetchRequestError(
            f'"records" is a list of at most {MAX_ISSUE_PREFETCH_NUMBERS} distinct issue numbers'
        )
    changed = body.get("changed", False)
    if not isinstance(changed, bool):
        raise IssuePrefetchRequestError('"changed" is true or false')
    return IssuePrefetchRequest(records=tuple(raw), changed=changed)  # pyright: ignore[reportUnknownArgumentType]


@dataclass(eq=False)
class IssuePrefetchLane:
    queue: deque[tuple[int, bool]] = field(default_factory=deque[tuple[int, bool]])
    running: int | None = None
    scan: str | None = None
    scan_used: int = 0
    starts: deque[datetime] = field(default_factory=deque[datetime])
    recent: deque[IssueOutcomeWire] = field(
        default_factory=lambda: deque[IssueOutcomeWire](maxlen=MAX_RECENT)
    )
    viewed: OrderedDict[int, None] = field(default_factory=OrderedDict[int, None])

    def prune(self, now: datetime) -> None:
        cutoff = now - _HOUR
        while self.starts and self.starts[0] <= cutoff:
            self.starts.popleft()


_LANES: WeakKeyDictionary[RefreshCoordinator, dict[str, IssuePrefetchLane]] = WeakKeyDictionary()


def _lane(coordinator: RefreshCoordinator, source: str) -> IssuePrefetchLane:
    per_source = _LANES.get(coordinator)
    if per_source is None:
        per_source = {}
        _LANES[coordinator] = per_source
    lane = per_source.get(source)
    if lane is None:
        lane = IssuePrefetchLane()
        per_source[source] = lane
    return lane


def note_issue_viewed(coordinator: RefreshCoordinator | None, source: str, number: int) -> None:
    """Remember that a reader viewed issue *number* (for ``changed: true`` prefetch)."""

    if coordinator is None:
        return
    lane = _lane(coordinator, source)
    lane.viewed[number] = None
    lane.viewed.move_to_end(number)
    while len(lane.viewed) > MAX_VIEWED:
        lane.viewed.popitem(last=False)


def _lane_job_key(source: str) -> str:
    return f"{source}:issues-prefetch"


def _item_due(repository: ListedRepository, number: int, *, named: bool) -> bool:
    cached = read_issue_record(repository.home, repository.slug, number)
    if not isinstance(cached, IssueRecord):
        return named
    cat_state, cat_row = issue_catalog_member(repository.home, repository.slug, number)
    freshness = issue_record_freshness(cached, cat_state, cat_row, now=issues.utc_now())
    return freshness.verdict == "changed"


def _record_outcome(lane: IssuePrefetchLane, number: int, outcome: str) -> None:
    lane.recent.append(
        IssueOutcomeWire(number=number, outcome=outcome, at=utc_stamp(issues.utc_now()))
    )


async def _run_lane(
    coordinator: RefreshCoordinator, repository: ListedRepository, lane: IssuePrefetchLane
) -> None:
    try:
        while lane.queue:
            number, named = lane.queue.popleft()
            now = issues.utc_now()
            lane.prune(now)
            if len(lane.starts) >= ISSUE_RECORDS_PER_HOUR:
                _record_outcome(lane, number, "deferred:hourly_cap")
                lane.queue.clear()
                break
            cat = await asyncio.to_thread(read_issue_catalog, repository.home, repository.slug)
            scan = cat.fetched_at if cat is not None else None
            if scan != lane.scan:
                lane.scan = scan
                lane.scan_used = 0
            if lane.scan_used >= ISSUE_RECORDS_PER_SCAN:
                _record_outcome(lane, number, "deferred:scan_cap")
                lane.queue.clear()
                break
            due = await asyncio.to_thread(_item_due, repository, number, named=named)
            if not due:
                _record_outcome(lane, number, "skipped:current")
                continue
            if gh_budget.connectivity_would_defer():
                _record_outcome(lane, number, "deferred:offline")
                lane.queue.clear()
                break
            with gh_budget.speculative():
                admitted = gh_budget.admission(("core",), now=now)
                if not admitted.admitted:
                    _record_outcome(lane, number, f"deferred:{admitted.reason}")
                    lane.queue.clear()
                    break
                lane.running = number
                lane.starts.append(now)
                lane.scan_used += 1
                with gh_lanes.serving("prefetch"):
                    started = start_issue_job(coordinator, repository, number, background=True)
                    if started in ("started", "joined"):
                        job = coordinator.job(issue_job_key(repository.source, number))
                        if job is not None:
                            await asyncio.gather(job, return_exceptions=True)
                        _record_outcome(lane, number, f"refreshed:{started}")
                    else:
                        _record_outcome(lane, number, f"skipped:{started}")
                lane.running = None
    finally:
        lane.running = None


def issue_prefetch_snapshot(
    coordinator: RefreshCoordinator | None, repository: ListedRepository | None
) -> dict[str, Any]:
    """Read the in-memory issue prefetch lane status with zero disk or network work."""

    now = issues.utc_now()
    if coordinator is None or repository is None:
        return {
            "state": "not_github",
            "source": None,
            "running": None,
            "queue": [],
            "caps": {
                "records_per_hour": ISSUE_RECORDS_PER_HOUR,
                "records_per_scan": ISSUE_RECORDS_PER_SCAN,
                "records_used_hour": 0,
                "records_used_scan": 0,
            },
            "recent": [],
        }
    lane = _lane(coordinator, repository.source)
    lane.prune(now)
    return {
        "state": "running" if lane.running is not None or lane.queue else "idle",
        "source": repository.source,
        "running": lane.running,
        "queue": [num for num, _ in lane.queue],
        "caps": {
            "records_per_hour": ISSUE_RECORDS_PER_HOUR,
            "records_per_scan": ISSUE_RECORDS_PER_SCAN,
            "records_used_hour": len(lane.starts),
            "records_used_scan": lane.scan_used,
        },
        "recent": list(lane.recent),
    }


def request_issue_prefetch(
    coordinator: RefreshCoordinator,
    repository: ListedRepository,
    ask: IssuePrefetchRequest,
) -> tuple[IssuePrefetchStart, dict[str, Any]]:
    """Replace the queue for *repository* and start or join its background prefetch lane."""

    lane = _lane(coordinator, repository.source)
    lane.queue.clear()
    seen: set[int] = set()
    for number in ask.records:
        seen.add(number)
        lane.queue.append((number, True))
    if ask.changed:
        for number in reversed(lane.viewed):
            if number not in seen:
                seen.add(number)
                lane.queue.append((number, False))
    if not lane.queue:
        return "not_due", issue_prefetch_snapshot(coordinator, repository)

    key = _lane_job_key(repository.source)
    if coordinator.running(key):
        return "joined", issue_prefetch_snapshot(coordinator, repository)

    with gh_budget.speculative():
        if not gh_budget.admission(("core",), now=issues.utc_now()).admitted:
            lane.queue.clear()
            return "deferred", issue_prefetch_snapshot(coordinator, repository)

    started = coordinator.start(
        key, lambda: _run_lane(coordinator, repository, lane), network=False
    )
    status: IssuePrefetchStart = "started" if started == "started" else "joined"
    return status, issue_prefetch_snapshot(coordinator, repository)


__all__ = [
    "ISSUE_PREFETCH_ROUTE",
    "ISSUE_RECORDS_PER_HOUR",
    "ISSUE_RECORDS_PER_SCAN",
    "MAX_ISSUE_PREFETCH_NUMBERS",
    "IssuePrefetchRequest",
    "IssuePrefetchRequestError",
    "IssuePrefetchStart",
    "issue_prefetch_request",
    "issue_prefetch_snapshot",
    "note_issue_viewed",
    "request_issue_prefetch",
]
