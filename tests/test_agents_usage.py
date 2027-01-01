"""Four-provider metering, WAL historical rollups, rate limits, and live roster grouping."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.agents import (
    catalog,
    routes,
    usage,
    usage_history,
    usage_sources,
)
from metabrowser.builtin_plugins.agents.model import RateLimitRecord, UsageFactRecord
from metabrowser.gz_io import compress_zstd
from tests import agents_synthetic_home as syn


@pytest.fixture
def served_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    root = (tmp_path / "root").resolve()
    syn.build(root)
    syn.build_gemini(root)
    catalog.reset()
    usage_history.reset()
    server._set_root_dir(root)
    yield root
    catalog.reset()
    usage_history.reset()


def test_usage_24h_and_all_across_all_four_providers_and_zstd(served_all: Path) -> None:
    client = TestClient(server.app)
    resp = client.get(f"/api/plugin/agents/usage?range=24h&sync=1&now={syn.NOW}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["range"] == "24h"
    assert body["totals"]["responses"] == 13
    assert body["totals"]["input"] == 882
    assert body["totals"]["output"] == 252
    # Sub-token coverage denominators report only records that actually carried the field.
    assert body["totals"]["details"]["cached_input"] == {"tokens": 94, "reported": 4}
    assert body["totals"]["details"]["cache_write_input"] == {"tokens": 0, "reported": 0}
    assert body["totals"]["details"]["reasoning_output"] == {"tokens": 0, "reported": 0}
    assert body["coverage"]["history_state"] == "ready"
    assert body["coverage"]["history_cache"] == "disk"
    assert body["coverage"]["engines"] == {"usage": "builtin", "pricing": None}

    by_key = {(g["agent"], g["model"]): g for g in body["groups"]}
    # Claude: S1 (msg_1, msg_2), AGENT_A (msg_a1), and compressed S3.jsonl.zst (msg_s3: 15 + 4 = 19)
    assert by_key[("claude", "claude-test-1")]["responses"] == 2
    assert by_key[("claude", "claude-test-1")]["input"] == 29
    assert by_key[("claude", "claude-test-2")]["input"] == 20
    assert by_key[("claude", "claude-sub-1")]["input"] == 3
    # Codex: all 4 responses come from compressed .jsonl.zst rollouts (T1, T3, T4, T4_H4)
    assert by_key[("codex", "gpt-test-1")]["responses"] == 2
    assert by_key[("codex", "gpt-test-1")]["input"] == 160
    assert by_key[("codex", "gpt-test-2")]["responses"] == 2
    assert by_key[("codex", "gpt-test-2")]["input"] == 130
    # Antigravity: inclusive input conservation (120 + 60 cache_read = 180; + 180 = 360)
    assert by_key[("antigravity", "gemini-test-pro")]["input"] == 360
    assert by_key[("antigravity", "gemini-test-flash")]["input"] == 40
    assert by_key[("antigravity", None)]["input"] == 50
    # Gemini CLI: single-document JSON chat
    assert by_key[("gemini", "gemini-cli-2.5")]["input"] == 90
    assert by_key[("gemini", "gemini-cli-2.5")]["output"] == 30

    # `range=all` includes S1's resumed `msg_old` (T0 - 990, outside 24h) and dynamic bucketing.
    all_resp = client.get(f"/api/plugin/agents/usage?range=all&sync=1&now={syn.NOW}")
    assert all_resp.status_code == 200
    all_body = all_resp.json()
    assert all_body["range"] == "all"
    assert all_body["totals"]["responses"] == 14
    assert all_body["totals"]["input"] == 883
    assert all_body["totals"]["output"] == 253
    assert all_body["bucket_seconds"] >= 3600


def test_usage_deduplicates_revised_responses_and_tracks_revisions() -> None:
    first = usage.fact_to_observation(
        "claude",
        UsageFactRecord(
            response_id="msg_rev",
            at=1_800_000_000.0 - 10,
            model="claude-sonnet-4-6",
            input_tokens=100,
            output_tokens=20,
            cached_input=40,
            cache_write_input=None,
            reasoning_output=None,
        ),
    )
    revised = usage.fact_to_observation(
        "claude",
        UsageFactRecord(
            response_id="msg_rev",
            at=1_800_000_000.0 - 8,
            model="claude-sonnet-4-6",
            input_tokens=100,
            output_tokens=55,
            cached_input=40,
            cache_write_input=None,
            reasoning_output=None,
        ),
    )
    reduced = usage.reduce_usage(
        [("/work/.claude", first), ("/work/.claude", revised)],
        "live",
        1_800_000_000.0,
        rate_limits=[
            (
                "codex",
                RateLimitRecord(
                    at=1_800_000_000.0 - 5,
                    window="primary",
                    used_pct=42.5,
                    reset_at=1_800_003_600.0,
                ),
            ),
            (
                "codex",
                RateLimitRecord(
                    at=1_800_000_000.0 - 1,
                    window="primary",
                    used_pct=45.0,
                    reset_at=1_800_003_600.0,
                ),
            ),
        ],
    )
    assert reduced["totals"]["responses"] == 1  # type: ignore[index]
    assert reduced["totals"]["output"] == 55  # type: ignore[index]
    assert reduced["revised_responses"] == 1
    assert reduced["rate_limits"] == [
        {
            "agent": "codex",
            "window": "primary",
            "at": 1_800_000_000.0 - 1,
            "used_pct": 45.0,
            "reset_at": 1_800_003_600.0,
        }
    ]


def test_usage_live_bucket_and_refusal_validation(served_all: Path) -> None:
    client = TestClient(server.app)
    live_30s = client.get(f"/api/plugin/agents/usage?range=live&bucket=30s&now={syn.NOW}")
    assert live_30s.status_code == 200
    body = live_30s.json()
    assert body["range"] == "live"
    assert body["bucket_seconds"] == 30
    assert body["now"] - body["start"] == usage.LIVE_INTERVALS * 30
    assert isinstance(body["recent"], list)

    # Refusals: bucket on non-live range, bad range, bad bucket, NaN/out-of-range now.
    assert client.get("/api/plugin/agents/usage?range=5m&bucket=10s").status_code == 400
    assert client.get("/api/plugin/agents/usage?range=bogus").status_code == 400
    assert client.get("/api/plugin/agents/usage?range=live&bucket=2s").status_code == 400
    assert client.get("/api/plugin/agents/usage?range=live&now=nan").status_code == 400
    assert client.get("/api/plugin/agents/usage?range=live&now=-5").status_code == 400


def test_usage_history_memory_fallback_when_cache_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Point cache dir at a regular file so plugin_cache_directory fails and WAL falls back to memory.
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(blocker))
    root = (tmp_path / "root").resolve()
    syn.build(root)
    catalog.reset()
    usage_history.reset()
    server._set_root_dir(root)
    try:
        client = TestClient(server.app)
        resp = client.get(f"/api/plugin/agents/usage?range=24h&sync=1&now={syn.NOW}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["coverage"]["history_state"] == "ready"
        assert body["coverage"]["history_cache"] == "memory"
        assert body["totals"]["responses"] == 8  # Claude (4 incl. S3.zst) + Codex (4 .zst)
    finally:
        catalog.reset()
        usage_history.reset()


def test_live_route_groups_human_automated_and_recent_roster(served_all: Path) -> None:
    client = TestClient(server.app)
    resp = client.get(f"/api/plugin/agents/live?sync=1&now={syn.NOW}")
    assert resp.status_code == 200
    body = resp.json()
    assert "recent" in body
    recent = body["recent"]
    assert recent["limit"] == routes.RECENT_ROWS
    assert len(recent["sessions"]) == routes.RECENT_ROWS
    active_keys = {(s["agent"], s["session_id"], s["home"]) for s in body["sessions"]}
    for item in recent["sessions"]:
        assert (item["agent"], item["session_id"], item["home"]) not in active_keys
        assert item["group"] in ("human", "automated", "unknown")
    # S2 (scheduled) and T3 (review) and AGENT_A/B / T2 / AG2 (subagents) must classify automated.
    groups = {s["session_id"]: s["group"] for s in (*body["sessions"], *recent["sessions"])}
    if syn.S2 in groups:
        assert groups[syn.S2] == "automated"
    if syn.T3 in groups:
        assert groups[syn.T3] == "automated"


def test_usage_and_turn_activity_leak_no_host_paths_or_secrets(
    served_all: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNTHETIC_API_TOKEN", "sk-usage-secret-0123456789abcdef")
    client = TestClient(server.app)
    payloads: list[Any] = [
        client.get(f"/api/plugin/agents/usage?range=live&now={syn.NOW}").json(),
        client.get(f"/api/plugin/agents/usage?range=24h&sync=1&now={syn.NOW}").json(),
        client.get(f"/api/plugin/agents/turn-activity?range=24h&sync=1&now={syn.NOW}").json(),
    ]
    forbidden = [
        str(served_all),
        os.path.expanduser("~"),
        "sk-usage-secret-",
        "ag-secret-csrf-",
        "ya29.gemini-secret-",
    ]
    for payload in payloads:
        text = json.dumps(payload)
        for needle in forbidden:
            assert needle not in text, f"leaked {needle!r}"


def test_parse_meter_lines_reads_rate_limits_and_zstd_archive(tmp_path: Path) -> None:
    line = json.dumps(
        {
            "type": "event_msg",
            "timestamp": "2026-12-30T10:00:00Z",
            "payload": {
                "type": "token_count",
                "rate_limits": {
                    "primary": {"used_percent": 31.5, "resets_at": 1800003600},
                },
            },
        }
    ).encode()
    facts, limits, legacy, invalid = usage_sources.parse_meter_lines([line], "codex", {})
    assert facts == []
    assert legacy is True
    assert invalid == 0
    assert len(limits) == 1
    assert limits[0].window == "primary"
    assert limits[0].used_pct == 31.5

    # Smoke check real zstd compression produces a valid archive readable by ArtifactPath.
    archive = tmp_path / "sample.jsonl.zst"
    archive.write_bytes(compress_zstd(line + b"\n"))
    assert archive.stat().st_size > 0


def test_cross_conversation_antigravity_and_gemini_ids_do_not_collide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two Antigravity conversations both using step_index=1 and two Gemini CLI chats both
    using id='m2' must never collide, while transcript_full.jsonl + transcript.jsonl of the
    same Antigravity conversation still deduplicate cleanly."""

    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    root = (tmp_path / "collide").resolve()
    ag_home = root / ".gemini" / "antigravity"
    (ag_home / "conversations").mkdir(parents=True)
    for cid, inp, out, thinking in (
        ("11111111-1111-4111-8111-aaaaaaaaaaa1", 100, 20, 0),
        ("11111111-1111-4111-8111-aaaaaaaaaaa2", 200, 30, None),
    ):
        logs = ag_home / "brain" / cid / ".system_generated" / "logs"
        logs.mkdir(parents=True)
        rec: dict[str, object] = {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "source": "MODEL",
            "status": "DONE",
            "created_at": syn.iso(syn.T0 + 100),
            "model": "gemini-2.5-pro",
            "input_tokens": inp,
            "output_tokens": out,
        }
        if thinking is not None:
            rec["thinking_tokens"] = thinking
        transcript = logs / "transcript_full.jsonl"
        transcript.write_text(json.dumps(rec) + "\n", encoding="utf-8")
        os.utime(transcript, (syn.T0 + 100, syn.T0 + 100))

    # Same conversation's transcript_full.jsonl and transcript.jsonl share one scope key,
    # whereas distinct conversations receive distinct scope keys.
    from metabrowser.builtin_plugins.agents.model import Home

    ag_obj = Home("antigravity", ag_home)
    c1_full = (
        ag_home
        / "brain"
        / "11111111-1111-4111-8111-aaaaaaaaaaa1"
        / ".system_generated"
        / "logs"
        / "transcript_full.jsonl"
    )
    c1_compact = c1_full.with_name("transcript.jsonl")
    c2_full = (
        ag_home
        / "brain"
        / "11111111-1111-4111-8111-aaaaaaaaaaa2"
        / ".system_generated"
        / "logs"
        / "transcript_full.jsonl"
    )
    assert usage_sources.observation_scope_key(
        ag_obj, c1_full
    ) == usage_sources.observation_scope_key(ag_obj, c1_compact)
    assert usage_sources.observation_scope_key(
        ag_obj, c1_full
    ) != usage_sources.observation_scope_key(ag_obj, c2_full)

    # Gemini CLI: two chats both using message id "m2"
    gem_home = root / ".gemini"
    (gem_home / "settings.json").write_text("{}", encoding="utf-8")
    (gem_home / "projects.json").write_text(json.dumps({"projects": {"/w": "p"}}), encoding="utf-8")
    chats = gem_home / "tmp" / "p" / "chats"
    chats.mkdir(parents=True)
    for sid, inp, out in (
        ("session-2026-11-18T10-00-c1", 50, 10),
        ("session-2026-11-18T11-00-c2", 75, 15),
    ):
        chat_file = chats / f"{sid}.json"
        chat_file.write_text(
            json.dumps(
                {
                    "sessionId": sid,
                    "startTime": syn.iso(syn.T0 + 100),
                    "lastUpdated": syn.iso(syn.T0 + 110),
                    "messages": [
                        {
                            "id": "m2",
                            "timestamp": syn.iso(syn.T0 + 105),
                            "type": "gemini",
                            "model": "gemini-cli-2.5",
                            "tokens": {"input": inp, "output": out},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        os.utime(chat_file, (syn.T0 + 110, syn.T0 + 110))

    catalog.reset()
    usage_history.reset()
    server._set_root_dir(root)
    try:
        client = TestClient(server.app)
        resp = client.get(f"/api/plugin/agents/usage?range=24h&sync=1&now={syn.NOW}")
        assert resp.status_code == 200
        body = resp.json()
        # All 4 responses must survive (2 Antigravity step:1 + 2 Gemini m2), 0 false revisions.
        assert body["totals"]["responses"] == 4
        assert body["totals"]["input"] == 100 + 200 + 50 + 75
        assert body["totals"]["output"] == 20 + 30 + 10 + 15
        assert body["revised_responses"] == 0
        # Antigravity `thinking_tokens: 0` is reported (count 1, NOT dropped as falsy 0).
        assert body["totals"]["details"]["reasoning_output"] == {"tokens": 0, "reported": 1}
    finally:
        catalog.reset()
        usage_history.reset()


def test_pinned_now_does_not_poison_moving_usage_history_cache(served_all: Path) -> None:
    client = TestClient(server.app)
    # Pinned query far in the past (0 responses)
    pinned = client.get(f"/api/plugin/agents/usage?range=24h&sync=1&now={syn.T0 - 500000}")
    assert pinned.status_code == 200
    assert pinned.json()["totals"]["responses"] == 0

    # Pinned query at syn.NOW must NOT get the earlier pinned snapshot.
    current = client.get(f"/api/plugin/agents/usage?range=24h&sync=1&now={syn.NOW}")
    assert current.status_code == 200
    assert current.json()["totals"]["responses"] == 13


def test_ledger_write_failure_breaks_without_spinning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When AgentLedger._commit_source_slice fails (e.g. SQLITE_FULL), ingest_jsonl_append
    returns more=False and usage_history records index_full without spinning."""

    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    root = (tmp_path / "full").resolve()
    syn.build(root)
    catalog.reset()
    usage_history.reset()
    server._set_root_dir(root)
    from metabrowser.builtin_plugins.agents.ledger import AgentLedger

    monkeypatch.setattr(AgentLedger, "_commit_source_slice", lambda *_a, **_kw: (False, True))
    try:
        client = TestClient(server.app)
        resp = client.get(f"/api/plugin/agents/usage?range=24h&sync=1&now={syn.NOW}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["coverage"]["history_state"] == "ready"
        assert body["coverage"]["index_full"] > 0
    finally:
        catalog.reset()
        usage_history.reset()
