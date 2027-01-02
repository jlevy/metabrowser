"""Four-provider response-level metering and time-bucket reduction.

Only provider records with a stable response identity count. Deduplication keys on
``(home_key, agent, response_id)`` so retried or replayed transcripts are counted once
and revised totals are reported honestly in ``revised_responses``. Sub-token subclasses
(``cached_input``, ``cache_write_input``, ``reasoning_output``) track both ``tokens``
and ``reported`` denominators so missing fields are never coerced to zero.
"""

from __future__ import annotations

import json
import math
from bisect import insort
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
from itertools import groupby
from typing import Final

from .model import Agent, RateLimitRecord, UsageFactRecord

# Trailing interval and clock-aligned bucket width in seconds. Every bounded range has
# at most 91 nonempty buckets, including the partial buckets at either end. ``"all"``
# dynamically spans from the oldest observed response to ``now`` using the smallest
# clock-aligned width in ``_ALL_WIDTHS`` that stays within ``ALL_MAX_BUCKETS``.
RANGES: Final[dict[str, tuple[int, int]]] = {
    "live": (60, 5),
    "5m": (300, 5),
    "15m": (900, 15),
    "60m": (3600, 60),
    "6h": (21600, 300),
    "24h": (86400, 1800),
    "7d": (604800, 10800),
    "30d": (2592000, 43200),
    "90d": (7776000, 86400),
    "all": (0, 86400),
}
_ALL_WIDTHS: Final[tuple[int, ...]] = (3600, 10800, 43200, 86400, 604800, 2592000)
ALL_MAX_BUCKETS: Final = 91
ALL_MIN_DURATION_SECONDS: Final = 86400

# The live meter uses a fixed number of intervals. Explicit buckets change the
# trailing duration without changing the catalog and per-file sampling limits.
LIVE_BUCKETS: Final[dict[str, int]] = {"5s": 5, "10s": 10, "30s": 30, "1m": 60}
LIVE_INTERVALS: Final = 24
# Beyond this the plot shows the full totals and an explicit omitted-segment count.
LIVE_SEGMENTS_PER_BUCKET: Final = 128
# The recent-requests feed shows five completions across the same bounded live sample.
RECENT_REQUESTS: Final = 5


@dataclass(frozen=True, slots=True)
class Response:
    at: float
    agent: Agent
    model: str | None
    input: int
    output: int
    cached_input: int | None
    cache_write_input: int | None
    reasoning_output: int | None


@dataclass(frozen=True, slots=True)
class Observation:
    identity: str
    response: Response
    thread: str | None = None
    turn: str | None = None
    revisions: int = 0


def fact_to_observation(
    agent: Agent, fact: UsageFactRecord, *, thread: str | None = None, revisions: int = 0
) -> Observation:
    """Convert a provider :class:`UsageFactRecord` into a metering :class:`Observation`."""

    return Observation(
        identity=fact.response_id,
        response=Response(
            at=fact.at,
            agent=agent,
            model=fact.model,
            input=fact.input_tokens,
            output=fact.output_tokens,
            cached_input=fact.cached_input,
            cache_write_input=fact.cache_write_input,
            reasoning_output=fact.reasoning_output,
        ),
        thread=thread,
        turn=fact.turn_id,
        revisions=revisions,
    )


@dataclass(slots=True)
class _Details:
    tokens: int = 0
    reported: int = 0

    def add(self, value: int | None) -> None:
        if value is not None:
            self.tokens += value
            self.reported += 1


@dataclass(slots=True)
class _Totals:
    responses: int = 0
    input: int = 0
    output: int = 0
    cached_input: _Details = field(default_factory=_Details)
    cache_write_input: _Details = field(default_factory=_Details)
    reasoning_output: _Details = field(default_factory=_Details)

    def add(self, r: Response) -> None:
        self.responses += 1
        self.input += r.input
        self.output += r.output
        self.cached_input.add(r.cached_input)
        self.cache_write_input.add(r.cache_write_input)
        self.reasoning_output.add(r.reasoning_output)

    def wire(self) -> dict[str, object]:
        return {
            "responses": self.responses,
            "input": self.input,
            "output": self.output,
            "details": {
                "cached_input": asdict(self.cached_input),
                "cache_write_input": asdict(self.cache_write_input),
                "reasoning_output": asdict(self.reasoning_output),
            },
        }


@dataclass(slots=True)
class _Bin:
    totals: _Totals = field(default_factory=_Totals)
    groups: defaultdict[tuple[Agent, str | None], _Totals] = field(
        default_factory=lambda: defaultdict(_Totals)
    )

    def add(self, row: Response) -> None:
        self.totals.add(row)
        self.groups[row.agent, row.model].add(row)

    def subtotals(self) -> list[dict[str, object]]:
        return [
            {"agent": agent, "model": model, **totals.wire()}
            for (agent, model), totals in sorted(
                self.groups.items(), key=lambda pair: (pair[0][0], pair[0][1] or "")
            )
        ]


def _identity(pair: tuple[str, Observation]) -> tuple[str, Agent, str]:
    return pair[0], pair[1].response.agent, pair[1].identity


def _revision(pair: tuple[str, Observation]) -> tuple[float, str, int, int, int, int, int]:
    r = pair[1].response
    return (
        r.at,
        r.model or "",
        r.input,
        r.output,
        r.cached_input if r.cached_input is not None else -1,
        r.cache_write_input if r.cache_write_input is not None else -1,
        r.reasoning_output if r.reasoning_output is not None else -1,
    )


def _all_window(rows: Sequence[tuple[str, Observation]], now: float) -> tuple[int, int]:
    oldest: float | None = None
    for _, obs in rows:
        at = obs.response.at
        if at <= now and (oldest is None or at < oldest):
            oldest = at
    if oldest is None:
        return ALL_MIN_DURATION_SECONDS, _ALL_WIDTHS[0]
    span = max(ALL_MIN_DURATION_SECONDS, math.ceil(now - oldest) + 1)
    for width in _ALL_WIDTHS:
        if math.ceil(span / width) + 1 <= ALL_MAX_BUCKETS:
            return span, width
    width = max(_ALL_WIDTHS[-1], math.ceil(span / (ALL_MAX_BUCKETS - 1)))
    return span, width


def rate_limits_wire(records: Sequence[tuple[Agent, RateLimitRecord]]) -> list[dict[str, object]]:
    """Serialize deduplicated latest rate-limit samples sorted by agent and window."""

    latest: dict[tuple[Agent, str], RateLimitRecord] = {}
    for agent, rec in records:
        key = (agent, rec.window)
        prev = latest.get(key)
        if prev is None or rec.at >= prev.at:
            latest[key] = rec
    return [
        {
            "agent": agent,
            "window": rec.window,
            "at": rec.at,
            "used_pct": rec.used_pct,
            "reset_at": rec.reset_at,
        }
        for (agent, _), rec in sorted(latest.items(), key=lambda pair: (pair[0][0], pair[0][1]))
    ]


def reduce_usage(
    observations: Iterable[tuple[str, Observation]],
    period: str,
    now: float,
    *,
    live_bucket: str | None = None,
    rate_limits: Sequence[tuple[Agent, RateLimitRecord]] = (),
) -> dict[str, object]:
    """Deduplicate and reduce *observations* into clock-aligned buckets for *period*."""

    rows = sorted(observations, key=lambda pair: (_identity(pair), _revision(pair)))
    if live_bucket is not None:
        width = LIVE_BUCKETS[live_bucket]
        window: tuple[int, int] = (LIVE_INTERVALS * width, width)
    elif period == "all":
        window = _all_window(rows, now)
    else:
        window = RANGES[period]
    return reduce_ordered(rows, period, now, window=window, rate_limits=rate_limits)


def reduce_ordered(
    observations: Iterable[tuple[str, Observation]],
    period: str,
    now: float,
    *,
    window: tuple[int, int] | None = None,
    rate_limits: Sequence[tuple[Agent, RateLimitRecord]] = (),
) -> dict[str, object]:
    """Reduce rows already ordered by ``(home, agent, response identity)`` and revision."""

    duration, width = window or RANGES[period]
    if duration <= 0:
        duration = ALL_MIN_DURATION_SECONDS
    start = now - duration
    live = period == "live"
    aggregate = _Bin()
    bins: defaultdict[int, _Bin] = defaultdict(_Bin)
    segments: defaultdict[int, list[Response]] = defaultdict(list)
    first: float | None = None
    latest: Response | None = None
    recent: list[tuple[float, tuple[str, Agent, str], Response]] = []
    revised = 0
    for identity, copies in groupby(observations, key=_identity):
        row: Response | None = None
        conflict = False
        stored_revised = False
        for _, copy in copies:
            if copy.revisions > 0:
                stored_revised = True
            if row is None:
                row = copy.response
                continue
            current = replace(copy.response, at=row.at, model=copy.response.model or row.model)
            conflict |= (current.input, current.output) != (row.input, row.output) or bool(
                row.model and row.model != current.model
            )
            row = current
        if row is None or not row.at <= now:
            continue
        if live and (len(recent) < RECENT_REQUESTS or row.at >= recent[0][0]):
            insort(recent, (row.at, identity, row), key=lambda point: (point[0], point[1]))
            if len(recent) > RECENT_REQUESTS:
                recent.pop(0)
        if row.at <= start:
            continue
        edge = math.floor(row.at / width) * width
        aggregate.add(row)
        bins[edge].add(row)
        if live:
            segments[edge].append(row)
        first = row.at if first is None else min(first, row.at)
        if latest is None or latest.at <= row.at:
            latest = row
        revised += int(conflict or stored_revised)
    buckets: list[dict[str, object]] = []
    for edge, bucket in sorted(bins.items()):
        points = sorted(segments[edge], key=lambda r: r.at) if live else []
        buckets.append(
            {
                "start": edge,
                **bucket.totals.wire(),
                "groups": bucket.subtotals(),
                "segments": [asdict(r) for r in points[:LIVE_SEGMENTS_PER_BUCKET]],
                "segments_omitted": max(0, len(points) - LIVE_SEGMENTS_PER_BUCKET),
            }
        )
    return {
        "range": period,
        "now": now,
        "start": start,
        "bucket_seconds": width,
        "totals": aggregate.totals.wire(),
        "groups": aggregate.subtotals(),
        "buckets": buckets,
        "latest": asdict(latest) if latest else None,
        **(
            {
                "recent": [
                    {"id": sha256(json.dumps(identity).encode()).hexdigest()[:32], **asdict(row)}
                    for _, identity, row in recent
                ],
            }
            if live
            else {}
        ),
        "rate_limits": rate_limits_wire(rate_limits),
        "oldest_response_at": first,
        "revised_responses": revised,
    }
