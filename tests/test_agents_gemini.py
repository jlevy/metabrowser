"""Tests for the PROVIDERS registry, Antigravity, and Gemini CLI providers."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode

import pytest
from starlette.requests import Request

from metabrowser import server
from metabrowser.builtin_plugins.agents import (
    adapters,
    antigravity,
    catalog,
    gemini,
    homes,
    providers,
    readers,
    routes,
)
from metabrowser.builtin_plugins.agents.model import DriftCollector, Home
from metabrowser.logutil.parsing import detect_adapter
from tests import agents_synthetic_home as syn


@pytest.fixture
def served_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[syn.SyntheticGeminiHomes]:
    cache = tmp_path / "cache-home"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))
    root = tmp_path / "served"
    root.mkdir()
    built = syn.build_gemini(root)
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(catalog, "PROBE", lambda _pid, _start: False)
    monkeypatch.setattr(catalog, "REFRESH_MIN_INTERVAL_SECONDS", 0.0)
    yield built
    catalog.reset()


def _call(handler: object, **params: object) -> tuple[int, dict[str, object]]:
    query = urlencode({k: str(v) for k, v in params.items() if v is not None})
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "query_string": query.encode(),
            "headers": [],
        }
    )
    response = handler(request)  # type: ignore[operator]
    return response.status_code, json.loads(bytes(response.body))


def _ok(handler: object, **params: object) -> dict[str, object]:
    status, body = _call(handler, sync=1, now=syn.NOW, **params)
    assert status == 200, (status, body)
    return body


# -- homes --------------------------------------------------------------------------------


def test_homes_detects_antigravity_and_gemini_at_every_root_level(tmp_path: Path) -> None:
    built = syn.build_gemini(tmp_path)
    # Serving ~ finds both `.gemini/antigravity` and `.gemini` without duplicates.
    from_root = homes.homes_in(tmp_path)
    assert [(h.agent, h.path) for h in from_root] == [
        ("antigravity", built.antigravity.path),
        ("gemini", built.gemini.path),
    ]
    # Serving ~/.gemini finds Gemini CLI directly and nested antigravity/.
    from_gemini = homes.homes_in(built.gemini.path)
    assert [(h.agent, h.path) for h in from_gemini] == [
        ("gemini", built.gemini.path),
        ("antigravity", built.antigravity.path),
    ]
    # Serving ~/.gemini/antigravity finds only Antigravity.
    assert homes.homes_in(built.antigravity.path) == (built.antigravity,)

    # home_of assigns Antigravity transcripts to Antigravity (not parent .gemini).
    ag_log = (
        built.antigravity.path
        / "brain"
        / syn.AG1
        / ".system_generated"
        / "logs"
        / "transcript_full.jsonl"
    )
    assert homes.home_of(ag_log, tmp_path) == built.antigravity
    gem_chat = built.gemini.path / "tmp" / "proj-zeta" / "chats" / f"{syn.G1}.json"
    assert homes.home_of(gem_chat, tmp_path) == built.gemini


def test_project_dot_gemini_and_symlinked_homes_are_ignored(tmp_path: Path) -> None:
    project = tmp_path / "repo"
    (project / ".gemini").mkdir(parents=True)
    (project / ".gemini" / "settings.json").write_text("{}", encoding="utf-8")
    (project / ".gemini" / "GEMINI.md").write_text("# rules\n", encoding="utf-8")
    assert homes.homes_in(project) == ()
    assert not homes.holds_homes(project)

    # A bare `projects.json` alone must NOT hijack a folder as a Gemini CLI home,
    # and a Claude Code home that also has `tmp/` must not double-register as Gemini CLI.
    bare_projects = tmp_path / "plain-projects"
    bare_projects.mkdir()
    (bare_projects / "projects.json").write_text('{"projects":{}}', encoding="utf-8")
    assert not homes.is_gemini_home(bare_projects)
    assert not homes.holds_homes(bare_projects)

    claude_with_tmp = tmp_path / "claude-with-tmp"
    (claude_with_tmp / "projects").mkdir(parents=True)
    (claude_with_tmp / "tmp").mkdir()
    (claude_with_tmp / "settings.json").write_text("{}", encoding="utf-8")
    assert [h.agent for h in homes.homes_in(claude_with_tmp)] == ["claude"]

    real = syn.build_gemini(tmp_path / "real")
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / ".gemini").symlink_to(real.gemini.path)
    assert homes.homes_in(linked) == ()


# -- Antigravity provider -----------------------------------------------------------------


def test_antigravity_discover_summarize_stream_and_brain_fallback(tmp_path: Path) -> None:
    built = syn.build_gemini(tmp_path)
    drift = DriftCollector()
    found = {s.session_id: s for s in antigravity.discover(built.antigravity, drift=drift)}
    assert set(found) == {syn.AG1, syn.AG2, syn.AG3}
    assert found[syn.AG1].title == "Auth inspection"
    assert found[syn.AG1].cwd == "/work/delta"
    assert found[syn.AG1].origin == "human"
    assert found[syn.AG1].child_ids == (syn.AG2,)
    assert found[syn.AG1].source_paths[0].endswith("transcript_full.jsonl")
    assert found[syn.AG2].parent_id == syn.AG1
    assert found[syn.AG2].origin == "subagent"
    assert found[syn.AG3].source_paths[0].endswith("transcript.jsonl")
    assert drift.freeze().is_clean

    s1, d1 = antigravity.summarize(built.antigravity, found[syn.AG1])
    assert s1.status == "finished"
    assert s1.turns == 1
    assert s1.records == 7
    assert s1.models == ("gemini-test-pro",)
    assert d1.unknown_types == {"FUTURE_STEP_TYPE/DONE": 1}

    events = list(antigravity.stream(built.antigravity, syn.AG1))
    assert any(e.kind == "thinking" for e in events)
    assert any(
        e.kind == "tool-call" and e.tool_family == "mcp" and e.tool_name == "mcp:docs.search"
        for e in events
    )
    assert any(e.kind == "tool-call" and e.tool_family == "subagent" for e in events)
    assert any(e.kind == "metering" for e in events)

    s3, _ = antigravity.summarize(built.antigravity, found[syn.AG3])
    assert s3.status == "failed"

    # Removing conversation_summaries.db falls back cleanly to walking brain/.
    (built.antigravity.path / "conversation_summaries.db").unlink()
    fallback = {s.session_id: s for s in antigravity.discover(built.antigravity)}
    assert set(fallback) == {syn.AG1, syn.AG2, syn.AG3}


def test_antigravity_presence_flock_detects_only_live_locked_session(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX flock test")
    built = syn.build_gemini(tmp_path)
    # Stale unlocked lock (AG3) is ignored.
    assert antigravity.live(built.antigravity, syn.NOW) == []

    # Hold a real exclusive flock from a separate child process on AG1.lock.
    lock_path = built.antigravity.path / "presence" / f"{syn.AG1}.lock"
    lock_path.write_bytes(b"")
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import fcntl, sys; f=open(sys.argv[1],'r+b'); "
            "fcntl.flock(f.fileno(), fcntl.LOCK_EX); "
            "print('LOCKED', flush=True); sys.stdin.readline()",
            str(lock_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "LOCKED"
        live_rows = antigravity.live(built.antigravity, syn.NOW)
        assert [(r.agent, r.session_id, r.source, r.cwd, r.name) for r in live_rows] == [
            ("antigravity", syn.AG1, "presence-lock", "/work/delta", "Auth inspection")
        ]
    finally:
        assert holder.stdin is not None
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(timeout=10)

    # Once released, the lock is stale again.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and antigravity.live(built.antigravity, syn.NOW):
        time.sleep(0.02)
    assert antigravity.live(built.antigravity, syn.NOW) == []


def test_antigravity_rejects_traversal_ids_and_oversized_sqlite_titles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = syn.build_gemini(tmp_path)
    monkeypatch.setattr(readers, "SQLITE_VALUE_MAX_BYTES", 2048)
    monkeypatch.setattr(antigravity, "SQLITE_VALUE_MAX_BYTES", 2048)
    with closing(sqlite3.connect(built.antigravity.path / "conversation_summaries.db")) as conn:
        conn.execute(
            "UPDATE conversation_summaries SET title = ? WHERE conversation_id = ?",
            ("x" * 8192, syn.AG1),
        )
        conn.execute(
            "INSERT INTO conversation_summaries (conversation_id, title, last_modified_time, "
            "workspace_uris) VALUES ('../escape', 'bad', '2027-01-14 09:00:00+00:00', '[]')"
        )
        conn.commit()
    drift = DriftCollector()
    found = {s.session_id: s for s in antigravity.discover(built.antigravity, drift=drift)}
    assert drift.freeze().read_errors == {}
    assert found[syn.AG1].title == "Inspect the auth module"  # fell back to preview
    assert found["../escape"].source_paths == ()


# -- Gemini CLI provider ------------------------------------------------------------------


def test_gemini_cli_discover_summarize_stream_and_dangling_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = syn.build_gemini(tmp_path)

    # discover() must be strictly stat-only: never open or parse chat JSON files.
    with monkeypatch.context() as patch:
        patch.setattr(
            gemini,
            "_read_chat_json",
            lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("discover parsed chat JSON")),
        )
        found = {s.session_id: s for s in gemini.discover(built.gemini)}

    assert set(found) == {syn.G1, syn.G2}
    assert found[syn.G1].cwd == "/work/zeta"
    assert found[syn.G1].title is None
    assert found[syn.G1].models == ()

    s1, d1 = gemini.summarize(built.gemini, found[syn.G1])
    assert s1.status == "finished"
    assert s1.title == "Summarize the build scripts"
    assert s1.models == ("gemini-cli-2.5",)
    assert s1.turns == 1
    assert s1.records == 3
    assert d1.is_clean

    s2, _ = gemini.summarize(built.gemini, found[syn.G2])
    assert s2.status == "failed"

    events = list(gemini.stream_file(Path(found[syn.G1].source_paths[0]), syn.G1))
    assert [e.kind for e in events] == [
        "prompt",
        "thinking",
        "text",
        "tool-call",
        "tool-result",
        "metering",
        "context",
    ]

    # A top-level dangling `tmp` symlink (as seen on unmounted volumes) returns [] cleanly.
    other = tmp_path / "dangling-home"
    other.mkdir()
    (other / "projects.json").write_text('{"projects":{}}', encoding="utf-8")
    (other / "tmp").symlink_to(tmp_path / "missing-target")
    assert homes.is_gemini_home(other)
    assert gemini.discover(Home("gemini", other)) == []


# -- Antigravity log adapter --------------------------------------------------------------


def test_antigravity_adapter_detection_and_parsing(tmp_path: Path) -> None:
    built = syn.build_gemini(tmp_path)
    log_path = (
        built.antigravity.path
        / "brain"
        / syn.AG1
        / ".system_generated"
        / "logs"
        / "transcript_full.jsonl"
    )
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert detect_adapter(lines) == "antigravity"
    parser = adapters.AntigravityLogParser()
    parsed = [ev for line in lines for ev in parser.parse_line(line)]
    assert any(ev.kind == "thinking" for ev in parsed)
    assert any(
        ev.kind == "tool_call"
        and "[call:read_file]" in ev.summary
        and "Path=/work/delta/auth.py" in ev.summary
        for ev in parsed
    )
    assert any(
        ev.kind == "tool_call"
        and "[call:invoke_subagent]" in ev.summary
        and "Role=Security Reviewer" in ev.summary
        for ev in parsed
    )
    assert any(ev.kind == "usage" and "in=120" in ev.summary for ev in parsed)
    assert any(ev.kind == "tool_result" for ev in parsed)
    # Boolean token values must not format as True/False in usage summaries.
    bool_events = parser.parse_line(
        json.dumps(
            {
                "step_index": 9,
                "type": "PLANNER_RESPONSE",
                "source": "MODEL",
                "status": "DONE",
                "input_tokens": True,
                "output_tokens": False,
                "content": "ok",
            }
        )
    )
    assert all(ev.kind != "usage" for ev in bool_events)


# -- Unified routes & secret non-leakage --------------------------------------------------


def test_providers_registry_and_routes_never_leak_secrets(
    served_gemini: syn.SyntheticGeminiHomes,
) -> None:
    assert tuple(providers.PROVIDERS) == ("claude", "codex", "antigravity", "gemini")

    cat = _ok(routes.catalog_handler)
    totals = cat["totals"]
    assert isinstance(totals, dict)
    assert totals["sessions"] == 5  # pyright: ignore[reportUnknownMemberType]
    assert totals["by_agent"] == {"antigravity": 3, "gemini": 2}  # pyright: ignore[reportUnknownMemberType]

    # Compact transcript path resolves to the same AG1 session and streams the named file.
    ag1_compact = f".gemini/antigravity/brain/{syn.AG1}/.system_generated/logs/transcript.jsonl"
    detail = _ok(routes.session_handler, path=ag1_compact)
    assert detail["session"]["session_id"] == syn.AG1  # pyright: ignore[reportIndexIssue]
    assert detail["children_total"] == 1
    recs = _ok(routes.records_handler, path=ag1_compact)
    assert len(recs["events"]) == 1  # type: ignore[arg-type]

    # Gemini CLI chat opens by path as well.
    g1_rel = f".gemini/tmp/proj-zeta/chats/{syn.G1}.json"
    g_detail = _ok(routes.session_handler, path=g1_rel)
    assert g_detail["session"]["agent"] == "gemini"  # pyright: ignore[reportIndexIssue]
    g_recs = _ok(routes.records_handler, path=g1_rel)
    assert len(g_recs["events"]) == 7  # type: ignore[arg-type]

    # Verify neither `oauth_creds.json` nor `daemon/hub_*.json` csrfToken leaks anywhere.
    responses = [
        cat,
        _ok(routes.sessions_handler),
        _ok(routes.live_handler),
        detail,
        recs,
        g_detail,
        g_recs,
    ]
    blob = json.dumps(responses)
    assert "ag-secret-csrf-" not in blob
    assert "ya29.gemini-secret-token-" not in blob
    assert str(served_gemini.root) not in blob


def test_hostile_session_id_cannot_bind_oauth_creds_and_projects_json_updates_invalidate_cache(
    served_gemini: syn.SyntheticGeminiHomes,
) -> None:
    # A crafted chat claiming sessionId="oauth_creds" must never allow path=.gemini/oauth_creds.json
    # to resolve or stream via locate_by_path / stream_session.
    hostile = served_gemini.gemini.path / "tmp" / "proj-zeta" / "chats" / "session-hostile.json"
    hostile.write_text(
        json.dumps(
            {
                "sessionId": "oauth_creds",
                "startTime": syn.iso(syn.T0 + 700),
                "lastUpdated": syn.iso(syn.T0 + 705),
                "messages": [{"type": "user", "content": "hi"}],
            }
        ),
        encoding="utf-8",
    )
    assert (
        _call(routes.session_handler, path=".gemini/oauth_creds.json", sync=1, now=syn.NOW)[0]
        == 404
    )
    assert (
        _call(routes.records_handler, path=".gemini/oauth_creds.json", sync=1, now=syn.NOW)[0]
        == 404
    )

    # Updating projects.json without touching session-*.json must invalidate the cached cwd.
    before = _ok(routes.session_handler, agent="gemini", id=syn.G1)
    assert before["session"]["project"] == "/work/zeta"  # pyright: ignore[reportIndexIssue]
    (served_gemini.gemini.path / "projects.json").write_text(
        json.dumps({"projects": {"/work/zeta-renamed": "proj-zeta"}}), encoding="utf-8"
    )
    after = _ok(routes.session_handler, agent="gemini", id=syn.G1)
    assert after["session"]["project"] == "/work/zeta-renamed"  # pyright: ignore[reportIndexIssue]


def test_antigravity_oversized_id_column_single_schema_drift_and_trailing_context_status(
    served_gemini: syn.SyntheticGeminiHomes, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Adding one unexpected column to conversation_summaries must report count == 1 (not N+1),
    # and an oversized conversation_id in one row must not abort discovery of valid rows.
    monkeypatch.setattr(readers, "SQLITE_VALUE_MAX_BYTES", 2048)
    monkeypatch.setattr(antigravity, "SQLITE_VALUE_MAX_BYTES", 2048)
    with closing(
        sqlite3.connect(served_gemini.antigravity.path / "conversation_summaries.db")
    ) as conn:
        conn.execute("ALTER TABLE conversation_summaries ADD COLUMN zz_future TEXT")
        conn.execute(
            "INSERT INTO conversation_summaries (conversation_id, title, last_modified_time, "
            "workspace_uris) VALUES (?, 'huge-id', '2027-01-14 09:30:00+00:00', '[]')",
            ("z" * 4096,),
        )
        conn.commit()
    cat = _ok(routes.catalog_handler, folder=".gemini/antigravity")
    drift = cat["drift"]
    assert isinstance(drift, dict)
    assert drift["unexpected_columns"] == {"summaries.conversation_summaries.zz_future": 1}  # pyright: ignore[reportUnknownMemberType]
    assert drift["read_errors"] == {}  # pyright: ignore[reportUnknownMemberType]
    assert cat["totals"]["sessions"] == 3  # pyright: ignore[reportIndexIssue]

    # Trailing CHECKPOINT / SYSTEM_MESSAGE after an error keeps status == "failed".
    ag3_log = (
        served_gemini.antigravity.path
        / "brain"
        / syn.AG3
        / ".system_generated"
        / "logs"
        / "transcript.jsonl"
    )
    with ag3_log.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "step_index": 2,
                    "type": "CHECKPOINT",
                    "source": "SYSTEM",
                    "status": "DONE",
                    "created_at": syn.iso(syn.T0 + 215),
                    "content": "saved after failure",
                }
            )
            + "\n"
        )
    ag3_detail = _ok(routes.session_handler, agent="antigravity", id=syn.AG3)
    assert ag3_detail["session"]["status"] == "failed"  # pyright: ignore[reportIndexIssue]


def test_mcp_tool_family_single_underscore_is_scoped_to_gemini_family() -> None:
    from metabrowser.builtin_plugins.agents import kinds

    assert kinds.tool_family("claude", "mcp_list_resources") == ("other", "mcp_list_resources")
    assert kinds.tool_family("codex", "mcp_auth") == ("other", "mcp_auth")
    assert kinds.tool_family("antigravity", "mcp_status") == ("other", "mcp_status")
    assert kinds.tool_family("antigravity", "mcp_docs_search") == ("mcp", "mcp:docs.search")
    assert kinds.tool_family("gemini", "mcp_git_status") == ("mcp", "mcp:git.status")


def test_antigravity_subagent_titles_and_parser_scoping(tmp_path: Path) -> None:
    from metabrowser.builtin_plugins.agents import adapters, antigravity
    from metabrowser.builtin_plugins.agents.model import Home

    ag_root = tmp_path / ".gemini" / "antigravity"
    ag_root.mkdir(parents=True)
    parent_id = "11111111-1111-4111-8111-111111111111"
    child_id = "22222222-2222-4222-8222-222222222222"
    with closing(sqlite3.connect(ag_root / "conversation_summaries.db")) as conn:
        conn.execute(
            """
            CREATE TABLE conversation_summaries (
                conversation_id TEXT PRIMARY KEY,
                title TEXT,
                preview TEXT,
                agent_name TEXT,
                last_modified_time TEXT,
                workspace_uris TEXT,
                parent_conversation_id TEXT,
                nesting_depth INTEGER
            )
            """
        )
        conn.execute(
            "INSERT INTO conversation_summaries VALUES (?, ?, '', '', ?, '[]', '', 0)",
            (parent_id, "Parent task", "2027-01-14 09:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO conversation_summaries VALUES (?, '', '', 'research', ?, '[]', ?, 1)",
            (child_id, "2027-01-14 09:01:00+00:00", parent_id),
        )
        conn.commit()

    child_logs = ag_root / "brain" / child_id / ".system_generated" / "logs"
    child_logs.mkdir(parents=True)
    child_transcript = child_logs / "transcript_full.jsonl"
    envelope = (
        "The following is a <SYSTEM_MESSAGE> not actually sent by the user.\n\n"
        "<SYSTEM_MESSAGE>\n"
        "[Message] timestamp=2027-01-14T09:01:00Z sender=parent priority=HIGH "
        "content=# Audit the agents plugin\nCheck boundary guards.\n"
        "</SYSTEM_MESSAGE>"
    )
    child_transcript.write_text(
        json.dumps(
            {
                "step_index": 0,
                "source": "SYSTEM_SDK",
                "type": "SYSTEM_MESSAGE",
                "status": "DONE",
                "created_at": "2027-01-14T09:01:00Z",
                "content": "sdk instructions",
            }
        )
        + "\n"
        + json.dumps(
            {
                "step_index": 1,
                "source": "SYSTEM",
                "type": "SYSTEM_MESSAGE",
                "status": "DONE",
                "created_at": "2027-01-14T09:01:01Z",
                "content": envelope,
            }
        )
        + "\n"
        + json.dumps(
            {
                "step_index": 2,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "created_at": "2027-01-14T09:01:05Z",
                "model": "gemini-3-pro",
                "content": "Done",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    home = Home("antigravity", ag_root)
    discovered = {s.session_id: s for s in antigravity.discover(home)}
    assert discovered[child_id].title == "research subagent"
    assert discovered[parent_id].title == "Parent task"

    summarized_child, _ = antigravity.summarize(home, discovered[child_id])
    assert summarized_child.title == "research: Audit the agents plugin"

    # AntigravityLogParser clips huge previews and scopes PLANNER_RESPONSE raw per sub-event.
    parser = adapters.AntigravityLogParser()
    big = "x" * 2000
    parsed = parser.parse_line(
        json.dumps(
            {
                "step_index": 3,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "created_at": "2027-01-14T09:02:00Z",
                "model": "gemini-3-pro",
                "thinking": big,
                "content": big,
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": big}}],
                "input_tokens": 100,
                "output_tokens": 50,
            }
        )
    )
    by_kind = {ev.kind: ev for ev in parsed}
    assert len(by_kind["thinking"].summary) <= 320
    assert len(by_kind["text"].summary) <= 320
    assert "thinking" not in by_kind["tool_call"].raw  # type: ignore[operator]
    assert "thinking" not in by_kind["usage"].raw  # type: ignore[operator]
    assert "tool_calls" not in by_kind["thinking"].raw  # type: ignore[operator]
