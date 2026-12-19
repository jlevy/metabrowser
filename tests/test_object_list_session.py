"""The shared object list host (`static/object-list.js`), held to its invariants.

tests/dom/object-list-session.js runs the production ES module against a lightweight DOM
stand-in, and `cli-ui-object-list.tryscript.md` pins its record. These tests assert the
behavioral invariants for windowing, Overview slices, keyboard contracts, disclosures,
automatic in-place live updates, skeleton timing, fallback views, and disposal.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "object-list-session.js"
SESSION_TIMEOUT_S = 30


@pytest.fixture(scope="module")
def steps() -> dict[str, dict[str, Any]]:
    require_node()
    result = subprocess.run(
        ["node", str(SESSION)],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return {step["step"]: step for step in json.loads(result.stdout)["steps"]}


def test_variable_window_protects_focused_and_current_rows(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["variable-height windowing protects focused and current rows"]
    assert step["totalHeight"] == 5070
    assert step["firstKept"] is True
    assert step["lastKept"] is True
    assert step["mountedCount"] < 20
    assert step["gapCount"] >= 2


def test_compact_overview_slice_is_unwindowed_and_bounded(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["compact unwindowed Overview slice honors limit and density"]
    assert step["renderedCount"] == 2
    assert step["hasCompactClass"] is True
    assert step["hasUnwindowedClass"] is True
    assert step["seenDensities"] == ["compact", "compact"]


def test_pane_keyboard_disclosure_sections_and_in_place_updates(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["pane keyboard contract, disclosure, sections, and in-place live update"]
    assert step["expandedAfterRight"] == ["pull-request\x001"]
    assert step["activationsAfterJ"] == 0
    assert step["activationsAfterEnter"] == [{"id": "2", "replace": False}]
    assert step["focusPreserved"] is True
    assert step["disclosurePreserved"] is True
    assert step["avatarNodePreserved"] is True
    # Three initial rows plus one newly prepended row; zero surviving rows recreated.
    assert step["imgCreations"] == 4
    assert step["sectionHeadings"] == ["Today", "Earlier"]


def test_nav_move_activation_single_logged_fallback_and_disposal(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["nav move activation, single-logged throwing-view fallback, and disposal"]
    assert step["moveActivations"] == [{"id": "11", "replace": True}]
    assert step["loggedErrorCount"] == 1
    assert step["fallbackHasTitle"] is True
    assert step["disposedContainerEmpty"] is True


def test_loading_skeleton_delay_and_scrolled_prepend_anchor(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["loading skeleton delay and scrolled live-prepend anchor preservation"]
    assert step["skeletonsImmediate"] == 0
    assert step["skeletonsAfterDelay"] == 5
    assert step["scrollTopAfterPrepend"] == 400
