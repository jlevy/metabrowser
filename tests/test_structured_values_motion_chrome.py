"""The flat Values table moves through intermediate sizes and rejects stale work."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "structured-values-motion-chrome.mjs"
# Share the cold-start allowance of test_diff_structured_chrome.py; this session also
# grows a branch past the measured animation budget and checks its immediate path.
SESSION_TIMEOUT_S = 48
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_structured_values_disclosure_motion(chrome_profile: Path) -> None:
    result = run_in_own_group(
        [require_node(), str(SESSION)],
        timeout_s=SESSION_TIMEOUT_S,
        env={
            **os.environ,
            "CHROME_BIN": require_chrome(),
            "CHROME_PROFILES": str(chrome_profile),
        },
    )
    if result.timed_out:
        pytest.fail(f"the session ran past {SESSION_TIMEOUT_S} s:\n{result.stderr}")
    print(result.stderr)
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout == "structured Values motion in Chrome: passed\n"
