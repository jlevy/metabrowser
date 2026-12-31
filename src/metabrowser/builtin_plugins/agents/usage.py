"""Response-level metering. Only provider records with a stable response identity count."""

from __future__ import annotations

import json
import math
from bisect import insort
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
from itertools import groupby
from typing import Final

from .model import Agent, parse_timestamp
from .readers import as_dict, as_int, as_str, clip

# Trailing interval and clock-aligned bucket width in seconds. Every range has at
# most 91 nonempty buckets, including the partial buckets at either end.
RANGES: Final = {
    "live": (60, 5),
    "5m": (300, 5),
    "15m": (900, 15),
    "60m": (3600, 60),
    "6h": (21600, 300),
    "24h": (86400, 1800),
    "7d": (604800, 10800),
    "30d": (2592000, 43200),
    "90d": (7776000, 86400),
}
# The live meter uses a fixed number of intervals. Explicit buckets change the
# trailing duration without changing the catalog and per-file sampling limits.
LIVE_BUCKETS: Final = {"5s": 5, "10s": 10, "30s": 30, "1m": 60}
LIVE_INTERVALS: Final = 24
# Beyond this the plot shows the full totals and an explicit omitted-segment count.
LIVE_SEGMENTS_PER_BUCKET: Final = 128
# The recent-requests feed shows five completions across the same bounded live sample.
RECENT_REQUESTS: Final = 5


def count(value: object) -> int | None:
    number = as_int(value)
    return number if number is not None and 0 <= number <= 2**53 - 1 else None


def _subset(value: int | None, total: int) -> int | None:
    return value if value is not None and value <= total else None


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


def _observation(
    record: dict[str, object],
    agent: Agent,
    identifier: object,
    usage: dict[str, object],
    model: object = None,
) -> Observation | None:
    key = as_str(identifier)
    at = parse_timestamp(record.get("timestamp"))
    input_tokens, output = count(usage.get("input_tokens")), count(usage.get("output_tokens"))
    if key is None or at is None or input_tokens is None or output is None:
        return None
    if agent == "claude":
        read = count(usage.get("cache_read_input_tokens"))
        write = count(usage.get("cache_creation_input_tokens"))
        input_tokens += (read or 0) + (write or 0)
        details = as_dict(usage.get("output_tokens_details")) or {}
        reasoning = count(details.get("thinking_tokens"))
    else:
        read = _subset(count(usage.get("cached_input_tokens")), input_tokens)
        write = _subset(count(usage.get("cache_write_input_tokens")), input_tokens - (read or 0))
        reasoning = count(usage.get("reasoning_output_tokens"))
    return Observation(
        key,
        Response(
            at,
            agent,
            clip(model, 160) if isinstance(model, str) and model else None,
            input_tokens,
            output,
            read,
            write,
            _subset(reasoning, output),
        ),
    )


def claude_response(record: dict[str, object]) -> Observation | None:
    if record.get("type") != "assistant" or record.get("isApiErrorMessage"):
        return None
    message = as_dict(record.get("message")) or {}
    usage = as_dict(message.get("usage"))
    if usage is None:
        return None
    return _observation(record, "claude", message.get("id"), usage, message.get("model"))


def codex_response(record: dict[str, object]) -> Observation | None:
    if record.get("type") != "token_usage_record":
        return None
    payload = as_dict(record.get("payload")) or {}
    usage = as_dict(payload.get("usage"))
    if usage is None:
        return None
    fact = _observation(record, "codex", payload.get("response_id"), usage)
    return (
        replace(fact, thread=as_str(payload.get("thread_id")), turn=as_str(payload.get("turn_id")))
        if fact
        else None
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


def reduce_usage(
    observations: Iterable[tuple[str, Observation]],
    period: str,
    now: float,
    *,
    live_bucket: str | None = None,
) -> dict[str, object]:
    rows = sorted(observations, key=lambda pair: (_identity(pair), _revision(pair)))
    width = LIVE_BUCKETS[live_bucket] if live_bucket is not None else None
    window = (LIVE_INTERVALS * width, width) if width is not None else RANGES[period]
    return reduce_ordered(rows, period, now, window=window)


def reduce_ordered(
    observations: Iterable[tuple[str, Observation]],
    period: str,
    now: float,
    *,
    window: tuple[int, int] | None = None,
) -> dict[str, object]:
    """Reduce rows ordered by home, agent, response identity and revision.

    The live reader sorts its small sample in memory. History uses a database
    cursor, keeping one response identity and the selected chart bins in memory.
    """
    duration, width = window or RANGES[period]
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
        for _, copy in copies:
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
        revised += int(conflict)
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
        "oldest_response_at": first,
        "revised_responses": revised,
    }
