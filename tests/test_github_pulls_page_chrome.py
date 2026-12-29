"""The `/pulls` wide-row page laid out by headless Chrome in light and dark themes (mb-tbuc).

Pure projections, normalizer checks, and in-place facet updates run browserlessly in
``tests/dom/github-pulls-page-session.js``. What only a real layout engine can confirm runs
here (``tests/dom/github-pulls-page-chrome.mjs``): SDK view-header frame + `.tab-btn`
filter tabs, wide-row layout with zero horizontal overflow, reserved trailing slots for
async `changes` and `readiness` facets causing zero layout shift, preserved actor DOM
identity across updates, and distinct token-resolved colors in light and dark themes.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node
from tests.test_github_pull_header_chrome import (
    LAUNCH_TIMEOUT_S,
    _kpress_faces,  # pyright: ignore[reportPrivateUsage]
)

SESSION = Path(__file__).resolve().parent / "dom" / "github-pulls-page-chrome.mjs"
SESSION_TIMEOUT_S = LAUNCH_TIMEOUT_S + 30
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_pulls_wide_row_page_layout_facets_and_themes_in_chrome(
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
        pytest.fail(f"ran past {SESSION_TIMEOUT_S} s; its steps:\n{result.stderr}")
    assert result.returncode == 0, result.stderr or result.stdout
    passed = re.fullmatch(r"pulls page in Chrome: (\d+) checks passed\n", result.stdout)
    assert passed is not None and int(passed.group(1)) > 0, result.stdout
