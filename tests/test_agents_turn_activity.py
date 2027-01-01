"""Codex turn-concurrency bucket math and isolated guest SQLite turn-activity route."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.agents import codex, turn_activity, turn_history
from metabrowser.builtin_plugins.agents.readers import open_readonly
from tests import agents_synthetic_home as syn


def test_activity_buckets_half_open_boundaries_and_session_dedup() -> None:
    spans = [
        # Touching turns on two sessions share boundary t=10 -> peak must stay 1, never 2.
        turn_activity.TurnSpan("s1", 0.0, 10.0),
        turn_activity.TurnSpan("s2", 10.0, 20.0),
        # Overlapping replayed turns on the SAME session occupy only 1 slot.
        turn_activity.TurnSpan("s1", 2.0, 8.0),
    ]
    buckets = turn_activity.activity_buckets(spans, 0.0, 20.0, 10)
    assert [(b.start, b.end, b.peak, b.agent_seconds) for b in buckets] == [
        (0.0, 10.0, 1, 10.0),
        (10.0, 20.0, 1, 10.0),
    ]

    # Two distinct sessions overlapping across [5, 15) inside a clipped [5, 25) range.
    overlapping = [
        turn_activity.TurnSpan("a", 0.0, 15.0),
        turn_activity.TurnSpan("b", 5.0, 20.0),
    ]
    clipped = turn_activity.activity_buckets(overlapping, 5.0, 25.0, 10)
    assert [(b.start, b.end, b.peak, b.agent_seconds) for b in clipped] == [
        (5.0, 10.0, 2, 10.0),
        (10.0, 20.0, 2, 15.0),
        (20.0, 25.0, 0, 0.0),
    ]


def test_activity_buckets_rejects_invalid_bounds() -> None:
    with pytest.raises(ValueError):
        turn_activity.activity_buckets((), 10.0, 10.0, 5)
    with pytest.raises(ValueError):
        turn_activity.activity_buckets((), float("nan"), 10.0, 5)
    with pytest.raises(ValueError):
        turn_activity.activity_buckets((), 0.0, 10.0, 0)


def test_codex_turn_spans_reads_via_isolated_guest_sqlite_and_aliases_segments(
    tmp_path: Path,
) -> None:
    built = syn.build(tmp_path)
    hdb = codex.history_db(built.codex)
    assert hdb is not None
    conn = open_readonly(hdb)
    assert conn is not None
    try:
        mapping = {
            syn.T1: f"h\0{syn.T1}",
            syn.T4: f"h\0{syn.T4}",
            syn.H4: f"h\0{syn.T4}",  # second segment aliases to T4
            syn.T7: f"h\0{syn.T7}",  # inProgress turn must be excluded
        }
        spans = list(turn_activity.codex_turn_spans(conn, mapping, syn.T0, syn.NOW))
    finally:
        conn.close()
    assert len(spans) == 4
    sessions = {s.session for s in spans}
    assert sessions == {f"h\0{syn.T1}", f"h\0{syn.T4}"}
    assert f"h\0{syn.T7}" not in sessions


def test_turn_activity_route_ready_unavailable_and_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    root = (tmp_path / "root").resolve()
    syn.build(root)
    turn_history.reset()
    server._set_root_dir(root)
    try:
        client = TestClient(server.app)
        resp = client.get(f"/api/plugin/agents/turn-activity?range=24h&sync=1&now={syn.NOW}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["metric"] == "codex-turn-concurrency"
        assert body["coverage"]["state"] == "ready"
        assert body["coverage"]["codex_homes"] == 1
        assert body["coverage"]["read_homes"] == 1
        assert body["coverage"]["turn_intervals"] == 4
        peaks = [b["peak"] for b in body["buckets"] if b["peak"] > 0]
        assert peaks == [2]

        # Claude-only folder cleanly reports unavailable with 0 Codex homes.
        claude_only = client.get(
            f"/api/plugin/agents/turn-activity?folder=.claude&range=24h&sync=1&now={syn.NOW}"
        )
        assert claude_only.status_code == 200
        assert claude_only.json()["coverage"]["state"] == "unavailable"
        assert claude_only.json()["coverage"]["codex_homes"] == 0

        # Invalid range / now refused with 400.
        assert client.get("/api/plugin/agents/turn-activity?range=bad").status_code == 400
        assert client.get("/api/plugin/agents/turn-activity?now=nan").status_code == 400
        assert client.get("/api/plugin/agents/turn-activity?now=-1").status_code == 400
    finally:
        turn_history.reset()
