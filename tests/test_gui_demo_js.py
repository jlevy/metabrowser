"""Run the GUI demo toolkit's node:test suites under ``make test``.

``explorations/gui-demo/tests`` holds pure-logic suites (scenario schema, overlay states,
stage composition, cadence, seeded pointer and typing). They need Node and the checkout's
npm install, never Chrome, ffmpeg, or macOS, so they belong in the parallel tier beside
the other Node-backed tests; this module is how that tier reaches them, as the other
``*_js.py`` modules reach their shims.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parents[1]
# The suites ran in 0.25-0.35 s here under a load average of 11 (2026-12-01); 30 s
# leaves room for a loaded CI runner and stays under MAX_INNER_BOUND_S.
NODE_SUITES_TIMEOUT_S = 30


def test_gui_demo_node_suites_pass() -> None:
    require_node()
    suites = sorted((REPO_ROOT / "explorations" / "gui-demo" / "tests").glob("*.test.mjs"))
    assert suites, "explorations/gui-demo/tests has no *.test.mjs suite"
    result = subprocess.run(
        ["node", "--test", *map(str, suites)],
        capture_output=True,
        text=True,
        timeout=NODE_SUITES_TIMEOUT_S,
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0, (
        f"gui-demo node tests failed:\nstdout: {result.stdout[-6000:]}\nstderr: {result.stderr[-2000:]}"
    )
