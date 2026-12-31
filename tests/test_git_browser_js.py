"""Node-driven checks for the Git graph browser modules.

Both suites run under a ``vm`` sandbox with a fake DOM, matching the
pattern used by ``test_tree_expansion_js.py`` and
``test_file_fuzzy_match_js.py``. The layout suite is the important one:
the swimlane algorithm is a port, and a port that drifts is the failure
mode this whole file exists to catch.

The stylesheet check at the end covers the one graph rule whose
correctness lives in CSS cascade order rather than in either module.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from tests.required_tools import require_node

_DOM_DIR = Path(__file__).resolve().parent / "dom"
GIT_GRAPH_TEST_JS = _DOM_DIR / "git-graph-behavior.js"
GIT_HISTORY_WINDOW_TEST_JS = _DOM_DIR / "git-history-window-behavior.js"
GIT_PANEL_TEST_JS = _DOM_DIR / "git-panel-behavior.js"
GIT_SURFACE_RETENTION_TEST_JS = _DOM_DIR / "git-surface-retention-session.js"


def _run_node_suite(script: Path) -> None:
    require_node()
    result = subprocess.run(
        ["node", str(script)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, (
        f"{script.name} assertions failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert result.stdout.startswith("OK"), f"unexpected stdout: {result.stdout!r}"


def test_git_graph_layout_assertions_pass() -> None:
    _run_node_suite(GIT_GRAPH_TEST_JS)


def test_git_history_window_assertions_pass() -> None:
    _run_node_suite(GIT_HISTORY_WINDOW_TEST_JS)


def test_git_panel_behavior_assertions_pass() -> None:
    _run_node_suite(GIT_PANEL_TEST_JS)


def test_git_surface_retention_session_passes() -> None:
    _run_node_suite(GIT_SURFACE_RETENTION_TEST_JS)


def test_every_vertex_is_a_solid_dot() -> None:
    """Node shape carries no state, so no row state can change it.

    Hollow variants (a ring for HEAD, a ring around a dot for a merge)
    took their centre fill from the row background, which is how a node
    came to look different under hover and selection. Every vertex is
    one filled dot now: the fill is required at the drawing site, and no
    stylesheet rule may paint graph markers.
    """
    root = Path(__file__).resolve().parents[1]
    css = (root / "src/metabrowser/static/styles.css").read_text()
    assert ".git-graph-svg > circle" not in css, (
        "a rule filling graph markers reintroduces state-dependent node shapes"
    )
    graph = (root / "src/metabrowser/static/git-graph.js").read_text()
    assert "circle.style.fill = color;" in graph, "every vertex must be filled at the draw site"
    assert "if (color) {" not in graph, "an optional fill lets an unfilled vertex be drawn"


def test_delayed_git_loading_skeletons_combine_reveal_and_pulse() -> None:
    """Delayed skeletons and toolbar pending pills must keep mb-delayed-loading-reveal.

    `.git-history-skeleton` and `.tally-pending` both declare the `animation` shorthand
    after `.mb-delayed-loading`. Without combined rules, the pulse shorthand wipes out
    `mb-delayed-loading-reveal` and leaves `visibility: hidden` stuck forever.
    """
    root = Path(__file__).resolve().parents[1]
    css = (root / "src/metabrowser/static/styles.css").read_text()
    assert ".git-history-skeleton.mb-delayed-loading" in css
    assert ".git-history-skeleton-more.mb-delayed-loading" in css
    assert ".git-history-summary .tally-pending.mb-delayed-loading" in css
    block = css.split(".git-history-skeleton.mb-delayed-loading", 1)[1][:600]
    assert "mb-delayed-loading-reveal" in block
    assert "tally-pending-pulse" in block
    assert "prefers-reduced-motion: reduce" in block
