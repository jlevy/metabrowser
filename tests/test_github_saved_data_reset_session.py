"""The page's one reset of saved GitHub data, across every surface, held to invariants.

tests/dom/github-saved-data-reset-session.js runs the production object store, GitHub
projections, folder notice painter, and the Pulls list, pull request page, and stack page
controllers against one recorded server, and `cli-ui-github-saved-data-reset.tryscript.md`
pins its record. These tests assert what must hold however the record's details change.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "github-saved-data-reset-session.js"
SESSION_TIMEOUT_S = 30
CLEAR = "POST /api/plugin/github/cache-clear"
NEWER = "Saved GitHub data was written by a newer version of Metabrowser."
FAILED = "Could not reset saved GitHub data."


@pytest.fixture(scope="module")
def steps() -> list[dict[str, Any]]:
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
    return json.loads(result.stdout)["steps"]


def clears(step: dict[str, Any]) -> int:
    return sum(line.startswith(CLEAR) for line in step["requests"])


def test_every_story_sends_one_clear_however_many_surfaces_press(
    steps: list[dict[str, Any]],
) -> None:
    assert [clears(step) for step in steps] == [1] * len(steps)


def test_a_clear_asks_every_surface_again_and_none_still_says_newer(
    steps: list[dict[str, Any]],
) -> None:
    first = steps[0]
    assert NEWER in json.dumps(first["before"])
    assert NEWER not in json.dumps(first["after"])
    asked = first["requests"][first["requests"].index(f"{CLEAR} {{}}") + 1 :]
    for route in (
        "repo-metadata-refresh",
        "activity-refresh",
        "contributors-refresh",
        "pulls-refresh",
        "pull-refresh",
        "stack?",
        "releases",
    ):
        assert any(route in line for line in asked), route
    # The refresh on its way before the clear is dropped, not shown.
    assert any(
        line.startswith("aborted POST /api/plugin/github/activity-refresh") for line in asked
    )
    assert first["releasesAfter"] == "current"
    started = steps[1]
    assert NEWER in json.dumps(started["duringClear"])
    assert NEWER in json.dumps(started["duringRefetch"])
    assert NEWER not in json.dumps(started["after"])
    assert sum("contributors-refresh" in line for line in started["requests"]) == 1
    assert sum("repo-metadata-refresh" in line for line in started["requests"]) == 1


def test_a_clear_that_fails_asks_nothing_and_says_only_the_fixed_sentence(
    steps: list[dict[str, Any]],
) -> None:
    for step in steps[2:4]:
        assert not any("-refresh" in line for line in step["requests"])
        after = step["after"]
        assert after["pulse"] == {"message": FAILED, "button": "Reset saved data"}
        assert after["pull"]["message"] == FAILED
        assert after["contributors"]["message"] == NEWER
        assert "SECRET" not in json.dumps(after)


def test_a_clear_never_answered_gives_the_button_back_at_its_deadline(
    steps: list[dict[str, Any]],
) -> None:
    lost = steps[4]
    assert lost["after"] == {"message": FAILED, "button": "Reset saved data"}
    assert not any("-refresh" in line for line in lost["requests"])
    # The next press sends a clear of its own, which recovers the view.
    assert clears(lost["again"]) == 1
    assert NEWER not in json.dumps(lost["again"]["look"])


def test_surfaces_that_went_hear_no_later_clear(steps: list[dict[str, Any]]) -> None:
    assert steps[5]["requests"] == [f"{CLEAR} {{}}"]
