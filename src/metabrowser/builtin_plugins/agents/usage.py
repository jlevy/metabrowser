"""Response-level metering. Only provider records with a stable response identity count."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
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
# Beyond this the plot shows the full totals and an explicit omitted-segment count.
LIVE_SEGMENTS_PER_BUCKET: Final = 128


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


def _reported(values: Iterable[int | None]) -> dict[str, int]:
    known = [value for value in values if value is not None]
    return {"tokens": sum(known), "reported": len(known)}


def _totals(rows: list[Response]) -> dict[str, object]:
    return {
        "responses": len(rows),
        "input": sum(r.input for r in rows),
        "output": sum(r.output for r in rows),
        "details": {
            "cached_input": _reported(r.cached_input for r in rows),
            "cache_write_input": _reported(r.cache_write_input for r in rows),
            "reasoning_output": _reported(r.reasoning_output for r in rows),
        },
    }


def _groups(rows: list[Response]) -> list[dict[str, object]]:
    grouped: defaultdict[tuple[Agent, str | None], list[Response]] = defaultdict(list)
    for row in rows:
        grouped[row.agent, row.model].append(row)
    return [
        {"agent": agent, "model": model, **_totals(members)}
        for (agent, model), members in sorted(
            grouped.items(), key=lambda g: (g[0][0], g[0][1] or "")
        )
    ]


def _revision_key(pair: tuple[str, Observation]) -> tuple[float, str, int, int, int, int, int]:
    """Tie at the same source time: a stable choice across traversal orders."""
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
) -> dict[str, object]:
    duration, width = RANGES[period]
    start = now - duration
    # First observed completion owns the bucket. Later revisions replace counts
    # without moving it. A copy lacking attribution preserves the known model.
    unique: dict[tuple[str, Agent, str], Response] = {}
    conflicts: set[tuple[str, Agent, str]] = set()
    for home, fact in sorted(observations, key=_revision_key):
        row = fact.response
        key = home, row.agent, fact.identity
        previous = unique.get(key)
        if previous is not None:
            row = replace(row, at=previous.at, model=row.model or previous.model)
            if (row.input, row.output) != (previous.input, previous.output) or (
                previous.model and row.model != previous.model
            ):
                conflicts.add(key)
        unique[key] = row
    rows = sorted((r for r in unique.values() if start < r.at <= now), key=lambda r: r.at)
    bins: defaultdict[int, list[Response]] = defaultdict(list)
    for row in rows:
        bins[math.floor(row.at / width) * width].append(row)
    buckets: list[dict[str, object]] = []
    for edge, members in bins.items():
        segments = members[:LIVE_SEGMENTS_PER_BUCKET] if period == "live" else []
        buckets.append(
            {
                "start": edge,
                **_totals(members),
                "groups": _groups(members),
                "segments": [asdict(row) for row in segments],
                "segments_omitted": len(members) - len(segments) if period == "live" else 0,
            }
        )
    return {
        "range": period,
        "now": now,
        "start": start,
        "bucket_seconds": width,
        "totals": _totals(rows),
        "groups": _groups(rows),
        "buckets": buckets,
        "latest": asdict(rows[-1]) if rows else None,
        "revised_responses": sum(start < unique[key].at <= now for key in conflicts),
    }
