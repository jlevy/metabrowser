"""A Pull requests page under a filter (``builtin_plugins/github/filtered-pulls.js``), held to
its invariants (mb-uuta).

``tests/dom/github-filtered-pulls-session.js`` drives the production module over a stand-in
for the list and its route, and ``tests/golden/cli-ui-github-filtered-pulls.tryscript.md``
pins its transcript. Its random walk judges what the page says against the catalog its rows
were read from; these tests hold the counts it keeps, and what single steps show that a
count cannot.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github.catalog_query import (
    _PULL_FILTERS_SINCE,
    _PULL_SORTS_SINCE,
)
from metabrowser.builtin_plugins.github.pull_catalog import MAX_WINDOW
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "github-filtered-pulls-session.js"
SESSION_TIMEOUT_S = 30


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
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
    return json.loads(result.stdout)


def _step(record: dict[str, Any], part: str, when: str) -> dict[str, Any]:
    (step,) = [step for step in record[part] if step["when"] == when]
    return step


def test_what_the_page_says_is_true_of_the_rows_it_read(record: dict[str, Any]) -> None:
    walk = record["walk"]
    assert walk["untrue"] == 0
    # And the walk went where each thing is said, so that none of it was true for want of a case.
    assert all(times > 0 for times in walk["said"].values()), walk["said"]


def test_a_read_that_fails_is_followed_by_none_at_once(record: dict[str, Any]) -> None:
    walk = record["walk"]
    assert walk["failed"] > 0
    assert walk["hasty"] == 0


def test_a_route_that_fails_is_told_the_same_in_whatever_form_it_comes(
    record: dict[str, Any],
) -> None:
    assert set(record["route_fails_alike"].values()) == {True}
    for when in (
        "the first read fails before the list is heard of",
        "the list moves twice, and the one read for it fails",
        "Load more fails",
    ):
        failed = _step(record, "route_fails", when)
        assert len(failed["asks"]) == 1
        assert failed["status"].startswith("The list could not be loaded.")


def test_a_failed_read_with_no_answer_does_not_fall_back_to_the_lists_empty_sentence(
    record: dict[str, Any],
) -> None:
    for when in (
        "the first read fails over an empty open list",
        "the open list is checked again",
    ):
        step = _step(record, "failed_over_empty_list", when)
        assert step["list"] == ""
        assert step["status"].startswith("The list could not be loaded.")


def test_a_read_has_a_cause_and_ends_with_the_lists_own_rows(record: dict[str, Any]) -> None:
    walk = record["walk"]
    assert walk["reads"] > walk["walks"]
    assert walk["unasked"] == 0
    assert walk["most_at_once"] == 1
    assert (walk["unended"], walk["behind"]) == (0, 0)


@pytest.mark.parametrize(
    ("part", "when"),
    [
        ("loading", "the list is checked and has not moved"),
        ("loading", "a check of a whole list"),
        # Answered before the list was, and by the list as it turns out to be.
        ("none", "a whole list that is current"),
        ("route_fails", "six checks of a list that does not move"),
        ("route_fails", "six checks after that"),
        ("route_fails", "six checks after Load more"),
        ("failed_over_empty_list", "the open list is checked again"),
        ("server_stops", "the list goes and comes with these rows still its own"),
        ("another_filter", "the same filter, drawn closer"),
    ],
)
def test_nothing_is_read_for_a_list_that_has_not_moved(
    record: dict[str, Any], part: str, when: str
) -> None:
    assert "asks" not in _step(record, part, when)


def test_a_list_that_moves_faster_than_a_read_does_not_hold_it_up(record: dict[str, Any]) -> None:
    # A read begun again for each page that lands would never end.
    assert len(_step(record, "loading", "two more pages land during one read")["asks"]) == 1


def test_a_read_that_failed_is_tried_again_when_the_server_is_back(record: dict[str, Any]) -> None:
    for part, when in (
        ("server_stops", "the list answers again"),
        ("server_stops", "the list is back"),
        # Even for rows that are the list's own, which are not all that was asked for.
        ("more", "the list goes, and comes back as it was"),
    ):
        assert len(_step(record, part, when)["asks"]) == 1


def test_an_answer_to_the_query_before_is_dropped(record: dict[str, Any]) -> None:
    waiting = _step(record, "another_filter", "and another filter before it answers")
    late = _step(record, "another_filter", "the milestone's answer comes too late")
    assert (late["header"], late["list"]) == (waiting["header"], waiting["list"])


def test_load_more_brings_its_rows_though_the_list_moves(record: dict[str, Any]) -> None:
    for when, rows in (
        ("the rows held, then the next hundred", 300),
        ("the list moves under a page, so all are read from the top", 600),
    ):
        brought = _step(record, "more", when)
        assert brought["list"].startswith(f"{rows} rows")
        assert "status" not in brought


def test_no_read_asks_for_more_rows_than_the_route_gives(record: dict[str, Any]) -> None:
    assert record["contract"]["most_rows_a_read"] == MAX_WINDOW


def test_each_field_an_earlier_version_may_lack_has_a_readers_words(record: dict[str, Any]) -> None:
    lacking = {name for name, _, _ in _PULL_FILTERS_SINCE} | set(_PULL_SORTS_SINCE)
    assert lacking <= set(record["contract"]["fields"])
