"""Split part 5 of ``tests/test_github_pulls.py`` for balanced CI sharding."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import gh_lists, pull_catalog, pulls
from metabrowser.builtin_plugins.github.gh import (
    GhError,
    GhFailureState,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    PullRecord,
    PullRefreshStamp,
    PullRefreshTiming,
    read_pull_record,
    write_pull_record,
    write_pull_refresh,
)
from metabrowser.builtin_plugins.github.served_pull import (
    ServedPull,
    ServedPulls,
)
from metabrowser.mirror_refresh import (
    drain_refreshes,
    mirror_session,
)
from metabrowser.server import app
from tests.github_pull_fixture import (
    FETCHED_AT,
    READER,
    blob_path,
    delete_blob_entry,
    delete_repo_op,
    graph_core_data,
    put_raw_blob,
    scenario,
)
from tests.github_pulls_support import pinned_pull as pinned_pull
from tests.github_pulls_support import pub_drain_visible_cores as _drain_visible_cores
from tests.github_pulls_support import pub_JSON as _JSON
from tests.github_pulls_support import pub_PREPARE_CORES as _PREPARE_CORES
from tests.github_pulls_support import pub_read as _read
from tests.github_pulls_support import pub_Stand as _Stand
from tests.github_pulls_support import pub_timeline_page as _timeline_page
from tests.github_pulls_support import pub_TIMELINE_REFRESH_ROUTE as _TIMELINE_REFRESH_ROUTE
from tests.github_pulls_support import pub_TIMELINE_ROUTE as _TIMELINE_ROUTE
from tests.github_pulls_support import pub_visible_core_fixture as _visible_core_fixture
from tests.github_pulls_support import stand as stand
from tests.loop_gate import held_until
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def test_visible_core_revokes_staged_reader_while_failure_stamp_is_held(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand, client = pinned_pull
    _ask, rest, _calls = _visible_core_fixture(pinned_pull, monkeypatch, sibling=True)
    final_entered, final_release = threading.Event(), threading.Event()
    stamp_entered, stamp_release = threading.Event(), threading.Event()
    actual_keep_stamp = pulls._keep_stamp
    accounts = 0

    async def account() -> str:
        nonlocal accounts
        accounts += 1
        if accounts == 1:
            return READER
        assert accounts == 2
        final_entered.set()
        assert await held_until(final_release, 5)
        return "changed"

    async def graph(_query: str, _variables: Any, **_kwargs: Any) -> dict[str, Any]:
        return graph_core_data(rest[8])

    def held_stamp(
        published: Any,
        number: int,
        fields: dict[str, Any],
        expected: Any,
        timing: PullRefreshTiming | None = None,
    ) -> None:
        if number == 8 and fields["outcome"] == "account_changed":
            stamp_entered.set()
            assert stamp_release.wait(5)
        actual_keep_stamp(published, number, fields, expected, timing)

    monkeypatch.setattr(pulls, "active_account", account)
    monkeypatch.setattr(pulls, "gh_graphql", graph)
    monkeypatch.setattr(pulls, "_keep_stamp", held_stamp)
    try:
        started = client.post(
            "/api/plugin/github/pull-refresh", json={"number": 8, "retry": True, "wait_core": True}
        )
        assert started.status_code == 202 and final_entered.wait(5)
        first = _read(client, 8)
        preview = first.json()["core_preview"]
        assert preview["reader"] == f"gh:{READER}" and preview["comparison_state"] == "pending"
        assert _read(client, 9).json()["core_preview"]["reader"] == f"gh:{READER}"

        final_release.set()
        assert stamp_entered.wait(5)
        pending = _read(client, 8, etag=first.headers["etag"])
        assert pending.status_code == 200 and pending.headers["etag"] != first.headers["etag"]
        assert pending.json()["refreshing"] is True
        assert pending.json()["record"] is None and pending.json()["core_preview"] is None
        assert _read(client, 9).json()["core_preview"] is None
    finally:
        final_release.set()
        stamp_release.set()
        _drain_visible_cores(client)
    selected = _read(client, 8).json()
    assert (
        selected["core_preview"] is None
        and selected["last_refresh"]["outcome"] == "account_changed"
    )


def test_visible_core_batch_keeps_unchanged_member_after_sibling_update(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    entered, release = threading.Event(), threading.Event()

    async def hold_batch() -> None:
        entered.set()
        assert await held_until(release, 5)

    ask, rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, hold_batch=hold_batch
    )
    try:
        assert entered.wait(5)
        repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
        changed = {**rest[9], "updated_at": "2090-01-01T00:00:00Z"}
        catalog = seed_catalog(repository, [rest[7], rest[8], changed], reader=READER)
        assert catalog.generation("all") != ask["window"]["generation"]
    finally:
        release.set()
        _drain_visible_cores(client)
    stable = _read(client, 8).json()
    assert stable["record"] is None and stable["core_preview"] is not None
    assert stable["core_preview"]["number"] == 8
    assert _read(client, 9).json()["core_preview"] is None
    assert calls == [(8, 9)]


def test_visible_core_adopted_display_keeps_stale_cache_until_selected_refresh(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    ask, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, sibling=True)
    held = _read(client, 8)
    prepared = held.json()["core_preview"]
    assert prepared["comparison_state"] == "not_started"
    assert _read(client, 9).json()["core_preview"] is not None
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    corrected = {**rest[9], "title": "Corrected sibling summary"}
    members = [rest[7], rest[8], corrected]
    corrected_catalog = seed_catalog(repository, members, reader=READER)
    assert corrected_catalog.generation("all") != ask["window"]["generation"]
    assert _read(client, 9).json()["core_preview"]["pull"]["title"] == rest[9]["title"]
    assert _read(client, 8, etag=held.headers["etag"]).status_code == 304
    opted = f"/api/plugin/github/pull?number=8&wait_full_after={prepared['revision']}"

    async def unexpected_wait(_served: ServedPull, _preview: Any) -> bool:
        pytest.fail("a prepared or adopted description cannot take the settlement lease")

    monkeypatch.setattr(ServedPull, "wait_for_full", unexpected_wait)
    assert client.get(opted).json()["core_preview"] == prepared
    fresh_entered, fresh_release = threading.Event(), threading.Event()
    new_body = {
        **rest[8],
        "updated_at": "2090-01-01T00:00:00Z",
        "body": "Fresh selected description",
    }

    async def fresh(_query: str, _variables: Any, **_kwargs: Any) -> dict[str, Any]:
        fresh_entered.set()
        assert await held_until(fresh_release, 5)
        return graph_core_data(new_body)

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
        assert fresh_entered.wait(5)
        pending = client.get(opted).json()
        assert pending["refreshing"] and pending["core_preview"] == prepared
        assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
            "preparation": "released"
        }
        appended = [*members, {**rest[7], "number": 6}]
        catalog = seed_catalog(repository, appended, reader=READER)
        assert catalog.generation("all") == corrected_catalog.generation("all")
        unchanged = _read(client, 8)
        assert unchanged.json()["core_preview"] == prepared
        prepended = [*appended, {**rest[7], "number": 109}]
        shifted = seed_catalog(repository, prepended, reader=READER)
        assert shifted.epoch == catalog.epoch
        assert shifted.generation("all") != catalog.generation("all")
        assert _read(client, 8, etag=unchanged.headers["etag"]).status_code == 304
        changed = [new_body if item["number"] == 8 else item for item in prepended]
        catalog = seed_catalog(repository, changed, reader=READER)
        assert catalog.generation("all") != shifted.generation("all")
        # The stale durable description remains useful until the selected read
        # publishes its new core. An unrelated catalog write cannot blank it.
        assert _read(client, 8, etag=unchanged.headers["etag"]).status_code == 304
        assert _read(client, 8).json()["core_preview"] == prepared
    finally:
        fresh_release.set()
        selecting.join(10)
    assert not selecting.is_alive() and len(replies) == 1 and replies[0].status_code == 202
    _drain_visible_cores(client)
    final = _read(client, 8).json()
    assert not final["refreshing"] and final["core_preview"] is None
    assert final["record"]["pull"]["body"] == "Fresh selected description"
    assert calls == [(8, 9)]


def test_visible_core_competitor_waits_for_selected_acquisition_to_settle(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github import pull_cores
    from metabrowser.builtin_plugins.github.pull_route import pull_host

    now = 1000.0
    monkeypatch.setattr(pull_cores, "time", SimpleNamespace(monotonic=lambda: now))
    _stand, client = pinned_pull
    ask, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, sibling=True)
    ready = _read(client, 9).json()["core_preview"]
    assert ready is not None
    competitor = {**ask, "window": {**ask["window"], "id": "next-window"}, "numbers": [9]}
    final_entered, final_release = threading.Event(), threading.Event()
    accounts = 0

    async def account() -> str:
        nonlocal accounts
        accounts += 1
        if accounts == 2:
            final_entered.set()
            assert await held_until(final_release, 5)
        return READER

    async def graph(_query: str, variables: Any, **_kwargs: Any) -> dict[str, Any]:
        assert variables["number"] == 8
        return graph_core_data(rest[8])

    def selected_state() -> tuple[bool, bool, int]:
        host = pull_host(app)
        assert host is not None and host.coordinator is not None
        return host.running(8), host.coordinator.slot().locked(), host.pulls.foreground_intents

    monkeypatch.setattr(pulls, "active_account", account)
    monkeypatch.setattr(pulls, "gh_graphql", graph)
    try:
        selected = client.post(
            "/api/plugin/github/pull-refresh", json={"number": 8, "retry": True, "wait_core": True}
        )
        assert selected.status_code == 202 and final_entered.wait(5)
        assert selected.json()["pull"]["core_preview"]["comparison_state"] == "pending"
        assert client.portal is not None
        assert client.portal.call(selected_state) == (True, False, 0)
        assert _read(client, 8).json()["record"] is None
        refused = client.post(_PREPARE_CORES, json=competitor)
        assert refused.status_code == 200 and refused.json() == {
            "preparation": "ready",
            "ready_numbers": [9],
            "skipped_numbers": [],
        }
        assert _read(client, 9).json()["core_preview"] == ready and calls == [(8, 9)]
        assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
            "preparation": "released"
        }
        assert _read(client, 9).json()["core_preview"] == ready
    finally:
        final_release.set()
        _drain_visible_cores(client)
    assert _read(client, 8).json()["record"]["number"] == 8
    client.post(_PREPARE_CORES, json=competitor)
    _drain_visible_cores(client)
    assert _read(client, 9).json()["core_preview"] == ready and calls == [(8, 9)]

    now += pull_cores.FRESHNESS_WINDOW_S
    admitted = client.post(_PREPARE_CORES, json=competitor)
    assert admitted.status_code == 200 and admitted.json()["preparation"] == "ready"
    assert _read(client, 9).json()["core_preview"] == ready
    assert calls == [(8, 9)]


@pytest.mark.parametrize("number", [8, 9], ids=["matching", "unrelated"])
def test_visible_core_running_batch_drains_before_selected_refresh(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, number: int
) -> None:
    stand, client = pinned_pull
    batch_entered, cleanup_entered, cleanup_release = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )
    fresh_entered, fresh_release = threading.Event(), threading.Event()

    async def hold_batch() -> None:
        batch_entered.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            cleanup_entered.set()
            assert await held_until(cleanup_release, 5)
            raise

    ask, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, hold_batch=hold_batch)
    fresh_rest = (
        rest[8] if number == 8 else scenario(stand.origin)["api"]["repos/octo/demo/pulls/9"]["body"]
    )

    async def fresh(_query: str, variables: Any, **_kwargs: Any) -> dict[str, Any]:
        assert variables["number"] == number
        fresh_entered.set()
        assert await held_until(fresh_release, 5)
        return graph_core_data(fresh_rest)

    monkeypatch.setattr(pulls, "gh_graphql", fresh)
    replies: list[Any] = []
    selecting = threading.Thread(
        target=lambda: replies.append(
            client.post(
                "/api/plugin/github/pull-refresh",
                json={"number": number, "retry": True, "wait_core": True},
            )
        )
    )
    assert batch_entered.wait(5)
    selecting.start()
    try:
        assert cleanup_entered.wait(5)
        # Read through the same server loop while cancellation cleanup is held.
        pending = _read(client, number).json()
        assert not pending["refreshing"] and pending["core_preview"] is None
        assert not fresh_entered.is_set()
        assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
            "preparation": "not_owner"
        }
        cleanup_release.set()
        assert fresh_entered.wait(5)
        assert _read(client, 8).json()["core_preview"] is None
    finally:
        cleanup_release.set()
        fresh_release.set()
        selecting.join(10)
    assert not selecting.is_alive() and len(replies) == 1 and replies[0].status_code == 202
    _drain_visible_cores(client)
    final = _read(client, number).json()
    assert final["record"]["pull"]["number"] == number and not final["refreshing"]
    assert final["core_preview"] is None and calls == [(8,)]


async def _drain_app() -> None:
    await drain_refreshes(app, timeout_s=5.0)


def test_timeline_bounds_and_reuses_the_ordered_discussion(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_timeline
    from metabrowser.builtin_plugins.github.pull_timeline import PULL_TIMELINE_BLOB_KIND
    from metabrowser.mirror_refresh import refresh_coordinator

    stand, client = pinned_pull
    home, slug = stand.published.home, stand.published.slug
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    ident = (1 << 53) + 1
    comment = record.issue_comments[0].model_copy(update={"id": ident})
    record = record.model_copy(update={"issue_comments": (comment,), "projection_version": 0})
    write_pull_record(home, slug, record)
    record_path = blob_path(home, slug, PULL_RECORD_BLOB_KIND, "7")
    assert record_path is not None
    before = record_path.read_bytes()
    envelope = _read(client, 7).json()
    revision = envelope["record_revision"]
    assert envelope["record"]["issue_comments"][0]["timeline_id"] == str(ident)
    assert (
        client.get(
            "/api/plugin/github/pull-markdown",
            params={"number": 7, "part": f"issue_comment/{ident}"},
        ).status_code
        == 200
    )
    page_one = [
        {
            "__typename": "PullRequestCommit",
            "commit": {
                "oid": record.pull.head.sha,
                "messageHeadline": "A subject",
                "committedDate": record.pull.created_at,
            },
        },
        {"__typename": "IssueComment", "fullDatabaseId": ident},
        {"__typename": "PullRequestReview", "state": "PENDING", "fullDatabaseId": None},
        *({"__typename": "IssueComment", "fullDatabaseId": value} for value in range(1, 98)),
    ]
    page_two = [
        {"__typename": "IssueComment", "fullDatabaseId": str(ident)},
        {
            "__typename": "PullRequestReview",
            "state": "APPROVED",
            "fullDatabaseId": str(record.reviews[0].id),
        },
        *({"__typename": "IssueComment", "fullDatabaseId": value} for value in range(98, 196)),
    ]
    cursors: list[str | None] = []

    async def graph(
        query: str, variables: dict[str, Any], *, max_bytes: int, **_kwargs: Any
    ) -> dict[str, Any]:
        assert "first: 100" in query and "fullDatabaseId" in query
        assert "baseRefName" in query and "baseRefOid" not in query
        assert max_bytes == pull_timeline.MAX_PROVIDER_BYTES
        assert [variables[key] for key in ("owner", "name", "number")] == ["octo", "demo", 7]
        cursor = variables["cursor"]
        cursors.append(cursor)
        if cursor is None:
            assert "closingIssuesReferences" in query and "reviewThreads" in query
            return _timeline_page(record, page_one, "page-two")
        assert cursor == "page-two"
        assert "closingIssuesReferences" not in query and "reviewThreads" not in query
        return _timeline_page(record, page_two, "still-more")

    monkeypatch.setattr(pull_timeline, "gh_graphql", graph)
    pull_timeline.forget()
    ask = {"number": 7, "record_revision": revision}
    cached_miss = client.get(_TIMELINE_ROUTE, params=ask)
    assert cached_miss.status_code == 200 and cached_miss.headers["cache-control"] == "no-store"
    assert cached_miss.json() == {
        "record_revision": revision,
        "state": "unavailable",
        "events": [],
        "refreshing": False,
        "hold": None,
        "last_refresh": None,
    }
    assert (
        client.get(
            _TIMELINE_ROUTE, params=ask, headers={"if-none-match": cached_miss.headers["etag"]}
        ).status_code
        == 304
    )
    assert (
        client.post(
            _TIMELINE_REFRESH_ROUTE, json={**ask, "retry": "true"}, headers=_JSON
        ).status_code
        == 400
    )
    assert cursors == []
    coordinator = refresh_coordinator(app)
    assert coordinator is not None and client.portal is not None
    started = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
    assert started.status_code == 202 and started.headers["cache-control"] == "no-store"
    assert started.json()["refresh"] == "started"
    assert (
        started.json()["status_route"] == f"{_TIMELINE_ROUTE}?number=7&record_revision={revision}"
    )
    client.portal.call(_drain_app)
    response = client.get(_TIMELINE_ROUTE, params=ask)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    timeline = response.json()
    assert timeline["record_revision"] == revision and timeline["state"] == "partial"
    assert timeline["refreshing"] is False and "retryable" not in timeline
    events = timeline["events"]
    assert len(events) == 198
    assert [item["kind"] for item in events[:2]] == ["commit", "comment"]
    assert events[1] == {"kind": "comment", "id": str(ident)}
    assert [item["kind"] for item in events if item["kind"] == "review"] == ["review"]
    assert cursors == [None, "page-two"]
    assert record_path.read_bytes() == before
    cache = blob_path(home, slug, PULL_TIMELINE_BLOB_KIND, "7")
    assert cache is not None and cache.is_file()
    held = cache.read_bytes()
    assert client.get(_TIMELINE_ROUTE, params=ask).json() == timeline
    assert (
        client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON).json()["refresh"] == "not_due"
    )

    # Text and base-tip changes alter the full revision while preserving timeline inputs.
    advanced = record.pull.base.model_copy(update={"sha": "f" * 40})
    newer = record.model_copy(
        update={"pull": record.pull.model_copy(update={"body": "Edit", "base": advanced})}
    )
    write_pull_record(home, slug, newer)
    next_revision = _read(client, 7).json()["record_revision"]
    assert next_revision != revision
    assert client.get(_TIMELINE_ROUTE, params=ask).json()["state"] == "unavailable"
    reused = client.get(
        _TIMELINE_ROUTE, params={"number": 7, "record_revision": next_revision}
    ).json()
    assert reused["state"] == "partial" and reused["record_revision"] == next_revision
    assert reused["events"] == timeline["events"]
    retargeted = advanced.model_copy(update={"ref": "another-target"})
    write_pull_record(
        home,
        slug,
        newer.model_copy(update={"pull": newer.pull.model_copy(update={"base": retargeted})}),
    )
    retargeted_revision = _read(client, 7).json()["record_revision"]
    assert (
        client.get(
            _TIMELINE_ROUTE,
            params={"number": 7, "record_revision": retargeted_revision},
        ).json()["state"]
        == "unavailable"
    )
    assert cursors == [None, "page-two"] and cache.read_bytes() == held


def test_timeline_refuses_a_changed_viewer_or_superseded_record(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_timeline
    from metabrowser.builtin_plugins.github.pull_timeline import PULL_TIMELINE_BLOB_KIND

    stand, client = pinned_pull
    home, slug = stand.published.home, stand.published.slug
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    revision = _read(client, 7).json()["record_revision"]
    ask = {"number": 7, "record_revision": revision}
    cursors: list[str | None] = []
    failure = "viewer"

    async def graph(_query: str, variables: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        cursor = variables["cursor"]
        cursors.append(cursor)
        if cursor is None:
            return _timeline_page(
                record,
                [{"__typename": "IssueComment", "fullDatabaseId": "7"}],
                "page-two",
            )
        if failure == "viewer":
            return _timeline_page(record, [], None, reader="someone-else")
        if failure == "target":
            return _timeline_page(record, [], None, base_ref="another-target")
        if failure == "malformed":
            return _timeline_page(record, [{"__typename": "IssueComment"}], None)
        newer = record.model_copy(update={"pull": record.pull.model_copy(update={"body": "Edit"})})
        await asyncio.to_thread(write_pull_record, home, slug, newer)
        return _timeline_page(record, [], None)

    monkeypatch.setattr(pull_timeline, "gh_graphql", graph)
    assert client.portal is not None
    for reason in ("viewer", "target", "malformed", "superseded"):
        pull_timeline.forget()
        failure = reason
        started = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
        assert started.status_code == 202
        client.portal.call(_drain_app)
        got = client.get(_TIMELINE_ROUTE, params=ask).json()
        assert got["state"] == "unavailable" and got["events"] == []
        assert "retryable" not in got
        assert blob_path(home, slug, PULL_TIMELINE_BLOB_KIND, "7") is None
    assert client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON).status_code == 200
    assert cursors == [None, "page-two"] * 4


def test_timeline_coordinator_cancel_stops_a_held_second_page(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_timeline
    from metabrowser.builtin_plugins.github.pull_timeline import PULL_TIMELINE_BLOB_KIND
    from metabrowser.mirror_refresh import refresh_coordinator

    stand, client = pinned_pull
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    revision = _read(client, 7).json()["record_revision"]
    ask = {"number": 7, "record_revision": revision}
    started = asyncio.Event()
    cancelled = False

    async def graph(_query: str, variables: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        nonlocal cancelled
        if variables["cursor"] is None:
            return _timeline_page(
                record,
                [{"__typename": "IssueComment", "fullDatabaseId": "7"}],
                "page-two",
            )
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled = True
            raise
        raise AssertionError("the cancelled coordinator job kept its provider process")

    monkeypatch.setattr(pull_timeline, "gh_graphql", graph)
    pull_timeline.forget()
    assert client.portal is not None
    # POST returns 202 immediately without blocking the HTTP worker on GraphQL.
    first = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
    assert first.status_code == 202 and first.json()["refresh"] == "started"
    # Second POST joins the single-flight coordinator job instead of spawning another.
    second = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
    assert second.status_code == 202 and second.json()["refresh"] == "joined"
    client.portal.call(started.wait)
    assert client.get(_TIMELINE_ROUTE, params=ask).json()["refreshing"] is True
    coordinator = refresh_coordinator(app)
    assert coordinator is not None
    job = coordinator.job(
        pull_timeline.timeline_job_key(stand.published.source.normalized, 7, revision)
    )
    assert job is not None

    async def cancel_job() -> None:
        job.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await job

    client.portal.call(cancel_job)
    assert cancelled
    assert (
        blob_path(stand.published.home, stand.published.slug, PULL_TIMELINE_BLOB_KIND, "7") is None
    )


def test_timeline_persists_partial_prefix_with_backoff_and_upgrades_on_retry(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_timeline
    from metabrowser.builtin_plugins.github.pull_timeline import PULL_TIMELINE_BLOB_KIND

    stand, client = pinned_pull
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    revision = _read(client, 7).json()["record_revision"]
    ask = {"number": 7, "record_revision": revision}
    first = {"kind": "comment", "id": "7"}
    provider_error: Exception | None = None
    failure_cursor: str | None = None
    cursors: list[str | None] = []

    async def graph(_query: str, variables: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        cursor = variables["cursor"]
        cursors.append(cursor)
        if provider_error is not None and cursor == failure_cursor:
            if isinstance(provider_error, TimeoutError):
                await asyncio.Event().wait()
            raise provider_error
        if cursor is None:
            return _timeline_page(
                record, [{"__typename": "IssueComment", "fullDatabaseId": "7"}], "page-two"
            )
        return _timeline_page(record, [{"__typename": "IssueComment", "fullDatabaseId": "8"}], None)

    monkeypatch.setattr(pull_timeline, "gh_graphql", graph)
    pull_timeline.forget()
    assert client.portal is not None

    # Page 1 transient network error leaves no disk blob, marks retryable + backoff.
    network_error = GhError("connection reset", state="network_error")
    provider_error = network_error
    assert client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON).status_code == 202
    client.portal.call(_drain_app)
    after_p1_fail = client.get(_TIMELINE_ROUTE, params=ask).json()
    assert after_p1_fail["state"] == "unavailable" and after_p1_fail["retryable"] is True
    assert after_p1_fail["hold"] is not None and after_p1_fail["retry_after_s"] >= 1
    # Automatic ask during backoff returns 200 not_due without spawning gh.
    assert (
        client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON).json()["refresh"] == "not_due"
    )

    # Page 2 transient network/timeout error PERSISTS verified page 1 with retryable=True!
    failure_cursor = "page-two"
    with monkeypatch.context() as fast:
        fast.setattr(pull_timeline, "TIMEOUT_S", 0.2)
        for error in (network_error, TimeoutError()):
            pull_timeline.forget()
            provider_error = error
            assert (
                client.post(
                    _TIMELINE_REFRESH_ROUTE, json={**ask, "retry": True}, headers=_JSON
                ).status_code
                == 202
            )
            client.portal.call(_drain_app)
            partial_ans = client.get(_TIMELINE_ROUTE, params=ask).json()
            assert partial_ans["state"] == "partial"
            assert partial_ans["events"] == [first]
            assert partial_ans["retryable"] is True
            assert (
                blob_path(stand.published.home, stand.published.slug, PULL_TIMELINE_BLOB_KIND, "7")
                is not None
            )

    # Non-retryable terminal errors do not mark retryable.
    for error in (
        GhError("gh missing", state="gh_missing"),
        GhError("sign in", state="not_logged_in"),
    ):
        pull_timeline.forget()
        failure_cursor = None
        provider_error = error
        # Remove earlier partial blob to test clean terminal failure.
        p = blob_path(stand.published.home, stand.published.slug, PULL_TIMELINE_BLOB_KIND, "7")
        if p is not None and p.exists():
            p.unlink()
        assert (
            client.post(
                _TIMELINE_REFRESH_ROUTE, json={**ask, "retry": True}, headers=_JSON
            ).status_code
            == 202
        )
        client.portal.call(_drain_app)
        terminal = client.get(_TIMELINE_ROUTE, params=ask).json()
        assert terminal["state"] == "unavailable" and "retryable" not in terminal

    # Explicit retry once provider recovers upgrades cleanly to complete and persists.
    pull_timeline.forget()
    provider_error = None
    assert (
        client.post(_TIMELINE_REFRESH_ROUTE, json={**ask, "retry": True}, headers=_JSON).status_code
        == 202
    )
    client.portal.call(_drain_app)
    complete = client.get(_TIMELINE_ROUTE, params=ask).json()
    assert complete["state"] == "complete"
    assert complete["events"] == [first, {"kind": "comment", "id": "8"}]
    assert "retryable" not in complete
    saved_cache = blob_path(
        stand.published.home, stand.published.slug, PULL_TIMELINE_BLOB_KIND, "7"
    )
    assert saved_cache is not None and saved_cache.is_file()


def test_durable_core_batches_cross_viewports_and_restart_offline(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    first, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch, visible=(8, 7))
    # Deliberately more total candidates than both the transport batch and this
    # reduced transient attempt capacity. Successful batches must free that budget.
    monkeypatch.setattr(pull_cores, "_MAX_CORE_ATTEMPTS", 8)
    for number in range(20, 36):
        rest[number] = {
            **rest[8],
            "number": number,
            "title": f"Work {number}",
            "body": f"Description {number}",
        }
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    catalog = seed_catalog(repository, list(rest.values()), reader=READER)
    for offset in (20, 28):
        numbers = list(range(offset, offset + 8))
        ask = {
            "state": "all",
            "window": {"id": f"batch-{offset}", "generation": catalog.generation("all")},
            "numbers": numbers,
        }
        assert client.post(_PREPARE_CORES, json=ask).status_code == 202
        _drain_visible_cores(client)
        assert client.post(_PREPARE_CORES, json=ask).json() == {
            "preparation": "ready",
            "ready_numbers": numbers,
            "skipped_numbers": [],
        }
        assert client.post(_PREPARE_CORES, json={**ask, "numbers": []}).json() == {
            "preparation": "released"
        }
    assert calls == [(8,), tuple(range(20, 28)), tuple(range(28, 36))]
    original = _read(client, 8).json()["core_preview"]
    assert original is not None

    def restart() -> None:
        session = mirror_session(app)
        assert session is not None
        session.pull_requests = ServedPulls(stand.published)

    assert client.portal is not None
    client.portal.call(restart)
    monkeypatch.setattr(pulls, "utc_now", lambda: datetime(2090, 1, 1, tzinfo=UTC))

    async def offline(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("cached core replay must not invoke GitHub")

    monkeypatch.setattr(pull_cores, "gh_graphql", offline)
    for number in (8, *range(20, 36)):
        body = _read(client, number).json()
        assert body["record"] is None and body["core_preview"]["number"] == number
    assert _read(client, 8).json()["core_preview"] == original
    replay = {**first, "window": {"id": "new-process", "generation": catalog.generation("all")}}
    assert client.post(_PREPARE_CORES, json=replay).json() == {
        "preparation": "ready",
        "ready_numbers": [8],
        "skipped_numbers": [7],
    }
    # A changed reader replaces the catalog epoch; old private cores cannot answer.
    seed_catalog(repository, list(rest.values()), reader="different-reader")
    assert _read(client, 8).json()["core_preview"] is None


@pytest.mark.parametrize(
    "outcome",
    ["gh_missing", "not_logged_in", "network_error", "not_found_or_private", "rate_limited"],
)
def test_core_failure_holds_later_batches_and_survives_restart(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, outcome: GhFailureState
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores
    from metabrowser.builtin_plugins.github.gh import GhError

    stand, client = pinned_pull
    first, _rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    failures = 0

    async def fail(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal failures
        failures += 1
        raise GhError("GitHub is temporarily unavailable", state=outcome)

    monkeypatch.setattr(pull_cores, "gh_graphql", fail)
    missing: dict[str, Any] = {
        **first,
        "window": {**first["window"], "id": "next-batch"},
        "numbers": [9],
    }
    assert client.post(_PREPARE_CORES, json=missing).status_code == 202
    _drain_visible_cores(client)
    held = client.post(_PREPARE_CORES, json=missing).json()
    assert held["preparation"] == "failed" and held["failure"]["outcome"] == outcome
    if outcome == "rate_limited":
        assert held["failure"]["reset_at"] is not None
    assert _read(client, 8).json()["core_preview"] is not None

    def restart() -> None:
        session = mirror_session(app)
        assert session is not None
        session.pull_requests = ServedPulls(stand.published)

    assert client.portal is not None
    client.portal.call(restart)
    later = {**missing, "window": {**missing["window"], "id": "restart-next-batch"}}
    assert client.post(_PREPARE_CORES, json=later).json() == {**held, "preparation": "held"}
    assert failures == 1 and calls == [(8,)]
    # A held provider does not hold already-cached initial rendering hostage.
    assert client.post(_PREPARE_CORES, json=first).json()["preparation"] == "ready"


def test_new_authenticated_catalog_resumes_core_warming_after_reader_switch(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores
    from metabrowser.builtin_plugins.github.pull_catalog import read_catalog
    from metabrowser.builtin_plugins.github.pull_core_cache import write_core_failure
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    _ask, rest, calls = _visible_core_fixture(pinned_pull, monkeypatch)
    old = read_catalog(stand.published.home, stand.published.slug)
    assert old is not None
    failure = PullRefreshStamp(
        outcome="rate_limited",
        at="2026-10-01T12:00:00Z",
        reset_at="2099-01-01T00:00:00Z",
        reader=f"gh:{READER}",
    )
    write_core_failure(stand.published.home, stand.published.slug, old, failure)

    def remember_hold() -> None:
        session = mirror_session(app)
        assert session is not None and isinstance(session.pull_requests, ServedPulls)
        session.pull_requests.core_failure = failure
        session.pull_requests.core_hold_until = datetime(2099, 1, 1, tzinfo=UTC)

    assert client.portal is not None
    client.portal.call(remember_hold)
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    new = seed_catalog(repository, list(rest.values()), reader="new-reader")
    assert new.epoch != old.epoch
    assert _read(client, 8).json()["core_preview"] is None

    async def graph(_query: str, variables: dict[str, str | int], **_kwargs: Any) -> dict[str, Any]:
        assert variables["n0"] == 8
        data = graph_core_data(rest[8], reader="new-reader")
        data["repository"]["p0"] = data["repository"].pop("pull")
        return data

    monkeypatch.setattr(pull_cores, "gh_graphql", graph)
    ask = {
        "state": "all",
        "window": {"id": "new-reader", "generation": new.generation("all")},
        "numbers": [8],
    }
    assert client.post(_PREPARE_CORES, json=ask).status_code == 202
    _drain_visible_cores(client)
    assert client.post(_PREPARE_CORES, json=ask).json() == {
        "preparation": "ready",
        "ready_numbers": [8],
        "skipped_numbers": [],
    }
    assert _read(client, 8).json()["core_preview"]["reader"] == "gh:new-reader"
    assert calls == [(8,)]


def test_core_ready_receipt_rechecks_complete_cache_coverage(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores
    from metabrowser.builtin_plugins.github.pull_core_cache import PULL_CORE_BLOB_KIND

    stand, client = pinned_pull
    ask, _rest, calls = _visible_core_fixture(pinned_pull, monkeypatch)
    read = pull_cores.cached_batch
    checks = 0

    def lose_entry(pulls_set: ServedPulls, request: pull_cores.CoreRequest) -> Any:
        nonlocal checks
        checks += 1
        if checks == 2:
            delete_blob_entry(stand.published.home, stand.published.slug, PULL_CORE_BLOB_KIND, "8")
        return read(pulls_set, request)

    monkeypatch.setattr(pull_cores, "cached_batch", lose_entry)
    assert client.post(_PREPARE_CORES, json=ask).json() == {"preparation": "not_owner"}
    assert checks == 2 and calls == [(8,)]


def test_core_ready_receipt_opens_the_catalog_the_same_number_of_times_for_any_batch(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once for the checkpoint and once per coverage check, never once per core.

    Every catalog open verifies the catalog and its three journal files as private files.
    When each core reopened the catalog to check itself, a receipt for eight cached cores
    opened it 19 times, and a busy server spent seconds on it in thread switches.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_members
    from metabrowser.builtin_plugins.github.pull_core_cache import write_cached_cores
    from metabrowser.builtin_plugins.github.pull_list import ListedRepository
    from tests.github_pull_fixture import generated_item, seed_catalog

    stand, client = pinned_pull
    home, slug = stand.published.home, stand.published.slug
    items = [generated_item(number) for number in range(11, 19)]
    catalog = seed_catalog(ListedRepository(home, slug, "octo", "demo"), items, reader=READER)
    numbers = [item["number"] for item in items]
    _, members = catalog_members(home, slug, "all", tuple(numbers))
    cores = {
        item["number"]: pulls._graph_pull(  # pyright: ignore[reportPrivateUsage]
            graph_core_data(item)["repository"]["pull"], item["number"]
        )
        for item in items
    }
    written = write_cached_cores(home, slug, catalog, members, cores, FETCHED_AT)
    assert sorted(written) == numbers
    database = pull_catalog._database  # pyright: ignore[reportPrivateUsage]
    opened = 0

    def counted(*args: Any, **kwargs: Any) -> Any:
        nonlocal opened
        opened += 1
        return database(*args, **kwargs)

    monkeypatch.setattr(pull_catalog, "_database", counted)
    receipts: dict[int, tuple[Any, int]] = {}
    for size in (1, 8):
        opened = 0
        owner = {"id": f"batch-{size}", "generation": catalog.generation("all")}
        ask = {"state": "all", "window": owner, "numbers": numbers[:size]}
        receipts[size] = (client.post(_PREPARE_CORES, json=ask).json(), opened)
    assert receipts == {
        size: (
            {"preparation": "ready", "ready_numbers": numbers[:size], "skipped_numbers": []},
            3,
        )
        for size in (1, 8)
    }


def test_core_batch_whose_client_left_starts_no_provider_read(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The panel abandons a batch it scrolled past or waited on too long; the server stops.

    The client leaves during the batch's first cache check, in a worker thread. That check
    runs to its end, but nothing after it does: no provider read, and no window owned.
    """
    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.types import Message

    from metabrowser.builtin_plugins.github import pull_cores
    from metabrowser.builtin_plugins.github.sidekick import pull_cores_prepare_handler
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    entries = scenario(stand.origin)["api"]
    rest = {number: entries[f"repos/octo/demo/pulls/{number}"]["body"] for number in (8, 7)}
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    catalog = seed_catalog(repository, list(rest.values()), reader=READER)
    calls: list[tuple[int, ...]] = []

    async def graph(_query: str, variables: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        calls.append((int(variables["n0"]),))
        data = graph_core_data(rest[8])
        data["repository"]["p0"] = data["repository"].pop("pull")
        return data

    entered, left = threading.Event(), threading.Event()
    check = pull_cores.cached_batch

    def checked_while_leaving(pulls_set: ServedPulls, request: pull_cores.CoreRequest) -> Any:
        entered.set()
        # A server that never listens for the client goes on after this wait.
        left.wait(1)
        return check(pulls_set, request)

    owner = {"id": "scrolled-past", "generation": catalog.generation("all")}
    ask = {"state": "all", "window": owner, "numbers": [8]}

    async def abandoned_batch() -> Response:
        delivered = False

        async def leave_during_the_check() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": json.dumps(ask).encode()}
            await held_until(entered, 5)
            left.set()
            return {"type": "http.disconnect"}

        # The handler itself, on the served app's loop, where its coordinator runs.
        scope = {
            "type": "http",
            "method": "POST",
            "path": _PREPARE_CORES,
            "query_string": b"",
            "headers": [(b"content-type", b"application/json")],
            "app": app,
        }
        return await pull_cores_prepare_handler(Request(scope, leave_during_the_check))

    monkeypatch.setattr(pull_cores, "gh_graphql", graph)
    monkeypatch.setattr(pull_cores, "cached_batch", checked_while_leaving)
    assert client.portal is not None
    abandoned = client.portal.call(abandoned_batch)
    _drain_visible_cores(client)
    assert (abandoned.status_code, calls) == (499, [])
    # A client that stays is admitted as before, and its batch is read.
    monkeypatch.setattr(pull_cores, "cached_batch", check)
    assert client.post(_PREPARE_CORES, json=ask).json()["preparation"] == "started"
    _drain_visible_cores(client)
    assert calls == [(8,)]


def test_core_transient_capacity_does_not_claim_unattempted_rows(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    first, rest, calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    rest[10] = scenario(stand.origin)["api"]["repos/octo/demo/pulls/10"]["body"]
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    catalog = seed_catalog(repository, list(rest.values()), reader=READER)
    monkeypatch.setattr(pull_cores, "_MAX_CORE_ATTEMPTS", 1)
    ask: dict[str, Any] = {
        **first,
        "window": {"id": "constrained", "generation": catalog.generation("all")},
        "numbers": [9, 10],
    }
    assert client.post(_PREPARE_CORES, json=ask).status_code == 202
    _drain_visible_cores(client)
    assert _read(client, 9).json()["core_preview"] is not None
    assert _read(client, 10).json()["core_preview"] is None
    # A settled partial batch accounts for every member without pretending complete
    # coverage, and retires its owner so the same token can make further progress.
    partial = client.post(_PREPARE_CORES, json=ask).json()
    assert partial["preparation"] == "partial"
    assert partial["ready_numbers"] == [9] and partial["retry_numbers"] == [10]
    assert partial["skipped_numbers"] == []
    assert client.post(_PREPARE_CORES, json=ask).status_code == 202
    _drain_visible_cores(client)
    assert client.post(_PREPARE_CORES, json=ask).json() == {
        "preparation": "ready",
        "ready_numbers": [9, 10],
        "skipped_numbers": [],
    }
    assert calls == [(8,), (9,), (10,)]


@pytest.mark.parametrize("content", [b"{broken", b'{"schema_version":999}'])
def test_unreadable_full_records_are_not_prepared_core_coverage(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, content: bytes
) -> None:
    stand, client = pinned_pull
    path = put_raw_blob(
        stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "8", content
    )
    ask, _rest, calls = _visible_core_fixture(pinned_pull, monkeypatch)
    assert client.post(_PREPARE_CORES, json=ask).json() == {
        "preparation": "ready",
        "ready_numbers": [8],
        "skipped_numbers": [7],
    }
    shown = _read(client, 8).json()
    assert shown["record"] is None and shown["core_preview"]["number"] == 8
    assert calls == [(8,)] and path.read_bytes() == content


def test_malformed_core_failure_holds_across_restart(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores

    stand, client = pinned_pull
    first, _rest, _calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    attempts = 0

    async def malformed(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal attempts
        attempts += 1
        return {"unexpected": "shape"}

    monkeypatch.setattr(pull_cores, "gh_graphql", malformed)
    ask = {**first, "window": {**first["window"], "id": "malformed"}, "numbers": [9]}
    assert client.post(_PREPARE_CORES, json=ask).status_code == 202
    _drain_visible_cores(client)
    failure = client.post(_PREPARE_CORES, json=ask).json()
    assert failure["preparation"] == "failed" and failure["failure"]["outcome"] == "gh_failed"

    def restart() -> None:
        session = mirror_session(app)
        assert session is not None
        session.pull_requests = ServedPulls(stand.published)

    assert client.portal is not None
    client.portal.call(restart)
    assert client.post(_PREPARE_CORES, json=ask).json() == {**failure, "preparation": "held"}
    assert attempts == 1


def test_success_replaces_an_expired_durable_core_failure(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github.pull_catalog import read_catalog
    from metabrowser.builtin_plugins.github.pull_core_cache import (
        CORES_REFRESH_OP_KEY,
        read_core_failure,
        write_core_failure,
    )

    stand, client = pinned_pull
    first, _rest, _calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    catalog = read_catalog(stand.published.home, stand.published.slug)
    assert catalog is not None
    delete_repo_op(stand.published.home, stand.published.slug, CORES_REFRESH_OP_KEY)
    expired = PullRefreshStamp(
        outcome="rate_limited",
        at=gh_lists.utc_stamp(pulls.utc_now() - timedelta(seconds=120)),
        reset_at=gh_lists.utc_stamp(pulls.utc_now() - timedelta(seconds=60)),
        reader=catalog.reader,
    )
    write_core_failure(stand.published.home, stand.published.slug, catalog, expired)
    ask = {**first, "window": {**first["window"], "id": "recovered"}, "numbers": [9]}
    assert client.post(_PREPARE_CORES, json=ask).status_code == 202
    _drain_visible_cores(client)
    assert client.post(_PREPARE_CORES, json=ask).json()["preparation"] == "ready"
    saved = read_core_failure(stand.published.home, stand.published.slug)
    assert saved is not None and saved.outcome == "succeeded"
    # A delayed writer cannot reinstate the older refusal after the successful batch.
    write_core_failure(stand.published.home, stand.published.slug, catalog, expired)
    assert read_core_failure(stand.published.home, stand.published.slug) == saved


@pytest.mark.parametrize("route", ["read", "refresh"])
def test_disk_core_revocation_after_worker_check_is_rejected_on_loop(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, route: str
) -> None:
    from metabrowser.builtin_plugins.github import pull_route, sidekick

    stand, client = pinned_pull
    _ask, _rest, _calls = _visible_core_fixture(pinned_pull, monkeypatch)
    assert client.portal is not None

    def disk_only() -> None:
        session = mirror_session(app)
        assert session is not None and isinstance(session.pull_requests, ServedPulls)
        session.pull_requests.core_window = None

    client.portal.call(disk_only)
    original = asyncio.to_thread
    revoked = False

    async def revoke_after_read(function: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal revoked
        result = await original(function, *args, **kwargs)
        if function is pull_route.cached_core_preview_current and result:
            view = args[0]
            view.host.pulls.observe_reader(view.host.pulls.published, "gh:different-reader")
            revoked = True
        return result

    monkeypatch.setattr(sidekick.asyncio, "to_thread", revoke_after_read)
    if route == "read":
        body = _read(client, 8).json()
    else:
        # A recent full-record refresh stamp refuses provider work, leaving the
        # durable core as the candidate carried by the POST response.
        write_pull_refresh(
            stand.published.home,
            stand.published.slug,
            8,
            PullRefreshStamp(
                outcome="succeeded", at=gh_lists.utc_stamp(pulls.utc_now()), reader=f"gh:{READER}"
            ),
            expected=read_pull_record(stand.published.home, stand.published.slug, 8),
        )
        body = client.post("/api/plugin/github/pull-refresh", json={"number": 8}).json()["pull"]
    assert revoked and body["core_preview"] is None
    # Nor the label entries or the fast poll that only the dropped core asked for.
    assert (body["repository_labels"], body["labels_pending"]) == ([], False)
