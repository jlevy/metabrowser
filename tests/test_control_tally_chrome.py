"""Uniform tally spacing and inactive/active ink parity in headless Chrome.

Loads production stylesheets, KPress's vendored Source Sans 3 faces, and
``static/filter-controls.js``, then measures the rendered horizontal pixel gap
between label and tally and their computed colors across segmented choosers,
`/pulls`/`/issues` list tabs, PR detail `[data-count]` tabs, and Activity kind
chips in both themes (`light` and `dark`) and both font sets (`kpress` and
`system`).
"""

from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).parent / "dom" / "control-tally-chrome.mjs"
SESSION_TIMEOUT_S = 45
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_control_tally_spacing_and_color_parity_in_chrome(chrome_profile: Path) -> None:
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
    assert "control tallies in Chrome: 4 passes passed" in result.stdout, result.stdout
