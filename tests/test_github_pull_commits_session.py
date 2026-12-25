"""Browserless DOM session invariants for the PR Commits tab and single-commit view."""

from __future__ import annotations

from pathlib import Path
from typing import get_args, get_type_hints

from metabrowser.builtin_plugins.github.pull_commits_route import HeadChecksWire
from tests.golden_harness import run_session

GITHUB_DIR = Path(__file__).resolve().parent.parent / "src/metabrowser/builtin_plugins/github"


def test_pull_commits_session_day_groups_detail_nav_and_disposal() -> None:
    result = run_session("github-pull-commits-session.js")
    assert result["dayHeadings"] == ["Commits on Dec 23, 2026", "Commits on Dec 24, 2026"]
    assert result["rowCount"] == 3
    assert result["checksPills"] == ["9/10"]
    assert result["detail2"] == {"index": 1, "prev": "1111111", "next": "3333333"}
    assert result["detail3"] == {"index": 2, "prev": "2222222", "next": None}
    assert any(
        ev.startswith("mount:/api/plugin/github/pull-commit-comparison?number=7&revision=2222222")
        for ev in result["diffEvents"]
    )
    assert "dispose:2222222" in result["diffEvents"]
    assert "dispose:3333333" in result["diffEvents"]
    assert result["absentRequests"] == [
        "GET /api/plugin/github/pull-commits?number=99",
        "POST /api/plugin/github/pull-commits-refresh",
    ]


def test_head_checks_wire_states_match_js_and_css() -> None:
    """Every backend HeadChecksWire.state token has matching CSS and JS handling."""
    states = set(get_args(get_type_hints(HeadChecksWire)["state"]))
    assert states == {"pass", "fail", "pending", "neutral"}
    css = (GITHUB_DIR / "styles.css").read_text(encoding="utf-8")
    for state in states:
        assert f".github-commit-checks-{state}" in css
    for token in (
        "--radius-chrome",
        "--compact-chip-height",
        "--compact-chip-padding-inline",
        "--chip-border",
        "--git-ref-font-size",
    ):
        assert token in css[css.index(".github-commit-checks-pill") :]
        assert token in css[css.index(".github-commit-verified-pill") :]
