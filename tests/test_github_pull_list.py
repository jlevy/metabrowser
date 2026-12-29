"""Catalog storage, paging, ownership and cancellation beyond the route transcripts."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import json
import os
import shlex
import sqlite3
import stat
import subprocess
import threading
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal

import pytest

from metabrowser import event_log, event_log_views
from metabrowser.builtin_plugins.github import (
    catalog_query,
    gh,
    gh_budget,
    gh_lists,
    pull_catalog,
    pull_list,
    pull_list_refresh,
    pull_list_route,
    pull_prefetch,
)
from metabrowser.builtin_plugins.github.gh import GhCursorError, GhError
from metabrowser.builtin_plugins.github.gh_lists import PullDataError, read_list, utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_PROJECTION,
    CatalogState,
    UnknownCatalogError,
    catalog_members,
    catalog_row,
    catalog_search,
    catalog_window,
    publish_page,
    read_catalog,
)
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    PullListRow,
    PullRefreshStamp,
    read_list_refresh,
    refresh_is_due,
    write_list_refresh,
)
from metabrowser.builtin_plugins.github.pull_list_refresh import (  # pyright: ignore[reportPrivateUsage]
    _row,
    refresh_pull_list,
)
from metabrowser.builtin_plugins.github.pull_list_route import (
    ListRequestError,
    ListView,
    ListWindow,
    RefreshRequest,
    list_window,
    pull_list_envelope,
    refresh_request,
    refresh_wanted,
    search_query,
)
from metabrowser.builtin_plugins.github.pull_prefetch import Item
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_REFRESH_MESSAGE_CHARS,
    RefreshOutcome,
    clear_pulls,
)
from metabrowser.builtin_plugins.github.refresh_metrics import record_answer
from metabrowser.cache import local_sqlite
from metabrowser.cache.local_sqlite import (
    LOCAL_SQLITE_POOL,
    MAINTENANCE_LOCK_NAME,
    DirLock,
    DirLockTimeoutError,
    NameTakenError,
    PoolCloseTimeoutError,
    ReadTurnError,
    WriteTurnError,
)
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import (
    MAX_PULL_REQUEST_NUMBER,
    PullListName,
    source_pulls_birth,
    source_pulls_catalog,
    source_pulls_directory,
)
from metabrowser.home import (
    PrivateStorageError,
    ensure_private_directory,
    write_private_file_atomic,
)
from metabrowser.mirror_refresh import RefreshCoordinator
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    account,
    catalog_entries,
    generated_item,
    head_item,
    install_fake_gh,
    make_projection_2_catalog,
    make_released_catalog,
    make_v3_catalog,
    next_link,
    ok,
    seed_catalog,
)

SOURCE = FixtureSource("https", CANONICAL)
STAMP = utc_stamp(FETCHED_AT)


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def _path(repository: ListedRepository) -> Path:
    return repository.home / source_pulls_catalog(repository.slug)


def _seed(repository: ListedRepository, items: list[dict[str, Any]], **kwargs: Any) -> CatalogState:
    return seed_catalog(repository, items, fetched_at=STAMP, **kwargs)


def _provider(
    monkeypatch: pytest.MonkeyPatch,
    items: list[dict[str, Any]],
    *,
    reader: str = READER,
    repository_id: str = "R_demo",
) -> list[str]:
    entries = catalog_entries(items, reader=reader, repository_id=repository_id)
    calls: list[str] = []

    async def active() -> str:
        return reader

    async def graphql(query: str, variables: Any, **kwargs: Any) -> dict[str, Any]:
        tail = query.split("page:pullRequests", 1)[1]
        foreground = query.startswith("query CatalogActivity(")
        if foreground:
            assert "field:UPDATED_AT" in tail
        name = (
            "updated"
            if "field:UPDATED_AT" in tail and not foreground
            else "closed"
            if "states:[CLOSED,MERGED]" in tail
            else "open"
            if "states:OPEN" in tail
            else "all"
        )
        key = f"graphql:{name}:{variables.get('cursor') or 'start'}"
        calls.append(key)
        if name == "all" and foreground:
            key = key.replace(":all:", ":activity:", 1)
        return entries[key]["body"]["data"]

    monkeypatch.setattr(pull_list_refresh, "active_account", active)
    monkeypatch.setattr(pull_list_refresh, "gh_graphql", graphql)
    return calls


def test_catalog_refresh_timing_measures_the_job_and_survives_a_failed_retry(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = ListView(repository, None, False)
    window = ListWindow("open", limit=1)
    items = [generated_item(number) for number in range(1, 102)]
    calls = _provider(monkeypatch, items)
    graphql = pull_list_refresh.gh_graphql
    elapsed_ms = 0

    def now() -> datetime:
        return FETCHED_AT + timedelta(milliseconds=elapsed_ms)

    monkeypatch.setattr(pull_list, "utc_now", now)
    monkeypatch.setattr(pull_list_refresh, "monotonic_ns", lambda: elapsed_ms * 1_000_000)

    async def measured_page(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal elapsed_ms
        assert "refresh_timing" not in pull_list_envelope(view, window)
        elapsed_ms += 150
        record_answer(650)
        return await graphql(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", measured_page)
    assert "refresh_timing" not in pull_list_envelope(view, window)
    home = repository.home
    ensure_private_directory(home, event_log.EVENTS_DIRECTORY)
    sink = event_log.EventLog(home / event_log.EVENTS_DIRECTORY, home)
    with contextlib.closing(sink), event_log.installed(sink):
        with event_log.span("job", "successful catalog refresh"):
            asyncio.run(refresh_pull_list(repository, "open"))
        assert len(calls) > 1
        expected = {
            "finished_at": now().isoformat().replace("+00:00", "Z"),
            "duration_ms": 150 * len(calls),
            "provider": "github_cli",
            "request_count": len(calls),
            "response_body_bytes": 650 * len(calls),
        }
        assert pull_list_envelope(view, window).get("refresh_timing") == expected
        exact = pull_list_envelope(view, ListWindow("all", limit=1, at=101))
        assert [row["number"] for row in exact["rows"]] == [101]
        assert exact.get("refresh_timing") == expected

        calls.clear()
        asyncio.run(refresh_pull_list(repository, "open"))
        assert calls == []
        assert pull_list_envelope(view, window).get("refresh_timing") == expected

        async def refused(*args: Any, **kwargs: Any) -> dict[str, Any]:
            nonlocal elapsed_ms
            elapsed_ms += 180
            raise PullDataError("gh_failed", "GitHub could not serve the list")

        monkeypatch.setattr(pull_list_refresh, "gh_graphql", refused)
        with pytest.raises(PullDataError), event_log.span("job", "failed catalog refresh"):
            asyncio.run(refresh_pull_list(repository, "open", retry=True))
        assert pull_list_envelope(view, window).get("refresh_timing") == expected

    assert sink.path is not None
    records = [json.loads(line) for line in sink.path.read_text(encoding="utf-8").splitlines()]
    ended = {record["name"]: record for record in records if record["event"] == "end"}
    success = ended["successful catalog refresh"]
    assert success["outcome"] == "ok"
    assert success["attrs"]["refresh_duration_ms"] == expected["duration_ms"]
    assert success["attrs"]["refresh_finished_at"] == expected["finished_at"]
    assert success["attrs"]["request_count"] == expected["request_count"]
    assert success["attrs"]["response_body_bytes"] == expected["response_body_bytes"]
    failure = ended["failed catalog refresh"]
    assert failure["outcome"] == "failed"
    assert failure["attrs"]["refresh_duration_ms"] == 180

    state = read_catalog(repository.home, repository.slug)
    assert state is not None
    replacement = state.model_copy(update={"epoch": "replacement"})
    assert publish_page(repository, state, replacement, ())
    assert "refresh_timing" not in pull_list_envelope(view, window)


@pytest.mark.parametrize(
    ("failure", "outcome", "facts"),
    [
        (gh.GhServerError(503), "github_unavailable", {"cause": "server_error", "status": 503}),
        (gh.GhUnavailableError(), "gh_missing", {}),
        (gh.GhError("could not run gh"), "gh_failed", {}),
        (
            gh.GhError("Sign in again", state="not_logged_in", cause="auth_refused"),
            "not_logged_in",
            {"cause": "auth_refused"},
        ),
        (
            gh.GhError("GitHub did not answer", state="network_error", cause="no_answer"),
            "network_error",
            {"cause": "no_answer"},
        ),
        (
            gh.GhError(
                "GitHub's API limit is exhausted",
                state="rate_limited",
                cause="rate_limited",
                reset_at="2026-09-17T12:05:00Z",
            ),
            "rate_limited",
            {"cause": "rate_limited", "reset_at": "2026-09-17T12:05:00Z"},
        ),
    ],
)
def test_catalog_refresh_job_records_a_typed_failure(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    failure: gh.GhError,
    outcome: str,
    facts: dict[str, Any],
) -> None:
    _provider(monkeypatch, [generated_item(1)])
    asyncio.run(refresh_pull_list(repository, "open"))
    view = ListView(repository, None, False)
    window = ListWindow("open", limit=1)
    previous_timing = pull_list_envelope(view, window).get("refresh_timing")
    assert previous_timing is not None
    elapsed_ms = 0
    monkeypatch.setattr(pull_list_refresh, "monotonic_ns", lambda: elapsed_ms * 1_000_000)

    async def unavailable_page(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal elapsed_ms
        elapsed_ms += 315
        raise failure

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", unavailable_page)

    async def exercise() -> None:
        coordinator = RefreshCoordinator()
        try:
            running = ListView(repository, coordinator, False)
            ask = RefreshRequest("open", retry=True)
            request = event_log.begin(
                "request", "POST /api/plugin/github/pulls-refresh", client="pulls-page-7"
            )
            with event_log.within(request):
                assert pull_list_route.start_refresh(running, ask, wanted=True) == "started"
                assert pull_list_route.start_refresh(running, ask, wanted=True) == "joined"
            request.end("ok", status=202)
            task = coordinator.job(pull_list_route.catalog_job_key(repository.source))
            assert task is not None
            await task
            for _ in range(3):
                polled = pull_list_envelope(running, window)["last_refresh"]
                assert polled is not None and polled["outcome"] == outcome
        finally:
            await coordinator.aclose()

    home = repository.home
    ensure_private_directory(home, event_log.EVENTS_DIRECTORY)
    sink = event_log.EventLog(home / event_log.EVENTS_DIRECTORY, home)
    with contextlib.closing(sink), event_log.installed(sink):
        asyncio.run(exercise())

    assert sink.path is not None
    records = [json.loads(line) for line in sink.path.read_text(encoding="utf-8").splitlines()]
    ended = [
        record
        for record in records
        if record["event"] == "end" and record["name"] == "pull_list_route._run_refresh"
    ]
    (ended_refresh,) = ended
    assert ended_refresh["outcome"] == "failed"
    assert ended_refresh["client"] == "pulls-page-7"
    request = next(record for record in records if record["kind"] == "request")
    assert ended_refresh["parent"] == request["span"]
    assert request["outcome"] == "ok" and request["attrs"]["status"] == 202
    attrs = ended_refresh["attrs"]
    assert attrs["action"] == "refresh" and attrs["scope"] == "github.pulls"
    assert attrs["refresh_outcome"] == attrs["failure"] == outcome
    assert attrs["failure_message"] == str(failure)
    assert attrs["refresh_duration_ms"] == 315
    assert attrs["refresh_pages"] == 0
    assert {key: attrs[key] for key in ("cause", "status", "reset_at") if key in attrs} == facts
    # The canonical renderer keeps the typed operation on the same correlated span.
    table = event_log_views.build_table(sink.path.read_bytes())
    (shown,) = [item for item in table.items if item.name == "pull_list_route._run_refresh"]
    assert shown.outcome == "failed" and shown.attrs == attrs and shown.client == "pulls-page-7"
    envelope = pull_list_envelope(view, window)
    assert envelope.get("refresh_timing") == previous_timing
    assert [row["number"] for row in envelope["rows"]] == [1]
    stamp = envelope["last_refresh"]
    assert stamp is not None and stamp["outcome"] == outcome


@pytest.mark.parametrize("ending", ["succeeded", "cancelled", "unexpected"])
def test_catalog_operation_records_success_cancellation_and_unexpected_failure(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    ending: Literal["succeeded", "cancelled", "unexpected"],
) -> None:
    _provider(monkeypatch, [generated_item(1)])
    provider = pull_list_refresh.gh_graphql

    async def exercise() -> None:
        entered = asyncio.Event()

        async def page(*args: Any, **kwargs: Any) -> dict[str, Any]:
            entered.set()
            if ending == "cancelled":
                await asyncio.Event().wait()
            if ending == "unexpected":
                raise RuntimeError("the fixture provider stopped unexpectedly")
            return await provider(*args, **kwargs)

        monkeypatch.setattr(pull_list_refresh, "gh_graphql", page)
        coordinator = RefreshCoordinator()
        try:
            view = ListView(repository, coordinator, False)
            assert (
                pull_list_route.start_refresh(view, RefreshRequest("open"), wanted=True)
                == "started"
            )
            task = coordinator.job(pull_list_route.catalog_job_key(repository.source))
            assert task is not None
            await entered.wait()
            if ending == "cancelled":
                await coordinator.aclose()
            else:
                await task
        finally:
            await coordinator.aclose()

    home = repository.home
    ensure_private_directory(home, event_log.EVENTS_DIRECTORY)
    sink = event_log.EventLog(home / event_log.EVENTS_DIRECTORY, home)
    with contextlib.closing(sink), event_log.installed(sink):
        asyncio.run(exercise())
        assert not event_log.open_spans()
    assert sink.path is not None
    records = list(event_log.parse_lines(sink.path.read_bytes()))
    (ended,) = [
        record for record in records if record["event"] == "end" and record["kind"] == "job"
    ]
    assert ended["attrs"]["action"] == "refresh"
    assert ended["attrs"]["scope"] == "github.pulls"
    assert ended["attrs"]["refresh_outcome"] == ("gh_failed" if ending == "unexpected" else ending)
    assert (
        ended["outcome"]
        == {
            "succeeded": "ok",
            "cancelled": "cancelled",
            "unexpected": "failed",
        }[ending]
    )


def test_backfill_all_beyond_old_cap_with_small_indexed_windows(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(number) for number in range(1, 1206)]
    calls = _provider(monkeypatch, items)
    state = asyncio.run(refresh_pull_list(repository, "open"))
    assert state.cached == state.totals == {"all": 1205, "open": 1205, "closed": 0}
    assert state.done["all"]
    assert calls[:5] == [
        f"graphql:open:{'start' if not n else f'open-{n}'}" for n in range(0, 500, 100)
    ]
    assert len(calls) == 18
    _, first, after = catalog_window(repository.home, repository.slug, "open", limit=100)
    _, second, _ = catalog_window(repository.home, repository.slug, "open", limit=100, after=after)
    assert (first[0]["number"], second[0]["number"]) == (1205, 1105)
    assert not any(
        (_path(repository).parent / f"list-{name}.json").exists()
        for name in ("all", "open", "closed")
    )
    assert not list((repository.home / "repos").iterdir())
    calls.clear()
    assert not refresh_wanted(ListView(repository, None, False), RefreshRequest("open", 2000))
    assert asyncio.run(refresh_pull_list(repository, "open", target=2000)).cached == state.cached
    assert calls == []


def _mostly_closed(count: int) -> list[dict[str, Any]]:
    """*count* pull requests, every tenth open and the rest closed, newer the higher."""

    return [
        item if number % 10 == 0 else {**item, "state": "closed", "closed_at": item["created_at"]}
        for number in range(1, count + 1)
        for item in (generated_item(number),)
    ]


def _graphql_budget(remaining: int) -> None:
    """GitHub reported *remaining* of 5,000 GraphQL points, until an hour after the clock."""

    reset = int((FETCHED_AT + timedelta(hours=1)).timestamp())
    gh_budget.observe(
        {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": str(remaining),
            "x-ratelimit-reset": str(reset),
            "x-ratelimit-resource": "graphql",
        },
        resource="graphql",
    )


def test_closed_rows_page_through_every_old_cap_in_bounded_windows(
    repository: ListedRepository,
) -> None:
    """No cap on how far a filter reads: 500, 600, and the 1,000-row window all pass."""

    items = _mostly_closed(2500)
    _seed(repository, items)
    view = ListView(repository, None, False)
    numbers: list[int] = []
    after: str | int | None = None
    pages = 0
    while True:
        envelope = pull_list_envelope(view, ListWindow("closed", 100, after))
        numbers.extend(row["number"] for row in envelope["rows"])
        pages += 1
        after = envelope["next_after"]
        if after is None:
            break
    closed = sorted((item["number"] for item in items if item["state"] == "closed"), reverse=True)
    assert len(closed) == 2250 and numbers == closed and pages == 23
    assert (envelope["fetched"], envelope["total"], envelope["complete"]) == (2250, 2250, True)
    widest = pull_list_envelope(view, ListWindow("closed", pull_catalog.MAX_WINDOW))
    rest = pull_list_envelope(
        view, ListWindow("closed", pull_catalog.MAX_WINDOW, widest["next_after"])
    )
    assert [row["number"] for row in widest["rows"] + rest["rows"]] == closed[:2000]
    assert rest["next_after"] == closed[1999]


def test_activity_orders_all_filters_and_keeps_numeric_cursors_stable_across_ties(
    repository: ListedRepository,
) -> None:
    def item(number: int, minute: int, state: str = "open") -> dict[str, Any]:
        updated = utc_stamp(FETCHED_AT + timedelta(minutes=minute))
        return generated_item(number) | {
            "updated_at": updated,
            "state": state,
            "closed_at": updated if state == "closed" else None,
        }

    state = _seed(
        repository,
        [item(90, 1), item(5, 3), item(4, 3), item(89, 2, "closed"), item(2, 4, "closed")],
    )
    view = ListView(repository, None, False)
    for name, expected in (("all", [2, 5, 4, 89, 90]), ("open", [5, 4, 90]), ("closed", [2, 89])):
        after = None
        numbers: list[int] = []
        while True:
            envelope = pull_list_envelope(
                view,
                list_window(
                    {
                        "state": name,
                        "limit": "1",
                        **({"after": str(after)} if after is not None else {}),
                    }
                ),
            )
            numbers.extend(row["number"] for row in envelope["rows"])
            after = envelope["next_after"]
            if after is None:
                break
        assert numbers == expected

    def seek(limit: int) -> int | None:
        window = list_window({"state": "all", "at": "89", "limit": str(limit)})
        envelope = pull_list_envelope(view, window)
        assert [row["number"] for row in envelope["rows"]] == [89]
        return envelope.get("position")

    assert seek(5) == 3
    assert seek(2) == 2
    assert publish_page(repository, state, state, (_row(item(90, 5))[0],))
    first = pull_list_envelope(view, ListWindow("open", 1))
    assert [row["number"] for row in first["rows"]] == [90]
    assert first["generation"] != state.generation("open")
    updated = read_catalog(repository.home, repository.slug)
    assert updated is not None
    assert publish_page(repository, updated, updated, (_row(item(1, 6))[0],))
    first = pull_list_envelope(view, ListWindow("all", 1))
    assert [row["number"] for row in first["rows"]] == [1]
    assert first["generation"] != updated.generation("all")


def test_activity_indexes_upgrade_the_v1_catalog_without_reloading_rows(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = [generated_item(20), generated_item(1) | {"updated_at": STAMP}]
    initial = _seed(repository, items)
    make_released_catalog(repository)
    write_list_refresh(
        repository.home,
        repository.slug,
        "all",
        PullRefreshStamp(
            outcome="rate_limited",
            at=STAMP,
            reader=initial.reader,
            reset_at=utc_stamp(FETCHED_AT + timedelta(hours=1)),
        ),
    )
    calls = _provider(monkeypatch, items)
    view = ListView(repository, None, False)
    assert not refresh_wanted(view, RefreshRequest("all", 2))
    assert catalog_search(repository, "#1")["rows"][0]["number"] == 1
    response = pull_list_envelope(view, ListWindow("all", limit=2))
    assert response["complete"]
    assert [row["number"] for row in response["rows"]] == [1, 20]
    state = read_catalog(repository.home, repository.slug)
    assert state is not None
    assert (state.epoch, state.cached, state.totals) == (
        initial.epoch,
        initial.cached,
        initial.totals,
    )
    with sqlite3.connect(_path(repository)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == pull_catalog.CATALOG_SCHEMA
        (checkpoint,) = db.execute("SELECT value FROM checkpoint").fetchone()
        assert json.loads(checkpoint)["schema_version"] == pull_catalog.CHECKPOINT_SCHEMA
    assert not refresh_wanted(view, RefreshRequest("all", 2))
    assert calls == []


def test_legacy_creation_cursor_resumes_only_the_creation_backfill(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(n) for n in range(1, 251)]
    old = _seed(repository, items[-100:], complete=False)
    make_released_catalog(
        repository,
        cursors={"all": "all-100", "open": "open-100", "closed": None},
        totals={"all": 250, "open": 250, "closed": 0},
    )
    assert pull_list_envelope(ListView(repository, None, False), ListWindow("all"))["rows"]
    migrated = read_catalog(repository.home, repository.slug)
    assert migrated is not None and migrated.epoch == old.epoch
    assert migrated.backfill_cursor == "all-100"
    assert not any(migrated.cursors.values()) and not any(migrated.covered.values())

    items[0]["updated_at"] = STAMP
    calls = _provider(monkeypatch, items)
    full = asyncio.run(refresh_pull_list(repository, "open", target=100))
    assert calls == ["graphql:open:start", "graphql:all:all-100", "graphql:all:all-200"]
    assert full.done["all"] and full.cached["all"] == 250


@pytest.mark.parametrize("name", ["all", "closed", "open"])
def test_foreground_fills_recently_updated_prefix_while_creation_backfill_is_held(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, name: PullListName
) -> None:
    items = _mostly_closed(1200)
    # These old PRs' recent updates take priority over half the repository's new PRs.
    for item in items[:600]:
        item["updated_at"] = utc_stamp(FETCHED_AT + timedelta(days=2, seconds=item["number"]))
    _provider(monkeypatch, items)
    _graphql_budget(1000)

    target = 50 if name == "open" else 250
    state = asyncio.run(refresh_pull_list(repository, name, target=target))
    assert not state.done["all"] and state.backfill_cursor is None
    _, rows, _ = catalog_window(repository.home, repository.slug, name, limit=target)
    expected = sorted(
        (item for item in items if name == "all" or item["state"] == name),
        key=lambda item: (item["updated_at"], item["number"]),
        reverse=True,
    )[:target]
    assert min(item["number"] for item in expected) <= 600
    assert [row["number"] for row in rows] == [item["number"] for item in expected]


def test_activity_scan_restarts_when_a_pr_moves_ahead_of_its_cursor(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(n) for n in range(1, 261)]
    before = _provider(monkeypatch, items)
    _graphql_budget(1000)
    read_page = pull_list_refresh._read_page  # pyright: ignore[reportPrivateUsage]
    after: list[str] | None = None

    async def changing(*args: Any, **kwargs: Any) -> Any:
        nonlocal after
        if args[2] is not None and after is None:
            items[0]["updated_at"] = utc_stamp(FETCHED_AT + timedelta(days=1))
            after = _provider(monkeypatch, items)
        return await read_page(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "_read_page", changing)
    state = asyncio.run(refresh_pull_list(repository, "all", target=200))
    assert state.covered["all"] == 200
    assert before == ["graphql:all:start"]
    assert after == ["graphql:all:all-100", "graphql:all:start", "graphql:all:all-100"]
    _, rows, _ = catalog_window(repository.home, repository.slug, "all", limit=200)
    assert [row["number"] for row in rows] == [1, *range(260, 61, -1)]


def test_activity_scan_continues_when_another_tab_moves(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(n) for n in range(1, 261)]
    closed = generated_item(261) | {"state": "closed", "closed_at": STAMP}
    before = _provider(monkeypatch, [*items, closed])
    _graphql_budget(1000)
    read_page = pull_list_refresh._read_page  # pyright: ignore[reportPrivateUsage]
    after: list[str] | None = None

    async def changing(*args: Any, **kwargs: Any) -> Any:
        nonlocal after
        if args[2] == "open-100" and after is None:
            closed["updated_at"] = utc_stamp(FETCHED_AT + timedelta(days=1))
            after = _provider(monkeypatch, [*items, closed])
        return await read_page(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "_read_page", changing)
    state = asyncio.run(refresh_pull_list(repository, "open", target=200))
    assert state.covered["open"] == 200
    assert before == ["graphql:open:start"]
    assert after == ["graphql:open:open-100"]


def test_catalog_members_finds_eight_prs_within_its_read_budget(
    repository: ListedRepository,
) -> None:
    checkpoint = _seed(repository, [generated_item(1)])
    # A state-index plan walks tens of thousands of rows before finding these keys.
    with sqlite3.connect(_path(repository)) as db:
        (summary,) = db.execute("SELECT body FROM pulls WHERE number=1").fetchone()
        db.executemany(
            "INSERT INTO pulls(number, state, updated_at, body) VALUES (?, 'open', ?, ?)",
            ((number, STAMP, summary) for number in range(2, 20_001)),
        )
    numbers = (1, 51, 500, 3000, 12_000, 15_000, 19_000, 20_000)
    state, members = catalog_members(repository.home, repository.slug, "open", numbers)
    assert state == checkpoint and set(members) == set(numbers)


def test_backfill_past_the_prefix_pauses_below_the_budget_floor_and_resumes(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reader's pages run at any budget; the background backfill waits for the floor."""

    items = _mostly_closed(1205)
    calls = _provider(monkeypatch, items)
    _graphql_budget(1000)
    assert not gh_budget.admission(("graphql",), now=FETCHED_AT).admitted

    state = asyncio.run(refresh_pull_list(repository, "closed", target=300))
    assert calls == [
        "graphql:closed:start",
        "graphql:closed:closed-100",
        "graphql:closed:closed-200",
    ]
    assert (state.cached["closed"], state.done["all"], state.cursors["all"]) == (300, False, None)
    stamp = read_list_refresh(repository.home, repository.slug, "all")
    assert stamp is not None and stamp.outcome == "succeeded", "a pause is not a failure"

    # Nothing starts for a background ask the prefix already answers; scrolling further does.
    view = ListView(repository, None, False)
    assert not refresh_wanted(view, RefreshRequest("closed", 300, background=True))
    assert refresh_wanted(view, RefreshRequest("closed", 400, background=True))
    calls.clear()
    state = asyncio.run(refresh_pull_list(repository, "closed", target=400))
    assert calls == ["graphql:closed:closed-300"]
    assert (state.cached["closed"], state.done["all"]) == (400, False)

    # Above the floor, the same ask resumes the backfill and reads to the oldest row.
    _graphql_budget(4000)
    assert refresh_wanted(view, RefreshRequest("closed", 400, background=True))
    calls.clear()
    state = asyncio.run(refresh_pull_list(repository, "closed", target=400))
    assert calls == [f"graphql:all:{'start' if not n else f'all-{n}'}" for n in range(0, 1300, 100)]
    assert state.done["all"] and state.cached == state.totals == {
        "all": 1205,
        "open": 120,
        "closed": 1085,
    }


def test_the_backfill_is_speculative_work_and_pauses_once_that_works_share_is_spent(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A1 of review A on #737: a reader's pages are not counted toward the share."""

    calls = _provider(monkeypatch, _mostly_closed(450))
    graphql = pull_list_refresh.gh_graphql

    async def counted(*args: Any, **kwargs: Any) -> dict[str, Any]:
        gh_budget.spent(1, now=FETCHED_AT)
        return await graphql(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", counted)
    state = asyncio.run(refresh_pull_list(repository, "open", target=45))
    assert calls == ["graphql:open:start"] + [
        f"graphql:all:{'start' if not n else f'all-{n}'}" for n in range(0, 500, 100)
    ]
    assert state.done["all"]
    # The reader's prefix is what is on screen; the five pages past it are speculative,
    # and none is the cores walk's.
    assert gh_budget.automatic_spent(FETCHED_AT) == 6
    assert gh_budget.speculative_spent(FETCHED_AT) == 5
    assert gh_budget.walk_spent(FETCHED_AT) == 0


class _Served:
    """A served repository's stand-in, for the prefetch lane it keys."""


def test_a_prefetch_with_work_holds_the_cores_walk_and_not_the_backfill(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D1 and D2 of review D on #737: the backfill stopped at the 8 points an hour it shared
    with the cores walk, so a cold catalog of 1,300 rows read 8 of its 13 backfill pages and
    Quick Search across every state stayed incomplete, and no test reached that order
    through ``refresh_pull_list``. The backfill reserves nothing for the prefetch: with a
    lane that has work, whose reserve holds the walk, it reads to the oldest row."""

    calls = _provider(monkeypatch, _mostly_closed(1200))
    graphql = pull_list_refresh.gh_graphql

    async def counted(*args: Any, **kwargs: Any) -> dict[str, Any]:
        gh_budget.spent(1, now=FETCHED_AT, resource="graphql")
        return await graphql(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", counted)
    share = gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR
    served = _Served()
    lane = pull_prefetch.lane_of(served)  # pyright: ignore[reportArgumentType]
    lane.queue.append(Item("record", 1))
    try:
        reserve = pull_prefetch.reserved(FETCHED_AT, resource="graphql")
        # What earlier GraphQL speculative work spent leaves the share less than the reserve.
        with gh_budget.speculative():
            gh_budget.spent(share - reserve, now=FETCHED_AT, resource="graphql")
        assert gh_budget.admission(
            ("graphql",), now=FETCHED_AT, speculative=True, reserved=reserve
        ) == gh_budget.Admission(False, "self_ceiling"), "the walk is held"
        state = asyncio.run(refresh_pull_list(repository, "open", target=45))
    finally:
        lane.queue.clear()
    assert calls == ["graphql:open:start"] + [
        f"graphql:all:{'start' if not n else f'all-{n}'}" for n in range(0, 1200, 100)
    ]
    assert state.done["all"] and state.cached["all"] == 1200
    assert catalog_search(repository, "#3")["complete"]
    assert gh_budget.speculative_spent(FETCHED_AT, resource="graphql") == share - reserve + 12
    assert gh_budget.walk_spent(FETCHED_AT) == 0


def test_a_spent_share_pauses_the_backfill_and_not_the_readers_prefix(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _provider(monkeypatch, _mostly_closed(450))
    with gh_budget.speculative():
        gh_budget.spent(gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR, now=FETCHED_AT, resource="graphql")
    assert not gh_budget.over_ceiling(FETCHED_AT, resource="graphql")
    held = asyncio.run(refresh_pull_list(repository, "open", target=45))
    assert calls == ["graphql:open:start"]
    assert (held.cached["open"], held.done["all"]) == (45, False)
    stamp = read_list_refresh(repository.home, repository.slug, "all")
    assert stamp is not None and stamp.outcome == "succeeded", "a pause is not a failure"


def test_a_rate_hold_pauses_the_backfill_without_a_refusal_of_its_own(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another lane's refusal holds the backfill; the hold lifting resumes it."""

    calls = _provider(monkeypatch, _mostly_closed(450))
    gh_budget.hold(utc_stamp(FETCHED_AT + timedelta(minutes=5)), now=FETCHED_AT)
    held = asyncio.run(refresh_pull_list(repository, "open", target=45))
    assert calls == ["graphql:open:start"]
    assert (held.cached["open"], held.done["all"]) == (45, False)
    stamp = read_list_refresh(repository.home, repository.slug, "all")
    assert stamp is not None and stamp.outcome == "succeeded" and stamp.reset_at is None
    assert not refresh_wanted(
        ListView(repository, None, False), RefreshRequest("open", 45, background=True)
    )

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(minutes=6))
    calls.clear()
    state = asyncio.run(refresh_pull_list(repository, "open", target=45))
    # The list is past its window, so the scan that keeps it current goes first.
    assert calls[0] == "graphql:updated:start"
    assert calls[1:] == [
        f"graphql:all:{'start' if not n else f'all-{n}'}" for n in range(0, 500, 100)
    ]
    assert state.done["all"] and state.cached["all"] == 450


def test_pull_search_respects_title_budget_and_indexes_exact_numbers(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(number) for number in range(1, 16)]
    items[0].update(title="Straße: 100% _ready", draft=True)
    _seed(repository, items, complete=False)
    before = _fingerprint(repository.home)

    title = catalog_search(repository, "STRASSE _READY 100%")
    assert catalog_search(repository, "#  STRASSE _READY 100%") == title
    assert title == {
        "rows": [{"number": 1, "title": "Straße: 100% _ready", "state": "draft"}],
        "complete": False,
        "limited": False,
        "truncated": False,
    }
    assert not catalog_search(repository, "100_")["rows"]
    common = catalog_search(repository, "item")
    assert [row["number"] for row in common["rows"]] == list(range(15, 3, -1))
    assert common["truncated"] and not common["limited"]

    monkeypatch.setattr(pull_catalog, "_SEARCH_TITLE_ROWS", 3)
    assert catalog_search(repository, "Straße") == {
        "rows": [],
        "complete": False,
        "limited": True,
        "truncated": False,
    }
    exact = catalog_search(repository, "1")
    assert exact["rows"][0]["number"] == 1 and not exact["limited"] and not exact["truncated"]
    assert not catalog_search(repository, "#0")["rows"]
    assert not catalog_search(repository, "#999999999999")["rows"]
    assert catalog_search(replace(repository, repo="other"), "#1") == {
        "rows": [],
        "complete": False,
        "limited": False,
        "truncated": False,
    }
    assert _fingerprint(repository.home) == before


def test_pull_search_recent_and_numeric_prefixes_use_cached_numbers(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert catalog_search(repository, "#") == {
        "rows": [],
        "complete": False,
        "limited": False,
        "truncated": False,
    }
    newest = MAX_PULL_REQUEST_NUMBER
    merged = dict(generated_item(12), state="closed", merged_at=STAMP)
    closed = dict(generated_item(1290), state="closed")
    draft = dict(generated_item(1280), draft=True)
    _seed(
        repository,
        [
            dict(generated_item(99), number=newest),
            generated_item(1300),
            closed,
            draft,
            *(generated_item(number) for number in range(120, 130)),
            merged,
        ],
        complete=False,
    )
    # Both indexed modes stay independent of the title-scan budget and filter.
    monkeypatch.setattr(pull_catalog, "_SEARCH_TITLE_ROWS", 3)
    before = _fingerprint(repository.home)
    recent = catalog_search(repository, "#")
    assert [row["number"] for row in recent["rows"]] == [
        newest,
        1300,
        1290,
        1280,
        *range(129, 121, -1),
    ]
    assert recent["truncated"] and not recent["limited"] and not recent["complete"]

    prefix = catalog_search(repository, "#12")
    assert [row["number"] for row in prefix["rows"]] == [12, 1290, 1280, *range(129, 120, -1)]
    assert [row["state"] for row in prefix["rows"][:4]] == ["merged", "closed", "draft", "open"]
    assert prefix["truncated"] and not prefix["limited"] and not prefix["complete"]
    assert [row["number"] for row in catalog_search(repository, "#13")["rows"]] == [1300]
    for query in ("12", "0012", "#0012"):
        assert [row["number"] for row in catalog_search(repository, query)["rows"]] == [12]
    for query in ("#9", f"#{newest}", str(newest)):
        assert [row["number"] for row in catalog_search(repository, query)["rows"]] == [newest]
    assert not catalog_search(repository, f"#{newest + 1}")["rows"]
    assert _fingerprint(repository.home) == before


def test_actual_gh_transport_keeps_only_lightweight_metadata(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = generated_item(7)
    item["body"] = "private body must not be retained"
    item["user"]["avatar_url"] = "https://avatars.githubusercontent.com/u/123?v=4"
    answers = {"auth": account(), "api": catalog_entries([item]), "api_failure": None}
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)
    no_git = tmp_path / "no-git"
    no_git.mkdir()
    git_log = tmp_path / "git-calls"
    executable = no_git / "git"
    executable.write_text(f"#!/bin/sh\nprintf x >> {shlex.quote(str(git_log))}\nexit 77\n")
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", f"{no_git}{os.pathsep}{os.environ['PATH']}")
    state = asyncio.run(refresh_pull_list(repository, "all"))
    assert not git_log.exists()
    assert state.cached["all"] == 1
    row = catalog_row(repository.home, repository.slug, 7)
    assert (
        row is not None
        and row.author_avatar_url == "https://avatars.githubusercontent.com/u/123?s=40"
    )
    assert b"private body" not in _path(repository).read_bytes()
    log = [
        json.loads(line)["args"]
        for line in (tmp_path / "fake-gh-log.jsonl").read_text().splitlines()
    ]
    # The account check, then the one catalog page: no REST read of a pull request.
    assert [args[-1] if args[-1] == "user" else args[1] for args in log if args[0] == "api"] == [
        "user",
        "graphql",
    ]
    assert any("avatar_url:avatarUrl(size:40)" in arg for args in log for arg in args)
    assert not list((repository.home / "repos").iterdir())


def test_append_generation_counts_and_stale_backfill_guard(repository: ListedRepository) -> None:
    before = _seed(repository, [generated_item(10), generated_item(9)], complete=False)
    proposed = before.model_copy(update={"count_at": STAMP})
    assert publish_page(repository, before, proposed, (_row(generated_item(8))[0],))
    appended = read_catalog(repository.home, repository.slug)
    assert appended is not None
    assert appended.generation("open") == before.generation("open")
    fresh = generated_item(10) | {
        "title": "new title",
        "state": "closed",
        "updated_at": "2026-10-02T12:00:00Z",
    }
    assert publish_page(repository, appended, appended, (_row(fresh)[0],))
    moved = read_catalog(repository.home, repository.slug)
    assert moved is not None and moved.cached == {"all": 3, "open": 2, "closed": 1}
    assert moved.generation("open") != before.generation("open")
    assert publish_page(repository, moved, moved, (_row(generated_item(10))[0],))
    assert catalog_row(repository.home, repository.slug, 10).title == "new title"  # type: ignore[union-attr]
    assert not publish_page(repository, before, before, ())


@pytest.mark.parametrize("name", ["all", "open", "closed"])
def test_first_row_in_empty_filter_invalidates_its_held_prefix(
    repository: ListedRepository, name: PullListName
) -> None:
    before = _seed(repository, [])
    window = ListWindow(name)
    held = pull_list_envelope(ListView(repository, None, False), window)
    assert held["rows"] == [] and held["next_after"] is None
    item = generated_item(7)
    if name == "closed":
        item["state"] = "closed"
    totals = {"all": 1, "open": int(name != "closed"), "closed": int(name == "closed")}
    assert publish_page(
        repository, before, before.model_copy(update={"totals": totals}), (_row(item)[0],)
    )
    changed = pull_list_envelope(ListView(repository, None, False), window)
    assert changed["generation"] != held["generation"]
    assert [row["number"] for row in changed["rows"]] == [7]
    assert changed["fetched"] == 1


@pytest.mark.parametrize("projection_version", [0, CATALOG_PROJECTION])
def test_reader_change_replaces_rows_atomically(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, projection_version: int
) -> None:
    old = _seed(repository, [generated_item(9)])
    assert publish_page(
        repository, old, old.model_copy(update={"projection_version": projection_version}), ()
    )
    _provider(monkeypatch, [generated_item(2)], reader="other-reader")
    state = asyncio.run(refresh_pull_list(repository, "all"))
    assert state.reader == "gh:other-reader" and state.epoch != old.epoch
    assert catalog_row(repository.home, repository.slug, 9) is None
    assert catalog_row(repository.home, repository.slug, 2) is not None


def test_incremental_refresh_visits_updated_prefix_only_and_manual_retry_runs(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(n) for n in range(1, 301)]
    old = _seed(repository, items)
    items[0] |= {"title": "changed oldest", "updated_at": "2026-10-02T12:00:00Z"}
    calls = _provider(monkeypatch, items)
    updated = asyncio.run(refresh_pull_list(repository, "open", retry=True))
    assert calls == ["graphql:updated:start"]
    assert updated.done["all"] and updated.watermark != old.watermark
    row = catalog_row(repository.home, repository.slug, 1)
    assert row is not None and row.title == "changed oldest"
    assert updated.generation("open") != old.generation("open")


def test_a_delta_scan_of_several_pages_is_published_at_the_time_it_started(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review A6: what the catalog vouches for is what GitHub had at the first page.

    A row that changes while later pages are read moves to the top, onto a page already
    read, so the scan's ``fetched_at``, the time a record is said to be checked by, is the
    time it asked for its first page, not the time it ended.
    """

    items = [generated_item(n) for n in range(1, 301)]
    _seed(repository, items)
    for item in items[:150]:
        item |= {"updated_at": "2026-10-02T12:00:00Z"}
    calls = _provider(monkeypatch, items)
    started = FETCHED_AT + timedelta(days=30)
    # Each page read takes ten seconds of the clock.
    monkeypatch.setattr(pull_list, "utc_now", lambda: started + timedelta(seconds=10 * len(calls)))
    state = asyncio.run(refresh_pull_list(repository, "open", retry=True))
    assert calls == ["graphql:updated:start", "graphql:updated:updated-100"]
    assert state.fetched_at == utc_stamp(started) and not state.delta_started
    assert state.delta_started_at is None
    assert state.count_at == utc_stamp(started + timedelta(seconds=20))


def test_cancelled_backfill_keeps_checkpoint_and_resumes(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(n) for n in range(1, 251)]
    calls = _provider(monkeypatch, items)
    real = pull_list_refresh._read_page  # pyright: ignore[reportPrivateUsage]

    async def exercise() -> None:
        waiting = asyncio.Event()

        async def held(*args: Any, **kwargs: Any) -> Any:
            if kwargs["backfill"] and args[2] == "all-100":
                waiting.set()
                await asyncio.Event().wait()
            return await real(*args, **kwargs)

        monkeypatch.setattr(pull_list_refresh, "_read_page", held)
        task = asyncio.create_task(refresh_pull_list(repository, "all", target=100))
        await waiting.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(exercise())
    state = read_catalog(repository.home, repository.slug)
    assert state is not None and state.cached["all"] == 100 and state.backfill_cursor == "all-100"
    monkeypatch.setattr(pull_list_refresh, "_read_page", real)
    calls.clear()
    final = asyncio.run(refresh_pull_list(repository, "all", target=100))
    assert calls == ["graphql:all:all-100", "graphql:all:all-200"]
    assert final.cached["all"] == 250 and final.done["all"]


@pytest.mark.parametrize(
    "replacement", [False, True], ids=["expired-cursor", "repository-replaced"]
)
def test_saved_cursor_can_restart_without_losing_or_looping(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, replacement: bool
) -> None:
    state = _seed(repository, [generated_item(9)], complete=False)
    state2 = state.model_copy(update={"backfill_cursor": "expired"})
    assert publish_page(repository, state, state2, ())
    calls = _provider(
        monkeypatch, [generated_item(2)], repository_id="R_new" if replacement else "R_demo"
    )
    real = pull_list_refresh._read_page  # pyright: ignore[reportPrivateUsage]

    attempted = []

    async def changed(*args: Any, **kwargs: Any) -> Any:
        if args[2] == "expired":
            assert kwargs["backfill"]
            attempted.append(args[2])
            if not replacement:
                raise GhCursorError("the cursor is invalid")
            return await real(args[0], args[1], None, **kwargs)
        return await real(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "_read_page", changed)
    final = asyncio.run(refresh_pull_list(repository, "all"))
    assert attempted == ["expired"]
    assert final.done["all"] and len(calls) <= 2
    assert (catalog_row(repository.home, repository.slug, 9) is None) == replacement


def _fingerprint(directory: Path) -> dict[str, tuple[bytes, int, int]]:
    return {
        str(path.relative_to(directory)): (
            path.read_bytes(),
            path.stat().st_mode,
            path.stat().st_mtime_ns,
        )
        for path in directory.rglob("*")
        if path.is_file()
    }


def test_cache_only_get_is_nonmutating_and_counts_are_not_cached_counts(
    repository: ListedRepository,
) -> None:
    state = _seed(repository, [generated_item(4)], complete=False)
    proposed = state.model_copy(update={"totals": {"all": 1375, "open": 800, "closed": 575}})
    assert publish_page(repository, state, proposed, ())
    before = _fingerprint(repository.home)
    envelope = pull_list_envelope(ListView(repository, None, False), ListWindow("open"))
    assert (
        envelope["total"],
        envelope["repository_total"],
        envelope["fetched"],
        envelope["catalog_fetched"],
    ) == (800, 1375, 1, 1)
    assert not envelope["complete"] and envelope["next_after"] is None
    assert _fingerprint(repository.home) == before


@pytest.mark.parametrize(
    "damage",
    [
        "unsupported-journal",
        "oversized-row",
        "bad-checkpoint",
        "future-schema",
        "symlink",
        "shared",
    ],
)
def test_untrusted_catalog_reads_are_bounded_and_never_modify(
    repository: ListedRepository, tmp_path: Path, damage: str
) -> None:
    _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    path = _path(repository)
    if damage == "unsupported-journal":
        data = bytearray(path.read_bytes())
        data[18:20] = b"\x03\x03"
        path.write_bytes(bytes(data))
    elif damage in {"oversized-row", "bad-checkpoint", "future-schema"}:
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            if damage == "oversized-row":
                db.execute("UPDATE pulls SET body=?", (" " * 100_000,))
            elif damage == "bad-checkpoint":
                db.execute("UPDATE checkpoint SET value=?", ('{"schema_version": 1}',))
            else:
                db.execute("PRAGMA user_version=999")
    elif damage == "symlink":
        saved = tmp_path / "saved.sqlite3"
        path.rename(saved)
        path.symlink_to(saved)
    else:
        path.chmod(0o644)
    before = _fingerprint(repository.home)
    assert catalog_window(repository.home, repository.slug, "all", limit=100) == (None, [], None)
    expected_degraded = {
        "future-schema": "newer_cache",
        "unsupported-journal": "catalog_unusable",
        "bad-checkpoint": "catalog_unusable",
    }.get(damage)
    expected_search: dict[str, Any] = {
        "rows": [],
        "complete": False,
        "limited": False,
        "truncated": False,
    }
    if expected_degraded is not None:
        expected_search["degraded"] = expected_degraded
    assert catalog_search(repository, "#1") == expected_search
    assert _fingerprint(repository.home) == before


def test_empty_initialization_recovers_but_future_schema_refuses_explicitly(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    relative = source_pulls_catalog(repository.slug)
    ensure_private_directory(repository.home, source_pulls_directory(repository.slug))
    write_private_file_atomic(repository.home, relative, b"")
    _provider(monkeypatch, [generated_item(1)])
    assert asyncio.run(refresh_pull_list(repository, "all")).cached["all"] == 1
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_path(repository))) as db, db:
        db.execute("PRAGMA user_version=999")
    before = _path(repository).read_bytes()
    calls = _provider(monkeypatch, [generated_item(1)])
    with pytest.raises(PullDataError, match="newer Metabrowser") as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "newer_cache"
    assert (
        f"catalog schema 999, where this release reads up to {pull_catalog.CATALOG_SCHEMA}"
        in str(caught.value)
    )
    assert _path(repository).read_bytes() == before
    assert calls == []


def _newer_checkpoint(repository: ListedRepository, **fields: object) -> None:
    """Rewrite the checkpoint as a later release might, with fields this one never wrote."""

    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_path(repository))) as db, db:
        (value,) = db.execute("SELECT value FROM checkpoint").fetchone()
        db.execute("UPDATE checkpoint SET value=?", (json.dumps(json.loads(value) | fields),))


@pytest.mark.parametrize(
    ("fields", "declared"),
    [
        (
            {"projection_version": CATALOG_PROJECTION + 1, "head_ref_oid": None},
            f"row projection {CATALOG_PROJECTION + 1}, where this release reads up to "
            f"{CATALOG_PROJECTION}",
        ),
        (
            {"schema_version": pull_catalog.CHECKPOINT_SCHEMA + 1, "delta_finished_at": None},
            f"checkpoint schema {pull_catalog.CHECKPOINT_SCHEMA + 1}, where this release reads up to "
            f"{pull_catalog.CHECKPOINT_SCHEMA}",
        ),
    ],
)
def test_a_newer_releases_catalog_is_named_left_alone_and_cleared_by_its_command(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    fields: dict[str, object],
    declared: str,
) -> None:
    """The reported failure, as this release would meet it.

    A build that added a checkpoint field and a row projection shared a cache with an
    older one, which then refused every write as ``cache_unwritable`` and said to clear a
    cache it named no way to clear. Now it is ``newer_cache``, before any GitHub request,
    and its message carries the command that clears the repository's GitHub cache.
    """

    _seed(repository, [generated_item(1)])
    _newer_checkpoint(repository, **fields)
    before = _path(repository).read_bytes()
    calls = _provider(monkeypatch, [generated_item(1), generated_item(2)])
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "newer_cache"
    message = str(caught.value)
    assert f"({declared})" in message
    assert "Upgrade metab" in message
    command = (
        "echo '{}' | metab api /api/plugin/github/cache-clear "
        "-C https://github.com/octo/demo --data -"
    )
    assert f"`{command}`" in message
    assert calls == []
    assert _path(repository).read_bytes() == before
    assert catalog_window(repository.home, repository.slug, "all", limit=10) == (None, [], None)

    assert clear_pulls(repository.home, repository.slug) > 0
    assert asyncio.run(refresh_pull_list(repository, "all")).cached["all"] == 2


def _damage_rows(path: Path) -> None:
    """Overwrite the first page of the ``pulls`` table, leaving the versions readable.

    The header, the schema, and the checkpoint are on other pages, so SQLite reads every
    version the catalog declares and finds the damage only when a statement reaches a row.
    """

    with contextlib.closing(sqlite3.connect(path)) as db:
        (page_size,) = db.execute("PRAGMA page_size").fetchone()
        (root,) = db.execute("SELECT rootpage FROM sqlite_schema WHERE name='pulls'").fetchone()
    with path.open("r+b") as file:
        file.seek((root - 1) * page_size)
        file.write(b"\xff" * page_size)


@pytest.mark.parametrize("damage", ["garbage", "rows"])
def test_a_catalog_sqlite_cannot_read_is_replaced_by_the_next_write(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    damage: str,
) -> None:
    """Disposable: a file that is no database, or a damaged one, is rebuilt and not refused."""

    _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    path = _path(repository)
    if damage == "garbage":
        path.write_bytes(b"not a database" * 10)
    else:
        _damage_rows(path)
    _provider(monkeypatch, [generated_item(1), generated_item(2), generated_item(3)])
    state = asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert state.cached["all"] == 3
    window = catalog_window(repository.home, repository.slug, "all", limit=10)
    assert [row["number"] for row in window[1]] == [3, 2, 1]
    assert not Path(f"{path}-journal").exists()
    LOCAL_SQLITE_POOL.close_all()
    for suffix in ("-wal", "-shm", "-journal"):
        assert not Path(f"{path}{suffix}").exists()
    replaced = [r.getMessage() for r in caplog.records if r.getMessage().startswith("replacing")]
    assert len(replaced) == 1 and "\n" not in replaced[0]
    assert "https://github.com/octo/demo" in replaced[0]
    assert pull_catalog.CatalogDamagedError.__name__ in replaced[0]


def test_a_replacement_another_programs_file_took_the_place_of_is_not_written_and_says_so(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A write whose replacement finds another program's file at the name stops there.

    The catalog SQLite cannot read has gone, and another program has made a database of
    its own at the name before the replacement took it, as plain SQLite makes one where
    there is none. The replacement is not published, and nothing of the refresh is
    written in the other's database. The refresh answers ``cache_unwritable``, which says
    why and names the command that clears the cache, since no wait ends it.
    """

    _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    path = _path(repository)
    path.write_bytes(b"not a database" * 10)
    remove = type(LOCAL_SQLITE_POOL)._remove_sidecars  # pyright: ignore[reportPrivateUsage]

    def then_another_makes_one(target: Path) -> None:
        remove(target)
        # Owner-only, as the home's files are, so that nothing but the name is in the way.
        mask = os.umask(0o077)
        try:
            with contextlib.closing(sqlite3.connect(target)) as db, db:
                db.execute("CREATE TABLE theirs (n INTEGER)")
        finally:
            os.umask(mask)

    _provider(monkeypatch, [generated_item(1), generated_item(2)])
    with monkeypatch.context() as watched:
        watched.setattr(
            type(LOCAL_SQLITE_POOL), "_remove_sidecars", staticmethod(then_another_makes_one)
        )
        with pytest.raises(PullDataError) as caught:
            asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "cache_unwritable"
    message = str(caught.value)
    assert "another program made a file" in message
    assert gh_lists.cache_clear_command(repository.source, checkout=False) in message
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        assert db.execute("SELECT name FROM sqlite_schema").fetchall() == [("theirs",)]
    told = [r.getMessage() for r in caplog.records if "was not replaced" in r.getMessage()]
    assert len(told) == 1 and NameTakenError.__name__ in told[0]


@pytest.mark.parametrize(
    "shape",
    ["unknown-field", "bad-checkpoint", "foreign-table", "trigger", "no-checkpoint"],
)
def test_a_well_formed_catalog_this_release_cannot_use_is_kept_until_the_reader_clears_it(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    shape: str,
) -> None:
    """A database SQLite reads is never replaced, whatever its tables or checkpoint.

    Builds that share a store agree on its format, so one that replaced what another wrote
    would start the two rebuilding each other's catalog, and lose its rows each time. The
    refresh says so before it asks GitHub, no statement runs in the file, the trigger's
    included, and only the reader's clearing removes it.
    """

    _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    path = _path(repository)
    if shape == "unknown-field":
        _newer_checkpoint(repository, delta_finished_at=None)
    else:
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            if shape == "bad-checkpoint":
                db.execute("UPDATE checkpoint SET value=?", ('{"schema_version": 1}',))
            elif shape == "foreign-table":
                db.execute("CREATE TABLE unexpected(value TEXT)")
            elif shape == "trigger":
                db.execute(
                    "CREATE TRIGGER unexpected AFTER INSERT ON pulls "
                    "BEGIN DELETE FROM pulls WHERE number <> NEW.number; END"
                )
            else:
                db.execute("DROP TABLE checkpoint")
    assert read_catalog(repository.home, repository.slug) is None
    before = _catalog_files(repository)
    calls = _provider(monkeypatch, [generated_item(1), generated_item(2), generated_item(3)])
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "unknown_cache"
    assert gh_lists.cache_clear_command(repository.source, checkout=False) in str(caught.value)
    assert calls == []
    proposed = CatalogState(
        projection_version=CATALOG_PROJECTION,
        source=repository.source,
        repository_id="R_demo",
        reader=f"gh:{READER}",
        fetched_at=STAMP,
        count_at=STAMP,
    )
    with pytest.raises(UnknownCatalogError):
        publish_page(repository, None, proposed, (_row(generated_item(2))[0],))
    assert _catalog_files(repository) == before
    assert not [r for r in caplog.records if r.getMessage().startswith("replacing")]

    assert clear_pulls(repository.home, repository.slug) > 0
    assert asyncio.run(refresh_pull_list(repository, "all", retry=True)).cached["all"] == 3


def _catalog_files(repository: ListedRepository) -> dict[str, bytes]:
    """The catalog and every sidecar beside it, byte for byte."""

    path = _path(repository)
    return {
        suffix: Path(f"{path}{suffix}").read_bytes()
        for suffix in ("", "-wal", "-shm", "-journal")
        if Path(f"{path}{suffix}").exists()
    }


def _to_wal(repository: ListedRepository, *, live_log: dict[str, object] | None = None) -> None:
    """Stage a quiescent or uncheckpointed WAL catalog on disk with no pooled handles open.

    With *live_log*, those checkpoint fields are written to the log and not the file, and
    the three files are taken while that writer still has them open, as a newer build's
    would be found while it runs or after it was killed.
    """

    LOCAL_SQLITE_POOL.close_all()
    path = _path(repository)
    if live_log is None:
        with contextlib.closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        assert not Path(f"{path}-wal").exists()
        return
    writer_copy = path.with_name("writer.sqlite3")
    writer_copy.write_bytes(path.read_bytes())
    writer = sqlite3.connect(writer_copy)
    try:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.execute("PRAGMA wal_autocheckpoint=0")
        (value,) = writer.execute("SELECT value FROM checkpoint").fetchone()
        writer.execute("UPDATE checkpoint SET value=?", (json.dumps(json.loads(value) | live_log),))
        writer.commit()
        for suffix in ("", "-wal", "-shm"):
            taken = Path(f"{path}{suffix}")
            taken.write_bytes(Path(f"{writer_copy}{suffix}").read_bytes())
            taken.chmod(0o600)
    finally:
        writer.close()
    for suffix in ("", "-wal", "-shm"):
        Path(f"{writer_copy}{suffix}").unlink(missing_ok=True)
    assert Path(f"{path}-wal").stat().st_size > 0


@pytest.mark.parametrize(
    ("fields", "declared"),
    [
        ({"projection_version": CATALOG_PROJECTION + 1}, "row projection"),
        ({"schema_version": pull_catalog.CHECKPOINT_SCHEMA + 1}, "checkpoint schema"),
    ],
)
@pytest.mark.parametrize("log", ["checkpointed", "live"])
def test_a_write_ahead_log_catalog_that_declares_a_newer_version_is_never_replaced(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    fields: dict[str, object],
    declared: str,
    log: str,
) -> None:
    """A WAL catalog declaring a newer version is refused as ``newer_cache`` without touching disk.

    Whether the newer checkpoint is checkpointed into the main file (Case 2 immutable read)
    or sits only in an uncheckpointed ``-wal`` (Case 4 private copy), GitHub is not asked,
    and no byte of the catalog or its sidecars changes, through refresh or direct publish.
    """

    _seed(repository, [generated_item(1)])
    if log == "checkpointed":
        _newer_checkpoint(repository, **fields, added_field=None)
        _to_wal(repository)
    else:
        _to_wal(repository, live_log={**fields, "added_field": None})
    before = _catalog_files(repository)
    calls = _provider(monkeypatch, [generated_item(1), generated_item(2)])
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    message = str(caught.value)
    assert caught.value.state == "newer_cache"
    assert f"({declared} " in message
    assert "metab api /api/plugin/github/cache-clear -C" in message
    assert calls == []
    assert _catalog_files(repository) == before

    proposed = CatalogState(
        projection_version=CATALOG_PROJECTION,
        source=repository.source,
        repository_id="R_demo",
        reader=f"gh:{READER}",
        fetched_at=STAMP,
        count_at=STAMP,
    )
    with pytest.raises(pull_catalog.NewerCatalogError):
        publish_page(repository, None, proposed, (_row(generated_item(2))[0],))
    assert _catalog_files(repository) == before


_UNREAD = [
    "unsupported-journal-format",
    "checkpoint-definition",
    "quoted-checkpoint",
    "view-named-checkpoint",
    "trigger-named-checkpoint",
    "checkpoint-not-json",
    "checkpoint-not-object",
    "checkpoint-blob",
    "version-not-an-int",
    "damaged-versions",
]


def _rename_checkpoint(path: Path, name: str) -> None:
    """Rename the checkpoint table; SQLite refuses a rename to its own name in other case."""

    with contextlib.closing(sqlite3.connect(path)) as db, db:
        db.execute("ALTER TABLE checkpoint RENAME TO staged")
        db.execute(f'ALTER TABLE staged RENAME TO "{name}"')


def _set_checkpoint(path: Path, value: object) -> None:
    with contextlib.closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE checkpoint SET value=?", (value,))


@pytest.mark.parametrize("unread", _UNREAD)
def test_a_catalog_whose_versions_cannot_be_read_is_left_alone_and_named(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, unread: str
) -> None:
    """Nothing says it may go, so nothing replaces it; its message names the clear."""

    _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    path = _path(repository)
    if unread == "unsupported-journal-format":
        data = bytearray(path.read_bytes())
        data[18:20] = b"\x03\x03"
        path.write_bytes(bytes(data))
    elif unread == "checkpoint-definition":
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            db.execute("ALTER TABLE checkpoint ADD COLUMN extra TEXT")
    elif unread == "quoted-checkpoint":
        # The same name, quoted: its definition no longer reads as this release's.
        _rename_checkpoint(path, "checkpoint")
    elif unread == "view-named-checkpoint":
        _newer_checkpoint(repository, projection_version=CATALOG_PROJECTION + 1)
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            db.execute("ALTER TABLE checkpoint RENAME TO kept")
            db.execute("CREATE VIEW checkpoint AS SELECT id, value FROM kept")
    elif unread == "trigger-named-checkpoint":
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TRIGGER checkpoint AFTER INSERT ON pulls BEGIN SELECT 1; END")
    elif unread == "checkpoint-not-json":
        _set_checkpoint(path, "not JSON")
    elif unread == "checkpoint-not-object":
        _set_checkpoint(path, "[3]")
    elif unread == "checkpoint-blob":
        _set_checkpoint(path, b'{"projection_version": 3}')
    elif unread == "version-not-an-int":
        _newer_checkpoint(repository, projection_version="3")
    else:
        # Page 1 holds the schema the versions are found by; break its b-tree header.
        data = bytearray(path.read_bytes())
        data[100:108] = b"\xff" * 8
        path.write_bytes(bytes(data))
    before = _catalog_files(repository)
    calls = _provider(monkeypatch, [generated_item(1), generated_item(2)])
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "unknown_cache", str(caught.value)
    assert "Upgrade metab if a newer one wrote it" in str(caught.value)
    assert calls == []
    assert _catalog_files(repository) == before
    assert pull_catalog.catalog_refusal(repository.home, repository.slug) is not None


@pytest.mark.parametrize("name", ["CHECKPOINT", "Checkpoint", "checkPOINT"])
@pytest.mark.parametrize("route", ["refresh", "publish"])
def test_a_newer_checkpoint_in_another_letter_case_is_never_replaced(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, name: str, route: str
) -> None:
    """SQLite resolves ``checkpoint`` ignoring case, so discovery does too.

    A table spelled ``"CHECKPOINT"`` holding a newer projection is found, is not this
    release's exact table, and so is ``unknown_cache``: never "no checkpoint", which would
    have let the write replace it.
    """

    _seed(repository, [generated_item(1)])
    _newer_checkpoint(repository, projection_version=CATALOG_PROJECTION + 1, added=None)
    path = _path(repository)
    _rename_checkpoint(path, name)
    with contextlib.closing(sqlite3.connect(path)) as db:
        tables = db.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall()
        written = {table for kind, table, *_ in pull_catalog._SCHEMA if kind == "table"}  # pyright: ignore[reportPrivateUsage]
        assert {table for (table,) in tables} - {"sqlite_stat1"} == written - {"checkpoint"} | {
            name
        }
    before = _catalog_files(repository)
    calls = _provider(monkeypatch, [generated_item(1), generated_item(2)])
    if route == "refresh":
        with pytest.raises(PullDataError) as caught:
            asyncio.run(refresh_pull_list(repository, "all", retry=True))
        assert caught.value.state == "unknown_cache"
        assert "checkpoint table is not one this release reads" in str(caught.value)
        assert "metab api /api/plugin/github/cache-clear -C" in str(caught.value)
    else:
        proposed = CatalogState(
            projection_version=CATALOG_PROJECTION,
            source=repository.source,
            repository_id="R_demo",
            reader=f"gh:{READER}",
            fetched_at=STAMP,
            count_at=STAMP,
        )
        with pytest.raises(UnknownCatalogError):
            publish_page(repository, None, proposed, (_row(generated_item(2))[0],))
    assert calls == []
    assert _catalog_files(repository) == before


def test_a_catalog_the_cache_refuses_is_not_replaced_and_names_the_command(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A shared file is the home's refusal, not damage: it is said, logged, and kept."""

    _seed(repository, [generated_item(1)])
    _path(repository).chmod(0o644)
    _provider(monkeypatch, [generated_item(1), generated_item(2)])
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "cache_unwritable"
    message = str(caught.value)
    assert message.startswith(
        "the pull-request list could not be written to the cache: An entry in the "
        "Metabrowser storage directory is accessible to other users (mode 0644)"
    )
    assert message.endswith(
        "To clear the GitHub cache of octo/demo, run `echo '{}' | "
        "metab api /api/plugin/github/cache-clear -C https://github.com/octo/demo --data -`, "
        "then retry"
    )
    assert str(repository.home) not in message and repository.slug not in message
    assert stat.S_IMODE(_path(repository).stat().st_mode) == 0o644
    assert isinstance(caught.value.__cause__, PrivateStorageError)
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        "the pull-request catalog of https://github.com/octo/demo could not be written: "
        "PrivateStorageError: An entry in the Metabrowser storage directory"
        in line
        and "\n" not in line
        for line in logged
    ), logged

    assert clear_pulls(repository.home, repository.slug) > 0
    assert asyncio.run(refresh_pull_list(repository, "all", retry=True)).cached["all"] == 2


# What the pool raises for a use of the catalog that outlasted a write's wait for it.
_IN_USE: dict[str, Exception] = {
    "a read of it": ReadTurnError("another read of the database is still open in this process"),
    "its writer's first open": WriteTurnError("this process has reads of the database open"),
    "a close of it": PoolCloseTimeoutError(errno.EBUSY, "the database is still in use"),
    "its maintenance lock": DirLockTimeoutError(
        errno.EBUSY, "timed out acquiring maintenance lock .maintenance.lock"
    ),
}


@pytest.mark.parametrize("held_up", _IN_USE)
def test_a_write_that_waited_for_a_use_of_the_catalog_says_to_retry_and_names_no_command(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, held_up: str
) -> None:
    """A catalog in use for longer than a write waits is no reason to clear it.

    The use ends by itself, so the refresh is to be tried again, which then succeeds. The
    command that clears the cache, which every other refusal names, would throw away what
    is saved for nothing.
    """

    _seed(repository, [generated_item(1)])
    _provider(monkeypatch, [generated_item(1), generated_item(2)])

    def in_use(*_args: Any) -> bool:
        raise _IN_USE[held_up]

    with monkeypatch.context() as held:
        held.setattr(pull_list_refresh, "publish_page", in_use)
        with pytest.raises(PullDataError) as caught:
            asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "cache_unwritable"
    message = str(caught.value)
    assert message == (
        "the pull-request list could not be written to the cache: the saved data stayed in "
        "use. Retry in a moment"
    )
    assert asyncio.run(refresh_pull_list(repository, "all", retry=True)).cached["all"] == 2


def test_a_refresh_blocked_by_a_held_maintenance_lock_says_to_retry_and_names_no_clear(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another holder of ``.maintenance.lock`` is a transient wait, not cache damage."""

    store_dir = ensure_private_directory(repository.home, source_pulls_directory(repository.slug))
    _provider(monkeypatch, [generated_item(1), generated_item(2)])
    monkeypatch.setattr(local_sqlite, "DIR_LOCK_TIMEOUT_S", 0.05)

    def acquire_bounded(
        self: DirLock,
        parent: Path,
        name: str = MAINTENANCE_LOCK_NAME,
        *,
        timeout_s: float = 0.05,
        **kwargs: Any,
    ) -> None:
        real_init(self, parent, name, timeout_s=min(timeout_s, 0.05), **kwargs)

    real_init = DirLock.__init__
    with DirLock(store_dir, MAINTENANCE_LOCK_NAME), monkeypatch.context() as bounded:
        bounded.setattr(DirLock, "__init__", acquire_bounded)
        with pytest.raises(PullDataError) as caught:
            asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "cache_unwritable"
    assert isinstance(caught.value.__cause__, DirLockTimeoutError)
    assert caught.value.__cause__.errno == errno.EBUSY
    assert caught.value.__cause__.strerror
    assert str(caught.value) == (
        "the pull-request list could not be written to the cache: the saved data stayed in "
        "use. Retry in a moment"
    )
    assert asyncio.run(refresh_pull_list(repository, "all", retry=True)).cached["all"] == 2


@pytest.mark.parametrize(
    "what",
    [
        "the pull-request list",
        f"the record of pull request #{MAX_PULL_REQUEST_NUMBER}",
        f"the changed files of pull request #{MAX_PULL_REQUEST_NUMBER}",
        "the pull-request previews",
        "optional stack metadata",
    ],
)
@pytest.mark.parametrize("checkout", [False, True])
@pytest.mark.parametrize("kind", ["cache_unwritable", "newer_cache", "unknown_cache"])
def test_a_long_diagnostic_never_crowds_out_what_to_do(
    what: str, checkout: bool, kind: str
) -> None:
    """Only the diagnostic is cut, so a stamp's 1,000 characters keep the whole command.

    The repository's name is as long as GitHub's grammar admits, the diagnostic is text
    a cache can hold (a SQLite error can quote a name from the file), and each message of
    the family is built as its caller builds it.
    """

    source = f"https://github.com/{'o' * 39}/{'r' * 100}"
    long = "x" * 5000
    if kind == "cache_unwritable":
        error = gh_lists.cache_unwritable(
            what, sqlite3.OperationalError(long), source=source, checkout=checkout
        )
    elif kind == "newer_cache":
        error = gh_lists.newer_cache(what, long, source=source, checkout=checkout)
    else:
        error = gh_lists.unknown_cache(what, long, source=source, checkout=checkout)
    message = str(error)
    assert error.state == kind
    assert len(message) <= MAX_REFRESH_MESSAGE_CHARS
    command = gh_lists.cache_clear_command(source, checkout=checkout)
    assert f"`{command}`" in message[:MAX_REFRESH_MESSAGE_CHARS]
    assert message.startswith(what) and "x…" in message and "x" * 401 not in message


def test_a_home_refusal_is_never_cut_from_a_cache_failure() -> None:
    """The home's own sentences say what to do and name no path, so they stand whole.

    Every violation, location, kind, purpose, and detail the home can describe fits the
    diagnostic's room beside the longest repository name GitHub admits.
    """

    import itertools

    from metabrowser import home

    details = [None] + [
        value
        for name, value in vars(home).items()
        if name.startswith("_") and name[1:].isupper() and isinstance(value, str)
    ]
    source = f"https://github.com/{'o' * 39}/{'r' * 100}"
    for violation, location, acl, kind, purpose, detail, checkout in itertools.product(
        home.PrivateStorageViolation,
        home.PrivateStorageLocation,
        (False, True),
        ("file", "directory", None),
        ("read", "write"),
        details,
        (False, True),
    ):
        refusal = home.PrivateStorageError(
            violation,
            location,
            Path("/private/slug"),
            mode=0o755,
            detail=detail,
            through_acl=acl,
            kind=kind,
            purpose=purpose,
        )
        message = str(
            gh_lists.cache_unwritable(
                f"the changed files of pull request #{MAX_PULL_REQUEST_NUMBER}",
                refusal,
                source=source,
                checkout=checkout,
            )
        )
        assert str(refusal).rstrip(".") in message
        assert len(message) <= MAX_REFRESH_MESSAGE_CHARS


def test_beside_a_checkout_the_command_serves_the_checkout() -> None:
    """``metab <address>`` would clone a repository with no store, so it is ``metab .``."""

    error = gh_lists.cache_unwritable(
        "the pull-request list",
        PermissionError(13, "Permission denied", "/srv/cache/sources/private-slug"),
        source="https://github.com/octo/demo",
        checkout=True,
    )
    assert str(error) == (
        "the pull-request list could not be written to the cache: Permission denied. To "
        "clear the GitHub cache of octo/demo, run `echo '{}' | metab api "
        "/api/plugin/github/cache-clear -C . --data -` in a checkout of octo/demo, then retry"
    )
    from metabrowser.builtin_plugins.github.checkout import CheckoutRepository

    assert CheckoutRepository.checkout and not ListedRepository.checkout


def test_clearing_removes_only_the_plugins_cache_and_never_follows_a_link(
    repository: ListedRepository, tmp_path: Path
) -> None:
    _seed(repository, [generated_item(1)])
    pulls = _path(repository).parent
    write_list_refresh(
        repository.home,
        repository.slug,
        "all",
        PullRefreshStamp(outcome="cache_unwritable", message="refused", at=STAMP),
    )
    outside = tmp_path / "outside.json"
    outside.write_text("kept")
    (pulls / "7.json").symlink_to(outside)
    source = repository.home / f"sources/{repository.slug}"
    kept = {path.name: path.read_bytes() for path in source.iterdir() if path.is_file()}
    assert clear_pulls(repository.home, repository.slug) == 2
    # What stays is the record that the store was cleared, which keeps an earlier
    # version's rows from being carried back into it.
    assert [entry.name for entry in pulls.iterdir()] == [
        Path(source_pulls_birth(repository.slug)).name
    ]
    assert outside.read_text() == "kept"
    assert {path.name: path.read_bytes() for path in source.iterdir() if path.is_file()} == kept
    assert read_list_refresh(repository.home, repository.slug, "all") is None
    assert clear_pulls(repository.home, repository.slug) == 0

    unclaimed = repository.home / "sources/github-com-octo-other-00000000000"
    assert clear_pulls(repository.home, unclaimed.name) == 0
    assert not unclaimed.exists()


def test_lock_waiter_cancellation_cannot_publish_later(repository: ListedRepository) -> None:
    state = _seed(repository, [generated_item(1)])
    entered, release = threading.Event(), threading.Event()

    def hold() -> None:
        with contextlib.closing(sqlite3.connect(_path(repository), isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            entered.set()
            release.wait(5)
            db.execute("ROLLBACK")

    thread = threading.Thread(target=hold)
    thread.start()
    assert entered.wait(5)

    async def exercise() -> None:
        task = asyncio.create_task(
            run_lock_section(
                partial(publish_page, repository, state, state, (_row(generated_item(2))[0],))
            )
        )
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    try:
        asyncio.run(exercise())
    finally:
        release.set()
        thread.join(5)
    assert catalog_row(repository.home, repository.slug, 2) is None
    assert read_catalog(repository.home, repository.slug) == state


def test_rate_hold_and_failed_attempts_preserve_rows(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _seed(repository, [generated_item(1)])
    stamp = PullRefreshStamp(
        outcome="rate_limited",
        at=STAMP,
        reader=f"gh:{READER}",
        reset_at=utc_stamp(FETCHED_AT + timedelta(minutes=2)),
    )
    write_list_refresh(repository.home, repository.slug, "all", stamp)
    assert not refresh_wanted(ListView(repository, None, False), RefreshRequest("all", retry=True))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(minutes=3))
    _provider(monkeypatch, [])

    async def refused(*args: Any, **kwargs: Any) -> Any:
        raise GhError("safe refusal", state="not_logged_in")

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", refused)
    with pytest.raises(PullDataError):
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert read_catalog(repository.home, repository.slug) == state
    assert read_list_refresh(repository.home, repository.slug, "all").outcome == "not_logged_in"  # type: ignore[union-attr]


def test_late_demand_joins_and_cancel_cleans_coordinator_state(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        coordinator = RefreshCoordinator(limit=1)
        entered, release = asyncio.Event(), asyncio.Event()
        observed: list[Any] = []

        async def held(*args: Any, **kwargs: Any) -> None:
            entered.set()
            await release.wait()
            observed.extend([kwargs["demand"](), kwargs["take_retry"](), kwargs["take_retry"]()])

        monkeypatch.setattr(pull_list_refresh, "refresh_pull_list", held)
        view = ListView(repository, coordinator, False)
        assert pull_list_route.start_refresh(view, RefreshRequest("open"), wanted=True) == "started"
        await entered.wait()
        assert (
            pull_list_route.start_refresh(view, RefreshRequest("closed", 1500, True), wanted=True)
            == "joined"
        )
        assert (
            pull_list_route.start_refresh(view, refresh_request({"background": True}), wanted=True)
            == "joined"
        )
        reconnect = refresh_request({"reconnect": True, "target": 900})
        assert pull_list_route.start_refresh(view, reconnect, wanted="reconnect") == "joined"
        release.set()
        await coordinator.drain(timeout_s=2)
        assert observed == [("closed", 1500), True, False]
        await coordinator.aclose()
        assert not pull_list_route._DEMANDS  # pyright: ignore[reportPrivateUsage]

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "params",
    [{"limit": "1001"}, {"limit": "-1"}, {"after": "0"}, {"after": "01"}, {"state": "merged"}],
)
def test_invalid_window_is_refused(params: dict[str, str]) -> None:
    with pytest.raises(ListRequestError):
        list_window(params)


@pytest.mark.parametrize(
    "body",
    [
        {"more": True},
        {"target": True},
        {"target": 0},
        {"retry": 1},
        {"background": 1},
        {"reconnect": 1},
        {"reconnect": True, "retry": True},
        {"state": "merged"},
    ],
)
def test_invalid_refresh_is_refused(body: dict[str, Any]) -> None:
    with pytest.raises(ListRequestError):
        refresh_request(body)


@pytest.mark.parametrize("query", ["", "  ", "a" * 257])
def test_invalid_search_query_is_refused(query: str) -> None:
    with pytest.raises(ListRequestError):
        search_query(query)


def test_default_open_and_unbounded_display_target() -> None:
    assert list_window({}) == ListWindow("open")
    assert refresh_request({"target": 5000}) == RefreshRequest("open", 5000)


def _answers(pages: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {"auth": account(), "api": pages, "api_failure": None, **changes}


def _answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answers: dict[str, Any]) -> None:
    for name, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(name, value)


def _asked(tmp_path: Path) -> list[list[str]]:
    log = tmp_path / "fake-gh-log.jsonl"
    if not log.exists():
        return []
    calls = [json.loads(line)["args"] for line in log.read_text(encoding="utf-8").splitlines()]
    log.unlink()
    return calls


def _api_paths(calls: list[list[str]]) -> list[str]:
    return [call[-1] for call in calls if call[0] == "api"]


def _read_second_page(cap_bytes: int, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr("metabrowser.builtin_plugins.github.gh.GH_API_MAX_BYTES", cap_bytes)
    return asyncio.run(
        read_list(
            "repos/octo/demo/pulls",
            key=None,
            cap=100,
            etag='W/"page-two"',
            now=lambda: FETCHED_AT,
            query="state=all&sort=created&direction=desc",
            first_page=2,
        )
    )


def _sized_path(size: int, number: int) -> str:
    query = f"state=all&sort=created&direction=desc&per_page={size}&page={number}"
    return f"repos/octo/demo/pulls?{query}"


def test_an_oversized_page_steps_down_inside_its_own_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A step-down that ran past the page would join the next page's rows to it twice."""

    big = {"body": "x" * 5000}
    small = {"number": 1}
    entries = {_sized_path(100, 2): ok(_sized_path(100, 2), [big] * 100)}
    # Page 2 at 50 a page is pages 3 and 4, which together end where page 2 ends.
    for number in (3, 4):
        path = _sized_path(50, number)
        entries[path] = ok(path, [small] * 50, next_link("repos/octo/demo/pulls", number))
    _answer(tmp_path, monkeypatch, _answers(entries))
    read = _read_second_page(4000, monkeypatch)
    assert len(read.items) == 100
    assert (read.more, read.left_out, read.etag) == (True, False, None)
    assert _api_paths(_asked(tmp_path)) == [
        _sized_path(100, 2),
        _sized_path(50, 3),
        _sized_path(50, 4),
    ]


def test_an_item_too_large_alone_ends_its_page_saying_more_may_follow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last place on the page is the one with nothing to say what comes after it."""

    monkeypatch.setattr(gh_lists, "EXTRA_PAGE_REQUESTS", 30)
    big = {"body": "x" * 5000}
    small = {"number": 1}
    entries: dict[str, Any] = {}
    too_large = {(100, 2), (50, 4), (25, 8), (5, 40)}
    pieces = [(100, 2), (50, 3), (50, 4), (25, 7), (25, 8), *((5, n) for n in range(36, 41))]
    for size, number in pieces:
        path = _sized_path(size, number)
        items = [big] if (size, number) in too_large else [small] * size
        entries[path] = ok(path, items, next_link("repos/octo/demo/pulls", number))
    for number in range(196, 201):
        path = _sized_path(1, number)
        items = [big] if number == 200 else [small]
        entries[path] = ok(path, items, next_link("repos/octo/demo/pulls", number))
    _answer(tmp_path, monkeypatch, _answers(entries))
    read = _read_second_page(4000, monkeypatch)
    assert len(read.items) == 99
    assert (read.left_out, read.more, read.etag) == (True, True, None)


@pytest.mark.parametrize(
    ("stamp", "seconds", "due"),
    [
        (None, 0, True),
        ({"outcome": "succeeded"}, 60, False),
        ({"outcome": "succeeded"}, 61, True),
        ({"outcome": "network_error"}, 60, False),
        ({"outcome": "network_error"}, 61, True),
        # No reset time to wait for: a window, like any failure.
        ({"outcome": "rate_limited"}, 61, True),
        # A reset time holds it past the window, and no longer.
        ({"outcome": "rate_limited", "reset_at": "2026-09-17T13:00:00Z"}, 61, False),
        ({"outcome": "rate_limited", "reset_at": "2026-09-17T13:00:00Z"}, 3600, True),
        # A local-only success does not lift the independent network hold.
        ({"outcome": "succeeded", "reset_at": "2026-09-17T13:00:00Z"}, 61, False),
        ({"outcome": "succeeded", "reset_at": "2026-09-17T13:00:00Z"}, 3600, True),
        # A reset time inside the window does not shorten the window.
        ({"outcome": "rate_limited", "reset_at": "2026-09-17T12:00:10Z"}, 30, False),
    ],
)
def test_an_automatic_refresh_waits_a_window_and_for_a_reset(
    stamp: dict[str, Any] | None, seconds: int, due: bool
) -> None:
    kept = None if stamp is None else PullRefreshStamp(at="2026-09-17T12:00:00Z", **stamp)
    assert refresh_is_due(kept, now=FETCHED_AT + timedelta(seconds=seconds)) is due


def test_catalog_reconnect_retries_an_early_network_failure_only_once(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_list_refresh(
        repository.home, repository.slug, "all", PullRefreshStamp(outcome="network_error", at=STAMP)
    )
    now = 100.0
    attempts: list[bool] = []
    monkeypatch.setattr(pull_list_route, "monotonic", lambda: now)

    async def refresh(*args: Any, **kwargs: Any) -> None:
        attempts.append(kwargs["take_retry"]())

    monkeypatch.setattr(pull_list_refresh, "refresh_pull_list", refresh)

    async def exercise() -> None:
        nonlocal now
        coordinator = RefreshCoordinator()
        view = ListView(repository, coordinator, False)
        ask = refresh_request({"reconnect": True})
        assert not refresh_wanted(view, RefreshRequest("open"))
        wanted = refresh_wanted(view, ask)
        assert wanted == "reconnect"
        assert pull_list_route.start_refresh(view, ask, wanted=wanted) == "started"
        await coordinator.drain(timeout_s=2)
        assert pull_list_route.start_refresh(view, ask, wanted=wanted) == "not_due"
        now += 60
        assert pull_list_route.start_refresh(view, ask, wanted=wanted) == "started"
        await coordinator.drain(timeout_s=2)
        await coordinator.aclose()

    asyncio.run(exercise())
    assert attempts == [True, True]


@pytest.mark.parametrize(
    "outcome", ["gh_missing", "not_logged_in", "not_found_or_private", "rate_limited"]
)
def test_catalog_reconnect_cannot_bypass_a_non_network_failure(
    repository: ListedRepository, outcome: RefreshOutcome
) -> None:
    write_list_refresh(
        repository.home, repository.slug, "all", PullRefreshStamp(outcome=outcome, at=STAMP)
    )
    view = ListView(repository, None, False)
    assert refresh_wanted(view, refresh_request({"reconnect": True})) is False
    if outcome == "rate_limited":
        assert refresh_wanted(view, refresh_request({"retry": True})) is False


@pytest.mark.parametrize("status", [502, 503])
def test_catalog_server_outage_keeps_cached_rows_without_an_early_reconnect(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    items = [generated_item(1)]
    seeded = _seed(repository, items)
    _provider(monkeypatch, items)
    monkeypatch.setattr(pull_list_refresh, "gh_graphql", gh.gh_graphql)

    async def run(_exe: Any, args: Any, **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(
            args,
            1,
            f"HTTP/2.0 {status}\r\n\r\n".encode() + b'{"message":"private upstream detail"}',
            b"",
        )

    monkeypatch.setattr(gh, "_run_in", run)
    with pytest.raises(PullDataError) as failure:
        asyncio.run(refresh_pull_list(repository, "open", retry=True))
    assert failure.value.state == "github_unavailable"
    stamp = read_list_refresh(repository.home, repository.slug, "all")
    assert stamp is not None and stamp.outcome == "github_unavailable"
    assert stamp.message == f"GitHub answered HTTP {status}"
    assert read_catalog(repository.home, repository.slug) == seeded
    view = ListView(repository, None, False)
    assert not refresh_wanted(view, refresh_request({"reconnect": True}))


def test_catalog_retries_back_off_when_github_omits_a_rate_reset(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = FETCHED_AT
    items = [generated_item(1)]
    _seed(repository, items)
    _provider(monkeypatch, items)
    monkeypatch.setattr(pull_list, "utc_now", lambda: now)

    async def limited(*args: Any, **kwargs: Any) -> Any:
        raise GhError("GitHub's API rate limit is exhausted", state="rate_limited")

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", limited)
    view = ListView(repository, None, False)
    for seconds in (60, 120):
        with pytest.raises(PullDataError) as failure:
            asyncio.run(refresh_pull_list(repository, "open", retry=True))
        assert failure.value.state == "rate_limited"
        until = now + timedelta(seconds=seconds)
        stamp = read_list_refresh(repository.home, repository.slug, "all")
        assert stamp is not None and stamp.reset_at == utc_stamp(until)
        assert not refresh_wanted(view, refresh_request({"retry": True}))
        assert not refresh_wanted(view, refresh_request({"reconnect": True}))
        now = until

    _provider(monkeypatch, items)
    assert refresh_wanted(view, refresh_request({"retry": True})) is True
    asyncio.run(refresh_pull_list(repository, "open", retry=True))
    stamp = read_list_refresh(repository.home, repository.slug, "all")
    assert stamp is not None and stamp.outcome == "succeeded"


@pytest.mark.parametrize(
    ("errors", "state", "error_type"),
    [
        ([{"type": "RATE_LIMITED", "message": "rate limit exhausted"}], "rate_limited", GhError),
        (
            [{"type": "NOT_FOUND", "message": "secret repository name"}],
            "not_found_or_private",
            GhError,
        ),
        (
            [{"type": "FORBIDDEN", "message": "arbitrary private upstream detail"}],
            "not_found_or_private",
            GhError,
        ),
        ([{"message": "invalid cursor"}], "gh_failed", GhCursorError),
        (
            [
                {
                    "type": "INVALID_CURSOR_ARGUMENTS",
                    "message": "`YWJjZA==` does not appear to be a valid cursor.",
                }
            ],
            "gh_failed",
            GhCursorError,
        ),
        ([{"message": "arbitrary private upstream detail"}], "gh_failed", GhError),
    ],
)
def test_graphql_200_errors_never_publish_partial_data(
    monkeypatch: pytest.MonkeyPatch,
    errors: list[dict[str, str]],
    state: str,
    error_type: type[GhError],
) -> None:
    async def run(_exe: Any, args: Any, **kwargs: Any) -> Any:
        payload = json.dumps({"data": {"must_not_escape": True}, "errors": errors}).encode()
        return subprocess.CompletedProcess(
            args, 0, b"HTTP/2.0 200 OK\r\nx-ratelimit-reset: 1789646400\r\n\r\n" + payload, b""
        )

    monkeypatch.setattr(gh, "_run_in", run)
    with pytest.raises(GhError) as caught:
        asyncio.run(gh.gh_graphql("query Fixed { viewer { login } }", {}, now=FETCHED_AT))
    assert type(caught.value) is error_type
    assert caught.value.state == state
    assert "secret" not in str(caught.value) and "private upstream" not in str(caught.value)


def test_graphql_variables_are_separate_literal_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    async def run(_exe: str, args: list[str], **kwargs: Any) -> Any:
        calls.append(args)
        return subprocess.CompletedProcess(
            args, 0, b'HTTP/2.0 200 OK\r\n\r\n{"data":{"ok":true}}', b""
        )

    monkeypatch.setattr(gh, "_run_in", run)
    assert asyncio.run(
        gh.gh_graphql(
            "query Fixed { viewer { login } }",
            {"owner": "--help", "cursor": "@private-file", "count": 100, "omit": None},
        )
    ) == {"ok": True}
    assert calls[0][-6:] == ["-f", "owner=--help", "-f", "cursor=@private-file", "-F", "count=100"]
    with pytest.raises(ValueError):
        asyncio.run(gh.gh_graphql("mutation Unsafe {}", {}))


def test_provider_account_change_and_malformed_rows_leave_checkpoint(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _seed(repository, [generated_item(7)])
    _provider(monkeypatch, [generated_item(2)])
    real = pull_list_refresh.gh_graphql

    async def wrong_account(*args: Any, **kwargs: Any) -> Any:
        answer = await real(*args, **kwargs)
        answer["viewer"]["login"] = "other"
        return answer

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", wrong_account)
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "account_changed"
    assert read_catalog(repository.home, repository.slug) == state

    async def wrong_row(*args: Any, **kwargs: Any) -> Any:
        answer = await real(*args, **kwargs)
        answer["repository"]["page"]["nodes"][0]["number"] = "not-a-number"
        return answer

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", wrong_row)
    with pytest.raises(PullDataError):
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert read_catalog(repository.home, repository.slug) == state


def test_catalog_response_keeps_its_reader_after_settings_change(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _provider(monkeypatch, [generated_item(7)])
    real = pull_list_refresh.gh_graphql
    configured_reader = READER
    checks = 0

    async def account_now() -> str:
        nonlocal checks
        checks += 1
        return configured_reader

    async def response_then_switch(*args: Any, **kwargs: Any) -> Any:
        nonlocal configured_reader
        answer = await real(*args, **kwargs)
        configured_reader = "other-reader"
        return answer

    monkeypatch.setattr(pull_list_refresh, "active_account", account_now)
    monkeypatch.setattr(pull_list_refresh, "gh_graphql", response_then_switch)
    result = asyncio.run(refresh_pull_list(repository, "all"))
    assert configured_reader == "other-reader" and checks == 1
    assert result.reader == f"gh:{READER}" and result.cached["all"] == 1
    assert catalog_row(repository.home, repository.slug, 7) is not None
    assert calls == ["graphql:all:start"]


def test_busy_catalog_checkpoint_does_not_restart_the_open_scan(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(7)]
    seeded = _seed(repository, items)
    calls = _provider(monkeypatch, items)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(hours=2))

    def read_during_commit(home: Path, slug: str) -> CatalogState | None:
        # In WAL mode, a concurrent writer holding BEGIN IMMEDIATE never blocks readers
        # or makes read_catalog look cold.
        monkeypatch.setattr(pull_list_refresh, "read_catalog", read_catalog)
        with contextlib.closing(sqlite3.connect(_path(repository), isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                return read_catalog(home, slug)
            finally:
                db.execute("ROLLBACK")

    monkeypatch.setattr(pull_list_refresh, "read_catalog", read_during_commit)
    refreshed = asyncio.run(refresh_pull_list(repository, "open"))
    assert refreshed.epoch == seeded.epoch
    assert calls == ["graphql:updated:start"]


def test_catalog_next_viewer_cannot_mix_rows_or_advance_the_checkpoint(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _provider(monkeypatch, [generated_item(n) for n in range(1, 202)])
    real = pull_list_refresh.gh_graphql

    async def switched_page(*args: Any, **kwargs: Any) -> Any:
        answer = await real(*args, **kwargs)
        if len(calls) == 2:
            answer["viewer"]["login"] = "other-reader"
        return answer

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", switched_page)
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all"))
    assert caught.value.state == "account_changed"
    kept = read_catalog(repository.home, repository.slug)
    assert kept is not None and kept.reader == f"gh:{READER}"
    assert kept.cached["all"] == 100 and kept.cursors["all"] == "all-100"
    assert catalog_row(repository.home, repository.slug, 201) is not None
    assert catalog_row(repository.home, repository.slug, 101) is None
    assert calls == ["graphql:all:start", "graphql:all:all-100"]


def test_catalog_stale_reader_response_cannot_replace_a_new_reader_checkpoint(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(repository, [generated_item(9)])
    calls = _provider(monkeypatch, [generated_item(7)])
    real = pull_list_refresh.gh_graphql
    replacement: CatalogState | None = None

    async def concurrent_reader(*args: Any, **kwargs: Any) -> Any:
        nonlocal replacement
        answer = await real(*args, **kwargs)
        if len(calls) == 1:
            replacement = await asyncio.to_thread(
                _seed, repository, [generated_item(20)], reader="other-reader"
            )
        else:
            answer["viewer"]["login"] = "other-reader"
        return answer

    monkeypatch.setattr(pull_list_refresh, "gh_graphql", concurrent_reader)
    with pytest.raises(PullDataError) as caught:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert caught.value.state == "account_changed"
    assert replacement is not None
    assert read_catalog(repository.home, repository.slug) == replacement
    assert catalog_row(repository.home, repository.slug, 20) is not None
    assert catalog_row(repository.home, repository.slug, 7) is None
    assert calls == ["graphql:updated:start", "graphql:all:start"]


def test_network_slot_is_released_between_pages(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    _provider(monkeypatch, [generated_item(n) for n in range(1, 201)])
    real = pull_list_refresh._read_page  # pyright: ignore[reportPrivateUsage]

    async def exercise() -> None:
        slot = asyncio.Semaphore(1)
        entered, next_read = asyncio.Event(), asyncio.Event()
        order: list[str] = []

        async def held(*args: Any, **kwargs: Any) -> Any:
            order.append(str(args[2]))
            if args[2] is None:
                entered.set()
                await next_read.wait()
            return await real(*args, **kwargs)

        monkeypatch.setattr(pull_list_refresh, "_read_page", held)
        task = asyncio.create_task(refresh_pull_list(repository, "all", slot=slot))
        await entered.wait()

        async def foreground() -> None:
            async with slot:
                order.append("foreground")

        foreground_task = asyncio.create_task(foreground())
        await asyncio.sleep(0)
        next_read.set()
        await asyncio.gather(task, foreground_task)
        assert order == ["None", "foreground", "all-100"]

    asyncio.run(exercise())


def test_page_publication_cas_and_counts_do_not_walk_the_catalog(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _seed(repository, [generated_item(n) for n in range(1, 2001)], complete=False)
    queries: list[str] = []
    original = sqlite3.connect

    def traced(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        db = original(*args, **kwargs)
        db.set_trace_callback(queries.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", traced)
    assert publish_page(repository, state, state, (_row(generated_item(2001))[0],))
    assert not publish_page(repository, state, state, (_row(generated_item(2002))[0],))
    current = read_catalog(repository.home, repository.slug)
    assert current is not None and current.cached["all"] == 2001
    assert publish_page(repository, current, current, (_row(generated_item(2002))[0],))
    assert not any("COUNT(" in query.upper() for query in queries)
    with original(_path(repository)) as db:
        plans = db.execute(
            "EXPLAIN QUERY PLAN SELECT body FROM pulls "
            "WHERE state=? AND updated_at=? AND number<? ORDER BY number DESC LIMIT 100",
            ("open", STAMP, 1000),
        ).fetchall()
    assert any("SEARCH pulls USING INDEX pulls_state_updated_number" in plan[3] for plan in plans)
    assert any("AND number<?" in plan[3] for plan in plans)


def test_hostile_bounded_rows_round_trip_without_dropped_rows(repository: ListedRepository) -> None:
    items = [
        generated_item(n) | {"title": "\x00" * 3000, "labels": [{"name": "\x00" * 100}] * 100}
        for n in range(1, 101)
    ]
    state = _seed(repository, items)
    loaded, rows, _ = catalog_window(repository.home, repository.slug, "all", limit=100)
    assert loaded == state and len(rows) == 100
    assert all(len(json.dumps(row).encode()) < 32 * 1024 for row in rows)


def test_closed_includes_merged_and_duplicate_pages_do_not_inflate_cached(
    repository: ListedRepository,
) -> None:
    item = generated_item(1) | {"state": "closed", "merged_at": STAMP, "closed_at": STAMP}
    state = _seed(repository, [item])
    assert publish_page(repository, state, state, (_row(item)[0], _row(item)[0]))
    loaded, rows, _ = catalog_window(repository.home, repository.slug, "closed", limit=100)
    assert loaded is not None and loaded.cached == {"all": 1, "open": 0, "closed": 1}
    assert rows[0]["state"] == "merged"


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
@pytest.mark.parametrize("kind", ["shared", "symlink"])
def test_catalog_sidecars_follow_private_path_admission(
    repository: ListedRepository, tmp_path: Path, suffix: str, kind: str
) -> None:
    _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    side = Path(str(_path(repository)) + suffix)
    if kind == "shared":
        side.write_bytes(b"untrusted")
        side.chmod(0o644)
    else:
        other = tmp_path / "other"
        other.write_bytes(b"untrusted")
        other.chmod(0o600)
        side.symlink_to(other)
    before = _fingerprint(repository.home)
    assert catalog_window(repository.home, repository.slug, "all", limit=100) == (None, [], None)
    assert _fingerprint(repository.home) == before


def test_catalog_and_its_journal_files_share_one_directory_verification(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each catalog open verifies the path to its directory once, not once per file.

    A read checks the catalog and three journal files. When each was opened on its own,
    every open verified the home's ancestors and directories again, and a busy server
    spent seconds giving up and retaking the GIL for those system calls.
    """
    from metabrowser import home as home_module

    _seed(repository, [generated_item(1)])
    walks: list[Path] = []
    real_walk = home_module._verify_home_ancestors  # pyright: ignore[reportPrivateUsage]

    def counting_walk(home: Path) -> None:
        walks.append(home)
        real_walk(home)

    monkeypatch.setattr(home_module, "_verify_home_ancestors", counting_walk)
    state = read_catalog(repository.home, repository.slug)
    assert state is not None
    assert walks == [repository.home]


def test_missing_source_is_not_created_by_catalog_publication(repository: ListedRepository) -> None:
    missing = ListedRepository(repository.home, "missing-source", "octo", "demo")
    state = CatalogState(
        source=missing.source,
        repository_id="R_demo",
        reader=f"gh:{READER}",
        fetched_at=STAMP,
        count_at=STAMP,
    )
    with pytest.raises(FileNotFoundError):
        publish_page(missing, None, state, ())
    assert not (repository.home / "sources/missing-source").exists()


def test_cancelled_job_releases_demand_ownership(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        entered = asyncio.Event()
        coordinator = RefreshCoordinator(limit=1)

        async def held(*args: Any, **kwargs: Any) -> None:
            entered.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(pull_list_refresh, "refresh_pull_list", held)
        pull_list_route.start_refresh(
            ListView(repository, coordinator, False), RefreshRequest("open"), wanted=True
        )
        await entered.wait()
        await coordinator.aclose()
        assert not pull_list_route._DEMANDS  # pyright: ignore[reportPrivateUsage]

    asyncio.run(exercise())


def test_two_coordinators_have_independent_demand_ownership(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        coordinators = [RefreshCoordinator(limit=1), RefreshCoordinator(limit=1)]
        release = asyncio.Event()
        entered = 0
        all_entered = asyncio.Event()
        observed: list[Any] = []

        async def held(*args: Any, **kwargs: Any) -> None:
            nonlocal entered
            entered += 1
            if entered == 2:
                all_entered.set()
            await release.wait()
            observed.append(kwargs["demand"]())

        monkeypatch.setattr(pull_list_refresh, "refresh_pull_list", held)
        for coord, name in zip(coordinators, ("open", "closed"), strict=True):
            pull_list_route.start_refresh(
                ListView(repository, coord, False), RefreshRequest(name), wanted=True
            )
        await all_entered.wait()
        release.set()
        await asyncio.gather(*(coord.drain(timeout_s=2) for coord in coordinators))
        assert set(observed) == {("open", 500), ("closed", 500)}
        await asyncio.gather(*(coord.aclose() for coord in coordinators))
        assert not pull_list_route._DEMANDS  # pyright: ignore[reportPrivateUsage]

    asyncio.run(exercise())


def test_overlapping_worker_keeps_rate_hold_and_stops_before_next_page(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _provider(monkeypatch, [generated_item(n) for n in range(1, 251)])
    real = pull_list_refresh._read_page  # pyright: ignore[reportPrivateUsage]
    reset = utc_stamp(FETCHED_AT + timedelta(minutes=2))

    async def exercise() -> None:
        entered, release = asyncio.Event(), asyncio.Event()

        async def provider(*args: Any, **kwargs: Any) -> Any:
            task = asyncio.current_task()
            if task is not None and task.get_name() == "limited-worker":
                raise PullDataError("rate_limited", "provider hold", reset_at=reset)
            if args[2] is None:
                entered.set()
                await release.wait()
            return await real(*args, **kwargs)

        monkeypatch.setattr(pull_list_refresh, "_read_page", provider)
        first = asyncio.create_task(refresh_pull_list(repository, "all"))
        await entered.wait()
        other = asyncio.create_task(refresh_pull_list(repository, "all"), name="limited-worker")
        with pytest.raises(PullDataError):
            await other
        release.set()
        with pytest.raises(PullDataError) as caught:
            await first
        assert caught.value.state == "rate_limited"

    asyncio.run(exercise())
    stamp = read_list_refresh(repository.home, repository.slug, "all")
    assert stamp is not None and stamp.reset_at == reset
    state = read_catalog(repository.home, repository.slug)
    assert state is not None and state.cached["all"] == 100
    assert calls == ["graphql:all:start"]


def test_repository_reset_reports_known_provider_total_between_pages(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _seed(repository, [generated_item(n) for n in range(1, 201)], complete=False)
    resumed = old.model_copy(update={"backfill_cursor": "all-100"})
    assert publish_page(repository, old, resumed, ())
    _provider(monkeypatch, [generated_item(n) for n in range(1, 18)], repository_id="R_replaced")
    real = pull_list_refresh._read_page  # pyright: ignore[reportPrivateUsage]
    observed: list[Any] = []

    async def provider(*args: Any, **kwargs: Any) -> Any:
        if args[2] == "all-100":
            return await real(args[0], args[1], None, **kwargs)
        envelope = pull_list_envelope(ListView(repository, None, True), ListWindow("all"))
        observed.append(
            (envelope["total"], envelope["repository_total"], envelope["catalog_fetched"])
        )
        return await real(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "_read_page", provider)
    assert asyncio.run(refresh_pull_list(repository, "all")).cached["all"] == 17
    assert observed == [(17, 17, 0)]


@pytest.mark.parametrize("outcome", ["succeeded", "network_error"])
def test_outcome_writer_cannot_erase_another_workers_hold(
    repository: ListedRepository, outcome: Any
) -> None:
    hold = PullRefreshStamp(
        outcome="rate_limited", at=STAMP, reset_at=utc_stamp(FETCHED_AT + timedelta(minutes=2))
    )
    write_list_refresh(repository.home, repository.slug, "all", hold)
    write_list_refresh(
        repository.home, repository.slug, "all", PullRefreshStamp(outcome=outcome, at=STAMP)
    )
    assert read_list_refresh(repository.home, repository.slug, "all") == hold


def test_cancelled_stamp_waiter_cannot_publish_after_lock_release(
    repository: ListedRepository,
) -> None:
    _seed(repository, [generated_item(1)])
    entered, release = threading.Event(), threading.Event()

    def hold() -> None:
        with contextlib.closing(sqlite3.connect(_path(repository), isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            entered.set()
            release.wait(5)
            db.execute("ROLLBACK")

    thread = threading.Thread(target=hold)
    thread.start()
    assert entered.wait(5)

    async def exercise() -> None:
        stamp = PullRefreshStamp(outcome="succeeded", at=STAMP)
        task = asyncio.create_task(
            run_lock_section(
                partial(write_list_refresh, repository.home, repository.slug, "all", stamp)
            )
        )
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    try:
        asyncio.run(exercise())
    finally:
        release.set()
        thread.join(5)
    assert read_list_refresh(repository.home, repository.slug, "all") is None


@pytest.mark.parametrize(
    "alter",
    [
        "CREATE TRIGGER unexpected AFTER INSERT ON pulls BEGIN DELETE FROM pulls WHERE number <> NEW.number; END",
        "DROP INDEX pulls_state_updated_number",
        "CREATE VIEW unexpected AS SELECT number FROM pulls",
        "CREATE TABLE unexpected(value TEXT)",
    ],
)
def test_incompatible_sqlite_schema_is_refused_by_reads_and_by_writes_until_it_is_cleared(
    repository: ListedRepository, alter: str
) -> None:
    state = _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    path = _path(repository)
    with contextlib.closing(sqlite3.connect(path)) as db, db:
        db.execute(alter)
    before = _fingerprint(repository.home)
    assert catalog_window(repository.home, repository.slug, "all", limit=100) == (None, [], None)
    assert _fingerprint(repository.home) == before
    # SQLite reads it, so it is some build's catalog and not damage: a writer leaves it.
    with pytest.raises(UnknownCatalogError):
        publish_page(repository, state, state, (_row(generated_item(2))[0],))
    assert _fingerprint(repository.home) == before

    assert clear_pulls(repository.home, repository.slug) > 0
    assert publish_page(repository, None, state, (_row(generated_item(2))[0],))
    window = catalog_window(repository.home, repository.slug, "all", limit=100)
    assert [row["number"] for row in window[1]] == [2]


# JSON Schema keywords whose value names schemas, rather than being one, and keywords
# whose value is data, kept whole whatever its keys are.
_SCHEMA_MAPS = frozenset({"properties", "$defs", "definitions", "patternProperties"})
_SCHEMA_DATA = frozenset({"default", "const", "enum", "examples", "required"})


def _shape(value: object) -> str:
    """A digest of a schema, without the prose a docstring change would move.

    ``title`` and ``description`` are dropped from schema objects only: under
    ``properties`` a ``title`` is a field's name, and that field's schema stays in.
    """

    def schema(node: object) -> object:
        if isinstance(node, list | tuple):
            members: list[object] = list(node)  # pyright: ignore[reportUnknownArgumentType]
            return [schema(item) for item in members]
        if not isinstance(node, dict):
            return node
        items: dict[str, object] = node  # pyright: ignore[reportUnknownVariableType]
        kept: dict[str, object] = {}
        for key, item in items.items():
            if key in {"title", "description"}:
                continue
            if key in _SCHEMA_MAPS and isinstance(item, dict):
                named: dict[str, object] = item  # pyright: ignore[reportUnknownVariableType]
                kept[key] = {name: schema(sub) for name, sub in named.items()}
            elif key in _SCHEMA_DATA:
                kept[key] = item
            else:
                kept[key] = schema(item)
        return kept

    return hashlib.sha256(json.dumps(schema(value), sort_keys=True).encode()).hexdigest()[:16]


def test_each_catalog_shape_is_pinned_to_the_version_that_names_it() -> None:
    """An older release tells a newer catalog from a damaged one only by these versions.

    A change to the tables, the checkpoint, or a row's fields fails here. Raise the version
    beside it, so an older release that meets the catalog leaves it alone as a newer one's
    instead of replacing it, then record the new digest. The checkpoint gained
    ``delta_started_at`` on 2026-11-11 with no version raised; this check would have asked
    for one.
    """

    assert {
        "tables, CATALOG_SCHEMA": (pull_catalog.CATALOG_SCHEMA, _shape(pull_catalog._SCHEMA)),  # pyright: ignore[reportPrivateUsage]
        "checkpoint, CHECKPOINT_SCHEMA": (
            pull_catalog.CHECKPOINT_SCHEMA,
            _shape(CatalogState.model_json_schema()),
        ),
        "rows, CATALOG_PROJECTION": (CATALOG_PROJECTION, _shape(PullListRow.model_json_schema())),
    } == {
        "tables, CATALOG_SCHEMA": (9, "ac52cbedf8ff3d86"),
        "checkpoint, CHECKPOINT_SCHEMA": (2, "f9c12f7ddd057cbd"),
        "rows, CATALOG_PROJECTION": (3, "d1a36a5386522286"),
    }
    # A checkpoint writes the version it names, or an older release cannot see it.
    assert CatalogState.model_fields["schema_version"].default == pull_catalog.CHECKPOINT_SCHEMA


def test_v3_rollback_catalog_upgrades_in_place_to_v4_wal_preserving_rows_and_status(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Existing 0.17.0 schema-3 rollback catalogs upgrade in place to v4 WAL with zero refetches."""
    from metabrowser.builtin_plugins.github.pull_status import (
        BUCKETS,
        ChecksSummary,
        PullStatus,
    )

    items = [generated_item(1), generated_item(2)]
    initial = _seed(repository, items)
    kept_status = PullStatus(
        number=1,
        head="a" * 40,
        base_ref="main",
        observed_at=STAMP,
        observed_by="read",
        conflicts="mergeable",
        merge_state="clean",
        review_decision="approved",
        checks=ChecksSummary(
            state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
        ),
    )
    assert pull_catalog.write_pull_status(repository, kept_status)
    make_v3_catalog(repository)

    # Read-only GET on a v3 rollback catalog succeeds with zero mutations on disk.
    before = _fingerprint(repository.home)
    state_ro, rows_ro, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
    assert state_ro == initial and [r["number"] for r in rows_ro] == [2, 1]
    assert pull_catalog.read_pull_status(repository.home, repository.slug, 1) == kept_status
    assert _fingerprint(repository.home) == before

    # First writer (upgrade_catalog / refresh) upgrades in place to v4 WAL with zero GitHub calls.
    calls = _provider(monkeypatch, items)
    assert pull_catalog.upgrade_catalog(repository)
    assert calls == []
    # Passive checkpoint flushes the bumped user_version into the main DB header before pool close.
    header = _path(repository).read_bytes()[:100]
    assert int.from_bytes(header[60:64]) == pull_catalog.CATALOG_SCHEMA
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_path(repository))) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA user_version").fetchone() == (pull_catalog.CATALOG_SCHEMA,)
        assert db.execute("SELECT COUNT(*) FROM pulls").fetchone() == (2,)
        assert db.execute("SELECT COUNT(*) FROM pull_status").fetchone() == (1,)
    assert read_catalog(repository.home, repository.slug) == initial
    assert pull_catalog.read_pull_status(repository.home, repository.slug, 1) == kept_status


def test_older_release_header_check_refuses_v4_wal_catalog_as_newer_cache(
    repository: ListedRepository,
) -> None:
    """Shipped <= 0.17.0 builds read ``header[60:64]`` before WAL refusal and report ``newer_cache``."""
    _seed(repository, [generated_item(1)])
    LOCAL_SQLITE_POOL.close_all()
    header = _path(repository).read_bytes()[:100]
    assert header[18:20] == b"\x02\x02"
    found_user_version = int.from_bytes(header[60:64])
    assert found_user_version == pull_catalog.CATALOG_SCHEMA
    # Replicate shipped 0.17.0 _admit order: header[18:20] != b"\x01\x01" checks user_version <= 3 FIRST.
    with pytest.raises(
        pull_catalog.NewerCatalogError,
        match=f"catalog schema {pull_catalog.CATALOG_SCHEMA}, where this release reads up to 3",
    ):
        pull_catalog._refuse_newer("catalog schema", found_user_version, 3)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("owner", ["OcTo", "someone"])
def test_fake_graphql_respects_repository_identity(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner: str
) -> None:
    answers = {"auth": account(), "api": catalog_entries([generated_item(1)]), "api_failure": None}
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)
    selected = ListedRepository(repository.home, repository.slug, owner, "DeMo")
    request = pull_list_refresh._read_page(selected, "all", None, login=READER)  # pyright: ignore[reportPrivateUsage]
    if owner == "OcTo":
        assert asyncio.run(request).totals["all"] == 1
    else:
        with pytest.raises(PullDataError) as caught:
            asyncio.run(request)
        assert caught.value.state == "not_found_or_private"


def test_a_whole_list_of_an_earlier_projection_is_read_again_and_stays_whole(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The backfill reads such a list again from its first page, once, and resumes.

    Through that pass the list is whole, as it was: no pull request is missing, so the
    route says ``complete`` and a reader's own scan has nothing to start for. What the
    pass has not reached is told by ``rows_projection``, which is this build's only after
    the last page.
    """

    items = [generated_item(n) for n in range(1, 251)]
    _seed(repository, items)
    # An actual pre-avatar cache has neither the checkpoint field nor the row field. A
    # reader's scan that completed its list left the backfill's cursor where it stood.
    with sqlite3.connect(_path(repository)) as db:
        checkpoint = json.loads(db.execute("SELECT value FROM checkpoint").fetchone()[0])
        del checkpoint["projection_version"]
        checkpoint["backfill_cursor"] = "all-250"
        checkpoint["cursors"]["open"] = "open-200"
        checkpoint["covered"]["open"] = 200
        db.execute("UPDATE checkpoint SET value=?", (json.dumps(checkpoint),))
        for number, body in db.execute("SELECT number,body FROM pulls").fetchall():
            value = json.loads(body)
            del value["author_avatar_url"]
            db.execute("UPDATE pulls SET body=? WHERE number=?", (json.dumps(value), number))
    old = read_catalog(repository.home, repository.slug)
    assert old is not None and old.projection_version == 0 and old.done["all"]
    assert old.rows_projection == 0 and old.backfill_from is None
    write_list_refresh(
        repository.home,
        repository.slug,
        "all",
        PullRefreshStamp(
            outcome="succeeded",
            at=STAMP,
            reader=old.reader,
        ),
    )
    for item in items:
        item["user"]["avatar_url"] = "https://avatars.githubusercontent.com/u/123?v=4"
    calls = _provider(monkeypatch, items)
    before = _fingerprint(repository.home)
    view = ListView(repository, None, False)
    envelope = pull_list_envelope(view, ListWindow("all"))
    assert envelope["complete"] and envelope["catalog_fetched"] == 250
    assert envelope["rows"][0]["actor"]["avatar_url"] is None
    # The pass is due as any backfill page is: background work the next ask starts.
    assert refresh_wanted(view, RefreshRequest("all", 500)) == "backfill"
    assert calls == [] and _fingerprint(repository.home) == before
    real = pull_list_refresh._read_page

    async def interrupt() -> None:
        paused = asyncio.Event()

        async def held(*args: Any, **kwargs: Any) -> Any:
            if args[2] == "all-100":
                paused.set()
                await asyncio.Event().wait()
            return await real(*args, **kwargs)

        monkeypatch.setattr(pull_list_refresh, "_read_page", held)
        task = asyncio.create_task(refresh_pull_list(repository, "all", retry=True))
        await paused.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(interrupt())
    # From the first page, not from the cursor that stood.
    assert calls == ["graphql:updated:start", "graphql:all:start"]
    partial = read_catalog(repository.home, repository.slug)
    assert partial is not None and partial.done["all"] and partial.backfill_cursor == "all-100"
    assert partial.rows_projection == 0 and partial.backfill_due
    assert partial.cached == old.cached and partial.totals == old.totals
    assert partial.epoch == old.epoch and partial.watermark == old.watermark
    assert partial.cursors["open"] == old.cursors["open"]
    assert partial.covered["open"] == old.covered["open"]
    assert partial.fetched_at == old.fetched_at
    envelope = pull_list_envelope(view, ListWindow("all"))
    assert envelope["complete"] and envelope["catalog_fetched"] == 250
    assert (
        envelope["rows"][0]["actor"]["avatar_url"]
        == "https://avatars.githubusercontent.com/u/123?s=40"
    )
    oldest = catalog_row(repository.home, repository.slug, 1)
    assert oldest is not None and oldest.author_avatar_url is None
    monkeypatch.setattr(pull_list_refresh, "_read_page", real)
    calls.clear()
    final = asyncio.run(refresh_pull_list(repository, "all"))
    assert calls == ["graphql:all:all-100", "graphql:all:all-200"]
    assert final.done["all"] and final.cached == old.cached
    assert final.rows_projection == CATALOG_PROJECTION and not final.backfill_due
    oldest = catalog_row(repository.home, repository.slug, 1)
    assert oldest is not None and oldest.author_avatar_url is not None
    assert not refresh_wanted(view, RefreshRequest("all", 500))
    calls.clear()
    asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert calls == ["graphql:updated:start"]


def test_a_job_that_loses_that_passs_first_page_goes_on_from_the_winners_cursor(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(n) for n in range(1, 151)]
    old = _seed(repository, items)
    assert publish_page(repository, old, old.model_copy(update={"projection_version": 0}), ())
    calls = _provider(monkeypatch, items)
    real = pull_list_refresh._publish
    attempted = False

    async def competing(
        repo: ListedRepository,
        previous: CatalogState | None,
        proposed: CatalogState,
        rows: tuple[pull_list.PullListRow, ...],
    ) -> bool:
        nonlocal attempted
        if not attempted and previous is not None and previous.projection_version == 0:
            attempted = True
            # Another process's job read the same first page and wrote it first.
            assert await real(repo, previous, proposed, rows)
        return await real(repo, previous, proposed, rows)

    monkeypatch.setattr(pull_list_refresh, "_publish", competing)
    final = asyncio.run(refresh_pull_list(repository, "all"))
    assert attempted and calls == ["graphql:all:start", "graphql:all:all-100"]
    assert final.done["all"] and final.cached == old.cached and final.epoch == old.epoch
    assert final.rows_projection == CATALOG_PROJECTION


def test_a_delta_scan_under_way_is_resumed_before_that_pass_and_the_checkpoint_stands(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _seed(repository, [generated_item(7)])
    proposed = old.model_copy(
        update={
            "projection_version": 0,
            "delta_started": True,
            "delta_cursor": "updated-100",
            "delta_watermark": STAMP,
        }
    )
    assert publish_page(repository, old, proposed, ())
    old = read_catalog(repository.home, repository.slug)
    assert old is not None
    calls = _provider(monkeypatch, [generated_item(7)])

    async def exercise() -> None:
        entered = asyncio.Event()

        async def held(*args: Any, **kwargs: Any) -> Any:
            assert args[2] == "updated-100" and kwargs["updated"]
            entered.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(pull_list_refresh, "_read_page", held)
        task = asyncio.create_task(refresh_pull_list(repository, "all"))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(exercise())
    # Nothing is written to say a pass is due: the checkpoint that was read says so.
    assert read_catalog(repository.home, repository.slug) == old and calls == []


def _backfill_pages(monkeypatch: pytest.MonkeyPatch, repository: ListedRepository) -> list[Any]:
    """Each backfill page as it is asked: the cursor, and the checkpoint that stood then."""

    real = pull_list_refresh._read_page
    asked: list[Any] = []

    async def recorded(*args: Any, **kwargs: Any) -> Any:
        if kwargs["backfill"]:
            asked.append((args[2], read_catalog(repository.home, repository.slug)))
        return await real(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "_read_page", recorded)
    return asked


def test_a_list_an_earlier_projection_left_part_way_is_completed_then_read_again(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its backfill reads on from where it stood, so the list is whole as soon as it can be.

    What that backfill read before its cursor is an earlier projection's, which only a
    pass from the first page reaches, so completing the list claims no more than that.
    """

    items = [generated_item(n) for n in range(1, 251)]
    old = _seed(repository, items)
    part_way = old.model_copy(
        update={
            "projection_version": 2,
            "done": {"all": False, "open": True, "closed": True},
            "backfill_cursor": "all-100",
        }
    )
    assert publish_page(repository, old, part_way, ())
    _provider(monkeypatch, items)
    asked = _backfill_pages(monkeypatch, repository)
    final = asyncio.run(refresh_pull_list(repository, "all"))
    assert [cursor for cursor, _ in asked] == ["all-100", "all-200", None, "all-100", "all-200"]
    whole = asked[2][1]
    assert whole.done["all"] and whole.rows_projection == 2 and whole.backfill_due
    assert final.done["all"] and final.rows_projection == CATALOG_PROJECTION
    assert not final.backfill_due


def test_a_pass_whose_cursor_github_rejects_begins_again_and_is_not_taken_for_ended(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A whole list keeps a backfill cursor only while it is being read again.

    So clearing a rejected cursor alone would say the pass had ended, with the rows it
    never reached still an earlier projection's.
    """

    items = [generated_item(n) for n in range(1, 251)]
    old = _seed(repository, items)
    assert publish_page(repository, old, old.model_copy(update={"backfill_cursor": "expired"}), ())
    under_way = read_catalog(repository.home, repository.slug)
    assert under_way is not None and under_way.done["all"]
    assert under_way.rows_projection == 0 and under_way.backfill_due
    _provider(monkeypatch, items)
    asked = _backfill_pages(monkeypatch, repository)
    recorded = pull_list_refresh._read_page

    async def rejecting(*args: Any, **kwargs: Any) -> Any:
        if args[2] == "expired":
            asked.append((args[2], None))
            raise GhCursorError("the cursor is invalid")
        return await recorded(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "_read_page", rejecting)
    final = asyncio.run(refresh_pull_list(repository, "all"))
    assert [cursor for cursor, _ in asked] == ["expired", None, "all-100", "all-200"]
    begun_again = asked[1][1]
    assert begun_again.done["all"] and begun_again.backfill_cursor is None
    assert begun_again.rows_projection == 0 and begun_again.backfill_due
    assert final.rows_projection == CATALOG_PROJECTION and final.backfill_cursor is None


def test_a_readers_scan_that_completes_the_list_ends_its_backfill(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [generated_item(n) for n in range(1, 151)]
    old = _seed(repository, items)
    # The backfill stands part way, and the reader's scan of every state has read nothing.
    part_way = old.model_copy(
        update={
            "done": dict.fromkeys(("all", "open", "closed"), False),
            "covered": dict.fromkeys(("all", "open", "closed"), 0),
            "backfill_cursor": "all-100",
        }
    )
    assert publish_page(repository, old, part_way, ())
    _provider(monkeypatch, items)
    asked = _backfill_pages(monkeypatch, repository)
    final = asyncio.run(refresh_pull_list(repository, "all", target=500))
    assert asked == [] and final.done["all"] and final.backfill_cursor is None
    assert final.rows_projection == CATALOG_PROJECTION and not final.backfill_due


def _filterable_items() -> list[dict[str, Any]]:
    """Pull requests that differ in each thing a list query filters or orders by."""

    def assignee(login: str) -> dict[str, Any]:
        return {"login": login, "avatar_url": "https://avatars.githubusercontent.com/u/9?v=4"}

    def milestone(number: int, title: str) -> dict[str, Any]:
        return {"number": number, "title": title, "state": "open"}

    bug = {"name": "bug", "color": "d73a4a", "description": "Something isn't working"}
    ui = {"name": "ui", "color": "0e8a16", "description": None}
    ada = {"login": "ada", "avatar_url": None}
    return [
        head_item(1, "fix/parser", "Fix the parser crash")
        | {
            "labels": [bug],
            "assignees": [assignee("maintainer")],
            "milestone": milestone(3, "v1.3"),
            "review_decision": "APPROVED",
            "comments": 5,
            "updated_at": "2026-09-17T11:59:00Z",
        },
        head_item(2, "feat/tabs", "Add tabs to the panel", draft=True)
        | {
            "user": ada,
            "labels": [bug, ui],
            "milestone": milestone(4, "v2.0"),
            "review_decision": "REVIEW_REQUIRED",
            "comments": 4,
            "reactions_count": 7,
        },
        head_item(3, "feat/sort", "Sort the panel rows")
        | {
            "assignees": [assignee("maintainer"), assignee("reviewer")],
            "review_decision": "CHANGES_REQUESTED",
            "comments": 9,
            "reactions_count": 1,
        },
        head_item(4, "fix/tabs", "Fix a crash in tabs", state="closed", merged=True)
        | {
            "labels": [ui],
            "assignees": [assignee("reviewer")],
            "milestone": milestone(3, "v1.3"),
            "review_decision": "APPROVED",
            "comments": 2,
            "reactions_count": 3,
        },
        head_item(5, "chore/notes", "Tidy the notes", state="closed"),
        head_item(6, "fix/order", "Fix the row order")
        | {
            "user": ada,
            "labels": [bug],
            "milestone": milestone(3, "v1.3"),
            "comments": 1,
            "reactions_count": 2,
        },
    ]


# One query at least for each parameter that selects or orders rows, with an answer the
# rows above make worth checking: no query here matches nothing, or everything, by chance.
_LIST_QUERIES: Final[tuple[dict[str, str], ...]] = (
    {"state": "all"},
    {"state": "open"},
    {"state": "closed"},
    {"state": "open", "substate": "draft"},
    {"state": "open", "substate": "ready"},
    {"state": "closed", "substate": "merged"},
    {"state": "closed", "substate": "unmerged"},
    {"state": "all", "author": "ada"},
    {"state": "all", "label": "bug"},
    {"state": "all", "label": "ui", "author": "ada"},
    {"state": "all", "q": "crash", "mode": "window"},
    {"state": "all", "sort": "created"},
    {"state": "all", "sort": "created", "order": "asc"},
    {"state": "all", "sort": "updated", "order": "asc"},
    {"state": "all", "sort": "updated", "limit": "2"},
    {"state": "all", "assignee": "maintainer"},
    {"state": "all", "assignee": "none"},
    {"state": "all", "milestone": "v1.3"},
    {"state": "open", "milestone": "none"},
    {"state": "all", "review": "approved"},
    {"state": "open", "review": "review_required"},
    {"state": "all", "review": "changes_requested"},
    {"state": "all", "sort": "comments"},
    {"state": "all", "sort": "comments", "order": "asc"},
    {"state": "all", "sort": "reactions"},
    {"state": "all", "label": "bug", "milestone": "v1.3"},
    {"state": "all", "author": "ada", "sort": "comments"},
    {"state": "all", "assignee": "reviewer", "review": "approved", "sort": "reactions"},
)


def _list_answers(repository: ListedRepository) -> list[dict[str, Any]]:
    view = ListView(repository, None, False)
    answers: list[dict[str, Any]] = []
    for params in _LIST_QUERIES:
        query = catalog_query.parse_catalog_query("pull", params)
        window = ListWindow(query.state, limit=query.limit, filter_query=query)
        answers.append(dict(pull_list_envelope(view, window)))
    return answers


def _list_answer(envelope: dict[str, Any]) -> tuple[list[int], int | None, bool]:
    """Which rows a query answered with, in their order, how many matched, and if more follow."""

    numbers = [row["number"] for row in envelope["rows"]]
    return numbers, envelope["matched"], envelope["next_after"] is not None


def _facet_names(facet: Any) -> list[str] | None:
    if facet is None:
        return None
    return [item["name"] if isinstance(item, dict) else item for item in facet]


def test_rows_of_an_earlier_projection_answer_as_the_list_read_again_does_or_say_unknown(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before its list is read again, an upgraded catalog never answers what it cannot know.

    Every query either answers as it will once the list is read again, or names the
    parameters it cannot answer and gives no count and no rows, which is not a count of
    none. It says so only where the earlier rows would mislead: the same catalog read
    without that check answers those queries differently from the list read again, and
    no others. The list itself is whole throughout.

    Which parameters those are is not restated here. A parameter or an order added to
    the grammar needs a query above, and this then judges it from the rows.
    """

    # All but the cursor a page continues after, and the lookup of one number.
    asked = {key for params in _LIST_QUERIES for key in params}
    assert asked == catalog_query._PULL_PARAMS - {"after", "at"}
    assert {params.get("sort", "updated") for params in _LIST_QUERIES} == catalog_query._SORT_FIELDS

    items = _filterable_items()
    _seed(repository, items)
    make_projection_2_catalog(repository)
    assert pull_catalog.upgrade_catalog(repository)
    earlier = read_catalog(repository.home, repository.slug)
    assert earlier is not None and earlier.rows_projection == 2 and earlier.done["all"]
    stale = _list_answers(repository)
    with monkeypatch.context() as unchecked:
        unchecked.setattr(catalog_query, "unanswered", lambda query, projection: ())
        unchecked.setattr(catalog_query, "_known_facets", lambda facets, projection: facets)
        naive = _list_answers(repository)

    _provider(monkeypatch, items)
    final = asyncio.run(refresh_pull_list(repository, "all"))
    assert final.rows_projection == CATALOG_PROJECTION
    fresh = _list_answers(repository)

    said_unknown: set[str] = set()
    for params, was, unchecked_answer, now in zip(_LIST_QUERIES, stale, naive, fresh, strict=True):
        assert "unknown" not in now and now["matched"] is not None, params
        misleads = _list_answer(unchecked_answer) != _list_answer(now)
        if "unknown" in was:
            assert misleads, f"{params} is answerable from the earlier rows"
            assert set(was["unknown"]) <= set(params), params
            assert _list_answer(was) == ([], None, False), params
            said_unknown.update(was["unknown"])
        else:
            assert not misleads and _list_answer(was) == _list_answer(now), params
        # No pull request is missing, whatever the query: the list's own facts stand.
        for key in ("complete", "total", "repository_total", "filter_totals", "fetched"):
            assert was[key] == now[key], (params, key)
        assert was["complete"] is True, params
        for name in ("authors", "labels", "assignees", "milestones"):
            told, kept = _facet_names(was["facets"][name]), _facet_names(now["facets"][name])
            if _facet_names(unchecked_answer["facets"][name]) == kept:
                assert told == kept, (params, name)
            else:
                assert told is None, (params, name)
    # The rows above do tell the two apart: some queries are unknown, and some facets.
    assert said_unknown and stale[0]["facets"]["assignees"] is None
    assert fresh[0]["facets"]["assignees"]
