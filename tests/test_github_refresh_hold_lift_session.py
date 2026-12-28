"""A GitHub refresh hold is read again when it lifts, and never blocks another kind of ask.

``tests/dom/github-refresh-hold-lift-session.js`` runs the production object store and
GitHub projections against a recorded server on a recorded clock, and
``cli-ui-github-refresh-hold-lift.tryscript.md``,
``cli-ui-github-refresh-failed-requests.tryscript.md``, and
``cli-ui-github-refresh-reconnects.tryscript.md`` pin its record. These tests hold the
record to the contract in ``arch-plugin-github.md`` (Refresh Holds) and
``arch-object-model.md`` (Revalidation): the envelope's hold answers the page's own
automatic ask; a hold is read again at its ``retry_at`` while a surface holds it and the
page is shown, and whenever a surface takes it; an answer that leaves it stale is read again
after a wait that widens; and nothing reads again in a loop. An automatic ask is made once
for each hold its answers name, so a job that started and then failed is asked for again
when the backoff it left lifts, and a hold the server goes on naming is not asked through,
whatever the page's own clock says of it.
An ask is judged by its own request, so nothing is sent because a request failed: a server
that cannot answer is read at a widening interval and asked nothing. An ask that got no
answer is sent once more when a surface takes the projection again, and when the browser's
connection comes back. One the server refused was answered, and is not.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from itertools import pairwise
from typing import Any, Final

import pytest

from tests.golden_harness import run_session

NAMES: Final = ("repo-metadata", "github-activity", "github-releases", "github-contributors")


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return run_session("github-refresh-hold-lift-session.js")


@pytest.fixture(scope="module")
def failed_jobs() -> dict[str, Any]:
    """The session's second part: every story in which a job starts and then fails."""
    return run_session("github-refresh-hold-lift-session.js", "failed-jobs")


@pytest.fixture(scope="module")
def failed_requests() -> dict[str, Any]:
    """The session's third part: two surfaces on a projection whose requests fail."""
    return run_session("github-refresh-hold-lift-session.js", "failed-requests")


@pytest.fixture(scope="module")
def reconnects() -> dict[str, Any]:
    """The session's fourth part: the browser loses its connection and has it back."""
    return run_session("github-refresh-hold-lift-session.js", "reconnects")


@pytest.fixture(scope="module")
def refusals() -> dict[str, Any]:
    """The session's fifth part: the server answers the ask with a refusal."""
    return run_session("github-refresh-hold-lift-session.js", "refusals")


#: Every projection the GitHub sources serve, a contributor's own page among them, and each
#: way a request fails in the third part: the server has stopped, or answers 500.
PROJECTIONS: Final = {(name, None) for name in NAMES} | {("github-contributors", "octocat")}
FAILED_REQUESTS: Final = {(*ref, how) for ref in PROJECTIONS for how in ("no answer", "500")}


def _failed_stories(failed_requests: dict[str, Any], story: str) -> list[dict[str, Any]]:
    """*story*'s entries, which cover every projection under every kind of failure."""
    stories = _stories(failed_requests, story)
    told = [(entry["name"], entry["login"], entry["how"]) for entry in stories]
    assert set(told) == FAILED_REQUESTS and len(told) == len(FAILED_REQUESTS), told
    return stories


def _stories(record: dict[str, Any], story: str) -> list[dict[str, Any]]:
    found = [entry for entry in record["stories"] if entry["story"] == story]
    assert found, story
    return found


def _told_of_every_projection(record: dict[str, Any], story: str) -> list[dict[str, Any]]:
    """*story*'s entries, which cover every projection."""
    stories = _stories(record, story)
    assert {(entry["name"], entry["login"]) for entry in stories} == PROJECTIONS
    return stories


#: A request as a story logs it when the page sends it: ``"<time> <method> <path> ..."``.
#: A line that says it was answered late or given up names neither method second.
_SENT: Final = re.compile(r"\d\d:\d\d:\d\d (?:GET|POST) /")


def _request_logs(value: Any) -> Iterator[list[str]]:
    """Every list of requests in *value*, however a story nests or names it."""
    if isinstance(value, dict):
        for item in value.values():
            yield from _request_logs(item)
    elif isinstance(value, list):
        if any(isinstance(item, str) and _SENT.match(item) for item in value):
            yield value
        else:
            for item in value:
                yield from _request_logs(item)


def _armed(value: Any) -> Iterator[int]:
    """How many revalidations each look in *value* found armed."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "armed":
                yield item if isinstance(item, int) else len(item)
            else:
                yield from _armed(item)
    elif isinstance(value, list):
        for item in value:
            yield from _armed(item)


def _method(line: str) -> str:
    """The method of a logged request: ``"<time> <method> <path> [body] [-> answer]"``."""
    return line.split(" ", 2)[1]


def _gets(asked: list[str]) -> list[str]:
    return [line for line in asked if _method(line) == "GET"]


def _posts(asked: list[str]) -> list[str]:
    return [line for line in asked if _method(line) == "POST"]


def _body(post: str) -> dict[str, Any]:
    return json.loads(post.split(" ", 3)[3].rsplit(" -> ", 1)[0])


def _seconds(clock_time: str) -> int:
    parsed = datetime.strptime(clock_time, "%H:%M:%S")
    return parsed.hour * 3600 + parsed.minute * 60 + parsed.second


def _answers(asked: list[str]) -> list[str]:
    """How the server answered each POST in *asked*, in order."""
    return [post.rsplit(" -> ", 1)[1] for post in _posts(asked)]


def test_a_warm_up_refused_by_its_own_share_leaves_the_pages_ask_free(
    record: dict[str, Any],
) -> None:
    stories = _stories(record, "a warm-up refused by its own share leaves the page's ask free")
    assert {entry["name"] for entry in stories} == {"github-activity", "github-releases"}
    for entry in stories:
        warmed, opened = entry["warmed"], entry["opened"]
        assert [_body(post) for post in _posts(warmed["asked"])] == [{"speculative": True}]
        assert warmed["asked"][-1].endswith("-> not_due"), entry
        assert warmed["work"] != "held" and warmed["said"] is None, entry
        # The page that opens next asks as itself, and the server lets it.
        first_post = _posts(opened["asked"])[0]
        assert _body(first_post) == {} and first_post.endswith("-> started"), entry
        assert opened["work"] != "held", entry


def test_a_partial_list_is_topped_up_as_a_warm_up_and_once(record: dict[str, Any]) -> None:
    (entry,) = _stories(record, "a partial list is topped up as a warm-up, once")
    (ask,) = _posts(entry["opened"]["asked"])
    assert _body(ask) == {"speculative": True} and ask.endswith("-> not_due"), entry
    assert entry["returned"]["asked"] == [], entry


def test_a_hold_asks_nothing_until_its_time_then_reads_and_asks(record: dict[str, Any]) -> None:
    stories = _stories(record, "a hold lifts at its time")
    assert {entry["name"] for entry in stories} == set(NAMES)
    for entry in stories:
        held, before, lifted = entry["held"], entry["before"], entry["lifted"]
        assert len(_gets(held["asked"])) == 1 and _posts(held["asked"]) == [], entry
        assert held["work"] == "held" and held["armed"] == [record["lift"]], entry
        assert before["asked"] == [] and before["armed"] == [record["lift"]], entry
        # At its time the projection reads first, then makes the automatic ask it held.
        assert _method(lifted["asked"][0]) == "GET", entry
        assert [post.endswith("-> started") for post in _posts(lifted["asked"])] == [True], entry
        assert lifted["work"] != "held" and lifted["armed"] == [], entry


def test_a_hold_that_begins_while_the_ask_is_on_its_way_is_asked_at_when_it_lifts(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(
        record, "a hold that begins while the ask is on its way is asked at when it lifts"
    )
    held, lifted = entry["held"], entry["lifted"]
    # The read named no hold, so the page asked, and only the answer names the one begun since.
    assert held["asked"][-1].endswith("-> not_due"), entry
    assert held["work"] == "held" and held["armed"] == [record["lift"]], entry
    # That is the hold the ask was answered with, so its lift is read and asked at once.
    assert _method(lifted["asked"][0]) == "GET", entry
    assert _answers(lifted["asked"]) == ["started"], entry
    assert lifted["work"] == "idle" and lifted["armed"] == [], entry


@pytest.mark.parametrize(
    "story",
    [
        "a server whose clock is behind is read again until it lets the ask through",
        "a read at the lift that fails is tried again",
    ],
)
def test_an_answer_that_leaves_a_lift_stale_is_read_again_after_a_wait(
    record: dict[str, Any], story: str
) -> None:
    (entry,) = _stories(record, story)
    at_lift, later = entry["atLift"], entry["minuteLater"]
    # The lift's answer still names a hold already due, or failed: one read, one wait armed.
    assert len(_gets(at_lift["asked"])) == 1 and len(_posts(at_lift["asked"])) <= 1, entry
    assert len(at_lift["armed"]) == 1, entry
    # It is read again later, not at once, until the server lets the ask through.
    first_again = later["asked"][0]
    assert _method(first_again) == "GET", entry
    assert _seconds(first_again.split(" ")[0]) > _seconds(at_lift["asked"][0].split(" ")[0])
    assert _posts(later["asked"])[-1].endswith("-> started"), entry
    assert later["work"] != "held" and later["armed"] == [], entry
    # The hold one refusal named is not asked through again while the server names it.
    assert _answers(at_lift["asked"] + later["asked"]).count("not_due") <= 1, entry


def test_a_server_naming_a_time_a_moment_ahead_cannot_drive_reads(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(
        record, "a server naming a time a moment ahead is read at a widening interval"
    )
    gaps = [
        later - earlier
        for earlier, later in zip(
            map(_seconds, entry["readsAt"]), map(_seconds, entry["readsAt"][1:]), strict=False
        )
    ]
    assert gaps, entry
    # A floor between reads, a wait that only widens, and a bound it settles at.
    assert min(gaps) >= 1 and gaps == sorted(gaps) and gaps[-1] > gaps[0], entry
    assert len(set(gaps[-3:])) == 1, entry
    assert entry["posts"] == 0 and entry["armed"] == 1, entry
    # The reads are quiet: a surface is never shown the projection loading.
    assert entry["seen"] == ["held"], entry


def test_a_hold_naming_no_time_is_read_again_only_when_a_surface_takes_it(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a hold naming no time is read again when a surface takes it")
    assert entry["held"]["said"] is not None and entry["held"]["armed"] == [], entry
    assert entry["hoursLater"]["asked"] == [], entry
    # A second surface reads it again, offline: still held, so nothing is asked of GitHub.
    assert entry["secondTaken"]["asked"] == _gets(entry["secondTaken"]["asked"]) != [], entry
    after = entry["takenAfterLift"]
    assert _method(after["asked"][0]) == "GET" and len(_posts(after["asked"])) == 1, entry
    assert after["work"] != "held", entry


def test_a_revalidation_lives_while_a_surface_holds_it_and_for_its_run(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a revalidation belongs to a held surface and its run")
    lift = record["lift"]
    assert entry["held"]["armed"] == [lift], entry
    assert entry["released"]["armed"] == [], entry
    # Taking it again reads it again, offline, and arms the one timer anew.
    assert entry["taken"]["asked"] == _gets(entry["taken"]["asked"]) != [], entry
    assert entry["taken"]["armed"] == [lift], entry
    assert entry["duringRestart"] == [], entry
    assert entry["afterRestart"]["armed"] == [lift], entry
    assert entry["invalidated"]["armed"] == [], entry


def test_a_hold_that_lifts_on_a_hidden_page_is_read_when_it_is_shown(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a hold that lifts on a hidden page is read when the page is shown")
    assert entry["hidden"]["asked"] == [] and entry["hidden"]["waiting"] == 1, entry
    assert _method(entry["shown"]["asked"][0]) == "GET", entry
    assert len(_posts(entry["shown"]["asked"])) == 1, entry
    assert entry["releasedWhileHidden"] == {"waiting": 0, "asked": []}, entry


def test_a_contributors_own_lookup_is_the_servers_to_hold(record: dict[str, Any]) -> None:
    stories = _stories(record, "a contributor's own lookup is the server's to hold")
    assert {entry["reason"] for entry in stories} == {"budget_floor", "rate_limit"}
    for entry in stories:
        posts = _posts(entry["taken"]["asked"])
        # The ask says a reader selected the contributor; a body's shape says nothing.
        assert [_body(post) for post in posts] == [{"logins": ["octocat"], "selected": True}], entry
        assert posts[0].endswith("-> not_due" if entry["reason"] == "rate_limit" else "-> started")


def test_a_lift_asks_as_eagerly_as_the_surfaces_that_hold_it(record: dict[str, Any]) -> None:
    stories = _stories(record, "a lift asks as eagerly as its holders")
    assert {entry["name"] for entry in stories} == {"github-activity", "github-releases"}
    for entry in stories:
        (post,) = _posts(entry["lifted"]["asked"])
        # A holder that left before the lift has no say in it.
        speculative_only = "eager" not in entry["holders"]
        assert (_body(post).get("speculative") is True) == speculative_only, entry


def test_a_hold_weeks_ahead_is_not_read_until_the_timer_can_wait_no_longer(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a hold weeks ahead waits within the platform's timer")
    held, day_later, at_bound = entry["held"], entry["dayLater"], entry["atBound"]
    assert held["work"] == "held" and len(held["armed"]) == 1, entry
    assert day_later["asked"] == [] and day_later["armed"] == held["armed"], entry
    # At the timer's bound it reads, offline, still held, and waits again.
    assert at_bound["asked"] == _gets(at_bound["asked"]) and len(at_bound["asked"]) == 1, entry
    assert at_bound["work"] == "held" and len(at_bound["armed"]) == 1, entry


def test_another_repositorys_projections_are_asked_for_afresh(record: dict[str, Any]) -> None:
    for entry in _told_of_every_projection(
        record, "another repository's projections are asked for afresh"
    ):
        assert _answers(entry["opened"]) == _answers(entry["other"]) == ["started"], entry
        assert _method(entry["other"][0]) == "GET", entry


def test_a_job_that_fails_is_asked_for_again_once_for_each_lift(
    failed_jobs: dict[str, Any],
) -> None:
    stories = _stories(
        failed_jobs, "a job that fails is asked for again each time its backoff lifts"
    )
    assert {(entry["name"], entry["login"]) for entry in stories} == {
        *((name, None) for name in NAMES),
        ("github-contributors", "octocat"),
    }
    for entry in stories:
        failed, before, again = entry["failed"], entry["before"], entry["failedAgain"]
        healed, later = entry["healed"], entry["hourLater"]
        # The job started, was followed to its end, and left a backoff the page waits for.
        assert _answers(failed["asked"]) == ["started"], entry
        assert failed["work"] == "held" and len(failed["armed"]) == 1, entry
        assert before["asked"] == [] and before["armed"] == failed["armed"], entry
        # Each lift is read and then asked at once, with the ask the page first made.
        for lifted in (again, healed):
            assert _method(lifted["asked"][0]) == "GET", entry
            assert _answers(lifted["asked"]) == ["started"], entry
            assert _body(_posts(lifted["asked"])[0]) == _body(_posts(failed["asked"])[0]), entry
        assert again["work"] == "held" and again["armed"] > failed["armed"], entry
        # A job that ends well is the last: nothing is armed and nothing more is asked.
        assert healed["work"] == "idle" and healed["armed"] == [], entry
        assert later["asked"] == [] and later["armed"] == [], entry


def test_a_job_refused_for_a_few_seconds_is_asked_for_again_only_once_its_backoff_lifts(
    failed_jobs: dict[str, Any],
) -> None:
    stories = _stories(
        failed_jobs,
        "a job GitHub refuses for a few seconds is asked for again once its backoff lifts",
    )
    assert {(entry["name"], entry["login"]) for entry in stories} == PROJECTIONS
    for entry in stories:
        refused, lifted = entry["refused"], entry["lifted"]
        # The rate limit lifts long before the backoff behind it. The page reads then and asks
        # nothing, a contributor's own too, whose lookup the server would let through.
        (ask,) = _posts(refused["asked"])
        last = refused["asked"][-1]
        assert _method(last) == "GET", entry
        assert _seconds(last.split(" ")[0]) > _seconds(ask.split(" ")[0]), entry
        assert refused["work"] == "held" and len(refused["armed"]) == 1, entry
        # When the backoff lifts it reads, and makes the ask it first made, once.
        assert _method(lifted["asked"][0]) == "GET", entry
        assert _answers(lifted["asked"]) == ["started"], entry
        assert _body(_posts(lifted["asked"])[0]) == _body(ask), entry
        assert lifted["work"] == "idle" and lifted["armed"] == [], entry


def test_a_readers_retry_passes_a_backoff_and_its_failure_is_asked_again_at_its_lift(
    failed_jobs: dict[str, Any],
) -> None:
    stories = _stories(
        failed_jobs, "a reader's Retry that fails is asked for again when its backoff lifts"
    )
    assert {entry["name"] for entry in stories} == set(NAMES)
    for entry in stories:
        retried, at_first, lifted = entry["retried"], entry["atFirstBackoff"], entry["lifted"]
        # The backoff the first failure left does not hold a reader's own ask.
        (retry,) = _posts(retried["asked"])
        assert _body(retry).get("retry") is True and retry.endswith("-> started"), entry
        # Its failure left a later backoff, so the first one's time passes unread.
        assert retried["work"] == "held" and len(retried["armed"]) == 1, entry
        assert at_first["asked"] == [] and at_first["armed"] == retried["armed"], entry
        # At the later one's lift the page asks by itself, once, as it does unprompted.
        assert _method(lifted["asked"][0]) == "GET", entry
        (ask,) = _posts(lifted["asked"])
        assert "retry" not in _body(ask) and ask.endswith("-> started"), entry
        assert lifted["work"] == "idle" and lifted["armed"] == [], entry


def test_a_readers_retry_that_gets_no_answer_leaves_the_backoffs_lift_to_be_asked_at(
    failed_jobs: dict[str, Any],
) -> None:
    stories = _stories(
        failed_jobs, "a reader's Retry that gets no answer leaves the backoff's lift to be asked at"
    )
    assert {entry["name"] for entry in stories} == set(NAMES)
    for entry in stories:
        retried, lifted = entry["retried"], entry["lifted"]
        # The Retry failed, and the backoff it was sent under stands and is waited for.
        assert _answers(retried["asked"]) == ["no answer"], entry
        assert retried["work"] == "failed" and len(retried["armed"]) == 1, entry
        # At that backoff's lift the page reads, and then asks by itself, once.
        assert _method(lifted["asked"][0]) == "GET", entry
        (ask,) = _posts(lifted["asked"])
        assert "retry" not in _body(ask) and ask.endswith("-> started"), entry
        assert lifted["work"] == "idle" and lifted["armed"] == [], entry


def test_a_failed_warm_up_is_asked_for_again_as_a_warm_up(failed_jobs: dict[str, Any]) -> None:
    stories = _stories(failed_jobs, "a warm-up whose job failed is asked for again as a warm-up")
    assert {entry["name"] for entry in stories} == {"github-activity", "github-releases"}
    for entry in stories:
        for look in (entry["failed"], entry["lifted"]):
            assert [_body(post) for post in _posts(look["asked"])] == [{"speculative": True}], entry
            assert _answers(look["asked"]) == ["started"], entry


def test_a_backoff_the_server_goes_on_naming_is_not_asked_through(
    failed_jobs: dict[str, Any],
) -> None:
    (entry,) = _stories(
        failed_jobs,
        "a failed job's backoff on a server whose clock is behind is asked at once it lifts",
    )
    at_time, later = entry["atItsTime"], entry["minuteLater"]
    # The server still names the backoff the job left: it is read, and nothing is asked.
    assert at_time["asked"] == _gets(at_time["asked"]) != [], entry
    assert at_time["work"] == "held" and len(at_time["armed"]) == 1, entry
    # It is read again after a wait, and asked once the server names none.
    assert _answers(later["asked"]) == ["started"], entry
    assert _method(later["asked"][-2]) == "POST", entry
    assert later["work"] == "idle" and later["armed"] == [], entry


def test_a_page_whose_clock_runs_ahead_starts_no_job_inside_a_backoff(
    failed_jobs: dict[str, Any],
) -> None:
    for entry in _told_of_every_projection(
        failed_jobs,
        "a page whose clock runs ahead asks a failing GitHub again only as a backoff lifts",
    ):
        started = [_seconds(at) for at in entry["startedAt"]]
        gaps = [later - earlier for earlier, later in pairwise(started)]
        # GitHub is asked again for as long as it fails, and never inside the backoff the last
        # failure left, whether the server refuses what the page sends then or would let it
        # through, as it would a contributor's own lookup.
        assert gaps and min(gaps) >= failed_jobs["backoffSeconds"], entry
        # What the server refuses is not sent again while it names the same hold.
        assert len(entry["refusedAt"]) <= len(started), entry


def test_a_backoff_named_again_at_a_later_time_is_another_hold(
    failed_jobs: dict[str, Any],
) -> None:
    stories = _stories(failed_jobs, "a backoff named again at a later time is another hold")
    assert {entry["name"] for entry in stories} == set(NAMES)
    for entry in stories:
        assert _answers(entry["failed"]) == ["started"], entry
        # The page's clock has passed the backoff, which the server goes on naming: it is
        # read again and not asked through.
        until = entry["untilTheRetry"]
        assert until["reads"] > 2 and until["asks"] == 0, entry
        # The same reason at a later time is another hold: the first read that names it asks
        # at once, and the server holds that ask. The next is when it names none.
        read, ask, *_ = since = entry["sinceTheRetry"]
        assert _method(read) == "GET" and ask.split(" ")[0] == read.split(" ")[0], entry
        assert _answers(since) == ["not_due", "started"], entry


def test_a_backoff_that_lifted_unheld_is_asked_at_by_the_surface_that_takes_it(
    failed_jobs: dict[str, Any],
) -> None:
    (entry,) = _stories(
        failed_jobs,
        "a backoff that lifted with no surface holding it is asked at when one takes it",
    )
    assert entry["unheld"]["asked"] == [] and entry["unheld"]["armed"] == [], entry
    opened = entry["opened"]
    # It reads first, then asks as the page a reader opened, whatever asked before it.
    assert _method(opened["asked"][0]) == "GET", entry
    (ask,) = _posts(opened["asked"])
    assert _body(ask) == {} and ask.endswith("-> started"), entry
    assert opened["work"] == "idle" and opened["armed"] == [], entry


def test_an_ask_whose_request_fails_is_sent_again_only_as_a_reader_comes_back(
    failed_requests: dict[str, Any],
) -> None:
    for entry in _failed_stories(
        failed_requests, "an ask whose request fails is sent again when a reader comes back"
    ):
        # Two surfaces hold the projection: one read, one ask, and the ask got no answer.
        assert len(_gets(entry["opened"])) == 1, entry
        assert _answers(entry["opened"]) == [entry["how"]], entry
        assert entry["work"] == "failed" and "failed" in entry["shown"], entry
        # Nothing follows it in an hour, and nothing is armed to.
        assert entry["hourLater"] == [] and entry["armed"] == [], entry
        # Two surfaces that take it again send it once between them, the same ask.
        (own,), (again,) = _posts(entry["opened"]), _posts(entry["returned"])
        assert _body(again) == _body(own) and again.endswith("-> started"), entry
        # A reader's Retry is one ask, the reader's own.
        (retry,) = _posts(entry["retried"])
        assert _body(retry).get("retry") is True and retry.endswith("-> started"), entry


def test_a_job_whose_reads_fail_is_followed_to_its_end_and_nothing_is_asked(
    failed_requests: dict[str, Any],
) -> None:
    for entry in _failed_stories(
        failed_requests, "a job whose reads fail is read at a widening interval to its end"
    ):
        ask, *reads = entry["afterTheFirstRead"]
        assert _answers([ask]) == ["started"] and _posts(reads) == [], entry
        # The surfaces say the failure while the job is still read.
        assert reads[-1].endswith(f" -> {entry['how']}") and entry["work"] == "failed", entry
        failing, gaps = entry["failing"], entry["failing"]["gaps"]
        assert failing["asks"] == 0 and failing["reads"] == len(gaps) + 1 > 3, entry
        # A wait that only widens, and a bound it settles at.
        assert min(gaps) >= 1 and gaps == sorted(gaps) and gaps[-1] > gaps[0], entry
        assert gaps[-1] == gaps[-2], entry
        # Once the server answers, the job is seen to its end, and it needed no second ask.
        assert (entry["answersAgain"], entry["asksSince"], entry["armed"]) == ("idle", 0, []), entry


def test_a_first_read_that_fails_is_one_request_and_so_is_each_retry(
    failed_requests: dict[str, Any],
) -> None:
    for entry in _failed_stories(
        failed_requests, "a first read that fails is not read again by itself"
    ):
        for sent in (entry["opened"], entry["retried"]):
            assert len(sent) == 1 and sent[0].endswith(f"-> {entry['how']}"), entry
        assert _method(entry["opened"][0]) == "GET", entry
        assert entry["hourLater"] == [] and entry["armed"] == [], entry
        assert entry["work"] == "failed", entry


def test_a_server_that_fails_at_a_lift_is_read_at_a_widening_interval_and_asked_nothing(
    failed_requests: dict[str, Any],
) -> None:
    for entry in _failed_stories(
        failed_requests,
        "a server that fails at a lift is read at a widening interval and asked nothing",
    ):
        failing, gaps = entry["failing"], entry["failing"]["gaps"]
        # No ask while no read is answered, however many reads fail.
        assert failing["asks"] == 0 and failing["reads"] == len(gaps) + 1 > 3, entry
        # A floor between reads, a wait that only widens, and a bound it settles at.
        assert min(gaps) >= 1 and gaps == sorted(gaps) and gaps[-1] > gaps[0], entry
        assert len(set(gaps[-3:])) == 1, entry
        assert entry["work"] == "failed", entry
        # The first read the server answers finds the backoff lifted: one ask, at once.
        again = entry["answersAgain"]
        assert _method(again[0]) == "GET" and _answers(again) == ["started"], entry
        assert "retry" not in _body(_posts(again)[0]), entry


def test_a_retry_pressed_inside_the_failure_notification_is_the_only_ask_that_follows(
    failed_requests: dict[str, Any],
) -> None:
    stories = _stories(
        failed_requests, "a Retry pressed as a failure is shown is the only ask that follows it"
    )
    assert {(entry["name"], entry["login"]) for entry in stories} == PROJECTIONS
    for entry in stories:
        # The second surface asks inside the notification of each failure it is shown.
        assert entry["pressed"] > 1, entry
        own, *retries = entry["asks"]
        assert "retry" not in _body(own), entry
        assert [_body(retry).get("retry") for retry in retries] == [True] * entry["pressed"], entry
        # The source's own ask is not sent again around them, and nothing is read again.
        assert entry["reads"] == 1 and entry["work"] == "failed" and entry["armed"] == [], entry


def test_an_answer_with_no_envelope_stays_asked_for_the_hold_it_was_sent_under(
    refusals: dict[str, Any],
) -> None:
    stories = _stories(
        refusals, "an answer with no envelope stays asked for the hold it was sent under"
    )
    assert {entry["name"] for entry in stories} == set(NAMES)
    for entry in stories:
        # The page's clock has passed the hold, so it asks, and the answer carries no envelope.
        read, ask = entry["atLift"]
        assert _method(read) == "GET" and _answers([ask]) == ["409"], entry
        # The server goes on naming that hold: it is read again, and not asked again.
        assert entry["whileHeld"]["reads"] > 2 and entry["whileHeld"]["asks"] == 0, entry
        # The first read that names no hold is another hold than the ask was sent under.
        read, ask = entry["serverLifted"]
        assert _method(read) == "GET" and _answers([ask]) == ["409"], entry


def test_an_ask_the_server_refuses_is_not_sent_again_when_a_reader_comes_back(
    refusals: dict[str, Any], failed_requests: dict[str, Any]
) -> None:
    # After a 500 or no answer at all, the same return sends the ask once more.
    for entry in _failed_stories(
        failed_requests, "an ask whose request fails is sent again when a reader comes back"
    ):
        assert len(_posts(entry["returned"])) == 1, entry
    for entry in _told_of_every_projection(
        refusals, "an ask the server refuses is not sent again when a reader comes back"
    ):
        read, ask = entry["opened"]
        assert _method(read) == "GET" and _answers([ask]) == ["400"], entry
        assert entry["work"] == "failed", entry
        # A refusal is the server's answer: taking the projection again asks nothing.
        assert entry["returned"] == [], entry
        # A reader's Retry is the reader's own ask, and the server lets it through.
        (retry,) = entry["retried"]
        assert _body(retry).get("retry") is True and retry.endswith("-> started"), entry


def test_an_ask_the_connection_took_with_it_is_sent_once_it_is_back(
    reconnects: dict[str, Any],
) -> None:
    for entry in _told_of_every_projection(
        reconnects, "an ask the connection took with it is sent once it is back"
    ):
        (own,) = _posts(entry["sent"])
        # It is given up as the connection goes, without poisoning the projection to failed,
        # and nothing is sent while it is gone.
        (given_up,) = entry["lost"]
        assert "given up POST" in given_up and given_up.endswith(": AbortError"), entry
        assert entry["lostWork"] == ("held" if entry["login"] else "idle"), entry
        assert entry["lostError"] is False, entry
        assert entry["hourLater"] == [], entry
        # A contributor's own page is held here, as its first lookup goes whatever the hold.
        (again,) = _posts(entry["back"])
        assert _body(again) == _body(own) and again.endswith("-> started"), entry
        assert entry["work"] == ("held" if entry["login"] else "idle"), entry


def test_a_press_the_connection_took_with_it_is_told_aborted(
    reconnects: dict[str, Any],
) -> None:
    for entry in _told_of_every_projection(
        reconnects, "a press the connection took with it is told aborted"
    ):
        # Not `failed`, which a view would say, nor `superseded`, after which it asks again.
        assert _answers(entry["lost"]) == ["never answered"], entry
        assert (entry["ended"], entry["work"], entry["back"]) == ("aborted", "idle", []), entry


def test_an_ask_that_got_no_answer_is_sent_once_for_each_reconnect(
    reconnects: dict[str, Any],
) -> None:
    for entry in _told_of_every_projection(
        reconnects, "an ask that got no answer is sent once each time the connection is back"
    ):
        assert _answers(entry["opened"]) == ["no answer"], entry
        assert [_answers(back) for back in entry["returns"]] == [["no answer"], ["started"]], entry
        assert entry["work"] == "idle", entry


def test_a_backoff_that_stands_is_waited_out_across_a_reconnect(
    reconnects: dict[str, Any],
) -> None:
    for entry in _told_of_every_projection(
        reconnects, "a backoff that stands when the connection is back is waited out"
    ):
        # The server would let a contributor's own lookup through it, so the page must wait.
        assert _answers(entry["failed"]) == ["started"] and entry["said"], entry
        assert entry["back"] == [], entry
        assert _answers(entry["lifted"]) == ["started"] and entry["work"] == "idle", entry


def test_a_lift_and_a_reconnect_that_coincide_have_one_ask_answered(
    reconnects: dict[str, Any],
) -> None:
    stories = _stories(reconnects, "a lift and a reconnect that coincide end in one ask answered")
    told = Counter((entry["name"], entry["login"], entry["first"]) for entry in stories)
    assert told == Counter(
        (*ref, first) for ref in PROJECTIONS for first in ("the lift", "the connection")
    )
    for entry in stories:
        sent = _posts(entry["asked"])
        answered = [line for line in entry["asked"] if " answered POST " in line]
        given_up = [line for line in entry["asked"] if " given up POST " in line]
        assert len(answered) == 1 and answered[0].endswith("-> started"), entry
        # The read a lift is owed can take the place of the reconnect's ask, once.
        assert len(sent) == len(answered) + len(given_up) <= 2, entry
        assert entry["work"] == "idle" and entry["armed"] == [], entry


def test_a_job_the_connection_was_lost_under_is_followed_to_its_end(
    reconnects: dict[str, Any],
) -> None:
    for entry in _told_of_every_projection(
        reconnects, "a job the connection was lost under is followed to its end"
    ):
        (answered,) = [line for line in entry["opened"] if " answered POST " in line]
        assert answered.endswith("-> started") and "-> running" not in str(entry["opened"]), entry
        assert entry["gone"]["asks"] == entry["back"]["asks"] == 0 < entry["back"]["reads"], entry
        assert entry["work"] == "idle" and entry["armed"] == [], entry


def test_a_contributors_own_page_resumes_following_a_running_job_on_return(
    reconnects: dict[str, Any],
) -> None:
    (entry,) = _stories(
        reconnects,
        "a contributor's own page resumes following a running job when a reader returns",
    )
    assert entry["whileRunning"] == "in_flight" and entry["markedRefreshing"] is True, entry
    # Leaving cancels the poll; returning resumes polling without sending a second POST.
    assert _posts(entry["returned"]) == [] and len(_gets(entry["returned"])) >= 1, entry
    assert entry["work"] == "idle" and entry["stale"] is False, entry


def test_a_contributors_own_unanswered_first_lookup_retries_through_a_hold(
    reconnects: dict[str, Any],
) -> None:
    (entry,) = _stories(
        reconnects,
        "a contributor's own unanswered first lookup retries through a hold on reconnect and return",
    )
    assert _answers(entry["openedReconnect"]) == ["503"], entry
    assert _answers(entry["back"]) == ["started"], entry
    assert _body(_posts(entry["back"])[0]) == {"logins": ["octocat"], "selected": True}, entry
    assert _answers(entry["openedRemount"]) == ["503"], entry
    assert _answers(entry["returned"]) == ["started"], entry
    assert _body(_posts(entry["returned"])[0]) == {"logins": ["octocat"], "selected": True}, entry


def test_aborted_or_unanswered_retry_on_contributors_page_waits_out_backoff(
    reconnects: dict[str, Any],
) -> None:
    (entry,) = _stories(
        reconnects,
        "an aborted or unanswered Retry on a contributor's own page still waits out a standing backoff",
    )
    assert entry["ended"] == "aborted" and entry["afterReconnect"] == [], entry
    assert _answers(entry["liftedAfterReconnect"]) == ["started"], entry
    assert _answers(entry["failedRetry"]) == ["503"], entry
    assert _posts(entry["afterReturn"]) == [], entry
    assert _answers(entry["liftedAfterReturn"]) == ["started"], entry


def test_retry_on_reconnect_or_return_shows_work_in_flight_and_clears_prior_failure(
    reconnects: dict[str, Any],
) -> None:
    (entry,) = _stories(
        reconnects,
        "a retry on reconnect or return shows work in flight and clears a prior failure",
    )
    assert entry["failedWork"] == "failed", entry
    assert (entry["onReconnectWork"], entry["onReconnectFreshness"]) == (
        "in_flight",
        "refreshing",
    ), entry
    assert (entry["onReturnWork"], entry["onReturnFreshness"]) == ("in_flight", "refreshing"), entry
    assert entry["after409Work"] == "idle" and entry["after409Error"] is False, entry


def test_no_projection_arms_more_than_one_revalidation_or_reads_in_a_loop(
    record: dict[str, Any],
    failed_jobs: dict[str, Any],
    failed_requests: dict[str, Any],
    reconnects: dict[str, Any],
    refusals: dict[str, Any],
) -> None:
    parts = (record, failed_jobs, failed_requests, reconnects, refusals)
    for entry in [story for part in parts for story in part["stories"]]:
        assert all(armed <= 1 for armed in _armed(entry)), entry
        for asked in _request_logs(entry):
            # At any one time a projection reads at most twice, around its one ask, and
            # once more for each read that found the job it follows still running. A
            # reader's Retry is the reader's own: one story presses three at once.
            at = Counter(
                (line.split(" ")[0], _method(line))
                for line in asked
                if _SENT.match(line)
                and not line.endswith("-> running")
                and not (_method(line) == "POST" and _body(line).get("retry") is True)
            )
            assert all(
                count <= (2 if method == "GET" else 1) for (_, method), count in at.items()
            ), entry
