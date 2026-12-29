"""Background prefetch: refresh what a reader is likely to open next, within a budget, behind them.

A visible page names what it expects the reader to open, in its order of priority, with
``POST /api/plugin/github/pulls-prefetch``:

- ``records``: pull requests whose record to read when it is missing or the catalog says
  it changed (:mod:`.pull_freshness`): the anchored row, its J/K neighbours, the top open
  pull requests, the visible rows;
- ``changed``: also the pull requests this server most recently answered ``GET pull`` for,
  when the catalog says they changed, which is what a scan that just published asks for;
- ``files``: pull requests whose changed-files list to read when the files route would
  start an automatic refresh, which a head or base that moved does at once: the rows the
  pointer or focus rested on, the open row, its neighbours, and the rows in view.

Nothing on the server starts this by itself, so it runs only while a page is visible and
online, and a hidden or offline page asks for nothing. The request replaces the lane's
queue, so a walk that moved on drops what it no longer needs.

Each served repository has one lane, a coordinator job that runs one item at a time, but
for the lists the store gives, a few at once (:data:`LOCAL_LISTS_AT_ONCE`).
First it makes the queued lists local where it can (:func:`_prepare_lists`): a list the
store can give, from a record's comparison of the newest known head or, for an open pull
request, from the head and base branch the list of pull requests names, compared with the
mirror's base branch, or for a closed or merged one with the ``base.sha`` GitHub compares
it from, takes tens of milliseconds and no GitHub request, where a record takes seconds.
A closed one whose head and base commit the store holds is made at once, since neither
moves and reading the store needs no turn at it. The heads the store lacks and the base
branches arrive in one Git fetch for the whole ask, at the store's turn as background work
a reader's job preempts, and a served checkout attaches its store for it if no reader has
yet. A list already current is left out, so an ask with nothing to list fetches nothing;
which heads the store already has is one Git process for them all
(:func:`~metabrowser.cache.pull_refs.commits_present`).
Those lists go first; then the two
kinds take turns, a record and then a files list from GitHub, each in its own order, so
neither waits for the whole of the other: a cold server's missing records would otherwise
hold every list back for as long as they take. Measured 2026-11-17 on this repository's own
Pulls tab with a fresh cache, served from its checkout, 11 open rows in view at a load
average of 11 to 14: the last row's change line was drawn 40.6 s after the tab opened when
lists took turns with records, each record 3.6 to 4.7 s and each list from GitHub 0.3 to
2 s; with the lists made local first, 10.4 s, of which attaching the checkout's store took
2.3 to 2.5 s once, the merge bases of 11 heads 0.42 s at :data:`MERGE_BASES_AT_ONCE`
(1.3 s one at a time), and each list 42 to 134 ms. Before each item it reads again, off the event
loop, whether the item is still due, which another process's refresh may have made it
not, then whether the rate-limit governor admits it (:mod:`.gh_budget`) and the caps have
room. A list the store gives costs GitHub nothing, so the governor is not asked for it,
and an ask the governor refuses still lists what the store gives; should Git fail to give
a list after all, GitHub's is read only past the governor and inside the cap, as any list
from GitHub is. It stops, dropping the rest but those lists, when the governor refuses; a
cap that is reached drops the rest of its own kind, and the other goes on. The page asks
again later. A job is started under the pull request's own key, so a reader's request for
it joins and promotes it, and as a background job it takes no network slot, waits at a
store turn behind a reader's job, and is cancelled when one starts waiting (:mod:`.checkout`, :mod:`metabrowser.mirror_refresh`).
A preempted job gives its place in the caps back, and the lane stops there: what it had
queued would wait behind the reader too, and the page's next ask says what is wanted then.

The caps, measured against the fake ``gh`` in ``tests/golden/cli-github-pulls-prefetch.txt``,
count only what GitHub's API answers; a list the store gives is not counted
(``tests/golden/cli-github-pulls-prefetch-local-lists.txt``): a
background record refresh asks for at most 4 core points when each part fits on one page
(the pull and three parts; a ``304`` is free, and so is the account check after a
process's first, since it is conditional), and a one-page files list for 1. A part of more
than 100 comments, reviews, or review comments costs a point a page more. A record reads
no check runs or statuses: they are its operational status, which a background record does
not read. The lanes are kept in memory, one per repository
a server process serves; the arithmetic of :data:`RECORDS_PER_HOUR` and
:data:`FILES_PER_HOUR` is beside them. What bounds the lane's points, whatever its items
cost, is speculative work's share of the process's own ceiling
(:data:`~.gh_budget.SPECULATIVE_CORE_PER_HOUR`), which the lane's jobs are counted toward
and the governor refuses past. While the lane has work queued or running, the cores walk
leaves it what its caps can still spend this hour, and while a page has asked for it
within :data:`ASKED_WITHIN_S`, a scan's records (:func:`reserved`), so a walk that spends
first does not refuse it before its caps do; a lane no page asks for reserves nothing, and
the walk may then spend the rest of the share. What bounds the account as a whole
is the governor's floor, read from GitHub's own count of what remains (:mod:`.gh_budget`). :data:`RECORDS_PER_SCAN`
keeps one scan's changes from spending a whole hour's records at once; a scan is one
publication of the catalog, its ``fetched_at``, however many pages it read.

``GET`` reports the lane from memory: the running item, the queue, the caps and their
use, the governor, and the last :data:`MAX_RECENT` outcomes.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from itertools import zip_longest
from typing import TYPE_CHECKING, Any, Final, Literal, TypedDict
from weakref import WeakKeyDictionary

from metabrowser import event_log
from metabrowser.builtin_plugins.github import gh_budget, gh_lanes, pulls
from metabrowser.builtin_plugins.github.catalog_wait import (
    CatalogBusyError,
    answer_by,
    decide_again,
    one_wait,
)
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import read_catalog
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    rate_limit_holds,
    read_list_refresh,
)
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.connectivity import current_connectivity, is_manual_offline
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S, mirror_session
from metabrowser.network_cause import GITHUB_API_HOST

if TYPE_CHECKING:
    from metabrowser.builtin_plugins.github.pull_list import LocalComparison
    from metabrowser.builtin_plugins.github.pull_route import PullHost
    from metabrowser.builtin_plugins.github.served_pull import ServedPulls
    from metabrowser.cache.acquire import PublishedSource

log = logging.getLogger(__name__)

PREFETCH_ROUTE: Final = "/api/plugin/github/pulls-prefetch"
# Numbers a request may name in each list: the anchored row, two neighbours, the top five
# open pull requests, and the visible rows of a list pane fit.
MAX_PREFETCH_NUMBERS: Final = 16
# The merge bases the lane computes at once, each one Git process (`branch_endpoints`).
# Measured 2026-11-17 on this repository's checkout store, 11 open heads at a load average
# of 12 to 13: 1.3 s one at a time, 0.42 s four at a time.
MERGE_BASES_AT_ONCE: Final = 4
# The times one ask's preparation of local lists waits out a reader's job that preempted it
# before the lists it had not reached go to GitHub. Each wait is one reader's job at the
# store: opening #974 in the quick demo (2026-11-30, load average 35) held it 2.1 s, while
# the 14 lists it preempted, read from GitHub one at a time at 0.6 to 0.8 s each, kept the
# Pulls tab's change lines pending past the take's end. Two waits cover a reader who opens
# a pull request and then its neighbour; past that the reader is busy at the store, and
# GitHub, capped by `FILES_PER_HOUR`, lists the rest rather than wait on them.
PREPARE_PREEMPTIONS: Final = 2
# The lists the store gives that the lane makes at once, each a background job of its own
# (`start_files_refresh`), which a reader's job preempts as it does one alone. They cost
# GitHub nothing, so only the host bounds them. Measured 2026-11-30 on this repository's
# Pulls tab, served from a clone with 16 rows in view at a load average of 50: one at a
# time, each list took about 265 ms and the last row's change line was drawn 6.3 s after
# the rows were; four at once, the event log showed four `git diff`s side by side at 126 to
# 141 ms each, the four in about the time one took alone.
LOCAL_LISTS_AT_ONCE: Final = 4
# The hour's caps are priced to fit speculative work's share of the process's own ceiling
# (``gh_budget.SPECULATIVE_CORE_PER_HOUR``), which refuses the lane whatever its items turn
# out to cost. At one page a part a record costs at most :data:`POINTS_PER_RECORD` and a
# files list from GitHub :data:`POINTS_PER_FILES_LIST`, so the two caps together spend at
# most 12 × 4 + 20 × 1 = 68 points an hour, under the share's 100; they were set when a
# record also read its check runs and status, at 12 × 6 + 20 × 1 = 92, and stand until
# the request performance work in the merge readiness plan measures them again
# (docs/project/specs/active/plan-2026-11-26-pull-request-merge-readiness.md). While the
# lane has work the cores walk leaves it what the caps can still spend at those prices,
# and between a page's asks a scan's records (:func:`reserved`), so the walk cannot take
# it before the lane asks (review B1 of #737, review A1 of #761); the catalog's
# backfill, the label set's read, and whatever the caps do not use are first come, first
# served with the lane. They were 40 and 100 before the ceiling, at most
# 40 × 8 + 100 × 3 = 620 points an hour at that day's prices, against a ceiling of 300 for
# all automatic work (review A1 of #737); ``tests/test_github_pull_prefetch.py`` pins the
# sum.
# A scan's cap is eight, above the seven records a page names as the ones it expects
# opened next, its top rows (``PREFETCH_TOP_ROWS`` in pulls-panel.js) and the open row's
# two neighbours, so one scan's changes do not crowd them out; it is two thirds of an
# hour's records.
RECORDS_PER_SCAN: Final = 8
RECORDS_PER_HOUR: Final = 12
# Lists GitHub must give, since one the store gives is not counted: the rows of one pane
# in view, at the 16 an ask names, with a few rested on.
FILES_PER_HOUR: Final = 20
# What a background record and a files list from GitHub cost at most when each part fits
# on one page: the pull and three parts, its comments, reviews, and review comments, and
# the list's one page (the module docstring, measured against the fake ``gh`` in
# ``tests/golden/cli-github-pulls-prefetch.txt``). A background record reads no operational
# status, the GraphQL point a page's own read adds (``refresh_pull_request``), so the price
# leaves it out.
POINTS_PER_RECORD: Final = 4
POINTS_PER_FILES_LIST: Final = 1
# Bounded online-to-offline warming limits (strictly bounded, cooperative with
# ``ConnectivityCoordinator``, and cancelable on shutdown/offline). Top prefetched open
# pull requests have their operational status / checks warmed (1 GraphQL point each) so
# going offline mid-session leaves readiness badges, stacks, and labels populated.
WARM_STATUS_PER_ASK: Final = 4
WARM_STATUS_PER_HOUR: Final = 12
POINTS_PER_STATUS: Final = 1
WARM_STACK_MEMBERS_PER_ASK: Final = 4
# How long after a page's last ask its lane, idle, still keeps a scan's records from the
# cores walk (:func:`reserved`). The Pulls panel asks once for each scan it sees end
# (``prefetchAfterScan`` in pulls-panel.js). A scan is due ``FULL_REFRESH_S`` after the
# last one started while the list probe vouches for the catalog, and a freshness window
# after it otherwise (``pull_list_route.scan_is_due``). The panel starts a due scan at its
# next ask, the probe's or its poll's, at most ``SLOW_POLL_MS`` later, and polling fast
# while it runs, sees it end within ``FAST_POLL_MS`` (both in pull-page.js). So a live
# panel's asks are at most the longer interval plus those two apart, and the difference
# between two scans' run times; the rest of the window is slack for that difference and a
# timer made late, a judgment no test pins. The walk asks again at most ``SLOW_POLL_MS``
# after it is held (``pauseCoreQueue``), so a window shorter than the gap between two asks
# gave the walk the share in between: reserving only while the lane had work, a walk
# longer than one hour's share held the prefetch to 2 records an hour at 5,000 rows in
# review A1's model of #761. Over the process's ceiling a scan waits
# ``CEILING_FULL_READ_S``, but the ceiling then refuses the walk as well.
# ``tests/test_github_pull_prefetch.py`` pins the sum without the slack.
ASKED_WITHIN_S: Final = 150.0
MAX_RECENT: Final = 16
# The numbers ``GET pull`` most recently answered, which ``changed`` adds.
MAX_VIEWED: Final = 16
_HOUR: Final = timedelta(hours=1)
_FIELDS: Final = frozenset({"records", "files", "changed", "local"})

type ItemKind = Literal["record", "files"]
type PrefetchStart = Literal["started", "joined", "not_due", "deferred"]
type DeferReason = Literal[
    "below_floor", "rate_hold", "self_ceiling", "hourly_cap", "scan_cap", "offline"
]
# An item's end: refreshed or failed, or why it started nothing, or why the lane stopped.
type ItemOutcome = str


class PrefetchRequestError(Exception):
    """A request the prefetch route refuses; its message names only the request."""


@dataclass(frozen=True, slots=True)
class PrefetchRequest:
    records: tuple[int, ...] = ()
    files: tuple[int, ...] = ()
    changed: bool = False
    # Only the lists the store gives: a page that reads ahead of a hidden tab asks for these,
    # and spends no GitHub request on a list the store cannot give (`skipped:not_local`).
    local: bool = False


def _numbers(body: Mapping[str, object], name: str) -> tuple[int, ...]:
    value = body.get(name, [])
    if (
        not isinstance(value, list)
        or len(value) > MAX_PREFETCH_NUMBERS  # pyright: ignore[reportUnknownArgumentType]
        or any(
            type(number) is not int or not 1 <= number <= MAX_PULL_REQUEST_NUMBER
            for number in value  # pyright: ignore[reportUnknownVariableType]
        )
        or len(set(value)) != len(value)  # pyright: ignore[reportUnknownArgumentType]
    ):
        raise PrefetchRequestError(
            f'"{name}" is a list of at most {MAX_PREFETCH_NUMBERS} distinct pull-request numbers'
        )
    return tuple(value)  # pyright: ignore[reportUnknownArgumentType]


def prefetch_request(body: Mapping[str, object]) -> PrefetchRequest:
    """What a ``POST`` body names, or :class:`PrefetchRequestError`."""

    if set(body) - _FIELDS:
        raise PrefetchRequestError(
            'a prefetch request names only "records", "files", "changed", and "local"'
        )
    changed = body.get("changed", False)
    if not isinstance(changed, bool):
        raise PrefetchRequestError('"changed" is true or false')
    local = body.get("local", False)
    if not isinstance(local, bool):
        raise PrefetchRequestError('"local" is true or false')
    return PrefetchRequest(_numbers(body, "records"), _numbers(body, "files"), changed, local)


@dataclass(frozen=True, slots=True)
class Item:
    """One thing to refresh. *named* says the page named it, so a missing record is read;
    *local*, that only a list the store gives is wanted (`PrefetchRequest.local`)."""

    kind: ItemKind
    number: int
    named: bool = True
    local: bool = False


class ItemWire(TypedDict):
    kind: ItemKind
    number: int


class OutcomeWire(TypedDict):
    kind: ItemKind
    number: int
    outcome: ItemOutcome
    at: str


@dataclass(eq=False)
class Lane:
    """One repository's prefetch: its queue, its caps' use, and what it last did."""

    queue: deque[Item] = field(default_factory=deque[Item])
    running: Item | None = None
    scan: str | None = None
    scan_used: int = 0
    record_starts: deque[datetime] = field(default_factory=deque[datetime])
    file_starts: deque[datetime] = field(default_factory=deque[datetime])
    status_starts: deque[datetime] = field(default_factory=deque[datetime])
    recent: deque[OutcomeWire] = field(
        default_factory=lambda: deque[OutcomeWire](maxlen=MAX_RECENT)
    )
    viewed: OrderedDict[int, None] = field(default_factory=OrderedDict[int, None])
    # Top prefetched pull-request numbers for bounded online-to-offline warming,
    # whether this ask runs inside a resident server where automatic warming applies,
    # and when the last full warming pass completed (to prevent repeat empty asks from
    # spinning).
    warm_candidates: tuple[int, ...] = ()
    warm_requested: bool = False
    warmed_at: datetime | None = None
    # The lists this ask made local, by number: the comparison its head fetch prepared, or
    # ``None`` once tried with none to give. Each ask starts again (:func:`request_prefetch`).
    prepared: dict[int, LocalComparison | None] = field(
        default_factory=dict[int, "LocalComparison | None"]
    )
    # Numbers whose list the store gives with no GitHub, which the lane lists first.
    local_ready: set[int] = field(default_factory=set[int])
    # The lists the next ask keeps for the numbers it names rather than make them again,
    # each with when its base branch was fetched: ``None`` for one from a closed pull
    # request's base commit, which no fetch changes, and kept while it is named; one from a
    # base branch is kept for :data:`FRESHNESS_WINDOW_S` after that fetch, as a reader's
    # page keeps a mirror fetched that recently. Either one's head is checked again when it
    # is listed (`files_refresh_wanted`).
    settled: dict[int, tuple[LocalComparison, datetime | None]] = field(
        default_factory=dict[int, "tuple[LocalComparison, datetime | None]"]
    )
    # When the lane last fetched each base branch, which with the store's own last fetch
    # says whether an open pull request's list can start from the branch as the store has
    # it (`_fresh_since`).
    bases_fetched: dict[str, datetime] = field(default_factory=dict[str, datetime])
    # Set when an ask replaces the queue, which wakes a lane waiting on an item from GitHub
    # to start the lists the store gives beside it.
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    # How many times a reader's job preempted this ask's preparation; past
    # `PREPARE_PREEMPTIONS`, the lists it had not reached go to GitHub.
    preempted: int = 0
    # A preparation waiting for the store's turn, which a newer ask cancels: it waits on
    # lists the reader may have moved away from. One already reading or fetching runs on,
    # and what it makes is the newer ask's too, since it writes to the lane's own `prepared`
    # and `local_ready`. Cancelling one that is only reading would restart it at every ask,
    # and a page asks about once a second.
    waiting_for_turn: asyncio.Task[Any] | None = None
    # Until when a head fetch that failed is not tried again, so an ask that moves on does
    # not repeat it at once; while held for a network failure, only locally held lists run.
    heads_held_until: datetime | None = None
    heads_held_offline: bool = False
    heads_held_at: str | None = None
    # When a page last asked for the lane, refused or not (:func:`request_prefetch`).
    asked_at: datetime | None = None

    def note(self, item: Item, outcome: ItemOutcome) -> None:
        self.recent.append(
            OutcomeWire(
                kind=item.kind, number=item.number, outcome=outcome, at=utc_stamp(pulls.utc_now())
            )
        )

    def used(self, starts: deque[datetime], now: datetime) -> int:
        while starts and now - starts[0] >= _HOUR:
            starts.popleft()
        return len(starts)


_LANES: WeakKeyDictionary[ServedPulls, Lane] = WeakKeyDictionary()


def lane_of(served: ServedPulls) -> Lane:
    """The lane of a repository's pull requests in this server, made on first use."""

    lane = _LANES.get(served)
    if lane is None:
        lane = _LANES[served] = Lane()
    return lane


def forget_lanes() -> None:
    """Forget every lane, as a new process holds none; for tests."""

    _LANES.clear()


def reserved(now: datetime, *, resource: gh_budget.BudgetResource = "core") -> int:
    """What other speculative work leaves the prefetch of *resource*'s share at *now*.

    Split by GitHub resource (``"core"`` REST vs. ``"graphql"``) so REST prefetch caps
    reserve REST ``core`` headroom while GraphQL cores walks reserve only the bounded
    GraphQL status-warming headroom (and never starve each other).

    For ``resource="core"`` (default):
    - For each lane with work queued or running, what its caps can still spend this hour at
      the prices they are set at, and the price of the item running.
    - For an idle lane a page asked for within :data:`ASKED_WITHIN_S`, one scan's records,
      at most what the hour's cap has left (:data:`RECORDS_PER_SCAN`).
    - For any other lane, nothing.

    For ``resource="graphql"``:
    - For each lane with work queued or running, what its status-warming hourly cap can
      still spend (:data:`WARM_STATUS_PER_HOUR` × :data:`POINTS_PER_STATUS`).
    - For an idle lane asked within :data:`ASKED_WITHIN_S`, one ask's statuses
      (:data:`WARM_STATUS_PER_ASK` × :data:`POINTS_PER_STATUS`), bounded by what remains.
    - For any other lane, nothing.
    """

    asked = timedelta(seconds=ASKED_WITHIN_S)
    total = 0
    if resource == "graphql":
        for lane in list(_LANES.values()):
            statuses = max(0, WARM_STATUS_PER_HOUR - lane.used(lane.status_starts, now))
            if lane.queue or lane.running is not None:
                total += statuses * POINTS_PER_STATUS
            elif lane.asked_at is not None and timedelta(0) <= now - lane.asked_at <= asked:
                total += min(WARM_STATUS_PER_ASK, statuses) * POINTS_PER_STATUS
        return total

    price = {"record": POINTS_PER_RECORD, "files": POINTS_PER_FILES_LIST}
    for lane in list(_LANES.values()):
        records = max(0, RECORDS_PER_HOUR - lane.used(lane.record_starts, now))
        if lane.queue or lane.running is not None:
            files = max(0, FILES_PER_HOUR - lane.used(lane.file_starts, now))
            total += records * POINTS_PER_RECORD + files * POINTS_PER_FILES_LIST
            total += price[lane.running.kind] if lane.running is not None else 0
        elif lane.asked_at is not None and timedelta(0) <= now - lane.asked_at <= asked:
            total += min(RECORDS_PER_SCAN, records) * POINTS_PER_RECORD
    return total


def note_viewed(served: ServedPulls, number: int) -> None:
    """Remember that ``GET pull`` answered *number*, most recent last, bounded."""

    viewed = lane_of(served).viewed
    viewed[number] = None
    viewed.move_to_end(number)
    while len(viewed) > MAX_VIEWED:
        viewed.popitem(last=False)


def _key(served: ServedPulls) -> str:
    return f"{served.source}:pulls-prefetch"


def _items(lane: Lane, ask: PrefetchRequest) -> list[Item]:
    if ask.local:
        # Records come from GitHub, so an ask for what the store gives names none.
        return [Item("files", number, local=True) for number in ask.files]
    records = [Item("record", number) for number in ask.records]
    if ask.changed:
        named = set(ask.records)
        records += [
            Item("record", number, named=False)
            for number in reversed(lane.viewed)
            if number not in named
        ]
    files = [Item("files", number) for number in ask.files]
    # The kinds take turns, each in its own order.
    return [item for pair in zip_longest(records, files) for item in pair if item is not None]


@dataclass(frozen=True, slots=True)
class _GovernorVerdict:
    admitted: bool
    reason: DeferReason | None = None


def _repository_hold(served: ServedPulls, now: datetime) -> bool:
    """Whether the catalog's persisted stamp or shared rate-hold file holds."""

    return (
        rate_limit_holds(read_list_refresh(served.home, served.slug, "all"), now=now)
        or gh_budget.read_persisted_rate_hold(served.home, served.slug, now=now) is not None
    )


async def _governor(
    served: ServedPulls, *, resource: gh_budget.BudgetResource = "core"
) -> _GovernorVerdict:
    if gh_budget.connectivity_would_defer(retry=False):
        return _GovernorVerdict(False, "offline")
    now = pulls.utc_now()
    verdict = gh_budget.admission((resource,), now=now, speculative=True)
    if not verdict.admitted:
        return _GovernorVerdict(False, verdict.reason)
    if await asyncio.to_thread(_repository_hold, served, now):
        return _GovernorVerdict(False, "rate_hold")
    return _GovernorVerdict(True)


def _warming_allowed() -> bool:
    """Whether cooperative online-to-offline warming may touch GitHub right now."""

    if is_manual_offline():
        return False
    coord = current_connectivity()
    if coord is not None:
        if coord.manual_offline or coord.constrained:
            return False
        if coord.host_state(GITHUB_API_HOST).state != "online":
            return False
    return True


def _should_auto_warm(app: Any, ask: PrefetchRequest) -> bool:
    """Run automatic warming only for resident server asks that allow GitHub reads."""

    if ask.local or app is None:
        return False
    session = mirror_session(app)
    if session is not None:
        return session.serving
    from metabrowser.builtin_plugins.github.checkout import served_checkout

    return served_checkout(app) is not None


async def request_prefetch(
    app: Any, host: PullHost, ask: PrefetchRequest
) -> tuple[PrefetchStart, DeferReason | None, int]:
    """Queue what *ask* names and start or join the lane: how it went, why not, and how many."""

    assert host.coordinator is not None
    lane = lane_of(host.pulls)
    # A page is looking at the list, whatever the ask names or the governor says, so the
    # cores walk leaves the lane a scan's records until it stops asking (:func:`reserved`).
    lane.asked_at = pulls.utc_now()
    if ask.records:
        lane.warm_candidates = ask.records[:WARM_STATUS_PER_ASK]
    elif ask.files and not lane.warm_candidates:
        lane.warm_candidates = ask.files[:WARM_STATUS_PER_ASK]
    lane.warm_requested = _should_auto_warm(app, ask)
    items = _items(lane, ask)
    if not items:
        lane.queue.clear()
        if (
            lane.warm_requested
            and _warming_allowed()
            and await _warming_due(host.pulls, lane, lane.asked_at)
        ):
            lane.changed.set()
            started = host.coordinator.start(
                _key(host.pulls), partial(_run_lane, app, host, lane), network=False
            )
            return started, None, 0
        return "not_due", None, 0
    verdict = await _governor(host.pulls)
    if not verdict.admitted:
        # A list the store gives costs GitHub nothing, so the lists go on without the rest:
        # each one the store cannot give is refused as the records are (`_files`).
        items = [item for item in items if item.kind == "files"]
        if not items:
            lane.queue.clear()
            return "deferred", verdict.reason, 0
    # Each ask prepares its lists again, as the heads and base branches are then: a list
    # already current is left out, so this costs a fetch only when there is a list to make.
    # A list made lately is kept for the numbers this ask names (`Lane.settled`).
    if lane.waiting_for_turn is not None:
        lane.waiting_for_turn.cancel()
    lane.settled = _still_settled(
        lane.settled, {item.number for item in items if item.kind == "files"}, pulls.utc_now()
    )
    lane.prepared = {number: made for number, (made, _) in lane.settled.items()}
    lane.local_ready = set(lane.settled)
    lane.preempted = 0
    # Stable: each kind keeps its own order, and the lists the store gives come first.
    lane.queue = deque(sorted(items, key=lambda item: not _free(lane, item)))
    lane.changed.set()
    started = host.coordinator.start(
        _key(host.pulls), partial(_run_lane, app, host, lane), network=False
    )
    # A reason beside a start says the lane lists only what the store gives.
    return started, verdict.reason, len(items)


def _still_settled(
    settled: dict[int, tuple[LocalComparison, datetime | None]], named: set[int], now: datetime
) -> dict[int, tuple[LocalComparison, datetime | None]]:
    """The lists a new ask naming *named* keeps (`Lane.settled`): a closed pull request's
    while named, and a base branch's for :data:`FRESHNESS_WINDOW_S` after its fetch."""

    window = timedelta(seconds=FRESHNESS_WINDOW_S)
    return {
        number: (made, fetched_at)
        for number, (made, fetched_at) in settled.items()
        if number in named and (fetched_at is None or now - fetched_at < window)
    }


_UPSTREAM_STOPS: Final = frozenset(
    {
        "failed:rate_limited",
        "failed:network_error",
        "failed:github_unavailable",
    }
)
_STOPS: Final = frozenset(
    {
        "deferred:below_floor",
        "deferred:rate_hold",
        "deferred:self_ceiling",
        "deferred:offline",
        *_UPSTREAM_STOPS,
        "failed:unexpected",
        "preempted",
    }
)
# A cap is one kind's: reaching it drops the rest of that kind, and the other goes on.
_KIND_STOPS: Final = frozenset({"deferred:hourly_cap", "deferred:scan_cap"})


async def _run_lane(app: Any, host: PullHost, lane: Lane) -> None:
    # Nobody is looking at what the lane reads: every job it starts copies this context,
    # so what each spends counts toward speculative work's share of the ceiling, and each
    # gh call it makes serves the prefetch lane (:mod:`.gh_lanes`).
    try:
        with gh_budget.speculative(), gh_lanes.serving("prefetch"):
            await _work_lane(app, host, lane)
    finally:
        # A lane stopped before its end, as at shutdown, runs nothing it had queued, so it
        # holds nothing back from the cores walk either (:func:`reserved`).
        lane.queue.clear()


async def _run_item(app: Any, host: PullHost, lane: Lane, item: Item) -> ItemOutcome:
    try:
        if item.kind == "record":
            return await _record(host, lane, item)
        return await _files(app, host, lane, item)
    except asyncio.CancelledError:
        raise
    except Exception:
        # A bug, which the log names; the lane stops rather than repeat it.
        log.exception("a prefetch item failed")
        return "failed:unexpected"


async def _work_lane(app: Any, host: PullHost, lane: Lane) -> None:
    """Run the queue: one item from GitHub at a time, and beside it what costs GitHub
    nothing, the store's lists and their preparation, so a record that takes seconds holds
    up none of them. `running` reports the item from GitHub while one runs, else the first
    of the store's lists running."""

    github: asyncio.Task[ItemOutcome] | None = None
    reading: Item | None = None
    try:
        while True:
            while lane.queue or github is not None:
                # The lists already made local go before another wait for the store's turn,
                # which a preempted preparation asks for while a reader's job holds the store.
                if (
                    lane.queue
                    and not _free(lane, lane.queue[0])
                    and any(
                        item.kind == "files" and item.number not in lane.prepared
                        for item in lane.queue
                    )
                ):
                    try:
                        await _prepare_lists(host, lane)
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        # A bug, which the log names; each list then goes as it would have.
                        log.exception("preparing the prefetch's local lists failed")
                    # Again from the top: what it made local goes first, and a preparation a
                    # reader preempted waits for the store's next turn before anything else.
                    continue
                if lane.queue and _free(lane, lane.queue[0]):
                    first = lane.queue.popleft()
                    lane.running = reading or first
                    try:
                        await _run_local(app, host, lane, first)
                    finally:
                        lane.running = reading
                    continue
                if github is None and lane.queue:
                    reading = lane.queue.popleft()
                    lane.running = reading
                    github = asyncio.create_task(_run_item(app, host, lane, reading))
                    continue
                # The item from GitHub runs, and nothing else may start until it ends or a new
                # ask brings lists the store can give.
                assert github is not None and reading is not None
                lane.changed.clear()
                changed = asyncio.create_task(lane.changed.wait())
                try:
                    await asyncio.wait((github, changed), return_when=asyncio.FIRST_COMPLETED)
                finally:
                    changed.cancel()
                if github.done():
                    item, outcome = reading, github.result()
                    github, reading = None, None
                    lane.running = None
                    _after(lane, item, outcome)
            if lane.warm_requested and not lane.queue and _warming_allowed():
                lane.warm_requested = False
                await warm_offline_caches(app, host, lane)
                # A new ask may have queued items while warming ran and joined this lane;
                # loop back to drain lane.queue instead of dropping them on exit.
                if lane.queue:
                    continue
            break
    finally:
        if github is not None:
            github.cancel()
            await asyncio.wait((github,))
        lane.running = None


@dataclass(frozen=True, slots=True)
class WarmSummary:
    """What one bounded online-to-offline warming pass populated."""

    statuses: tuple[int, ...] = ()
    stack_members: tuple[int, ...] = ()
    stacks_refreshed: bool = False
    labels_refreshed: bool = False


def _listed_repository(served: ServedPulls) -> ListedRepository | None:
    published = served.published
    if isinstance(published, ListedRepository):
        return published
    try:
        owner, repo = pulls._owner_and_repo(published)  # pyright: ignore[reportPrivateUsage]
    except Exception:
        return None
    return ListedRepository(published.home, published.slug, owner, repo)


def _needs_status_warm(
    served: ServedPulls, number: int, now: datetime
) -> tuple[str, str, str] | None:
    """Return ``(owner, repo, reader)`` if *number* is an open cached PR missing fresh checks."""

    from metabrowser.builtin_plugins.github.pull_list import parse_stamp
    from metabrowser.builtin_plugins.github.pull_record import PullRecord, read_pull_record
    from metabrowser.builtin_plugins.github.pull_status import describes
    from metabrowser.builtin_plugins.github.pull_status_store import kept_status

    record = read_pull_record(served.home, served.slug, number)
    if not isinstance(record, PullRecord) or record.pull.state != "open":
        return None
    kept = kept_status(served.home, served.slug, number)
    if (
        kept.listed_checks is not None
        and kept.status is not None
        and describes(kept.status, head=record.pull.head.sha, base_ref=record.pull.base.ref)
        and now - parse_stamp(kept.status.observed_at) <= timedelta(seconds=FRESHNESS_WINDOW_S)
    ):
        return None
    try:
        owner, repo = pulls._owner_and_repo(served.published)  # pyright: ignore[reportPrivateUsage]
    except Exception:
        return None
    return owner, repo, record.reader


def _missing_stack_members(
    repository: ListedRepository,
    candidates: Sequence[int],
    *,
    limit: int,
) -> tuple[int, ...]:
    """Select up to *limit* visible stack members lacking a cached ``PullRecord``."""

    from metabrowser.builtin_plugins.github import pull_stacks
    from metabrowser.builtin_plugins.github.pull_record import PullRecord, read_pull_record

    cached = pull_stacks.read_stacks(repository)
    if cached is None or cached.snapshot is None:
        return ()
    all_stacks = [stack for page in cached.snapshot.pages for stack in page.stacks]
    if not all_stacks:
        return ()
    candidate_set = set(candidates)
    visible = [stack for stack in all_stacks if candidate_set.intersection(stack.pulls)]
    chosen = visible if visible else [stack for stack in all_stacks if stack.open]
    missing: list[int] = []
    seen: set[int] = set()
    for stack in chosen:
        for number in stack.pulls:
            if number in seen:
                continue
            seen.add(number)
            if not isinstance(
                read_pull_record(repository.home, repository.slug, number), PullRecord
            ):
                missing.append(number)
                if len(missing) >= limit:
                    return tuple(missing)
    return tuple(missing)


def _any_status_warm_needed(served: ServedPulls, candidates: Sequence[int], now: datetime) -> bool:
    return any(_needs_status_warm(served, number, now) is not None for number in candidates)


def _any_core_warm_needed(repository: ListedRepository, candidates: Sequence[int]) -> bool:
    from metabrowser.builtin_plugins.github import pull_labels, pull_stacks

    if pull_stacks.refresh_wanted(repository, retry=False):
        return True
    if _missing_stack_members(repository, candidates, limit=WARM_STACK_MEMBERS_PER_ASK):
        return True
    return bool(pull_labels.refresh_wanted(repository, retry=False))


def _budget_admitted(resource: gh_budget.BudgetResource, now: datetime) -> bool:
    return (
        not gh_budget.connectivity_would_defer(retry=False)
        and gh_budget.admission((resource,), now=now, speculative=True).admitted
    )


def _status_warm_decision(
    served: ServedPulls, number: int, now: datetime
) -> tuple[bool, tuple[str, str, str] | None]:
    if _repository_hold(served, now):
        return True, None
    return False, _needs_status_warm(served, number, now)


def _stacks_warm_decision(
    served: ServedPulls, repository: ListedRepository, now: datetime
) -> tuple[bool, bool]:
    from metabrowser.builtin_plugins.github import pull_stacks

    if _repository_hold(served, now):
        return True, False
    return False, pull_stacks.refresh_wanted(repository, retry=False)


def _labels_warm_decision(
    served: ServedPulls, repository: ListedRepository, now: datetime
) -> tuple[bool, bool]:
    from metabrowser.builtin_plugins.github import pull_labels

    if _repository_hold(served, now):
        return True, False
    return False, pull_labels.refresh_wanted(repository, retry=False)


async def _warming_due(served: ServedPulls, lane: Lane, now: datetime) -> bool:
    """Whether a bounded warming pass has due work and is outside its freshness guard."""

    if lane.warmed_at is not None and timedelta(0) <= now - lane.warmed_at < timedelta(
        seconds=FRESHNESS_WINDOW_S
    ):
        return False
    repository = _listed_repository(served)
    if repository is None:
        return False
    candidates = tuple(dict.fromkeys(lane.warm_candidates[:WARM_STATUS_PER_ASK]))
    until = answer_by()
    try:
        with one_wait(until):
            if (
                candidates
                and lane.used(lane.status_starts, now) < WARM_STATUS_PER_HOUR
                and (await _governor(served, resource="graphql")).admitted
                and await asyncio.to_thread(_any_status_warm_needed, served, candidates, now)
            ):
                return True
            return (await _governor(served, resource="core")).admitted and await asyncio.to_thread(
                _any_core_warm_needed, repository, candidates
            )
    except CatalogBusyError:
        return False


async def warm_offline_caches(
    app: Any,
    host: PullHost,
    lane: Lane,
    *,
    record_numbers: Sequence[int] | None = None,
) -> WarmSummary:
    """Bounded, cooperative online-to-offline warmer for statuses, stacks, and labels.

    Populates:
    1. ``PullStatus`` / ``PullChecks`` on the top prefetched open pull requests
       (bounded by :data:`WARM_STATUS_PER_ASK` and :data:`WARM_STATUS_PER_HOUR`, spending
       from the isolated ``graphql`` speculative ceiling).
    2. Visible native stack snapshot (``pull_stacks``) and missing stack member records
       (bounded by :data:`WARM_STACK_MEMBERS_PER_ASK`, reusing ``_record`` caps/refunds).
    3. Repository labels snapshot (``pull_labels``) when absent or stale.

    Yields immediately if ``ConnectivityCoordinator`` becomes offline/constrained/degraded,
    if a new foreground prefetch ask arrives (``lane.queue`` non-empty), or on cancellation.
    """

    if not _warming_allowed() or lane.queue:
        return WarmSummary()
    assert host.coordinator is not None
    served = host.pulls
    repository = _listed_repository(served)
    if repository is None:
        return WarmSummary()

    warmed_statuses: list[int] = []
    warmed_stack_members: list[int] = []
    stacks_refreshed = False
    labels_refreshed = False

    def _summary() -> WarmSummary:
        return WarmSummary(
            statuses=tuple(warmed_statuses),
            stack_members=tuple(warmed_stack_members),
            stacks_refreshed=stacks_refreshed,
            labels_refreshed=labels_refreshed,
        )

    candidates = tuple(
        dict.fromkeys(
            (lane.warm_candidates if record_numbers is None else record_numbers)[
                :WARM_STATUS_PER_ASK
            ]
        )
    )

    # 1. Warm PullStatus / PullChecks on top prefetched open PRs (GraphQL budget).
    if candidates:
        from metabrowser.builtin_plugins.github.pull_status_read import keep_pull_status

        for number in candidates:
            if not _warming_allowed() or lane.queue:
                break
            now = pulls.utc_now()
            if lane.used(lane.status_starts, now) >= WARM_STATUS_PER_HOUR:
                break
            if host.running(number):
                continue
            if not _budget_admitted("graphql", now):
                break
            decided = await decide_again(partial(_status_warm_decision, served, number, now))
            if decided is None:
                return _summary()
            held, needed = decided
            if held:
                break
            if needed is None:
                continue
            owner, repo, reader = needed
            try:
                with (
                    gh_budget.speculative(),
                    gh_lanes.serving("prefetch"),
                    gh_budget.track_spending() as spend,
                ):
                    status = await keep_pull_status(
                        served.published,
                        owner,
                        repo,
                        number,
                        reader=reader,
                        now=pulls.utc_now,
                        slot=host.coordinator.slot(),
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                log.debug("online status warming failed for pull %s", number, exc_info=True)
                break
            if spend.total > 0:
                lane.status_starts.append(now)
            if status is None:
                break
            warmed_statuses.append(number)

    # 2. Warm visible stack snapshot and missing member records (REST core budget).
    if _warming_allowed() and not lane.queue:
        from metabrowser.builtin_plugins.github import pull_stacks, pull_stacks_route

        now = pulls.utc_now()
        if _budget_admitted("core", now):
            held = False
            try:
                stacks_decided = await decide_again(
                    partial(_stacks_warm_decision, served, repository, now)
                )
                if stacks_decided is None:
                    return _summary()
                held, stacks_due = stacks_decided
                if not held and stacks_due:
                    stack_key = pull_stacks_route.job_key(repository)
                    with gh_budget.speculative(), gh_lanes.serving("background"):
                        started = host.coordinator.start(
                            stack_key,
                            partial(
                                pull_stacks.refresh_stacks,
                                repository,
                                slot=host.coordinator.slot(),
                                retry=False,
                            ),
                            network=False,
                        )
                    if started in {"started", "joined"}:
                        await _wait(host, stack_key)
                        stacks_refreshed = True
            except asyncio.CancelledError:
                raise
            except Exception:
                log.debug("online stacks snapshot warming failed", exc_info=True)

            if not held and _warming_allowed() and not lane.queue:
                missing_members = await decide_again(
                    partial(
                        _missing_stack_members,
                        repository,
                        candidates,
                        limit=WARM_STACK_MEMBERS_PER_ASK,
                    )
                )
                if missing_members is None:
                    return _summary()
                for member in missing_members:
                    if not _warming_allowed() or lane.queue:
                        break
                    with gh_budget.speculative(), gh_lanes.serving("background"):
                        outcome = await _record(host, lane, Item("record", member, named=True))
                    if outcome == "refreshed":
                        warmed_stack_members.append(member)
                    elif outcome in _STOPS or outcome in _KIND_STOPS:
                        break

    # 3. Warm repository labels snapshot (REST core budget).
    if _warming_allowed() and not lane.queue:
        from metabrowser.builtin_plugins.github import pull_labels

        now = pulls.utc_now()
        if _budget_admitted("core", now):
            try:
                labels_decided = await decide_again(
                    partial(_labels_warm_decision, served, repository, now)
                )
                if labels_decided is None:
                    return _summary()
                held, labels_due = labels_decided
                if not held and labels_due:
                    labels_key = pull_labels.labels_job_key(repository.source)
                    with gh_budget.speculative(), gh_lanes.serving("background"):
                        started = host.coordinator.start(
                            labels_key,
                            partial(
                                pull_labels.refresh_labels,
                                repository,
                                slot=host.coordinator.slot(),
                                retry=False,
                            ),
                            network=False,
                        )
                    if started in {"started", "joined"}:
                        await _wait(host, labels_key)
                        labels_refreshed = True
            except asyncio.CancelledError:
                raise
            except Exception:
                log.debug("online labels warming failed", exc_info=True)

    if not lane.queue and _warming_allowed():
        lane.warmed_at = pulls.utc_now()
    return _summary()


async def _run_local(app: Any, host: PullHost, lane: Lane, first: Item) -> None:
    """The lists the store gives from the queue's head, up to :data:`LOCAL_LISTS_AT_ONCE`
    at once: each that ends lets the next one start, so a slow diff holds up none behind
    it, as waiting for the slowest of each four did (#972's 1.1 s kept #977 pending through
    the quick demo's last hold, 2026-11-30)."""

    running: dict[asyncio.Task[ItemOutcome], Item] = {}

    def start(item: Item) -> None:
        running[asyncio.create_task(_run_item(app, host, lane, item))] = item

    start(first)
    try:
        while running:
            while len(running) < LOCAL_LISTS_AT_ONCE and lane.queue and _free(lane, lane.queue[0]):
                start(lane.queue.popleft())
            done, _pending = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                _after(lane, running.pop(task), task.result())
    finally:
        for task in running:
            task.cancel()
        if running:
            await asyncio.wait(running)


def _after(lane: Lane, item: Item, outcome: ItemOutcome) -> None:
    lane.note(item, outcome)
    # A list the store gives costs GitHub nothing, so neither the governor's refusal,
    # an upstream/network failure, nor the cap of lists drops one queued; only an
    # unexpected bug or preemption drops local items too.
    if outcome in _STOPS:
        keep_local = outcome.startswith("deferred:") or outcome in _UPSTREAM_STOPS
        lane.queue = deque(other for other in lane.queue if keep_local and _free(lane, other))
    elif outcome in _KIND_STOPS:
        lane.queue = deque(
            other for other in lane.queue if other.kind != item.kind or _free(lane, other)
        )


def _free(lane: Lane, item: Item) -> bool:
    """Whether *item* is a list the store gives, which the lane asks no governor for."""

    return item.kind == "files" and item.number in lane.local_ready


def _listable_heads(
    served: ServedPulls, numbers: list[int]
) -> tuple[dict[int, tuple[str, str, str | None]], set[int]]:
    """Which of *numbers* to list from a head and base branch, with a closed one's
    ``base.sha``, and which a record's comparison lists. Blocking and bounded: a record, a
    catalog row, and a cached core each, through their caches."""

    from metabrowser.builtin_plugins.github.pull_files_route import list_source

    heads: dict[int, tuple[str, str, str | None]] = {}
    recorded: set[int] = set()
    for number in numbers:
        source = list_source(served.home, served.slug, number)
        if source == "record":
            recorded.add(number)
        elif source is not None:
            heads[number] = source
    return heads, recorded


async def _prepare_lists(host: PullHost, lane: Lane) -> None:
    """Make the queued lists local where the store can give them, then queue those first.

    A list is made only for a pull request whose cached list is not current
    (:func:`~.pull_files_route.list_source`). For one whose record has no comparison of its
    newest known head, an open one is compared from its base branch as the origin has it
    now, and a closed or merged one from its ``base.sha``, as GitHub's list is, and its list
    is the store's manifest with no GitHub request (:mod:`.pull_files_refresh`). A closed
    one whose head and base commit the store holds is listed before any fetch, since neither
    moves; the heads the store lacks and every base branch named then arrive in one fetch
    (:func:`~metabrowser.cache.pull_refs.fetch_pull_heads`). This runs at the store's turn
    as background work, which a reader's job preempts (:class:`~metabrowser.mirror_refresh.
    StoreTurn`): what it made local stays, and the rest is prepared again at the next turn,
    up to :data:`PREPARE_PREEMPTIONS` times, after which, as after a fetch that failed, they
    go to GitHub. The lists the store gives go first, since each takes tens of milliseconds
    where a record takes seconds.
    """

    prepared = lane.prepared
    numbers = sorted({item.number for item in lane.queue if item.kind == "files"} - prepared.keys())
    for number in numbers:
        lane.prepared[number] = None
    if not numbers or host.store_turn is None:
        return
    # A job in the event log: on the Diff summary's path, since a list it makes local is
    # one GitHub need not answer.
    work = asyncio.get_running_loop().create_task(
        event_log.job(
            _prepare_at_turn(host, lane, numbers),
            "pull_prefetch.prepare_lists",
            attrs={"pulls": len(numbers)},
        )
    )
    try:
        await asyncio.wait((work,))
    except asyncio.CancelledError:
        work.cancel()
        await asyncio.wait((work,))
        raise
    # Stable: each kind keeps its own order, and the lists the store gives come first,
    # whichever ask's queue this is now, since what this made is the lane's.
    lane.queue = deque(
        sorted(
            lane.queue,
            key=lambda item: not (item.kind == "files" and item.number in lane.local_ready),
        )
    )
    if lane.prepared is not prepared:
        # A newer ask replaced this one's queue and cancelled what was left of this; the
        # lists this made stay made, and the newer ask's are prepared next.
        return
    if work.cancelled():
        lane.preempted += 1
        if lane.preempted <= PREPARE_PREEMPTIONS:
            # Not tried yet: the lane asks for the store's turn again before it lists them,
            # which comes once the reader's job is done.
            for number in numbers:
                if number not in lane.local_ready:
                    lane.prepared.pop(number, None)
        log.debug("a reader's job preempted the prefetch's local lists")
    else:
        work.result()


async def _prepare_at_turn(host: PullHost, lane: Lane, numbers: list[int]) -> None:
    from metabrowser.builtin_plugins.github.checkout import CheckoutRepository, attached_store
    from metabrowser.builtin_plugins.github.pull_list import LocalComparison
    from metabrowser.cache.pull_refs import (
        PullRefError,
        branch_endpoints,
        commits_present,
        comparison_endpoints,
    )
    from metabrowser.git.process import GitError

    gate = asyncio.Semaphore(MERGE_BASES_AT_ONCE)

    async def prepare(
        published: PublishedSource,
        number: int,
        source: tuple[str, str, str | None],
        held: set[str],
        fetched_at: datetime | None,
    ) -> None:
        head, base_ref, base_sha = source
        async with gate:
            try:
                if head not in held or (base_sha is not None and base_sha not in held):
                    return
                endpoints = (
                    await branch_endpoints(published, head=head, base_branch=base_ref)
                    if base_sha is None
                    else await comparison_endpoints(
                        published, head=head, base_sha=base_sha, base_branch=None, open_pull=False
                    )
                )
            except (PullRefError, GitError) as exc:
                log.debug("pull request %s is listed from GitHub: %r", number, exc)
                return
        # A merge base that is the head lists nothing: a pull request merged into its base
        # since the list of pull requests was read. GitHub's list says what it was.
        if endpoints is not None and endpoints.base != head:
            made = LocalComparison(published.git_dir, endpoints.base, head, base_ref=base_ref)
            lane.prepared[number] = made
            lane.local_ready.add(number)
            if base_sha is not None:
                lane.settled[number] = (made, None)
            elif fetched_at is not None:
                lane.settled[number] = (made, fetched_at)

    def shas(chosen: dict[int, tuple[str, str, str | None]]) -> list[str]:
        return [sha for head, _, base in chosen.values() for sha in (head, base) if sha]

    served = host.pulls
    heads, recorded = await asyncio.to_thread(_listable_heads, served, numbers)
    lane.local_ready |= recorded
    # What the event log's job says it found: lists the record gives, then the rest by how
    # they are listed.
    event_log.current().set(recorded=len(recorded), listable=len(heads))
    if not heads:
        return
    # A closed pull request whose head and base commit the store holds needs no fetch:
    # neither moves, so its list is GitHub's as it is. Reading what the store holds needs
    # no turn at the store, which only fetching into it does, so these are made at once,
    # even while a reader's job fetches.
    held_now = served.published
    if isinstance(held_now, CheckoutRepository):
        held_now = attached_store(held_now)
    rest = heads
    if held_now is not None and not isinstance(held_now, ListedRepository):
        held = await commits_present(held_now, shas(heads))
        closed = {
            number: source
            for number, source in heads.items()
            if source[2] is not None and source[0] in held and source[2] in held
        }
        await asyncio.gather(
            *(prepare(held_now, n, source, held, None) for n, source in closed.items())
        )
        rest = {number: source for number, source in heads.items() if number not in closed}
        # An open one whose head the store holds is listed from its base branch as the store
        # has it while that was fetched inside FRESHNESS_WINDOW_S, as a reader's page
        # takes a mirror fetched that recently as fresh; older, it waits for the fetch.
        opened = {
            n: source for n, source in rest.items() if source[2] is None and source[0] in held
        }
        since = await _fresh_since(held_now, lane, {base for _, base, _ in opened.values()})
        if since is not None:
            await asyncio.gather(
                *(prepare(held_now, n, source, held, since) for n, source in opened.items())
            )
            rest = {number: source for number, source in rest.items() if number not in opened}
        event_log.current().set(
            held_closed=len(closed), held_open=len(opened) if since is not None else 0
        )
    event_log.current().set(to_fetch=len(rest))
    if not rest:
        return
    if len(rest) < len(heads):
        # The lists just made go before the wait for the store's turn, which may be a
        # reader's whole job: the rest are prepared again when the lane comes back for them.
        for number in rest:
            lane.prepared.pop(number, None)
        return
    assert host.store_turn is not None
    me = asyncio.current_task()
    assert me is not None
    lane.waiting_for_turn = me
    try:
        async with host.store_turn(me.cancel):
            lane.waiting_for_turn = None
            await _fetch_and_prepare(host, lane, rest, prepare, shas)
    finally:
        if lane.waiting_for_turn is me:
            lane.waiting_for_turn = None


async def _store_fetched_at(published: PublishedSource) -> datetime | None:
    """When *published* last fetched its branches, as a UTC ``datetime``, or ``None``."""

    from metabrowser.cache.acquire import store_last_fetch_at

    stamp = await asyncio.to_thread(store_last_fetch_at, published)
    return None if stamp is None else datetime.fromisoformat(stamp.replace("Z", "+00:00"))


async def _fresh_since(published: PublishedSource, lane: Lane, bases: set[str]) -> datetime | None:
    """The oldest of *bases*' last fetches, by the store's refresh of every branch or the
    lane's own, when each is inside :data:`FRESHNESS_WINDOW_S`; else ``None``."""

    if not bases:
        return None
    stored = await _store_fetched_at(published)
    now = pulls.utc_now()
    times = [
        max(filter(None, (stored, lane.bases_fetched.get(base))), default=None) for base in bases
    ]
    if any(at is None or now - at >= timedelta(seconds=FRESHNESS_WINDOW_S) for at in times):
        return None
    return min(at for at in times if at is not None)


async def _prepare_held_offline(
    published: PublishedSource,
    lane: Lane,
    rest: dict[int, tuple[str, str, str | None]],
    held: set[str],
    prepare: Callable[
        [PublishedSource, int, tuple[str, str, str | None], set[str], datetime | None],
        Awaitable[None],
    ],
) -> None:
    """Prepare locally held lists offline using the store's real fetch time and drop unheld ones."""

    stored_at = await _store_fetched_at(published)
    locally_held = {
        number: source
        for number, source in rest.items()
        if source[0] in held and (source[2] is None or source[2] in held)
    }
    if locally_held:
        await asyncio.gather(
            *(prepare(published, n, source, held, stored_at) for n, source in locally_held.items())
        )
    unprepared = {number for number in rest if number not in lane.local_ready}
    if unprepared:
        lane.queue = deque(
            other
            for other in lane.queue
            if not (other.kind == "files" and other.number in unprepared)
        )


async def _fetch_and_prepare(
    host: PullHost,
    lane: Lane,
    rest: dict[int, tuple[str, str, str | None]],
    prepare: Callable[
        [PublishedSource, int, tuple[str, str, str | None], set[str], datetime | None],
        Awaitable[None],
    ],
    shas: Callable[[dict[int, tuple[str, str, str | None]]], list[str]],
) -> None:
    """At the store's turn: fetch what *rest* needs, then make the lists it brought."""

    from metabrowser.builtin_plugins.github.checkout import (
        CheckoutRepository,
        attach_store_for_lists,
    )
    from metabrowser.cache.pull_refs import PullRefError, commits_present, fetch_pull_heads
    from metabrowser.git.process import GitError, GitTimeoutError

    published = host.pulls.published
    if isinstance(published, CheckoutRepository):
        # A served checkout attaches its store when a reader first compares; the lists
        # attach it sooner, since a store is what lists them without GitHub.
        published = await attach_store_for_lists(published)
    if published is None or isinstance(published, ListedRepository):
        return
    now = pulls.utc_now()
    if (
        lane.heads_held_until is not None
        and lane.heads_held_offline
        and lane.heads_held_at is not None
        and gh_budget.network_error_recovered("network_error", lane.heads_held_at)
    ):
        lane.heads_held_until = None
        lane.heads_held_offline = False
        lane.heads_held_at = None
    if lane.heads_held_until is not None and now < lane.heads_held_until:
        if lane.heads_held_offline:
            held = await commits_present(published, shas(rest))
            await _prepare_held_offline(published, lane, rest, held, prepare)
        return
    started = time.monotonic()
    held = await commits_present(published, shas(rest))
    missing = [number for number, (head, _, _) in rest.items() if head not in held]
    try:
        # Prefetch is background work and intentionally takes no Tier 3 network slot
        # (``slot_factory=None``); ``store_turn(me.cancel)`` preempts it immediately.
        await fetch_pull_heads(
            published, missing, base_branches=sorted({base for _, base, _ in rest.values()})
        )
    except (PullRefError, GitError) as exc:
        lane.heads_held_until = now + timedelta(seconds=FRESHNESS_WINDOW_S)
        is_network_error = (
            isinstance(exc, PullRefError) and exc.state == "network_error"
        ) or isinstance(exc, GitTimeoutError)
        lane.heads_held_offline = is_network_error
        lane.heads_held_at = utc_stamp(now) if is_network_error else None
        log.debug("the prefetch could not fetch %d heads: %r", len(rest), exc)
        if is_network_error:
            await _prepare_held_offline(published, lane, rest, held, prepare)
        return
    lane.heads_held_until = None
    lane.heads_held_offline = False
    lane.heads_held_at = None
    log.debug(
        "the prefetch fetched %d heads and their base branches in %.0f ms",
        len(missing),
        (time.monotonic() - started) * 1000,
    )
    for base in {base for _, base, _ in rest.values()}:
        lane.bases_fetched[base] = now
    # A closed pull request's base commit is its base branch's as it was, which the
    # fetch of that branch brings when it is still on it; one that is not is listed
    # from GitHub rather than fetched alone here.
    held = await commits_present(published, shas(rest))
    await asyncio.gather(*(prepare(published, n, source, held, now) for n, source in rest.items()))


def _refund(starts: deque[datetime], at: datetime) -> None:
    """Give back the start counted *at*, if the hour has not already pruned it."""

    with contextlib.suppress(ValueError):
        starts.remove(at)


async def _wait(host: PullHost, key: str) -> bool:
    """Wait for the job under *key*, never cancelling it; whether it ran to its end."""

    assert host.coordinator is not None
    job = host.coordinator.job(key)
    if job is None:
        return True
    await asyncio.wait((job,))
    return not job.cancelled()


async def _record(host: PullHost, lane: Lane, item: Item) -> ItemOutcome:
    from metabrowser.builtin_plugins.github.pull_route import record_and_freshness
    from metabrowser.builtin_plugins.github.served_pull import written_without_store

    if host.start_background is None or host.job_key is None:
        return "skipped:unsupported"
    if host.running(item.number):
        return "joined"
    served = host.pulls
    held, freshness = await asyncio.to_thread(record_and_freshness, served, item.number)
    if held is None:
        if not item.named:
            return "skipped:not_cached"
    elif freshness is None or freshness.verdict != "changed":
        # `checks`: only an open pull request's status is due, which its visible page reads.
        return f"skipped:{freshness.verdict if freshness is not None else 'unverified'}"
    else:
        companion = await served.companion(item.number)
        companion.saw_record(
            held.fetched_at, without_store=written_without_store(held), freshness=freshness
        )
        # The record's own due rule, not its status's: a background record reads no status,
        # so one whose status alone is due, as a prefetched record's is, has nothing to read.
        if not companion.record_due(pulls.utc_now(), window_s=FRESHNESS_WINDOW_S):
            return "skipped:not_due"
    if gh_budget.connectivity_would_defer(retry=False):
        return "failed:network_error"
    verdict = await _governor(served)
    if not verdict.admitted:
        return f"deferred:{verdict.reason}"
    catalog = await asyncio.to_thread(read_catalog, served.home, served.slug)
    # One publication, however many pages its scan read: the revision moves with each page.
    scan = f"{catalog.epoch}:{catalog.fetched_at}" if catalog is not None else None
    if scan != lane.scan:
        lane.scan, lane.scan_used = scan, 0
    now = pulls.utc_now()
    if lane.scan_used >= RECORDS_PER_SCAN:
        return "deferred:scan_cap"
    if lane.used(lane.record_starts, now) >= RECORDS_PER_HOUR:
        return "deferred:hourly_cap"
    with gh_budget.track_spending() as spend:
        started = host.start_background(item.number)
    if started != "started":
        return started if started == "joined" else f"skipped:{started}"
    lane.scan_used += 1
    lane.record_starts.append(now)
    if not await _wait(host, host.job_key(item.number)):
        # A reader's job cancelled it: what it spent is in the governor's observations, and
        # the place it took in the caps is given back.
        if lane.scan == scan:
            lane.scan_used -= 1
        _refund(lane.record_starts, now)
        return "preempted"
    if spend.total == 0:
        # Zero GitHub points spent (304 Not Modified, cached-only hit, or offline skip):
        # refund the cap slot so free/offline runs never burn prefetch budget (D6).
        if lane.scan == scan:
            lane.scan_used = max(0, lane.scan_used - 1)
        _refund(lane.record_starts, now)
    outcome = (await served.companion(item.number)).outcome()
    # An outcome from before this job says nothing of it, as after an unexpected error.
    if outcome is None or outcome["at"] < utc_stamp(now):
        return "failed:unknown"
    return "refreshed" if outcome["outcome"] == "succeeded" else f"failed:{outcome['outcome']}"


async def _files(app: Any, host: PullHost, lane: Lane, item: Item) -> ItemOutcome:
    from metabrowser.builtin_plugins.github.pull_files_route import (
        FilesRefreshRequest,
        files_job_key,
        files_refresh_wanted,
        files_view,
        start_files_refresh,
    )
    from metabrowser.builtin_plugins.github.pull_list import read_files_refresh

    view = files_view(app, item.number)
    if view.repository is None or view.coordinator is None:
        return "skipped:not_github"
    if view.refreshing:
        return "joined"
    ask = FilesRefreshRequest(item.number, False)
    wanted, local = await asyncio.to_thread(
        files_refresh_wanted, view, ask, lane.prepared.get(item.number)
    )
    if not wanted:
        return "skipped:not_due"
    # A list the store gives needs no GitHub and is not counted, so the governor is not
    # asked for it (review B1 of #737). One Git cannot give after all falls through to
    # GitHub's, which `may_ask_github` admits as any list from GitHub is admitted, unless
    # the ask wanted only what the store gives.
    # When the list was counted toward the hour's cap, which a preempted job gives back.
    counted: list[datetime] = []
    if local is None and item.local:
        return "skipped:not_local"
    if local is None:
        admitted = await _admit_from_github(host, lane)
        if isinstance(admitted, str):
            return admitted
        counted.append(admitted)
    now = pulls.utc_now()
    refused: list[ItemOutcome] = []

    async def may_ask_github() -> bool:
        if item.local:
            refused.append("skipped:not_local")
            return False
        admitted = await _admit_from_github(host, lane)
        if isinstance(admitted, str):
            refused.append(admitted)
            return False
        counted.append(admitted)
        return True

    with gh_budget.track_spending() as spend:
        started = start_files_refresh(
            view,
            ask,
            wanted=True,
            local=local,
            background=True,
            fallback=may_ask_github if local is not None else None,
        )
    if started != "started":
        for at in counted:
            _refund(lane.file_starts, at)
        return started if started == "joined" else f"skipped:{started}"
    if not await _wait(host, files_job_key(view.repository, item.number)):
        for at in counted:
            _refund(lane.file_starts, at)
        return "preempted"
    if refused:
        # Git could not give the list and GitHub's was not read: nothing was published.
        return refused[0]
    if spend.total == 0 and counted:
        # Zero GitHub points spent (304 Not Modified, cached-only hit, or offline skip):
        # refund the cap slot so free/offline runs never burn prefetch budget (D6).
        for at in counted:
            _refund(lane.file_starts, at)
    stamp = await asyncio.to_thread(
        read_files_refresh, view.repository.home, view.repository.slug, item.number
    )
    if stamp is None or stamp.at < utc_stamp(now):
        return "failed:unknown"
    return "refreshed" if stamp.outcome == "succeeded" else f"failed:{stamp.outcome}"


async def _admit_from_github(host: PullHost, lane: Lane) -> datetime | ItemOutcome:
    """When a list from GitHub was counted toward the hour's cap, or why it may not be read."""

    if gh_budget.connectivity_would_defer(retry=False):
        return "failed:network_error"
    verdict = await _governor(host.pulls)
    if not verdict.admitted:
        return f"deferred:{verdict.reason}"
    now = pulls.utc_now()
    if lane.used(lane.file_starts, now) >= FILES_PER_HOUR:
        return "deferred:hourly_cap"
    lane.file_starts.append(now)
    return now


class BudgetWire(TypedDict):
    per_scan: int
    scan: str | None
    scan_used: int
    per_hour: int
    hour_used: int


class FilesBudgetWire(TypedDict):
    per_hour: int
    hour_used: int


class CeilingWire(TypedDict):
    """Rolling-hour automatic budget ceilings reported on ``GET pulls-prefetch``.

    ``per_hour``, ``hour_used``, ``speculative_per_hour``, ``speculative_hour_used``, and
    ``prefetch_reserved`` report the REST ``core`` ceiling and speculative share (the
    resource consumed by prefetch record and files reads). ``walk_hour_used`` reports what
    the cores walk spent in the rolling hour, which bills GitHub's separate ``graphql``
    ceiling (``AUTOMATIC_GRAPHQL_PER_HOUR`` / ``SPECULATIVE_GRAPHQL_PER_HOUR``) and can
    therefore exceed ``speculative_hour_used`` (REST ``core``).
    """

    # REST core automatic ceiling and spend over the rolling hour.
    per_hour: int
    hour_used: int
    # Speculative work's share of the REST core ceiling, and what it has spent: at or past
    # it the governor refuses the lane with ``self_ceiling`` though the ceiling itself has room.
    speculative_per_hour: int
    speculative_hour_used: int
    # REST core share currently reserved for active or recent lanes (:func:`reserved`,
    # ``resource="core"``), alongside the GraphQL points the cores walk has spent this hour.
    prefetch_reserved: int
    walk_hour_used: int


class GovernorWire(TypedDict):
    floor: float
    admits: bool
    reason: str | None
    held_until: str | None
    observed: dict[str, gh_budget.ObservationWire]
    # What this process's automatic work may spend in a rolling hour, and has.
    ceiling: CeilingWire


class PrefetchEnvelope(TypedDict):
    source: str | None
    running: ItemWire | None
    queued: list[ItemWire]
    records: BudgetWire
    files: FilesBudgetWire
    governor: GovernorWire
    recent: list[OutcomeWire]


def _wire(item: Item) -> ItemWire:
    return ItemWire(kind=item.kind, number=item.number)


async def prefetch_envelope(host: PullHost | None) -> PrefetchEnvelope:
    """The lane as memory has it, read on the event loop that changes it.

    Only the catalog's persisted rate hold is read from disk, off the loop, first.
    """

    verdict = _GovernorVerdict(True)
    if host is not None:
        verdict = await _governor(host.pulls)
    now = pulls.utc_now()
    lane = lane_of(host.pulls) if host is not None else Lane()
    if host is None:
        if gh_budget.connectivity_would_defer(retry=False):
            verdict = _GovernorVerdict(False, "offline")
        else:
            budget = gh_budget.admission(("core",), now=now, speculative=True)
            verdict = _GovernorVerdict(budget.admitted, budget.reason)
    return PrefetchEnvelope(
        source=host.pulls.source if host is not None else None,
        running=_wire(lane.running) if lane.running is not None else None,
        queued=[_wire(item) for item in lane.queue],
        records=BudgetWire(
            per_scan=RECORDS_PER_SCAN,
            scan=lane.scan,
            scan_used=lane.scan_used,
            per_hour=RECORDS_PER_HOUR,
            hour_used=lane.used(lane.record_starts, now),
        ),
        files=FilesBudgetWire(per_hour=FILES_PER_HOUR, hour_used=lane.used(lane.file_starts, now)),
        governor=GovernorWire(
            floor=gh_budget.BACKGROUND_FLOOR,
            admits=verdict.admitted,
            reason=verdict.reason,
            held_until=gh_budget.held_until(now),
            observed=gh_budget.observations(now),
            ceiling=CeilingWire(
                per_hour=gh_budget.AUTOMATIC_CORE_PER_HOUR,
                hour_used=gh_budget.automatic_spent(now, resource="core"),
                speculative_per_hour=gh_budget.SPECULATIVE_CORE_PER_HOUR,
                speculative_hour_used=gh_budget.speculative_spent(now, resource="core"),
                prefetch_reserved=reserved(now, resource="core"),
                walk_hour_used=gh_budget.walk_spent(now),
            ),
        ),
        recent=list(lane.recent),
    )


__all__ = [
    "ASKED_WITHIN_S",
    "FILES_PER_HOUR",
    "MAX_PREFETCH_NUMBERS",
    "POINTS_PER_FILES_LIST",
    "POINTS_PER_RECORD",
    "POINTS_PER_STATUS",
    "PREFETCH_ROUTE",
    "RECORDS_PER_HOUR",
    "RECORDS_PER_SCAN",
    "WARM_STACK_MEMBERS_PER_ASK",
    "WARM_STATUS_PER_ASK",
    "WARM_STATUS_PER_HOUR",
    "Lane",
    "PrefetchEnvelope",
    "PrefetchRequest",
    "PrefetchRequestError",
    "WarmSummary",
    "forget_lanes",
    "lane_of",
    "note_viewed",
    "prefetch_envelope",
    "prefetch_request",
    "request_prefetch",
    "reserved",
    "warm_offline_caches",
]
