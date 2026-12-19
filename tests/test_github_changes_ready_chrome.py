"""A pull request's Changes is ready before its key, in headless Chrome.

The scripted demo opened a pull request's page, waited a second, and pressed ``g``: Changes
showed its progress block for 33 to 50 ms on a quiet machine. Everything Changes draws had been
read ahead but two modules of the diff plugin, ``diff-view-file.js`` and ``diff-type-filter.js``,
which its render imported on demand and awaited after the key: two more local requests in series
with the mount, 7 to 25 ms of a wait whose quiet period is 50 ms. The page now loads them with the
comparison (``preloadChanges``), as it loads the changed-files tree.

So this serves the GitHub stand-in's pull request 7 with documents, opens pull request 10, waits
for the page to have read ahead, and presses ``g``. ``tests/dom/github-changes-ready-chrome.mjs``
reports every request the key was followed by that Changes waits on. There are none: no module of
the diff plugin, no rendered Markdown, no comparison. The time to the first paint is reported and
not judged; a loaded runner decides it.

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node
from tests.test_nav_metadata_chrome import (
    _SERVER_STOP_S,
    _SERVING_BUDGET_S,
    _free_port,
    _log_tail,
    _private,
    _stop_server,
    _wait_until_serving,
)

SESSION = Path(__file__).resolve().parent / "dom" / "github-changes-ready-chrome.mjs"
# A cold Chrome start, which tests/dom/chrome-session.mjs bounds at 30 s, then a page load and
# the page's reads ahead, each bounded at 30 s in the script.
_MEASUREMENT_BUDGET_S = 120.0
# The fixture build, which took about 5 s at a load average near 20.
_BUILD_BUDGET_S = 60.0
FIXTURE = Path(__file__).resolve().parent / "github_pull_fixture.py"
LIFECYCLE_S = (
    _BUILD_BUDGET_S
    + _SERVING_BUDGET_S
    + _MEASUREMENT_BUDGET_S
    + GROUP_STOP_S
    + 2 * _SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_changes_waits_on_no_request_after_its_key_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    node = require_node()
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env["METABROWSER_CONFIG_DIR"] = str(_private(tmp_path / "config"))
    env["METABROWSER_LOG_LEVEL"] = "WARNING"
    stand_in = tmp_path / "stand-in"
    stand_in.mkdir()
    # Pull request 7 with documents, so its first screen has rendered Markdown to read ahead.
    built = subprocess.run(
        [sys.executable, str(FIXTURE), str(stand_in), "--guided-documents"],
        capture_output=True,
        text=True,
        env=env,
        timeout=_BUILD_BUDGET_S,
        check=False,
    )
    assert built.returncode == 0, built.stderr[-4000:]
    port = _free_port()
    log = tmp_path / "server.log"
    with log.open("w", encoding="utf-8") as output:
        # --exit-on-eof: closing stdin stops the server however this test ends.
        server = subprocess.Popen(
            [
                sys.executable,
                str(FIXTURE),
                str(stand_in),
                "--serve",
                "7",
                str(port),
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
        _wait_until_serving(server, port, log)
        run = run_in_own_group(
            [node, str(SESSION), f"http://127.0.0.1:{port}"],
            timeout_s=_MEASUREMENT_BUDGET_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
    finally:
        _stop_server(server)
    if run.timed_out:
        pytest.fail(f"ran past {_MEASUREMENT_BUDGET_S:g} s:\n{run.stderr}")
    assert run.returncode == 0, f"{run.stderr[-6000:]}\nserver: {_log_tail(log)}"
    reported = json.loads(run.stdout)
    assert reported["path"] == "/pull/7/files", reported
    assert reported["late"] == [], reported
    print(f"Changes painted {reported['paintedMs']} ms after its key")
