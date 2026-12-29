"""Split part 4 of ``tests/test_github_pulls.py`` for balanced CI sharding."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import pytest
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import gh_budget, gh_lists, pulls
from metabrowser.builtin_plugins.github.gh import (
    GhError,
    GhResponse,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    PullRecord,
    PullRefreshStamp,
    RefreshOutcome,
)
from metabrowser.builtin_plugins.github.pulls import PullDataError
from metabrowser.builtin_plugins.github.served_pull import (
    ServedPull,
    served_pull,
)
from metabrowser.server import app
from tests.github_pull_fixture import (
    READER,
    blob_path,
    graph_core_data,
    scenario,
)
from tests.github_pulls_support import pinned_pull as pinned_pull
from tests.github_pulls_support import pub_core_gate as _core_gate
from tests.github_pulls_support import pub_core_job_state as _core_job_state
from tests.github_pulls_support import pub_drain_visible_cores as _drain_visible_cores
from tests.github_pulls_support import pub_h80_graph_answer as _h80_graph_answer
from tests.github_pulls_support import pub_JSON as _JSON
from tests.github_pulls_support import pub_ninth as _ninth
from tests.github_pulls_support import pub_PREPARE_CORES as _PREPARE_CORES
from tests.github_pulls_support import pub_read as _read
from tests.github_pulls_support import pub_RETRY_ROUTES as _RETRY_ROUTES
from tests.github_pulls_support import pub_Stand as _Stand
from tests.github_pulls_support import pub_unfinished_catalog as _unfinished_catalog
from tests.github_pulls_support import pub_visible_core_fixture as _visible_core_fixture
from tests.github_pulls_support import stand as stand
from tests.loop_gate import held_until
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def test_h80_graph_core_of_a_renamed_repository_is_read_under_its_new_name(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GitHub answers a renamed repository's old name with its new one, as ``tiangolo/fastapi``
    answers ``fastapi/fastapi``, and as the REST reads after the core follow its redirect."""

    rest = scenario(stand.origin)["api"]["repos/octo/demo/pulls/7"]["body"]
    answer = _h80_graph_answer(rest)
    answer["repository"]["nameWithOwner"] = "octo-org/demo-renamed"

    async def graph(_query: str, _variables: Any, **_kwargs: Any) -> dict[str, Any]:
        return answer

    monkeypatch.setattr(pulls, "gh_graphql", graph)
    core = asyncio.run(pulls._read_graph_core("octo", "demo", 7, f"gh:{READER}"))
    assert core == pulls._pull(rest, 7)


@pytest.mark.parametrize(
    "damage,expected",
    [
        ("viewer_changed", "account_changed"),
        ("viewer_malformed", "gh_failed"),
        ("repository_missing", "not_found_or_private"),
        ("repository_unnamed", "gh_failed"),
        ("pull_missing", "not_found_or_private"),
        ("number_wrong", "gh_failed"),
        ("head_invalid", "gh_failed"),
    ],
)
def test_h80_graph_core_refuses_before_any_preview_or_part_can_start(
    stand: _Stand,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
    expected: str,
) -> None:
    rest = scenario(stand.origin)["api"]["repos/octo/demo/pulls/7"]["body"]
    answer = _h80_graph_answer(rest)
    if damage == "viewer_changed":
        answer["viewer"]["login"] = "changed"
    elif damage == "viewer_malformed":
        answer["viewer"]["login"] = 12
    elif damage == "repository_missing":
        answer["repository"] = None
    elif damage == "repository_unnamed":
        answer["repository"]["nameWithOwner"] = None
    elif damage == "pull_missing":
        answer["repository"]["pull"] = None
    elif damage == "number_wrong":
        answer["repository"]["pull"]["number"] = 8
    else:
        answer["repository"]["pull"]["headRefOid"] = "not-a-sha"
    seen: list[str] = []

    async def graph(query: str, variables: Any, **_kwargs: Any) -> dict[str, Any]:
        assert query == pulls._CORE_QUERY
        assert variables == {"owner": "octo", "name": "demo", "number": 7}
        seen.append("graph")
        return answer

    async def unexpected(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("refused core must not stage or read any other part")

    monkeypatch.setattr(pulls, "gh_graphql", graph)
    monkeypatch.setattr(pulls, "_get", unexpected)
    monkeypatch.setattr(pulls, "_read_list", unexpected)
    with pytest.raises(PullDataError) as error:
        asyncio.run(
            pulls._read_api(
                "octo", "demo", 7, previous=None, reader=f"gh:{READER}", on_core=unexpected
            )
        )
    assert error.value.state == expected and seen == ["graph"]


def test_h80_full_record_refresh_never_enters_the_graph_path(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = stand.refresh(7)
    calls: list[tuple[str, str | None]] = []
    real_get = pulls._get

    async def unexpected(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("existing full record must retain its conditional REST path")

    async def counted(path: str, *, etag: str | None) -> GhResponse:
        calls.append((path, etag))
        return await real_get(path, etag=etag)

    monkeypatch.setattr(pulls, "gh_graphql", unexpected)
    monkeypatch.setattr(pulls, "_get", counted)
    held = served_pull(stand.published, 7)
    held.request_core_preview()
    asyncio.run(held.refresh({"record"}))
    assert held.last is not None and held.last["outcome"] == "succeeded"
    assert ("repos/octo/demo/pulls/7", original.etags["repos/octo/demo/pulls/7"]) in calls
    assert held.core_preview is None


@pytest.mark.parametrize("damage", ["ghost_merger", "deleted_repositories", "no_merge_commit"])
def test_h80_graph_core_preserves_nullable_metadata(stand: _Stand, damage: str) -> None:
    rest = scenario(stand.origin)["api"]["repos/octo/demo/pulls/8"]["body"]
    if damage == "ghost_merger":
        rest["merged_by"] = None
    elif damage == "deleted_repositories":
        rest["base"]["repo"] = None
        rest["head"]["repo"] = None
    else:
        rest["merge_commit_sha"] = None
    data = graph_core_data(rest)
    assert pulls._graph_pull(data["repository"]["pull"], 8) == pulls._pull(rest, 8)


def test_h80_cancel_after_verified_core_drains_all_three_parts(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        held = ServedPull(stand.published, 7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        await held.wait_for_core()
        await asyncio.wait_for(gate.parts_started.wait(), 5)
        assert held.core_preview is not None and gate.started == 3
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        assert gate.finished == 3 and held.core_preview is None
        assert stand.record(7) == "not_cached"

    asyncio.run(run())


def test_h80_initial_graph_core_then_real_rest_etag_then_304(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = "repos/octo/demo/pulls/7"
    replies: list[tuple[int, str | None]] = []
    original_api = gh_lists.gh_api

    async def observed_api(route: str, **kwargs: Any) -> GhResponse:
        response = await original_api(route, **kwargs)
        if route == path:
            replies.append((response.status, kwargs.get("etag")))
        return response

    monkeypatch.setattr(gh_lists, "gh_api", observed_api)
    stand.calls()
    held = ServedPull(stand.published, 7)
    held.request_core_preview()
    asyncio.run(held.refresh({"record"}))
    first = stand.record(7)
    assert isinstance(first, PullRecord) and path not in first.etags and replies == []
    initial_calls = stand.calls()
    assert sum(c["args"][-1] == "user" for c in initial_calls) == 2
    # The core, and then the status read after the record (``pull_status_read``).
    assert [
        next(arg for arg in c["args"] if arg.startswith("query=")).split("(", 1)[0]
        for c in initial_calls
        if "graphql" in c["args"]
    ] == ["query=query PullCore", "query=query PullStatus"]
    second = stand.refresh(7)
    assert replies == [(200, None)] and second.etags[path]
    assert sum(c["args"][-1] == "user" for c in stand.calls()) == 2
    third = stand.refresh(7)
    assert replies == [(200, None), (304, second.etags[path])]
    assert third.pull == first.pull
    assert sum(c["args"][-1] == "user" for c in stand.calls()) == 2


@pytest.mark.parametrize("state,draft", [("open", False), ("open", True), ("closed", False)])
def test_h80_unmerged_core_keeps_the_non_null_test_merge_sha(
    stand: _Stand, state: str, draft: bool
) -> None:
    rest = scenario(stand.origin)["api"]["repos/octo/demo/pulls/7"]["body"]
    test_merge = "c" * 40
    rest.update(
        state=state,
        draft=draft,
        merged=False,
        merged_at=None,
        merged_by=None,
        merge_commit_sha=test_merge,
        closed_at="2026-09-17T12:00:00Z" if state == "closed" else None,
    )
    graph = graph_core_data(rest)["repository"]["pull"]
    assert graph["mergeCommit"] is None
    assert graph["potentialMergeCommit"] == {"oid": test_merge}
    mapped = pulls._graph_pull(graph, 7)
    assert mapped.merge_commit_sha == test_merge
    assert mapped == pulls._pull(rest, 7)


@pytest.mark.parametrize("first_full", [False, True])
def test_visible_core_exact_owner_release_and_first_full_precedence(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, first_full: bool
) -> None:
    stand, client = pinned_pull
    ask, _rest, calls = _visible_core_fixture(pinned_pull, monkeypatch)
    first = _read(client, 8).json()
    assert first["record"] is None and first["refreshing"] is False
    assert first["core_preview"]["comparison_state"] == "not_started"
    assert first["core_preview"]["reader"] == f"gh:{READER}"
    assert _read(client, 7).json()["core_preview"] is None
    assert client.post(_PREPARE_CORES, json=ask).json() == {
        "preparation": "ready",
        "ready_numbers": [8],
        "skipped_numbers": [7],
    }
    assert client.post(
        _PREPARE_CORES, json={**ask, "window": {**ask["window"], "id": "obsolete"}, "numbers": []}
    ).json() == {"preparation": "not_owner"}
    assert _read(client, 8).json()["core_preview"] == first["core_preview"]
    if first_full:
        stand.refresh(8)
        # A full record is classified separately from a still-useful lightweight core.
        assert client.post(_PREPARE_CORES, json=ask).json() == {
            "preparation": "ready",
            "ready_numbers": [],
            "skipped_numbers": [8, 7],
        }
        current = _read(client, 8).json()
        assert current["record"] is not None and current["core_preview"] is None
    else:
        assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
            "preparation": "released"
        }
    assert (_read(client, 8).json()["core_preview"] is None) is first_full
    assert calls == [(8,)]


def test_visible_core_running_window_survives_second_tab(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand, client = pinned_pull
    entered, release = threading.Event(), threading.Event()

    async def hold_batch() -> None:
        entered.set()
        assert await held_until(release, 5)

    first, _rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, hold_batch=hold_batch)
    second = {**first, "window": {**first["window"], "id": "second-tab"}}
    try:
        assert entered.wait(5)
        response = client.post(_PREPARE_CORES, json=second)
        assert response.status_code == 200 and response.json() == {"preparation": "busy"}
        assert client.post(_PREPARE_CORES, json={**second, "numbers": []}).json() == {
            "preparation": "not_owner"
        }
        assert client.post(_PREPARE_CORES, json=first).json()["preparation"] == "joined"
    finally:
        release.set()
    _drain_visible_cores(client)
    assert _read(client, 8).json()["core_preview"]["number"] == 8 and calls == [(8,)]


def test_visible_core_preempts_a_running_background_batch(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand, client = pinned_pull
    entered, release, cancelled = threading.Event(), threading.Event(), threading.Event()
    batches = 0

    async def hold_background_batch() -> None:
        nonlocal batches
        batches += 1
        if batches > 1:
            return
        entered.set()
        try:
            assert await held_until(release, 5)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    background, _rest, calls = _visible_core_fixture(
        pinned_pull,
        monkeypatch,
        sibling=True,
        visible=(8,),
        hold_batch=hold_background_batch,
        lane="background",
    )
    visible = {
        **background,
        "window": {**background["window"], "id": "viewport"},
        "numbers": [9],
        "lane": "visible",
    }
    assert client.portal is not None
    try:
        assert entered.wait(5)
        assert client.portal.call(_core_job_state) == (True, "visible-8")
        # The reader's rows are admitted at once, not after the walk's batch.
        response = client.post(_PREPARE_CORES, json=visible)
        assert response.status_code == 202 and response.json() == {
            "preparation": "started",
            "status_route": "/api/plugin/github/pull?number=9",
        }
        # The background job ended before the visible one started: its read was cancelled
        # and its window revoked, so its owner neither joins nor releases another's window.
        assert cancelled.is_set()
        assert client.post(_PREPARE_CORES, json={**background, "numbers": []}).json() == {
            "preparation": "not_owner"
        }
    finally:
        release.set()
    _drain_visible_cores(client)
    assert calls == [(8,), (9,)]
    assert _read(client, 9).json()["core_preview"]["number"] == 9
    assert _read(client, 8).json()["core_preview"] is None
    # The cancelled read keeps its attempt lease, so the walk's next ask does not read 8
    # again before the lease ends.
    walk = {**background, "window": {**background["window"], "id": "walk-again"}}
    again = client.post(_PREPARE_CORES, json=walk).json()
    assert again["preparation"] == "partial" and again["retry_numbers"] == [8]
    assert calls == [(8,), (9,)]
    # Nothing is left running, and only the visible owner releases its window.
    assert client.portal.call(_core_job_state) == (False, "viewport")
    assert client.post(_PREPARE_CORES, json={**walk, "numbers": []}).json() == {
        "preparation": "not_owner"
    }
    assert client.post(_PREPARE_CORES, json={**visible, "numbers": []}).json() == {
        "preparation": "released"
    }
    assert client.portal.call(_core_job_state) == (False, None)


@pytest.mark.parametrize(
    ("first", "second", "numbers"),
    [
        # A background batch already reading a visible row is doing the reader's work.
        ("background", "visible", [8, 9]),
        # Only the reader's own demand preempts, and never another reader's.
        ("visible", "background", [9]),
        ("visible", "visible", [9]),
    ],
)
def test_visible_core_preempts_only_a_background_batch_reading_other_rows(
    pinned_pull: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    first: Literal["visible", "background"],
    second: Literal["visible", "background"],
    numbers: list[int],
) -> None:
    _stand, client = pinned_pull
    entered, release, cancelled = threading.Event(), threading.Event(), threading.Event()

    async def hold_batch() -> None:
        entered.set()
        try:
            assert await held_until(release, 5)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    running, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8,), hold_batch=hold_batch, lane=first
    )
    competitor = {
        **running,
        "window": {**running["window"], "id": "competitor"},
        "numbers": numbers,
        "lane": second,
    }
    try:
        assert entered.wait(5)
        response = client.post(_PREPARE_CORES, json=competitor)
        assert response.status_code == 200 and response.json() == {"preparation": "busy"}
        assert not cancelled.is_set()
        assert client.post(_PREPARE_CORES, json=running).json()["preparation"] == "joined"
    finally:
        release.set()
    _drain_visible_cores(client)
    assert not cancelled.is_set() and calls == [(8,)]
    assert _read(client, 8).json()["core_preview"]["number"] == 8


def test_visible_core_preemption_honors_a_failure_recorded_during_its_checks(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores

    _stand, client = pinned_pull
    entered, fail = threading.Event(), threading.Event()

    async def fail_batch() -> None:
        entered.set()
        assert await held_until(fail, 5)
        raise GhError("GitHub did not answer", state="network_error")

    background, _rest, calls = _visible_core_fixture(
        pinned_pull,
        monkeypatch,
        sibling=True,
        visible=(8,),
        hold_batch=fail_batch,
        lane="background",
    )
    visible = {
        **background,
        "window": {**background["window"], "id": "viewport"},
        "numbers": [9],
        "lane": "visible",
    }
    eligible = pull_cores._eligible  # pyright: ignore[reportPrivateUsage]
    checking, resume = threading.Event(), threading.Event()

    def paused(window: Any) -> Any:
        if window.ask.lane == "visible":
            checking.set()
            assert resume.wait(5)
        return eligible(window)

    monkeypatch.setattr(pull_cores, "_eligible", paused)
    replies: list[Any] = []
    sending = threading.Thread(
        target=lambda: replies.append(client.post(_PREPARE_CORES, json=visible))
    )
    assert client.portal is not None
    try:
        assert entered.wait(5)
        sending.start()
        # The visible batch is checking its rows when the background read fails.
        assert checking.wait(5)
        fail.set()
        deadline = time.monotonic() + 5
        while client.portal.call(_core_job_state)[0] and time.monotonic() < deadline:
            time.sleep(0.01)
        assert client.portal.call(_core_job_state) == (False, "visible-8")
    finally:
        fail.set()
        resume.set()
        sending.join(10)
    assert not sending.is_alive() and len(replies) == 1
    answer = replies[0].json()
    assert answer["preparation"] == "held"
    assert answer["failure"]["outcome"] == "network_error"
    # The source-wide failure hold covers the visible batch: no second provider read.
    _drain_visible_cores(client)
    assert calls == [(8,)]


@pytest.mark.parametrize("retry", [True, False], ids=["reader", "automatic"])
@pytest.mark.parametrize("route", sorted(_RETRY_ROUTES))
def test_each_refresh_route_starts_a_readers_click_where_the_ceiling_does_not_count_it(
    pinned_pull: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    route: str,
    retry: bool,
) -> None:
    """A9 of review A on #737: the unit tests proved the context and the coordinator's copy
    of it, and nothing proved a route enters it, so a handler that dropped ``_whose`` would
    count a reader's Refresh against the process's ceiling unseen.

    The start each route calls is replaced by one that spends where it is called, which is
    where the job it starts would copy its context from.
    """

    import importlib
    import inspect

    from metabrowser.builtin_plugins.github import pull_list_route

    module_name, name, body = _RETRY_ROUTES[route]
    module = importlib.import_module(f"metabrowser.builtin_plugins.github.{module_name}")
    counted: list[tuple[int, int]] = []

    def spend() -> str:
        now = datetime.now(UTC)
        before = (gh_budget.automatic_spent(now), gh_budget.speculative_spent(now))
        gh_budget.spent(5, now=now)
        after = (gh_budget.automatic_spent(now), gh_budget.speculative_spent(now))
        counted.append((after[0] - before[0], after[1] - before[1]))
        return "not_due"

    async def started_async(*_args: object, **_kwargs: object) -> str:
        return spend()

    def started(*_args: object, **_kwargs: object) -> str:
        return spend()

    real = getattr(module, name)
    monkeypatch.setattr(
        module, name, started_async if inspect.iscoroutinefunction(real) else started
    )
    # A page's automatic ask also probes the list, which spends on its own.
    monkeypatch.setattr(pull_list_route, "attend_list", lambda _view: None)
    _stand, client = pinned_pull
    response = client.post(
        f"/api/plugin/github/{route}", json={**body, "retry": retry}, headers=_JSON
    )
    assert response.status_code == 200, response.text
    # A reader's click is not counted; an automatic ask is, and the label set's periodic
    # read is speculative work as well (A1 of review A on #737).
    speculative = 5 if route == "labels-refresh" else 0
    assert counted == ([(0, 0)] if retry else [(5, speculative)])


def test_cores_for_rows_on_screen_are_held_over_the_process_ceiling(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A9 of review A on #737: no test spent the ceiling before asking for visible cores.

    The rows on screen are the visible lane, which the floor does not hold; the ceiling
    and a rate-limit hold do.
    """

    from metabrowser.builtin_plugins.github import pulls

    visible, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8,), lane="visible"
    )
    _stand, client = pinned_pull
    ninth = {**visible, "window": {**visible["window"], "id": "viewport"}, "numbers": [9]}
    assert ninth["lane"] == "visible"
    gh_budget.spent(gh_budget.AUTOMATIC_GRAPHQL_PER_HOUR, now=pulls.utc_now(), resource="graphql")
    assert client.post(_PREPARE_CORES, json=ninth).json()["preparation"] == "held"
    # What the cache covers is answered all the same, with no request.
    assert client.post(_PREPARE_CORES, json=visible).json()["preparation"] == "ready"
    assert calls == [(8,)]
    gh_budget.forget()
    assert client.post(_PREPARE_CORES, json=ninth).json()["preparation"] == "started"
    _drain_visible_cores(client)
    assert calls == [(8,), (9,)]


def test_a_spent_speculative_share_holds_the_cores_walk_and_not_the_rows_on_screen(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A1 of review A on #737: the walk's batches are speculative, and counted as such."""

    from metabrowser.builtin_plugins.github import pulls

    async def spend() -> None:
        gh_budget.spent(1, now=pulls.utc_now(), resource="graphql")

    walk, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8,), hold_batch=spend, lane="background"
    )
    _stand, client = pinned_pull
    _drain_visible_cores(client)
    now = pulls.utc_now()
    assert gh_budget.speculative_spent(now, resource="graphql") == 1
    # What the stand's own reads spent, which were not the walk's.
    others = gh_budget.automatic_spent(now, resource="graphql") - 1
    with gh_budget.speculative():
        gh_budget.spent(gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR - 1, now=now, resource="graphql")
    assert not gh_budget.over_ceiling(now, resource="graphql")
    ninth = {**walk, "window": {**walk["window"], "id": "walk-9"}, "numbers": [9]}
    assert client.post(_PREPARE_CORES, json=ninth).json()["preparation"] == "held"
    assert calls == [(8,)]
    # The same row on screen is read, and its batch is not speculative work.
    on_screen = {**ninth, "window": {**walk["window"], "id": "viewport"}, "lane": "visible"}
    assert client.post(_PREPARE_CORES, json=on_screen).json()["preparation"] == "started"
    _drain_visible_cores(client)
    assert calls == [(8,), (9,)]
    now = pulls.utc_now()
    assert gh_budget.speculative_spent(now, resource="graphql") == (
        gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR
    )
    assert gh_budget.automatic_spent(now, resource="graphql") == (
        others + gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR + 1
    )


def test_the_cores_walk_leaves_a_prefetch_with_work_its_caps_and_spends_what_an_idle_one_leaves(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D1 and D2 of review D on #737: the walk stopped at 8 points an hour whatever the
    prefetch was doing, so a cold walk of 800 rows took about 13 hours, and no test asked
    for a walk batch through ``request_preparation`` with that part spent. Its batches are
    counted as the walk's; while the served repository's prefetch lane has work the walk
    is held once the share less what the lane's caps can still spend is spent, though the
    share has room; with the lane idle it is read."""

    from collections import deque

    from metabrowser.builtin_plugins.github import pull_prefetch, pulls
    from metabrowser.builtin_plugins.github.pull_prefetch import Item
    from metabrowser.builtin_plugins.github.pull_route import pull_host

    async def spend() -> None:
        gh_budget.spent(1, now=pulls.utc_now(), resource="graphql")

    walk, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8,), hold_batch=spend, lane="background"
    )
    _stand, client = pinned_pull
    _drain_visible_cores(client)
    now = pulls.utc_now()
    assert (gh_budget.walk_spent(now), gh_budget.speculative_spent(now, resource="graphql")) == (
        1,
        1,
    )
    host = pull_host(app)
    assert host is not None
    lane = pull_prefetch.lane_of(host.pulls)
    ninth = {**walk, "window": {**walk["window"], "id": "walk-9"}, "numbers": [9]}
    lane.queue = deque([Item("record", 103)])
    try:
        reserve = pull_prefetch.reserved(now, resource="graphql")
        assert reserve == pull_prefetch.WARM_STATUS_PER_HOUR * pull_prefetch.POINTS_PER_STATUS
        with gh_budget.speculative():
            gh_budget.spent(
                gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR - reserve - 1,
                now=now,
                resource="graphql",
            )
        assert (
            gh_budget.speculative_spent(now, resource="graphql")
            < gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR
        )
        assert client.post(_PREPARE_CORES, json=ninth).json()["preparation"] == "held"
        assert calls == [(8,)]
    finally:
        lane.queue.clear()
    # A lane no page asked for reserves nothing: the walk spends what is left of the share.
    assert client.post(_PREPARE_CORES, json=ninth).json()["preparation"] == "started"
    _drain_visible_cores(client)
    assert calls == [(8,), (9,)]
    assert gh_budget.walk_spent(pulls.utc_now()) == 2


@pytest.mark.parametrize("releases", ["done", "failed"])
def test_the_cores_walk_waits_for_a_backfill_that_is_running_or_due_and_runs_once_done(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, releases: str
) -> None:
    """A2 of review A on #761: the walk and the catalog's backfill were first come in
    speculative work's share, so a cold catalog of 5,000 rows, whose Quick Search and ref
    chooser wait for the backfill, read it in about an hour in review A's model. While the
    catalog's backfill has pages and the budget admits them, a background batch is held;
    the rows on screen are not. A backfill whose last refresh failed is not due, so it
    does not hold the walk; once the backfill is done the walk runs."""

    from metabrowser.builtin_plugins.github import pull_cores
    from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
    from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp

    real_catalog, real_listed = pull_cores.read_catalog, pull_cores.read_list_refresh
    done = [False]
    failed: list[PullRefreshStamp] = []

    def catalog(home: Path, slug: str) -> Any:
        state = real_catalog(home, slug)
        if state is None or done[0]:
            return state
        return state.model_copy(update={"done": {**state.done, "all": False}})

    def listed(home: Path, slug: str, name: Any) -> Any:
        return failed[0] if failed else real_listed(home, slug, name)

    monkeypatch.setattr(pull_cores, "read_catalog", catalog)
    monkeypatch.setattr(pull_cores, "read_list_refresh", listed)
    walk, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8,), lane="visible"
    )
    _stand, client = pinned_pull
    _drain_visible_cores(client)
    assert calls == [(8,)]
    ninth = {
        **walk,
        "window": {**walk["window"], "id": "walk-9"},
        "numbers": [9],
        "lane": "background",
    }
    # The backfill has pages and nothing refuses them: the walk waits for it.
    assert client.post(_PREPARE_CORES, json=ninth).json()["preparation"] == "held"
    assert calls == [(8,)]
    if releases == "done":
        # Done, the backfill holds nothing: the walk runs.
        done[0] = True
    else:
        # A backfill whose last refresh failed, longer ago than the failure itself holds
        # the walk, is due only at its retry: it does not hold the walk meanwhile.
        failed.append(
            PullRefreshStamp(
                outcome="network_error", at=utc_stamp(pulls.utc_now() - timedelta(minutes=5))
            )
        )
    assert client.post(_PREPARE_CORES, json=ninth).json()["preparation"] == "started"
    _drain_visible_cores(client)
    assert calls == [(8,), (9,)]


@pytest.mark.parametrize(
    ("outcome", "job_running", "preparation"),
    [
        ("succeeded", False, "held"),
        ("network_error", True, "held"),
        ("network_error", False, "started"),
    ],
)
def test_the_catalog_jobs_written_stamp_says_whether_its_backfill_holds_the_walk(
    pinned_pull: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    outcome: RefreshOutcome,
    job_running: bool,
    preparation: str,
) -> None:
    """B4 of review B on #761: the catalog job writes a stamp after every page, so the walk
    reads one in production, not none. A stamp that succeeded on an unfinished catalog is a
    backfill the next catalog ask resumes, even with no job running, such as one the budget
    paused: the walk waits. A failed one longer ago than the failure holds the walk is due
    only at its retry: the walk waits while that retry, the catalog job, runs, and not
    otherwise."""

    from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
    from metabrowser.builtin_plugins.github.pull_list import write_list_refresh
    from metabrowser.builtin_plugins.github.pull_list_route import catalog_job_key
    from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
    from metabrowser.builtin_plugins.github.pull_route import pull_host

    _unfinished_catalog(monkeypatch)
    walk, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8,), lane="visible"
    )
    stand, client = pinned_pull
    _drain_visible_cores(client)
    assert calls == [(8,)]
    now = pulls.utc_now()
    at = now if outcome == "succeeded" else now - timedelta(minutes=5)
    write_list_refresh(
        stand.published.home,
        stand.published.slug,
        "all",
        PullRefreshStamp(outcome=outcome, at=utc_stamp(at)),
    )
    host = pull_host(app)
    assert host is not None and host.coordinator is not None and client.portal is not None
    coordinator, key = host.coordinator, catalog_job_key(host.pulls.source)
    release: list[asyncio.Event] = []

    async def start_catalog_job() -> None:
        release.append(asyncio.Event())

        async def job() -> None:
            await release[0].wait()

        assert coordinator.start(key, job, network=False) == "started"

    if job_running:
        client.portal.call(start_catalog_job)
    try:
        assert client.post(_PREPARE_CORES, json=_ninth(walk)).json()["preparation"] == preparation
    finally:
        for each in release:
            client.portal.call(each.set)
    _drain_visible_cores(client)
    assert calls == ([(8,)] if preparation == "held" else [(8,), (9,)])


def test_a_walk_held_after_a_rate_limit_lifts_names_no_lapsed_failure(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """B1 of review B on #761: the walk's last failure is kept until a batch succeeds, and a
    held answer named it. After a rate limit lifted, with the walk held for the catalog's
    backfill, it named the lapsed limit, and the panel, which waits for a reset it is told
    of, asked again every second for the rest of the backfill. Held while the limit holds,
    the answer names it, so the panel wakes once at its reset; held for the backfill after,
    it names none."""

    from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
    from metabrowser.builtin_plugins.github.pull_list import write_list_refresh
    from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp

    _unfinished_catalog(monkeypatch)
    walk, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8,), lane="visible"
    )
    stand, client = pinned_pull
    _drain_visible_cores(client)
    home, slug = stand.published.home, stand.published.slug
    clock = [pulls.utc_now()]
    monkeypatch.setattr(pulls, "utc_now", lambda: clock[0])
    reset = utc_stamp(clock[0] + timedelta(seconds=2))
    write_list_refresh(
        home,
        slug,
        "all",
        PullRefreshStamp(
            outcome="rate_limited", message="limit", reset_at=reset, at=utc_stamp(clock[0])
        ),
    )
    during = client.post(_PREPARE_CORES, json=_ninth(walk)).json()
    assert (during["preparation"], during["failure"]["outcome"], during["failure"]["reset_at"]) == (
        "held",
        "rate_limited",
        reset,
    )
    # The limit lifts, and the backfill reads its next page.
    clock[0] += timedelta(seconds=3)
    write_list_refresh(
        home, slug, "all", PullRefreshStamp(outcome="succeeded", at=utc_stamp(clock[0]))
    )
    assert client.post(_PREPARE_CORES, json=_ninth(walk)).json() == {
        "preparation": "held",
        "failure": None,
    }
    assert calls == [(8,)]


def test_visible_core_preempts_a_background_batch_that_reads_none_of_its_rows(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    entries = scenario(stand.origin)["api"]
    rest = {n: entries[f"repos/octo/demo/pulls/{n}"]["body"] for n in (10, 9, 8, 7)}
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    catalog = seed_catalog(repository, list(rest.values()), reader=READER)
    entered, release, cancelled = threading.Event(), threading.Event(), threading.Event()
    calls: list[tuple[int, ...]] = []

    async def graph(_query: str, variables: dict[str, str | int], **_kwargs: Any) -> dict[str, Any]:
        numbers = tuple(int(v) for k, v in variables.items() if k.startswith("n") and k != "name")
        calls.append(numbers)
        if numbers == (9,):
            entered.set()
            try:
                assert await held_until(release, 5)
            except asyncio.CancelledError:
                cancelled.set()
                raise
        result = graph_core_data(rest[8])
        repo = result["repository"]
        repo.pop("pull")
        for i, number in enumerate(numbers):
            # GitHub has no answer for 8, which keeps its attempt lease.
            repo[f"p{i}"] = (
                None if number == 8 else graph_core_data(rest[number])["repository"]["pull"]
            )
        return result

    monkeypatch.setattr(pull_cores, "gh_graphql", graph)

    def ask(owner: str, numbers: list[int], lane: str) -> dict[str, Any]:
        return {
            "state": "all",
            "window": {"id": owner, "generation": catalog.generation("all")},
            "numbers": numbers,
            "lane": lane,
        }

    assert client.post(_PREPARE_CORES, json=ask("lease", [8], "background")).status_code == 202
    _drain_visible_cores(client)
    assert calls == [(8,)]
    # The walk asks for 8 and 9, but reads only 9: 8 is leased.
    walk = ask("walk", [8, 9], "background")
    visible = ask("viewport", [8, 10], "visible")
    assert client.portal is not None
    try:
        assert client.post(_PREPARE_CORES, json=walk).status_code == 202
        assert entered.wait(5) and calls == [(8,), (9,)]
        # The visible batch also asks for 8, which the walk is not reading, so it does not
        # wait for the walk: it preempts it and reads 10.
        response = client.post(_PREPARE_CORES, json=visible)
        assert (response.status_code, response.json()["preparation"]) == (202, "started")
        assert cancelled.is_set()
    finally:
        release.set()
    _drain_visible_cores(client)
    assert calls == [(8,), (9,), (10,)]
    assert client.portal.call(_core_job_state) == (False, "viewport")
    assert client.post(_PREPARE_CORES, json={**visible, "numbers": []}).json() == {
        "preparation": "released"
    }
    settled = client.post(_PREPARE_CORES, json=visible).json()
    assert settled["preparation"] == "partial"
    assert settled["ready_numbers"] == [10] and settled["retry_numbers"] == [8]
    assert calls == [(8,), (9,), (10,)], "8 keeps its lease"
    assert client.portal.call(_core_job_state) == (False, None)


def test_core_request_lane_is_visible_or_background(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    _stand, client = pinned_pull
    ask = {"state": "all", "window": {"id": "lane", "generation": "g"}, "numbers": []}
    for lane in ("viewport", None, 1):
        refused = client.post(_PREPARE_CORES, json={**ask, "lane": lane})
        assert refused.status_code == 400
        assert refused.json()["code"] == "invalid_request"
    for lane in ("visible", "background"):
        assert client.post(_PREPARE_CORES, json={**ask, "lane": lane}).json() == {
            "preparation": "not_owner"
        }


def test_visible_core_attempt_cooldown_ignores_owner_and_filter(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    ask, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, sibling=True, visible=(8, 7))
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    catalog = seed_catalog(repository, list(rest.values()), reader=READER)
    preview = _read(client, 8).json()["core_preview"]
    assert preview is not None
    for state in ("all", "open"):
        rotated = {
            "state": state,
            "window": {"id": f"rotate-{state}", "generation": catalog.generation(state)},
            "numbers": [8],
        }
        response = client.post(_PREPARE_CORES, json=rotated)
        assert response.status_code == 200
        assert response.json() == (
            {"preparation": "ready", "ready_numbers": [8], "skipped_numbers": []}
            if state == "all"
            else {"preparation": "not_owner"}
        )
        assert _read(client, 8).json()["core_preview"] == preview
    assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
        "preparation": "released"
    }
    client.post(_PREPARE_CORES, json=rotated)
    _drain_visible_cores(client)
    assert calls == [(8,)]
    assert client.post(_PREPARE_CORES, json={**rotated, "numbers": []}).json() == {
        "preparation": "not_owner"
    }

    # Overlap alone cannot refetch #8, but it must not stop the unseen #9.
    mixed = {**ask, "window": {**ask["window"], "id": "mixed"}, "numbers": [8, 9]}
    assert client.post(_PREPARE_CORES, json=mixed).status_code == 202
    _drain_visible_cores(client)
    assert calls == [(8,), (9,)]

    corrected = {**rest[8], "title": "Corrected summary at the same timestamp"}
    updated = seed_catalog(repository, [rest[7], corrected, rest[9]], reader=READER)
    changed = {
        **ask,
        "window": {"id": "changed", "generation": updated.generation("all")},
        "numbers": [8],
    }
    assert client.post(_PREPARE_CORES, json=changed).status_code == 202
    _drain_visible_cores(client)
    assert calls == [(8,), (9,), (8,)]


def test_visible_core_mixed_viewport_keeps_durable_overlap_after_freshness_window(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github import pull_cores

    now = 1000.0
    monkeypatch.setattr(pull_cores, "time", SimpleNamespace(monotonic=lambda: now))
    _stand, client = pinned_pull
    ask, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    original = _read(client, 8).json()["core_preview"]
    assert original is not None

    now += 10
    successor = {**ask, "window": {**ask["window"], "id": "scrolled"}, "numbers": [8, 9]}
    assert client.post(_PREPARE_CORES, json=successor).status_code == 202
    _drain_visible_cores(client)
    assert calls == [(8,), (9,)]
    assert _read(client, 8).json()["core_preview"] == original
    assert _read(client, 9).json()["core_preview"]["number"] == 9
    assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
        "preparation": "not_owner"
    }

    now = 1000 + pull_cores.FRESHNESS_WINDOW_S + 1
    assert _read(client, 8).json()["core_preview"] == original
    assert _read(client, 9).json()["core_preview"]["number"] == 9
    assert client.post(_PREPARE_CORES, json=successor).json() == {
        "preparation": "ready",
        "ready_numbers": [8, 9],
        "skipped_numbers": [],
    }


def test_visible_core_stale_competitor_preserves_ready_window(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand, client = pinned_pull
    first, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    preview = _read(client, 8).json()["core_preview"]
    assert preview is not None
    stale = {
        **first,
        "window": {"id": "second-tab", "generation": f"old-{first['window']['generation']}"},
        "numbers": [9],
    }
    response = client.post(_PREPARE_CORES, json=stale)
    assert response.status_code == 200 and response.json() == {"preparation": "not_owner"}
    assert _read(client, 8).json()["core_preview"] == preview and calls == [(8,)]

    replacement = {**stale, "window": {**first["window"], "id": "second-tab"}}
    response = client.post(_PREPARE_CORES, json=replacement)
    assert response.status_code == 202 and response.json() == {
        "preparation": "started",
        "status_route": "/api/plugin/github/pull?number=9",
    }
    _drain_visible_cores(client)
    assert client.post(_PREPARE_CORES, json={**first, "numbers": []}).json() == {
        "preparation": "not_owner"
    }
    assert _read(client, 8).json()["core_preview"] == preview
    assert _read(client, 9).json()["core_preview"]["number"] == 9 and calls == [(8,), (9,)]


def test_visible_core_release_during_last_worker_prevents_adoption(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores

    _stand, client = pinned_pull
    ask, rest, _calls = _visible_core_fixture(pinned_pull, monkeypatch)
    assert _read(client, 8).json()["core_preview"]["comparison_state"] == "not_started"
    catalog_entered, catalog_release = threading.Event(), threading.Event()
    fresh_entered, fresh_release = threading.Event(), threading.Event()
    real_check = pull_cores.CoreWindow.catalog_matches

    def held_check(window: pull_cores.CoreWindow, number: int) -> bool:
        catalog_entered.set()
        assert catalog_release.wait(5)
        return real_check(window, number)

    async def fresh(_query: str, _variables: Any, **_kwargs: Any) -> dict[str, Any]:
        fresh_entered.set()
        assert await held_until(fresh_release, 5)
        return graph_core_data(rest[8])

    monkeypatch.setattr(pull_cores.CoreWindow, "catalog_matches", held_check)
    monkeypatch.setattr(pulls, "gh_graphql", fresh)
    replies: list[Any] = []
    selecting = threading.Thread(
        target=lambda: replies.append(
            client.post(
                "/api/plugin/github/pull-refresh",
                json={"number": 8, "retry": True, "wait_core": True},
            )
        )
    )
    selecting.start()
    try:
        assert catalog_entered.wait(5)
        replacement = {**ask, "window": {**ask["window"], "id": "new-window"}}
        assert client.post(_PREPARE_CORES, json=replacement).json() == {
            "preparation": "ready",
            "ready_numbers": [8],
            "skipped_numbers": [7],
        }
        assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
            "preparation": "released"
        }
        catalog_release.set()
        assert fresh_entered.wait(5)
        pending = _read(client, 8).json()
        assert pending["refreshing"] and pending["core_preview"]["number"] == 8
    finally:
        catalog_release.set()
        fresh_release.set()
        selecting.join(10)
    assert not selecting.is_alive() and len(replies) == 1 and replies[0].status_code == 202


@pytest.mark.parametrize("when", ["initial", "viewer", "final"])
def test_visible_core_observed_reader_change_revokes_old_viewer_sibling(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    _stand, client = pinned_pull
    _ask, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, sibling=True)
    assert _read(client, 9).json()["core_preview"]["reader"] == f"gh:{READER}"
    accounts = 0

    async def account() -> str:
        nonlocal accounts
        accounts += 1
        return "changed" if when == "initial" or (when == "final" and accounts == 2) else READER

    async def graph(_query: str, _variables: Any, **_kwargs: Any) -> dict[str, Any]:
        return graph_core_data(
            rest[8], reader="changed" if when in {"initial", "viewer"} else READER
        )

    monkeypatch.setattr(pulls, "active_account", account)
    monkeypatch.setattr(pulls, "gh_graphql", graph)
    started = client.post(
        "/api/plugin/github/pull-refresh", json={"number": 8, "retry": True, "wait_core": True}
    )
    assert started.status_code == 202
    _drain_visible_cores(client)
    assert _read(client, 9).json()["core_preview"] is None and calls == [(8, 9)]
    selected = _read(client, 8).json()
    if when == "initial":
        assert selected["record"]["reader"] == "gh:changed"
    else:
        assert (
            selected["record"] is None and selected["last_refresh"]["outcome"] == "account_changed"
        )


@pytest.mark.parametrize(
    "stamp,visible", [("2000-01-01T00:00:00Z", False), ("2090-01-01T00:00:00Z", True)]
)
def test_visible_core_requires_provider_at_least_as_new_as_admitted_row(
    pinned_pull: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    stamp: str,
    visible: bool,
) -> None:
    _stand, client = pinned_pull
    _ask, _rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, provider_stamp=stamp)
    preview = _read(client, 8).json()["core_preview"]
    assert (preview is not None) is visible and calls == [(8,)]
    if preview is not None:
        assert preview["pull"]["updated_at"] == stamp


def test_visible_core_does_not_follow_an_untrustworthy_record_entry(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    stand, client = pinned_pull
    _ask, _rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, untrustworthy=True)
    assert calls == [(8,)] and _read(client, 8).json()["core_preview"]["number"] == 8
    bad = blob_path(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "8")
    assert bad is not None and bad.is_symlink()
    assert not (stand.published.home / "missing-untrusted-target").exists()


@pytest.mark.parametrize(
    "field,value",
    [("updated_at", "2090-01-01T00:00:00Z"), ("title", "Corrected summary title")],
    ids=["changed-timestamp", "same-timestamp-summary"],
)
def test_visible_core_keeps_stale_display_but_changed_row_requires_revalidation(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, field: str, value: str
) -> None:
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_row
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    ask, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch)
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    appended = [*rest.values(), {**rest[7], "number": 6}]
    catalog = seed_catalog(repository, appended, reader=READER)
    assert catalog.generation("all") == ask["window"]["generation"]
    assert client.post(_PREPARE_CORES, json=ask).json() == {
        "preparation": "ready",
        "ready_numbers": [8],
        "skipped_numbers": [7],
    }
    before = _read(client, 8)
    assert before.json()["core_preview"] is not None

    prepended = [*appended, {**rest[7], "number": 109}]
    shifted = seed_catalog(repository, prepended, reader=READER)
    assert shifted.epoch == catalog.epoch
    assert shifted.revision == catalog.revision + 1
    assert shifted.generations == {
        **catalog.generations,
        "all": catalog.generations["all"] + 1,
        "open": catalog.generations["open"] + 1,
    }
    assert _read(client, 8, etag=before.headers["etag"]).status_code == 304
    # A new token with an old generation is not an admitted preparation. Replaying
    # the old exact ask does not grant a ready receipt or revoke the held description.
    stale = {**ask, "window": {**ask["window"], "id": "stale-after-prepend"}}
    assert client.post(_PREPARE_CORES, json=stale).json() == {"preparation": "not_owner"}
    assert client.post(_PREPARE_CORES, json=ask).json() == {"preparation": "not_owner"}
    assert _read(client, 8).json()["core_preview"] == before.json()["core_preview"]

    corrected = {**rest[8], field: value}
    changed = [corrected if item["number"] == 8 else item for item in prepended]
    catalog = seed_catalog(repository, changed, reader=READER)
    assert catalog.generation("all") != shifted.generation("all")
    stored = catalog_row(repository.home, repository.slug, 8)
    assert stored is not None
    assert (stored.updated_at, stored.title) == (corrected["updated_at"], corrected["title"])
    assert client.post(_PREPARE_CORES, json=ask).json() == {"preparation": "not_owner"}
    # The old description remains readable, but its fingerprint cannot claim this
    # newly changed catalog row as prepared.
    assert _read(client, 8).json()["core_preview"] == before.json()["core_preview"]
    assert calls == [(8,)]
