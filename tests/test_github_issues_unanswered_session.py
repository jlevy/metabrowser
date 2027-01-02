"""The Issues list says nothing of what it could not read, and offers to read it again.

``tests/dom/github-issues-unanswered-session.js`` runs the production ``/issues`` page and
Issues panel against a recorded server on a recorded clock, and
``cli-ui-github-issues-unanswered.tryscript.md`` and
``cli-ui-github-issues-again.tryscript.md`` pin its record. These tests hold the
record to what must be true however its details change: a list no answer has given is
neither counted nor said to be empty; a filter's matches among issues not all saved are a
lower bound; a request with no answer, whichever it was and however it got none, is said
with a Retry; Retry leads to the list once the server answers; nothing is asked of GitHub
before a read is answered; every request has a deadline; rows read for one filter are never
shown under another whose read failed, whatever else is answered before it is; Load more
that failed keeps the rows and is made again, an ask answered meanwhile or not; a job is
not taken to run once a read has failed; clearing the saved data is no failure;
a read that brought no answer is followed by another, each wait longer than the last up to
the bound ``operational-requests.js`` names, while somebody looks, and by no ask of GitHub;
an answer that arrives late undoes nothing a later one brought; and a refresh that failed is
asked for again once a window, never sooner because something ended, unless asking again
would not mend it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any, Final

import pytest

from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S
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
def meanwhile() -> dict[str, Any]:
    """A read brings no answer, and then an ask of the list's own is answered or fails."""
    return run_session(SESSION, "meanwhile")


@pytest.fixture(scope="module")
def polls() -> dict[str, Any]:
    """How often the list reads again when a read brings no answer, and when it does not."""
    return run_session(SESSION, "polls")


@pytest.fixture(scope="module")
def asks() -> dict[str, Any]:
    """What the list asks GitHub for by itself, once an ask has brought it nothing."""
    return run_session(SESSION, "asks")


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


def _asked_at(scene: Scene) -> list[float]:
    """The second each ask of a long wait was sent."""
    return [float(second) for second in scene["asks_at_s"].split()]


def _says_a_failure(scene: Scene) -> bool:
    if bool(scene.get("notice")) and scene.get("retry") == "ready":
        return True
    # Tier 1 Two-Tier Error UX Grammar: ambient connectivity failures over cached rows
    # surface via Cloud Status (`registerHealthProvider("github-issues", ...)`) instead of
    # an inline error banner, matching `pulls-panel.js`.
    return bool(scene.get("rows")) and bool(scene.get("health"))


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
                assert not re.search(r"\d", scene.get("tabs") or ""), scene
                assert "rows" not in scene


def test_a_filter_says_that_none_match_only_of_every_issue_github_counts(
    held: dict[str, Any],
) -> None:
    # What matches among the saved issues is all that matches once they are every one of
    # the state; until then a count of matches is a lower bound, and none is no count.
    met: set[tuple[bool, bool]] = set()
    for entry in held["a filter over closed issues not all saved"]:
        scene, whole = entry["chosen"], entry["saved"] == entry["github_counts"]
        said, shown = scene.get("in_place_of_rows") or "", "rows" in scene
        met.add((whole, shown))
        assert said.startswith("No issues match") == (whole and not shown), entry
        assert ("saved yet" in said) == (entry["saved"] == 0), entry
        counted = re.fullmatch(r"(\d+)(\+?) matching issues?", scene.get("counts") or "")
        if whole:
            assert counted and not counted[2], entry
        elif shown:
            assert counted and counted[2] and int(counted[1]) > 0, entry
        else:
            assert "counts" not in scene, entry
    assert met == {(True, False), (False, False), (False, True)}


def test_loading_rows_are_drawn_beside_a_failure_only_while_retry_waits(
    first: dict[str, Any],
    held: dict[str, Any],
    meanwhile: dict[str, Any],
    polls: dict[str, Any],
    asks: dict[str, Any],
) -> None:
    # Loading rows say that a request is on its way: one that failed has ended the wait.
    records = (first, held, meanwhile, polls, asks)
    scenes = [scene for record in records for scene in _scenes(record)]
    for scene in scenes:
        if scene.get("loading_rows") and "notice" in scene:
            assert scene.get("retry") == "waiting", scene
    assert any(scene.get("loading_rows") for scene in scenes)
    pages = [entry for entry in first["the first read brings no answer"] if entry["view"] == "page"]
    assert pages and all(_says_a_failure(entry["failed"]) for entry in pages)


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


def test_a_job_is_not_taken_to_run_once_a_read_has_failed(meanwhile: dict[str, Any]) -> None:
    """What the answer before the failure said of it is not known now, so Retry is ready."""
    story = meanwhile["a poll and then the reader's Refresh bring no answer while a job runs"]
    assert {entry["view"] for entry in story} == set(VIEWS)
    for entry in story:
        assert _says_a_failure(entry["polled"]), entry
        assert [match[2] for match in _sent(entry["failed"])] == ["POST"], entry
        assert _says_a_failure(entry["failed"]), entry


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
        count_key = "tabs" if entry["view"] == "page" else "counts"
        assert entry["failed"][count_key] == entry["opened"][count_key], entry
        assert entry["failed"].get("counts") == entry["opened"].get("counts"), entry
        assert entry["failed"]["notice"].endswith("Showing the issues last loaded."), entry


def test_load_more_that_failed_keeps_the_rows_and_is_made_again(held: dict[str, Any]) -> None:
    """By the reader's Retry, and by the list itself once the server can answer."""
    for entry in held["Load more brings no answer"]:
        assert entry["failed"]["rows"] == entry["opened"]["rows"], entry
        assert entry["failed_again"]["rows"] == entry["pressed"]["rows"], entry
        count_key = "tabs" if entry["view"] == "page" else "counts"
        for failed, mended in (("failed", "pressed"), ("failed_again", "at_last")):
            [missed] = _sent(entry[failed])
            assert " after #" in missed[4], entry
            assert [match[4] for match in _sent(entry[mended])] == [missed[4]], entry
            assert entry[failed][count_key] == entry[mended][count_key], entry
            assert entry[failed].get("counts") == entry[mended].get("counts"), entry
            assert not entry[mended].get("notice"), entry


def test_load_more_that_failed_is_made_again_after_an_ask_is_answered(
    meanwhile: dict[str, Any],
) -> None:
    """An ask's answer is no answer to the window Load more did not bring."""
    story = meanwhile["Load more brings no answer, and then an ask is answered"]
    assert {entry["view"] for entry in story} == set(VIEWS)
    for entry in story:
        [missed] = _sent(entry["failed"])
        assert " after #" in missed[4], entry
        reads = [match[4] for match in _sent(entry["at_last"]) if match[2] == "GET"]
        assert reads[:1] == [missed[4]], entry
        assert not entry["at_last"].get("notice"), entry


def test_no_filter_shows_the_rows_of_another(
    held: dict[str, Any], meanwhile: dict[str, Any]
) -> None:
    """Until the chosen filter's own read is answered, whatever else is answered meanwhile."""
    for entry in held["a filter's read brings no answer"]:
        assert "rows" not in entry["closed"], entry
        assert "last loaded" not in entry["closed"]["notice"], entry
        assert entry["open_again"]["rows"], entry
        assert not entry["open_again"].get("notice"), entry
    stories = meanwhile["an ask ends after a filter's read brought no answer"]
    assert {(entry["view"], entry["ask"]) for entry in stories} == {
        (view, ask) for view in VIEWS for ask in ("answered", "fails")
    }
    label = meanwhile["a label's read brings no answer while the list's own ask is on its way"]
    ended = [
        *((entry["asked"], entry["read"]) for entry in stories),
        (label["answered"], label["read"]),
    ]
    for scene, read in ended:
        assert any(match[2] == "POST" for match in _sent(scene)) or any(
            "the answer arrives: POST" in line for line in scene["asked"]
        ), scene
        assert "rows" not in scene, scene
        assert "matching" not in (scene.get("counts") or ""), scene
        assert "last loaded" not in (scene.get("notice") or ""), scene
        if "notice" not in scene:
            # The job the ask started runs, and the filter's read follows.
            assert scene.get("loading_rows"), scene
        assert read["rows"], read
        assert not read.get("notice"), read
    third = meanwhile["a third filter is chosen after another filter's read brought no answer"]
    assert {entry["view"] for entry in third["stories"]} == set(VIEWS)
    for entry in third["stories"]:
        assert "rows" not in entry["closed"], entry
        assert "rows" not in entry["while_loading_all"], entry
        assert "last loaded" not in (entry["while_loading_all"].get("notice") or ""), entry
        assert entry["all_loaded"]["rows"] == "#12 #11 #9", entry
        assert not entry["all_loaded"].get("notice"), entry
    labelled = third["labelled"]
    assert "rows" not in labelled["closed_before_label"], labelled
    assert "rows" not in labelled["while_loading_label"], labelled
    assert "counts" not in labelled["while_loading_label"], labelled
    assert labelled["label_loaded"]["rows"] == "#9", labelled
    assert not labelled["label_loaded"].get("notice"), labelled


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


def test_closing_a_view_ends_its_read_and_sends_nothing_more(held: dict[str, Any]) -> None:
    stories = held["the view is closed while a read is on its way"]
    assert {entry["view"] for entry in stories} == set(VIEWS)
    for entry in stories:
        sent = entry["closed"]["asked"]
        assert sent and all(re.fullmatch(r" *0 s given up: .+", line) for line in sent), entry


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


def test_a_refresh_is_followed_to_its_end_past_an_older_answer(polls: dict[str, Any]) -> None:
    """A read sent before the job began finds none, and says so once the job runs."""
    for entry in polls["a read is on its way when Refresh starts a job"]:
        late, *followed = entry["at_last"]["asked"]
        assert "the answer arrives" in late, entry
        assert len(followed) == 2, entry
        assert "Refreshing" not in (entry["at_last"].get("counts") or ""), entry


def test_a_poll_on_its_way_does_not_undo_load_more(polls: dict[str, Any]) -> None:
    for entry in polls["a poll is on its way when Load more is pressed"]:
        assert any("given up" in line for line in entry["pressed"]["asked"]), entry
        # The next poll is of the rows loaded so far, which the page shows a part of.
        assert [match[4] for match in _sent(entry["at_last"])] == ["open, the first 150"], entry
        assert entry["at_last"]["rows"] == entry["pressed"]["rows"], entry


def test_nothing_is_read_while_nobody_looks(polls: dict[str, Any]) -> None:
    for entry in polls["nothing is answered while nobody looks"]:
        ended = [line for line in entry["unseen"]["asked"] if "given up" in line]
        assert len(ended) == (entry["fault"] == "never answered"), entry
        assert _sent(entry["unseen"]) == [], "a read that ends out of sight is the last"
        assert [match[2] for match in _sent(entry["seen"])] == ["GET"], entry


def test_a_list_with_nothing_to_wait_for_sends_nothing(polls: dict[str, Any]) -> None:
    for entry in polls["a list with nothing to wait for"]:
        assert entry["an_hour_later"]["asked"] == [], entry
        assert entry["an_hour_later"]["rows"] == entry["opened"]["rows"], entry


def test_a_refresh_that_failed_is_asked_for_once_a_window_until_one_succeeds(
    asks: dict[str, Any],
) -> None:
    unreached = asks["GitHub cannot be reached for five minutes"]
    unanswered = asks["the ask brings no answer for five minutes"]
    for entry in (
        *unreached,
        *unanswered,
        *asks["the reader refreshes a current list"],
    ):
        waited, mended = entry["while_it_cannot"], entry["at_last"]
        seconds = [*_asked_at(waited), *_asked_at(mended)]
        assert len(seconds) >= 5, entry
        # The job that failed took a poll or two, and the window is counted from its end.
        for earlier, later in pairwise(seconds):
            assert FRESHNESS_WINDOW_S <= later - earlier < FRESHNESS_WINDOW_S + 5, entry
        assert _says_a_failure(waited), entry
        assert len(_asked_at(mended)) == 1, entry
        assert mended["rows"], entry
        assert not mended.get("notice"), entry


def test_an_ask_is_decided_by_one_read_and_followed_only_while_a_job_runs(
    asks: dict[str, Any],
) -> None:
    for entry in asks["the ask brings no answer for five minutes"]:
        waited = entry["while_it_cannot"]
        assert waited["reads"] == len(_asked_at(waited)), entry
    for entry in asks["GitHub cannot be reached for five minutes"]:
        waited = entry["while_it_cannot"]
        assert waited["reads"] == 3 * len(_asked_at(waited)), entry


def test_a_list_that_opens_after_a_failure_asks_once_and_then_in_time(
    asks: dict[str, Any],
) -> None:
    for entry in asks["a list opens after a refresh that failed"]:
        at_once = "POST" in [match[2] for match in _sent(entry["opened"])]
        # A current list has nothing to ask for until the server lets the failure go. One
        # that is not asks at once, whoever had to mend what failed: they may have.
        assert at_once is (entry["the_list"] != "is current"), entry
        later = _asked_at(entry["at_last"])
        assert later == ([] if entry["the_list"].startswith("is old") else [FRESHNESS_WINDOW_S])
        assert entry["at_last"]["rows"], entry
        assert not entry["at_last"].get("notice"), entry


def test_what_asking_again_would_not_mend_is_asked_about_once(asks: dict[str, Any]) -> None:
    for entry in asks["asking again would not mend what failed"]:
        assert _asked_at(entry["ten_minutes"]) == [0], entry
        assert entry["ten_minutes"]["notice"], entry
        # The reader's own Refresh is answered, whatever failed before.
        assert entry["refreshed"]["rows"], entry
        assert not entry["refreshed"].get("notice"), entry


def test_a_rate_limit_is_waited_out(asks: dict[str, Any]) -> None:
    for entry in asks["GitHub limits the rate"]:
        assert _asked_at(entry["until_then"]) == [0], entry
        [asked] = _asked_at(entry["once_it_lifts"])
        assert entry["for_s"] <= asked < entry["for_s"] + 5, entry
        assert not entry["once_it_lifts"].get("notice"), entry


def test_an_ask_that_starts_nothing_keeps_the_rows_loaded(asks: dict[str, Any]) -> None:
    for entry in asks["Refresh starts nothing"]:
        assert not [line for line in entry["pressed"]["asked"] if "given up" in line], entry
        assert entry["at_last"]["rows"].startswith("150, "), entry


def test_nothing_is_asked_while_nobody_looks(asks: dict[str, Any]) -> None:
    for entry in asks["nobody looks once a refresh has failed"]:
        # A short absence leaves the next ask due when it was.
        assert len(_asked_at(entry["a_window_later"])) == 1, entry
        assert entry["unseen"]["asked"] == [], entry
        assert [match[2] for match in _sent(entry["seen"])][:2] == ["GET", "POST"], entry
        assert entry["seen"]["rows"], entry


def test_choosing_a_filter_asks_github_for_nothing(asks: dict[str, Any]) -> None:
    for entry in asks["another filter is chosen"]:
        assert [match[2] for match in _sent(entry["chosen"])] == ["GET"], entry


def test_offline_stops_asks_and_reconnect_recovers_immediately(asks: dict[str, Any]) -> None:
    offline = asks["nothing is asked while offline, and reconnect recovers at once"]
    assert {(entry["view"], entry["mode"]) for entry in offline["stories"]} == {
        (view, mode) for view in VIEWS for mode in ("Work offline", "browser offline")
    }
    for entry in offline["stories"]:
        assert entry["while_offline"]["reads"] == 0, entry
        assert entry["while_offline"]["asks_at_s"] == "", entry
        assert any(match[2] == "POST" for match in _sent(entry["reconnected"])), entry
        assert entry["reconnected"]["rows"], entry
        assert not entry["reconnected"].get("notice"), entry

    quick = offline["quick_reconnected"]
    posts = [match for match in _sent(quick) if match[2] == "POST"]
    assert len(posts) == 1, quick
    assert float(posts[0][1]) < FRESHNESS_WINDOW_S, quick
    assert posts[0][4] == "on reconnect", quick
    assert quick["rows"], quick
    assert not quick.get("notice"), quick
