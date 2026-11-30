"""The GUI demo's scenarios and target map are valid SoftSchema artifacts.

The Node loader checks them against the zod model; this checks the same files against the
committed JSON Schemas with the Python ``softschema`` engine, so both engines accept every
file. ``tests/test_gui_demo_js.py`` runs the Node side, including the check that the
committed schemas match the model (``explorations/gui-demo/core/scenario-schema.mjs``).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCENARIOS = Path(__file__).resolve().parents[1] / "explorations" / "gui-demo" / "scenarios"
SOFTSCHEMA = Path(sys.executable).parent / "softschema"
ARTIFACTS = sorted([*SCENARIOS.glob("*.md"), SCENARIOS / "targets.yaml"])
ARTIFACTS = [path for path in ARTIFACTS if path.name != "README.md"]


def run(command: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SOFTSCHEMA), command, *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_there_are_artifacts() -> None:
    assert len(ARTIFACTS) >= 3


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda path: path.name)
def test_artifact_validates_structurally(path: Path) -> None:
    result = run("validate", str(path), "--require", "structural")
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["structural"]["execution"] == "completed"


@pytest.mark.parametrize("path", ARTIFACTS, ids=lambda path: path.name)
def test_artifact_needs_no_repair(path: Path) -> None:
    result = run("repair", "--check", str(path))
    assert result.returncode == 0, result.stdout + result.stderr


def test_an_undeclared_field_is_refused(tmp_path: Path) -> None:
    for name in ("scenario.schema.yaml", "targets.schema.yaml", "targets.yaml"):
        (tmp_path / name).write_text((SCENARIOS / name).read_text())
    text = (SCENARIOS / "transitions.md").read_text()
    bad = tmp_path / "bad.md"
    bad.write_text(text.replace("  lead_in:", "  speed: 3\n  lead_in:", 1))
    result = run("validate", str(bad), "--require", "structural")
    assert result.returncode == 1, result.stdout
    assert "undeclared_property" in result.stdout
