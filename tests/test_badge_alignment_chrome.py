"""Optical text/icon alignment and badge regression gate in headless Chrome.

Loads production stylesheets and KPress's vendored Source Sans 3 faces, then measures
rendered bounding boxes, baselines, cap-height/x-height metrics, SVG box centers, and
computed styles across both font sets (`clean` and `system`) and both themes (`light`
and `dark`). Covers badges, inline badge icons, bordered card/bar headers, selection
widget neutral borders/constant weight/budgeted check marks/zero toggle shift, and the
immediate badge/chip bug fixes (`mb-n4hn`, `mb-c1nj`, `mb-06g7`, `mb-6rvv`).
"""

from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).parent / "dom" / "badge-alignment-chrome.mjs"
# One Chrome start (bounded at 30 s) plus font loads and four theme/font passes (~1-2 s warm).
SESSION_TIMEOUT_S = 45
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_badge_chip_and_header_alignment_in_chrome(chrome_profile: Path) -> None:
    kpress = find_spec("kpress")
    assert kpress is not None and kpress.origin is not None
    assets = Path(kpress.origin).parent / "format" / "static"
    result = run_in_own_group(
        [require_node(), str(SESSION), str(assets)],
        timeout_s=SESSION_TIMEOUT_S,
        env={**os.environ, "CHROME_BIN": require_chrome(), "CHROME_PROFILES": str(chrome_profile)},
    )
    assert not result.timed_out, result.stderr or result.stdout
    assert result.returncode == 0, result.stderr or result.stdout
    assert "badge alignment in Chrome: 4 passes passed" in result.stdout, result.stdout
