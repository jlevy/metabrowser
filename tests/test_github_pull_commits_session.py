"""Browserless DOM session invariants for the PR Commits tab and single-commit view.

The part ``unanswered`` tells what the view does when a request of its own brings no answer.
Its tests hold the record to what must be true however its details change: every request has
a deadline; what failed is said with a Retry that leads to the list; a read that brought no
answer is followed by another, ever less often, and by no ask of GitHub; an ask that failed
is not made again by itself; and a job is read until it ends, while somebody looks.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any, Final, get_args, get_type_hints

import pytest

from metabrowser.builtin_plugins.github.pull_commits_route import HeadChecksWire
from tests.golden_harness import run_session

GITHUB_DIR = Path(__file__).resolve().parent.parent / "src/metabrowser/builtin_plugins/github"
SESSION: Final = "github-pull-commits-session.js"
FAULTS: Final = (
    "refused",
    "answered 500",
    "answered plugin_error",
    "never answered",
    "never finished",
)

type Scene = dict[str, Any]


@pytest.fixture(scope="module")
def unanswered() -> dict[str, Any]:
    """What the view asks for and says when a request of its own brings no answer."""
    return run_session(SESSION, "unanswered")


def test_pull_commits_session_day_groups_detail_nav_and_disposal() -> None:
    result = run_session(SESSION)
    assert result["dayHeadings"] == [
        "Commits · 1d ago · Dec 23, 2026",
        "Commits · 1d ago · Dec 24, 2026",
    ]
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


def _constant_s(module: str, name: str) -> float:
    source = (GITHUB_DIR / module).read_text(encoding="utf-8")
    found = re.search(rf"^(?:export )?const {name} = ([\d_]+);", source, re.MULTILINE)
    assert found is not None, name
    return int(found[1]) / 1000


def _scenes(value: object) -> Iterator[Scene]:
    """Every scene anywhere in *value*, each in the order its story tells it."""
    if isinstance(value, dict):
        if "asked" in value or "reads_at_s" in value:
            yield value
        else:
            for inner in value.values():
                yield from _scenes(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _scenes(inner)


def _sent(scene: Scene, kind: str) -> list[float]:
    """The second of each request of *kind* in *scene*, listed or summed."""
    if "asked" in scene:
        lines = (line for line in scene["asked"] if re.search(rf" s {kind}.* -> ", line))
        return [float(line.split(" s ")[0]) for line in lines]
    return [float(second) for second in scene[f"{kind}s_at_s"].split()]


def test_every_request_of_the_commits_view_has_a_deadline(unanswered: dict[str, Any]) -> None:
    for name in ("the first read brings no answer", "the ask brings no answer"):
        assert tuple(story["fault"] for story in unanswered[name]) == FAULTS
    sent = [line for scene in _scenes(unanswered) for line in scene.get("asked", ())]
    assert any(" read -> " in line for line in sent)
    assert any(" ask " in line for line in sent)
    assert [line for line in sent if "no deadline" in line] == []


def test_a_first_read_with_no_answer_is_said_and_made_again(unanswered: dict[str, Any]) -> None:
    for story in unanswered["the first read brings no answer"]:
        for scene in (story["opened"], story["while_it_cannot"]):
            assert scene["says"], story
            assert scene["button"] == "Retry", story
            assert _sent(scene, "ask") == [], story
        assert story["at_last"]["rows"] == 3, story
        assert "says" not in story["at_last"], story


def test_the_jobs_reads_go_on_past_one_with_no_answer(unanswered: dict[str, Any]) -> None:
    for story in unanswered["the job's reads bring no answer"]:
        assert story["while_it_cannot"]["button"] == "Retry", story
        assert len(_sent(story["while_it_cannot"], "ask")) == 1, story
        assert _sent(story["at_last"], "ask") == [], story
        assert story["at_last"]["rows"] == 3, story


def test_a_server_that_cannot_answer_is_read_ever_less_often(unanswered: dict[str, Any]) -> None:
    widest = _constant_s("operational-requests.js", "UNANSWERED_READ_MAX_MS")
    deadline = _constant_s("pull-commits-view.js", "COMMITS_RESPONSE_TIMEOUT_MS")
    for name in ("the first read brings no answer", "the job's reads bring no answer"):
        for story in unanswered[name]:
            held = deadline if story["fault"].startswith("never") else 0
            reads = _sent(story["while_it_cannot"], "read")
            waits = [round(later - earlier - held, 2) for earlier, later in pairwise(reads[1:])]
            assert waits == sorted(waits), story
            assert waits[-1] == widest, story


def test_retry_makes_the_read_that_failed_and_shows_it_on_its_way(
    unanswered: dict[str, Any],
) -> None:
    story = unanswered["Retry is pressed after a read"]
    assert story["failed"]["button"] == "Retry"
    assert story["pressed"]["progress"], story
    assert "says" not in story["pressed"], story
    assert _sent(story["waited_for"], "read") == [], "nothing cuts off the read pressed for"
    assert story["answered"]["rows"] == 3, story
    page = unanswered["a commit's page is opened"]
    assert page["opened"]["button"] == "Retry"
    assert page["pressed"]["commit"], page
    for scene in (story["pressed"], story["answered"], page["pressed"]):
        assert len(_sent(scene, "read")) == 1, scene
        assert _sent(scene, "ask") == [], scene


def test_an_ask_that_failed_waits_for_the_reader(unanswered: dict[str, Any]) -> None:
    for story in unanswered["the ask brings no answer"]:
        assert story["failed"]["button"] == "Retry", story
        assert _sent(story["five_minutes"], "ask") == [], story
        assert _sent(story["five_minutes"], "read") == [], story
        assert len(_sent(story["pressed"], "ask")) == 1, story
        assert story["pressed"]["rows"] == 3, story
        if story["fault"].startswith("never"):
            assert story["asking"]["progress"], story
            assert "button" not in story["asking"], story
    stale = unanswered["the ask for a newer list is refused"]["failed"]
    assert stale["rows"] == 3 and stale["button"] == "Retry", stale


def test_a_job_is_read_until_it_ends(unanswered: dict[str, Any]) -> None:
    story = unanswered["a job runs for five minutes"]
    reads = _sent(story["while_it_runs"], "read")
    widest = _constant_s("operational-requests.js", "UNANSWERED_READ_MAX_MS")
    assert max(later - earlier for earlier, later in pairwise([*reads, 300.0])) <= widest
    assert story["at_last"]["rows"] == 3, story


def test_nothing_is_read_while_nobody_looks_or_nothing_is_awaited(
    unanswered: dict[str, Any],
) -> None:
    for story in unanswered["the page is hidden while a job runs"]:
        on_its_way = story["its_read"] == "is on its way"
        assert len(_sent(story["shown_at_once"], "read")) == (not on_its_way), story
        ended = [line for line in story["hidden"]["asked"] if "given up" in line]
        assert len(ended) == on_its_way, story
        assert _sent(story["hidden"], "read") == [], "a read that ends out of sight is the last"
        assert len(_sent(story["shown"], "read")) == 1, story
        assert story["shown"]["rows"] == 3, story
    assert unanswered["nothing is awaited"]["ten_minutes"]["asked"] == []
