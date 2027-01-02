"""Unified URL wrapping in dropdown menus and narrow popovers, in headless Chrome (mb-4lsj).

Verifies that every menu/popover URL display (pull request, issue, stack, and commit
View on GitHub menus anchored inside ``white-space: nowrap`` header slots, file/folder
View on GitHub menus, branch/tag action menus, and root details panels) wraps cleanly at
natural URL delimiters (``/``, ``?``, ``&``, ``#``) with zero horizontal scrolling on both
the URL element and its enclosing menu, stays within its narrow width bound, falls back
cleanly on ultra-long unbroken tokens, and preserves exact ``textContent``.

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``), and CI runs
it. The session leads a process group of its own, which Chrome joins, and the whole group
is stopped however it ends (``tests/process_group.py``).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "menu-url-wrapping-chrome.mjs"
# One Chrome start and two theme passes over an in-memory fixture page.
SESSION_TIMEOUT_S = 45
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_menu_urls_wrap_at_delimiters_with_zero_horizontal_scroll_in_chrome(
    chrome_profile: Path,
) -> None:
    chrome = require_chrome()
    result = run_in_own_group(
        [require_node(), str(SESSION)],
        timeout_s=SESSION_TIMEOUT_S,
        env={
            **os.environ,
            "CHROME_BIN": chrome,
            "CHROME_PROFILES": str(chrome_profile),
        },
    )
    assert result.returncode == 0, (
        f"menu-url-wrapping-chrome failed (exit {result.returncode}):\n"
        f"{result.stderr}\n{result.stdout}"
    )
