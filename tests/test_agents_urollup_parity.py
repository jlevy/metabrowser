"""Unit tests for ``urollup_bridge`` and live token-conservation parity against ``urollup``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.agents import (
    catalog,
    urollup_bridge,
    usage_history,
)
from metabrowser.builtin_plugins.agents.model import Home
from metabrowser.plugin_api import BoundedToolResult, PluginAvailability, ToolExecutionError
from tests import agents_synthetic_home as syn


def test_parse_urollup_json_v2_and_rejects_other_schemas() -> None:
    payload: dict[str, object] = {
        "schema_version": 2,
        "totals": {
            "tokens": {
                "uncached_input": 100,
                "cache_read": 40,
                "cache_write": 10,
                "inclusive_input": 150,
                "output": 60,
                "reasoning": 15,
            },
            "requests": {"owned": 3, "ambiguous": 1, "unknown": 0},
            "cost_usd": 0.0425,
        },
        "coverage": {"complete": True},
        "diagnostics": [{"level": "info", "message": "ok"}],
        "pricing": {
            "catalog_version": "2026-12-01",
            "priced_requests": 3,
            "default_assumed_requests": 0,
            "partially_priced_requests": 0,
            "unpriced_requests": 1,
            "priced_tokens": 200,
            "unpriced_tokens": 10,
        },
    }
    parsed = urollup_bridge.parse_urollup_json(payload, version="urollup 0.1.0")
    assert parsed is not None
    assert parsed.inclusive_input_tokens == 150
    assert parsed.output_tokens == 60
    assert parsed.cache_read_tokens == 40
    assert parsed.cache_write_tokens == 10
    assert parsed.reasoning_tokens == 15
    assert parsed.requests == 4
    assert parsed.complete is True
    assert parsed.diagnostics_count == 1
    assert parsed.pricing is not None
    assert parsed.pricing.cost_usd == pytest.approx(0.0425)
    assert parsed.pricing.catalog_version == "2026-12-01"
    assert parsed.pricing.priced_requests == 3
    assert parsed.pricing.unpriced_requests == 1

    # Reject unknown schema versions cleanly.
    assert urollup_bridge.parse_urollup_json({"schema_version": 1}) is None
    assert urollup_bridge.parse_urollup_json({"schema_version": 3}) is None
    assert urollup_bridge.parse_urollup_json({}) is None


def test_probe_urollup_missing_and_error_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    urollup_bridge.reset_availability_cache()
    monkeypatch.setattr(urollup_bridge.shutil, "which", lambda _name: None)
    avail, ver = urollup_bridge.probe_urollup()
    assert avail.enabled is False
    assert avail.remedy is not None
    assert "urollup" in (avail.remedy.command or "")
    assert ver is None

    urollup_bridge.reset_availability_cache()
    monkeypatch.setattr(urollup_bridge.shutil, "which", lambda _name: "/fake/urollup")

    def _boom(*_args: object, **_kwargs: object) -> BoundedToolResult:
        raise ToolExecutionError("timed out", code="tool_timeout")

    monkeypatch.setattr(urollup_bridge, "_run_tool_sync", _boom)
    avail2, ver2 = urollup_bridge.probe_urollup()
    assert avail2.enabled is False
    assert ver2 is None
    urollup_bridge.reset_availability_cache()


def test_usage_route_optional_pricing_preserves_builtin_totals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    root = (tmp_path / "root").resolve()
    syn.build(root)
    catalog.reset()
    usage_history.reset()
    server._set_root_dir(root)
    fake_summary = urollup_bridge.UrollupSummary(
        version="urollup 0.1.0",
        inclusive_input_tokens=999999,  # intentionally distinct to prove totals are never mixed
        output_tokens=888888,
        cache_read_tokens=None,
        cache_write_tokens=None,
        reasoning_tokens=None,
        requests=99,
        complete=True,
        pricing=urollup_bridge.UrollupPricing(
            catalog_version="test-cat",
            cost_usd=1.23,
            priced_requests=8,
            default_assumed_requests=0,
            partially_priced_requests=0,
            unpriced_requests=0,
            priced_tokens=1000,
            unpriced_tokens=0,
        ),
        diagnostics_count=0,
    )
    monkeypatch.setattr(
        urollup_bridge,
        "probe_urollup",
        lambda: (
            PluginAvailability(enabled=True, doctor_state="ok", summary="ok"),
            "urollup 0.1.0",
        ),
    )
    monkeypatch.setattr(urollup_bridge, "run_urollup_report", lambda *_a, **_kw: fake_summary)
    try:
        client = TestClient(server.app)
        resp = client.get(f"/api/plugin/agents/usage?range=7d&pricing=1&sync=1&now={syn.NOW}")
        assert resp.status_code == 200
        body = resp.json()
        # Built-in WAL totals remain untouched and separate from urollup pricing.
        assert body["totals"]["responses"] == 9
        assert body["coverage"]["engines"] == {"usage": "builtin", "pricing": "urollup"}
        assert body["pricing"]["available"] is True
        assert body["pricing"]["engine"] == "urollup"
        assert body["pricing"]["pricing"]["cost_usd"] == pytest.approx(1.23)
    finally:
        catalog.reset()
        usage_history.reset()


def test_live_urollup_token_conservation_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify exact token-conservation equality between built-in WAL metering and urollup."""

    urollup_bridge.reset_availability_cache()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    root = (tmp_path / "parity").resolve()
    now = 1_800_000_000.0
    ts1 = "2027-01-15T07:50:00Z"
    ts2 = "2027-01-15T07:55:00Z"

    # 1. Claude Code transcript (uncached 100 + cache_read 40 + cache_write 10 = 150 inclusive input)
    claude_dir = root / ".claude" / "projects" / "-work-parity"
    claude_dir.mkdir(parents=True)
    (root / ".claude" / "sessions").mkdir(parents=True, exist_ok=True)
    (claude_dir / "11111111-1111-4111-8111-111111111111.jsonl").write_text(
        json.dumps(
            {
                "type": "assistant",
                "sessionId": "11111111-1111-4111-8111-111111111111",
                "uuid": "u1",
                "parentUuid": None,
                "timestamp": ts1,
                "message": {
                    "id": "msg_parity_1",
                    "model": "claude-sonnet-4-6",
                    "role": "assistant",
                    "content": [{"type": "text", "text": "hello"}],
                    "usage": {
                        "input_tokens": 100,
                        "output_tokens": 25,
                        "cache_read_input_tokens": 40,
                        "cache_creation_input_tokens": 10,
                    },
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

    # 2. Antigravity transcript (uncached 120 + cache_read 60 = 180 inclusive input, 45 output)
    ag_dir = (
        root
        / ".gemini"
        / "antigravity"
        / "brain"
        / "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1"
        / ".system_generated"
        / "logs"
    )
    ag_dir.mkdir(parents=True)
    (root / ".gemini" / "antigravity" / "conversations").mkdir(parents=True, exist_ok=True)
    (ag_dir / "transcript_full.jsonl").write_text(
        json.dumps(
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "source": "MODEL",
                "status": "DONE",
                "created_at": ts2,
                "model": "gemini-2.5-pro",
                "content": "checked",
                "input_tokens": 120,
                "output_tokens": 45,
                "cache_read_tokens": 60,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    catalog.reset()
    usage_history.reset()
    server._set_root_dir(root)
    try:
        client = TestClient(server.app)
        resp = client.get(f"/api/plugin/agents/usage?range=all&sync=1&now={now}")
        assert resp.status_code == 200
        builtin = resp.json()
        assert builtin["totals"]["responses"] == 2
        assert builtin["totals"]["input"] == 330
        assert builtin["totals"]["output"] == 70
        assert builtin["totals"]["details"]["cached_input"]["tokens"] == 100
        assert builtin["totals"]["details"]["cache_write_input"]["tokens"] == 10

        avail, _ver = urollup_bridge.probe_urollup()
        if not avail.enabled:
            assert avail.doctor_state == "info"
            assert avail.remedy is not None
            return

        ur = urollup_bridge.run_urollup_report(
            [
                Home("claude", root / ".claude"),
                Home("antigravity", root / ".gemini" / "antigravity"),
            ],
            until=now,
        )
        assert ur is not None
        assert builtin["totals"]["responses"] == ur.requests == 2
        assert builtin["totals"]["input"] == ur.inclusive_input_tokens == 330
        assert builtin["totals"]["output"] == ur.output_tokens == 70
        assert (
            builtin["totals"]["details"]["cached_input"]["tokens"]
            == (ur.cache_read_tokens or 0)
            == 100
        )
        assert (
            builtin["totals"]["details"]["cache_write_input"]["tokens"]
            == (ur.cache_write_tokens or 0)
            == 10
        )
    finally:
        catalog.reset()
        usage_history.reset()
