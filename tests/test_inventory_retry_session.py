"""The retry an inventory route's 503 asks for, run browserlessly.

``tests/dom/inventory-retry-session.js`` runs ``static/inventory-retry.js`` through the
SDK's ``fetchInventory`` (``static/plugin-sdk.js``), with app.js's ``loadTree`` extracted
verbatim and the SDK's ``watchRollup``, against a server that answers from each scenario's
script and a clock that moves only when a step says so.
``tests/golden/cli-ui-inventory-retry.tryscript.md`` pins its transcript; these tests hold
the properties the policy promises whatever its constants are: a request is asked again a
bounded number of times, no wait outlasts the longest, an answer with no ``Retry-After``
stands at once, and a retry ended by its view leaves nothing behind. The server double's
answers are the server's own: each is the `InventoryOutcome` of its code and hint, for
all three codes, and a root left failed ends the progress poll with its 200.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from metabrowser.inventory_engine.contract import InventoryClosedError
from metabrowser.inventory_engine.coordinator import InventoryNotOpenError
from metabrowser.inventory_moved import (
    INVENTORY_RETRY_AFTER_S,
    InventoryOutcome,
    InventoryOutcomeCode,
    inventory_outcome,
)
from tests.golden_harness import run_session

Step = dict[str, Any]

MOVED_RUNS_OUT = "every attempt is used, and the last answer stands with the server's sentence"
CLAMPED = "a root left failed says so at once, and a long Retry-After is clamped"
NO_RETRY_AFTER = "an answer with no Retry-After stands at once"
NEWER_LOAD = "a newer load ends the older one's wait"
REQUEST_SIGNAL = "the request's own signal ends its retries"
SUPERSEDED = "a load ended before its 503 arrives never waits"
PASS_THROUGH = "answers that are not the inventory's pass through"
BUSY = "a provider being replaced says the index is busy"
TREE_RUNS_OUT = "the Files tree whose retries run out shows the server's sentence"
NEWER_TREE_LOAD = "a newer Files tree load ends the older one's retries"
FOLDER_DISPOSED = "a folder view's totals stop retrying when the view is disposed"
FAILED_ROOT_PROGRESS = "a root left failed ends the progress poll and shows no scan"

TIMER = re.compile(r"^timer: (\d+) ms$")
GET = re.compile(r"^GET (\S+)")
ANSWER = re.compile(r"^503 (\w+), (?:Retry-After (\d+)|no Retry-After)$")


@pytest.fixture(scope="module")
def transcript() -> dict[str, Any]:
    return run_session("inventory-retry-session.js")


@pytest.fixture(scope="module")
def scenarios(transcript: dict[str, Any]) -> dict[str, list[Step]]:
    return {scenario["scenario"]: scenario["steps"] for scenario in transcript["scenarios"]}


@pytest.fixture(scope="module")
def limits(transcript: dict[str, Any]) -> dict[str, int]:
    return transcript["limits"]


def _lines(steps: list[Step]) -> list[str]:
    return [line for step in steps for line in step["did"]]


def _gets(lines: list[str]) -> list[str]:
    return [match.group(1) for line in lines if (match := GET.match(line))]


def _waits(lines: list[str]) -> list[int]:
    return [int(match.group(1)) for line in lines if (match := TIMER.match(line))]


def test_no_request_is_asked_again_more_than_the_bound(
    scenarios: dict[str, list[Step]], limits: dict[str, int]
) -> None:
    for name, steps in scenarios.items():
        gets = _gets(_lines(steps))
        for route in set(gets):
            assert gets.count(route) <= 1 + limits["maxAttempts"], (name, route)
    runs_out = _lines(scenarios[MOVED_RUNS_OUT])
    assert len(_gets(runs_out)) == 1 + limits["maxAttempts"]
    assert any("answered 503, its retries ended" in line for line in runs_out)


def test_no_wait_outlasts_the_longest_and_a_longer_hint_is_clamped_to_it(
    scenarios: dict[str, list[Step]], limits: dict[str, int]
) -> None:
    waits = [wait for steps in scenarios.values() for wait in _waits(_lines(steps))]
    assert waits, "the session waited nowhere"
    assert max(waits) <= limits["maxWaitMs"]
    # The clamped scenario's server asks for longer than the longest wait.
    first = scenarios[CLAMPED][0]
    hint = re.search(r"Retry-After (\d+)", first["did"][0])
    assert hint is not None and int(hint.group(1)) * 1000 > limits["maxWaitMs"]
    assert _waits(first["did"]) == [limits["maxWaitMs"]]


def test_an_answer_with_no_retry_after_stands_at_once(scenarios: dict[str, list[Step]]) -> None:
    (only,) = scenarios[NO_RETRY_AFTER]
    assert len(_gets(only["did"])) == 1
    assert _waits(only["did"]) == []
    assert any("its retries ended" in line for line in only["did"])
    assert only["after"] == {"status": [], "timers": []}


@pytest.mark.parametrize("scenario", [NEWER_LOAD, REQUEST_SIGNAL, FOLDER_DISPOSED])
def test_a_retry_its_view_ends_leaves_nothing_behind(
    scenarios: dict[str, list[Step]], scenario: str
) -> None:
    steps = scenarios[scenario]
    ended = next(index for index, step in enumerate(steps) if "timer: cleared" in step["did"])
    assert steps[ended]["after"] == {"status": [], "timers": []}
    assert not any("answered" in line for line in steps[ended]["did"])
    assert _gets(_lines(steps[ended:])) == [], "nothing is asked once the retry has ended"


def test_a_load_ended_before_its_answer_never_waits(scenarios: dict[str, list[Step]]) -> None:
    lines = _lines(scenarios[SUPERSEDED])
    assert _waits(lines) == []
    assert lines[-1] == "tree: rejected, AbortError"


def test_only_a_503_loads_the_retry_and_any_other_answer_stands_as_it_came(
    scenarios: dict[str, list[Step]],
) -> None:
    not_503, other_503 = scenarios[PASS_THROUGH]
    assert not any(line.startswith("loaded") for line in not_503["did"])
    lines = _lines(scenarios[PASS_THROUGH])
    assert _waits(lines) == []
    assert not any("its retries ended" in line for line in lines)
    assert other_503["after"]["status"] == []


def test_a_transient_answer_says_nothing_until_a_retry_has_not_answered(
    scenarios: dict[str, list[Step]],
) -> None:
    first, *later = scenarios[BUSY]
    assert first["after"]["status"] == []
    assert later[0]["after"]["status"], "a wait after an unanswered retry says so"
    # A root left failed says so from its first wait.
    assert scenarios[CLAMPED][0]["after"]["status"]


def test_every_scenario_ends_with_no_status_and_no_timer(
    scenarios: dict[str, list[Step]],
) -> None:
    for name, steps in scenarios.items():
        assert steps[-1]["after"] == {"status": [], "timers": []}, name


def test_every_answer_the_double_gives_is_the_servers(
    transcript: dict[str, Any], scenarios: dict[str, list[Step]]
) -> None:
    """Each 503 the double gave is `InventoryOutcome`'s body and header for its code and hint.

    Every code the server answers is among them, and so is the answer with no hint.
    """

    answers: dict[str, dict[str, Any]] = transcript["answers"]
    outcomes: list[InventoryOutcome] = []
    for described, given in answers.items():
        match = ANSWER.match(described)
        assert match is not None, described
        code, hint = match.groups()
        outcome = InventoryOutcome(InventoryOutcomeCode(code), None if hint is None else int(hint))
        assert given["body"] == outcome.payload(), described
        assert given["Retry-After"] == outcome.headers().get("Retry-After"), described
        outcomes.append(outcome)
    assert {outcome.code for outcome in outcomes} == set(InventoryOutcomeCode)
    # The answer that stands at once is the server's for an inventory nothing reopens.
    terminal = {
        inventory_outcome(InventoryClosedError()),
        inventory_outcome(InventoryNotOpenError()),
    }
    assert terminal == {InventoryOutcome(InventoryOutcomeCode.UNAVAILABLE, None)}
    assert terminal <= set(outcomes)
    (only,) = scenarios[NO_RETRY_AFTER]
    assert "503 inventory_unavailable, no Retry-After" in only["did"][0]


def test_the_files_panel_says_what_the_server_said(scenarios: dict[str, list[Step]]) -> None:
    """The fixture's sentences are the server's, so the panel shows the real answer."""

    lines = _lines(scenarios[TREE_RUNS_OUT])
    (panel,) = [line for line in lines if line.startswith("#tree-content: ")]
    moved = InventoryOutcome(InventoryOutcomeCode.VERSION_MOVED, INVENTORY_RETRY_AFTER_S)
    assert f">{moved.payload()['error']}. Reload the page to try again.<" in panel


def test_a_failed_root_ends_the_progress_poll_and_shows_no_scan(
    scenarios: dict[str, list[Step]],
) -> None:
    """A root left failed answers progress with a 200: the poll stops, and its row goes."""

    reopening, failed, *later = scenarios[FAILED_ROOT_PROGRESS]
    assert "#index-progress: shown, “Scanning…”" in reopening["did"]
    assert reopening["after"]["timers"], "the poll runs while the root is reopened"
    assert "GET /api/index/progress → 200" in failed["did"]
    assert "#index-progress: hidden" in failed["did"]
    assert "interval: cleared" in failed["did"]
    assert not any(line.startswith("loaded inventory-retry.js") for line in failed["did"])
    assert failed["after"] == {"status": [], "timers": []}
    assert _gets(_lines(later)) == [], "the poll asks nothing once the root is failed"


def test_a_newer_tree_load_paints_and_the_older_paints_nothing(
    scenarios: dict[str, list[Step]],
) -> None:
    lines = _lines(scenarios[NEWER_TREE_LOAD])
    assert [line for line in lines if line.startswith("tree: painted")] == [
        "tree: painted notes.md"
    ]
    assert not any(line.startswith("#tree-content") for line in lines)
    assert "first load: settled" in lines
