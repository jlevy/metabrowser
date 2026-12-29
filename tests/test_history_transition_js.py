"""Browserless checks for the subtle #preview-pane-only directional history transition."""

from __future__ import annotations

import subprocess
from pathlib import Path

from tests.required_tools import require_node

SCRIPT = Path(__file__).resolve().parent / "dom" / "history-transition-behavior.js"


def test_history_transition_animates_only_preview_content_and_honors_reduced_motion() -> None:
    result = subprocess.run(
        [require_node(), str(SCRIPT)],
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "OK history transition behavior" in result.stdout
