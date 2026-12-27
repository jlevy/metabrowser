"""Behavioral theme contracts for SDK and built-in Chart.js canvases."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIM = Path(__file__).resolve().parent / "dom" / "chart-theme-behavior.js"


def test_charts_repaint_from_theme_tokens_until_disposed() -> None:
    require_node()

    result = subprocess.run(
        ["node", str(SHIM), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, (
        f"chart theme shim failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    payload = json.loads(result.stdout)

    assert payload["lazyMountCreatesNoChart"] is True
    assert payload["chartBeforeBundle"] == (
        'metabrowser.chart: await metabrowser.ensureAsset("chart") first'
    )
    assert payload["directInitialColors"] == {
        "series": "light-series",
        "label": "light-label",
    }
    assert payload["directDarkColors"] == {
        "series": "dark-series",
        "label": "dark-label",
        "updateCalls": ["none"],
    }
    assert payload["directUpdatesAfterDestroy"] == 1
    assert payload["staticInputsPreserved"] is True
    assert payload["staticUpdateCalls"] == 0
    assert payload["firstRuntime"] == {
        "initialSeries": "dark-series",
        "oklchAlpha": "oklch(70% 0.1 95 / 0.13)",
        "destroyedOnRepaint": 1,
        "repaintedSeries": "light-series",
        "specTokenPreserved": "var(--chart-series-info)",
        "legendBoxSquare": True,
    }
    assert payload["stagedReplacement"] == {
        "firstCommitted": True,
        "firstDestroyedAtCommit": 1,
        "firstSurvivesStaging": True,
        "secondCommitted": True,
        "secondDestroyedOnRepaint": 1,
        "secondSurvivesCommit": True,
        "repaintedLabel": "Second series",
        "repaintedSeries": "dark-series",
    }
    assert payload["disposal"]["activeDestroyed"] == 1
    assert (
        payload["disposal"]["chartCountAfterPostDisposeTheme"]
        == payload["disposal"]["chartCountBeforePostDisposeTheme"]
    )
