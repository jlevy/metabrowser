"""The Issues list says nothing of what it could not read, and offers to read it again.

``tests/dom/github-issues-unanswered-session.js`` runs the production ``/issues`` page and
Issues panel against a recorded server on a recorded clock, and
``cli-ui-github-issues-unanswered.tryscript.md`` pins its record. These tests hold the
record to what must be true however its details change: a list no answer has given is
neither counted nor said to be empty; a request with no answer, whichever it was and
however it got none, is said with a Retry; Retry leads to the list once the server
answers; nothing is asked of GitHub before a read is answered; every request has a
deadline; rows read for one filter are never shown under another whose read failed; Load
more that failed keeps the rows and is made again; clearing the saved data is no failure;
and a read that brought no answer is followed by another, each wait longer than the last up
to the bound ``operational-requests.js`` names, while somebody looks, and by no ask of
GitHub.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any, Final

import pytest

from tests.golden_harness import run_session

SESSION: Final = "github-issues-unanswered-session.js"
PLUGIN: Final = Path(__file__).parents[1] / "src/metabrowser/builtin_plugins/github"
VIEWS: Final = ("page", "panel")
FAULTS: Final = ("refused", "answered 500", "answered plugin_error", "never answered")
#: How a view says that the list it shows has nothing in it.
_CALLED_EMPTY: Final = re.compile(r"^No (?:open |closed )?issues(?: in this repository)?\.$")
_SENT: Final = re.compile(r"^ *([\d.]+) s (GET|POST) (\S+) (.+?)(?: \(no deadline\))? -> (.+)$")

type Scene = dict[str, Any]


@pytest.fixture(scope="module")
def first() -> dict[str, Any]:
    """The first read of the list brings no answer, and the reader presses Retry."""
    return run_session(SESSION)


@pytest.fixture(scope="module")
def held() -> dict[str, Any]:
    """A later request of the list's own brings no answer, or the saved data is cleared."""
    return run_session(SESSION, "held")


@pytest.fixture(scope="module")
def polls() -> dict[str, Any]:
    """How often the list reads again when a read brings no answer, and when it does not."""
    return run_session(SESSION, "polls")


def _constant_ms(module: str, name: str) -> int:
    source = (PLUGIN / module).read_text(encoding="utf-8")
    found = re.search(rf"^(?:export )?const {name} = ([\d_]+);", source, re.MULTILINE)
    assert found is not None, name
    return int(found[1])


def _scenes(value: object) -> Iterator[Scene]:
    """Every scene anywhere in *value*, each in the order its story tells it."""
    if isinstance(value, dict):
        if "asked" in value:
            yield value
        else:
            for inner in value.values():
                yield from _scenes(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _scenes(inner)


def _sent(scene: Scene) -> list[re.Match[str]]:
    found = [_SENT.match(line) for line in scene["asked"]]
    return [match for match in found if match]


def _says_a_failure(scene: Scene) -> bool:
    return bool(scene.get("notice")) and scene.get("retry") == "ready"


def test_the_stories_cover_both_views_and_every_fault(
    first: dict[str, Any], held: dict[str, Any]
) -> None:
    met = {(view, fault) for view in VIEWS for fault in FAULTS}
    told = [*first.values(), *(story for story in held.values() if isinstance(story, list))]
    by_fault = [story for story in told if "fault" in story[0]]
    assert len(by_fault) == 5
    for story in by_fault:
        assert {(entry["view"], entry["fault"]) for entry in story} == met


def test_a_list_nobody_has_is_neither_counted_nor_called_empty(
    first: dict[str, Any], held: dict[str, Any]
) -> None:
    empty = "a saved list holds no closed issues"
    for record in (first, {story: held[story] for story in held if story != empty}):
        for scene in _scenes(record):
            assert not _CALLED_EMPTY.match(scene.get("in_place_of_rows") or ""), scene
    for entry in held[empty]:
        called_empty = bool(_CALLED_EMPTY.match(entry["closed"]["in_place_of_rows"]))
        assert called_empty == (entry["github_counts"] == 0), entry
    # Until the server has given a list, no number stands for how many issues there are.
    for story in (*first.values(), held["the ask for a list that is not saved brings no answer"]):
        for entry in story:
            for scene in _scenes({key: entry[key] for key in entry if key != "at_last"}):
                assert not re.search(r"\d", scene.get("counts") or ""), scene
                assert "rows" not in scene


def test_a_request_with_no_answer_is_said_with_a_retry(
    first: dict[str, Any], held: dict[str, Any]
) -> None:
    for entry in first["the first read brings no answer"]:
        assert _says_a_failure(entry["failed"]), entry
        assert _says_a_failure(entry["failed_again"]), entry
    for story in (
        "the ask for a list that is not saved brings no answer",
        "the job for a list that is not saved cannot reach GitHub",
        "a reader's Refresh brings no answer",
        "Load more brings no answer",
    ):
        for entry in held[story]:
            assert _says_a_failure(entry["failed"]), entry
    for entry in held["a filter's read brings no answer"]:
        assert _says_a_failure(entry["closed"]), entry


def test_retry_leads_to_the_list_once_the_server_answers(first: dict[str, Any]) -> None:
    for entry in first["the first read brings no answer"]:
        pressed = _sent(entry["pressed"])
        assert [match[2] for match in pressed] == ["GET"], entry["pressed"]
        assert "rows" in entry["at_last"], entry
        assert not entry["at_last"].get("notice"), entry


def test_a_press_that_waits_for_its_answer_is_shown_waiting(first: dict[str, Any]) -> None:
    for entry in first["the first read brings no answer"]:
        waits = entry["fault"] == "never answered"
        assert entry["pressed"]["retry"] == ("waiting" if waits else "ready"), entry


def test_github_is_asked_nothing_before_a_read_is_answered(first: dict[str, Any]) -> None:
    for entry in first["the first read brings no answer"]:
        for name in ("opened", "failed", "pressed", "failed_again"):
            assert not [match for match in _sent(entry[name]) if match[2] == "POST"], entry
        # The read that is answered asks once, as the first read would have.
        asks = [match for match in _sent(entry["answered"]) if match[2] == "POST"]
        assert [match[4] for match in asks] == ["by itself"], entry


def test_every_request_has_a_deadline(first: dict[str, Any], held: dict[str, Any]) -> None:
    lines = [
        line for record in (first, held) for scene in _scenes(record) for line in scene["asked"]
    ]
    assert lines
    assert not [line for line in lines if "(no deadline)" in line]
    for entry in first["the first read brings no answer"]:
        given_up = [line for line in entry["failed"]["asked"] if "given up" in line]
        assert bool(given_up) == (entry["fault"] == "never answered"), entry


def test_a_failed_refresh_keeps_the_rows_and_says_so(held: dict[str, Any]) -> None:
    for entry in held["a reader's Refresh brings no answer"]:
        assert entry["failed"]["rows"] == entry["opened"]["rows"], entry
        assert entry["failed"]["counts"] == entry["opened"]["counts"], entry
        assert entry["failed"]["notice"].endswith("Showing the issues last loaded."), entry


def test_load_more_that_failed_keeps_the_rows_and_is_made_again(held: dict[str, Any]) -> None:
    """By the reader's Retry, and by the list itself once the server can answer."""
    for entry in held["Load more brings no answer"]:
        assert entry["failed"]["rows"] == entry["opened"]["rows"], entry
        assert entry["failed_again"]["rows"] == entry["pressed"]["rows"], entry
        for failed, mended in (("failed", "pressed"), ("failed_again", "at_last")):
            [missed] = _sent(entry[failed])
            assert " after #" in missed[4], entry
            assert [match[4] for match in _sent(entry[mended])] == [missed[4]], entry
            assert entry[failed]["counts"] == entry[mended]["counts"], entry
            assert not entry[mended].get("notice"), entry


def test_no_filter_shows_the_rows_of_another(held: dict[str, Any]) -> None:
    for entry in held["a filter's read brings no answer"]:
        assert "rows" not in entry["closed"], entry
        assert "last loaded" not in entry["closed"]["notice"], entry
        assert entry["open_again"]["rows"], entry
        assert not entry["open_again"].get("notice"), entry


def test_a_read_the_reader_replaced_is_no_failure(held: dict[str, Any]) -> None:
    for entry in held["another filter is chosen while Load more is on its way"]:
        assert any("given up" in line for line in entry["chosen"]["asked"]), entry
        assert not entry["chosen"].get("notice"), entry


def test_clearing_the_saved_data_is_no_failure(held: dict[str, Any]) -> None:
    for entry in held["the saved data is reset while a read is on its way"]:
        assert any("given up" in line for line in entry["reset"]["asked"]), entry
        for scene in (entry["reset"], entry["at_last"]):
            assert not scene.get("notice"), entry
        assert entry["at_last"]["rows"], entry


def test_a_list_cleared_out_of_sight_is_fetched_when_it_is_next_shown(
    held: dict[str, Any],
) -> None:
    story = held["the saved data is reset while the panel is not shown"]
    assert not _sent(story["reset"]), story
    assert [match[2] for match in _sent(story["shown"])] == ["GET", "POST"], story
    assert story["at_last"]["rows"], story


def test_a_poll_that_failed_is_followed_by_another(polls: dict[str, Any]) -> None:
    for entry in polls["one poll brings no answer while a job runs"]:
        assert _says_a_failure(entry["failed"]), entry
        assert entry["at_last"]["rows"], entry
        assert not entry["at_last"].get("notice"), entry
        sent = [*_sent(entry["failed"]), *_sent(entry["at_last"])]
        assert {match[2] for match in sent} == {"GET"}, entry


def test_a_server_that_cannot_answer_is_read_ever_less_often(polls: dict[str, Any]) -> None:
    widest_s = _constant_ms("operational-requests.js", "UNANSWERED_READ_MAX_MS") / 1000
    poll_s = _constant_ms("issues-panel.js", "POLL_INTERVAL_MS") / 1000
    for entry in polls["nothing is answered for five minutes"]:
        told = entry["while_it_cannot"]
        waits = [float(wait) for wait in told["seconds_between_them"].split()]
        assert len(waits) == told["reads"] - 1
        assert waits[0] > poll_s, entry
        assert all(earlier < later or later == widest_s for earlier, later in pairwise(waits))
        assert max(waits) == widest_s, entry
        assert told["asks"] == 0, entry
        # And it is read within that long of being able to answer.
        assert entry["at_last"]["rows"], entry
        assert not entry["at_last"].get("notice"), entry


def test_an_answered_refresh_ends_the_long_waits(polls: dict[str, Any]) -> None:
    for entry in polls["Refresh is pressed once the server can answer again"]:
        assert entry["at_last"]["rows"], entry
        assert not entry["at_last"].get("notice"), entry


def test_a_failed_poll_and_its_retry_keep_the_rows_loaded(polls: dict[str, Any]) -> None:
    for entry in polls["a poll brings no answer once more rows were loaded"]:
        assert _says_a_failure(entry["failed"]), entry
        assert not entry["pressed"].get("notice"), entry
        assert entry["grown"]["rows"] == entry["failed"]["rows"] == entry["pressed"]["rows"], entry


def test_retry_takes_the_place_of_the_lists_own_read(polls: dict[str, Any]) -> None:
    for entry in polls["Retry is pressed while the list reads again by itself"]:
        *_, waiting = _sent(entry["reading"])
        [pressed] = _sent(entry["pressed"])
        assert (waiting[5], pressed[4]) == ("never answered", waiting[4]), entry
        assert not entry["pressed"].get("notice"), entry


def test_no_poll_cuts_off_load_more(polls: dict[str, Any]) -> None:
    for entry in polls["Load more is not answered while a job runs"]:
        [more] = [match for match in _sent(entry["waited_for"]) if match[2] == "GET"]
        assert " after #" in more[4], entry
        assert not [line for line in entry["waited_for"]["asked"] if "given up" in line], entry
        assert _says_a_failure(entry["failed"]), entry
        again, *polled = _sent(entry["at_last"])
        assert again[4] == more[4], entry
        assert polled, entry
        assert not entry["at_last"].get("notice"), entry


def test_nothing_is_read_while_nobody_looks(polls: dict[str, Any]) -> None:
    for entry in polls["nothing is answered while nobody looks"]:
        assert entry["unseen"]["asked"] == [], entry
        assert [match[2] for match in _sent(entry["seen"])] == ["GET"], entry


def test_a_list_with_nothing_to_wait_for_sends_nothing(polls: dict[str, Any]) -> None:
    for entry in polls["a list with nothing to wait for"]:
        assert entry["an_hour_later"]["asked"] == [], entry
        assert entry["an_hour_later"]["rows"] == entry["opened"]["rows"], entry
