"""Behavioral checks for `fontset-switch.js` epoch bumping and CustomEvent dispatch."""

from __future__ import annotations

import subprocess
from pathlib import Path

from tests.required_tools import require_node

FONTSET_SWITCH_TEST_JS = Path(__file__).resolve().parent / "dom" / "fontset-switch-behavior.js"


def test_fontset_switch_js_assertions_pass() -> None:
    require_node()
    result = subprocess.run(
        ["node", str(FONTSET_SWITCH_TEST_JS)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, (
        f"fontset-switch assertions failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    assert result.stdout.startswith("OK"), f"unexpected stdout: {result.stdout!r}"
