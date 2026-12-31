"""The agents home, the session list, and the Session view in headless Chrome.

``tests/dom/agents-views-chrome.mjs`` drives the production pages against a live ``metab``
that serves the synthetic homes of ``tests/agents_synthetic_home.py``, plus sixty small
Claude Code sessions so the list has a second page, a plain folder, and an exported
transcript that is in no home. It checks what only a browser can: that a folder holding a
home opens on its home and a plain folder does not, that the views' stylesheet is not in a
plain folder's load, that the list pages, sorts, and filters through clicks, that a session
page and a compressed rollout render with the kind colors in both themes, and that leaving
the home stops its poll. The state machines are pinned without a browser in
``tests/dom/agents-views-session.js``.

Measured on a 10-core Mac, 2026-11-20, load average near 10: the server's banner in about
2 s, the six synthetic sessions' summaries in under a second, and the whole session in about
20 s, of which the wait for a left view's poll to stay silent is ``LIVE_POLL_MS`` plus 1.5 s.
Cold Chrome starts took 28 s in CI (tests/test_folder_overview_alignment.py), which the
bound leaves room for.

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``).
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path

import pytest

from metabrowser.builtin_plugins.agents.catalog import SYNC_TIMEOUT_SECONDS
from metabrowser.cli.http_readiness import wait_for_http_ok_then
from metabrowser.jsonl_view import _JSONL_PARSE_MAX_BYTES
from tests import agents_conversation_fixture
from tests import agents_synthetic_home as synthetic
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "agents-views-chrome.mjs"
PLUGIN = Path(__file__).resolve().parents[1] / "src/metabrowser/builtin_plugins/agents"
_METAB = Path(sys.executable).with_name("metab")
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)

# Sessions added to the synthetic homes so the list has a second page.
BULK = 60
BANNER_BUDGET_S = 30.0
SERVING_BUDGET_S = 15.0
# The session's own bound: one cold Chrome start, the pages, and the silent wait.
SESSION_TIMEOUT_S = 120
SERVER_STOP_S = 5.0
USAGE_FIXTURE_BUDGET_S = SYNC_TIMEOUT_SECONDS + 10
# The meter session waits on both directions of file-backed usage and several index
# generations. A busy local host recorded several 13–19 s requests in one run.
USAGE_SESSION_TIMEOUT_S = SESSION_TIMEOUT_S + 60
LIFECYCLE_S = (
    BANNER_BUDGET_S
    + SERVING_BUDGET_S
    + SESSION_TIMEOUT_S
    + GROUP_STOP_S
    + 2 * SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def _constant(path: str, name: str) -> int:
    """A number a module in the plugin defines, so this test never restates it."""

    match = re.search(rf"export const {name} = ([\d_]+);", (PLUGIN / path).read_text())
    assert match is not None, f"{path} no longer exports {name}"
    return int(match.group(1).replace("_", ""))


def _serve_root(root: Path) -> None:
    synthetic.build(root)
    bulk = root / ".claude" / "projects" / "-work-bulk"
    for number in range(BULK):
        session = f"bbbbbbbb-0000-4000-8000-{number:012d}"
        records: list[object] = [
            {
                "type": "user",
                **synthetic._env(session, 100 + number, cwd="/work/bulk"),  # pyright: ignore[reportPrivateUsage]
                "message": {"role": "user", "content": f"bulk {number}"},
            }
        ]
        synthetic._write_jsonl(  # pyright: ignore[reportPrivateUsage]
            bulk / f"{session}.jsonl", records, mtime=synthetic.T0 + 100 + number
        )
    (root / "plain").mkdir()
    (root / "plain" / "notes.txt").write_text("a folder that is no home\n", encoding="utf-8")
    synthetic._write_jsonl(  # pyright: ignore[reportPrivateUsage]
        root / "loose" / "export.jsonl", synthetic.claude_s1_records()
    )
    # Sparse gaps exercise the real full-preview cutoff with only a few KB on disk.
    # The native conversation reader still sees the complete recent response.
    large = next((root / ".codex/sessions").rglob(f"*-{synthetic.T8}.jsonl"))
    loose = root / "loose/large.jsonl"
    loose.write_text('{"type":"session_meta","payload":{}}\n', encoding="utf-8")
    unknown = root / "loose/unknown.jsonl"
    unknown.write_text('{"event":"ordinary log"}\n', encoding="utf-8")
    reply = json.dumps(
        {
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Large rollout reply"}],
            },
        }
    )
    for path in (large, loose, unknown):
        with path.open("r+b") as handle:
            handle.truncate(_JSONL_PARSE_MAX_BYTES + 1)
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n" + (reply if path != unknown else '{"event":"recent"}') + "\n")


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


def test_the_agents_views_in_chrome(tmp_path: Path, chrome_profile: Path) -> None:
    chrome = require_chrome()
    node = require_node()
    root = tmp_path / "served"
    _serve_root(root)
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["METABROWSER_CACHE_DIR"] = str(tmp_path / "cache")
    env["METABROWSER_CONFIG_DIR"] = str(tmp_path / "config")
    env["METABROWSER_LOG_LEVEL"] = "WARNING"
    log = tmp_path / "server.log"
    with log.open("w", encoding="utf-8") as output:
        server = subprocess.Popen(
            [str(_METAB), str(root), "--no-open", "--port", str(_free_port()), "--exit-on-eof"],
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
        reviews = 1
        listed = 12 + BULK
        expectations = {
            "plain": "plain",
            "sessions": 13 + BULK,
            "listed": listed,
            "reviews": reviews,
            "pageSize": _constant("session-list-state.js", "PAGE_SIZE"),
            "livePollMs": _constant("poller.js", "LIVE_POLL_MS"),
            "claude": f".claude/projects/-work-alpha/{synthetic.S1}.jsonl",
            "claudeTitle": "Synthetic session",
            # S1's two resumed lines yield three events (agents_synthetic_home.py).
            "claudeReplayed": 3,
            "claudeChild": (
                f".claude/projects/-work-alpha/{synthetic.S1}/subagents/{synthetic.AGENT_A}.jsonl"
            ),
            "loose": "loose/export.jsonl",
            "largeCodex": (
                f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{synthetic.T8}.jsonl"
            ),
            "largeLoose": "loose/large.jsonl",
            "largeUnknown": "loose/unknown.jsonl",
            "rollout": (
                f".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-{synthetic.T1}.jsonl.zst"
            ),
            "rolloutTitle": "Gamma thread",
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
    passed = re.fullmatch(r"agents views in Chrome: (\d+) checks passed\n", run.stdout)
    assert passed is not None and int(passed.group(1)) > 0, run.stdout


def test_nested_conversations_in_chrome(tmp_path: Path, chrome_profile: Path) -> None:
    chrome = require_chrome()
    node = require_node()
    root = tmp_path / "served"
    agents_conversation_fixture.build(root)
    log = tmp_path / "conversation-server.log"
    env = {
        **os.environ,
        "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
        "METABROWSER_CONFIG_DIR": str(tmp_path / "config"),
    }
    with log.open("w", encoding="utf-8") as output:
        server = subprocess.Popen(
            [str(_METAB), str(root), "--no-open", "--port", str(_free_port()), "--exit-on-eof"],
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
        project = f".claude/projects/-work-alpha/{synthetic.S1}"
        paths = {
            "codex": (
                f".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-{synthetic.T1}.jsonl.zst"
            ),
            "claude": f"{project}.jsonl",
            "claudeChild": f"{project}/subagents/{synthetic.AGENT_A}.jsonl",
        }
        run = run_in_own_group(
            [
                node,
                str(SESSION.with_name("agents-conversation-chrome.mjs")),
                f"http://127.0.0.1:{port}",
                str(root),
                json.dumps(paths),
            ],
            timeout_s=SESSION_TIMEOUT_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
    finally:
        _stop(server)
    assert not run.timed_out, run.stderr
    assert run.returncode == 0, run.stderr or run.stdout
    assert "live resume passed" in run.stdout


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


def _write_usage_history(path: Path) -> str:
    now = datetime.now(UTC)
    history = [
        {
            "type": "assistant",
            "timestamp": (now - timedelta(hours=hours)).isoformat(),
            "sessionId": path.stem,
            "message": {
                "id": identity,
                "model": model,
                "role": "assistant",
                "content": [{"type": "text", "text": "Synthetic response"}],
                "usage": {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cache_read_input_tokens": 5,
                    "cache_creation_input_tokens": 2,
                },
            },
        }
        for hours, identity, model, input_tokens, output_tokens in (
            (36, "archive", "archive-model", 200, 30),
            (3, "early", "earlier-model", 303, 17),
        )
    ]
    # One MiB of non-metering records puts both completions outside the live tail.
    padding = (json.dumps({"type": "system", "content": "x" * 8192}) + "\n") * 128
    path.write_text("".join(json.dumps(record) + "\n" for record in history) + padding, "utf-8")
    return (now - timedelta(hours=3)).isoformat()


def _await_usage_fixtures(port: int, codex: Path, claude: Path) -> None:
    # The server can spend its full synchronous catalog budget here. Keep this out
    # of the browser session and start its trailing-minute fixture afterward.
    connection = HTTPConnection("127.0.0.1", port, timeout=USAGE_FIXTURE_BUDGET_S)
    try:
        connection.request("GET", "/api/plugin/agents/catalog?sync=1")
        response = connection.getresponse()
        assert response.status == 200
        assert json.load(response)["progress"]["complete"], "fixture catalog did not finish"
        connection.request("GET", "/api/plugin/agents/usage?range=live")
        response = connection.getresponse()
        assert response.status == 200
        sources = json.load(response)["coverage"]["sources"]
        assert {codex.name, claude.name} <= {Path(source).name for source in sources}
    finally:
        connection.close()


@pytest.mark.timeout(
    LIFECYCLE_S - SESSION_TIMEOUT_S + USAGE_SESSION_TIMEOUT_S + USAGE_FIXTURE_BUDGET_S + 10
)
def test_usage_speedometer_in_chrome(tmp_path: Path, chrome_profile: Path) -> None:
    """Follow both agents' real usage files from initial paint through an appended response."""

    chrome = require_chrome()
    node = require_node()
    root = tmp_path / "served"
    synthetic._build_codex(root / ".codex", ())  # pyright: ignore[reportPrivateUsage]
    # The synthetic browser appends current responses to T8. Keep its native
    # activity timestamp in step so historical discovery includes that rollout.
    with synthetic._db(root / ".codex/state_5.sqlite") as db:  # pyright: ignore[reportPrivateUsage]
        db.execute(
            "UPDATE threads SET updated_at = unixepoch(), updated_at_ms = unixepoch() * 1000 WHERE id = ?",
            (synthetic.T8,),
        )
    project = root / ".claude/projects/-work-alpha"
    project.mkdir(parents=True)
    (root / ".claude/sessions").mkdir()
    claude = project / f"{synthetic.S1}.jsonl"
    earlier_at = _write_usage_history(claude)
    codex = next((root / ".codex/sessions").rglob(f"*-{synthetic.T8}.jsonl"))
    log = tmp_path / "server.log"
    with log.open("w", encoding="utf-8") as output:
        server = subprocess.Popen(
            [str(_METAB), str(root), "--no-open", "--port", str(_free_port()), "--exit-on-eof"],
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            text=True,
            env={
                **os.environ,
                "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
                "METABROWSER_CONFIG_DIR": str(tmp_path / "config"),
            },
            start_new_session=True,
        )
    try:
        port = _await_banner(server, log)
        _await_serving(server, port, log)
        _await_usage_fixtures(port, codex, claude)
        run = run_in_own_group(
            [
                node,
                str(SESSION.with_name("agents-usage-chrome.mjs")),
                f"http://127.0.0.1:{port}",
                str(codex),
                str(claude),
                earlier_at,
            ],
            timeout_s=USAGE_SESSION_TIMEOUT_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
    finally:
        _stop(server)
    diagnostics = f"{run.stderr or run.stdout}\nServer log:\n{log.read_text()[-4000:]}"
    assert not run.timed_out, diagnostics
    assert run.returncode == 0, diagnostics
