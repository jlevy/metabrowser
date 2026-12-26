"""Companion rail geometry, TOC no-fade, narrow disclosure, and short-PR vertical invariance in Chrome.

Verifies the unified Companion Rail contract (`docs/design-system.md`, "Companion Rails" and
"Content-Independent Vertical Spacing"; epic `mb-wkd4`) in live headless Chrome against the
production stylesheets and `metadata-rail.js`:

- Short vs. long PR vertical invariance at tall viewport (`1440 x 1200`, `mb-idnf`): header,
  tab bar, and body gaps never stretch vertically when content is short.
- Wide-pane (`>= 70rem`) PR and Issue companion rails (`mb-qx61`): anchored `--companion-rail-gap`
  (3 rem) right of the reading column, `--companion-rail-width` (15 rem) wide, top-aligned with
  the first card, borderless on `--bg` with zero inter-section horizontal rules, uppercase bold
  tracked `.companion-rail-heading`, and symmetric `--reading-unit` centering when nav is hidden.
- Narrow-pane (`< 70rem`) PR and Issue disclosure (`mb-ax4a`): placed above the body aligned to
  `--content-padding-x`, borderless on `--bg`, expanding into a compact multi-column grid.
- Document TOC & Overview rails (`mb-a631`): zero wide-band fade-in animation on `.kpress-toc`,
  no horizontal overflow at `72rem` with wide `--doc-max-chars`, aligned right-rail tracks, and
  in-flow File Overview legend height preventing collisions with README below.

Without Chrome this skips (`require_chrome` in `tests/required_tools.py`).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from metabrowser.settings import DOC_MAX_CHARS_DEFAULT
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "companion-rail-chrome.mjs"
SESSION_TIMEOUT_S = 48
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_companion_rails_and_vertical_rhythm_in_chrome(chrome_profile: Path) -> None:
    chrome = require_chrome()
    result = run_in_own_group(
        [require_node(), str(SESSION)],
        timeout_s=SESSION_TIMEOUT_S,
        env={
            **os.environ,
            "CHROME_BIN": chrome,
            "CHROME_PROFILES": str(chrome_profile),
            "DOC_MAX_CHARS": str(DOC_MAX_CHARS_DEFAULT),
        },
    )
    if result.timed_out:
        pytest.fail(
            f"companion rail Chrome session ran past {SESSION_TIMEOUT_S} s:\n{result.stderr}"
        )
    assert result.returncode == 0, result.stderr or result.stdout
    passed = re.fullmatch(r"companion rails in Chrome: (\d+) checks passed\n", result.stdout)
    assert passed is not None and int(passed.group(1)) > 0, result.stdout
