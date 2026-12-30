"""Focused Chrome paint verification for the Code Analysis folder tab.

Covers strictly paint- and browser-owned behavior (registered under
``code-analysis.canvas-paint-and-theme`` in the Parity Registry):

- Plain folder Overview loads fetch zero lazy Code tab assets;
- Opening the Code tab defaults to ``ignored=exclude``, mounts KPIs and all 6 breakdown
  tables, and paints DPR-scaled Canvas2D Terrain, Bow-Tie, and Karyotype plates;
- Toggling light/dark themes resolves distinct OKLCH palette tokens and repaints pixels;
- Switching tabs suspends the Code tab surface and releases GPU backing stores (``0x0``),
  then resumes cleanly when revisiting Code;
- Clicking a Micro-Locus symbol block in Karyotype navigates to ``#Lstart-Lend`` in
  Source view.
"""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "code-analysis-chrome.mjs"
FIXTURE_FDU_DIR = Path(__file__).resolve().parent / "fixtures" / "fdu-status"
SESSION_TIMEOUT_S = 120
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)
_METAB = Path(sys.executable).with_name("metab")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _make_served_repo(root: Path) -> None:
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir(parents=True)
    (root / "vendor").mkdir(parents=True)
    (root / ".gitignore").write_text("vendor/\n", encoding="utf-8")
    (root / "README.md").write_text(
        "# Demo Repository\n\nCode tab Chrome check.\n", encoding="utf-8"
    )
    (root / "src" / "app.py").write_text(
        "from .core import run\n\ndef main():\n    return run()\n", encoding="utf-8"
    )
    (root / "src" / "core.py").write_text(
        "from .util import helper\n\ndef run():\n    return helper()\n", encoding="utf-8"
    )
    (root / "src" / "util.py").write_text("def helper():\n    return 42\n", encoding="utf-8")
    (root / "src" / "a.py").write_text(
        "from .b import fb\n\ndef fa():\n    return fb()\n", encoding="utf-8"
    )
    (root / "src" / "b.py").write_text(
        "from .a import fa\n\ndef fb():\n    return fa()\n", encoding="utf-8"
    )
    (root / "vendor" / "dep.py").write_text("def ignored_dep():\n    return 0\n", encoding="utf-8")


def test_code_analysis_paints_plates_themes_retention_and_symbol_jump_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    root = tmp_path / "served"
    _make_served_repo(root)
    state = tmp_path / "state"
    state.mkdir()

    env = {
        **os.environ,
        "PATH": f"{FIXTURE_FDU_DIR}{os.pathsep}{os.environ.get('PATH', '')}",
        "FAKE_FDU_STATUS": "ok",
        "CHROME_BIN": chrome,
        "CHROME_PROFILES": str(chrome_profile),
    }
    env.pop("FAKE_FDU_RUN_ERROR", None)

    result = run_in_own_group(
        [require_node(), str(SESSION), str(_METAB), str(root), str(_free_port()), str(state)],
        timeout_s=SESSION_TIMEOUT_S,
        env=env,
    )
    assert not result.timed_out, (
        f"session ran past {SESSION_TIMEOUT_S} s: {result.stderr or result.stdout}"
    )
    assert result.returncode == 0, result.stderr or result.stdout
    measured: dict[str, Any] = json.loads(result.stdout.strip().splitlines()[-1])

    # 1. Zero lazy Code tab assets fetched on plain Overview load.
    assert measured["eagerLoaded"] == [], measured["eagerLoaded"]

    # 2. Simplified Show ignored checkbox (unchecked by default), no size/time choosers,
    #    full-width section heading rules, 4 KPIs, 6 breakdown sections, DPR-2 Terrain painted.
    assert measured["tabMeta"]["showIgnoredPresent"] is True
    assert measured["tabMeta"]["showIgnoredChecked"] is False
    assert measured["tabMeta"]["droppedChoosersCount"] == 0
    assert measured["tabMeta"]["kpis"] == 4
    assert measured["tabMeta"]["sections"] == [
        "code",
        "documents",
        "tree",
        "classification",
        "files",
        "ages",
    ]
    root_width = measured["tabMeta"]["rootWidth"]
    assert root_width > 400
    assert len(measured["tabMeta"]["headingRows"]) == 3
    for row in measured["tabMeta"]["headingRows"]:
        assert row["borderBottomWidth"] == "1px", row
        assert abs(row["width"] - root_width) <= 2, (row, root_width)
    for heading in measured["tabMeta"]["standaloneHeadings"]:
        assert heading["borderBottomWidth"] == "1px", heading
        assert abs(heading["width"] - root_width) <= 2, (heading, root_width)
    # Official Metabrowser family:<id> colors match Overview file bars, and static rows stay unhoverable.
    assert measured["tabMeta"]["pythonDistributionKey"] == "family:python"
    assert measured["tabMeta"]["pythonSwatchLightBg"] == measured["tabMeta"]["expectedPyLightBg"]
    assert measured["tabMeta"]["firstLangRowInteractive"] is True
    assert measured["tabMeta"]["totalRowInteractive"] is False
    assert measured["tabMeta"]["ageRowsInteractive"] is False
    assert measured["terrainLight"]["plateId"] == "terrain"
    assert measured["terrainLight"]["dpr"] == 2
    assert measured["terrainLight"]["backingWidth"] > 400
    assert measured["terrainLight"]["nonCorner"] > 100

    # 3. Bow-Tie & Karyotype plates paint real pixels and respond to light/dark OKLCH theme switch.
    assert measured["bowtieLight"]["plateId"] == "bowtie"
    assert measured["bowtieLight"]["nonCorner"] > 100
    assert measured["bowtieDark"]["theme"] == "dark"
    assert measured["bowtieDark"]["paletteBg"] != measured["bowtieLight"]["paletteBg"]
    assert measured["bowtieDark"]["corner"] != measured["bowtieLight"]["corner"]
    assert measured["karyotypeLight"]["plateId"] == "karyotype"
    assert measured["karyotypeLight"]["nonCorner"] > 100

    # 4. Surface retention releases GPU backing stores on suspend and restores on resume.
    assert measured["suspendedState"] == {
        "suspended": True,
        "backingWidth": 0,
        "offscreenWidth": 0,
    }, measured["suspendedState"]
    assert measured["resumedState"]["suspended"] is False
    assert measured["resumedState"]["backingWidth"] > 400

    # 5. Clicking a Micro-Locus symbol block navigates straight to #Lstart-Lend in Source view.
    assert measured["symTarget"] is not None
    assert measured["navigated"]["ok"] is True, measured["navigated"]
    assert measured["navigated"]["pathname"].endswith(f"/{measured['symTarget']['path']}")
    assert measured["navigated"]["hash"].startswith(f"#L{measured['symTarget']['startLine']}")
