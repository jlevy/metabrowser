"""Browserless session test and route recorder for the Code Analysis folder tab."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.code_analysis import fdu_status as fdu_status_mod
from metabrowser.builtin_plugins.code_analysis.cache import forget_code_analysis_caches
from metabrowser.builtin_plugins.code_analysis.fdu_status import forget_fdu_status
from metabrowser.paths_safe import _set_root_dir
from metabrowser.plugin_loader.discovery import discover_plugins
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from tests.golden_harness import check_recording, run_session

TRANSCRIPT = "cli-ui-code-analysis.tryscript.md"
RECORDING = "code-analysis-responses.json"
GRAPH_RECORDING = "code-analysis-graph-responses.json"
_FIXTURE_FDU_DIR = Path(__file__).parent / "fixtures" / "fdu-status"


def _record_answers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    root = tmp_path / "coderoot"
    (root / "src").mkdir(parents=True)
    (root / "vendor").mkdir(parents=True)
    (root / ".gitignore").write_text("vendor/\n", encoding="utf-8")
    (root / "README.md").write_text("# Demo\n", encoding="utf-8")
    (root / "src" / "app.py").write_text("def main():\n    pass\n", encoding="utf-8")
    (root / "vendor" / "dep.py").write_text("def dep():\n    pass\n", encoding="utf-8")

    monkeypatch.setattr(fdu_status_mod, "CODE_ANALYSIS_ENABLED", True)
    monkeypatch.setenv("PATH", f"{_FIXTURE_FDU_DIR}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_FDU_STATUS", "ok")
    monkeypatch.delenv("FAKE_FDU_RUN_ERROR", raising=False)
    forget_fdu_status()
    forget_code_analysis_caches()

    _set_root_dir(root)
    result = discover_plugins()
    assert result.errors == []
    app = Starlette(routes=build_plugin_routes(result.plugins))
    with TestClient(app) as client:
        params = {"size": "apparent", "time": "modified", "include_files": "0"}
        rep_exclude = client.get(
            "/api/plugin/code-analysis/report", params={**params, "ignored": "exclude"}
        ).json()
        rep_include = client.get(
            "/api/plugin/code-analysis/report", params={**params, "ignored": "include"}
        ).json()
        graph_exclude = client.get(
            "/api/plugin/code-analysis/graph", params={"ignored": "exclude"}
        ).json()
        graph_include = client.get(
            "/api/plugin/code-analysis/graph", params={"ignored": "include"}
        ).json()
        history = client.get("/api/plugin/code-analysis/history").json()
        status_ok = client.get("/api/plugin/code-analysis/status").json()
        # Normalize fixture fdu_path so recording stays machine-independent.
        status_ok["fdu_path"] = "/fixtures/fdu-status/fdu"
        return {
            "report_exclude": rep_exclude,
            "report_include": rep_include,
            "graph_exclude": graph_exclude,
            "graph_include": graph_include,
            "history": history,
            "status": status_ok,
        }


def test_recorded_answers_match_code_analysis_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _record_answers(tmp_path, monkeypatch)
    assert recorded["report_exclude"]["request"]["ignored"] == "exclude"
    assert recorded["report_include"]["request"]["ignored"] == "include"
    assert recorded["graph_exclude"]["totals"]["cycles"] == 1
    assert recorded["history"]["git_available"] is False
    check_recording(
        RECORDING,
        {
            "report_exclude": recorded["report_exclude"],
            "report_include": recorded["report_include"],
            "status": recorded["status"],
        },
        transcript=TRANSCRIPT,
    )
    check_recording(
        GRAPH_RECORDING,
        {
            "graph_exclude": recorded["graph_exclude"],
            "graph_include": recorded["graph_include"],
            "history": recorded["history"],
        },
        transcript=TRANSCRIPT,
    )


def test_code_analysis_view_session_invariants() -> None:
    out = run_session("code-analysis-view-session.js")
    assert out["default_ignored"] == "exclude"
    assert out["excluded"]["totals"] == {"label": "Total", "cells": ["134", "13", "21", "100.0%"]}
    assert out["included"]["totals"] == {"label": "Total", "cells": ["145", "13", "21", "100.0%"]}
    assert out["edge_cases"]["unknown_code_lines"] is None
    assert out["edge_cases"]["empty_code_lines"] == 0
    assert out["edge_cases"]["unsupported_code_lines"] is None
    assert out["canvas_runtime"]["oklch_hue_preserved"] is True
    assert out["canvas_runtime"]["motion_suspended_zero"] is True
    assert out["cycle_inspector"]["scc_count"] == 1
    assert out["cycle_inspector"]["loop"] == ["src/a.py", "src/b.py", "src/a.py"]
    nav = out["navigation_and_tallies"]
    assert nav["max_concurrent_streams"] <= 2
    assert nav["history_waited_for_report"] is True
    assert nav["report_tally_upgraded_in_place"] == "40 of 100 files analyzed"
    assert nav["contours_tally_upgraded_in_place"] == "120 of 200 files graphed"
    assert nav["hotspots_tally_upgraded_in_place"] == "120 of 200 files graphed"
    assert nav["river_tally_upgraded_in_place"] == "420 of 861 commits scanned"
    assert nav["tallies_cleared_on_completion"] is True
    assert nav["suspend_aborts_in_flight"] is True
    assert nav["resume_reattaches_non_fresh"] is True
    assert nav["settled_resume_zero_requests"] is True
    assert nav["inventory_change_skips_history"] is True
    assert nav["folder_switch_non_fresh"] is True
    assert nav["same_folder_refresh_fresh"] is True
    assert nav["subfolder_preserves_code_fragment"] == {
        "path": "src",
        "fragment": "code",
        "viewId": "code",
    }
    cpp_gate = out["cpp_capability_gating"]
    assert cpp_gate["fdu_081_cpp_filterable"] is False
    assert cpp_gate["fdu_081_cpp_requests_sent"] == 0
    assert cpp_gate["fdu_v2_cpp_filterable"] is True
    assert cpp_gate["fdu_v2_cpp_lang_param"] == "c,cpp"
    assert all(out["lifecycle"].values())
