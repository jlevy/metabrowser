"""Compute key and value paint across the live structured file and Markdown routes."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_git, require_node
from tests.test_prose_faces_chrome import (
    SERVER_KILL_S,
    SERVER_START_TIMEOUT_S,
    SERVER_TERM_S,
    _free_port,
    _serving,
)

SESSION = Path(__file__).resolve().parent / "dom" / "structured-key-paint-chrome.mjs"
MEASUREMENT_BUDGET_S = 60
LIFECYCLE_S = (
    SERVER_START_TIMEOUT_S
    + MEASUREMENT_BUDGET_S
    + GROUP_STOP_S
    + SERVER_TERM_S
    + SERVER_KILL_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)

YAML = (
    '$schema: "example"\n'
    '$custom: "$schema"\n'
    'café: "café"\n'
    '"@context": true\n'
    'service: {"$schema":true,"@nested":12}\n'
    '"$quoted": true\n'
    "quantity: 12\n"
    'name: "ready"\n'
)
YAML_DIRECTIVES = "%YAML 1.2\n%TAG !m! tag:example.org,2026:\n---\n"
JSON = (
    '{\n  "$schema": "example",\n  "$custom": "$schema",\n  "$quoted": true,\n  "quantity": 12\n}\n'
)


def test_structured_key_paint_in_chrome(tmp_path: Path, chrome_profile: Path) -> None:
    chrome = require_chrome()
    root = tmp_path / "served"
    root.mkdir()
    git = [
        require_git(),
        "-C",
        str(root),
        "-c",
        "user.name=Fixture Author",
        "-c",
        "user.email=author@example.invalid",
        "-c",
        "commit.gpgsign=false",
    ]
    subprocess.run([*git, "init", "-qb", "main"], check=True)
    for value in ("earlier", "example"):
        state = "ready" if value == "example" else "waiting"
        (root / "settings.yml").write_text(
            YAML.replace("example", value).replace("ready", state), encoding="utf-8"
        )
        (root / "settings.json").write_text(JSON.replace("example", value), encoding="utf-8")
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", f"Set schema to {value}"], check=True)
    revision = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    (root / "guide.md").write_text(
        f"---\n{YAML}---\n# Examples\n\n```yaml\n{YAML_DIRECTIVES}{YAML}```\n\n```json\n{JSON}```\n",
        encoding="utf-8",
    )
    (root / "sample.html").write_text('<div title="example">Text</div>\n', encoding="utf-8")

    command = [
        str(Path(sys.executable).with_name("metab")),
        "serve",
        str(root),
        "--no-open",
        "--port",
        str(_free_port()),
        "--cache-dir",
        str(tmp_path / "cache"),
        "--config-dir",
        str(tmp_path / "config"),
    ]
    with _serving(command, os.environ.copy(), time.monotonic() + SERVER_START_TIMEOUT_S) as base:
        result = run_in_own_group(
            [require_node(), str(SESSION), base, revision],
            timeout_s=MEASUREMENT_BUDGET_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
    assert not result.timed_out, f"browser session timed out: {result.stderr}"
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout == "structured keys in both Chrome themes: passed\n"
