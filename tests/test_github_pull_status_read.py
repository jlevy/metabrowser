"""Reading a pull request's operational status from GitHub, and keeping it.

The read is :mod:`metabrowser.builtin_plugins.github.pull_status_read`, given GitHub's
answers here by a stand-in for ``gh_graphql``; the store is the catalog's ``pull_status``
table and the checks file beside the record (:mod:`.pull_status_store`). A refresh that
reads the status beside a record, through the fake ``gh``, is in
``tests/test_github_pulls.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import pull_status_read, pull_status_store
from metabrowser.builtin_plugins.github.gh import GhError
from metabrowser.builtin_plugins.github.gh_lists import PullDataError, utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_SCHEMA,
    read_catalog,
    read_pull_status,
    write_pull_status,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_readiness import checks_sentence, readiness
from metabrowser.builtin_plugins.github.pull_record import RefreshOutcome, clear_pulls
from metabrowser.builtin_plugins.github.pull_status import (
    MAX_CHECK_ITEMS,
    CheckItem,
    PullChecks,
    PullStatus,
)
from metabrowser.builtin_plugins.github.pull_status_read import (
    CONTEXTS_PAGE,
    StatusRead,
    keep_pull_status,
)
from metabrowser.builtin_plugins.github.pull_status_read import (
    read_pull_status as read_from_github,
)
from metabrowser.builtin_plugins.github.pull_status_store import (
    StatusOutcome,
    kept_status,
    read_pull_checks,
    read_status_outcome,
    write_pull_checks,
    write_status_outcome,
)
from metabrowser.cache.paths import source_pulls_catalog
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    READER,
    LiveStatusAnswer,
    generated_item,
    live_status_answers,
    make_released_catalog,
    seed_catalog,
)

HEAD = "a" * 40
OTHER_HEAD = "b" * 40
BASE = "c" * 40
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
SOURCE = FixtureSource("https", CANONICAL)


def _run(
    number: int, started: str | None = None, *, status: str = "COMPLETED", **fields: Any
) -> dict[str, Any]:
    return {
        "__typename": "CheckRun",
        "name": f"check {number}",
        "status": status,
        "conclusion": "SUCCESS" if status == "COMPLETED" else None,
        "isRequired": False,
        "detailsUrl": f"https://ci.example/run/{number}",
        "startedAt": started,
        "checkSuite": {"app": {"name": "GitHub Actions"}},
        **fields,
    }


def _context(name: str, state: str = "SUCCESS", **fields: Any) -> dict[str, Any]:
    return {
        "__typename": "StatusContext",
        "context": name,
        "state": state,
        "isRequired": False,
        "targetUrl": "https://ci.example/status",
        "description": "done",
        **fields,
    }


def _answer(
    nodes: list[dict[str, Any]],
    *,
    head: str = HEAD,
    rollup: str | None = "SUCCESS",
    cursor: str | None = None,
    runs: Mapping[str, int] | None = None,
    statuses: Mapping[str, int] | None = None,
    **pull: Any,
) -> dict[str, Any]:
    """One page of the status query's answer for pull request 5 of octo/demo."""

    contexts = {
        "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor or "end"},
        "checkRunCountsByState": [
            {"state": state, "count": count} for state, count in (runs or {}).items()
        ],
        "statusContextCountsByState": [
            {"state": state, "count": count} for state, count in (statuses or {}).items()
        ],
        "nodes": nodes,
    }
    return {
        "viewer": {"login": READER},
        "rateLimit": {"cost": 1},
        "repository": {
            "id": "R_demo",
            "nameWithOwner": "octo/demo",
            "pull": {
                "number": 5,
                "headRefOid": head,
                "baseRefName": "main",
                "baseRefOid": BASE,
                "isDraft": False,
                "mergeable": "MERGEABLE",
                "mergeStateStatus": "CLEAN",
                "reviewDecision": None,
                "isInMergeQueue": False,
                "mergeQueueEntry": None,
                "autoMergeRequest": None,
                "rollupState": None if rollup is None else {"state": rollup},
                "statusCheckRollup": None
                if rollup is None
                else {"state": rollup, "contexts": contexts},
                **pull,
            },
        },
    }


class _GitHub:
    """A stand-in for ``gh_graphql`` that answers each page in turn and records cursors."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *pages: dict[str, Any] | Exception) -> None:
        self.pages = list(pages)
        self.cursors: list[str | None] = []

        async def answer(
            query: str, variables: Mapping[str, Any], *, now: datetime | None = None
        ) -> dict[str, Any]:
            assert query.startswith("query PullStatus(")
            self.cursors.append(variables.get("cursor"))
            page = self.pages.pop(0)
            if isinstance(page, Exception):
                raise page
            return copy.deepcopy(page)

        monkeypatch.setattr(pull_status_read, "gh_graphql", answer)


def _read(monkeypatch: pytest.MonkeyPatch, *pages: dict[str, Any] | Exception) -> StatusRead:
    _GitHub(monkeypatch, *pages)
    return asyncio.run(read_from_github("octo", "demo", 5, reader=f"gh:{READER}", now=lambda: NOW))


def _refused(monkeypatch: pytest.MonkeyPatch, *pages: dict[str, Any] | Exception) -> str:
    with pytest.raises(PullDataError) as caught:
        _read(monkeypatch, *pages)
    return caught.value.state


# ── Reading ─────────────────────────────────────────────────────


def test_a_read_is_the_status_and_checks_github_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = _answer(
        [
            _run(1, "2026-11-26T10:00:00Z", isRequired=True),
            _run(2, "2026-11-26T10:00:00Z", status="IN_PROGRESS", isRequired=True),
            _context("lint", "FAILURE"),
        ],
        rollup="FAILURE",
        runs={"SUCCESS": 1, "IN_PROGRESS": 1, "FAILURE": 0},
        statuses={"FAILURE": 1},
        mergeStateStatus="UNSTABLE",
        reviewDecision="APPROVED",
        isInMergeQueue=True,
        mergeQueueEntry={
            "state": "AWAITING_CHECKS",
            "position": 2,
            "enqueuedAt": "2026-11-26T11:00:00Z",
            "estimatedTimeToMerge": 600,
            "mergeQueue": {"url": "https://github.com/octo/demo/queue/main"},
        },
        autoMergeRequest={
            "mergeMethod": "REBASE",
            "enabledAt": "2026-11-26T11:00:00Z",
            "enabledBy": {"login": "maintainer"},
        },
    )
    read = _read(monkeypatch, answer)
    status = read.status
    assert (status.number, status.head, status.base_ref, status.base) == (5, HEAD, "main", BASE)
    assert (status.observed_at, status.observed_by) == (utc_stamp(NOW), "read")
    assert (status.conflicts, status.merge_state, status.review_decision) == (
        "mergeable",
        "unstable",
        "approved",
    )
    assert status.checks.state == "failure"
    assert status.checks.counts == {"pass": 1, "fail": 1, "pending": 1, "skipping": 0, "cancel": 0}
    assert (status.checks.required_failing, status.checks.required_pending) == (0, 1)
    assert status.queue is not None and (status.queue.state, status.queue.position) == (
        "awaiting_checks",
        2,
    )
    assert status.auto_merge is not None and (
        status.auto_merge.method,
        status.auto_merge.enabled_by,
    ) == (
        "rebase",
        "maintainer",
    )
    checks = read.checks
    assert (checks.number, checks.head, checks.observed_at, checks.truncated) == (
        5,
        HEAD,
        status.observed_at,
        False,
    )
    assert [(item.name, item.kind, item.bucket, item.required) for item in checks.items] == [
        ("check 1", "run", "pass", True),
        ("check 2", "run", "pending", True),
        ("lint", "status", "fail", False),
    ]
    assert checks.items[2].conclusion == "FAILURE" and checks.items[2].status is None


def test_a_head_with_no_checks_has_no_rollup(monkeypatch: pytest.MonkeyPatch) -> None:
    read = _read(monkeypatch, _answer([], rollup=None))
    assert read.status.checks.state == "none" and read.status.checks.total == 0
    assert read.checks.items == () and not read.checks.truncated


def test_the_checks_are_paged_until_github_says_there_are_no_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = [_run(n, "2026-11-26T10:00:00Z") for n in range(CONTEXTS_PAGE)]
    second = [_run(CONTEXTS_PAGE + n, "2026-11-26T10:00:00Z") for n in range(20)]
    github = _GitHub(
        monkeypatch,
        _answer(first, cursor="page-2", runs={"SUCCESS": 120}),
        _answer(second, runs={"SUCCESS": 120}),
    )
    read = asyncio.run(read_from_github("octo", "demo", 5, reader=f"gh:{READER}", now=lambda: NOW))
    assert github.cursors == [None, "page-2"]
    assert len(read.checks.items) == 120 and not read.checks.truncated
    assert read.status.checks.counts["pass"] == 120
    assert read.status.checks.required_failing == 0


def test_past_the_bound_the_list_is_cut_and_the_required_counts_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = [
        _answer(
            [_run(page * CONTEXTS_PAGE + n) for n in range(CONTEXTS_PAGE)],
            cursor=f"page-{page + 2}",
            runs={"SUCCESS": 1000},
        )
        for page in range(MAX_CHECK_ITEMS // CONTEXTS_PAGE + 1)
    ]
    github = _GitHub(monkeypatch, *pages)
    read = asyncio.run(read_from_github("octo", "demo", 5, reader=f"gh:{READER}", now=lambda: NOW))
    assert len(github.cursors) == MAX_CHECK_ITEMS // CONTEXTS_PAGE
    assert len(read.checks.items) == MAX_CHECK_ITEMS and read.checks.truncated
    assert read.status.checks.counts["pass"] == 1000
    assert (read.status.checks.required_failing, read.status.checks.required_pending) == (
        None,
        None,
    )


def test_a_push_between_pages_ends_the_list_at_the_first_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _answer([_run(n) for n in range(CONTEXTS_PAGE)], cursor="page-2")
    moved = _answer([_run(500)], head=OTHER_HEAD)
    read = _read(monkeypatch, first, moved)
    assert read.status.head == HEAD == read.checks.head
    assert len(read.checks.items) == CONTEXTS_PAGE and read.checks.truncated
    assert "check 500" not in {item.name for item in read.checks.items}


def _workflow(name: str, event: str) -> dict[str, Any]:
    return {
        "app": {"name": "GitHub Actions"},
        "workflowRun": {"event": event, "workflow": {"name": name}},
    }


def test_a_check_is_a_run_of_one_name_workflow_and_event_or_a_status_of_one_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``gh pr checks`` keys a run by its name, workflow, and event, and a commit status by
    its context, apart from the runs (``eliminateDuplicates``, gh 2.97.0): a job a push and
    a pull request both ran is two checks, as is one two workflows share a name in, and a
    status named as a run is a check of its own. Of runs of one check, the latest start is
    kept, and of two that started together, or never, the one GitHub listed first."""

    def run(conclusion: str, started: str | None, suite: dict[str, Any]) -> dict[str, Any]:
        return _run(1, started, conclusion=conclusion, name="lint", checkSuite=suite)

    push, pull = _workflow("Lint", "push"), _workflow("Lint", "pull_request")
    answer = _answer(
        [
            run("FAILURE", "2026-11-26T10:00:00Z", pull),
            run("SUCCESS", "2026-11-26T10:05:00Z", push),
            run("SUCCESS", "2026-11-26T10:09:00Z", pull),
            run("CANCELLED", "2026-11-26T09:00:00Z", pull),
            run("FAILURE", None, _workflow("Style", "pull_request")),
            run("SUCCESS", None, _workflow("Style", "pull_request")),
            run("NEUTRAL", None, {"app": {"name": "Linter"}, "workflowRun": None}),
            _context("lint", "PENDING"),
        ],
        runs={"SUCCESS": 3, "FAILURE": 2, "CANCELLED": 1, "NEUTRAL": 1},
        statuses={"PENDING": 1},
    )
    kept = _read(monkeypatch, answer).checks.items
    assert [(item.kind, item.conclusion) for item in kept] == [
        ("run", "SUCCESS"),  # the push's
        ("run", "SUCCESS"),  # the pull request's latest
        ("run", "FAILURE"),  # Style's first listed, neither started
        ("run", "NEUTRAL"),  # another app's, with no workflow
        ("status", "PENDING"),
    ]


@pytest.mark.parametrize("answer", live_status_answers(), ids=lambda answer: answer.name)
def test_the_list_is_the_one_gh_pr_checks_lists_of_the_same_answer(
    monkeypatch: pytest.MonkeyPatch, answer: LiveStatusAnswer
) -> None:
    """On GitHub's own answers, each check and its bucket are what ``gh pr checks`` 2.97.0
    listed of the same head, however many times GitHub ran it."""

    _GitHub(monkeypatch, answer.data)
    read = asyncio.run(
        read_from_github(
            answer.owner, answer.repo, answer.number, reader=f"gh:{READER}", now=lambda: NOW
        )
    )
    listed = Counter((item.name, item.bucket) for item in read.checks.items)
    assert listed == Counter((name, bucket) for name, bucket, *_ in answer.gh_pr_checks)
    assert not read.checks.truncated


def test_a_rerun_check_is_listed_once_and_its_latest_run_judges_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = _answer(
        [
            _run(1, "2026-11-26T10:00:00Z", conclusion="FAILURE", isRequired=True),
            _run(1, "2026-11-26T10:09:00Z", isRequired=True),
        ],
        runs={"SUCCESS": 1, "FAILURE": 1},
    )
    read = _read(monkeypatch, answer)
    assert [(item.name, item.conclusion) for item in read.checks.items] == [("check 1", "SUCCESS")]
    assert read.status.checks.required_failing == 0
    # The page's sentence counts the list it shows, as ``gh pr checks`` counts it.
    assert "failing" not in checks_sentence(read.checks)


def _workflow_suite(
    name: str,
    event: str,
    *,
    run_id: int,
    created: str,
    conclusion: str | None = "SUCCESS",
    workflow_id: int = 313123208,
) -> dict[str, Any]:
    return {
        "conclusion": conclusion,
        "app": {"name": "GitHub Actions"},
        "workflowRun": {
            "databaseId": run_id,
            "event": event,
            "createdAt": created,
            "workflow": {"databaseId": workflow_id, "name": name},
        },
    }


def test_a_superseded_cancelled_workflow_run_is_excluded_beside_a_newer_passing_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When ``cancel-in-progress`` cancels an older workflow run mid-plan on the same commit,
    GitHub leaves cancelled check runs (both matching job names and unexpanded ``${{ matrix.* }}``
    placeholders) beside the newer passing run and recomputes ``statusCheckRollup.state`` as
    ``FAILURE`` whenever ``contexts`` is selected. Neither the superseded runs nor that spurious
    ``FAILURE`` may fail readiness (mb-5wyg)."""

    cancelled = _workflow_suite(
        "CI",
        "pull_request",
        run_id=52118960256,
        created="2026-12-27T13:56:36Z",
        conclusion="CANCELLED",
    )
    passing = _workflow_suite(
        "CI",
        "pull_request",
        run_id=52118961183,
        created="2026-12-27T13:56:37Z",
        conclusion="SUCCESS",
    )
    cancelled_names = (
        "plan",
        "lint",
        "distribution",
        "demo",
        "ci-ok",
        "unit (${{ matrix.python-version }}, ${{ matrix.shard }})",
        "goldens (${{ matrix.python-version }}, ${{ matrix.shard }})",
        "serial (${{ matrix.python-version }})",
        "chrome (${{ matrix.python-version }}, ${{ matrix.shard }})",
        "admitted-git (${{ matrix.git }}, ${{ matrix.shard }})",
    )
    passing_names = (
        "plan",
        "lint",
        "distribution",
        "demo",
        "ci-ok",
        *(f"unit (3.13, {i}/5)" for i in range(1, 6)),
        *(f"goldens (3.13, {i}/3)" for i in range(1, 4)),
        "serial (3.13)",
        *(f"chrome (3.13, {i}/8)" for i in range(1, 9)),
        *(f"admitted-git (2.43.7, {i}/2)" for i in range(1, 3)),
    )
    nodes = [
        _run(
            idx,
            "2026-12-27T13:56:38Z",
            name=name,
            conclusion="CANCELLED",
            isRequired=name == "ci-ok",
            checkSuite=cancelled,
        )
        for idx, name in enumerate(cancelled_names, start=1)
    ] + [
        _run(
            idx,
            "2026-12-27T13:57:05Z",
            name=name,
            conclusion="SUCCESS",
            isRequired=name == "ci-ok",
            checkSuite=passing,
        )
        for idx, name in enumerate(passing_names, start=101)
    ]
    answer = _answer(
        nodes,
        rollup="FAILURE",
        runs={"CANCELLED": len(cancelled_names), "SUCCESS": len(passing_names)},
        rollupState={"state": "SUCCESS"},
        mergeStateStatus="CLEAN",
    )
    read = _read(monkeypatch, answer)
    assert read.status.checks.state == "success"
    assert read.status.checks.counts == {
        "pass": 24,
        "fail": 0,
        "pending": 0,
        "skipping": 0,
        "cancel": 0,
    }
    assert (read.status.checks.required_failing, read.status.checks.required_pending) == (0, 0)
    assert len(read.checks.items) == 24
    assert all(item.bucket == "pass" for item in read.checks.items)
    assert not any("${{" in item.name for item in read.checks.items)
    judged = readiness(
        state="open", head=HEAD, base_ref="main", status=read.status, listed=read.checks
    )
    assert judged is not None and (judged.verdict, judged.tone) == ("ready", "success")
    checks_row = next(row for row in judged.requirements if row.kind == "checks")
    assert checks_row.status == "met"
    assert checks_row.summary == "All checks were successful: 24 successful."


def test_a_superseded_cancelled_suite_drops_its_if_always_failing_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An ``if: always()`` gate job (like ``ci-ok``) can conclude ``FAILURE`` inside a
    ``CANCELLED`` suite when earlier jobs cancel. Once a newer run of the same workflow
    supersedes that suite, the old gate failure is excluded too."""

    cancelled = _workflow_suite(
        "CI",
        "pull_request",
        run_id=46227999729,
        created="2026-11-29T05:10:47Z",
        conclusion="CANCELLED",
    )
    passing = _workflow_suite(
        "CI",
        "pull_request",
        run_id=46228000624,
        created="2026-11-29T05:10:48Z",
        conclusion="SUCCESS",
    )
    answer = _answer(
        [
            _run(
                1, "2026-11-29T05:10:48Z", name="plan", conclusion="CANCELLED", checkSuite=cancelled
            ),
            _run(
                2,
                "2026-11-29T05:10:49Z",
                name="unit (${{ matrix.shard }})",
                conclusion="CANCELLED",
                checkSuite=cancelled,
            ),
            _run(
                3,
                "2026-11-29T05:10:51Z",
                name="ci-ok",
                conclusion="FAILURE",
                isRequired=True,
                checkSuite=cancelled,
            ),
            _run(4, "2026-11-29T05:11:02Z", name="plan", conclusion="SUCCESS", checkSuite=passing),
            _run(
                5,
                "2026-11-29T05:11:19Z",
                name="unit (1/1)",
                conclusion="SUCCESS",
                checkSuite=passing,
            ),
            _run(
                6,
                "2026-11-29T05:12:00Z",
                name="ci-ok",
                conclusion="SUCCESS",
                isRequired=True,
                checkSuite=passing,
            ),
            _run(
                7,
                "2026-11-29T05:11:19Z",
                name="optional",
                conclusion="SKIPPED",
                checkSuite=passing,
            ),
        ],
        rollup="FAILURE",
        runs={"CANCELLED": 2, "FAILURE": 1, "SUCCESS": 3, "SKIPPED": 1},
        rollupState={"state": "SUCCESS"},
        mergeStateStatus="CLEAN",
    )
    read = _read(monkeypatch, answer)
    assert read.status.checks.state == "success"
    assert read.status.checks.counts == {
        "pass": 3,
        "fail": 0,
        "pending": 0,
        "skipping": 1,
        "cancel": 0,
    }
    assert [(item.name, item.bucket) for item in read.checks.items] == [
        ("plan", "pass"),
        ("unit (1/1)", "pass"),
        ("ci-ok", "pass"),
        ("optional", "skipping"),
    ]
    judged = readiness(
        state="open", head=HEAD, base_ref="main", status=read.status, listed=read.checks
    )
    assert judged is not None and judged.verdict == "ready"


def test_a_genuinely_cancelled_latest_workflow_run_still_fails_readiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled workflow run with no newer passing run — whether cancelled once or twice —
    remains cancelled and fails readiness."""

    first = _workflow_suite(
        "CI", "pull_request", run_id=100, created="2026-12-27T13:00:00Z", conclusion="CANCELLED"
    )
    second = _workflow_suite(
        "CI", "pull_request", run_id=200, created="2026-12-27T13:05:00Z", conclusion="CANCELLED"
    )
    single = _answer(
        [
            _run(1, "2026-12-27T13:00:01Z", name="plan", conclusion="CANCELLED", checkSuite=first),
            _run(
                2,
                "2026-12-27T13:00:01Z",
                name="unit (${{ matrix.shard }})",
                conclusion="CANCELLED",
                checkSuite=first,
            ),
        ],
        rollup="FAILURE",
        runs={"CANCELLED": 2},
        rollupState={"state": "FAILURE"},
        mergeStateStatus="UNSTABLE",
    )
    read_single = _read(monkeypatch, single)
    assert read_single.status.checks.state == "failure"
    assert read_single.status.checks.counts["cancel"] == 2
    assert [item.bucket for item in read_single.checks.items] == ["cancel", "cancel"]
    judged = readiness(
        state="open",
        head=HEAD,
        base_ref="main",
        status=read_single.status,
        listed=read_single.checks,
    )
    assert judged is not None and (judged.verdict, judged.tone) == ("checks_failing", "danger")
    assert "Some checks were cancelled: 2 cancelled." in checks_sentence(read_single.checks)

    # Two cancelled runs in a row: the older is superseded, the newer stays cancelled.
    twice = _answer(
        [
            _run(
                1,
                "2026-12-27T13:00:01Z",
                name="old-matrix (${{ matrix.shard }})",
                conclusion="CANCELLED",
                checkSuite=first,
            ),
            _run(2, "2026-12-27T13:05:01Z", name="plan", conclusion="CANCELLED", checkSuite=second),
        ],
        rollup="FAILURE",
        runs={"CANCELLED": 2},
        rollupState={"state": "FAILURE"},
        mergeStateStatus="UNSTABLE",
    )
    read_twice = _read(monkeypatch, twice)
    assert read_twice.status.checks.state == "failure"
    assert [(item.name, item.bucket) for item in read_twice.checks.items] == [("plan", "cancel")]
    judged_twice = readiness(
        state="open",
        head=HEAD,
        base_ref="main",
        status=read_twice.status,
        listed=read_twice.checks,
    )
    assert judged_twice is not None and judged_twice.verdict == "checks_failing"


@pytest.mark.parametrize(
    ("sibling_conclusion", "expected_bucket", "expected_word"),
    [("FAILURE", "fail", "1 failing"), ("CANCELLED", "cancel", "1 cancelled")],
)
def test_mixed_workflows_keep_a_failing_or_cancelled_sibling_workflow_failing(
    monkeypatch: pytest.MonkeyPatch,
    sibling_conclusion: str,
    expected_bucket: str,
    expected_word: str,
) -> None:
    """Workflow A superseded-cancelled then passing never masks Workflow B genuinely failing
    or cancelled; Workflow A's ghost cancelled runs are still dropped from the list."""

    ci_old = _workflow_suite(
        "CI",
        "pull_request",
        run_id=100,
        created="2026-12-27T13:00:00Z",
        conclusion="CANCELLED",
        workflow_id=1,
    )
    ci_new = _workflow_suite(
        "CI",
        "pull_request",
        run_id=101,
        created="2026-12-27T13:00:01Z",
        conclusion="SUCCESS",
        workflow_id=1,
    )
    macos = _workflow_suite(
        "macOS app",
        "pull_request",
        run_id=200,
        created="2026-12-27T13:00:01Z",
        conclusion=sibling_conclusion,
        workflow_id=2,
    )
    answer = _answer(
        [
            _run(
                1,
                "2026-12-27T13:00:01Z",
                name="unit (${{ matrix.shard }})",
                conclusion="CANCELLED",
                checkSuite=ci_old,
            ),
            _run(
                2,
                "2026-12-27T13:00:10Z",
                name="unit (1/1)",
                conclusion="SUCCESS",
                checkSuite=ci_new,
            ),
            _run(
                3,
                "2026-12-27T13:00:10Z",
                name="build-macos",
                conclusion=sibling_conclusion,
                isRequired=True,
                checkSuite=macos,
            ),
        ],
        rollup="FAILURE",
        runs={
            "CANCELLED": 2 if sibling_conclusion == "CANCELLED" else 1,
            "FAILURE": 1 if sibling_conclusion == "FAILURE" else 0,
            "SUCCESS": 1,
        },
        rollupState={"state": "FAILURE"},
        mergeStateStatus="BLOCKED",
    )
    read = _read(monkeypatch, answer)
    assert read.status.checks.state == "failure"
    assert read.status.checks.required_failing == 1
    assert [(item.name, item.bucket) for item in read.checks.items] == [
        ("unit (1/1)", "pass"),
        ("build-macos", expected_bucket),
    ]
    judged = readiness(
        state="open", head=HEAD, base_ref="main", status=read.status, listed=read.checks
    )
    assert judged is not None and judged.verdict == "checks_failing"
    checks_row = next(row for row in judged.requirements if row.kind == "checks")
    assert expected_word in checks_row.summary and "1 successful" in checks_row.summary
    assert "${{" not in checks_row.summary


def test_same_workflow_run_rerun_keeps_passing_jobs_and_different_events_stay_separate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In-place 'Re-run failed jobs' keeps the same ``workflowRun.databaseId``, so passing
    jobs from attempt 1 stay beside attempt 2's re-run; a passing ``pull_request`` run never
    suppresses a cancelled ``push`` run of the same workflow."""

    same_run = _workflow_suite(
        "CI", "pull_request", run_id=500, created="2026-12-27T13:00:00Z", conclusion="SUCCESS"
    )
    push_cancelled = _workflow_suite(
        "CI", "push", run_id=499, created="2026-12-27T12:59:59Z", conclusion="CANCELLED"
    )
    answer = _answer(
        [
            _run(1, "2026-12-27T13:00:01Z", name="lint", conclusion="SUCCESS", checkSuite=same_run),
            _run(2, "2026-12-27T13:00:02Z", name="unit", conclusion="FAILURE", checkSuite=same_run),
            _run(3, "2026-12-27T13:05:00Z", name="unit", conclusion="SUCCESS", checkSuite=same_run),
            _run(
                4,
                "2026-12-27T13:00:00Z",
                name="lint",
                conclusion="CANCELLED",
                checkSuite=push_cancelled,
            ),
        ],
        rollup="FAILURE",
        runs={"SUCCESS": 2, "FAILURE": 1, "CANCELLED": 1},
        rollupState={"state": "FAILURE"},
    )
    read = _read(monkeypatch, answer)
    assert [(item.name, item.bucket) for item in read.checks.items] == [
        ("lint", "pass"),
        ("unit", "pass"),
        ("lint", "cancel"),
    ]


def test_superseded_cancelled_truncation_keeps_null_conclusion_suite_and_drops_cancelled_suite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On an incomplete read (``complete=False``), a superseded run whose ``checkSuite.conclusion``
    is ``CANCELLED`` is still dropped, whereas one with ``conclusion=None`` and only cancelled
    observed runs is kept because unseen non-cancelled runs may have been truncated. On a
    complete read, the ``conclusion=None`` all-cancelled run is dropped while one with any
    non-cancelled run is kept."""

    cancelled_suite_old = _workflow_suite(
        "CI",
        "pull_request",
        run_id=100,
        created="2026-12-27T13:00:00Z",
        conclusion="CANCELLED",
        workflow_id=1,
    )
    cancelled_suite_new = _workflow_suite(
        "CI",
        "pull_request",
        run_id=101,
        created="2026-12-27T13:00:05Z",
        conclusion="SUCCESS",
        workflow_id=1,
    )
    null_conclusion_old = _workflow_suite(
        "Lint",
        "pull_request",
        run_id=200,
        created="2026-12-27T13:00:00Z",
        conclusion=None,
        workflow_id=2,
    )
    null_conclusion_new = _workflow_suite(
        "Lint",
        "pull_request",
        run_id=201,
        created="2026-12-27T13:00:05Z",
        conclusion="SUCCESS",
        workflow_id=2,
    )
    base_nodes = [
        _run(
            1,
            "2026-12-27T13:00:01Z",
            name="unit (${{ matrix.shard }})",
            conclusion="CANCELLED",
            checkSuite=cancelled_suite_old,
        ),
        _run(
            2,
            "2026-12-27T13:00:10Z",
            name="unit (1/1)",
            conclusion="SUCCESS",
            checkSuite=cancelled_suite_new,
        ),
        _run(
            3,
            "2026-12-27T13:00:01Z",
            name="lint (${{ matrix.shard }})",
            conclusion="CANCELLED",
            checkSuite=null_conclusion_old,
        ),
        _run(
            4,
            "2026-12-27T13:00:10Z",
            name="lint (1/1)",
            conclusion="SUCCESS",
            checkSuite=null_conclusion_new,
        ),
    ]

    # Incomplete read (unreadable node triggers ``dropped=True`` -> ``complete=False``).
    truncated = _read(
        monkeypatch,
        _answer(
            [*base_nodes, {"__typename": "Deployment"}],
            rollup="FAILURE",
            runs={"CANCELLED": 2, "SUCCESS": 2},
            rollupState={"state": "SUCCESS"},
        ),
    )
    assert truncated.checks.truncated
    assert [(item.name, item.bucket) for item in truncated.checks.items] == [
        ("unit (1/1)", "pass"),
        ("lint (${{ matrix.shard }})", "cancel"),
        ("lint (1/1)", "pass"),
    ]

    # Complete read drops the ``conclusion=None`` run whose observed checks were all cancelled.
    complete = _read(
        monkeypatch,
        _answer(
            base_nodes,
            rollup="FAILURE",
            runs={"CANCELLED": 2, "SUCCESS": 2},
            rollupState={"state": "SUCCESS"},
        ),
    )
    assert not complete.checks.truncated
    assert [(item.name, item.bucket) for item in complete.checks.items] == [
        ("unit (1/1)", "pass"),
        ("lint (1/1)", "pass"),
    ]

    # Complete read keeps a ``conclusion=None`` older run if any of its checks did not cancel.
    mixed = _read(
        monkeypatch,
        _answer(
            [
                *base_nodes[2:],
                _run(
                    5,
                    "2026-12-27T13:00:02Z",
                    name="typecheck",
                    conclusion="FAILURE",
                    checkSuite=null_conclusion_old,
                ),
            ],
            rollup="FAILURE",
            runs={"CANCELLED": 1, "FAILURE": 1, "SUCCESS": 1},
            rollupState={"state": "FAILURE"},
        ),
    )
    assert [(item.name, item.bucket) for item in mixed.checks.items] == [
        ("lint (${{ matrix.shard }})", "cancel"),
        ("lint (1/1)", "pass"),
        ("typecheck", "fail"),
    ]


def test_superseded_actions_run_preserves_cancelled_external_check_and_status_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled external-app ``CheckRun`` (``workflowRun: null``) and a commit
    ``StatusContext`` sitting beside a superseded cancelled GitHub Actions workflow run are
    never swept away by ``_superseded_cancelled_runs``."""

    ci_old = _workflow_suite(
        "CI", "pull_request", run_id=100, created="2026-12-27T13:00:00Z", conclusion="CANCELLED"
    )
    ci_new = _workflow_suite(
        "CI", "pull_request", run_id=101, created="2026-12-27T13:00:05Z", conclusion="SUCCESS"
    )
    external_suite = {
        "conclusion": "CANCELLED",
        "app": {"name": "Codecov"},
        "workflowRun": None,
    }
    answer = _answer(
        [
            _run(
                1,
                "2026-12-27T13:00:01Z",
                name="unit (${{ matrix.shard }})",
                conclusion="CANCELLED",
                checkSuite=ci_old,
            ),
            _run(
                2,
                "2026-12-27T13:00:10Z",
                name="unit (1/1)",
                conclusion="SUCCESS",
                checkSuite=ci_new,
            ),
            _run(
                3,
                "2026-12-27T13:00:02Z",
                name="codecov/patch",
                conclusion="CANCELLED",
                isRequired=True,
                checkSuite=external_suite,
            ),
            _context("vercel/preview", "FAILURE"),
        ],
        rollup="FAILURE",
        runs={"CANCELLED": 2, "SUCCESS": 1},
        statuses={"FAILURE": 1},
        rollupState={"state": "FAILURE"},
        mergeStateStatus="BLOCKED",
    )
    read = _read(monkeypatch, answer)
    assert [(item.name, item.kind, item.bucket) for item in read.checks.items] == [
        ("unit (1/1)", "run", "pass"),
        ("codecov/patch", "run", "cancel"),
        ("vercel/preview", "status", "fail"),
    ]
    assert read.status.checks.required_failing == 1


def test_superseded_cancelled_run_with_pending_rollup_reconciles_counts_and_stays_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """While a newer workflow run is still in progress beside a superseded cancelled run,
    ``rollupState: PENDING`` reconciles stale ``cancel`` counts to zero and reports
    ``checks_pending`` instead of failing."""

    ci_old = _workflow_suite(
        "CI", "pull_request", run_id=100, created="2026-12-27T13:00:00Z", conclusion="CANCELLED"
    )
    ci_new = _workflow_suite(
        "CI", "pull_request", run_id=101, created="2026-12-27T13:00:05Z", conclusion=None
    )
    answer = _answer(
        [
            _run(1, "2026-12-27T13:00:01Z", name="plan", conclusion="CANCELLED", checkSuite=ci_old),
            _run(
                2,
                "2026-12-27T13:00:01Z",
                name="unit (${{ matrix.shard }})",
                conclusion="CANCELLED",
                checkSuite=ci_old,
            ),
            _run(3, "2026-12-27T13:00:06Z", name="plan", conclusion="SUCCESS", checkSuite=ci_new),
            _run(
                4,
                "2026-12-27T13:00:08Z",
                name="unit (1/1)",
                status="IN_PROGRESS",
                isRequired=True,
                checkSuite=ci_new,
            ),
        ],
        rollup="FAILURE",
        runs={"CANCELLED": 2, "SUCCESS": 1, "IN_PROGRESS": 1},
        rollupState={"state": "PENDING"},
        mergeStateStatus="BLOCKED",
    )
    read = _read(monkeypatch, answer)
    assert read.status.checks.state == "pending"
    assert read.status.checks.counts == {
        "pass": 1,
        "fail": 0,
        "pending": 1,
        "skipping": 0,
        "cancel": 0,
    }
    assert (read.status.checks.required_failing, read.status.checks.required_pending) == (0, 1)
    assert [(item.name, item.bucket) for item in read.checks.items] == [
        ("plan", "pass"),
        ("unit (1/1)", "pending"),
    ]
    judged = readiness(
        state="open", head=HEAD, base_ref="main", status=read.status, listed=read.checks
    )
    assert judged is not None and judged.verdict == "checks_pending"


@pytest.mark.parametrize("bad_created", [None, "", "not-a-timestamp"])
def test_newer_cancelled_run_with_unreadable_created_at_is_not_dropped(
    monkeypatch: pytest.MonkeyPatch, bad_created: str | None
) -> None:
    """When a newer cancelled workflow run lacks a valid ``createdAt``, ``_workflow_run_ref``
    returns ``None`` rather than sorting ``("", run_id)`` behind an older run and dropping it."""

    older = _workflow_suite(
        "CI", "pull_request", run_id=100, created="2026-12-27T10:00:00Z", conclusion="SUCCESS"
    )
    newer_bad_time = {
        "conclusion": "CANCELLED",
        "app": {"name": "GitHub Actions"},
        "workflowRun": {
            "databaseId": 200,
            "event": "pull_request",
            "createdAt": bad_created,
            "workflow": {"databaseId": 313123208, "name": "CI"},
        },
    }
    answer = _answer(
        [
            _run(1, "2026-12-27T10:00:01Z", name="plan", conclusion="SUCCESS", checkSuite=older),
            _run(
                2,
                "2026-12-27T10:05:01Z",
                name="unit",
                conclusion="CANCELLED",
                checkSuite=newer_bad_time,
            ),
        ],
        rollup="FAILURE",
        runs={"SUCCESS": 1, "CANCELLED": 1},
        rollupState={"state": "FAILURE"},
    )
    read = _read(monkeypatch, answer)
    assert [(item.name, item.bucket) for item in read.checks.items] == [
        ("plan", "pass"),
        ("unit", "cancel"),
    ]


@pytest.mark.parametrize(
    "authoritative", [{"state": "EXPECTED"}, None], ids=["rollupState", "null"]
)
def test_expected_rollup_and_unknown_failure_conclusions_are_never_downgraded(
    monkeypatch: pytest.MonkeyPatch, authoritative: dict[str, str] | None
) -> None:
    """``pull_status_read`` derives ``ChecksSummary`` exclusively from ``rollup_summary``
    (matching ``pull_status_scan``): an ``EXPECTED`` rollup with duplicate passing runs stays
    ``expected``, and a ``FAILURE`` rollup with an unrecognized future failing conclusion is
    never downgraded to ``pending``."""

    expected_answer = _answer(
        [
            _run(1, "2026-12-27T10:00:00Z", name="lint", conclusion="FAILURE"),
            _run(2, "2026-12-27T10:05:00Z", name="lint", conclusion="SUCCESS"),
        ],
        rollup="EXPECTED",
        runs={"FAILURE": 1, "SUCCESS": 1},
        rollupState=authoritative,
        mergeStateStatus="BLOCKED",
    )
    expected_read = _read(monkeypatch, expected_answer)
    assert expected_read.status.checks.state == "expected"
    assert expected_read.status.checks.counts == {
        "pass": 1,
        "fail": 0,
        "pending": 0,
        "skipping": 0,
        "cancel": 0,
    }

    future_failure_answer = _answer(
        [
            _run(1, "2026-12-27T10:00:00Z", name="lint", conclusion="SUCCESS"),
            _run(2, "2026-12-27T10:05:00Z", name="lint", conclusion="SUCCESS"),
            _run(3, "2026-12-27T10:05:00Z", name="future-gate", conclusion="FUTURE_FAILURE_STATE"),
        ],
        rollup="FAILURE",
        runs={"SUCCESS": 2, "FAILURE": 1},
        rollupState=None if authoritative is None else {"state": "FAILURE"},
        mergeStateStatus="UNSTABLE",
    )
    future_read = _read(monkeypatch, future_failure_answer)
    assert future_read.status.checks.state == "failure"
    assert future_read.status.checks.counts["fail"] == 1


def test_a_cancelled_required_check_counts_as_failing(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = _answer(
        [_run(1, conclusion="CANCELLED", isRequired=True), _run(2, conclusion="CANCELLED")],
        rollup="FAILURE",
        runs={"CANCELLED": 2},
    )
    read = _read(monkeypatch, answer)
    assert [item.bucket for item in read.checks.items] == ["cancel", "cancel"]
    assert (read.status.checks.required_failing, read.status.checks.required_pending) == (1, 0)


def test_a_check_that_cannot_be_read_is_left_out_and_the_list_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = _answer(
        [_run(1), {"__typename": "CheckRun", "name": None}, {"__typename": "Deployment"}, {}],
        runs={"SUCCESS": 4},
    )
    read = _read(monkeypatch, answer)
    assert [item.name for item in read.checks.items] == ["check 1"] and read.checks.truncated
    assert read.status.checks.required_failing is None


def test_a_check_that_does_not_say_whether_it_is_required_leaves_the_counts_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read = _read(monkeypatch, _answer([_run(1, isRequired=None)], runs={"SUCCESS": 1}))
    assert read.checks.items[0].required is None and not read.checks.truncated
    assert (read.status.checks.required_failing, read.status.checks.required_pending) == (
        None,
        None,
    )


def test_an_http_link_and_an_unknown_time_are_left_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = _answer(
        [_run(1, "yesterday", detailsUrl="http://ci.example/run/1")],
        runs={"SUCCESS": 1},
        autoMergeRequest={"mergeMethod": "OCTOPUS", "enabledAt": "soon", "enabledBy": None},
    )
    read = _read(monkeypatch, answer)
    assert read.checks.items[0].details_url is None
    assert read.status.auto_merge is not None
    assert (read.status.auto_merge.method, read.status.auto_merge.enabled_at) == (None, None)


def _break(path: tuple[str | int, ...], value: object) -> Callable[[dict[str, Any]], None]:
    def apply(answer: dict[str, Any]) -> None:
        node: Any = answer
        for key in path[:-1]:
            node = node[key]
        if value is KeyError:
            del node[path[-1]]
        else:
            node[path[-1]] = value

    return apply


_PULL = ("repository", "pull")
_CONTEXTS = (*_PULL, "statusCheckRollup", "contexts")


@pytest.mark.parametrize(
    "broken",
    [
        _break(("viewer",), None),
        _break(("repository", "nameWithOwner"), None),
        _break((*_PULL, "number"), 6),
        _break((*_PULL, "number"), "5"),
        _break((*_PULL, "headRefOid"), "not a commit"),
        _break((*_PULL, "baseRefName"), ""),
        _break((*_PULL, "mergeable"), "MAYBE"),
        _break((*_PULL, "mergeStateStatus"), KeyError),
        _break((*_PULL, "rollupState"), KeyError),
        _break((*_PULL, "rollupState"), "not-a-dict"),
        _break((*_PULL, "rollupState"), {"state": "SPARKLY"}),
        _break((*_PULL, "statusCheckRollup", "state"), "SPARKLY"),
        _break((*_CONTEXTS, "checkRunCountsByState"), None),
        _break((*_CONTEXTS, "statusContextCountsByState", 0, "count"), -1),
        _break((*_CONTEXTS, "nodes"), [_run(n) for n in range(CONTEXTS_PAGE + 1)]),
        _break((*_CONTEXTS, "pageInfo"), "next"),
        _break(("repository",), []),
    ],
)
def test_an_answer_github_does_not_document_is_unreadable_and_raises_nothing_else(
    monkeypatch: pytest.MonkeyPatch, broken: Callable[[dict[str, Any]], None]
) -> None:
    answer = _answer([_run(1)], runs={"SUCCESS": 1}, statuses={"SUCCESS": 0})
    broken(answer)
    assert _refused(monkeypatch, answer) == "gh_failed"


def test_a_renamed_repository_answers_under_its_new_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub answers the name asked with the repository it names now, as ``tiangolo/fastapi``
    answers ``fastapi/fastapi``: with no id known, that is the repository."""

    renamed = _answer([_run(1)], runs={"SUCCESS": 1})
    renamed["repository"]["nameWithOwner"] = "octo-org/demo-renamed"
    assert [item.name for item in _read(monkeypatch, renamed).checks.items] == ["check 1"]


def test_another_viewer_or_a_missing_pull_request_is_a_typed_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = _answer([])
    other["viewer"] = {"login": "someone-else"}
    assert _refused(monkeypatch, other) == "account_changed"
    gone = _answer([])
    gone["repository"]["pull"] = None
    assert _refused(monkeypatch, gone) == "not_found_or_private"
    hidden = _answer([])
    hidden["repository"] = None
    assert _refused(monkeypatch, hidden) == "not_found_or_private"
    limited = GhError("GitHub's API rate limit is exhausted", state="rate_limited")
    assert _refused(monkeypatch, limited) == "rate_limited"


# ── Keeping ─────────────────────────────────────────────────────


@pytest.fixture
def repository(tmp_path: Path) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def _status(
    observed_at: str, *, head: str = HEAD, number: int = 5, listed: bool = False
) -> PullStatus:
    """A read's status, which counts the list it kept beside it when *listed*."""

    return PullStatus.model_validate(
        {
            "number": number,
            "head": head,
            "base_ref": "main",
            "observed_at": observed_at,
            "observed_by": "read",
            "conflicts": "mergeable",
            "merge_state": "clean",
            "checks": {
                "state": "none",
                "counts": {"pass": 0, "fail": 0, "pending": 0, "skipping": 0, "cancel": 0},
                "listed_at": observed_at if listed else None,
            },
        }
    )


def _observed(status: PullStatus | None) -> PullStatus | None:
    """*status* as observed, without the move keeping it beside another noted."""

    if status is None:
        return None
    return status.model_copy(update={"checks": status.checks.model_copy(update={"moved_at": None})})


def _checks(observed_at: str, count: int = 1, *, name: str = "check") -> PullChecks:
    items = tuple(
        CheckItem(name=f"{name} {n}", kind="run", bucket="pass", description="x" * 200)
        for n in range(count)
    )
    return PullChecks(number=5, head=HEAD, observed_at=observed_at, items=items)


def test_a_status_keeps_the_newer_observation_whatever_its_head(
    repository: ListedRepository,
) -> None:
    home, slug = repository.home, repository.slug
    assert read_pull_status(home, slug, 5) is None
    assert write_pull_status(repository, _status("2026-11-26T12:00:05Z"))
    # A read that ended later but asked earlier, for the head before a push, is dropped.
    assert not write_pull_status(repository, _status("2026-11-26T12:00:01Z", head=OTHER_HEAD))
    assert _observed(read_pull_status(home, slug, 5)) == _status("2026-11-26T12:00:05Z")
    # Two of one moment are kept as one, whichever is written first.
    one, other = (
        _status("2026-11-26T12:00:09Z", head=head, number=6) for head in (HEAD, OTHER_HEAD)
    )
    for number, order in ((6, (one, other)), (7, (other, one))):
        for each in order:
            write_pull_status(repository, each.model_copy(update={"number": number}))
    six, seven = read_pull_status(home, slug, 6), read_pull_status(home, slug, 7)
    assert six is not None and seven is not None
    assert six == seven.model_copy(update={"number": 6})


def test_a_status_moves_no_catalog_row_revision_or_generation(
    repository: ListedRepository,
) -> None:
    before = seed_catalog(repository, [generated_item(5), generated_item(6)])
    assert write_pull_status(repository, _status("2026-11-26T12:00:00Z"))
    assert read_catalog(repository.home, repository.slug) == before


def test_a_status_outlives_the_catalog_pages_another_account_reads(
    repository: ListedRepository,
) -> None:
    """A catalog's rows start over for another account; its statuses stay, as records do."""

    home, slug = repository.home, repository.slug
    # Kept before any page, as when a pull request page opens before its Pulls tab.
    assert write_pull_status(repository, _status("2026-11-26T12:00:00Z"))
    seed_catalog(repository, [generated_item(5)])
    seed_catalog(repository, [generated_item(6)], reader="someone-else")
    assert read_pull_status(home, slug, 5) == _status("2026-11-26T12:00:00Z")


def test_a_row_whose_columns_disagree_with_its_status_is_none(
    repository: ListedRepository,
) -> None:
    assert write_pull_status(repository, _status("2026-11-26T12:00:00Z"))
    path = repository.home / source_pulls_catalog(repository.slug)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE pull_status SET head=?", (OTHER_HEAD,))
    assert read_pull_status(repository.home, repository.slug, 5) is None
    with sqlite3.connect(path) as db:
        db.execute("UPDATE pull_status SET head=?, body=?", (HEAD, '{"number": 5}'))
    assert read_pull_status(repository.home, repository.slug, 5) is None


def test_checks_are_kept_as_the_list_their_status_counts_and_always_fit_their_bound(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, slug = repository.home, repository.slug
    assert read_pull_checks(home, slug, 5) is None
    # With no status to count them, a list is not kept.
    assert not write_pull_checks(home, slug, _checks("2026-11-26T12:00:05Z", name="new"))
    assert write_pull_status(repository, _status("2026-11-26T12:00:05Z", listed=True))
    assert write_pull_checks(home, slug, _checks("2026-11-26T12:00:05Z", name="new"))
    # A list the status does not count, one that ended after a newer one, is dropped.
    assert not write_pull_checks(home, slug, _checks("2026-11-26T12:00:01Z", name="old"))
    kept = read_pull_checks(home, slug, 5)
    assert kept is not None and kept.items[0].name == "new 0"
    monkeypatch.setattr(pull_status_store, "MAX_PULL_CHECKS_BYTES", 4096)
    many = _checks("2026-11-26T12:00:09Z", 100)
    assert len(many.model_dump_json()) > 4096
    assert write_pull_status(repository, _status("2026-11-26T12:00:09Z", listed=True))
    assert write_pull_checks(home, slug, many)
    cut = read_pull_checks(home, slug, 5)
    assert cut is not None and cut.truncated and 0 < len(cut.items) < 100
    assert cut.items == many.items[: len(cut.items)]


def test_clearing_the_cache_clears_the_status_and_its_checks(
    repository: ListedRepository,
) -> None:
    home, slug = repository.home, repository.slug
    seed_catalog(repository, [generated_item(5)])
    assert write_pull_status(repository, _status("2026-11-26T12:00:00Z", listed=True))
    assert write_pull_checks(home, slug, _checks("2026-11-26T12:00:00Z"))
    clear_pulls(home, slug)
    assert kept_status(home, slug, 5) == pull_status_store.KeptStatus(None, None, None)


def test_a_failed_read_keeps_what_an_earlier_one_kept_and_says_why(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, slug = repository.home, repository.slug

    def keep() -> PullStatus | None:
        return asyncio.run(
            keep_pull_status(repository, "octo", "demo", 5, reader=f"gh:{READER}", now=lambda: NOW)
        )

    _GitHub(monkeypatch, _answer([_run(1)], runs={"SUCCESS": 1}))
    status = keep()
    assert status is not None and kept_status(home, slug, 5).unavailable is None
    outcome = read_status_outcome(home, slug, 5)
    assert outcome is not None and (outcome.outcome, outcome.at) == ("succeeded", utc_stamp(NOW))
    _GitHub(monkeypatch, GhError("GitHub could not complete the metadata query"))
    assert keep() is None
    kept = kept_status(home, slug, 5)
    assert (kept.status, kept.unavailable) == (status, "gh_failed")
    assert kept.checks is not None and [item.name for item in kept.checks.items] == ["check 1"]


def test_a_catalog_a_newer_release_wrote_is_left_as_it_is(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_catalog(repository, [generated_item(5)])
    path = repository.home / source_pulls_catalog(repository.slug)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version=999")
    _GitHub(monkeypatch, _answer([_run(1)], runs={"SUCCESS": 1}))
    kept = asyncio.run(
        keep_pull_status(repository, "octo", "demo", 5, reader=f"gh:{READER}", now=lambda: NOW)
    )
    assert kept is None
    assert kept_status(repository.home, repository.slug, 5).unavailable == "newer_cache"
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 999


def test_the_catalogs_repository_is_known_by_its_id_whatever_its_name_now(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A status is kept in the catalog of one repository: GitHub's answer under a new name is
    that repository when its id is the catalog's, and a repository that took the old name is
    another, whose status is never kept there."""

    seed_catalog(repository, [generated_item(5)], repository_id="R_demo")
    renamed = _answer([_run(1)], runs={"SUCCESS": 1})
    renamed["repository"]["nameWithOwner"] = "octo-org/demo-renamed"
    _GitHub(monkeypatch, renamed)
    kept = asyncio.run(
        keep_pull_status(repository, "octo", "demo", 5, reader=f"gh:{READER}", now=lambda: NOW)
    )
    assert kept is not None and kept_status(repository.home, repository.slug, 5).unavailable is None
    another = _answer([_run(2)], runs={"SUCCESS": 1}, headRefOid=OTHER_HEAD)
    another["repository"]["id"] = "R_another"
    _GitHub(monkeypatch, another)
    later = datetime(2026, 11, 26, 12, 5, tzinfo=UTC)
    refused = asyncio.run(
        keep_pull_status(repository, "octo", "demo", 5, reader=f"gh:{READER}", now=lambda: later)
    )
    held = kept_status(repository.home, repository.slug, 5)
    assert (refused, held.status, held.unavailable) == (None, kept, "gh_failed")


def _outcome(started: str, outcome: RefreshOutcome = "succeeded") -> StatusOutcome:
    return StatusOutcome(outcome=outcome, at="2026-11-26T12:00:09Z", started_at=started)


def test_how_a_read_ended_is_kept_for_the_attempt_that_began_last_in_either_order(
    repository: ListedRepository,
) -> None:
    """Two reads end in any order, from any process: whichever is written last, the outcome
    kept is that of the one that began later, so an older read that failed never reports a
    failure beside a newer one's status."""

    home, slug = repository.home, repository.slug
    older_failed = _outcome("2026-11-26T12:00:01Z", "network_error")
    newer_succeeded = _outcome("2026-11-26T12:00:05Z")
    newer_failed = _outcome("2026-11-26T12:00:05Z", "rate_limited")
    older_succeeded = _outcome("2026-11-26T12:00:01Z")
    for older, newer in ((older_failed, newer_succeeded), (older_succeeded, newer_failed)):
        for order in ((older, newer), (newer, older)):
            clear_pulls(home, slug)
            written = [write_status_outcome(home, slug, 5, each) for each in order]
            assert read_status_outcome(home, slug, 5) == newer
            assert written == [True, order[1] is newer]


def test_a_catalog_an_earlier_release_wrote_keeps_its_rows_through_a_status_write(
    repository: ListedRepository,
) -> None:
    """The first status written after an upgrade, as any pull request page's read writes
    one, adds the table to a schema-1 catalog in place: its rows and checkpoint stay, so its
    list is not fetched again."""

    seed_catalog(repository, [generated_item(n) for n in range(1, 6)])
    make_released_catalog(repository)
    released = read_catalog(repository.home, repository.slug)
    assert released is not None
    path = repository.home / source_pulls_catalog(repository.slug)
    assert write_pull_status(repository, _status("2026-11-26T12:00:00Z"))
    assert read_catalog(repository.home, repository.slug) == released
    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM pulls").fetchone() == (5,)
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)
    assert _observed(read_pull_status(repository.home, repository.slug, 5)) == _status(
        "2026-11-26T12:00:00Z"
    )
