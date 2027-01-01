"""Headless Chrome test for the live token speedometer, 3-arc charts, and overview rosters."""

from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from metabrowser.cli.http_readiness import wait_for_http_ok_then
from tests import agents_synthetic_home as synthetic
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "agents-usage-chrome.mjs"
_METAB = Path(sys.executable).with_name("metab")
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)

BANNER_BUDGET_S = 30.0
SERVING_BUDGET_S = 15.0
SESSION_TIMEOUT_S = 120
SERVER_STOP_S = 5.0
LIFECYCLE_S = (
    BANNER_BUDGET_S
    + SERVING_BUDGET_S
    + SESSION_TIMEOUT_S
    + GROUP_STOP_S
    + 2 * SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _serve_root(root: Path) -> tuple[str, Path]:
    synthetic.build(root)
    synthetic.build_gemini(root)
    now = time.time()

    # Add fresh live records across Claude, Codex, and Antigravity inside the last 20 seconds
    # so the live speedometer, 3-arc legend, and turn-activity charts all populate immediately.
    live_claude_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    live_claude = root / ".claude" / "projects" / "-work-live" / f"{live_claude_id}.jsonl"
    live_claude.parent.mkdir(parents=True, exist_ok=True)
    live_claude.write_text(
        "".join(
            json.dumps(rec) + "\n"
            for rec in [
                {
                    "type": "user",
                    "sessionId": live_claude_id,
                    "uuid": "u1",
                    "parentUuid": None,
                    "timestamp": _iso(now - 15),
                    "cwd": "/work/live",
                    "turnOrigin": "human",
                    "message": {"role": "user", "content": "check usage"},
                },
                {
                    "type": "assistant",
                    "sessionId": live_claude_id,
                    "uuid": "u2",
                    "parentUuid": "u1",
                    "timestamp": _iso(now - 12),
                    "cwd": "/work/live",
                    "message": {
                        "id": "msg_live_c1",
                        "model": "claude-sonnet-4-6",
                        "role": "assistant",
                        "content": [{"type": "text", "text": "checked"}],
                        "usage": {
                            "input_tokens": 300,
                            "output_tokens": 90,
                            "cache_read_input_tokens": 50,
                        },
                    },
                },
            ]
        ),
        encoding="utf-8",
    )

    live_codex_id = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
    codex_dir = root / ".codex" / "sessions" / "2026" / "12" / "31"
    codex_dir.mkdir(parents=True, exist_ok=True)
    live_codex = codex_dir / f"rollout-2026-12-31T10-00-00-{live_codex_id}.jsonl"
    live_codex.write_text(
        "".join(
            json.dumps(rec) + "\n"
            for rec in [
                {
                    "type": "session_meta",
                    "timestamp": _iso(now - 14),
                    "payload": {"id": live_codex_id},
                },
                {
                    "type": "turn_context",
                    "timestamp": _iso(now - 13),
                    "payload": {"turn_id": "turn-live", "model": "gpt-5"},
                },
                {
                    "type": "token_usage_record",
                    "timestamp": _iso(now - 10),
                    "payload": {
                        "response_id": "resp_live_x1",
                        "thread_id": live_codex_id,
                        "turn_id": "turn-live",
                        "usage": {
                            "input_tokens": 420,
                            "output_tokens": 110,
                            "cached_input_tokens": 100,
                        },
                    },
                },
            ]
        ),
        encoding="utf-8",
    )
    with sqlite3.connect(root / ".codex" / "state_5.sqlite") as conn:
        conn.execute(
            "INSERT INTO threads (id, rollout_path, created_at, updated_at, cwd, git_branch, "
            "model, thread_source, title, created_at_ms, updated_at_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                live_codex_id,
                str(live_codex),
                int(now - 60),
                int(now - 5),
                "/work/live",
                "main",
                "gpt-5",
                "vscode",
                "Live Codex thread",
                int((now - 60) * 1000),
                int((now - 5) * 1000),
            ),
        )
        conn.commit()
    with sqlite3.connect(root / ".codex" / "thread_history_1.sqlite") as conn:
        conn.execute(
            "INSERT INTO thread_turns (thread_id, turn_id, rollout_ordinal, status, started_at, completed_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (live_codex_id, "turn-live", 1, "completed", int(now - 30), int(now - 8)),
        )
        conn.commit()

    live_ag_id = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
    live_ag = (
        root
        / ".gemini"
        / "antigravity"
        / "brain"
        / live_ag_id
        / ".system_generated"
        / "logs"
        / "transcript_full.jsonl"
    )
    live_ag.parent.mkdir(parents=True, exist_ok=True)
    live_ag.write_text(
        "".join(
            json.dumps(rec) + "\n"
            for rec in [
                {
                    "step_index": 0,
                    "type": "USER_INPUT",
                    "source": "USER_EXPLICIT",
                    "status": "DONE",
                    "created_at": _iso(now - 11),
                    "content": "live gemini step",
                },
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": _iso(now - 9),
                    "model": "gemini-2.5-pro",
                    "content": "live response",
                    "input_tokens": 250,
                    "output_tokens": 80,
                    "cache_read_tokens": 40,
                },
            ]
        ),
        encoding="utf-8",
    )
    with sqlite3.connect(root / ".gemini" / "antigravity" / "conversation_summaries.db") as conn:
        conn.execute(
            "INSERT INTO conversation_summaries "
            "(conversation_id, title, preview, step_count, last_modified_time, workspace_uris, status, parent_conversation_id, nesting_depth) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                live_ag_id,
                "Live Antigravity session",
                "live gemini step",
                2,
                _iso(now - 9),
                json.dumps(["file:///work/live"]),
                "CASCADE_RUN_STATUS_IDLE",
                "",
                0,
            ),
        )
        conn.commit()
    return live_claude_id, live_claude


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _stop(server: subprocess.Popen[str]) -> None:
    assert server.stdin is not None
    server.stdin.close()
    try:
        server.wait(timeout=SERVER_STOP_S)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait(timeout=SERVER_STOP_S)


def test_the_agents_usage_views_in_chrome(tmp_path: Path, chrome_profile: Path) -> None:
    chrome = require_chrome()
    node = require_node()
    root = (tmp_path / "served").resolve()
    claude_sid, claude_live_file = _serve_root(root)
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["METABROWSER_CACHE_DIR"] = str(tmp_path / "cache")
    env["METABROWSER_CONFIG_DIR"] = str(tmp_path / "config")
    env["METABROWSER_LOG_LEVEL"] = "WARNING"
    log = tmp_path / "server.log"
    with log.open("w", encoding="utf-8") as output:
        server = subprocess.Popen(
            [
                str(_METAB),
                "serve",
                str(root),
                "--no-open",
                "--port",
                str(_free_port()),
                "--exit-on-eof",
            ],
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            start_new_session=True,
        )
    try:
        port = _await_banner(server, log)
        _await_serving(server, port, log)
        expectations = {
            "claudeSessionId": claude_sid,
            "claudeLiveFile": str(claude_live_file),
        }
        run = run_in_own_group(
            [node, str(SESSION), f"http://127.0.0.1:{port}", json.dumps(expectations)],
            timeout_s=SESSION_TIMEOUT_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
    finally:
        _stop(server)
    if run.timed_out:
        pytest.fail(f"the session ran past {SESSION_TIMEOUT_S} s; its steps:\n{run.stderr}")
    print(run.stderr)
    assert run.returncode == 0, run.stderr or run.stdout
    passed = re.fullmatch(r"agents usage in Chrome: (\d+) checks passed\n", run.stdout)
    assert passed is not None and int(passed.group(1)) > 0, run.stdout


def _await_banner(server: subprocess.Popen[str], log: Path) -> int:
    deadline = time.monotonic() + BANNER_BUDGET_S
    while time.monotonic() < deadline:
        if match := _SERVING_LINE.search(log.read_text(encoding="utf-8", errors="replace")):
            return int(match.group(1))
        if server.poll() is not None:
            pytest.fail(f"the server exited before its banner: {log.read_text()[-2000:]!r}")
        time.sleep(0.05)
    pytest.fail(f"no banner within {BANNER_BUDGET_S:g} s: {log.read_text()[-2000:]!r}")


def _await_serving(server: subprocess.Popen[str], port: int, log: Path) -> None:
    outcome: list[str] = []
    wait_for_http_ok_then(
        "127.0.0.1",
        port,
        f"http://127.0.0.1:{port}/view/",
        on_ready=lambda: outcome.append("ready"),
        on_error=outcome.append,
        is_cancelled=lambda: server.poll() is not None,
        timeout_s=SERVING_BUDGET_S,
    )
    if outcome != ["ready"]:
        pytest.fail(f"the server did not serve: {outcome} {log.read_text()[-2000:]!r}")
