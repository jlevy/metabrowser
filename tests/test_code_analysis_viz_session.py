"""Browserless invariants for the Code Analysis Canvas2D visualization plates."""

from __future__ import annotations

from tests.golden_harness import run_session


def test_code_analysis_viz_session_invariants() -> None:
    out = run_session("code-analysis-viz-session.js")
    assert out["terrain"]["x_mode"] == "coupling"
    assert out["terrain"]["fallback_x_mode"] == "comments"
    assert out["terrain"]["total_points"] >= 5
    assert out["bowtie"]["has_cycle_ring"] is True
    assert out["bowtie"]["counts"]["cycle"] == 2
    assert len(out["bowtie"]["bedrock_upstream_blast"]) >= 1
    assert out["karyotype"]["tracks"] >= 1
    assert out["karyotype"]["default_symbols"] >= 1
    assert out["karyotype"]["symbol_hit"]["fragment"].startswith("L")
    assert out["keyboard_source"] == [
        {"p": "src/core.py", "opts": {"line": 15, "endLine": 40}},
        {"p": "src/util.py", "opts": {"source": True}},
        {"p": "src/app.py", "opts": {"source": True}},
        {"p": "src/core.py", "opts": {"source": True}},
        {"p": "docs/guide.md", "opts": {"source": True}},
    ]
    assert out["plate_host"]["suspended_backing"] == [0, 0]
    assert out["plate_host"]["resumed_backing"] == out["plate_host"]["active_backing"]
