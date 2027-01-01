"""Browserless state-machine tests for ``static/scrollbar-hover.js``."""

from __future__ import annotations

import subprocess
from pathlib import Path

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "scrollbar-hover-session.js"
SESSION_TIMEOUT_S = 30


def test_scrollbar_hover_state_machine_and_hit_testing() -> None:
    result = subprocess.run(
        [require_node(), str(SESSION)],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "scrollbar hover session: ok" in result.stdout, result.stdout
