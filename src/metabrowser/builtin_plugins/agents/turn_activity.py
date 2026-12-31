"""Retrospective concurrency from recorded Codex turn intervals, including tool waits.

Read only terminal turns with positive observed wall-clock intervals. An open row has no
known end, and a completion without a start proves no interval. SQLite stores these
endpoints in epoch seconds. Sessions with concurrent or replayed turns occupy one slot.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import cast


@dataclass(frozen=True, slots=True)
class TurnSpan:
    session: str
    start: float
    end: float


@dataclass(frozen=True, slots=True)
class ActivityBucket:
    start: float
    end: float
    peak: int
    agent_seconds: float


def codex_turn_spans(
    conn: sqlite3.Connection, sessions: Mapping[str, str], start: float, end: float
) -> Iterator[TurnSpan]:
    """Read the caller's selected segment IDs from an authorized history connection.

    The mapping joins every segment to its canonical session. For multiple homes the
    caller qualifies session identities with the home before combining the iterators.
    The turn store has a thread index but no time index. Passing the candidate IDs as
    one SQL parameter avoids a full scan and SQLite's host-parameter limit.
    Schema and read errors propagate so a caller can report unavailable coverage.
    """
    cursor = conn.execute(
        """
        SELECT thread_id, started_at, completed_at FROM thread_turns
        WHERE thread_id IN (SELECT value FROM json_each(?))
          AND status IN ('completed', 'failed', 'interrupted')
          AND typeof(started_at) = 'integer' AND typeof(completed_at) = 'integer'
          AND started_at < ? AND completed_at > ? AND completed_at > started_at
        """,
        (json.dumps(list(sessions)), end, start),
    )
    try:
        for segment, began, ended in cast("Iterable[tuple[str, int, int]]", cursor):
            yield TurnSpan(sessions[segment], began, ended)
    finally:
        cursor.close()


def activity_buckets(
    turns: Iterable[TurnSpan], start: float, end: float, width: int
) -> list[ActivityBucket]:
    """Peak distinct sessions and time integral for each clock-aligned bucket.

    Bucket and turn endpoints are half-open. At a shared endpoint an ending turn and a
    starting turn do not overlap. The first and last buckets are clipped to the range,
    so agent_seconds / (end - start) is the mean concurrency over the part shown.
    """
    if not math.isfinite(start) or not math.isfinite(end) or end <= start or width <= 0:
        raise ValueError("Expected a finite positive range and bucket width.")
    by_session: defaultdict[str, list[tuple[float, float]]] = defaultdict(list)
    for turn in turns:
        left, right = max(start, turn.start), min(end, turn.end)
        if left < right:
            by_session[turn.session].append((left, right))

    changes: Counter[float] = Counter()
    for spans in by_session.values():
        spans.sort()
        left, right = spans[0]
        for began, ended in spans[1:]:
            if began > right:
                changes[left] += 1
                changes[right] -= 1
                left = began
            right = max(right, ended)
        changes[left] += 1
        changes[right] -= 1

    points = iter(sorted(changes.items()))
    stamp, delta = next(points, (end, 0))
    occupied = 0
    result: list[ActivityBucket] = []
    edge = math.floor(start / width) * width
    while edge < end:
        left, right = max(start, edge), min(end, edge + width)
        cursor = left
        peak = 0
        seconds = 0.0
        while stamp < right:
            if stamp > cursor:
                seconds += occupied * (stamp - cursor)
                peak = max(peak, occupied)
            occupied += delta
            cursor = stamp
            stamp, delta = next(points, (end, 0))
        seconds += occupied * (right - cursor)
        result.append(ActivityBucket(left, right, max(peak, occupied), seconds))
        edge += width
    return result
