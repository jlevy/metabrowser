"""The GitHub notice shared by Overview, Pulse, Activity, and Contributors."""

from __future__ import annotations

import subprocess
from pathlib import Path

from tests.required_tools import require_node

TEST_JS = Path(__file__).resolve().parent / "dom" / "github-notice-behavior.js"


def test_the_notice_button_resets_or_retries_and_always_comes_back() -> None:
    require_node()
    result = subprocess.run(["node", str(TEST_JS)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
