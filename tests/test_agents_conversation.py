"""Unit and security tests for the live Conversation route and projection pipeline."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request
from starlette.responses import Response

from metabrowser import server
from metabrowser.builtin_plugins.agents import conversation, homes, routes
from metabrowser.builtin_plugins.agents.conversation_attachments import attachment_descriptors
from metabrowser.builtin_plugins.agents.model import Home, SessionSummary
from tests import agents_synthetic_home as synthetic


def _serve(tmp_path: Path, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700, exist_ok=True)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]


def _request(query: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/plugin/agents/conversation",
            "query_string": query.encode(),
            "headers": [],
        }
    )


def _call_conversation(query: str) -> tuple[int, dict[str, Any]]:
    response: Response = routes.conversation_handler(_request(query))
    raw = bytes(response.body)
    return response.status_code, json.loads(raw.decode())


def test_conversation_all_four_providers_and_direct_file_opening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    synthetic.build(root)
    synthetic.build_gemini(root)
    _serve(tmp_path, root, monkeypatch)

    # Opening directly by path works immediately even BEFORE any background catalog pass
    # completes (`direct_file=True`), without returning 503 catalog_incomplete.
    claude_path = f".claude/projects/-work-alpha/{synthetic.S1}.jsonl"
    status, claude_direct = _call_conversation(f"path={claude_path}")
    assert status == 200
    assert claude_direct["session"]["agent"] == "claude"
    assert claude_direct["session"]["session_id"] == synthetic.S1
    assert claude_direct["source"]["kind"] == "rollout"
    assert claude_direct["source"]["watch_path"] == claude_path
    assert any(row["kind"] == "prompt" for row in claude_direct["rows"])
    assert any(row["kind"] == "tool-call" for row in claude_direct["rows"])
    assert any(row["kind"] == "tool-result" for row in claude_direct["rows"])

    # With catalog synced, nested child agent-aaa appears in family children.
    status, claude = _call_conversation(f"sync=1&path={claude_path}")
    assert status == 200
    child_ids = {c["session_id"] for c in claude["family"]["children"]} | {
        c["session_id"] for row in claude["rows"] for c in row["children"]
    }
    assert synthetic.AGENT_A in child_ids

    # Codex compressed rollout falls back cleanly to hardened SQLite indexed history.
    codex_zst = f".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-{synthetic.T1}.jsonl.zst"
    status, codex_indexed = _call_conversation(f"sync=1&path={codex_zst}")
    assert status == 200
    assert codex_indexed["session"]["agent"] == "codex"
    assert codex_indexed["source"]["kind"] == "indexed"
    assert codex_indexed["source"]["watch_path"] is None
    assert len(codex_indexed["rows"]) >= 3
    assert any(row["kind"] == "prompt" for row in codex_indexed["rows"])

    # Codex plain rollout (T8) opens directly as a rollout file with watch_path.
    codex_plain = f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{synthetic.T8}.jsonl"
    status, codex_rollout = _call_conversation(f"path={codex_plain}")
    assert status == 200
    assert codex_rollout["session"]["agent"] == "codex"
    assert codex_rollout["source"]["kind"] == "rollout"
    assert codex_rollout["source"]["watch_path"] == codex_plain
    assert len(codex_rollout["rows"]) > 0

    # Antigravity transcript_full.jsonl opens directly AND resolves child AG2 on cold catalog.
    ag_path = (
        f".gemini/antigravity/brain/{synthetic.AG1}/.system_generated/logs/transcript_full.jsonl"
    )
    status, ag_direct = _call_conversation(f"path={ag_path}")
    assert status == 200
    assert ag_direct["session"]["agent"] == "antigravity"
    assert ag_direct["session"]["session_id"] == synthetic.AG1
    assert ag_direct["source"]["kind"] == "rollout"
    assert ag_direct["source"]["watch_path"] == ag_path
    assert any(row["kind"] == "prompt" for row in ag_direct["rows"])
    assert any(row["kind"] == "tool-call" for row in ag_direct["rows"])
    assert any(
        c["session_id"] == synthetic.AG2 and c["unavailable_reason"] is None
        for c in ag_direct["family"]["children"]
    )
    status, ag = _call_conversation(f"sync=1&path={ag_path}")
    assert status == 200
    assert any(c["session_id"] == synthetic.AG2 for c in ag["family"]["children"])

    # Gemini CLI single-document session-*.json opens via ordinal document paging.
    g_path = f".gemini/tmp/proj-zeta/chats/{synthetic.G1}.json"
    status, gem = _call_conversation(f"path={g_path}")
    assert status == 200
    assert gem["session"]["agent"] == "gemini"
    assert gem["session"]["session_id"] == synthetic.G1
    assert gem["source"]["kind"] == "document"
    assert gem["source"]["watch_path"] == g_path
    assert any(row["kind"] == "prompt" for row in gem["rows"])
    assert any(row["kind"] == "text" and row["role"] == "assistant" for row in gem["rows"])


def test_single_rtt_opening_prompt_lookback_and_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    project = root / ".claude" / "projects" / "-work-long"
    project.mkdir(parents=True)
    (root / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    sid = "44444444-4444-4444-8444-444444444444"
    transcript = project / f"{sid}.jsonl"

    # Write an opening prompt followed by 150 tool-only records (~40 KB) so a naive tail
    # page of limit=40 would miss the prompt, while server single-RTT lookback reaches it
    # in one HTTP request.
    lines: list[str] = [
        json.dumps(
            {
                "type": "user",
                "sessionId": sid,
                "timestamp": "2027-01-14T10:00:00Z",
                "uuid": "u-open",
                "message": {"role": "user", "content": "Opening task prompt"},
            }
        )
    ]
    for i in range(150):
        lines.append(
            json.dumps(
                {
                    "type": "assistant",
                    "sessionId": sid,
                    "timestamp": f"2027-01-14T10:01:{i % 60:02d}Z",
                    "uuid": f"a-{i}",
                    "message": {
                        "id": f"msg-{i}",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "tool_use",
                                "id": f"tool-{i}",
                                "name": "Read",
                                "input": {"file_path": f"src/file_{i}.py"},
                            }
                        ],
                    },
                }
            )
        )
    transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _serve(tmp_path, root, monkeypatch)

    rel = f".claude/projects/-work-long/{sid}.jsonl"
    status, payload = _call_conversation(f"path={rel}&limit=20")
    assert status == 200
    assert payload["lookback_pages"] >= 1
    assert any(
        row["kind"] == "prompt" and "Opening task prompt" in (row["text"] or "")
        for row in payload["rows"]
    )
    # Rows stay strictly ordered chronologically even after prepending lookback pages.
    offsets = [row["locator"]["offset"] for row in payload["rows"]]
    assert offsets == sorted(offsets)


def test_rollout_cursor_append_before_and_reset_on_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    project = root / ".claude" / "projects" / "-work-live"
    project.mkdir(parents=True)
    (root / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    sid = "55555555-5555-4555-8555-555555555555"
    transcript = project / f"{sid}.jsonl"

    def _rec(idx: int, role: str, text: str) -> str:
        return json.dumps(
            {
                "type": "user" if role == "user" else "assistant",
                "sessionId": sid,
                "timestamp": f"2027-01-14T10:00:{idx:02d}Z",
                "uuid": f"rec-{idx}",
                "message": {"role": role, "content": text},
            }
        )

    transcript.write_text(
        "\n".join(
            [_rec(1, "user", "First"), _rec(2, "assistant", "Second"), _rec(3, "user", "Third")]
        )
        + "\n",
        encoding="utf-8",
    )
    _serve(tmp_path, root, monkeypatch)
    rel = f".claude/projects/-work-live/{sid}.jsonl"

    status, p1 = _call_conversation(f"path={rel}&limit=2")
    assert status == 200
    assert p1["before"] is not None
    assert p1["after"] is not None
    assert [r["text"] for r in p1["rows"]] == ["Second", "Third"]

    # Page backward using `before`.
    status, earlier = _call_conversation(f"path={rel}&limit=2&before={p1['before']}")
    assert status == 200
    assert [r["text"] for r in earlier["rows"]] == ["First"]
    assert earlier["before"] is None

    # Live append produces incremental rows via `after` with reset=False.
    with transcript.open("a", encoding="utf-8") as fh:
        fh.write(_rec(4, "assistant", "Fourth live") + "\n")
    status, appended = _call_conversation(f"path={rel}&limit=10&after={p1['after']}")
    assert status == 200
    assert appended["reset"] is False
    assert [r["text"] for r in appended["rows"]] == ["Fourth live"]

    # File replacement (inode/content change) signals reset=True and restarts cleanly.
    replacement = project / f"{sid}.jsonl.tmp"
    replacement.write_text(_rec(9, "user", "Fresh replacement") + "\n", encoding="utf-8")
    replacement.replace(transcript)
    status, reset_page = _call_conversation(f"path={rel}&limit=10&after={appended['after']}")
    assert status == 200
    assert reset_page["reset"] is True
    assert [r["text"] for r in reset_page["rows"]] == ["Fresh replacement"]


def test_gemini_document_before_and_after_paging_and_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    chats = root / ".gemini" / "tmp" / "proj" / "chats"
    chats.mkdir(parents=True)
    (root / ".gemini" / "settings.json").write_text("{}", encoding="utf-8")
    chat = chats / "session-2027-01-14T10-00-gempage.json"

    def _write_chat(count: int, prefix: str = "msg") -> None:
        messages = [
            {
                "id": f"{prefix}-{i}",
                "timestamp": f"2027-01-14T10:00:{i:02d}Z",
                "type": "user" if i % 2 == 0 else "gemini",
                "content": f"{prefix} body {i}",
            }
            for i in range(count)
        ]
        chat.write_text(
            json.dumps(
                {
                    "sessionId": "session-2027-01-14T10-00-gempage",
                    "startTime": "2027-01-14T10:00:00Z",
                    "lastUpdated": "2027-01-14T10:01:00Z",
                    "messages": messages,
                }
            ),
            encoding="utf-8",
        )

    _write_chat(5)
    _serve(tmp_path, root, monkeypatch)
    rel = ".gemini/tmp/proj/chats/session-2027-01-14T10-00-gempage.json"

    status, p1 = _call_conversation(f"path={rel}&limit=2")
    assert status == 200
    assert p1["source"]["kind"] == "document"
    assert [r["locator"]["ordinal"] for r in p1["rows"]] == [4, 5]
    assert p1["before"] is not None

    status, p_before = _call_conversation(f"path={rel}&limit=2&before={p1['before']}")
    assert status == 200
    assert [r["locator"]["ordinal"] for r in p_before["rows"]] == [2, 3]

    # Appending message #6 to JSON chat streams cleanly via `after`.
    _write_chat(6)
    status, p_after = _call_conversation(f"path={rel}&limit=5&after={p1['after']}")
    assert status == 200
    assert p_after["reset"] is False
    assert [r["locator"]["ordinal"] for r in p_after["rows"]] == [6]

    # Rewriting earlier messages triggers anchor mismatch -> reset=True.
    _write_chat(2, prefix="rewritten")
    status, p_reset = _call_conversation(f"path={rel}&limit=5&after={p_after['after']}")
    assert status == 200
    assert p_reset["reset"] is True
    assert len(p_reset["rows"]) == 2


def test_conversation_refusals_cursor_validation_and_symlink_containment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    synthetic.build(root)
    synthetic.build_gemini(root)
    outside = tmp_path / "outside.jsonl"
    outside.write_text(
        '{"type":"user","message":{"role":"user","content":"secret"}}\n', encoding="utf-8"
    )
    link = (
        root / ".claude" / "projects" / "-work-alpha" / "66666666-6666-4666-8666-666666666666.jsonl"
    )
    link.symlink_to(outside)
    _serve(tmp_path, root, monkeypatch)

    claude_path = f".claude/projects/-work-alpha/{synthetic.S1}.jsonl"

    # Both `before` and `after` supplied -> 400.
    status, err = _call_conversation(f"path={claude_path}&before=abc&after=def")
    assert status == 400
    assert err["code"] == "bad_param"

    # Corrupted cursor -> 400.
    status, err = _call_conversation(f"path={claude_path}&after=not-valid-base64!!!")
    assert status == 400
    assert err["code"] == "bad_param"

    # Cross-session cursor replay -> 400 (scope mismatch).
    status, s1_page = _call_conversation(f"path={claude_path}")
    assert status == 200
    s2_path = f".claude/projects/-work-alpha/{synthetic.S2}.jsonl"
    status, err = _call_conversation(f"path={s2_path}&after={s1_page['after']}")
    assert status == 400
    assert err["code"] == "bad_param"

    # Symlink escaping the served root is refused (never reads outside.jsonl).
    status, err = _call_conversation(
        "path=.claude/projects/-work-alpha/66666666-6666-4666-8666-666666666666.jsonl"
    )
    assert status in (400, 404)
    assert "secret" not in json.dumps(err)

    # Path traversal is refused.
    status, err = _call_conversation("path=../outside.jsonl")
    assert status in (400, 404)


def test_attachment_descriptors_strip_urls_paths_and_base64() -> None:
    claude_blocks = [
        {
            "type": "image",
            "filename": "screenshot.png",
            "source": {"type": "base64", "data": "iVBORw0KGgoAAAANSUhEUg=="},
        },
        {
            "type": "document",
            "title": "../../etc/passwd",
            "source": {"type": "url", "url": "https://evil.example/a.pdf"},
        },
        {
            "type": "document",
            "name": "report.pdf",
        },
    ]
    res = attachment_descriptors(claude_blocks, provider="claude")
    assert res == [
        {"kind": "image", "name": "screenshot.png"},
        {"kind": "document"},
        {"kind": "document", "name": "report.pdf"},
    ]
    serialized = json.dumps(res)
    assert "iVBOR" not in serialized
    assert "evil.example" not in serialized
    assert "passwd" not in serialized

    gemini_blocks = [
        {"inlineData": {"mimeType": "image/png", "data": "AAAA"}, "name": "diagram.png"},
        {
            "fileData": {"mimeType": "application/pdf", "fileUri": "file:///secret/doc.pdf"},
            "title": "notes.pdf",
        },
    ]
    gem_res = attachment_descriptors(gemini_blocks, provider="gemini")
    assert gem_res == [
        {"kind": "image", "name": "diagram.png"},
        {"kind": "document", "name": "notes.pdf"},
    ]
    assert "AAAA" not in json.dumps(gem_res)
    assert "secret" not in json.dumps(gem_res)


def test_decode_json_object_rejects_non_finite_and_invalid_json() -> None:
    assert conversation.decode_json_object('{"a": 1, "b": "ok"}') == {"a": 1, "b": "ok"}
    assert conversation.decode_json_object('{"x": NaN}') is None
    assert conversation.decode_json_object('{"x": Infinity}') is None
    assert conversation.decode_json_object('{"x": -Infinity}') is None
    assert conversation.decode_json_object("[1, 2, 3]") is None
    assert conversation.decode_json_object(b"\xff\xfe") is None


def test_codex_indexed_page_handles_missing_db_gracefully(tmp_path: Path) -> None:
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    home = Home(agent="codex", path=codex_dir)
    session = SessionSummary(
        agent="codex",
        session_id=synthetic.T1,
        source_paths=(),
        title="Missing db",
    )
    scope = conversation.cursor_scope(home, session, None)
    page = conversation.read_page(home, session, (), scope, None, 40, lambda p: str(p))
    assert page.kind == "unavailable"
    assert page.records == ()
    assert page.notices


def test_codex_indexed_page_ignores_malformed_item_json_and_non_finite(tmp_path: Path) -> None:
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    db = codex_dir / "thread_history_1.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE thread_items ("
            "thread_id TEXT, turn_id TEXT, rollout_ordinal INTEGER, "
            "created_at_ms INTEGER, item_type TEXT, item_json TEXT, "
            "PRIMARY KEY (thread_id, rollout_ordinal))"
        )
        conn.execute(
            "INSERT INTO thread_items VALUES (?, ?, ?, ?, ?, ?)",
            (
                synthetic.T1,
                "turn-1",
                1,
                1_800_000_000_000,
                "userMessage",
                json.dumps({"type": "userMessage", "content": [{"type": "text", "text": "Hello"}]}),
            ),
        )
        conn.execute(
            "INSERT INTO thread_items VALUES (?, ?, ?, ?, ?, ?)",
            (synthetic.T1, "turn-1", 2, 1_800_000_001_000, "agentMessage", '{"score": NaN}'),
        )
        conn.commit()
    home = Home(agent="codex", path=codex_dir)
    session = SessionSummary(
        agent="codex",
        session_id=synthetic.T1,
        source_paths=(),
        title="Indexed test",
    )
    scope = conversation.cursor_scope(home, session, None)
    page = conversation.read_page(home, session, (), scope, None, 40, lambda p: str(p))
    assert page.kind == "indexed"
    rows = conversation.project_rows(page, session, lambda _id, _spawn: None)
    assert len(rows) == 2
    assert rows[0]["kind"] == "prompt"
    assert rows[0]["text"] == "Hello"
    # Second row contained non-finite NaN JSON and is projected safely without crashing or emitting NaN.
    assert json.dumps(rows, allow_nan=False)


def test_codex_indexed_page_refuses_table_without_unique_ordinal_index(tmp_path: Path) -> None:
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    db = codex_dir / "thread_history_1.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE thread_items ("
            "thread_id TEXT, turn_id TEXT, rollout_ordinal INTEGER, "
            "created_at_ms INTEGER, item_type TEXT, item_json TEXT)"
        )
        conn.execute(
            "INSERT INTO thread_items VALUES (?, ?, ?, ?, ?, ?)",
            (synthetic.T1, "turn-1", 1, 1_800_000_000_000, "userMessage", '{"text": "hi"}'),
        )
        conn.commit()
    home = Home(agent="codex", path=codex_dir)
    session = SessionSummary(
        agent="codex",
        session_id=synthetic.T1,
        source_paths=(),
        title="Unindexed test",
    )
    scope = conversation.cursor_scope(home, session, None)
    page = conversation.read_page(home, session, (), scope, None, 40, lambda p: str(p))
    assert page.kind == "unavailable"


def test_direct_file_summary_recognizes_homes_without_catalog_scan(tmp_path: Path) -> None:
    root = tmp_path / "root"
    synthetic.build(root)
    synthetic.build_gemini(root)
    detected = homes.homes_in(root)
    by_agent = {h.agent: h for h in detected}
    assert set(by_agent) == {"claude", "codex", "antigravity", "gemini"}

    # Verify each provider's direct_file_summary resolves its transcript quickly.
    from metabrowser.builtin_plugins.agents import providers

    claude_file = root / ".claude" / "projects" / "-work-alpha" / f"{synthetic.S1}.jsonl"
    assert providers.PROVIDERS["claude"].direct_file_summary is not None
    assert (
        providers.PROVIDERS["claude"].direct_file_summary(by_agent["claude"], claude_file)
        is not None
    )

    ag_file = (
        root
        / ".gemini"
        / "antigravity"
        / "brain"
        / synthetic.AG1
        / ".system_generated"
        / "logs"
        / "transcript_full.jsonl"
    )
    assert providers.PROVIDERS["antigravity"].direct_file_summary is not None
    ag_summary = providers.PROVIDERS["antigravity"].direct_file_summary(
        by_agent["antigravity"], ag_file
    )
    assert ag_summary is not None
    assert ag_summary.session_id == synthetic.AG1
    assert synthetic.AG2 in ag_summary.child_ids

    gem_file = root / ".gemini" / "tmp" / "proj-zeta" / "chats" / f"{synthetic.G1}.json"
    assert providers.PROVIDERS["gemini"].direct_file_summary is not None
    gem_summary = providers.PROVIDERS["gemini"].direct_file_summary(by_agent["gemini"], gem_file)
    assert gem_summary is not None
    assert gem_summary.session_id == synthetic.G1
    assert os.path.samefile(gem_summary.source_paths[0], gem_file)


def test_retryable_503_catalog_incomplete_is_not_degraded_to_plugin_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through build_plugin_routes, retryable 503 catalog_incomplete preserves its JSON payload."""

    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.agents import catalog
    from metabrowser.plugin_loader.discovery import discover_plugins
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    root = tmp_path / "root"
    synthetic.build(root)
    _serve(tmp_path, root, monkeypatch)

    # Simulate an uncompleted catalog pass on the real Starlette plugin route wrapper.
    home = next(h for h in homes.homes_in(root) if h.agent == "claude")
    home_cat = catalog.catalog_for(home)
    monkeypatch.setattr(home_cat, "refresh", lambda *_a, **_kw: None)

    registry = discover_plugins()
    app = Starlette(routes=build_plugin_routes(registry.plugins))
    with TestClient(app) as client:
        claude_path = f".claude/projects/-work-alpha/{synthetic.S1}.jsonl"
        resp = client.get(f"/api/plugin/agents/session?path={claude_path}")
        assert resp.status_code == 503
        assert resp.headers.get("retry-after") == "1"
        body = resp.json()
        assert body["code"] == "catalog_incomplete"
        assert "progress" in body
        assert body.get("type") != "plugin_error"


def test_lone_utf16_surrogates_and_gemini_nan_never_crash_conversation_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review A1: lone UTF-16 surrogates and Gemini NaN floats degrade to safe rows, never HTTP 500."""

    assert conversation.decode_json_object(b'{"a": "\\ud800"}') is None
    assert conversation.decode_json_object('{"\\ud800": "x"}') is None
    assert conversation.decode_json_object({"bad": "\ud800"}) is None

    # Gemini CLI chat with a lone surrogate + NaN float under single-RTT opening lookback.
    root = tmp_path / "root"
    chats = root / ".gemini" / "tmp" / "proj" / "chats"
    chats.mkdir(parents=True)
    (root / ".gemini" / "settings.json").write_text("{}", encoding="utf-8")
    chat = chats / "session-2027-01-14T10-00-badval.json"
    raw_chat = (
        '{"sessionId":"session-2027-01-14T10-00-badval","messages":['
        '{"id":"m0","timestamp":"2027-01-14T10:00:00Z","type":"user","content":"Valid prompt"},'
        '{"id":"m1","timestamp":"2027-01-14T10:00:01Z","type":"gemini","content":"\\ud800"},'
        '{"id":"m2","timestamp":"2027-01-14T10:00:02Z","type":"info","score":NaN}'
        "]}"
    )
    chat.write_text(raw_chat, encoding="utf-8")
    _serve(tmp_path, root, monkeypatch)

    rel = ".gemini/tmp/proj/chats/session-2027-01-14T10-00-badval.json"
    status, payload = _call_conversation(f"path={rel}&limit=1")
    assert status == 200
    assert any(row["kind"] == "prompt" and row["text"] == "Valid prompt" for row in payload["rows"])
    assert any(row["kind"] == "unknown" for row in payload["rows"])


def test_transient_read_error_returns_retryable_503_source_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review A2: mid-read races return retryable HTTP 503 with Retry-After, preserving live cursors."""

    root = tmp_path / "root"
    synthetic.build(root)
    _serve(tmp_path, root, monkeypatch)
    claude_path = f".claude/projects/-work-alpha/{synthetic.S1}.jsonl"

    def _boom(*_args: object, **_kwargs: object) -> conversation.Page:
        raise conversation.TransientReadError("changing")

    monkeypatch.setattr(conversation, "read_page", _boom)
    resp = routes.conversation_handler(_request(f"path={claude_path}"))
    assert resp.status_code == 503
    assert resp.headers.get("retry-after") == "1"
    body = json.loads(bytes(resp.body).decode())
    assert body["code"] == "source_busy"


def test_codex_indexed_page_filters_non_integer_and_negative_ordinals(tmp_path: Path) -> None:
    """Review A9: non-STRICT SQLite rows with string or negative ordinals never mint bad cursors."""

    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    db = codex_dir / "thread_history_1.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE thread_items ("
            "thread_id TEXT, turn_id TEXT, rollout_ordinal INTEGER, "
            "created_at_ms INTEGER, item_type TEXT, item_json TEXT, "
            "PRIMARY KEY (thread_id, rollout_ordinal))"
        )
        conn.execute(
            "INSERT INTO thread_items VALUES (?, ?, ?, ?, ?, ?)",
            (synthetic.T1, "t", -5, 1_800_000_000_000, "userMessage", '{"text":"neg"}'),
        )
        conn.execute(
            "INSERT INTO thread_items VALUES (?, ?, ?, ?, ?, ?)",
            (synthetic.T1, "t", "bad-ord", 1_800_000_000_000, "userMessage", '{"text":"str"}'),
        )
        conn.execute(
            "INSERT INTO thread_items VALUES (?, ?, ?, ?, ?, ?)",
            (
                synthetic.T1,
                "t",
                3,
                1_800_000_000_000,
                "userMessage",
                json.dumps({"type": "userMessage", "content": [{"type": "text", "text": "Good"}]}),
            ),
        )
        conn.commit()
    home = Home(agent="codex", path=codex_dir)
    session = SessionSummary(agent="codex", session_id=synthetic.T1, source_paths=(), title="Ord")
    scope = conversation.cursor_scope(home, session, None)
    page = conversation.read_page(home, session, (), scope, None, 40, lambda p: str(p))
    assert page.kind == "indexed"
    assert [r.position for r in page.records] == [3]
    assert page.after is not None
    decoded = conversation.Cursor.decode(page.after, scope, "after")
    assert decoded.offset == 3


def test_antigravity_child_id_supports_snake_case_and_rejects_dot_segments() -> None:
    """Review A4 & A11: supports conversation_id in JSON strings and rejects '.'/'..'."""

    from metabrowser.builtin_plugins.agents import antigravity

    assert not antigravity.is_safe_id(".")
    assert not antigravity.is_safe_id("..")
    assert antigravity.is_safe_id(synthetic.AG2)
    assert (
        conversation._antigravity_child_id('{"conversation_id": "sub-123"}')  # pyright: ignore[reportPrivateUsage]
        == "sub-123"
    )
    assert (
        conversation._antigravity_child_id('{"conversationId": ".."}')  # pyright: ignore[reportPrivateUsage]
        is None
    )
