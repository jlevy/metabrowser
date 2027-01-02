"""Headless Chrome E2E matrix for connectivity, MenuMeters, and Cloud Status popover.

Serves two isolated live ``metab`` instances in parallel — a local Git checkout
(``mode == "checkout"``) and a plain directory (``mode == "folder"``), both with
``METABROWSER_EVENT_LOG=1`` writing into private per-test state directories — and drives
one headless Chrome page via ``tests/dom/connectivity-chrome.mjs`` across three scenarios:

1. Header control geometry & ordering (left group ``#header-home`` ->
   ``#root-details``; right-aligned group ``#nav-network-btn`` ->
   ``#settings-control``, with no ``#nav-refresh`` in ``.app-header``), calm 8-bar
   completed-history header thumbnail (no live bar, no divider, zero height transitions)
   placed left of the sculpted 3-puff cumulus status-colored Cloud icon (zero
   ``.nav-network-state-dot``), stacked OKLCH segments, pointer-only hover tooltip
   (``MetabrowserTooltip.show``) holding steady across 250 ms and never opening on
   keyboard ``focus``, plus Light and Dark theme computed WCAG contrast for all 5 Cloud
   icon states and all ``--meter-*`` bar and bandwidth tokens.
2. Body-portaled Cloud Status popover (``#network-status-panel``) with narrow sidebar
   clamping (210 px), status badge + ``Work offline`` + ``Refresh`` (``#nav-refresh``)
   paired cleanly at the top (no redundant ``Check now`` button), ``Timeline`` first tab, full-width 24-bar meter (10 s
   default buckets: 23 gliding history bars + 1 unboxed regular live bar separated by a
   clean gap), 4-swatch legend with a fixed-width active/idle pill below the bars,
   explicit ``4m`` totals on the left + colored ``↑``/``↓`` 10 s live speed on the right,
   warm-amber offline color shift, internal body scrolling without clipping, lazy-loaded
   embedded ``event-log`` minibrowser streaming live events in place across ``Timeline``,
   ``Errors``, ``By kind``, and ``Latency`` against live ``/api/event-log/view/*`` routes
   with zero console/page errors, ``Work offline`` toggle round-tripping
   ``POST /api/source/connectivity`` and ``GET /api/health``, and Escape key dismissal
   returning focus to ``#nav-network-btn``.
3. Two-plane resilience across Plane B (server offline via ``POST /api/source/connectivity``
   on the Git checkout, plus plain-folder staying ``online`` when ``navigator.onLine`` is
   false while Plane A is healthy) and Plane A (CDP ``Network.emulateNetworkConditions``
   drop and recovery with SSE ``/api/events`` reconnecting cleanly while keeping cached
   ``#tab-files`` and ``#tab-git`` intact).

Uses ``chrome_profile``, which puts this test in the ``chrome`` tier
(``tests/suite_tiers.py``) and warms the shared Chrome daemon.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import pytest

from metabrowser.cli.http_readiness import wait_for_http_ok_then
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_git, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "connectivity-chrome.mjs"
_METAB = Path(sys.executable).with_name("metab")
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)

_BANNER_BUDGET_S = 30.0
_SERVING_BUDGET_S = 15.0
_MEASUREMENT_BUDGET_S = 90.0
_SERVER_STOP_S = 5.0
LIFECYCLE_S = (
    2 * (_BANNER_BUDGET_S + _SERVING_BUDGET_S)
    + _MEASUREMENT_BUDGET_S
    + GROUP_STOP_S
    + 4 * _SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)

_README_TEXT = (
    "# Connectivity Demo\n\n"
    "Local content stays readable while upstream connectivity drops and recovers.\n\n"
    "- Files tab remains intact\n"
    "- Git commits remain intact\n"
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _private(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _log_tail(log: Path) -> str:
    return log.read_text(encoding="utf-8", errors="replace")[-2000:]


def _git(root: Path, git_bin: str, *args: str, date: str | None = None) -> str:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["HOME"] = str(root.parent)
    if date is not None:
        env["GIT_AUTHOR_NAME"] = "Demo Author"
        env["GIT_AUTHOR_EMAIL"] = "demo@example.com"
        env["GIT_COMMITTER_NAME"] = "Demo Author"
        env["GIT_COMMITTER_EMAIL"] = "demo@example.com"
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    return subprocess.run(
        [git_bin, "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()


def _populate_files(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "README.md").write_text(_README_TEXT, encoding="utf-8")
    (root / "notes.txt").write_text("Offline-ready local workspace notes.\n", encoding="utf-8")
    src = root / "src"
    src.mkdir(exist_ok=True)
    (src / "app.py").write_text("def status() -> str:\n    return 'ok'\n", encoding="utf-8")


def _build_git_repo(root: Path, git_bin: str) -> None:
    _populate_files(root)
    _git(root, git_bin, "init", "-q", "--initial-branch=trunk", ".")
    _git(root, git_bin, "add", "-A")
    _git(root, git_bin, "commit", "-q", "-m", "Initial commit", date="2026-10-01T10:00:00Z")
    (root / "notes.txt").write_text(
        "Offline-ready local workspace notes.\nSecond revision.\n", encoding="utf-8"
    )
    _git(root, git_bin, "add", "notes.txt")
    _git(root, git_bin, "commit", "-q", "-m", "Update workspace notes", date="2026-10-02T12:00:00Z")


def _server_env(base_dir: Path) -> dict[str, str]:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["METABROWSER_CACHE_DIR"] = str(_private(base_dir / "cache"))
    env["METABROWSER_CONFIG_DIR"] = str(_private(base_dir / "config"))
    env["METABROWSER_STATE_DIR"] = str(_private(base_dir / "state"))
    env["METABROWSER_EVENT_LOG"] = "1"
    env["METABROWSER_LOG_LEVEL"] = "WARNING"
    return env


def _spawn_server(
    root: Path,
    log_path: Path,
    *,
    env: dict[str, str],
    stack: ExitStack,
) -> tuple[subprocess.Popen[str], Path]:
    log_file = stack.enter_context(log_path.open("w", encoding="utf-8"))
    proc = subprocess.Popen(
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
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
        start_new_session=True,
    )

    def _stop() -> None:
        if proc.stdin is not None and not proc.stdin.closed:
            proc.stdin.close()
        try:
            proc.wait(timeout=_SERVER_STOP_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=_SERVER_STOP_S)

    stack.callback(_stop)
    return proc, log_path


def _wait_ready(server: subprocess.Popen[str], log: Path) -> str:
    deadline = time.monotonic() + _BANNER_BUDGET_S
    bound_port: int | None = None
    while time.monotonic() < deadline:
        if match := _SERVING_LINE.search(log.read_text(encoding="utf-8", errors="replace")):
            bound_port = int(match.group(1))
            break
        if server.poll() is not None:
            pytest.fail(f"the server exited before its banner: {_log_tail(log)!r}")
        time.sleep(0.05)
    if bound_port is None:
        pytest.fail(f"no server banner within {_BANNER_BUDGET_S:g} s: {_log_tail(log)!r}")

    base = f"http://127.0.0.1:{bound_port}"
    url = f"{base}/view/"
    outcome: list[str] = []
    wait_for_http_ok_then(
        "127.0.0.1",
        bound_port,
        url,
        on_ready=lambda: outcome.append("ready"),
        on_error=outcome.append,
        is_cancelled=lambda: server.poll() is not None,
        timeout_s=_SERVING_BUDGET_S,
    )
    if outcome != ["ready"]:
        pytest.fail(f"{url} did not answer: {outcome!r}\n{_log_tail(log)}")
    return base


def test_connectivity_and_cloud_status_popover_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    node = require_node()
    git_bin = require_git()

    git_root = tmp_path / "git-repo"
    plain_root = tmp_path / "plain-folder"
    _build_git_repo(git_root, git_bin)
    _populate_files(plain_root)

    git_log = tmp_path / "git-server.log"
    plain_log = tmp_path / "plain-server.log"

    with ExitStack() as stack:
        # Spawn both live servers concurrently so cold Python startup overlaps.
        git_proc, _ = _spawn_server(
            git_root, git_log, env=_server_env(tmp_path / "git-home"), stack=stack
        )
        plain_proc, _ = _spawn_server(
            plain_root, plain_log, env=_server_env(tmp_path / "plain-home"), stack=stack
        )
        git_base = _wait_ready(git_proc, git_log)
        plain_base = _wait_ready(plain_proc, plain_log)

        plan = json.dumps({"gitBase": git_base, "plainBase": plain_base})
        run = run_in_own_group(
            [node, str(SESSION), plan],
            timeout_s=_MEASUREMENT_BUDGET_S,
            env={
                **os.environ,
                "CHROME_BIN": chrome,
                "CHROME_PROFILES": str(chrome_profile),
            },
        )

    if run.timed_out:
        pytest.fail(f"ran past {_MEASUREMENT_BUDGET_S:g} s; its steps:\n{run.stderr}")
    print(run.stderr)
    assert run.returncode == 0, (
        f"{run.stderr[-6000:]}\ngit server: {_log_tail(git_log)}\n"
        f"plain server: {_log_tail(plain_log)}"
    )
    passed = re.fullmatch(r"connectivity in Chrome: (\d+) checks passed\n", run.stdout)
    assert passed is not None and int(passed.group(1)) > 0, run.stdout
