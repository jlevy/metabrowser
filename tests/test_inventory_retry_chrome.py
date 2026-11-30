"""The retry an inventory route's 503 asks for, in headless Chrome against a live server.

``tests/dom/inventory-retry-chrome.mjs`` answers the page's root tree loads with the
server's 503 envelope over the DevTools Protocol until a scenario lets them through. It
checks what the browserless session (``tests/dom/inventory-retry-session.js``) stands in
for: the asset loader fetches ``inventory-retry.js`` from the server after the first 503,
the status line is one line the Files band's width in its muted ink, the tree paints once
a retry is answered, and a load whose attempts run out leaves the server's sentence in the
panel, over which the band gives way.

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``).
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "inventory-retry-chrome.mjs"
# The test runs against one deadline, the server's start and the session together; the
# session's two one-second waits are most of its own time. What is left after them is
# reserved for stopping the session's process group, the server, and the profile
# (tests/process_group.py).
RUN_BUDGET_S = 30
SERVER_START_TIMEOUT_S = 20
# The server stops on SIGTERM well inside this, and is killed after it.
SERVER_TERM_S = 5
SERVER_KILL_S = 2
# The longest the test can take; tests/test_process_group.py holds it under its timeout,
# which ends the whole run when it fires.
LIFECYCLE_S = RUN_BUDGET_S + GROUP_STOP_S + SERVER_TERM_S + SERVER_KILL_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)
_METAB = Path(sys.executable).with_name("metab")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_the_files_tree_retries_an_inventory_503_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    deadline = time.monotonic() + RUN_BUDGET_S
    served = tmp_path / "served"
    (served / "docs").mkdir(parents=True)
    (served / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    (served / "README.md").write_text("# Readme\n", encoding="utf-8")
    server = subprocess.Popen(
        [
            str(_METAB),
            str(served),
            "--no-open",
            "--port",
            str(_free_port()),
            "--cache-dir",
            str(tmp_path / "cache"),
            "--config-dir",
            str(tmp_path / "config"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env={**os.environ, "METABROWSER_LOG_LEVEL": "WARNING"},
    )
    try:
        assert server.stdout is not None
        found: list[str] = []
        reader = threading.Thread(
            target=lambda: found.extend(
                match.group(1)
                for line in server.stdout or ()
                if (match := re.search(r"Serving .* at (http://127\.0\.0\.1:\d+)/", line))
            ),
            daemon=True,
        )
        reader.start()
        start_deadline = min(deadline, time.monotonic() + SERVER_START_TIMEOUT_S)
        while not found and time.monotonic() < start_deadline and server.poll() is None:
            time.sleep(0.05)
        assert found, "the server did not say where it serves"
        # The session leads a process group of its own, which Chrome joins, and the whole
        # group is stopped however it ends; its profile is the fixture's to remove
        # (tests/process_group.py).
        result = run_in_own_group(
            [require_node(), str(SESSION), found[0]],
            timeout_s=max(0.0, deadline - time.monotonic()),
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
        assert not result.timed_out, (
            f"the session ran past the test's {RUN_BUDGET_S} s: {result.stderr or result.stdout}"
        )
        assert result.returncode == 0, result.stderr or result.stdout
        assert re.fullmatch(r"inventory retry in Chrome: \d+ checks passed\n", result.stdout), (
            result.stdout
        )
    finally:
        server.terminate()
        try:
            server.wait(timeout=SERVER_TERM_S)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=SERVER_KILL_S)
