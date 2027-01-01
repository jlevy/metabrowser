"""Tests for plugin SQLite, plugin events, WAL ledger, incremental discovery, ETags, and SessionMonitor."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Generator
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode

import pytest
from starlette.requests import Request
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.agents import (
    antigravity,
    catalog,
    claude,
    codex,
    gemini,
    ledger,
    monitor,
    routes,
)
from metabrowser.builtin_plugins.agents.model import Home
from metabrowser.cli import doctor
from metabrowser.events import (
    PLUGIN_EVENT_MAX_BYTES,
    EventEnvelope,
    PluginEvent,
    encode_sse,
)
from metabrowser.plugin_api import (
    open_plugin_sqlite,
    publish_plugin_event,
)
from tests import agents_synthetic_home as syn


@pytest.fixture
def served_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes]]:
    """Both synthetic home suites under one served root with an isolated private cache."""

    cache = tmp_path / "cache-home"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))
    root = tmp_path / "root"
    root.mkdir()
    homes = syn.build(root)
    gem_homes = syn.build_gemini(root)
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(catalog, "PROBE", lambda pid, _start: pid == syn.PID_LIVE)
    monkeypatch.setattr(catalog, "REFRESH_MIN_INTERVAL_SECONDS", 0.0)
    yield homes, gem_homes
    monitor.reset()
    catalog.reset()


def _get(
    handler: object,
    params: dict[str, object] | None = None,
    *,
    req_headers: list[tuple[bytes, bytes]] | None = None,
    **extra: object,
) -> tuple[int, dict[str, str], bytes]:
    merged: dict[str, object] = {}
    if params:
        merged.update(params)
    merged.update(extra)
    query = urlencode({k: str(v) for k, v in merged.items()})
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "query_string": query.encode(),
            "headers": req_headers or [],
        }
    )
    response = handler(request)  # type: ignore[operator]
    return response.status_code, dict(response.headers), bytes(response.body)


# -- Core platform: open_plugin_sqlite and publish_plugin_event ---------------------------


def test_open_plugin_sqlite_validates_names_and_roundtrips_wal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))

    with pytest.raises(ValueError, match="not a safe SQLite database filename"):
        open_plugin_sqlite("agents", "../escape.sqlite")
    with pytest.raises(ValueError, match="not a safe SQLite database filename"):
        open_plugin_sqlite("agents", "nested/db.sqlite")

    store = open_plugin_sqlite("agents", "test-roundtrip.sqlite")
    try:

        def _seed() -> bytes:
            with sqlite3.connect(":memory:") as db:
                db.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
                db.execute("PRAGMA user_version = 1")
                return db.serialize()

        store.ensure_initialized(_seed)
        store.write(lambda conn: conn.execute("INSERT INTO kv VALUES ('a', '1')"))
        got = store.read(lambda conn: conn.execute("SELECT v FROM kv WHERE k = 'a'").fetchone())
        assert got == ("1",)
        assert store.path.is_file()
    finally:
        store.close()


def test_publish_plugin_event_validates_bounds_and_delivers_over_sse(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
) -> None:
    del served_all
    with pytest.raises(ValueError, match="plugin"):
        publish_plugin_event("bad name!", "update", {})
    with pytest.raises(ValueError, match="topic"):
        publish_plugin_event("agents", "bad topic!", {})
    with pytest.raises(ValueError, match="bytes"):
        publish_plugin_event("agents", "update", {"blob": "x" * (PLUGIN_EVENT_MAX_BYTES + 100)})

    # Wire format roundtrip of PluginEvent via encode_sse.
    ev = PluginEvent(plugin="agents", topic="update", payload={"revision": 7})
    frame = encode_sse(EventEnvelope(id=1, event=ev)).decode("utf-8")
    assert "event: plugin.event\n" in frame
    data_line = next(line for line in frame.splitlines() if line.startswith("data: "))
    wire = json.loads(data_line.removeprefix("data: "))
    assert wire == {
        "type": "plugin.event",
        "plugin": "agents",
        "topic": "update",
        "payload": {"revision": 7},
    }

    # Verify live delivery into the running server's _EventBus when the app lifespan is active.
    with TestClient(server.app):
        # With zero SSE subscribers connected, publish is a cheap no-op returning False.
        assert publish_plugin_event("agents", "update", {"revision": 99}) is False

        # Once a subscriber connects to the event bus, publish returns True and delivers the frame.
        import asyncio

        bus = server.app.state.inventory_event_bus
        queue: asyncio.Queue[EventEnvelope] = asyncio.Queue(maxsize=16)
        bus._connections[queue] = None  # pyright: ignore[reportPrivateUsage]
        try:
            assert publish_plugin_event("agents", "update", {"revision": 99}) is True
            deadline = time.monotonic() + 2.0
            while queue.empty() and time.monotonic() < deadline:
                time.sleep(0.01)
            envelope = queue.get_nowait()
            assert isinstance(envelope.event, PluginEvent)
            assert envelope.event.plugin == "agents"
            assert envelope.event.topic == "update"
            assert envelope.event.payload == {"revision": 99}
        finally:
            bus._connections.pop(queue, None)  # pyright: ignore[reportPrivateUsage]


# -- Unified WAL ledger: warm overlay, fail-closed schema, and O(delta) append ------------


def test_warm_overlay_answers_immediately_before_slow_discover_finishes(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    homes, _ = served_all
    # First process populates the WAL ledger.
    status, _, raw = _get(routes.catalog_handler, folder=".claude", sync=1, now=syn.NOW)
    assert status == 200
    assert json.loads(raw)["totals"]["sessions"] == 5

    # Simulate a second process whose cold `discover()` stalls behind an event.
    catalog.reset()
    release = threading.Event()
    real_discover = claude.discover

    def slow_discover(home: Home) -> list[object]:
        release.wait(10)
        return real_discover(home)  # type: ignore[return-value]

    monkeypatch.setattr(claude, "discover", slow_discover)
    try:
        started = time.monotonic()
        status, _, raw = _get(routes.catalog_handler, folder=".claude", now=syn.NOW)
        elapsed = time.monotonic() - started
        assert status == 200
        body = json.loads(raw)
        assert elapsed < 1.0
        # Warm overlay already serves all 5 cached sessions while scanning on disk!
        assert body["totals"]["sessions"] == 5
        assert body["progress"]["complete"] is False

        # An already-cached session returns 200 immediately from the warm overlay.
        s_status, _, _ = _get(routes.session_handler, agent="claude", id=syn.S1, now=syn.NOW)
        assert s_status == 200

        # A brand-new / missing session still gets retryable 503 catalog_incomplete until discover completes.
        miss_status, _, miss_raw = _get(
            routes.session_handler, agent="claude", id="brand-new-sid", now=syn.NOW
        )
        assert miss_status == 503
        assert json.loads(miss_raw)["code"] == "catalog_incomplete"
    finally:
        release.set()
        catalog.catalog_for(homes.claude).complete(timeout=30)


def test_future_ledger_schema_fails_closed_and_surfaces_in_doctor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))
    home_dir = tmp_path / "home"
    home_dir.mkdir()

    opened = ledger.AgentLedger.open("claude", home_dir)
    assert opened is not None
    db_path = opened.path
    opened.close()

    # Bump PRAGMA user_version past LEDGER_SCHEMA to simulate a newer Metabrowser build.
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(f"PRAGMA user_version = {ledger.LEDGER_SCHEMA + 5}")
        conn.commit()
    before_bytes = db_path.read_bytes()
    wal_path = Path(f"{db_path}-wal")
    shm_path = Path(f"{db_path}-shm")
    assert not wal_path.exists() and not shm_path.exists()

    # Opening must fail closed without mutating the DB or creating WAL sidecars (Review A2).
    assert ledger.AgentLedger.open("claude", home_dir) is None
    assert db_path.read_bytes() == before_bytes
    assert not wal_path.exists() and not shm_path.exists()

    # Compatibility scan and `metab doctor` cache_check both report the newer ledger cleanly.
    verdict = ledger.check_ledgers_compatibility(cache)
    assert verdict is not None
    assert verdict[0] == "newer"
    assert verdict[2] == str(ledger.LEDGER_SCHEMA + 5)

    check = doctor.cache_check()
    assert check.state == "problem"
    assert "agents ledger" in check.summary
    assert check.remedy is not None

    # A corrupted ledger file reports status="unknown" instead of silently passing (Review A2).
    db_path.write_bytes(b"not-a-sqlite-database-at-all")
    corrupt_verdict = ledger.check_ledgers_compatibility(cache)
    assert corrupt_verdict is not None
    assert corrupt_verdict[0] == "unknown"


def test_ledger_incremental_append_anchor_rotation_and_all_provider_extractors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))

    # -- Claude incremental append, partial trailing line, and rotation reset --
    claude_home = tmp_path / ".claude"
    proj = claude_home / "projects" / "-p"
    proj.mkdir(parents=True)
    transcript = proj / "s1.jsonl"
    line1 = json.dumps(
        {
            "type": "assistant",
            "timestamp": syn.iso(syn.T0 + 10),
            "message": {
                "id": "msg_1",
                "model": "claude-sonnet-4",
                "usage": {
                    "input_tokens": 100,
                    "cache_read_input_tokens": 40,
                    "cache_creation_input_tokens": 10,
                    "output_tokens": 25,
                    "output_tokens_details": {"thinking_tokens": 5},
                },
            },
        }
    )
    # Write one complete line plus an incomplete trailing partial line.
    transcript.write_bytes((line1 + "\n" + '{"type":"assistant","partial":').encode("utf-8"))

    cled = ledger.AgentLedger.open("claude", claude_home)
    assert cled is not None
    try:
        r1 = cled.ingest_jsonl_append(transcript, claude.extract_usage_line)
        assert r1.changed is True
        assert r1.reset is False
        assert r1.facts_written == 1
        assert r1.new_offset == len((line1 + "\n").encode("utf-8"))

        facts = cled.query_usage_facts()
        assert len(facts) == 1
        assert (facts[0].response_id, facts[0].input_tokens, facts[0].output_tokens) == (
            "msg_1",
            150,
            25,
        )
        assert (facts[0].cached_input, facts[0].cache_write_input, facts[0].reasoning_output) == (
            40,
            10,
            5,
        )

        # Finish the partial line + append a second non-usage line (skipped by C prefilter).
        line2 = json.dumps(
            {
                "type": "assistant",
                "timestamp": syn.iso(syn.T0 + 20),
                "message": {
                    "id": "msg_2",
                    "model": "claude-sonnet-4",
                    "usage": {"input_tokens": 50, "output_tokens": 12},
                },
            }
        )
        noise = json.dumps({"type": "user", "message": {"content": "hello"}})
        # Rewind the partial tail cleanly and append valid lines at r1.new_offset.
        with transcript.open("r+b") as fh:
            fh.seek(r1.new_offset)
            fh.truncate()
            fh.write((noise + "\n" + line2 + "\n").encode("utf-8"))

        seen_lines: list[bytes] = []

        def tracking_extract(raw: bytes) -> object:
            seen_lines.append(raw)
            return claude.extract_usage_line(raw)

        r2 = cled.ingest_jsonl_append(transcript, tracking_extract)  # type: ignore[arg-type]
        assert r2.changed is True
        assert r2.reset is False
        assert r2.facts_written == 1
        # Prefilter skipped `noise` before calling Python extractor!
        assert len(seen_lines) == 1
        assert [f.response_id for f in cled.query_usage_facts()] == ["msg_1", "msg_2"]

        # Unchanged file is an O(1) stat no-op.
        r3 = cled.ingest_jsonl_append(transcript, claude.extract_usage_line)
        assert r3.changed is False and r3.bytes_read == 0

        # Truncation / rewrite invalidates the anchor and resets facts cleanly.
        transcript.write_bytes((line2 + "\n").encode("utf-8"))
        r4 = cled.ingest_jsonl_append(transcript, claude.extract_usage_line)
        assert r4.changed is True and r4.reset is True
        assert [f.response_id for f in cled.query_usage_facts()] == ["msg_2"]
    finally:
        cled.close()

    # -- Codex turn_context + token_usage_record + rate_limits join --
    codex_home = tmp_path / ".codex"
    rollout = codex_home / "sessions" / "rollout-1.jsonl"
    rollout.parent.mkdir(parents=True)
    rollout.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "turn_context",
                        "timestamp": syn.iso(syn.T0 + 1),
                        "payload": {"turn_id": "turn-7", "model": "gpt-5.4"},
                    }
                ),
                json.dumps(
                    {
                        "type": "token_usage_record",
                        "timestamp": syn.iso(syn.T0 + 2),
                        "payload": {
                            "response_id": "resp-7",
                            "turn_id": "turn-7",
                            "usage": {
                                "input_tokens": 200,
                                "output_tokens": 40,
                                "cached_input_tokens": 80,
                                "reasoning_output_tokens": 10,
                            },
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "event_msg",
                        "timestamp": syn.iso(syn.T0 + 3),
                        "payload": {
                            "type": "token_count",
                            "rate_limits": {
                                "primary": {"used_percent": 22.5, "resets_at": syn.T0 + 3600}
                            },
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    xled = ledger.AgentLedger.open("codex", codex_home)
    assert xled is not None
    try:
        res = xled.ingest_jsonl_append(rollout, codex.extract_usage_line)
        assert res.facts_written == 1
        facts = xled.query_usage_facts()
        assert len(facts) == 1
        assert facts[0].model == "gpt-5.4"  # joined from turn_models!
        assert facts[0].cached_input == 80
        assert facts[0].reasoning_output == 10
        assert xled.source_counts()["rate_limits"] == 1
    finally:
        xled.close()

    # -- Antigravity PLANNER_RESPONSE + Gemini CLI extract_usage_document --
    ag_delta = antigravity.extract_usage_line(
        json.dumps(
            {
                "step_index": 4,
                "type": "PLANNER_RESPONSE",
                "created_at": syn.iso(syn.T0 + 5),
                "model": "gemini-3-pro",
                "input_tokens": 300,
                "output_tokens": 60,
                "cache_read_tokens": 100,
            }
        ).encode("utf-8")
    )
    assert ag_delta is not None and len(ag_delta.facts) == 1
    assert (ag_delta.facts[0].response_id, ag_delta.facts[0].cached_input) == ("step:4", 100)

    gem_chat = tmp_path / "session-test.json"
    gem_chat.write_text(
        json.dumps(
            {
                "lastUpdated": syn.iso(syn.T0 + 50),
                "messages": [
                    {
                        "id": "m1",
                        "type": "gemini",
                        "model": "gemini-2.5-pro",
                        "timestamp": syn.iso(syn.T0 + 45),
                        "tokens": {"input": 500, "output": 90, "cached": 200, "thoughts": 30},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    gem_delta = gemini.extract_usage_document(gem_chat)
    assert gem_delta is not None and len(gem_delta.facts) == 1
    assert (gem_delta.facts[0].response_id, gem_delta.facts[0].reasoning_output) == (
        "session-test:m1",
        30,
    )


# -- Codex incremental discover_since and interrupted status across providers -------------


def test_codex_discover_since_uses_disjoint_union_without_duplicates(tmp_path: Path) -> None:
    homes = syn.build(tmp_path)
    # Insert one legacy row with updated_at_ms IS NULL and recent updated_at (seconds).
    with closing(sqlite3.connect(homes.codex.path / "state_5.sqlite")) as conn:
        conn.execute(
            "INSERT INTO threads (id, rollout_path, created_at, updated_at, cwd, title, "
            "git_branch, model, thread_source, updated_at_ms) "
            "VALUES ('legacy-sec-thread', '', ?, ?, '/work/legacy', 'Legacy sec', 'main', "
            "'gpt-5', 'cli', NULL)",
            (int(syn.NOW - 50), int(syn.NOW - 10)),
        )
        conn.commit()

    recent = codex.discover(homes.codex, since=syn.NOW - 30.0)
    found_ids = [s.session_id for s in recent]
    # Zero duplicates and includes both updated_at_ms rows (T5) and updated_at-only fallback row!
    assert len(found_ids) == len(set(found_ids))
    assert syn.T5 in found_ids
    assert "legacy-sec-thread" in found_ids
    assert syn.T1 not in found_ids  # older thread excluded by watermark


def test_interrupted_status_detected_across_all_four_providers(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
) -> None:
    homes, gem_homes = served_all

    # 1. Claude: trailing system/turn_aborted -> interrupted
    c_proj = homes.claude.path / "projects" / "-work-alpha"
    c_path = c_proj / "44444444-4444-4444-8444-444444444444.jsonl"
    c_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "44444444-4444-4444-8444-444444444444",
                        "timestamp": syn.iso(syn.T0 + 100),
                        "message": {"content": "run"},
                    }
                ),
                json.dumps(
                    {
                        "type": "system",
                        "subtype": "turn_aborted",
                        "sessionId": "44444444-4444-4444-8444-444444444444",
                        "timestamp": syn.iso(syn.T0 + 105),
                        "content": "user interrupted",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # 2. Codex: thread_turns.status = 'interrupted' on T4 -> interrupted
    with closing(sqlite3.connect(homes.codex.path / "thread_history_1.sqlite")) as conn:
        conn.execute(
            "UPDATE thread_turns SET status = 'interrupted' WHERE thread_id IN (?, ?)",
            (syn.T4, syn.H4),
        )
        conn.commit()

    # 3. Antigravity: trailing CANCELLED step -> interrupted
    ag_log = (
        gem_homes.antigravity.path
        / "brain"
        / syn.AG2
        / ".system_generated"
        / "logs"
        / "transcript_full.jsonl"
    )
    with ag_log.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "step_index": 99,
                    "type": "GENERIC",
                    "source": "SYSTEM",
                    "status": "CANCELLED",
                    "created_at": syn.iso(syn.T0 + 250),
                    "content": "cancelled by user",
                }
            )
            + "\n"
        )

    # 4. Gemini CLI: toolCall status = 'cancelled' -> interrupted
    g_chat = gem_homes.gemini.path / "tmp" / "proj-zeta" / "chats" / f"{syn.G1}.json"
    data = json.loads(g_chat.read_text(encoding="utf-8"))
    data["messages"].append(
        {
            "type": "gemini",
            "timestamp": syn.iso(syn.T0 + 350),
            "toolCalls": [{"name": "run_shell_command", "status": "cancelled", "args": {}}],
        }
    )
    g_chat.write_text(json.dumps(data), encoding="utf-8")

    status, _, raw = _get(routes.sessions_handler, sync=1, now=syn.NOW, status="interrupted")
    assert status == 200
    body = json.loads(raw)
    interrupted_agents = {(r["agent"], r["session_id"]) for r in body["sessions"]}
    assert ("claude", "44444444-4444-4444-8444-444444444444") in interrupted_agents
    assert ("codex", syn.T4) in interrupted_agents
    assert ("antigravity", syn.AG2) in interrupted_agents
    assert ("gemini", syn.G1) in interrupted_agents


# -- Scoped ETags and 304 Not Modified ----------------------------------------------------


def test_agent_routes_emit_scoped_etags_and_answer_304_when_unchanged(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    homes, _ = served_all
    # Hold the normal refresh duty interval so steady-state conditional requests hit the cached snapshot.
    monkeypatch.setattr(catalog, "REFRESH_MIN_INTERVAL_SECONDS", 60.0)
    cases: list[tuple[object, dict[str, object]]] = [
        (routes.catalog_handler, {"folder": ".claude", "sync": 1, "now": syn.NOW}),
        (routes.sessions_handler, {"folder": ".claude", "sync": 1, "now": syn.NOW}),
        (routes.session_handler, {"agent": "claude", "id": syn.S1, "sync": 1, "now": syn.NOW}),
        (routes.live_handler, {"folder": ".claude", "sync": 1, "now": syn.NOW}),
    ]
    for handler, params in cases:
        status, headers, body = _get(handler, params)
        assert status == 200
        assert body
        etag = headers.get("etag") or headers.get("ETag")
        assert etag and etag.startswith('"')
        assert headers.get("cache-control") == "no-cache"

        # Matching If-None-Match returns 304 with empty body and identical ETag.
        status2, headers2, body2 = _get(
            handler,
            {k: v for k, v in params.items() if k != "sync"},
            req_headers=[(b"if-none-match", etag.encode("ascii"))],
        )
        assert status2 == 304
        assert body2 == b""
        assert (headers2.get("etag") or headers2.get("ETag")) == etag

    # Mutating a Claude transcript moves the catalog revision -> ETag changes -> 200!
    _, h_before, _ = _get(routes.catalog_handler, folder=".claude", sync=1, now=syn.NOW)
    etag_before = h_before["etag"]
    transcript = next(homes.claude.path.glob(f"projects/*/{syn.S1}.jsonl"))
    with transcript.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps({"type": "system", "subtype": "info", "timestamp": syn.iso(syn.NOW)}) + "\n"
        )
    status_after, h_after, _ = _get(
        routes.catalog_handler,
        req_headers=[(b"if-none-match", etag_before.encode("ascii"))],
        folder=".claude",
        sync=1,
        now=syn.NOW,
    )
    assert status_after == 200
    assert h_after["etag"] != etag_before


# -- SessionMonitor + POST /api/plugin/agents/watch ---------------------------------------


def test_watch_route_and_session_monitor_deduplicate_ingest_and_coalesce_events(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    homes, _ = served_all
    published: list[tuple[str, str, dict[str, object]]] = []

    def fake_publish(plugin: str, topic: str, payload: dict[str, object]) -> bool:
        published.append((plugin, topic, payload))
        return True

    monkeypatch.setattr(monitor, "publish_plugin_event", fake_publish)
    monkeypatch.setattr(monitor, "PUSH_COALESCE_SECONDS", 0.0)
    # Drive monitor ticks synchronously via run_once() so the background loop never races with test writes.
    monkeypatch.setattr(monitor.SessionMonitor, "_ensure_worker_locked", lambda _self: None)

    # Prime catalog so S1 is known.
    assert _get(routes.catalog_handler, folder=".claude", sync=1, now=syn.NOW)[0] == 200

    with TestClient(server.app) as client:
        rel_path = f".claude/projects/-work-alpha/{syn.S1}.jsonl"

        # Register watch twice -> deduplicated to 1 active watch!
        r1 = client.post(
            "/api/plugin/agents/watch", json={"scope": "session", "path": rel_path, "ttl": 30}
        )
        assert r1.status_code == 200
        assert r1.json()["accepted"] is True
        assert r1.json()["active_watches"] == 1

        r2 = client.post(
            "/api/plugin/agents/watch", json={"scope": "session", "path": rel_path, "ttl": 30}
        )
        assert r2.status_code == 200
        assert r2.json()["active_watches"] == 1

        # Reject invalid actions, bad paths, and oversized bodies.
        assert client.post("/api/plugin/agents/watch", json={"action": "bogus"}).status_code == 400
        assert (
            client.post(
                "/api/plugin/agents/watch", json={"scope": "session", "path": "../escape"}
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/plugin/agents/watch",
                content=b"{" + b" " * (routes.MAX_WATCH_BODY_BYTES + 10) + b"}",
                headers={"Content-Type": "application/json"},
            ).status_code
            == 413
        )

        # Baseline tick establishes cursor without spurious push.
        mon = monitor.monitor()
        mon.run_once()
        published.clear()

        # No disk change -> zero pushes!
        assert mon.run_once() == 0
        assert published == []

        # Append a metered assistant response -> O(delta) ledger ingest + coalesced plugin event!
        transcript = homes.claude.path / "projects" / "-work-alpha" / f"{syn.S1}.jsonl"
        with transcript.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "type": "assistant",
                        "sessionId": syn.S1,
                        "timestamp": syn.iso(syn.NOW + 1),
                        "message": {
                            "id": "msg_live_99",
                            "model": "claude-test-1",
                            "usage": {"input_tokens": 333, "output_tokens": 77},
                        },
                    }
                )
                + "\n"
            )

        assert mon.run_once() == 1
        assert len(published) == 1
        plugin_name, topic, payload = published[0]
        assert (plugin_name, topic) == ("agents", "update")
        assert payload["scope"] == "session"
        assert payload["path"] == rel_path
        assert int(payload["facts_delta"]) >= 1  # type: ignore[arg-type]

        # Verify the WAL ledger now holds `msg_live_99`.
        led = catalog.catalog_for(homes.claude).open_ledger()
        assert led is not None
        assert any(f.response_id == "msg_live_99" for f in led.query_usage_facts())

        # Unwatch removes the scope immediately -> zero active watches!
        ru = client.post(
            "/api/plugin/agents/watch",
            json={"action": "unwatch", "scope": "session", "path": rel_path},
        )
        assert ru.status_code == 200
        assert ru.json()["accepted"] is True
        assert ru.json()["active_watches"] == 0


# -- Review A regression tests (A1, A4, A5, A6, A7, A9, A10, A14, A16) --------------------


def test_watch_rejects_non_transcript_secrets_inside_agent_homes(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
) -> None:
    """Review A1: non-transcript files inside homes (oauth_creds, hub_*, settings) are refused."""

    homes, _ = served_all
    (homes.claude.path / "settings.json").write_text('{"apiKey":"sk-secret"}\n', encoding="utf-8")
    with TestClient(server.app) as client:
        for forbidden in (
            ".gemini/oauth_creds.json",
            ".gemini/antigravity/daemon/hub_1.json",
            ".claude/settings.json",
        ):
            res = client.post(
                "/api/plugin/agents/watch", json={"scope": "session", "path": forbidden}
            )
            assert res.status_code == 404, (forbidden, res.status_code, res.text)
    assert monitor.monitor().active_count() == 0


def test_ledger_long_line_past_slice_and_reset_without_newline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review A5: a line longer than max_bytes advances cleanly and reset wipes stale facts."""

    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))

    claude_home = tmp_path / ".claude"
    proj = claude_home / "projects" / "-p"
    proj.mkdir(parents=True)
    transcript = proj / "long.jsonl"

    long_line = (
        json.dumps(
            {
                "type": "assistant",
                "timestamp": syn.iso(syn.T0 + 10),
                "padding": "p" * 400,
                "message": {
                    "id": "msg_long_1",
                    "model": "claude-sonnet-4",
                    "usage": {"input_tokens": 55, "output_tokens": 11},
                },
            }
        )
        + "\n"
        + json.dumps(
            {
                "type": "assistant",
                "timestamp": syn.iso(syn.T0 + 12),
                "message": {
                    "id": "msg_long_2",
                    "model": "claude-sonnet-4",
                    "usage": {"input_tokens": 22, "output_tokens": 7},
                },
            }
        )
        + "\n"
    )
    transcript.write_bytes(long_line.encode("utf-8"))

    cled = ledger.AgentLedger.open("claude", claude_home)
    assert cled is not None
    try:
        # max_bytes=128 is smaller than line 1 (~550 bytes): must NOT stall!
        r1 = cled.ingest_jsonl_append(transcript, claude.extract_usage_line, max_bytes=128)
        assert r1.changed is True and r1.facts_written == 1 and r1.more is True
        r2 = cled.ingest_jsonl_append(transcript, claude.extract_usage_line, max_bytes=128)
        assert r2.changed is True and r2.facts_written == 1 and r2.more is False
        assert [f.response_id for f in cled.query_usage_facts()] == ["msg_long_1", "msg_long_2"]

        # Truncation/rewrite with no trailing newline yet must still wipe stale facts.
        transcript.write_bytes(b'{"type":"assistant","incomplete":')
        r3 = cled.ingest_jsonl_append(transcript, claude.extract_usage_line, max_bytes=128)
        assert r3.reset is True and r3.changed is True
        assert cled.query_usage_facts() == []
    finally:
        cled.close()


def test_monitor_no_duplicate_push_lease_refcounting_and_stop_restart(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reviews A4, A9, A10: zero duplicate push after facts, per-client lease_id, and stop->watch."""

    homes, _ = served_all
    published: list[dict[str, object]] = []
    monkeypatch.setattr(
        monitor,
        "publish_plugin_event",
        lambda _p, _t, payload: (published.append(dict(payload)), True)[1],
    )
    monkeypatch.setattr(monitor, "PUSH_COALESCE_SECONDS", 0.0)
    orig_ensure_worker = monitor.SessionMonitor._ensure_worker_locked  # pyright: ignore[reportPrivateUsage]
    # Drive ticks synchronously during the deduplication check, then restore real thread spawn below.
    monkeypatch.setattr(monitor.SessionMonitor, "_ensure_worker_locked", lambda _self: None)
    assert _get(routes.catalog_handler, folder=".claude", sync=1, now=syn.NOW)[0] == 200

    with TestClient(server.app) as client:
        # Two sibling views watch the same home with distinct lease_ids.
        assert (
            client.post(
                "/api/plugin/agents/watch",
                json={"scope": "home", "folder": ".claude", "lease_id": "tab-a"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/plugin/agents/watch",
                json={"scope": "home", "folder": ".claude", "lease_id": "tab-b"},
            ).status_code
            == 200
        )
        # Releasing tab-a keeps tab-b's watch active!
        assert (
            client.post(
                "/api/plugin/agents/watch",
                json={
                    "action": "unwatch",
                    "scope": "home",
                    "folder": ".claude",
                    "lease_id": "tab-a",
                },
            ).json()["active_watches"]
            == 1
        )

        mon = monitor.monitor()
        mon.run_once()
        published.clear()

        transcript = homes.claude.path / "projects" / "-work-alpha" / f"{syn.S1}.jsonl"
        with transcript.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "type": "assistant",
                        "sessionId": syn.S1,
                        "timestamp": syn.iso(syn.NOW + 2),
                        "message": {
                            "id": "msg_dedup_1",
                            "model": "claude-test-1",
                            "usage": {"input_tokens": 10, "output_tokens": 5},
                        },
                    }
                )
                + "\n"
            )

        assert mon.run_once() == 1
        assert len(published) == 1
        assert published[0]["facts_delta"] == 1
        # Wait for the background catalog refresh triggered by file growth to settle.
        # If it finished after Tick 1's snapshot, one catalog_changed-only push (facts_delta == 0)
        # is allowed; a subsequent quiet tick must emit ZERO duplicate pushes!
        catalog.catalog_for(homes.claude).complete(5.0)
        if mon.run_once() == 1:
            assert published[-1]["facts_delta"] == 0
            assert published[-1]["catalog_changed"] is True
        count_after_settle = len(published)
        assert mon.run_once() == 0
        assert len(published) == count_after_settle

        # stop() followed immediately by watch() spawns a fresh worker epoch cleanly (Review A4).
        monkeypatch.setattr(monitor.SessionMonitor, "_ensure_worker_locked", orig_ensure_worker)
        mon.stop()
        assert mon.active_count() == 0
        res = client.post(
            "/api/plugin/agents/watch",
            json={"scope": "home", "folder": ".claude", "lease_id": "tab-c"},
        )
        assert res.status_code == 200 and res.json()["active_watches"] == 1
        assert mon._thread is not None and mon._thread.is_alive()  # pyright: ignore[reportPrivateUsage]


def test_codex_discover_since_orders_newest_first_under_limit_and_ignores_nan_rate_limit(
    tmp_path: Path,
) -> None:
    """Reviews A7, A14, A16: newest threads kept under limit, interrupted beats error_json, NaN ignored."""

    homes = syn.build(tmp_path)
    with closing(sqlite3.connect(homes.codex.path / "state_5.sqlite")) as conn:
        for i in range(5):
            ts_ms = int((syn.NOW + 100 + i * 10) * 1000)
            conn.execute(
                "INSERT INTO threads (id, rollout_path, created_at, updated_at, cwd, title, "
                "git_branch, model, thread_source, updated_at_ms) "
                "VALUES (?, '', ?, ?, '/work/lim', ?, 'main', 'gpt-5', 'cli', ?)",
                (f"newest-{i}", int(syn.NOW), int(syn.NOW + 100 + i * 10), f"T{i}", ts_ms),
            )
        conn.commit()
    top2 = codex.discover(homes.codex, limit=2, since=syn.NOW + 50)
    assert [s.session_id for s in top2] == ["newest-4", "newest-3"]

    # Interrupted turn with non-empty error_json stays "interrupted" (Review A14).
    with closing(sqlite3.connect(homes.codex.path / "thread_history_1.sqlite")) as conn:
        conn.execute(
            "UPDATE thread_turns SET status = 'interrupted', error_json = '{\"reason\":\"aborted\"}' "
            "WHERE thread_id IN (?, ?)",
            (syn.T4, syn.H4),
        )
        conn.commit()
    t4 = next(s for s in codex.discover(homes.codex) if s.session_id == syn.T4)
    summary, _ = codex.summarize(homes.codex, t4)
    assert summary.status == "interrupted"

    # Non-finite used_percent in rate_limits is rejected cleanly (Review A16).
    delta = codex.extract_usage_line(
        b'{"type":"event_msg","timestamp":1800000000,"payload":'
        b'{"type":"token_count","rate_limits":{"primary":{"used_percent":NaN,"resets_at":1800003600}}}}'
    )
    assert delta is not None and len(delta.rate_limits) == 1
    assert delta.rate_limits[0].used_pct is None


def test_etag_invalidates_across_catalog_reset_and_claude_control_keeps_interrupted(
    served_all: tuple[syn.SyntheticHomes, syn.SyntheticGeminiHomes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reviews A6, A14: ETag changes across catalog.reset(); stop_hook_summary preserves interrupted."""

    homes, _ = served_all
    monkeypatch.setattr(catalog, "REFRESH_MIN_INTERVAL_SECONDS", 60.0)
    s1, h1, _ = _get(routes.catalog_handler, folder=".claude", sync=1, now=syn.NOW)
    assert s1 == 200
    etag1 = h1["etag"]

    catalog.reset()
    s2, h2, _ = _get(
        routes.catalog_handler,
        req_headers=[(b"if-none-match", etag1.encode("ascii"))],
        folder=".claude",
        sync=1,
        now=syn.NOW,
    )
    assert s2 == 200
    assert h2["etag"] != etag1

    # Claude trailing control record (stop_hook_summary) after turn_aborted keeps status="interrupted".
    proj = homes.claude.path / "projects" / "-work-alpha"
    aborted = proj / "55555555-5555-4555-8555-555555555555.jsonl"
    aborted.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "55555555-5555-4555-8555-555555555555",
                        "timestamp": syn.iso(syn.T0 + 10),
                        "message": {"content": "hi"},
                    }
                ),
                json.dumps(
                    {
                        "type": "system",
                        "subtype": "turn_aborted",
                        "sessionId": "55555555-5555-4555-8555-555555555555",
                        "timestamp": syn.iso(syn.T0 + 12),
                    }
                ),
                json.dumps(
                    {
                        "type": "system",
                        "subtype": "stop_hook_summary",
                        "sessionId": "55555555-5555-4555-8555-555555555555",
                        "timestamp": syn.iso(syn.T0 + 13),
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    disc = next(
        s
        for s in claude.discover(homes.claude)
        if s.session_id == "55555555-5555-4555-8555-555555555555"
    )
    summarized, _ = claude.summarize(homes.claude, disc)
    assert summarized.status == "interrupted"
