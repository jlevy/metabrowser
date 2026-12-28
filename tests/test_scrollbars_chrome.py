"""Slim scrollbar geometry, KPress parity, hidden exceptions, and forced-colors in Chrome.

Chromium 121+ (Blink) and WebKit ignore `::-webkit-scrollbar` whenever `scrollbar-width`
is non-`auto` (reproducing wide 11 px Chrome / 13 px WKWebView classic thin bars). The
session loads the production stylesheets in production cascade order—KPress tokens, core
`styles.css`, then KPress `document.css` and `components.css` plus built-in plugin
stylesheets—and measures the rendered scrollbar gutters (`offsetWidth - clientWidth` /
`offsetHeight - clientHeight`, less borders) on overflowing navigation, preview, code,
menu, dialog, plugin, and KPress inserts in both themes and under `forced-colors: active`
(docs/design-system.md, "Scrollbars").
"""

from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).parent / "dom" / "scrollbars-chrome.mjs"
# One Chrome start (bounded at 30 s) plus three fast page evaluations (light, dark,
# forced-colors). Warm runs take ~1 s on macOS.
SESSION_TIMEOUT_S = 45
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_scrollbars_render_slim_across_surfaces_in_chrome(chrome_profile: Path) -> None:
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
    assert "scrollbars in Chrome: ok" in result.stdout, result.stdout
