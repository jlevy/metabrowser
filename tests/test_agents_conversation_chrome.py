"""Live Conversation view and nested subagents in headless Chrome.

``tests/dom/agents-conversation-chrome.mjs`` drives the production Conversation view
against a live ``metab`` serving synthetic homes across all four providers (Claude Code,
Codex compressed rollout with indexed SQLite history, Antigravity with nested subagent,
and Gemini CLI single-document JSON chat).

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``).
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from metabrowser.cli.http_readiness import wait_for_http_ok_then
from tests import agents_synthetic_home as synthetic
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "agents-conversation-chrome.mjs"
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


def _write_rich_claude(root: Path) -> tuple[str, Path, str, str]:
    sid = "77777777-7777-4777-8777-777777777777"
    rel = f".claude/projects/-work-alpha/{sid}.jsonl"
    disk = root / rel
    records = [
        {
            "type": "user",
            **synthetic._env(sid, 10, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {"role": "user", "content": "Inspect NeedleToken99 and return JSON status"},
        },
        {
            "type": "assistant",
            **synthetic._env(sid, 11, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-tool-1",
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_pair_1",
                        "name": "Bash",
                        "input": {"command": "echo ok"},
                    }
                ],
            },
        },
        {
            "type": "user",
            **synthetic._env(sid, 12, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "toolu_pair_1",
                        "content": "ok\n",
                    }
                ],
            },
        },
        {
            "type": "assistant",
            **synthetic._env(sid, 13, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-md-1",
                "role": "assistant",
                "content": [{"type": "text", "text": "Found **bold status** cleanly."}],
            },
        },
        {
            "type": "assistant",
            **synthetic._env(sid, 13.2, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-json-1",
                "role": "assistant",
                "content": [{"type": "text", "text": '{"status": "green", "checked": 4}'}],
            },
        },
        {
            "type": "assistant",
            **synthetic._env(sid, 13.4, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-md-2",
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "Second reply with `inline code` and *emphasis*."}
                ],
            },
        },
        {
            "type": "assistant",
            **synthetic._env(sid, 13.6, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-md-3",
                "role": "assistant",
                "content": [{"type": "text", "text": "Third reply with `code`."}],
            },
        },
        {
            "type": "assistant",
            **synthetic._env(sid, 14, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-md-4-dup",
                "role": "assistant",
                "content": [{"type": "text", "text": "Found **bold status** cleanly."}],
            },
        },
    ]
    synthetic._write_jsonl(disk, records, mtime=synthetic.T0 + 50)  # pyright: ignore[reportPrivateUsage]
    live1 = json.dumps(
        {
            "type": "assistant",
            **synthetic._env(sid, 15, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-live-1",
                "role": "assistant",
                "content": [{"type": "text", "text": "LiveStreamedReplyOne"}],
            },
        }
    )
    live2 = json.dumps(
        {
            "type": "assistant",
            **synthetic._env(sid, 16, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {
                "id": "msg-live-2",
                "role": "assistant",
                "content": [{"type": "text", "text": "LiveStreamedReplyTwo"}],
            },
        }
    )
    return rel, disk, live1, live2


def _write_long_claude(root: Path) -> str:
    """Write a 12-turn (> TAIL_PRERENDER_MAX_FRAGMENTS = 8) Claude transcript to verify
    top-edge immediate prerendering and single-batch post-paint hydration in Chrome."""

    sid = "88888888-8888-4888-8888-888888888888"
    rel = f".claude/projects/-work-alpha/{sid}.jsonl"
    disk = root / rel
    records: list[dict[str, object]] = [
        {
            "type": "user",
            **synthetic._env(sid, 100, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
            "message": {"role": "user", "content": "Walk through 12 distinct formatted steps."},
        }
    ]
    for step in range(1, 13):
        records.append(
            {
                "type": "assistant",
                **synthetic._env(sid, 100 + step, cwd="/work/alpha"),  # pyright: ignore[reportPrivateUsage]
                "message": {
                    "id": f"msg-long-{step}",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                f"### LongTurn {step}\n\n"
                                f"Verified **step {step}** with `token_{step}` and detailed notes "
                                f"covering module_{step}.py so each reply occupies viewport height."
                            ),
                        }
                    ],
                },
            }
        )
    synthetic._write_jsonl(disk, records, mtime=synthetic.T0 + 60)  # pyright: ignore[reportPrivateUsage]
    return rel


def test_agents_conversation_in_chrome(tmp_path: Path, chrome_profile: Path) -> None:
    chrome = require_chrome()
    node = require_node()
    root = tmp_path / "served"
    synthetic.build(root)
    synthetic.build_gemini(root)
    rich_rel, rich_disk, live1, live2 = _write_rich_claude(root)
    long_rel = _write_long_claude(root)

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
            "richClaude": rich_rel,
            "richClaudeDiskPath": str(rich_disk),
            "longClaude": long_rel,
            "liveLine1": live1,
            "liveLine2": live2,
            "antigravity": f".gemini/antigravity/brain/{synthetic.AG1}/.system_generated/logs/transcript_full.jsonl",
            "antigravityChildTitle": "Security Reviewer",
            "gemini": f".gemini/tmp/proj-zeta/chats/{synthetic.G1}.json",
            "codexIndexed": f".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-{synthetic.T1}.jsonl.zst",
        }
        run = run_in_own_group(
            [str(node), str(SESSION), f"http://127.0.0.1:{port}", json.dumps(expectations)],
            timeout_s=SESSION_TIMEOUT_S,
            env={**os.environ, "CHROME_BIN": str(chrome), "CHROME_PROFILES": str(chrome_profile)},
        )
    finally:
        _stop(server)
    if run.timed_out:
        pytest.fail(f"the session ran past {SESSION_TIMEOUT_S} s; its steps:\n{run.stderr}")
    print(run.stderr)
    if run.returncode != 0:
        print("SERVER LOG:\n", log.read_text(encoding="utf-8", errors="replace")[-4000:])
    assert run.returncode == 0, run.stderr or run.stdout
    passed = re.fullmatch(r"agents conversation in Chrome: (\d+) checks passed\n", run.stdout)
    assert passed is not None and int(passed.group(1)) > 0, run.stdout


def _await_banner(server: subprocess.Popen[str], log: Path) -> int:
    import time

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
