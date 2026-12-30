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


def test_gemini_cli_discover_summarize_stream_and_dangling_tmp(tmp_path: Path) -> None:
    built = syn.build_gemini(tmp_path)
    found = {s.session_id: s for s in gemini.discover(built.gemini)}
    assert set(found) == {syn.G1, syn.G2}
    assert found[syn.G1].cwd == "/work/zeta"
    assert found[syn.G1].title == "Summarize the build scripts"
    assert found[syn.G1].models == ("gemini-cli-2.5",)

    s1, d1 = gemini.summarize(built.gemini, found[syn.G1])
    assert s1.status == "finished"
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
    assert any(ev.kind == "tool_call" and "[call:read_file]" in ev.summary for ev in parsed)
    assert any(ev.kind == "usage" and "in=120" in ev.summary for ev in parsed)
    assert any(ev.kind == "tool_result" for ev in parsed)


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
