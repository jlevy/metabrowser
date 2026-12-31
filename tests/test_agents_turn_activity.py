"""Qualification evidence for retrospective concurrency of distinct Codex sessions."""

from __future__ import annotations

import sqlite3
from contextlib import closing

from metabrowser.builtin_plugins.agents.turn_activity import (
    ActivityBucket,
    activity_buckets,
    codex_turn_spans,
)


def test_terminal_turns_count_distinct_sessions_across_segment_and_bucket_edges() -> None:
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute(
            "CREATE TABLE thread_turns (thread_id TEXT, started_at INTEGER, completed_at INTEGER, status TEXT)"
        )
        conn.executemany(
            "INSERT INTO thread_turns VALUES (?, ?, ?, ?)",
            [
                ("parent", 3, 12, "completed"),
                ("parent-segment", 9, 14, "completed"),
                ("child", 7, 10, "failed"),
                ("child", 10, 18, "interrupted"),
                ("other", 14, 17, "completed"),
                ("child", 18, 18, "completed"),
                ("other", 19, None, "inProgress"),
                ("other", None, 20, "completed"),
                ("other", 20, 21, "inProgress"),
                ("other", 20, 19, "failed"),
                ("outside", 0, 30, "completed"),
            ],
        )
        sessions = {"parent": "a", "parent-segment": "a", "child": "b", "other": "c"}
        turns = codex_turn_spans(conn, sessions, 6, 25)
        assert activity_buckets(turns, 6, 25, 10) == [
            ActivityBucket(6, 10, peak=2, agent_seconds=7),
            ActivityBucket(10, 20, peak=2, agent_seconds=15),
            ActivityBucket(20, 25, peak=0, agent_seconds=0),
        ]
