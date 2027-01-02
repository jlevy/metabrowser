"""Chrome evidence for Code summary loading, focus, themes, layout and retention."""

from __future__ import annotations

import json
import os
import shlex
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


def _metab_with_code_analysis_enabled(directory: Path) -> Path:
    """Write a launcher that opts into the in-progress Code Analysis plugin for Chrome tests."""
    snippet = (
        "import sys; "
        "from metabrowser.builtin_plugins.code_analysis import fdu_status; "
        'setattr(fdu_status, "CODE_ANALYSIS_ENABLED", True); '
        "from metabrowser.cli.entrypoint import main; "
        'sys.argv = ["metab", *sys.argv[1:]]; '
        "sys.exit(main())"
    )
    launcher = directory / "metab-code-analysis"
    launcher.write_text(
        f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -c {shlex.quote(snippet)} "$@"\n',
        encoding="utf-8",
    )
    launcher.chmod(0o755)
    return launcher


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _make_served_repo(root: Path) -> None:
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir(parents=True)
    (root / "vendor").mkdir(parents=True)
    (root / ".gitignore").write_text("vendor/\n", encoding="utf-8")
    (root / "README.md").write_text("# Demo Repository\n", encoding="utf-8")
    (root / "src" / "app.py").write_text("def main():\n    return 42\n", encoding="utf-8")
    (root / "vendor" / "dep.py").write_text("def dep():\n    return 0\n", encoding="utf-8")


def test_code_summary_lazy_loading_keyboard_themes_layout_and_retention_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    root = tmp_path / "served"
    _make_served_repo(root)
    state = tmp_path / "state"
    state.mkdir()
    env = {
        **os.environ,
        "PATH": f"{FIXTURE_FDU_DIR}{os.pathsep}{os.environ.get('PATH', '')}",
        "FAKE_FDU_STATUS": "ok",
        "CHROME_BIN": require_chrome(),
        "CHROME_PROFILES": str(chrome_profile),
    }
    env.pop("FAKE_FDU_RUN_ERROR", None)
    launcher = _metab_with_code_analysis_enabled(tmp_path)
    result = run_in_own_group(
        [require_node(), str(SESSION), str(launcher), str(root), str(_free_port()), str(state)],
        timeout_s=SESSION_TIMEOUT_S,
        env=env,
    )
    assert not result.timed_out, (
        f"session ran past {SESSION_TIMEOUT_S} s: {result.stderr or result.stdout}"
    )
    assert result.returncode == 0, result.stderr or result.stdout
    measured: dict[str, Any] = json.loads(result.stdout.strip().splitlines()[-1])

    assert measured["eagerLoaded"] == []
    assert measured["requestsBeforeOpen"] == 0
    assert measured["forbiddenLoaded"] == []
    assert measured["initiallyChecked"] is False
    assert "134" in measured["initial"]["summary"]
    assert "6 of 6" in measured["initial"]["coverage"]
    assert measured["initial"]["diagnosticsExpanded"] == "false"
    assert measured["initial"]["diagnosticsHidden"] is True
    assert measured["afterSpace"]["sameControl"] is True
    assert measured["afterSpace"]["focused"] is True
    assert measured["afterSpace"]["checked"] is True
    assert "145" in measured["afterSpace"]["summary"]
    assert measured["afterTab"]["diagnosticsFocused"] is True
    assert measured["diagnosticsOpened"] is True
    assert measured["retryFocused"] is True
    assert measured["recoveredFocus"] is True
    assert measured["retained"]["checked"] is True
    assert measured["retained"]["summary"] == measured["afterSpace"]["summary"]
    assert measured["retained"]["diagnosticsExpanded"] == "true"
    assert measured["requestsAfterRevisit"] == measured["beforeRevisit"]

    for theme in ("light", "dark"):
        assert measured[theme]["visible"] is True
        assert measured[theme]["color"] not in {"", "rgba(0, 0, 0, 0)"}
        assert measured[theme]["swatchColor"] == measured[theme]["expectedSwatchColor"]
    assert measured["light"]["color"] != measured["dark"]["color"]
    assert measured["light"]["swatchColor"] != measured["dark"]["swatchColor"]
    for layout in (measured["initial"], measured["narrow"]):
        assert layout["width"] > 250
        assert layout["width"] < layout["viewportWidth"]
        assert layout["overflow"] <= 1
        assert layout["clipped"] == 0
        assert layout["tables"] == 1
        assert len(layout["languageRows"]) == 2
        assert layout["visualizations"] == 0
        assert layout["interactiveLanguageRows"] == 0
        assert layout["fontSize"] == layout["bodyFontSize"]
    assert len(measured["initial"]["folders"]) == 1
    assert "src/" in measured["initial"]["folders"][0]
    assert len(measured["narrow"]["folders"]) == 2
    assert any("Other paths" in row for row in measured["narrow"]["folders"])
    assert [request["params"]["ignored"] for request in measured["requests"]] == [
        "exclude",
        "include",
    ]
    for request in measured["requests"]:
        assert request["route"] == "report"
        assert request["params"]["include_files"] == "0"
        assert request["params"]["size"] == "apparent"
        assert request["params"]["time"] == "modified"
