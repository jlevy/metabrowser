"""Browserless invariant tests for the Code Analysis Complexity Contours panel."""

from __future__ import annotations

from tests.golden_harness import run_session


def test_complexity_contours_session_invariants() -> None:
    out = run_session("code-analysis-contours-session.js")
    assert out["y_axes"]["mass_omitted_unmeasured"] == 1
    assert out["y_axes"]["non_git_churn_fallback"] == "mass"
    assert out["y_axes"]["depth_plotted"] > out["y_axes"]["mass_plotted"]
    assert out["annotations"]["badge_hit_type"] == "annotation"
    assert out["annotations"]["note_cards_rendered"] >= 1
    assert out["color_parity"]["python_matches_registry"] is True
    assert out["lifecycle"]["suspended_zero"] is True
    assert out["lifecycle"]["resumed_nonzero"] is True
