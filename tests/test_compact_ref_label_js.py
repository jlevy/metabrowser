"""Node-driven checks for corpus-aware compact ref-chip labels and tooltips."""

from __future__ import annotations

import subprocess
from pathlib import Path

from tests.required_tools import require_node

COMPACT_REF_TEST_JS = Path(__file__).resolve().parent / "dom" / "compact-ref-label-behavior.js"


def test_compact_ref_label_behavior_assertions_pass() -> None:
    require_node()
    result = subprocess.run(
        ["node", str(COMPACT_REF_TEST_JS)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, (
        f"{COMPACT_REF_TEST_JS.name} assertions failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert result.stdout.startswith("OK"), f"unexpected stdout: {result.stdout!r}"
