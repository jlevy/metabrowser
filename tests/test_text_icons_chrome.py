"""Text-adjacent icon scale and optical alignment against production CSS in Chrome.

The session draws ordinary navigation and KPress prose together, equal-size labels at
several sizes, and the production file header, PR title, state and readiness renderers.
It compares glyph height and ink across contexts, checks intrinsic inline aspect ratio,
then changes the shared optical offset to prove only ink moves: text, slots and an
icon-only control keep their geometry. Paint and font metrics require a browser.
"""

from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).parent / "dom" / "text-icons-chrome.mjs"
# One Chrome start (bounded at 30 s), font loading and the fixture's 10 s readiness
# bound. The warm session measured 0.8 s on macOS (2026-12-03).
SESSION_TIMEOUT_S = 45
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_text_adjacent_icons_in_chrome(chrome_profile: Path) -> None:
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
    assert "text icons in Chrome: 12 file pairs" in result.stdout, result.stdout
