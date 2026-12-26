"""A Diff summary that never arrives reports into Cloud Status without inline clutter.

``tests/dom/event-log-details-chrome.mjs`` mounts the production pull request page and the
production Cloud Status control (``#nav-network-btn`` / ``#network-status-panel``) in
headless Chrome on a record whose comparison read never answers, and checks in a real
browser that:

- NO inline late banner ("has not arrived after") and NO inline ``.github-pull-details-toggle``
  appear on the pull request page past the late threshold;
- ``eventReports.wait(...)`` still reports ``wait open githubPull:diffSummary`` to
  ``POST /api/event-log/client``;
- opening ``#nav-network-btn`` surfaces the live wait inside ``#network-status-panel`` with
  every ``/api/event-log/view/*`` read carrying ``X-Metabrowser-Client``; and
- unloading the page still delivers the wait's ``never_completed`` ``keepalive`` report.

The same behavior is pinned without a browser in
``tests/dom/github-pull-page-mount-behavior.js``, ``tests/dom/event-reports-session.js``,
and ``tests/dom/health-status-session.js``.

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node
from tests.test_github_pull_header_chrome import (
    _kpress_faces,  # pyright: ignore[reportPrivateUsage]
)

SESSION = Path(__file__).resolve().parent / "dom" / "event-log-details-chrome.mjs"
# One Chrome start, one page, and a wait past the session's 0.6 s threshold took 1.8 to
# 2.2 s on a Mac at a load average near 10 (2026-11-19). A cold Chrome start in CI has
# taken 28.2 s (the Overview alignment test, 2026-11-14), so the bound leaves room for one.
SESSION_TIMEOUT_S = 45
# The longest the test can take: the session's bound, its process group stopped after it,
# and the profile's teardown (tests/process_group.py), with 10 s for the rest of the setup.
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_a_summary_that_never_arrives_offers_details_and_reports_it_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    result = run_in_own_group(
        [require_node(), str(SESSION)],
        timeout_s=SESSION_TIMEOUT_S,
        env={
            **os.environ,
            "CHROME_BIN": chrome,
            "CHROME_PROFILES": str(chrome_profile),
            "KPRESS_STATIC": str(_kpress_faces(tmp_path / "kpress")),
        },
    )
    if result.timed_out:
        pytest.fail(f"the session ran past {SESSION_TIMEOUT_S} s; its steps:\n{result.stderr}")
    print(result.stderr)
    assert result.returncode == 0, result.stderr or result.stdout
    passed = re.fullmatch(r"event log details in Chrome: (\d+) checks passed\n", result.stdout)
    assert passed is not None and int(passed.group(1)) > 0, result.stdout
