"""The account's GitHub rate budget as its responses report it, and whether background work may spend it.

Every response :func:`~.gh.gh_api` and :func:`~.gh.gh_graphql` parse, refusals and ``304``
answers included, carries ``x-ratelimit-limit``, ``-remaining``, ``-reset`` (epoch seconds),
``-used``, and ``-resource``, ``core`` for REST and ``graphql`` for GraphQL (seen on both
on 2026-11-11). :func:`observe` keeps the newest of each resource for this process, until
its reset. A ``rate_limited`` refusal holds every resource until its ``reset_at``, or for a
freshness window when GitHub gave none (:func:`hold`).

The budget belongs to the account, not to Metabrowser: at the start of that measurement
the account had already spent 416 core and 162 GraphQL points of the hour from other
clients. So background work is admitted only while each observed resource it spends has
more than :data:`BACKGROUND_FLOOR` of its limit remaining and no hold applies
(:func:`admission`). With nothing observed it is admitted, and its first response is
observed.

Four kinds of work go below the floor, and only a hold stops them (the owner's rule,
2026-11-22):

- a reader's own action (Retry, Refresh, Fetch), which is never asked;
- the probes of the pull request on a visible page, conditional reads GitHub does not
  count when it answers ``304``; and
- the full read of a change such a probe finds, or the catalog reports, on that pull
  request: the floor is a reserve for the reader, and this is the page the reader is
  looking at; and
- for the same reason, the probe of a visible list, the scan a change it finds starts,
  the scan of the open pull requests' statuses a change or a moved base starts and its
  re-read of answers GitHub was still computing (:mod:`.pull_status_scan`), and the
  cores of the rows on screen (:func:`.pull_cores.request_preparation`), which this
  process's own ceiling still holds.

Everything else automatic stops below it: prefetch, backfill, the cores walk, stacks,
labels, the timeline, the periodic scans of the catalog and of its statuses, and the
files read, which ask :func:`admission`, and the reads a visible page's clock alone asks for, a record's
:data:`~.served_pull.FULL_REFRESH_S` full read (:meth:`.served_pull.ServedPull.below_floor`)
and an open one's status once a window, which spends GraphQL and so waits below that
budget's floor alone (:meth:`.served_pull.ServedPull.status_below_floor`).

The observations and the hold are this process's, and belong to the account the last
account check named (:func:`note_account`, called by :func:`~.gh.gh_account` and
:func:`~.gh.gh_active_account`): a switch to another account forgets both, since its
token has its own budget. A response already in flight when the account changed can
still be observed for the new one until its next check, at most one refresh's requests.
``remaining`` is the account's, so several servers on one account stop together.

Beside the account's budget this process keeps a ceiling on its own automatic work,
:data:`AUTOMATIC_CORE_PER_HOUR`. What the process spends it counts itself (:func:`spent`):
one for each REST answer that is not ``304``, and each GraphQL query's reported cost, in
the hour before now. ``x-ratelimit-used`` cannot count it, being the account's counter:
two of one process's responses 204 s apart differed by 208 calls, one of them its own, and
on 2026-11-22 the account's GraphQL ``remaining`` fell 433 points between two of one
script's queries a moment apart, each of cost 1. A reader's own action is not counted
(:func:`readers_own`), and is never limited. Past the ceiling (:func:`over_ceiling`),
background work is not admitted, probes slow to the full-read interval, and full reads to
:data:`CEILING_FULL_READ_S`, until enough of the hour's spending is an hour old.

Speculative work, which nobody is looking at, has its own share of that ceiling,
:data:`SPECULATIVE_CORE_PER_HOUR`: the prefetch of records and files lists, the catalog's
backfill past every reader's prefix, the cores walk past the rows on screen, and the label
set's periodic read. It runs inside :func:`speculative`, so what it spends counts toward
the share as well as the ceiling, and it asks :func:`admission` with ``speculative=True``,
which refuses it with ``self_ceiling`` once the share is spent. What is on screen, the
probes, the reads their changes start, the cores of visible rows, stacks, and the
timeline, is never refused for the share, so it keeps the rest of the ceiling whatever
speculative work spent (the owner's rule on review A1 of #737: what is on screen updates
within seconds, everything else every minute or two, inside the rate limit).

Inside the share the catalog's backfill past every reader's prefix and the prefetch go
before the cores walk past the rows on screen, whose cost grows with the catalog. The walk
runs inside ``speculative(walk=True)`` and asks with ``reserved`` set to what the
prefetch's caps can still spend this hour while a lane has work queued or running, to a
scan's records while a page has asked for the lane lately, and to nothing for a lane no
page asks for (:func:`.pull_prefetch.reserved`). So a walk that spends first does not
refuse the prefetch before its own caps do (review B1 of #737, review A1 of #761), and a
walk nobody's prefetch is asked beside spends the rest of the share (review D1 of #737).
The walk also waits while the backfill has pages the budget admits (review A2 of #761).
The backfill reserves nothing for anyone: it reads a page of rows a GraphQL point, once
per catalog epoch, and Quick Search across every state and the ref chooser's pull
requests by branch are complete only once it has.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final, Literal, TypedDict

from metabrowser.cache.paths import source_directory, source_pulls_directory
from metabrowser.connectivity import current_connectivity, is_manual_offline
from metabrowser.home import (
    PrivateStorageError,
    ensure_private_directory,
    read_private_file_bounded,
    write_private_file_atomic,
)
from metabrowser.network_cause import GITHUB_API_HOST

log = logging.getLogger(__name__)

# A reserve for the reader and the account's other clients, not a measure of Metabrowser's
# own use. Below it only a reader's own action and a change found on the pull request on
# screen are read (the module docstring has the rule). A full read costs at most 6 core
# points, the pull and five parts of a page each, now that the account checks are
# conditional (:func:`~.gh.gh_account`), so 1,250 of 5,000 cover 200 such reads, a
# reader's Refresh or a change a probe found, with room beside them for the point a probe
# costs when GitHub answers it ``200``. That was measured when a record read its check runs
# and status; it reads three parts now, 4 points, and its status a GraphQL point, so the
# same floor covers about 300.
BACKGROUND_FLOOR: Final = 0.25
# How long a refusal that named no reset time holds: the refresh coordinator's window, as
# ``pull_list_refresh`` waits after one.
UNKNOWN_RESET_HOLD_S: Final = 60.0
# What this process's automatic work may spend in a rolling hour, tracked separately per
# GitHub resource (``core`` REST and ``graphql``), since GitHub grants 5,000 REST ``core``
# points/hour and an independent 5,000 GraphQL points/hour. Six Metabrowser servers ran on
# one account on 2026-11-22 while its other clients spent about 1,500 of its 5,000 ``core``
# an hour, so each ceiling is sized for six: 300 a server is at most 1,800 if all six reach
# it, leaving the reader the 1,250 that ``BACKGROUND_FLOOR`` reserves and 450 beside it.
# Do NOT apply dynamic headroom-adaptive multipliers here: concurrent Metabrowser servers
# share one GitHub account and cannot coordinate headroom dynamically (D6).
AUTOMATIC_CORE_PER_HOUR: Final = 300
AUTOMATIC_GRAPHQL_PER_HOUR: Final = 300
# The part of each resource ceiling speculative work may spend in a rolling hour: a third.
# What is on screen keeps the other 200 per resource whatever speculative work spends.
SPECULATIVE_CORE_PER_HOUR: Final = 100
SPECULATIVE_GRAPHQL_PER_HOUR: Final = 100
# How far apart automatic full reads of one thing are held while the process is over its
# ceiling: the plan's five minutes, 12 reads an hour for each visible record or list.
CEILING_FULL_READ_S: Final = 300.0
# The rolling hour, kept as one count a minute: 60 numbers however much is spent.
_SPEND_BUCKET_S: Final = 60
_SPEND_BUCKETS: Final = 60
# Resources are header text, so the ones kept are bounded: GitHub names a handful.
_MAX_RESOURCES: Final = 8
_RESOURCE: Final = re.compile(r"[a-z_]{1,32}")
_COUNT: Final = re.compile(r"[0-9]{1,9}")
_EPOCH: Final = re.compile(r"[0-9]{1,12}")
# Shared persisted rate-limit hold file inside each source's ``pulls/`` directory so holds
# (including unknown-reset holds) survive restarts and bridge sibling GitHub surfaces.
RATE_HOLD_FILENAME: Final = "rate-hold.json"
_MAX_RATE_HOLD_BYTES: Final = 4096

type AdmissionReason = Literal["below_floor", "rate_hold", "self_ceiling"]
type BudgetResource = Literal["core", "graphql"]
BUDGET_RESOURCES: Final[tuple[BudgetResource, ...]] = ("core", "graphql")
# Which of this process's counts work is charged to (:func:`current_budget`): a reader's
# own action, which none counts; automatic work, counted toward the ceiling; speculative
# work, toward its share as well; and the cores walk's, counted as the walk's besides.
type Budget = Literal["reader", "automatic", "speculative", "walk"]
BUDGETS: Final[tuple[Budget, ...]] = ("reader", "automatic", "speculative", "walk")


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class RateObservation:
    """One resource's budget as a response reported it, valid until ``reset_at``."""

    resource: str
    limit: int
    remaining: int
    reset_at: str


class ObservationWire(TypedDict):
    limit: int
    remaining: int
    reset_at: str


@dataclass(frozen=True, slots=True)
class Admission:
    """Whether background work may start now, and if not, why and until when.

    ``until`` is when the refusal lifts: the hold's end, or the reset of the resource
    whose floor it is below. A process over its own ceiling has none, as its spending
    falls away a minute at a time.
    """

    admitted: bool
    reason: AdmissionReason | None = None
    until: str | None = None


@dataclass(frozen=True, slots=True)
class PersistedRateHold:
    """Shared GitHub rate-limit hold persisted under ``sources/<slug>/pulls/rate-hold.json``."""

    resource: str
    reset_at: str
    observed_at: str
    unknown_reset: bool = False

    def active_at(self, now: datetime) -> bool:
        try:
            return now < _parse(self.reset_at)
        except ValueError:
            return False


@dataclass(slots=True)
class SpendCounter:
    """Points spent inside a tracked operation, split by resource, plus response count."""

    core: int = 0
    graphql: int = 0
    answers: int = 0

    @property
    def total(self) -> int:
        return self.core + self.graphql


_OBSERVED: dict[str, RateObservation] = {}
_held_until: str | None = None
_account: str | None = None
# What automatic work spent in each minute of the last hour, by minute since the epoch,
# split by GitHub resource: REST ``core`` (_SPENT / _SPECULATIVE_SPENT) and GraphQL
# (_GRAPHQL_SPENT / _GRAPHQL_SPECULATIVE_SPENT).
_SPENT: dict[int, int] = {}
_SPECULATIVE_SPENT: dict[int, int] = {}
_GRAPHQL_SPENT: dict[int, int] = {}
_GRAPHQL_SPECULATIVE_SPENT: dict[int, int] = {}
# The part of speculative spending the cores walk spent, for reporting.
_WALK_SPENT: dict[int, int] = {}
# Tier 5 leaf lock protecting ALL reads and mutations of ``_OBSERVED``, ``_held_until``,
# ``_account``, ``_SPENT``, ``_SPECULATIVE_SPENT``, ``_GRAPHQL_SPENT``,
# ``_GRAPHQL_SPECULATIVE_SPENT``, and ``_WALK_SPENT`` across the event loop and
# ``asyncio.to_thread`` workers. NEVER held across I/O or ``await``.
_SPENT_LOCK: Final = threading.Lock()
# Whether the work running in this context is a reader's own action. A task started
# inside :func:`readers_own` inherits it, as the refresh job a reader's click starts does.
_READERS_OWN: ContextVar[bool] = ContextVar("metabrowser_gh_readers_own", default=False)
# Whether the work running in this context is speculative, inherited the same way, and
# whether it is the cores walk's.
_SPECULATIVE: ContextVar[bool] = ContextVar("metabrowser_gh_speculative", default=False)
_WALK: ContextVar[bool] = ContextVar("metabrowser_gh_walk", default=False)
_SPEND_COUNTERS: ContextVar[tuple[SpendCounter, ...]] = ContextVar(
    "metabrowser_gh_spend_counters", default=()
)


def _ceiling_limits(resource: str) -> tuple[int, int]:
    if resource == "graphql":
        return AUTOMATIC_GRAPHQL_PER_HOUR, SPECULATIVE_GRAPHQL_PER_HOUR
    return AUTOMATIC_CORE_PER_HOUR, SPECULATIVE_CORE_PER_HOUR


def _buckets_for(resource: str) -> tuple[dict[int, int], dict[int, int]]:
    if resource == "graphql":
        return _GRAPHQL_SPENT, _GRAPHQL_SPECULATIVE_SPENT
    return _SPENT, _SPECULATIVE_SPENT


def _forget_spending_locked() -> None:
    _SPENT.clear()
    _SPECULATIVE_SPENT.clear()
    _GRAPHQL_SPENT.clear()
    _GRAPHQL_SPECULATIVE_SPENT.clear()
    _WALK_SPENT.clear()


def note_account(login: str) -> None:
    """Keep the budget for *login*, the active account an account check just named.

    Another account than the last forgets every observation and the hold.
    """

    global _account, _held_until
    with _SPENT_LOCK:
        if _account is not None and login != _account:
            _OBSERVED.clear()
            _forget_spending_locked()
            _held_until = None
        _account = login


def observe(headers: Mapping[str, str], *, resource: str) -> None:
    """Keep what *headers* (lowercased) say of the budget; *resource* when they name none."""

    named = headers.get("x-ratelimit-resource", resource)
    limit, remaining = (
        headers.get("x-ratelimit-limit", ""),
        headers.get("x-ratelimit-remaining", ""),
    )
    reset = headers.get("x-ratelimit-reset", "")
    if not (
        _RESOURCE.fullmatch(named)
        and _COUNT.fullmatch(limit)
        and _COUNT.fullmatch(remaining)
        and _EPOCH.fullmatch(reset)
        and int(limit) > 0
    ):
        return
    try:
        reset_at = _stamp(datetime.fromtimestamp(int(reset), tz=UTC))
    except (OverflowError, OSError, ValueError):
        return
    entry = RateObservation(named, int(limit), int(remaining), reset_at)
    with _SPENT_LOCK:
        if named not in _OBSERVED and len(_OBSERVED) >= _MAX_RESOURCES:
            return
        _OBSERVED[named] = entry


def hold(reset_at: str | None, *, now: datetime) -> None:
    """Hold background work after a ``rate_limited`` refusal, never shortening a hold."""

    global _held_until
    deadline = reset_at or _stamp(now + timedelta(seconds=UNKNOWN_RESET_HOLD_S))
    try:
        _parse(deadline)
    except ValueError:
        deadline = _stamp(now + timedelta(seconds=UNKNOWN_RESET_HOLD_S))
    with _SPENT_LOCK:
        if _held_until is None or deadline > _held_until:
            _held_until = deadline


def held_until(now: datetime) -> str | None:
    """When the hold lifts, or ``None`` when none applies at *now*."""

    with _SPENT_LOCK:
        held = _held_until
    return held if held is not None and now < _parse(held) else None


def observations(now: datetime) -> dict[str, ObservationWire]:
    """Each resource's budget as last observed, leaving out those past their reset."""

    with _SPENT_LOCK:
        snapshot = sorted(_OBSERVED.items())
    return {
        name: ObservationWire(limit=seen.limit, remaining=seen.remaining, reset_at=seen.reset_at)
        for name, seen in snapshot
        if now < _parse(seen.reset_at)
    }


@contextmanager
def readers_own() -> Generator[None]:
    """Mark the work started inside as a reader's own action, which no ceiling counts.

    A route enters it around the start of what a reader's click asked for; the job's task
    copies the context when it is created, so its requests are the reader's too. A job
    already running that the click only joins stays automatic, and is counted.
    """

    token = _READERS_OWN.set(True)
    try:
        yield
    finally:
        _READERS_OWN.reset(token)


@contextmanager
def speculative(*, walk: bool = False) -> Generator[None]:
    """Mark the work started inside as speculative, counted toward its share of the ceiling.

    A lane enters it around work nobody is looking at; a task created inside copies the
    context, so a job the lane starts is speculative too. A reader's own action stays
    uncounted inside it. The cores *walk*'s batches are counted as the walk's as well, for
    :func:`walk_spent` to report.
    """

    token = _SPECULATIVE.set(True)
    walk_token = _WALK.set(walk)
    try:
        yield
    finally:
        _WALK.reset(walk_token)
        _SPECULATIVE.reset(token)


def speculating() -> bool:
    """Whether the work running in this context is speculative (:func:`speculative`)."""

    return _SPECULATIVE.get()


def current_budget() -> Budget:
    """Which count what the work running in this context spends is charged to.

    :func:`spent` counts by it, and every ``gh`` span in the event log records it as
    ``budget``, so the request report (:mod:`.gh_requests`) groups what was spent as the
    ceiling and the share counted it.
    """

    if _READERS_OWN.get():
        return "reader"
    if _SPECULATIVE.get():
        return "walk" if _WALK.get() else "speculative"
    return "automatic"


@contextmanager
def track_spending() -> Generator[SpendCounter]:
    """Track GitHub points spent inside this block (inherited by spawned child tasks)."""

    counter = SpendCounter()
    token = _SPEND_COUNTERS.set((*_SPEND_COUNTERS.get(), counter))
    try:
        yield counter
    finally:
        _SPEND_COUNTERS.reset(token)


def _minute(now: datetime) -> int:
    return int(now.timestamp()) // _SPEND_BUCKET_S


def _forget_spending() -> None:
    with _SPENT_LOCK:
        _forget_spending_locked()


def spent(cost: int, *, now: datetime, resource: str = "core") -> None:
    """Count *cost* this process just spent on *resource* at *now*, unless a reader's own action spent it.

    *resource* defaults to ``"core"`` (REST); GraphQL callers pass ``resource="graphql"``.
    Speculative work's is counted toward its resource share as well, and the cores walk's
    as the walk's (:func:`speculative`).
    """

    counters = _SPEND_COUNTERS.get()
    budget = current_budget()
    counts: tuple[dict[int, int], ...] = ()
    minute = 0
    if cost > 0 and budget != "reader":
        minute = _minute(now)
        auto_bucket, spec_bucket = _buckets_for(resource)
        counts = {
            "automatic": (auto_bucket,),
            "speculative": (auto_bucket, spec_bucket),
            "walk": (auto_bucket, spec_bucket, _WALK_SPENT),
        }[budget]
    if not counters and not counts:
        return
    with _SPENT_LOCK:
        for counter in counters:
            counter.answers += 1
            if cost > 0:
                if resource == "graphql":
                    counter.graphql += cost
                else:
                    counter.core += cost
        for count in counts:
            for old in [each for each in count if each <= minute - _SPEND_BUCKETS]:
                del count[old]
            count[minute] = count.get(minute, 0) + cost


def _hour_locked(count: dict[int, int], minute: int) -> int:
    return sum(cost for each, cost in count.items() if minute - _SPEND_BUCKETS < each <= minute)


def _hour(count: dict[int, int], now: datetime) -> int:
    minute = _minute(now)
    with _SPENT_LOCK:
        return _hour_locked(count, minute)


def automatic_spent(now: datetime, *, resource: str | None = None) -> int:
    """What this process's automatic work spent in the hour before *now*.

    Pass ``resource="core"`` or ``resource="graphql"`` for a single resource's rolling
    count, or omit *resource* for the sum across both resources.
    """

    minute = _minute(now)
    with _SPENT_LOCK:
        if resource is None:
            return _hour_locked(_SPENT, minute) + _hour_locked(_GRAPHQL_SPENT, minute)
        auto_bucket, _ = _buckets_for(resource)
        return _hour_locked(auto_bucket, minute)


def speculative_spent(now: datetime, *, resource: str | None = None) -> int:
    """What this process's speculative work spent in the hour before *now*.

    Pass ``resource="core"`` or ``resource="graphql"`` for a single resource's rolling
    count, or omit *resource* for the sum across both resources.
    """

    minute = _minute(now)
    with _SPENT_LOCK:
        if resource is None:
            return _hour_locked(_SPECULATIVE_SPENT, minute) + _hour_locked(
                _GRAPHQL_SPECULATIVE_SPENT, minute
            )
        _, spec_bucket = _buckets_for(resource)
        return _hour_locked(spec_bucket, minute)


def walk_spent(now: datetime) -> int:
    """What this process's cores walk, past the rows on screen, spent in the hour."""

    return _hour(_WALK_SPENT, now)


def over_ceiling(now: datetime, *, resource: str = "core") -> bool:
    """Whether automatic work on *resource* reached its rolling hourly ceiling."""

    auto_limit, _ = _ceiling_limits(resource)
    return automatic_spent(now, resource=resource) >= auto_limit


def full_read_interval(usual_s: float, *, now: datetime, resource: str = "core") -> float:
    """How far apart automatic full reads for *resource* are held at *now*."""

    return max(usual_s, CEILING_FULL_READ_S) if over_ceiling(now, resource=resource) else usual_s


def admission(
    resources: Iterable[str],
    *,
    now: datetime,
    floor: float = BACKGROUND_FLOOR,
    ceiling: bool = True,
    speculative: bool = False,
    reserved: int | Mapping[str, int] = 0,
) -> Admission:
    """Whether background work that spends *resources* may start at *now*.

    Not during a hold, below the floor of a resource it spends, nor, unless *ceiling* is
    false, while any checked resource in *resources* is over its own rolling hourly ceiling.
    A periodic full read of what is visible passes ``ceiling=False`` and slows itself
    instead (:func:`full_read_interval`). *speculative* work is refused as well, with the
    ceiling's reason, once speculative work on a checked resource has spent its share less
    *reserved* (either an ``int`` or a per-resource mapping).
    """

    resource_names = tuple(resources)
    ceiling_resources = tuple(dict.fromkeys(resource_names)) if resource_names else ("core",)
    minute = _minute(now)
    with _SPENT_LOCK:
        held = _held_until
        observed = tuple(_OBSERVED.get(name) for name in resource_names)
        spent_by_resource: tuple[tuple[str, int, int], ...] = ()
        if ceiling:
            spent_by_resource = tuple(
                (
                    name,
                    _hour_locked(buckets[0], minute),
                    _hour_locked(buckets[1], minute) if speculative else 0,
                )
                for name in ceiling_resources
                for buckets in (_buckets_for(name),)
            )
    if held is not None and now < _parse(held):
        return Admission(False, "rate_hold", held)
    # Work below the floor of several resources waits for the last of them to reset.
    resets = [
        seen.reset_at
        for seen in observed
        if seen is not None and now < _parse(seen.reset_at) and seen.remaining <= floor * seen.limit
    ]
    if resets:
        return Admission(False, "below_floor", max(resets))
    if ceiling:
        for name, auto_spent, spec_spent in spent_by_resource:
            auto_limit, spec_limit = _ceiling_limits(name)
            res_reserved = reserved.get(name, 0) if isinstance(reserved, Mapping) else reserved
            if auto_spent >= auto_limit or (
                speculative and spec_spent + max(0, res_reserved) >= spec_limit
            ):
                return Admission(False, "self_ceiling")
    return Admission(True)


def forget() -> None:
    """Drop every observation and hold, as a new process starts with none; for tests."""

    global _account, _held_until
    with _SPENT_LOCK:
        _OBSERVED.clear()
        _forget_spending_locked()
        _held_until = None
        _account = None


# ── Shared persisted rate-limit hold ──────────────────────────────────────────


def _rate_hold_relative_path(source_slug: str) -> str:
    return f"{source_pulls_directory(source_slug)}/{RATE_HOLD_FILENAME}"


def _read_raw_persisted_rate_hold(home: Path, source_slug: str) -> PersistedRateHold | None:
    try:
        relative = _rate_hold_relative_path(source_slug)
        raw = read_private_file_bounded(
            home, relative, max_bytes=_MAX_RATE_HOLD_BYTES, shared="refuse"
        )
    except (FileNotFoundError, PrivateStorageError, OSError, ValueError):
        return None
    try:
        payload = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    resource = payload.get("resource")
    reset_at = payload.get("reset_at")
    observed_at = payload.get("observed_at")
    unknown_reset = payload.get("unknown_reset", False)
    if (
        not isinstance(resource, str)
        or not _RESOURCE.fullmatch(resource)
        or not isinstance(reset_at, str)
        or not isinstance(observed_at, str)
        or type(unknown_reset) is not bool
    ):
        return None
    try:
        _parse(reset_at)
        _parse(observed_at)
    except ValueError:
        return None
    return PersistedRateHold(
        resource=resource,
        reset_at=reset_at,
        observed_at=observed_at,
        unknown_reset=unknown_reset,
    )


def read_persisted_rate_hold(
    home: Path,
    source_slug: str,
    *,
    now: datetime | None = None,
) -> PersistedRateHold | None:
    """Read the shared persisted rate-limit hold for *source_slug*, or ``None``.

    Strictly read-only with zero filesystem side effects. When *now* is supplied, an
    expired hold (``now >= reset_at``) returns ``None``.
    """

    found = _read_raw_persisted_rate_hold(home, source_slug)
    if found is None:
        return None
    if now is not None and not found.active_at(now):
        return None
    return found


def write_persisted_rate_hold(
    home: Path,
    source_slug: str,
    *,
    resource: str,
    reset_at: str | None,
    observed_at: datetime | str,
    unknown_reset: bool | None = None,
) -> PersistedRateHold | None:
    """Atomically persist a shared rate-limit hold inside ``sources/<slug>/pulls/rate-hold.json``.

    Never shortens an existing active hold, synthesizes a bounded :data:`UNKNOWN_RESET_HOLD_S`
    deadline when GitHub omitted ``reset_at`` (so secondary/unknown-reset holds survive
    restarts too), uses private ``0600`` atomic replacement, and returns ``None`` cleanly
    without crashing when the source directory does not exist or the cache is read-only.
    """

    try:
        if isinstance(observed_at, datetime):
            observed_dt = observed_at.astimezone(UTC)
            observed_str = _stamp(observed_dt)
        else:
            observed_dt = _parse(observed_at)
            observed_str = observed_at
    except ValueError:
        observed_dt = datetime.now(UTC)
        observed_str = _stamp(observed_dt)

    is_unknown = (reset_at is None) if unknown_reset is None else bool(unknown_reset)
    deadline: str | None = None
    if reset_at is not None:
        try:
            _parse(reset_at)
            deadline = reset_at
        except ValueError:
            deadline = None
            is_unknown = True
    if deadline is None:
        is_unknown = True
        deadline = _stamp(observed_dt + timedelta(seconds=UNKNOWN_RESET_HOLD_S))

    clean_resource = resource if _RESOURCE.fullmatch(resource) else "all"

    try:
        source_dir = home / source_directory(source_slug)
        if not source_dir.is_dir():
            return None
        existing = _read_raw_persisted_rate_hold(home, source_slug)
        if (
            existing is not None
            and existing.active_at(observed_dt)
            and existing.reset_at >= deadline
        ):
            return existing
        entry = PersistedRateHold(
            resource=clean_resource,
            reset_at=deadline,
            observed_at=observed_str,
            unknown_reset=is_unknown,
        )
        ensure_private_directory(home, source_pulls_directory(source_slug))
        body = json.dumps(
            {
                "resource": entry.resource,
                "reset_at": entry.reset_at,
                "observed_at": entry.observed_at,
                "unknown_reset": entry.unknown_reset,
            },
            separators=(",", ":"),
        ).encode("utf-8")
        write_private_file_atomic(home, _rate_hold_relative_path(source_slug), body, replace=True)
        return entry
    except (PrivateStorageError, OSError, ValueError) as exc:
        log.debug("could not persist shared rate-limit hold: %s", exc)
        return None


# ── Connectivity coordinator pull-model helpers ───────────────────────────────


def connectivity_would_defer(*, retry: bool = False) -> bool:
    """Non-mutating check of whether outbound GitHub API work would defer right now.

    Used by pure scheduling predicates (``refresh_wanted``, ``scan_due``) so calling them
    in both a route handler and its background job never double-consumes a half-open
    canary slot. Explicit manual offline mode always defers, even when *retry* is true.
    """

    if is_manual_offline():
        return True
    coord = current_connectivity()
    if coord is None:
        return False
    host = coord.host_state(GITHUB_API_HOST)
    if host.state == "manual_offline":
        return True
    if retry:
        return False
    if host.state == "offline":
        return host.next_probe_at is not None and coord.now_epoch() < host.next_probe_at
    return False


def connectivity_defer(*, retry: bool = False) -> bool:
    """Consult :class:`~metabrowser.connectivity.ConnectivityCoordinator` before outbound work.

    Claims the single half-open canary slot when an offline backoff expires so concurrent
    sibling jobs defer instead of stampeding.
    """

    if is_manual_offline():
        return True
    coord = current_connectivity()
    if coord is None:
        return False
    return coord.should_defer(GITHUB_API_HOST, retry=retry) is not None


def network_error_recovered(outcome: str, at: str) -> bool:
    """Whether a ``network_error`` stamp written at *at* predates connectivity recovery."""

    if outcome != "network_error":
        return False
    coord = current_connectivity()
    if coord is None:
        return False
    coord.check_wake()
    recovered = coord.recovered_at
    if recovered is None:
        return False
    try:
        return _parse(at) < recovered
    except ValueError:
        return False


__all__ = [
    "AUTOMATIC_CORE_PER_HOUR",
    "AUTOMATIC_GRAPHQL_PER_HOUR",
    "BACKGROUND_FLOOR",
    "BUDGETS",
    "BUDGET_RESOURCES",
    "CEILING_FULL_READ_S",
    "RATE_HOLD_FILENAME",
    "SPECULATIVE_CORE_PER_HOUR",
    "SPECULATIVE_GRAPHQL_PER_HOUR",
    "UNKNOWN_RESET_HOLD_S",
    "Admission",
    "AdmissionReason",
    "Budget",
    "BudgetResource",
    "ObservationWire",
    "PersistedRateHold",
    "RateObservation",
    "SpendCounter",
    "admission",
    "automatic_spent",
    "connectivity_defer",
    "connectivity_would_defer",
    "current_budget",
    "forget",
    "full_read_interval",
    "held_until",
    "hold",
    "network_error_recovered",
    "note_account",
    "observations",
    "observe",
    "over_ceiling",
    "read_persisted_rate_hold",
    "readers_own",
    "speculative",
    "speculating",
    "speculative_spent",
    "spent",
    "track_spending",
    "walk_spent",
    "write_persisted_rate_hold",
]
