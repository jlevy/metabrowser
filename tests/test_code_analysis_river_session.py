"""Browserless invariant tests for the Code Analysis Code River panel."""

from __future__ import annotations

from tests.golden_harness import run_session


def test_code_river_session_invariants() -> None:
    out = run_session("code-analysis-river-session.js")
    assert out["layout_modes"]["stacked_zero_base"] == 0
    assert out["layout_modes"]["normalized_top"] == 1
    assert out["layout_modes"]["wiggle_reduces_energy"] is True
    assert out["pull_requests"]["cap_250_count"] == 250
    assert out["pull_requests"]["pinned_retained"] is True
    assert out["pull_requests"]["high_density_rendered"] == 1200
    assert out["playhead_coupling"]["non_git_playhead_hidden"] is True
    assert out["playhead_coupling"]["git_playhead_visible"] is True
    assert out["playhead_coupling"]["midpoint_cutoff_ts"] == 1705000000
    assert out["playhead_coupling"]["reset_cutoff_null"] is True
    assert all(out["lifecycle"].values())
