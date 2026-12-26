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


def test_an_automatic_refresh_the_clear_aborts_takes_its_in_flight_count_with_it(
    steps: list[dict[str, Any]],
) -> None:
    step = next(step for step in steps if step["step"].startswith("an automatic refresh"))
    automatic = [line for line in step["asked"] if line.endswith("-refresh {}")]
    assert len(automatic) == len(step["seen"])
    for line in automatic:
        assert f"aborted {line}" in step["requests"]
    in_flight = {"freshness": "refreshing", "work": "in_flight"}
    settled = {"freshness": "current", "work": "idle"}
    for name, seen in step["seen"].items():
        assert step["tracked"][name] == step["during"][name] == in_flight
        # In flight until the restarted refresh answers, and settled once it has, with no
        # paint between: the aborted request's count neither outlives it nor ends it early.
        assert seen[:-1] and all(entry == in_flight for entry in seen[:-1])
        assert seen[-1] == step["after"][name] == settled


def test_a_clear_under_a_hold_leaves_every_surface_with_data_or_the_hold(
    steps: list[dict[str, Any]],
) -> None:
    held = [step for step in steps if step["step"].startswith("a clear under a")]
    assert len(held) == 2
    for step in held:
        for name, surface in step["after"].items():
            # Nothing is on its way, so no surface shows a skeleton.
            assert surface["work"] != "in_flight", name
            if surface["work"] == "held":
                assert surface["notice"] == {"message": step["holdText"], "button": "Retry"}
                # Its Retry is the painter's button: it asks once, and the hold is said again.
                press = step["retried"][name]
                assert len(press["requests"]) == 1
                assert press["after"] == surface["notice"]
            else:
                assert surface == {"notice": None, "work": "idle", "state": "current"}, name
        assert set(step["retried"]) == {
            name for name, surface in step["after"].items() if surface["work"] == "held"
        }
        assert "2026-09-17T13:00:00Z" not in json.dumps(step["after"])
    # A rate limit holds even the restart's own retry, so every surface says it.
    rate = next(step for step in held if "rate_limit" in step["step"])
    assert {surface["work"] for surface in rate["after"].values()} == {"held"}


def test_a_restarted_projection_never_answered_lets_the_reset_answer_at_its_deadline(
    steps: list[dict[str, Any]],
) -> None:
    step = next(step for step in steps if step["step"].startswith("a restarted projection"))
    waiting, after, again = step["waiting"], step["after"], step["again"]
    restart = 'POST /api/plugin/github/repo-metadata-refresh {"retry":true}'
    # While the restarted request stands the reset is running, and the button it holds
    # with it: nothing says yet whether the data was cleared.
    assert (waiting["cleared"], waiting["work"]) == ("not yet", "in_flight")
    assert waiting["look"]["button"] != "Reset saved data"
    # At that request's deadline it is given up. The reset answers that the data was
    # cleared, and the surface says a failure with its button back, not work without end.
    assert step["requests"][-2:] == [restart, f"aborted {restart}"]
    assert (after["cleared"], after["work"]) == (True, "failed")
    assert after["look"]["button"] == "Reset saved data"
    # The next press is sent and answered, and the view recovers.
    assert again["requests"] == [f"{CLEAR} {{}}", restart]
    assert (again["work"], again["look"]) == ("idle", None)
