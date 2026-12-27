"""A served mirror over HTTP: freshness, background refresh, pin switching, and route safety.

Serve mode runs in-process with only uvicorn and the port search patched, as in
``tests/test_serve_pin.py``; a ``TestClient`` then drives the same application lifespan
uvicorn would, so the refresh jobs run in the serving loop and are cancelled at its
shutdown. Origins are local bare repositories reached over ``file://``; nothing uses the
network. The acquisition floor is patched as every acquiring test patches it, and left
alone in the admitted-Git CI job.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from metabrowser import event_log, server
from metabrowser.cache.atomic import write_record_atomic
from metabrowser.cache.locks import repository_store_lock, store_fetch_lock
from metabrowser.cache.origin import BRANCH_MIRROR_PREFIX
from metabrowser.cache.paths import store_git_directory, store_record
from metabrowser.cache.records import (
    REPOSITORY_STORE_STATE_CONTRACT_ID,
    RecordedOutcome,
    RepositoryStoreState,
    StoreOperation,
)
from metabrowser.cache.served_mirror import StoreMirror
from metabrowser.cache.update import RefreshOutcome, StoreUpdate, update_store
from metabrowser.cli.app import create_cli
from metabrowser.git.tree_source import GitPath, GitRevisionSubject, store_batch_reader_count
from metabrowser.home import ensure_private_directory, ensure_storage_root
from metabrowser.mirror_refresh import (
    FRESHNESS_WINDOW_S,
    PROBED_REF_PREFIX,
    STORE_PROBE_FLOOR_S,
    STORE_PROBE_S,
    LastOutcome,
    MirrorDisplay,
    MirrorRef,
    MirrorSession,
    OriginProbeError,
    RecordedFreshness,
    RefKind,
    RefreshAsk,
    RefreshCoordinator,
    RefreshResult,
    drain_refreshes,
    followed_outcome,
    follows_moves,
    lifespan_refresh,
    mirror_session,
    probes_origin,
    refresh_coordinator,
    serve_mirror,
)
from metabrowser.repository_context import RepositoryContext
from metabrowser.source import (
    SubjectNotOpenError,
    attach_owned_subject,
    close_owned_subject,
    get_source_session,
    replace_owned_subject,
    reset_source_session,
    serve_subject_opener,
)
from tests.loop_gate import held_until
from tests.required_tools import needs_git
from tests.test_cache_acquire import _git
from tests.test_serve_pin import (
    _home,
    _Origin,
    _origin,
    _published,
    _rev,
    _serve,
    posix_only,
)

pytestmark = [
    posix_only,
    needs_git,
]

runner = CliRunner()
_cli: Any = create_cli()

_JSON = {"content-type": "application/json"}
_STALE_AT = "2020-01-01T00:00:00Z"
# Later than any real record, so a faked refresh is the newest outcome the status knows.
_FUTURE = "2099-01-01T00:00:00Z"


def _wire(display: str) -> str:
    return GitPath.from_display(display).to_wire()


@pytest.fixture(autouse=True)
def _no_interrupt_handler(  # pyright: ignore[reportUnusedFunction]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    monkeypatch.delenv("METABROWSER_LOG_LEVEL", raising=False)


def _work(origin: _Origin) -> Path:
    return origin.path.parent / "work"


def _push_commit(origin: _Origin, name: str, body: str, message: str) -> str:
    work = _work(origin)
    (work / name).write_text(body, encoding="utf-8")
    _git(work, "add", name)
    _git(work, "commit", "-qm", message)
    _git(work, "push", "-q", str(origin.path), "topic")
    return _rev(work)


def _backdate_last_fetch(tmp_path: Path, origin: _Origin) -> None:
    """Acquire the origin, then record its last fetch long ago with the production writer."""

    published = _published(tmp_path, origin)
    relative = store_record(published.store_key, "state.yml")
    with repository_store_lock(published.home, published.store_key):
        write_record_atomic(
            published.home,
            relative,
            RepositoryStoreState(
                default_remote_ref=published.default_remote_ref,
                default_revision=published.default_revision,
                last_fetch_at=_STALE_AT,
                last_operation=StoreOperation(kind="acquire", outcome="succeeded", at=_STALE_AT),
            ),
            REPOSITORY_STORE_STATE_CONTRACT_ID,
        )


def _settle(client: TestClient, *, timeout_s: float = 30.0) -> dict[str, Any]:
    """Poll status the way the browser does until no refresh is running."""

    deadline = time.monotonic() + timeout_s
    while True:
        status = client.get("/api/source/status").json()
        if not status["refreshing"]:
            return status
        if time.monotonic() > deadline:
            raise AssertionError("the refresh did not finish")
        time.sleep(0.02)


def _post(client: TestClient, route: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(route, json={} if body is None else body, headers=_JSON)


@pytest.fixture
def origin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Origin:
    _home(tmp_path, monkeypatch)
    return _origin(tmp_path)


@pytest.fixture
def served(origin: _Origin) -> Iterator[TestClient]:
    result = _serve(origin.url)
    assert result.exit_code == 0, result.output
    with TestClient(server.app) as client:
        yield client


# ── Status ───────────────────────────────────────────────────────────


def test_explicit_mirror_source_does_not_replace_the_served_commit(
    origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("METABROWSER_CACHE_RESERVE_MB", "0")
    result = _serve(origin.url)
    assert result.exit_code == 0, result.output
    published = _published(origin.path.parent, origin)
    store = published.home / store_git_directory(published.store_key)
    _git(store, "update-ref", "refs/pull/42/head", origin.first)
    with TestClient(server.app) as client:
        fixed = f"/tree/rev/{origin.first}/"
        named = "/tree/branch/topic/"
        branch = client.get("/api/source/status", params={"_mb_source": named}).json()
        assert (branch["pin"], branch["ref"]) == (origin.second, "refs/remotes/origin/topic")
        snapshot = client.get(
            "/api/source/status", params={"_mb_source": named, "_mb_revision": origin.first}
        ).json()
        assert (snapshot["pin"], snapshot["ref"]) == (origin.first, "refs/remotes/origin/topic")
        exact = client.get("/api/source/status", params={"_mb_source": fixed}).json()
        assert (exact["pin"], exact["ref"]) == (origin.first, None)
        old = client.get("/api/file", params={"tree_view": fixed + "README.md"})
        assert old.status_code == 200, old.text
        assert "Second revision." not in old.json()["content"]
        newest = client.get("/raw", params={"_mb_source": named, "path": _wire("README.md")})
        assert "Second revision." in newest.text
        assert client.get("/api/source/status").json()["pin"] == origin.second


def test_status_reports_freshness_from_memory_and_revalidates(
    served: TestClient, origin: _Origin
) -> None:
    response = served.get("/api/source/status")
    assert response.status_code == 200
    status = response.json()
    assert status["pin"] == origin.second
    assert status["refreshable"] is True
    assert status["latest"] == origin.second
    assert status["refreshing"] is False
    # Just acquired, so fresh: serving did not start a refresh.
    assert status["stale"] is False
    assert status["last_outcome"]["operation"] == "acquire"
    assert status["last_outcome"]["outcome"] == "succeeded"
    assert status["last_fetch_at"] == status["last_outcome"]["at"]
    # A validator the client must revalidate, never a body a cache may reuse.
    assert response.headers["cache-control"] == "no-cache"
    etag = response.headers["etag"]

    unchanged = served.get("/api/source/status", headers={"if-none-match": etag})
    assert unchanged.status_code == 304
    assert unchanged.headers["etag"] == etag
    assert unchanged.content == b""
    other = served.get("/api/source/status", headers={"if-none-match": '"other"'})
    assert other.status_code == 200
    # Any change to the envelope is a new validator: here, a refresh starting.
    assert _post(served, "/api/source/refresh").status_code == 202
    moved = served.get("/api/source/status", headers={"if-none-match": etag})
    assert moved.status_code == 200
    _settle(served)


def test_a_folder_reports_no_freshness_and_refuses_both_routes(tmp_path: Path) -> None:
    """A folder's refresh is refused as unsupported before anything is asked of a queue, so
    the refusal of a full queue of pull requests (429) cannot reach it, and its shell has
    no freshness row to ask (``test_a_folder_shell_has_no_freshness_row``)."""

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        status = client.get("/api/source/status").json()
        refresh = _post(client, "/api/source/refresh")
        pin = _post(client, "/api/source/pin", {"ref": "topic"})
    assert status["subject"] == "attached_filesystem"
    assert status["refreshable"] is False
    assert status["latest"] is None and status["last_outcome"] is None
    assert refresh.status_code == 409
    assert refresh.json() == {
        "error": "This is not available here.",
        "detail": "source does not support refresh",
        "code": "unsupported_for_subject",
        "capability": "refresh",
    }
    assert pin.status_code == 409
    assert pin.json()["capability"] == "pin"


# ── Refresh ──────────────────────────────────────────────────────────


def test_every_ref_a_mirror_pins_under_follows_and_nothing_else_does() -> None:
    """Which pins move when a fetch moves their ref: every ref a mirror serves one under.

    Held to the pin resolver's own rule, so a namespace a mirror learns to pin under is
    one this test asks about (A9 of review A on #745). A pull request's head follows as
    GitHub names it and nothing like it does. A commit asked for by its ID is another
    matter: the session never moves it, whatever ref names it (``MirrorSession._by_id``).
    """

    from metabrowser.cache.resolve import MIRROR_REFS, is_pinnable_ref

    refs = (
        "refs/remotes/origin/trunk",
        "refs/remotes/origin/release/v1",
        "refs/tags/v1",
        "refs/pull/7/head",
        "refs/pull/7/merge",
        "refs/pull/0/head",
        "refs/pull/7/head/x",
        "refs/heads/m",
        "refs/notes/commits",
        "refs/stash",
    )
    for ref in refs:
        assert follows_moves(ref) == is_pinnable_ref(ref, MIRROR_REFS), ref
    assert [ref for ref in refs if follows_moves(ref)] == list(refs[:4])
    assert not follows_moves(None)


def test_a_refresh_that_moves_the_served_branch_is_followed(
    served: TestClient, origin: _Origin
) -> None:
    """A mirror is browsed as github.com is: a branch is served at its newest commit.

    The refresh moves the branch in the mirror, and the server serves the new tip itself
    under a new generation, with no switch asked for. A commit opened by its ID stays.
    """

    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    before = served.get("/api/source/status").json()

    started = _post(served, "/api/source/refresh")
    assert started.status_code == 202
    assert started.json()["refresh"] == "started"
    assert started.json()["status"]["refreshing"] is True

    status = _settle(served)
    assert status["last_outcome"]["operation"] == "refresh"
    assert status["last_outcome"]["outcome"] == "succeeded"
    assert status["last_fetch_at"] >= before["last_fetch_at"]
    # The server followed the branch: its new tip is served, under the same ref.
    assert (before["follows"], status["follows"]) == (True, True)
    assert status["pin"] == newer
    assert status["latest"] == newer
    assert status["ref"] == "refs/remotes/origin/topic"
    assert status["generation"] == before["generation"] + 1

    # A page still drawn for the commit before asks for its ref, which changes nothing.
    followed = _post(served, "/api/source/pin", {"ref": status["ref"], "view": "/view/"})
    assert followed.status_code == 200
    payload = followed.json()
    assert (payload["changed"], payload["view_href"]) == (False, "/view/")
    assert payload["status"]["generation"] == status["generation"]
    new_file = served.get("/api/file", params={"path": _wire("NEW.md")})
    assert new_file.status_code == 200
    assert new_file.json()["content"] == "# New\n"

    # The page it replaced stays readable: its commit is still in the mirror.
    assert served.get(f"/api/git/commit/{origin.second}").status_code == 200
    back = _post(served, "/api/source/pin", {"oid": origin.second})
    assert back.json()["status"]["pin"] == origin.second
    assert back.json()["status"]["ref"] is None
    assert back.json()["status"]["latest"] is None
    assert back.json()["status"]["follows"] is False
    again = _post(served, "/api/source/pin", {"oid": origin.second})
    assert again.json()["changed"] is False
    assert again.json()["status"]["generation"] == back.json()["status"]["generation"]
    # A file that differs between pins answers from the pin served now, not a cache.
    first = _post(served, "/api/source/pin", {"oid": origin.first})
    assert first.json()["status"]["pin"] == origin.first
    readme = served.get("/api/file", params={"path": _wire("README.md")}).json()
    assert "Second revision." not in readme["content"]
    assert served.get("/api/file", params={"path": _wire("data.json")}).status_code == 404
    # The Commits tab shows the commit Files shows, and that commit's history.
    assert served.get("/api/git/repo").json()["head"]["revision"] == origin.first
    history = served.get("/api/git/log", params={"limit": "10"}).json()
    assert [commit["id"] for commit in history["commits"]] == [origin.first]


def test_concurrent_refresh_requests_join_one_fetch(
    served: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    release = threading.Event()

    async def held_update(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        calls.append(store_key)
        await held_until(release, 30)
        return StoreUpdate(RefreshOutcome.succeeded, _FUTURE)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", held_update)
    answers = [_post(served, "/api/source/refresh").json()["refresh"] for _ in range(3)]
    assert answers == ["started", "joined", "joined"]
    assert served.get("/api/source/status").json()["refreshing"] is True
    release.set()
    status = _settle(served)
    assert len(calls) == 1
    assert status["last_outcome"] == {"operation": "refresh", "outcome": "succeeded", "at": _FUTURE}
    assert _post(served, "/api/source/refresh").json()["refresh"] == "started"
    _settle(served)
    assert len(calls) == 2


def test_a_failed_refresh_is_a_typed_outcome_and_the_pin_is_still_served(
    served: TestClient, origin: _Origin
) -> None:
    before = served.get("/api/source/status").json()
    shutil.rmtree(origin.path)

    assert _post(served, "/api/source/refresh").status_code == 202
    status = _settle(served)

    assert status["last_outcome"]["outcome"] == "origin_unavailable"
    assert status["last_fetch_at"] == before["last_fetch_at"]
    assert status["pin"] == origin.second
    assert served.get("/view/").status_code == 200
    readme = served.get("/api/file", params={"path": _wire("README.md")})
    assert readme.status_code == 200
    assert "Second revision." in readme.json()["content"]


@pytest.mark.parametrize(
    ("outcome", "logged"),
    [
        (RefreshOutcome.succeeded, "ok"),
        (RefreshOutcome.default_branch_unknown, "ok"),
        (RefreshOutcome.origin_unavailable, "failed"),
    ],
)
def test_a_source_refresh_logs_its_own_result_and_work_time(
    served: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outcome: RefreshOutcome,
    logged: str,
) -> None:
    now = 100.0

    async def update(_home: Path, _store_key: str, *, remote_url: str) -> StoreUpdate:
        nonlocal now
        now += 0.125
        return StoreUpdate(outcome, _FUTURE)

    monkeypatch.setattr("metabrowser.mirror_refresh._monotonic", lambda: now)
    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", update)
    state = tmp_path / "refresh-log"
    ensure_storage_root(state)
    ensure_private_directory(state, event_log.EVENTS_DIRECTORY)
    sink = event_log.EventLog(state / event_log.EVENTS_DIRECTORY, state)
    with contextlib.closing(sink), event_log.installed(sink):
        assert _post(served, "/api/source/refresh").status_code == 202
        assert _settle(served)["last_outcome"]["outcome"] == outcome

    assert sink.path is not None
    records = [json.loads(line) for line in sink.path.read_text(encoding="utf-8").splitlines()]
    (job,) = (
        record
        for record in records
        if record["event"] == "end" and record["name"] == "mirror_refresh.StoreSession._refresh_job"
    )
    assert job["outcome"] == logged
    assert job["attrs"]["refresh_outcome"] == outcome
    assert job["attrs"]["refresh_finished_at"] == _FUTURE
    assert job["attrs"]["refresh_duration_ms"] == 125
    assert job["attrs"].get("failure") == (outcome if logged == "failed" else None)


def test_the_shutdown_cancels_a_running_refresh(
    origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended: list[str] = []
    fetching = threading.Event()

    async def endless_update(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        fetching.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            ended.append("cancelled")
            raise
        return StoreUpdate(RefreshOutcome.succeeded, _FUTURE)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", endless_update)
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        assert _post(client, "/api/source/refresh").json()["refresh"] == "started"
        assert client.get("/api/source/status").json()["refreshing"] is True
        # The job reads the store record before it fetches; shut down only once the
        # fetch itself is running, so the cancellation lands inside it.
        assert fetching.wait(10)
    assert ended == ["cancelled"]


def test_a_stale_mirror_is_refreshed_once_when_the_server_starts(
    tmp_path: Path, origin: _Origin
) -> None:
    _backdate_last_fetch(tmp_path, origin)
    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        status = _settle(client)
    assert status["last_outcome"]["operation"] == "refresh"
    assert status["last_outcome"]["outcome"] == "succeeded"
    assert status["stale"] is False
    # The server opened the pin it announced, and then followed the branch the refresh
    # moved.
    assert status["pin"] == newer
    assert status["latest"] == newer


def test_a_fresh_mirror_is_not_refreshed_when_the_server_starts(
    served: TestClient,
) -> None:
    status = served.get("/api/source/status").json()
    assert status["refreshing"] is False
    assert status["last_outcome"]["operation"] == "acquire"


def test_one_shot_api_fails_when_the_refresh_outlasts_its_wait(
    tmp_path: Path, origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended: list[str] = []

    async def slow_update(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        try:
            # Far longer than the wait under test; it only ends a refresh nothing stopped.
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            ended.append("cancelled")
            raise
        ended.append("finished")
        return StoreUpdate(RefreshOutcome.succeeded, _FUTURE)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", slow_update)
    monkeypatch.setattr("metabrowser.cli.api_cli._REFRESH_DRAIN_S", 0.2)
    body = tmp_path / "refresh.json"
    body.write_text("{}\n", encoding="utf-8")
    result = runner.invoke(
        _cli, ["api", "/api/source/refresh", "-C", origin.url, "--data", str(body)]
    )
    # Leaving stopped the refresh instead of waiting for it.
    assert ended == ["cancelled"]
    assert result.exit_code != 0
    assert '"refreshing": true' in result.stdout
    assert str(result.exception) == "the refresh did not finish within 0.2s and was stopped"


# ── Pin switching ────────────────────────────────────────────────────


def test_pin_selections_resolve_in_the_mirror_and_refusals_are_typed(
    served: TestClient, origin: _Origin
) -> None:
    by_prefix = _post(served, "/api/source/pin", {"oid": origin.first[:8]})
    assert by_prefix.status_code == 200
    assert by_prefix.json()["status"]["pin"] == origin.first

    # A server fetches once for a selection its mirror lacks, then answers not found.
    for missing in ({"ref": "nope"}, {"oid": "0" * 40}):
        pending = served.post("/api/source/pin", json=missing, headers=_JSON)
        assert pending.status_code == 202, missing
        assert pending.json()["code"] == "selection_pending"
        assert pending.json()["refresh"] in {"started", "joined"}
        _settle(served)
        gone = served.post("/api/source/pin", json=missing, headers=_JSON)
        assert gone.status_code == 404, missing
        assert gone.json()["code"] == "selection_not_found"

    cases: list[tuple[Any, int, str]] = [
        ({"ref": ":/first"}, 400, "invalid_selection"),
        ({"ref": "topic@{1}"}, 400, "invalid_selection"),
        # A trailing newline is not part of a commit ID, whatever ``$`` would accept.
        ({"oid": origin.first[:7] + "\n"}, 400, "invalid_selection"),
        ({"ref": origin.first[:7] + "\n"}, 400, "invalid_selection"),
        ({"ref": "refs/heads/topic"}, 400, "invalid_selection"),
        ({"ref": "topic", "oid": origin.first}, 400, "invalid_selection"),
        ({}, 400, "invalid_selection"),
        ({"ref": 7}, 400, "invalid_selection"),
        ({"ref": "topic", "extra": 1}, 400, "invalid_selection"),
        (["topic"], 400, "invalid_selection"),
    ]
    for body, status_code, code in cases:
        response = served.post("/api/source/pin", json=body, headers=_JSON)
        assert response.status_code == status_code, body
        assert response.json()["code"] == code, body
    not_json = served.post("/api/source/pin", content=b"{", headers=_JSON)
    assert not_json.status_code == 400
    oversized = served.post(
        "/api/source/pin", content=b'{"ref": "' + b"x" * 5000 + b'"}', headers=_JSON
    )
    assert oversized.status_code == 413
    # None of those changed what is served.
    assert served.get("/api/source/status").json()["pin"] == origin.first


def test_a_commit_id_at_the_tip_of_the_ref_last_served_keeps_the_ref(
    served: TestClient, origin: _Origin
) -> None:
    """A switch by commit ID to another commit and back stays on the ref it left.

    View file on a diff switches by commit ID. Without this the way back to the branch
    tip left the server on no ref: the selector read "Commit: …" and freshness no longer
    said when the branch moved on. The commit is still one opened by its ID, so it stays
    put when the branch moves, and status reports the branch's new tip as ``latest``,
    which the row offers; asking for the branch by name follows it again (mb-cww9).
    """

    topic = "refs/remotes/origin/topic"

    def pin(body: dict[str, Any]) -> Any:
        return _post(served, "/api/source/pin", body)

    # The tip of the ref served is what is served already, and the page still follows it.
    same = pin({"oid": origin.second}).json()
    assert (same["changed"], same["status"]["ref"], same["status"]["follows"]) == (
        False,
        topic,
        True,
    )
    away = pin({"oid": origin.first}).json()
    assert (away["changed"], away["status"]["pin"], away["status"]["ref"]) == (
        True,
        origin.first,
        None,
    )
    back = pin({"oid": origin.second[:12]}).json()["status"]
    assert (back["pin"], back["ref"], back["ref_name"]) == (origin.second, topic, "topic")
    # Freshness reads the ref again, and the commit asked for by its ID does not follow it.
    assert (back["latest"], back["ref_on_origin"], back["follows"]) == (origin.second, True, False)
    # The same commit asked for by the branch's name is the same pin, which follows now.
    named = pin({"ref": "topic"}).json()
    assert (named["changed"], named["status"]["follows"]) == (False, True)

    # Back by ID again: when the branch moves in the mirror, the pin stays, and status
    # reports the branch's new tip.
    assert pin({"oid": origin.first}).json()["status"]["ref"] is None
    assert pin({"oid": origin.second}).json()["status"]["follows"] is False
    newer = _push_commit(origin, "later.txt", "later\n", "third")
    assert _post(served, "/api/source/refresh").status_code == 202
    stayed = _settle(served)
    assert (stayed["pin"], stayed["ref"], stayed["follows"]) == (origin.second, topic, False)
    assert stayed["latest"] == newer
    taken = pin({"ref": "topic"}).json()["status"]
    assert (taken["pin"], taken["ref"], taken["follows"]) == (newer, topic, True)
    # After the branch moved, its old tip is only a commit.
    old_tip = pin({"oid": origin.second}).json()["status"]
    assert (old_tip["pin"], old_tip["ref"], old_tip["follows"]) == (origin.second, None, False)
    tip = pin({"oid": newer}).json()["status"]
    assert (tip["pin"], tip["ref"], tip["follows"]) == (newer, topic, False)


def test_a_branch_pushed_after_serving_began_is_fetched_once_and_served(
    served: TestClient, origin: _Origin
) -> None:
    work = _work(origin)
    _git(work, "checkout", "-q", "-b", "later")
    (work / "later.txt").write_text("later\n", encoding="utf-8")
    _git(work, "add", "later.txt")
    _git(work, "commit", "-qm", "later")
    _git(work, "push", "-q", str(origin.path), "later")
    later = _rev(work)

    pending = _post(served, "/api/source/pin", {"ref": "later"})
    assert pending.status_code == 202
    assert pending.json()["code"] == "selection_pending"
    _settle(served)
    switched = _post(served, "/api/source/pin", {"ref": "later"})
    assert switched.status_code == 200, switched.json()
    status = switched.json()["status"]
    assert (status["pin"], status["ref_name"]) == (later, "later")


def test_a_switched_pin_is_the_one_closed_at_shutdown(origin: _Origin) -> None:
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        first = get_source_session().subject
        assert _post(client, "/api/source/pin", {"oid": origin.first}).json()["changed"]
        second = get_source_session().subject
        assert second is not first
        assert isinstance(second, GitRevisionSubject)
        assert client.get("/api/file", params={"path": _wire("README.md")}).status_code == 200
        # One store, one reader pool: the replaced pin's share is gone, the new one reads.
        assert store_batch_reader_count(second.command_target) >= 1
    assert store_batch_reader_count(second.command_target) == 0


def test_a_refresh_that_moves_a_ref_makes_an_open_all_branch_cursor_stale(
    served: TestClient, origin: _Origin
) -> None:
    """History over all branches is fingerprinted by the refs; the next page is typed stale."""

    first_page = served.get("/api/git/log", params={"limit": "1", "scope": "all"}).json()
    cursor = first_page["cursor"]
    assert cursor
    _git(_work(origin), "branch", "side", origin.first)
    _git(_work(origin), "push", "-q", str(origin.path), "side")
    assert _post(served, "/api/source/refresh").status_code == 202
    _settle(served)

    stale = served.get("/api/git/log", params={"limit": "1", "scope": "all", "cursor": cursor})
    assert stale.status_code == 409
    assert stale.json()["code"] == "history_stale"
    # The default walk is the served commit's, which a new branch does not move.
    default = served.get("/api/git/log", params={"limit": "1"}).json()
    assert (
        served.get("/api/git/log", params={"limit": "1", "cursor": default["cursor"]}).status_code
        == 200
    )


# ── Route safety ─────────────────────────────────────────────────────


@pytest.mark.parametrize("route", ["/api/source/refresh", "/api/source/pin"])
def test_a_get_cannot_start_work_or_switch_the_pin(served: TestClient, route: str) -> None:
    before = served.get("/api/source/status").json()
    assert served.get(route).status_code == 405
    after = served.get("/api/source/status").json()
    assert after["refreshing"] is False
    assert after["generation"] == before["generation"]


@pytest.mark.parametrize("route", ["/api/source/refresh", "/api/source/pin"])
@pytest.mark.parametrize(
    ("headers", "status_code"),
    [
        ({"origin": "https://attacker.example", "sec-fetch-site": "cross-site"}, 403),
        ({"origin": "null"}, 403),
        ({"sec-fetch-site": "same-site", "origin": "http://sub.localhost"}, 403),
        ({"content-type": "text/plain"}, 415),
        ({"content-type": "application/x-www-form-urlencoded"}, 415),
    ],
)
def test_a_cross_origin_or_form_post_is_refused(
    served: TestClient, route: str, headers: dict[str, str], status_code: int
) -> None:
    before = served.get("/api/source/status").json()
    request_headers = {"content-type": "application/json", **headers}
    response = served.post(route, content=b'{"ref": "topic"}', headers=request_headers)
    assert response.status_code == status_code
    after = served.get("/api/source/status").json()
    assert after["refreshing"] is False
    assert after["generation"] == before["generation"]


def test_a_same_origin_page_may_post(served: TestClient) -> None:
    response = served.post(
        "/api/source/refresh",
        content=b"{}",
        headers={"content-type": "application/json", "sec-fetch-site": "same-origin"},
    )
    assert response.status_code == 202
    _settle(served)


def test_a_commit_fetch_inside_the_window_starts_nothing_until_a_retry(
    served: TestClient,
) -> None:
    """The route enforces the floor itself: a page's own request for a missing commit's
    fetch is answered ``fresh`` on a mirror fetched inside the window, whatever the page
    decided, and only a retry fetches."""

    fresh = _post(served, "/api/source/refresh", {"for": "commit"})
    assert fresh.status_code == 200
    assert fresh.json()["refresh"] == "fresh"
    assert fresh.json()["status"]["refreshing"] is False
    assert served.get("/api/source/status").json()["last_outcome"]["operation"] == "acquire"

    retried = _post(served, "/api/source/refresh", {"for": "commit", "retry": True})
    assert retried.status_code == 202
    assert retried.json()["refresh"] == "started"
    assert _settle(served)["last_outcome"] == {
        "operation": "refresh",
        "outcome": "succeeded",
        "at": served.get("/api/source/status").json()["last_fetch_at"],
    }


@pytest.mark.parametrize(
    "body",
    [
        {"for": "branch"},
        {"retry": True},
        {"for": "commit", "retry": "yes"},
        {"for": "commit", "oid": "0" * 40},
    ],
)
def test_a_malformed_refresh_request_is_refused_and_starts_nothing(
    served: TestClient, body: dict[str, Any]
) -> None:
    refused = _post(served, "/api/source/refresh", body)
    assert refused.status_code == 400
    assert refused.json()["code"] == "invalid_request"
    assert served.get("/api/source/status").json()["refreshing"] is False


# ── A visible page's own asks ────────────────────────────────────────


class _Clock:
    """The monotonic clock the probe intervals are kept on, moved by the test."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    moved = _Clock()
    monkeypatch.setattr("metabrowser.mirror_refresh._monotonic", moved)
    return moved


@pytest.fixture
def probes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every ref the server asked the origin about, in order."""

    asked: list[str] = []
    real = StoreMirror.origin_tip

    async def counted(self: StoreMirror, ref: str) -> str | None:
        asked.append(ref)
        return await real(self, ref)

    monkeypatch.setattr(StoreMirror, "origin_tip", counted)
    return asked


def _page_ask(client: TestClient) -> Any:
    return _post(client, "/api/source/refresh", {"for": "page"})


def test_a_page_ask_probes_the_served_branch_and_fetches_at_once_when_it_moved(
    served: TestClient, origin: _Origin, clock: _Clock, probes: list[str]
) -> None:
    """A push to the branch a visible page is on is served seconds later, not a
    freshness window and a poll later: the page's ask has the server run one
    ``ls-remote`` of that branch, and the fetch starts when it moved."""

    status = served.get("/api/source/status").json()
    assert status["probe_every_s"] == STORE_PROBE_S

    unchanged = _page_ask(served)
    assert unchanged.status_code == 200
    assert unchanged.json()["refresh"] == "probed"
    assert probes == ["refs/remotes/origin/topic"]
    # Nothing was fetched: the mirror is inside its window and the branch had not moved.
    assert unchanged.json()["status"]["refreshing"] is False
    assert unchanged.json()["status"]["last_outcome"]["operation"] == "acquire"

    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    # An ask inside the floor asks the origin nothing, however many pages send one.
    clock.now += STORE_PROBE_FLOOR_S - 0.5
    early = _page_ask(served)
    assert (early.status_code, early.json()["refresh"]) == (200, "not_due")
    assert len(probes) == 1

    clock.now += 1.0
    moved = _page_ask(served)
    assert moved.status_code == 202
    assert moved.json()["refresh"] == "started"
    # The fetch the page asked for because its branch moved is one the row shows.
    assert moved.json()["status"]["refresh_quiet"] is False
    assert len(probes) == 2
    after = _settle(served)
    assert after["last_outcome"] == {
        "operation": "refresh",
        "outcome": "succeeded",
        "at": after["last_fetch_at"],
    }
    assert (after["pin"], after["latest"]) == (newer, newer)

    # The mirror has the branch where the origin does again, so the next probe fetches nothing.
    clock.now += STORE_PROBE_S
    again = _page_ask(served)
    assert (again.status_code, again.json()["refresh"]) == (200, "probed")
    assert served.get("/api/source/status").json()["last_fetch_at"] == after["last_fetch_at"]


def test_a_pin_that_is_not_a_branch_of_the_origin_is_never_probed(
    served: TestClient, origin: _Origin, clock: _Clock, probes: list[str]
) -> None:
    _git(_work(origin), "tag", "v9", origin.second)
    _git(_work(origin), "push", "-q", str(origin.path), "v9")
    assert _post(served, "/api/source/refresh").status_code == 202
    _settle(served)
    for selection in ({"oid": origin.first}, {"ref": "v9"}):
        pinned = _post(served, "/api/source/pin", selection)
        assert pinned.status_code == 200, selection
        assert pinned.json()["status"]["probe_every_s"] is None
        clock.now += STORE_PROBE_S
        answer = _page_ask(served)
        assert (answer.status_code, answer.json()["refresh"]) == (200, "not_due"), selection
    assert probes == []


def test_a_probe_that_fails_is_tried_again_only_after_a_window(
    served: TestClient, origin: _Origin, clock: _Clock, probes: list[str]
) -> None:
    """An origin that is gone, or a machine that is offline, is asked once a freshness
    window, not every few seconds, and a failed probe is no failed refresh."""

    shutil.rmtree(origin.path)
    failed = _page_ask(served)
    assert (failed.status_code, failed.json()["refresh"]) == (200, "not_due")
    assert failed.json()["status"]["last_outcome"]["operation"] == "acquire"
    for _ in range(3):
        clock.now += STORE_PROBE_S
        assert _page_ask(served).json()["refresh"] == "not_due"
    assert len(probes) == 1
    clock.now += FRESHNESS_WINDOW_S
    assert _page_ask(served).json()["refresh"] == "not_due"
    assert len(probes) == 2


def test_a_page_ask_fetches_a_stale_mirror_and_not_again_inside_a_window_of_a_failure(
    served: TestClient, origin: _Origin, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While a page is visible the whole mirror is fetched once it is older than the
    freshness window, and a fetch that failed is tried again only a window later."""

    assert _page_ask(served).json()["refresh"] == "probed"
    later = datetime.now(UTC) + timedelta(seconds=FRESHNESS_WINDOW_S + 5)
    monkeypatch.setattr("metabrowser.mirror_refresh._now_utc", lambda: later)

    release = threading.Event()
    real = update_store

    async def held_update(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        await held_until(release, 30)
        return await real(home, store_key, remote_url=remote_url)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", held_update)
    stale = _page_ask(served)
    assert (stale.status_code, stale.json()["refresh"]) == (202, "started")
    # Nobody pressed for this fetch, so status calls it quiet and the row says nothing
    # (review A2 of #721), until a reader's own Refresh joins it.
    running = stale.json()["status"]
    assert (running["refreshing"], running["refresh_quiet"]) == (True, True)
    pressed = _post(served, "/api/source/refresh").json()
    assert (pressed["refresh"], pressed["status"]["refresh_quiet"]) == ("joined", False)
    release.set()
    after = _settle(served)
    assert (after["last_outcome"]["outcome"], after["refresh_quiet"]) == ("succeeded", False)

    shutil.rmtree(origin.path)
    monkeypatch.setattr(
        "metabrowser.mirror_refresh._now_utc",
        lambda: later + timedelta(seconds=2 * FRESHNESS_WINDOW_S),
    )
    assert _page_ask(served).json()["refresh"] == "started"
    failed = _settle(served)
    assert (failed["stale"], failed["last_outcome"]["outcome"]) == (True, "origin_unavailable")
    # Stale still, but the failure holds the page's asks; a reader's own click does not wait.
    clock.now += STORE_PROBE_S
    held = _page_ask(served)
    assert (held.status_code, held.json()["refresh"]) == (200, "not_due")
    clock.now += FRESHNESS_WINDOW_S
    assert _page_ask(served).json()["refresh"] == "started"
    _settle(served)
    assert _post(served, "/api/source/refresh").json()["refresh"] == "started"
    _settle(served)


def test_a_fetch_that_does_not_bring_the_probed_tip_is_not_started_again_by_each_probe(
    served: TestClient, origin: _Origin, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetches: list[str] = []

    async def brings_nothing(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        fetches.append(store_key)
        return StoreUpdate(RefreshOutcome.succeeded, _FUTURE)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", brings_nothing)
    _push_commit(origin, "NEW.md", "# New\n", "third")
    assert _page_ask(served).json()["refresh"] == "started"
    _settle(served)
    for _ in range(3):
        clock.now += STORE_PROBE_S
        assert _page_ask(served).json()["refresh"] == "not_due"
    assert len(fetches) == 1
    clock.now += FRESHNESS_WINDOW_S
    assert _page_ask(served).json()["refresh"] == "started"
    _settle(served)
    assert len(fetches) == 2


def test_page_asks_while_a_probe_runs_start_no_second_one(
    served: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One probe in flight per mirror, however many tabs ask, and a slow origin holds no
    request longer than the probe's wait."""

    asked: list[str] = []
    release = threading.Event()

    async def slow_tip(self: StoreMirror, ref: str) -> str | None:
        asked.append(ref)
        await held_until(release, 30)
        return None

    monkeypatch.setattr(StoreMirror, "origin_tip", slow_tip)
    monkeypatch.setattr("metabrowser.mirror_refresh.STORE_PROBE_WAIT_S", 0.05)
    answers = [_page_ask(served).json()["refresh"] for _ in range(3)]
    assert answers == ["not_due", "not_due", "not_due"]
    assert len(asked) == 1
    release.set()


def test_a_probe_that_outlives_its_request_still_starts_the_fetch(
    served: TestClient, origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The request stops waiting after the probe's wait, and the probe ends on its own:
    when it finds the push, the fetch starts with no request asking (review A5 of #721)."""

    release = threading.Event()
    real = StoreMirror.origin_tip

    async def slow_tip(self: StoreMirror, ref: str) -> str | None:
        await held_until(release, 30)
        return await real(self, ref)

    monkeypatch.setattr(StoreMirror, "origin_tip", slow_tip)
    monkeypatch.setattr("metabrowser.mirror_refresh.STORE_PROBE_WAIT_S", 0.05)
    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    answer = _page_ask(served)
    assert (answer.status_code, answer.json()["refresh"]) == (200, "not_due")
    assert answer.json()["status"]["pin"] == origin.second
    release.set()
    deadline = time.monotonic() + 30
    # A GET starts no work, so only the probe can have started the fetch.
    while served.get("/api/source/status").json()["pin"] != newer:
        assert time.monotonic() < deadline, "the probe never started the fetch"
        time.sleep(0.05)
    assert _settle(served)["last_outcome"]["outcome"] == "succeeded"


def test_the_hold_after_a_failed_probe_runs_from_when_it_failed(
    served: TestClient, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review A6 of #721: a probe that ran to its deadline had used up half its hold by
    the time it failed, so an origin that does not answer was being asked half the time."""

    asked: list[float] = []

    async def unanswered(self: StoreMirror, ref: str) -> str | None:
        asked.append(clock.now)
        clock.now += 30.0
        raise OriginProbeError("the origin did not answer the probe")

    monkeypatch.setattr(StoreMirror, "origin_tip", unanswered)
    assert _page_ask(served).json()["refresh"] == "not_due"
    # 50 s after it failed, 80 s after it began: still held.
    clock.now += FRESHNESS_WINDOW_S - 10
    assert _page_ask(served).json()["refresh"] == "not_due"
    assert len(asked) == 1
    clock.now += 11
    assert _page_ask(served).json()["refresh"] == "not_due"
    assert len(asked) == 2


def _write_store_state(
    home: Path,
    store_key: str,
    *,
    default_revision: str,
    last_fetch_at: str,
    outcome: RecordedOutcome,
    at: str,
) -> None:
    relative = store_record(store_key, "state.yml")
    with repository_store_lock(home, store_key):
        write_record_atomic(
            home,
            relative,
            RepositoryStoreState(
                default_remote_ref="refs/remotes/origin/topic",
                default_revision=default_revision,
                last_fetch_at=last_fetch_at,
                last_operation=StoreOperation(kind="refresh", outcome=outcome, at=at),
            ),
            REPOSITORY_STORE_STATE_CONTRACT_ID,
        )


def test_a_fetch_that_did_not_run_holds_no_probe_of_the_tip_it_was_started_for(
    served: TestClient, origin: _Origin, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review A7 of #721: the fetch a probe started found another process fetching, so it
    brought nothing, and every probe for a window then answered that the tip was tried.
    The push showed a window late, which is the delay the probe is there to remove."""

    real = update_store
    answers = [StoreUpdate(RefreshOutcome.refreshing_elsewhere, _FUTURE)]

    async def busy_once(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        if answers:
            # Model another process finishing a successful pre-push refresh of the store:
            # the followed outcome is succeeded, so only the unheld probe-tip guard is tested.
            await asyncio.to_thread(
                _write_store_state,
                home,
                store_key,
                default_revision=origin.second,
                last_fetch_at=_FUTURE,
                outcome="succeeded",
                at=_FUTURE,
            )
            return answers.pop()
        return await real(home, store_key, remote_url=remote_url)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", busy_once)
    monkeypatch.setattr("metabrowser.mirror_refresh.ELSEWHERE_POLL_S", 0.01)
    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    assert _page_ask(served).json()["refresh"] == "started"
    assert _settle(served)["pin"] == origin.second
    clock.now += STORE_PROBE_S
    again = _page_ask(served)
    assert (again.status_code, again.json()["refresh"]) == (202, "started")
    assert _settle(served)["pin"] == newer


def test_following_a_failed_refresh_elsewhere_holds_automatic_retries(
    served: TestClient, origin: _Origin, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When Process B follows Process A's failed offline refresh, it enters the failure hold
    instead of launching another doomed refresh on every 5 s page ask."""

    later = datetime.now(UTC) + timedelta(seconds=FRESHNESS_WINDOW_S + 5)
    monkeypatch.setattr("metabrowser.mirror_refresh._now_utc", lambda: later)
    monkeypatch.setattr("metabrowser.mirror_refresh.ELSEWHERE_POLL_S", 0.01)
    calls = 0

    async def elsewhere_then_fail(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        nonlocal calls
        calls += 1
        if calls == 1:
            # Process A held the lock and finished with an offline failure recorded on disk.
            await asyncio.to_thread(
                _write_store_state,
                home,
                store_key,
                default_revision=origin.second,
                last_fetch_at=_STALE_AT,
                outcome="origin_unavailable",
                at=_FUTURE,
            )
            return StoreUpdate(RefreshOutcome.refreshing_elsewhere, _FUTURE)
        return StoreUpdate(RefreshOutcome.origin_unavailable, _FUTURE)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", elsewhere_then_fail)
    first = _page_ask(served)
    assert (first.status_code, first.json()["refresh"]) == (202, "started")
    after = _settle(served)
    assert after["last_outcome"]["outcome"] == "origin_unavailable"
    assert calls == 1

    # Visible page asks every 5 s stay held for the freshness window.
    for _ in range(3):
        clock.now += STORE_PROBE_S
        held = _page_ask(served)
        assert (held.status_code, held.json()["refresh"]) == (200, "not_due")
    assert calls == 1

    # Once the hold expires, the next ask retries.
    clock.now += FRESHNESS_WINDOW_S
    retried = _page_ask(served)
    assert (retried.status_code, retried.json()["refresh"]) == (202, "started")
    _settle(served)
    assert calls == 2


def test_a_probe_that_joins_a_fetch_says_so_and_holds_nothing(
    served: TestClient, origin: _Origin, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reviews A10 and A7 of #721: a fetch that began while the origin was asked may have
    read it before the push. The ask answers ``joined``, not ``started``, and the next
    probe fetches for the tip, which that fetch did not bring."""

    release = threading.Event()
    real_tip = StoreMirror.origin_tip
    real_update = update_store
    held = [True]

    async def held_first(home: Path, store_key: str, *, remote_url: str) -> StoreUpdate:
        if held:
            held.pop()
            await held_until(release, 30)
            return StoreUpdate(RefreshOutcome.succeeded, _FUTURE)
        return await real_update(home, store_key, remote_url=remote_url)

    async def refreshed_meanwhile(self: StoreMirror, ref: str) -> str | None:
        session = mirror_session(server.app)
        if held and session is not None:
            # A reader pressed Refresh while the origin was being asked.
            assert session.request_refresh() == "started"
        return await real_tip(self, ref)

    monkeypatch.setattr("metabrowser.cache.served_mirror.update_store", held_first)
    monkeypatch.setattr(StoreMirror, "origin_tip", refreshed_meanwhile)
    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    joined = _page_ask(served)
    assert (joined.status_code, joined.json()["refresh"]) == (202, "joined")
    # The reader's own fetch, so the row says so.
    assert joined.json()["status"]["refresh_quiet"] is False
    release.set()
    assert _settle(served)["pin"] == origin.second
    clock.now += STORE_PROBE_S
    assert _page_ask(served).json()["refresh"] == "started"
    assert _settle(served)["pin"] == newer


def test_the_probed_refs_are_the_refs_the_cache_fetches_branches_under() -> None:
    """Review A8 of #721: what the status advertises as probed, and what the mirror
    accepts and strips, is one constant, held here to the cache's own."""

    assert PROBED_REF_PREFIX == BRANCH_MIRROR_PREFIX
    assert probes_origin(f"{BRANCH_MIRROR_PREFIX}topic")
    assert not probes_origin("refs/tags/v1") and not probes_origin("refs/pull/7/head")


def test_the_shutdown_stops_a_running_probe_before_it_closes_the_jobs(
    origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lifespan stops the probe itself, which kills its Git, while the server is
    still whole. Closing the client's loop cancels whatever is left on it too, so the
    probe says whether the refresh jobs were already closed when it was stopped: with no
    ``stop_probe`` they are (review A5 of #721)."""

    stopped: list[bool] = []

    async def endless_tip(self: StoreMirror, ref: str) -> str | None:
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            jobs = refresh_coordinator(server.app)
            assert jobs is not None
            stopped.append(jobs._closed)
            raise
        return None

    monkeypatch.setattr(StoreMirror, "origin_tip", endless_tip)
    monkeypatch.setattr("metabrowser.mirror_refresh.STORE_PROBE_WAIT_S", 0.05)
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        assert _page_ask(client).json()["refresh"] == "not_due"
    assert stopped == [False]


# ── The idle refresh ─────────────────────────────────────────────────


def test_a_server_no_page_is_looking_at_fetches_its_mirror_by_itself(
    origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server left running behind a hidden tab keeps its mirror from growing old: its
    own timer fetches, and the served branch follows, with no request asking."""

    monkeypatch.setattr("metabrowser.mirror_refresh.STORE_IDLE_REFRESH_S", 0.5)
    monkeypatch.setattr("metabrowser.mirror_refresh.IDLE_CHECK_FLOOR_S", 0.05)
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        newer = _push_commit(origin, "NEW.md", "# New\n", "third")
        deadline = time.monotonic() + 30
        # A GET starts no work, so only the server's own timer can have fetched.
        while (status := client.get("/api/source/status").json())["pin"] != newer:
            assert time.monotonic() < deadline, "the idle refresh never fetched"
            time.sleep(0.05)
    assert status["latest"] == newer
    assert status["last_outcome"]["operation"] == "refresh"


def test_only_a_server_runs_the_idle_timer(
    tmp_path: Path, origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command reads the mirror as it is and fetches only what it asks for, however
    old the mirror is. What is counted is the timer itself: a command ends before a timer
    started beside it would fetch, so counting fetches proves nothing (review A5 of #721)."""

    _backdate_last_fetch(tmp_path, origin)
    timers: list[str] = []

    async def recorded(self: MirrorSession) -> None:
        timers.append("started")

    monkeypatch.setattr(MirrorSession, "run_idle_refresh", recorded)
    for route in ("/api/source/status", "/api/git/repo"):
        result = runner.invoke(_cli, ["api", route, "-C", origin.url])
        assert result.exit_code == 0, result.output
    assert timers == []

    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        _settle(client)
    assert timers == ["started"]


# ── The coordinator ──────────────────────────────────────────────────


def test_the_coordinator_bounds_concurrent_jobs_across_keys() -> None:
    async def scenario() -> tuple[int, list[str]]:
        coordinator = RefreshCoordinator(limit=2)
        running = 0
        peak = 0
        at_the_limit = asyncio.Event()
        release = asyncio.Event()
        answers: list[str] = []

        async def job() -> None:
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            if running == 2:
                at_the_limit.set()
            await release.wait()
            running -= 1

        async def failing() -> None:
            raise RuntimeError("never reaches a request")

        for key in ("a", "b", "c", "a"):
            answers.append(coordinator.start(key, job))
        answers.append(coordinator.start("d", failing))
        # Every job was scheduled before this resumes, so one past the limit would
        # already have raised the peak.
        await asyncio.wait_for(at_the_limit.wait(), timeout=5)
        release.set()
        await coordinator.drain(timeout_s=5)
        await coordinator.aclose()
        return peak, answers

    peak, answers = asyncio.run(scenario())
    assert peak == 2
    assert answers == ["started", "started", "started", "joined", "started"]


def _one_shot_app() -> SimpleNamespace:
    """An application with only the refresh lifespan's state, as a one-shot command's has
    when it serves no mirror."""

    serve_mirror(None)
    return SimpleNamespace(state=SimpleNamespace())


def test_a_one_shot_command_finishes_a_job_that_a_job_starts_while_it_drains() -> None:
    """``metab --api`` drains and then leaves, which closes the coordinator (mb-inol). A job
    the request started may start another as it runs, as a list's look at the mirror starts
    the status scan: the drain waits for that one too, so it ends rather than being
    cancelled, however long it outlasts the job that started it."""

    async def scenario() -> list[str]:
        app = _one_shot_app()
        ended: list[str] = []
        async with lifespan_refresh(app):
            coordinator = refresh_coordinator(app)
            assert coordinator is not None

            async def second() -> None:
                try:
                    starter = coordinator.job("first")
                    if starter is not None:
                        await asyncio.wait({starter})
                    await asyncio.sleep(0.2)
                except asyncio.CancelledError:
                    ended.append("second cancelled")
                    raise
                ended.append("second")

            async def first() -> None:
                coordinator.start("second", second)
                ended.append("first")

            coordinator.start("first", first)
            await drain_refreshes(app, timeout_s=30)
        return ended

    assert asyncio.run(scenario()) == ["first", "second"]


def test_a_chain_of_jobs_that_never_ends_is_stopped_at_the_drains_one_deadline() -> None:
    """The drain's rounds share one deadline, so a command whose jobs keep starting others
    waits no longer than it would for one job, and then leaving stops the one running."""

    async def scenario() -> tuple[int, bool]:
        app = _one_shot_app()
        started = 0
        async with lifespan_refresh(app):
            coordinator = refresh_coordinator(app)
            assert coordinator is not None

            async def link() -> None:
                nonlocal started
                started += 1
                coordinator.start(f"link-{started}", link)
                await asyncio.sleep(0.01)

            coordinator.start("link-0", link)
            # Each round alone would wait its own deadline, and a chain has no last round.
            await asyncio.wait_for(drain_refreshes(app, timeout_s=0.3), timeout=30)
            running = coordinator.running(f"link-{started}")
        return started, running

    started, running = asyncio.run(scenario())
    assert started > 1 and running


def test_a_job_joined_as_it_stops_is_started_again_once_and_never_once_the_coordinator_closes() -> (
    None
):
    """``start_again_when_stopped`` and ``restarting``, which a mirror and a folder's
    checkout share (review A5 of #762). A job told to stop and joined twice is started
    again once, after it has unwound. One still unwinding when the coordinator closes is
    not, and is no longer said to be restarting once the close has begun."""

    async def scenario() -> dict[str, object]:
        coordinator = RefreshCoordinator()
        errors: list[dict[str, Any]] = []
        asyncio.get_running_loop().set_exception_handler(
            lambda _loop, context: errors.append(context)
        )
        restarted: list[str] = []
        seen: dict[str, object] = {}

        def unwinding(entered: asyncio.Event, release: asyncio.Event) -> Any:
            async def job() -> None:
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    # Unwinding takes until the test lets it end, however often it is told.
                    while not release.is_set():
                        with contextlib.suppress(asyncio.CancelledError):
                            await release.wait()
                    raise

            return job

        async def again() -> None:
            return None

        def restart(key: str) -> Any:
            def start() -> None:
                restarted.append(key)
                coordinator.start(key, again, network=False)

            return start

        # Every job unwinds, and the coordinator closes, however the scenario ends.
        releases: list[asyncio.Event] = []
        try:
            entered, release = asyncio.Event(), asyncio.Event()
            releases.append(release)
            assert coordinator.start("a", unwinding(entered, release), network=False) == "started"
            await asyncio.wait_for(entered.wait(), 5)
            seen["not stopping"] = coordinator.start_again_when_stopped("a", restart("a"))
            stopped = coordinator.cancel("a")
            assert stopped is not None
            seen["joined"] = [coordinator.start_again_when_stopped("a", restart("a")) for _ in "12"]
            seen["restarting"] = coordinator.restarting("a")
            release.set()
            await asyncio.wait({stopped}, timeout=5)
            seen["after it unwound"] = (list(restarted), coordinator.restarting("a"))
            await coordinator.drain(timeout_s=5)

            entered, release = asyncio.Event(), asyncio.Event()
            releases.append(release)
            assert coordinator.start("b", unwinding(entered, release), network=False) == "started"
            await asyncio.wait_for(entered.wait(), 5)
            stopping = coordinator.cancel("b")
            assert stopping is not None
            assert coordinator.start_again_when_stopped("b", restart("b"))
            closing = asyncio.create_task(coordinator.aclose())
            # The close's first step, which closes the coordinator and tells every job to stop,
            # runs before this resumes.
            await asyncio.sleep(0)
            assert coordinator.closed
            seen["closing"] = (stopping.done(), coordinator.restarting("b"))
            release.set()
            await closing
            seen["after the close"] = list(restarted)
            seen["errors"] = [context.get("message") for context in errors]
        finally:
            for each in releases:
                each.set()
            await coordinator.aclose()
        return seen

    assert asyncio.run(scenario()) == {
        "not stopping": False,
        "joined": [True, True],
        "restarting": True,
        "after it unwound": (["a"], False),
        "closing": (False, False),
        "after the close": ["a"],
        "errors": [],
    }


def test_a_jobs_asks_last_as_long_as_the_job_and_through_its_restart() -> None:
    """What a pull request's job reads follows from why it was started or joined, whoever
    started it (``RefreshCoordinator.asks``, mb-ucnu). An ask for a job that is not running
    is kept by none, a job that ends leaves none for the next, and the asks that joined a
    job told to stop are its restart's."""

    async def scenario() -> tuple[list[set[RefreshAsk]], bool]:
        coordinator = RefreshCoordinator()
        release = asyncio.Event()
        seen: list[set[RefreshAsk]] = []

        async def job() -> None:
            await release.wait()
            seen.append(set(coordinator.asks("pull")))

        def restart() -> None:
            coordinator.start("pull", job, network=False)

        try:
            coordinator.asked("pull", "record")
            coordinator.start("pull", job, network=False)
            coordinator.asked("pull", "due")
            release.set()
            await coordinator.drain(timeout_s=5)
            release.clear()
            coordinator.start("pull", job, network=False)
            coordinator.asked("pull", "page")
            coordinator.cancel("pull")
            assert coordinator.start_again_when_stopped("pull", restart)
            coordinator.asked("pull", "record")
            release.set()
            await coordinator.drain(timeout_s=5)
            return seen, bool(coordinator.asks("pull"))
        finally:
            await coordinator.aclose()

    assert asyncio.run(scenario()) == ([{"due"}, {"page", "record"}], False)


class _BusyMirror:
    """A mirror whose store another process refreshed and recorded in the same second."""

    key = "store"

    def __init__(self, at: str) -> None:
        self.at = at

    async def open_selection(
        self, *, ref: str | None, oid: str | None, keep_refs: tuple[str, ...] = ()
    ) -> GitRevisionSubject:
        raise AssertionError("not reached")

    async def open_exact_revision(self, oid: str, *, ref: str | None = None) -> GitRevisionSubject:
        raise AssertionError("not reached")

    async def refresh(self) -> RefreshResult:
        return RefreshResult("refreshing_elsewhere", self.at)

    async def recorded_freshness(self) -> RecordedFreshness:
        return RecordedFreshness(self.at, "refresh", "succeeded", self.at)

    async def origin_tip(self, ref: str) -> str | None:
        raise AssertionError("not reached")

    async def ref_tip(self, ref: str) -> str | None:
        return None

    async def ref_tips(self, refs: Sequence[str]) -> dict[str, str]:
        return {}

    async def default_ref(self) -> str | None:
        return None

    async def list_refs(self, kind: RefKind, *, default_ref: str | None) -> tuple[MirrorRef, ...]:
        raise AssertionError("not reached")

    async def refresh_running_elsewhere(self) -> bool:
        return False

    def repository_context(self, *, revision: str, branch: str | None) -> RepositoryContext | None:
        return None

    @property
    def display(self) -> MirrorDisplay:
        return MirrorDisplay(name="store", origin="file:///origin.git", location="/store")


@pytest.mark.parametrize(
    ("written", "shown"),
    [("after the busy result", "succeeded"), ("before the busy result", "refreshing_elsewhere")],
)
def test_a_same_second_record_outranks_a_busy_result_only_when_newer(
    written: str, shown: str
) -> None:
    """Timestamps have one-second resolution, so a tie goes to a record that changed."""

    async def scenario() -> LastOutcome | None:
        coordinator = RefreshCoordinator()
        session = MirrorSession(_BusyMirror(_FUTURE), coordinator)
        if written == "before the busy result":
            await session.observe()
        session.request_refresh()
        await coordinator.drain(timeout_s=5)
        await coordinator.aclose()
        return session._last_outcome()

    outcome = asyncio.run(scenario())
    assert outcome is not None
    assert (outcome["outcome"], outcome["at"]) == (shown, _FUTURE)


# ── The shell ────────────────────────────────────────────────────────


def test_a_pin_shell_has_a_freshness_row_loaded_on_demand(
    served: TestClient, tmp_path: Path
) -> None:
    shell = served.get("/view/").text
    assert '<div class="source-freshness" id="source-freshness" hidden></div>' in shell
    # Above the keyboard shortcut strip, which stays the pane's last row (owner, 2026-11-20).
    assert shell.index('id="source-freshness"') < shell.index('id="nav-shortcut-hints"')
    bundles = shell[shell.index("window.METABROWSER_ASSET_BUNDLES=") :]
    bundles = bundles[: bundles.index("</script>")]
    assert '"source-freshness": [{"src": "/static/source-freshness.js' in bundles
    # On demand, never eager: no blocking script tag names it.
    assert '<script src="/static/source-freshness.js' not in shell


def test_a_folder_shell_has_no_freshness_row(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        shell = client.get("/view/").text
    assert 'id="source-freshness"' not in shell


def test_a_restart_reopens_the_announced_pin_not_a_switched_one(origin: _Origin) -> None:
    """The opener stays the one serve mode configured, so the banner stays true."""

    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        switched = _post(client, "/api/source/pin", {"oid": origin.first}).json()
        assert switched["status"]["pin"] == origin.first
    with TestClient(server.app) as client:
        status = client.get("/api/source/status").json()
    assert status["pin"] == origin.second
    assert status["ref"] == "refs/remotes/origin/topic"


def test_a_switch_attaches_the_new_pin_before_it_closes_the_old() -> None:
    """No request can meet a moment with no subject attached while an opener is set."""

    observed: list[str] = []

    class _Subject:
        kind = "git_revision"
        identity = ""
        capabilities = None
        content = None
        filesystem_root = None

        def __init__(self, name: str) -> None:
            self.name = name

        async def aclose(self) -> None:
            try:
                served = get_source_session().subject.name  # type: ignore[attr-defined]
            except SubjectNotOpenError:
                served = "nothing"
            observed.append(f"close {self.name} while serving {served}")

    async def never_called() -> Any:
        raise AssertionError("the opener only runs in a lifespan")

    serve_subject_opener(never_called)
    first, second = _Subject("first"), _Subject("second")
    attach_owned_subject(first)  # type: ignore[arg-type]
    before = get_source_session().generation
    session = asyncio.run(replace_owned_subject(second))  # type: ignore[arg-type]
    assert session.subject is second
    assert session.generation == before + 1
    assert observed == ["close first while serving second"]
    # Shutdown is the one moment nothing is served, and a request then is refused.
    asyncio.run(close_owned_subject())
    assert observed[-1] == "close second while serving nothing"


# ── Review fixes ─────────────────────────────────────────────────────


def test_a_page_for_another_pin_is_refused_as_pin_changed(
    served: TestClient, origin: _Origin
) -> None:
    """A tab still showing the old pin never reads the new pin's files into its page."""

    shell = served.get("/view/").text
    page = {"pin": origin.second, "ref": "refs/remotes/origin/topic"}
    assert f"window.METABROWSER_SOURCE_PIN={json.dumps(page)};" in shell
    assert "window.MetabrowserSourcePinGuard = Object.freeze(" in shell
    tree = {"depth": "1"}
    assert served.get("/api/tree", params=tree, headers=_pin(origin.second)).status_code == 200

    assert _post(served, "/api/source/pin", {"oid": origin.first}).json()["changed"]
    refused = served.get("/api/tree", params=tree, headers=_pin(origin.second))
    assert refused.status_code == 409
    assert refused.json()["code"] == "pin_changed"
    assert refused.json()["pin"] == origin.first
    assert refused.headers["x-metabrowser-pin-changed"] == origin.first
    # The source routes are how a page finds what is served, so they answer.
    exempt = served.get("/api/source/status", headers=_pin(origin.second))
    assert exempt.status_code == 200
    # A request that names no pin, as curl and metab --api send, is served.
    assert served.get("/api/tree", params=tree).status_code == 200
    assert served.get("/api/tree", params=tree, headers=_pin(origin.first)).status_code == 200
    # Switching back to the pin a page shows makes its requests good again.
    assert _post(served, "/api/source/pin", {"ref": "topic"}).json()["changed"]
    assert served.get("/api/tree", params=tree, headers=_pin(origin.second)).status_code == 200


def test_a_page_left_open_across_a_restart_onto_another_pin_is_refused(
    tmp_path: Path, origin: _Origin
) -> None:
    """Every server process counts generations from 1, so the commit is the token."""

    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        before = client.get("/api/source/status").json()
    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    body = tmp_path / "refresh.json"
    body.write_text("{}\n", encoding="utf-8")
    assert (
        runner.invoke(
            _cli, ["api", "/api/source/refresh", "-C", origin.url, "--data", str(body)]
        ).exit_code
        == 0
    )
    reset_source_session()
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        after = client.get("/api/source/status").json()
        stale = client.get("/api/tree", params={"depth": "1"}, headers=_pin(before["pin"]))
    assert after["generation"] == before["generation"]
    assert after["pin"] == newer != before["pin"]
    assert stale.status_code == 409
    assert stale.headers["x-metabrowser-pin-changed"] == newer


def _pin(value: str) -> dict[str, str]:
    return {"x-metabrowser-pin": value}


def test_a_folder_page_names_no_pin_and_refuses_a_pin_pages_requests(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        shell = client.get("/view/").text
        from_a_pin_page = client.get("/api/tree", headers=_pin("0" * 40))
    assert "METABROWSER_SOURCE_PIN" not in shell
    assert "MetabrowserSourcePinGuard" not in shell
    # A tab left from a pin, now talking to a server that serves a folder.
    assert from_a_pin_page.status_code == 409
    assert from_a_pin_page.headers["x-metabrowser-pin-changed"] == ""


def test_latest_tells_a_deleted_ref_from_an_unobserved_one(
    tmp_path: Path, origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        assert client.get("/api/source/status").json()["ref_on_origin"] is True
        _git(_work(origin), "branch", "gone", origin.first)
        _git(_work(origin), "push", "-q", str(origin.path), "gone")
        assert _post(client, "/api/source/refresh").status_code == 202
        _settle(client)
        assert _post(client, "/api/source/pin", {"ref": "gone"}).status_code == 200
        _git(_work(origin), "push", "-q", str(origin.path), "--delete", "gone")
        assert _post(client, "/api/source/refresh").status_code == 202
        gone = _settle(client)
        by_id = _post(client, "/api/source/pin", {"oid": origin.first}).json()["status"]
    assert gone["ref_name"] == "gone"
    assert gone["latest"] is None and gone["ref_on_origin"] is False
    assert by_id["ref"] is None and by_id["ref_on_origin"] is None

    # A mirror whose freshness cannot be read at startup knows nothing about the ref.
    async def unreadable(_self: object) -> object:
        raise OSError("state.yml could not be read")

    monkeypatch.setattr(
        "metabrowser.cache.served_mirror.StoreMirror.recorded_freshness", unreadable
    )
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        unknown = client.get("/api/source/status").json()
    assert unknown["latest"] is None and unknown["ref_on_origin"] is None
    assert unknown["refreshable"] is True


def test_a_server_follows_a_refresh_another_process_is_running(
    served: TestClient, origin: _Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Busy elsewhere: this server reports it, then observes the store once that ends."""

    monkeypatch.setattr("metabrowser.mirror_refresh.ELSEWHERE_POLL_S", 0.05)
    published = _published(tmp_path, origin)
    newer = _push_commit(origin, "NEW.md", "# New\n", "third")
    with store_fetch_lock(published.home, published.store_key):
        assert _post(served, "/api/source/refresh").status_code == 202
        deadline = time.monotonic() + 10
        while True:
            status = served.get("/api/source/status").json()
            if status["last_outcome"]["outcome"] == "refreshing_elsewhere":
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        # Still following the other refresh, so the page keeps polling quickly.
        assert status["refreshing"] is True
        assert status["latest"] == origin.second
        # The other process's fetch, run here while its lock is held.
        subprocess.run(
            [
                "git",
                "--git-dir",
                str(published.git_dir),
                "fetch",
                "-q",
                "--no-write-fetch-head",
                "origin",
                "+refs/heads/*:refs/remotes/origin/*",
            ],
            check=True,
            env={name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
        )
    followed = _settle(served)
    assert followed["latest"] == newer
    # Once the other process's fetch ended, the served branch followed it too.
    assert followed["pin"] == newer
    assert followed["refreshing"] is False
    # The other refresh has ended and wrote no record, so the busy result is gone and
    # the record reports what was there before.
    assert followed["last_outcome"]["outcome"] == "succeeded"
    assert followed["last_outcome"]["operation"] == "acquire"


def test_a_detached_origin_head_is_a_quiet_outcome(served: TestClient, origin: _Origin) -> None:
    _git(origin.path, "update-ref", "--no-deref", "HEAD", origin.first)
    assert _post(served, "/api/source/refresh").status_code == 202
    status = _settle(served)
    assert status["last_outcome"]["outcome"] == "default_branch_unknown"
    assert status["ref"] == "refs/remotes/origin/topic"
    assert status["latest"] == origin.second
    assert status["stale"] is False


def test_a_followed_refresh_counts_only_if_it_wrote_its_record() -> None:
    """A refresh another process ran that was killed writes no record; the old one is not it.

    The record file's stamp tells a rewrite apart even within one second; without
    stamps only a record from a later second counts.
    """

    busy_at = "2026-09-24T10:00:05Z"
    before = RecordedFreshness(busy_at, "refresh", "succeeded", busy_at, (7, 1_000))
    rewritten = RecordedFreshness(busy_at, "refresh", "not_found_or_private", busy_at, (8, 1_500))

    def follow(recorded: RecordedFreshness, *, ended: bool = True) -> str:
        return followed_outcome(recorded, baseline=before, since=busy_at, ended=ended)

    # The same second, told apart by the stamp: a rewrite counts, the earlier record not.
    assert follow(rewritten) == "not_found_or_private"
    assert follow(before) == "failed"
    assert follow(rewritten, ended=False) == "failed"
    # Without stamps, a same-second record is not trusted; a later one is.
    unstamped = RecordedFreshness(busy_at, "refresh", "succeeded", busy_at)
    later = RecordedFreshness(busy_at, "refresh", "succeeded", "2026-09-24T10:00:06Z")
    assert followed_outcome(unstamped, baseline=None, since=busy_at, ended=True) == "failed"
    assert followed_outcome(later, baseline=None, since=busy_at, ended=True) == "succeeded"
    empty = RecordedFreshness(None, None, None, None)
    assert followed_outcome(empty, baseline=None, since=busy_at, ended=True) == "failed"


def test_source_link_matches_a_file_mirror_under_home_despite_tilde_display(
    origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``POST /api/source/link`` compares against canonical origin, not tilde display text."""

    monkeypatch.setenv("HOME", str(origin.path.parent))
    assert _serve(origin.url).exit_code == 0
    with TestClient(server.app) as client:
        status = client.get("/api/source/status").json()
        assert status["origin"].startswith("file://~/")
        opened = _post(client, "/api/source/link", {"link": origin.url, "fetch": False})
        assert opened.status_code == 200, opened.json()
        payload = opened.json()
        assert (payload["href"], payload["code"], payload["outcome"]) == ("/view/", None, None)


def test_missing_commit_reports_fetch_failed_when_waited_companion_fails_offline() -> None:
    """A commit miss whose mirror fetch succeeded but whose waited pull-request refresh
    failed offline reports ``SelectionFetchFailedError``, not ``SelectionNotFoundError``."""

    from metabrowser.mirror_refresh import (
        SelectionFetchFailedError,
        SelectionNotFoundError,
        SelectionPendingError,
    )

    class _OnlineMirror(_BusyMirror):
        async def open_selection(
            self, *, ref: str | None, oid: str | None, keep_refs: tuple[str, ...] = ()
        ) -> GitRevisionSubject:
            raise SelectionNotFoundError("not in the mirror")

        async def refresh(self) -> RefreshResult:
            return RefreshResult("succeeded", _FUTURE)

    class _FailingCompanion:
        key = "store:pull/7"

        def __init__(self, outcome_value: str) -> None:
            self.outcome_value = outcome_value
            self.last: dict[str, str | None] | None = None

        def is_stale(self, now: datetime, *, window_s: float) -> bool:
            return True

        def outcome(self) -> dict[str, str | None] | None:
            return self.last

        async def refresh(self, asks: object) -> None:
            self.last = {
                "outcome": self.outcome_value,
                "message": None,
                "reset_at": None,
                "at": _FUTURE,
            }

    class _PullSet:
        def __init__(self, served: _FailingCompanion) -> None:
            self.served = served

        def key(self, number: int) -> str:
            return self.served.key

        async def companion(self, number: int) -> _FailingCompanion:
            return self.served

        async def attend(self, number: int) -> _FailingCompanion:
            return self.served

    async def scenario(outcome_value: str) -> str:
        coordinator = RefreshCoordinator()
        companion = _FailingCompanion(outcome_value)
        session = MirrorSession(
            _OnlineMirror(_FUTURE),
            coordinator,
            fetch_on_miss=True,
            pull_requests=_PullSet(companion),
        )
        await session.attend(7)
        try:
            with pytest.raises(SelectionPendingError):
                await session.switch_pin(ref=None, oid="a" * 40)
            await coordinator.drain(timeout_s=5)
            try:
                await session.switch_pin(ref=None, oid="a" * 40)
            except SelectionFetchFailedError as exc:
                return f"fetch_failed:{exc.outcome}"
            except SelectionNotFoundError:
                return "not_found"
            return "unexpected"
        finally:
            await coordinator.aclose()

    assert asyncio.run(scenario("network_error")) == "fetch_failed:network_error"
    assert asyncio.run(scenario("succeeded")) == "not_found"


def test_source_link_handles_too_many_and_non_attended_pr_job_without_spurious_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``POST /api/source/link`` handles ``too_many`` pull-job refusal and non-attended PR
    jobs outliving the mirror refresh without returning a spurious ``404``."""

    from metabrowser import source_routes
    from metabrowser.cache.resolve import UnresolvedSelection

    repo_url = "https://github.com/octo/demo"
    pr_commit_link = f"{repo_url}/pull/7/commits/{'b' * 40}"

    class _LinkMirror(_BusyMirror):
        @property
        def canonical_origin(self) -> str:
            return repo_url

        async def resolve_link(self, selection: Any) -> UnresolvedSelection:
            del selection
            return UnresolvedSelection("commit_not_found")

        async def refresh(self) -> RefreshResult:
            return RefreshResult("succeeded", _FUTURE)

    class _ControlledCompanion:
        key = "store:pull/7"

        def __init__(self, outcome_value: str, release: asyncio.Event | None = None) -> None:
            self.outcome_value = outcome_value
            self.release = release
            self.started = asyncio.Event()
            self.last: dict[str, str | None] | None = None

        def is_stale(self, now: datetime, *, window_s: float) -> bool:
            del now, window_s
            return True

        def outcome(self) -> dict[str, str | None] | None:
            return self.last

        async def refresh(self, asks: object) -> None:
            del asks
            self.started.set()
            if self.release is not None:
                await self.release.wait()
            self.last = {
                "outcome": self.outcome_value,
                "message": None,
                "reset_at": None,
                "at": _FUTURE,
            }

    class _PullSet:
        def __init__(self, served: _ControlledCompanion) -> None:
            self.served = served

        def key(self, number: int) -> str:
            return f"store:pull/{number}"

        async def companion(self, number: int) -> _ControlledCompanion:
            assert number == 7
            return self.served

        async def attend(self, number: int) -> _ControlledCompanion:
            assert number == 7
            return self.served

    class _FakePostRequest:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload
            self.headers = {"content-type": "application/json"}

        async def stream(self) -> Any:
            yield json.dumps(self._payload).encode("utf-8")

    async def _run_too_many() -> tuple[int, dict[str, Any]]:
        coordinator = RefreshCoordinator()
        companion = _ControlledCompanion("succeeded")
        session = MirrorSession(
            _LinkMirror(_FUTURE),
            coordinator,
            fetch_on_miss=True,
            pull_requests=_PullSet(companion),
        )
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(source_routes, "source_status", lambda _m: {"refreshing": False})
        monkeypatch.setattr(session, "request_pull_refresh", lambda _n, _ask: "too_many")
        try:
            r1 = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": True})  # type: ignore[arg-type]
            )
            assert r1.status_code == 202
            await coordinator.drain(timeout_s=5)
            r2 = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": False})  # type: ignore[arg-type]
            )
            return r2.status_code, json.loads(bytes(r2.body))
        finally:
            await coordinator.aclose()

    status_tm, body_tm = asyncio.run(_run_too_many())
    assert status_tm == 502
    assert body_tm["code"] == "selection_fetch_failed"
    assert body_tm["outcome"] == "too_many"

    async def _run_non_attended(outcome_value: str) -> tuple[bool, int, bool, int, dict[str, Any]]:
        coordinator = RefreshCoordinator()
        release_pull = asyncio.Event()
        companion = _ControlledCompanion(outcome_value, release=release_pull)
        session = MirrorSession(
            _LinkMirror(_FUTURE),
            coordinator,
            fetch_on_miss=True,
            pull_requests=_PullSet(companion),
        )
        # Session is NOT attending pull request 7 (e.g. serving main), so companion_refreshing() is False.
        assert session.companion is None
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {
                "refreshing": (
                    m.refreshing() or m.companion_refreshing() or m.link_miss_refreshing()
                )
            },
        )
        try:
            r1 = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": True})  # type: ignore[arg-type]
            )
            assert r1.status_code == 202
            await companion.started.wait()
            # Wait for the fast mirror refresh to end while store:pull/7 is still running.
            deadline = time.monotonic() + 5.0
            while session.refreshing():
                assert time.monotonic() < deadline
                await asyncio.sleep(0.01)
            assert session.companion_refreshing() is False
            refreshing_while_pull_runs = session.link_miss_refreshing()
            # A premature fetch: false while store:pull/7 runs answers 202 without popping _link_misses.
            premature = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": False})  # type: ignore[arg-type]
            )
            release_pull.set()
            await coordinator.drain(timeout_s=5)
            refreshing_after = session.link_miss_refreshing()
            final = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": False})  # type: ignore[arg-type]
            )
            return (
                refreshing_while_pull_runs,
                premature.status_code,
                refreshing_after,
                final.status_code,
                json.loads(bytes(final.body)),
            )
        finally:
            release_pull.set()
            await coordinator.aclose()

    running_b, prem_b, after_b, final_b, body_b = asyncio.run(_run_non_attended("network_error"))
    assert running_b is True
    assert prem_b == 202
    assert after_b is False
    assert final_b == 502
    assert body_b["code"] == "selection_fetch_failed"
    assert body_b["outcome"] == "network_error"

    running_ok, prem_ok, after_ok, final_ok, body_ok = asyncio.run(_run_non_attended("succeeded"))
    assert running_ok is True
    assert prem_ok == 202
    assert after_ok is False
    assert final_ok == 404
    assert body_ok["code"] == "commit_not_found"


def test_r21_r25_r7_commit_fetch_backoff_wake_drift_and_manual_offline(
    origin: _Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R21: automatic request_commit_fetch honors _fetch_held and ConnectivityCoordinator;
    R25: repeated StoreSession offline failures back off exponentially;
    R7: DualClock.sleep_wake(3600) clears holds immediately;
    --offline: lifespan_refresh skips startup fetch and refresh route stays idle."""

    from metabrowser.connectivity import ConnectivityCoordinator
    from tests.fault_injector import DualClock

    clock = DualClock(start_wall=datetime(2026, 12, 25, 12, 0, tzinfo=UTC), start_monotonic=1000.0)
    coord = ConnectivityCoordinator(
        manual_offline=False, wall_time=clock.wall_time, monotonic=clock.monotonic
    )

    class _FailingMirror:
        key = "store-r21"
        canonical_origin = "https://github.com/octo/demo"
        display = MirrorDisplay("demo", "https://github.com/octo/demo", "~/repos/demo")

        def __init__(self) -> None:
            self.refreshes = 0

        async def open_selection(
            self, *, ref: str | None, oid: str | None, keep_refs: tuple[str, ...] = ()
        ) -> GitRevisionSubject:
            raise AssertionError("unused")

        async def open_exact_revision(
            self, oid: str, *, ref: str | None = None
        ) -> GitRevisionSubject:
            raise AssertionError("unused")

        async def refresh(self) -> RefreshResult:
            self.refreshes += 1
            return RefreshResult("network_unreachable", _FUTURE)

        async def origin_tip(self, ref: str) -> str | None:
            raise OriginProbeError("offline")

        async def recorded_freshness(self) -> RecordedFreshness:
            return RecordedFreshness(_STALE_AT, "acquire", "succeeded", _STALE_AT)

        async def ref_tip(self, ref: str) -> str | None:
            return None

        async def ref_tips(self, refs: Sequence[str]) -> dict[str, str]:
            return {}

        async def default_ref(self) -> str | None:
            return None

        async def list_refs(
            self, kind: RefKind, *, default_ref: str | None
        ) -> tuple[MirrorRef, ...]:
            return ()

        async def refresh_running_elsewhere(self) -> bool:
            return False

        def repository_context(
            self, *, revision: str, branch: str | None
        ) -> RepositoryContext | None:
            return None

    async def scenario() -> None:
        monkeypatch.setattr("metabrowser.mirror_refresh._monotonic", clock.monotonic)
        monkeypatch.setattr("metabrowser.mirror_refresh._now_utc", clock.now)
        rc = RefreshCoordinator()
        mirror = _FailingMirror()
        session = MirrorSession(mirror, rc, fetch_on_miss=True, connectivity=coord)
        try:
            await session.observe()
            # First failure sets 1x window hold (60 s) and marks host offline.
            assert session.request_commit_fetch(retry=False).refresh == "started"
            await rc.drain(timeout_s=5)
            assert mirror.refreshes == 1
            assert session._fetch_held(clock.monotonic()) is True  # pyright: ignore[reportPrivateUsage]
            # R21: automatic commit fetch honors _fetch_held -> "fresh" with zero spawns!
            assert session.request_commit_fetch(retry=False).refresh == "fresh"
            assert mirror.refreshes == 1

            # Explicit retry=True bypasses auto-detected hold -> 2nd failure triggers exponential backoff.
            assert session.request_commit_fetch(retry=True).refresh == "started"
            await rc.drain(timeout_s=5)
            assert mirror.refreshes == 2
            assert session._fetch_hold_s > FRESHNESS_WINDOW_S  # pyright: ignore[reportPrivateUsage]

            # R7: sleep_wake(3600) clears holds immediately despite frozen monotonic clock!
            clock.sleep_wake(3600.0)
            assert session._fetch_held(clock.monotonic()) is False  # pyright: ignore[reportPrivateUsage]
            assert coord.recovery_epoch == 1

            # manual_offline blocks even retry=True!
            coord.set_manual_offline(True)
            assert session.request_commit_fetch(retry=True).refresh == "fresh"
            assert mirror.refreshes == 2
        finally:
            await rc.aclose()

    asyncio.run(scenario())

    # Serve a stale mirror under manual_offline: lifespan_refresh MUST NOT fetch on startup.
    _backdate_last_fetch(origin.path.parent, origin)
    result = _serve(origin.url)
    assert result.exit_code == 0, result.output
    monkeypatch.setenv("METABROWSER_OFFLINE", "1")
    with TestClient(server.app) as client:
        status = client.get("/api/source/status").json()
        assert status["refreshing"] is False
        assert status["last_fetch_at"] == _STALE_AT
        refresh_resp = _post(client, "/api/source/refresh")
        assert refresh_resp.status_code == 200
        assert refresh_resp.json()["refresh"] == "not_due"


def test_source_link_resolves_and_switches_before_starting_refresh_and_waits_for_observe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``POST /api/source/link`` never races its own refresh against ``resolve_link`` or
    ``switch_pin``, and refresh/pull-job completion counters advance synchronously as the
    job exits after ``observe()`` so joining during ``observe()`` preserves ``502``."""

    from metabrowser import source_routes
    from metabrowser.cache.resolve import ResolvedSelection, UnresolvedSelection

    repo_url = "https://github.com/octo/demo"
    later_link = f"{repo_url}/tree/later/docs"
    pr_commit_link = f"{repo_url}/pull/7/commits/{'b' * 40}"
    later_oid = "a" * 40
    later_ref = "refs/remotes/origin/later"

    class _FakePostRequest:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload
            self.headers = {"content-type": "application/json"}

        async def stream(self) -> Any:
            yield json.dumps(self._payload).encode("utf-8")

    # 1. Even if refresh() would populate ``later`` on its first event-loop turn,
    #    resolve_link() runs before request_refresh(), so fetch=True answers 202.
    #    On the resolved path, switch_pin() also completes before request_refresh().
    async def _run_order_check() -> tuple[int, str | None, int, list[str]]:
        events: list[str] = []
        has_later = False

        class _OrderMirror(_BusyMirror):
            @property
            def canonical_origin(self) -> str:
                return repo_url

            async def resolve_link(self, selection: Any) -> ResolvedSelection | UnresolvedSelection:
                del selection
                events.append("resolve_start")
                # Yield twice: if refresh had already been scheduled, it would run first
                # and flip ``has_later`` before we read it.
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                events.append("resolve_end")
                if not has_later:
                    return UnresolvedSelection("ref_not_found")
                return ResolvedSelection(
                    via="branch",
                    name="later",
                    ref=later_ref,
                    commit=later_oid,
                    path=(b"docs",),
                )

            async def refresh(self) -> RefreshResult:
                nonlocal has_later
                events.append("refresh")
                has_later = True
                return RefreshResult("succeeded", _FUTURE)

        coordinator = RefreshCoordinator()
        session = MirrorSession(_OrderMirror(_FUTURE), coordinator, fetch_on_miss=True)

        async def _fake_switch_pin(
            *, ref: str | None, oid: str | None, under: str | None = None
        ) -> tuple[bool, Any]:
            del ref, oid, under
            events.append("switch_start")
            await asyncio.sleep(0)
            events.append("switch_end")
            return True, None

        monkeypatch.setattr(session, "switch_pin", _fake_switch_pin)
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {"refreshing": m.refreshing() or m.link_miss_refreshing()},
        )
        try:
            pending = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": True})  # type: ignore[arg-type]
            )
            pending_code = json.loads(bytes(pending.body))["code"]
            await coordinator.drain(timeout_s=5)
            events.append("second_call")
            resolved = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": True})  # type: ignore[arg-type]
            )
            await coordinator.drain(timeout_s=5)
            return pending.status_code, pending_code, resolved.status_code, events
        finally:
            await coordinator.aclose()

    s1, code1, s2, trace = asyncio.run(_run_order_check())
    assert (s1, code1, s2) == (202, "selection_pending", 200)
    assert trace == [
        "resolve_start",
        "resolve_end",
        "refresh",
        "second_call",
        "resolve_start",
        "resolve_end",
        "switch_start",
        "switch_end",
        "refresh",
    ]

    # 2. Joining a failing mirror refresh while it is suspended in observe() still yields
    #    202 on premature fetch=False and 502 selection_fetch_failed once observe() exits.
    async def _run_mirror_observe_join() -> tuple[int, int, int, dict[str, Any]]:
        observe_entered = asyncio.Event()
        observe_release = asyncio.Event()

        class _OfflineObserveMirror(_BusyMirror):
            @property
            def canonical_origin(self) -> str:
                return repo_url

            async def resolve_link(self, selection: Any) -> UnresolvedSelection:
                del selection
                return UnresolvedSelection("ref_not_found")

            async def refresh(self) -> RefreshResult:
                return RefreshResult("origin_unavailable", _FUTURE)

            async def recorded_freshness(self) -> RecordedFreshness:
                observe_entered.set()
                await observe_release.wait()
                return await super().recorded_freshness()

        coordinator = RefreshCoordinator()
        session = MirrorSession(_OfflineObserveMirror(_FUTURE), coordinator, fetch_on_miss=True)
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {"refreshing": m.refreshing() or m.link_miss_refreshing()},
        )
        try:
            assert session.request_refresh(for_selection=True) == "started"
            await observe_entered.wait()
            joined = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": True})  # type: ignore[arg-type]
            )
            premature = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": False})  # type: ignore[arg-type]
            )
            observe_release.set()
            await coordinator.drain(timeout_s=5)
            after = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": False})  # type: ignore[arg-type]
            )
            return (
                joined.status_code,
                premature.status_code,
                after.status_code,
                json.loads(bytes(after.body)),
            )
        finally:
            observe_release.set()
            await coordinator.aclose()

    j_status, p_status, a_status, a_body = asyncio.run(_run_mirror_observe_join())
    assert (j_status, p_status, a_status) == (202, 202, 502)
    assert (a_body["code"], a_body["outcome"]) == ("selection_fetch_failed", "origin_unavailable")

    # 3. Sibling check: joining a failing pull-request job while it is suspended in
    #    observe() still preserves 502 selection_fetch_failed once observe() exits.
    async def _run_pull_observe_join() -> tuple[int, int, dict[str, Any]]:
        observe_entered = asyncio.Event()
        observe_release = asyncio.Event()
        pull_done = False

        class _PullObserveMirror(_BusyMirror):
            @property
            def canonical_origin(self) -> str:
                return repo_url

            async def resolve_link(self, selection: Any) -> UnresolvedSelection:
                del selection
                return UnresolvedSelection("commit_not_found")

            async def refresh(self) -> RefreshResult:
                return RefreshResult("succeeded", _FUTURE)

            async def recorded_freshness(self) -> RecordedFreshness:
                if pull_done:
                    observe_entered.set()
                    await observe_release.wait()
                return await super().recorded_freshness()

        class _FailingPullCompanion:
            key = "store:pull/7"

            def __init__(self) -> None:
                self.last: dict[str, str | None] | None = None

            def is_stale(self, now: datetime, *, window_s: float) -> bool:
                del now, window_s
                return True

            def outcome(self) -> dict[str, str | None] | None:
                return self.last

            async def refresh(self, asks: object) -> None:
                nonlocal pull_done
                del asks
                self.last = {
                    "outcome": "network_error",
                    "message": None,
                    "reset_at": None,
                    "at": _FUTURE,
                }
                pull_done = True

        class _PullSet:
            def __init__(self, served: _FailingPullCompanion) -> None:
                self.served = served

            def key(self, number: int) -> str:
                return f"store:pull/{number}"

            async def companion(self, number: int) -> _FailingPullCompanion:
                assert number == 7
                return self.served

            async def attend(self, number: int) -> _FailingPullCompanion:
                assert number == 7
                return self.served

        coordinator = RefreshCoordinator()
        session = MirrorSession(
            _PullObserveMirror(_FUTURE),
            coordinator,
            fetch_on_miss=True,
            pull_requests=_PullSet(_FailingPullCompanion()),
        )
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {"refreshing": m.refreshing() or m.link_miss_refreshing()},
        )
        try:
            assert session.request_pull_refresh(7, "record") == "started"
            await observe_entered.wait()
            joined = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": True})  # type: ignore[arg-type]
            )
            observe_release.set()
            await coordinator.drain(timeout_s=5)
            after = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": False})  # type: ignore[arg-type]
            )
            return joined.status_code, after.status_code, json.loads(bytes(after.body))
        finally:
            observe_release.set()
            await coordinator.aclose()

    pj_status, pa_status, pa_body = asyncio.run(_run_pull_observe_join())
    assert (pj_status, pa_status) == (202, 502)
    assert (pa_body["code"], pa_body["outcome"]) == ("selection_fetch_failed", "network_error")


def test_source_link_ignores_unrelated_pull_refresh_started_after_waited_job_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Once the pull-request job a link miss waited on has finished, a later unrelated
    refresh of that same pull request must not keep ``link_miss_refreshing()`` true or
    turn ``POST /api/source/link {"fetch": false}`` into a spurious ``202``."""

    from metabrowser import source_routes
    from metabrowser.cache.resolve import UnresolvedSelection

    repo_url = "https://github.com/octo/demo"
    pr_commit_link = f"{repo_url}/pull/7/commits/{'b' * 40}"

    class _FakePostRequest:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload
            self.headers = {"content-type": "application/json"}

        async def stream(self) -> Any:
            yield json.dumps(self._payload).encode("utf-8")

    class _MissMirror(_BusyMirror):
        @property
        def canonical_origin(self) -> str:
            return repo_url

        async def resolve_link(self, selection: Any) -> UnresolvedSelection:
            del selection
            return UnresolvedSelection("commit_not_found")

        async def refresh(self) -> RefreshResult:
            return RefreshResult("succeeded", _FUTURE)

    async def _run(first_outcome: str) -> tuple[bool, bool, int, dict[str, Any]]:
        second_started = asyncio.Event()
        second_release = asyncio.Event()

        class _TwoRunCompanion:
            key = "store:pull/7"

            def __init__(self) -> None:
                self.runs = 0
                self.last: dict[str, str | None] | None = None

            def is_stale(self, now: datetime, *, window_s: float) -> bool:
                del now, window_s
                return True

            def outcome(self) -> dict[str, str | None] | None:
                return self.last

            async def refresh(self, asks: object) -> None:
                del asks
                self.runs += 1
                if self.runs == 1:
                    self.last = {
                        "outcome": first_outcome,
                        "message": None,
                        "reset_at": None,
                        "at": _FUTURE,
                    }
                    return
                second_started.set()
                await second_release.wait()
                self.last = {
                    "outcome": "succeeded",
                    "message": None,
                    "reset_at": None,
                    "at": _FUTURE,
                }

        class _PullSet:
            def __init__(self, served: _TwoRunCompanion) -> None:
                self.served = served

            def key(self, number: int) -> str:
                return f"store:pull/{number}"

            async def companion(self, number: int) -> _TwoRunCompanion:
                assert number == 7
                return self.served

            async def attend(self, number: int) -> _TwoRunCompanion:
                assert number == 7
                return self.served

        coordinator = RefreshCoordinator()
        session = MirrorSession(
            _MissMirror(_FUTURE),
            coordinator,
            fetch_on_miss=True,
            pull_requests=_PullSet(_TwoRunCompanion()),
        )
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {
                "refreshing": (
                    m.refreshing() or m.companion_refreshing() or m.link_miss_refreshing()
                )
            },
        )
        try:
            first = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": True})  # type: ignore[arg-type]
            )
            assert first.status_code == 202
            await coordinator.drain(timeout_s=5)
            assert session.refreshing() is False
            assert session.link_miss_refreshing() is False

            # Another caller starts an unrelated second refresh of pull request 7 before fetch=False.
            assert session.request_pull_refresh(7, "page") == "started"
            await second_started.wait()
            pull_running = session.pull_refreshing(7)
            miss_refreshing = session.link_miss_refreshing()
            followup = await source_routes.api_source_link(
                _FakePostRequest({"link": pr_commit_link, "fetch": False})  # type: ignore[arg-type]
            )
            second_release.set()
            await coordinator.drain(timeout_s=5)
            return (
                pull_running,
                miss_refreshing,
                followup.status_code,
                json.loads(bytes(followup.body)),
            )
        finally:
            second_release.set()
            await coordinator.aclose()

    pull_running, miss_refreshing, status_err, body_err = asyncio.run(_run("network_error"))
    assert pull_running is True
    assert miss_refreshing is False
    assert status_err == 502
    assert (body_err["code"], body_err["outcome"]) == ("selection_fetch_failed", "network_error")

    pull_running_ok, miss_refreshing_ok, status_ok, body_ok = asyncio.run(_run("succeeded"))
    assert pull_running_ok is True
    assert miss_refreshing_ok is False
    assert status_ok == 404
    assert body_ok["code"] == "commit_not_found"


def test_source_link_stays_pending_when_earlier_follow_ends_during_new_refresh_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An earlier ``_follow`` ending while a link miss's own ``_refresh_job`` is still in
    flight must neither end the miss prematurely nor overwrite its outcome, while a new
    ``_refresh_job`` that itself hands off to ``_follow`` keeps the miss pending until
    ``_follow`` finishes."""

    from metabrowser import source_routes
    from metabrowser.cache.resolve import UnresolvedSelection

    repo_url = "https://github.com/octo/demo"
    later_link = f"{repo_url}/tree/later/docs"
    monkeypatch.setattr("metabrowser.mirror_refresh.ELSEWHERE_POLL_S", 0.0)

    class _FakePostRequest:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload
            self.headers = {"content-type": "application/json"}

        async def stream(self) -> Any:
            yield json.dumps(self._payload).encode("utf-8")

    async def _run_overlap(
        *, follow_rewrote_record: bool, second_refresh_outcome: str
    ) -> tuple[int, int, int, dict[str, Any]]:
        follow_entered = asyncio.Event()
        follow_release = asyncio.Event()
        second_entered = asyncio.Event()
        second_release = asyncio.Event()
        refresh_calls = 0
        record_stamp = (1, 100)

        class _OverlapMirror(_BusyMirror):
            @property
            def canonical_origin(self) -> str:
                return repo_url

            async def resolve_link(self, selection: Any) -> UnresolvedSelection:
                del selection
                return UnresolvedSelection("ref_not_found")

            async def refresh(self) -> RefreshResult:
                nonlocal refresh_calls
                refresh_calls += 1
                if refresh_calls == 1:
                    return RefreshResult("refreshing_elsewhere", _FUTURE)
                second_entered.set()
                await second_release.wait()
                return RefreshResult(second_refresh_outcome, _FUTURE)

            async def refresh_running_elsewhere(self) -> bool:
                nonlocal record_stamp
                follow_entered.set()
                await follow_release.wait()
                if follow_rewrote_record:
                    record_stamp = (2, 200)
                return False

            async def recorded_freshness(self) -> RecordedFreshness:
                return RecordedFreshness(_FUTURE, "refresh", "succeeded", _FUTURE, record_stamp)

        coordinator = RefreshCoordinator()
        session = MirrorSession(
            _OverlapMirror(_FUTURE), coordinator, follow_elsewhere=True, fetch_on_miss=True
        )
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {"refreshing": m.refreshing() or m.link_miss_refreshing()},
        )
        try:
            # 1. Earlier refresh hits refreshing_elsewhere and enters _follow.
            assert session.request_refresh(for_selection=True) == "started"
            await follow_entered.wait()
            assert coordinator.running(session._elsewhere_key)

            # 2. Link miss arrives while _follow is active and starts a new _refresh_job.
            first = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": True})  # type: ignore[arg-type]
            )
            await second_entered.wait()
            assert coordinator.running(session.mirror.key)
            assert coordinator.running(session._elsewhere_key)

            # 3. Earlier _follow finishes while the new _refresh_job is still running.
            follow_job = coordinator.job(session._elsewhere_key)
            assert follow_job is not None
            follow_release.set()
            await follow_job
            assert not coordinator.running(session._elsewhere_key)
            assert coordinator.running(session.mirror.key)

            # 4. Premature fetch=False must still see 202 selection_pending.
            premature = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": False})  # type: ignore[arg-type]
            )

            # 5. Now the link's own _refresh_job ends and determines the final answer.
            second_release.set()
            await coordinator.drain(timeout_s=5)
            after = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": False})  # type: ignore[arg-type]
            )
            return (
                first.status_code,
                premature.status_code,
                after.status_code,
                json.loads(bytes(after.body)),
            )
        finally:
            follow_release.set()
            second_release.set()
            await coordinator.aclose()

    # Earlier _follow fails (killed process wrote no record) while new _refresh_job succeeds.
    s1, prem1, after1, body1 = asyncio.run(
        _run_overlap(follow_rewrote_record=False, second_refresh_outcome="succeeded")
    )
    assert (s1, prem1, after1) == (202, 202, 404)
    assert body1["code"] == "ref_not_found"

    # Earlier _follow succeeds while new _refresh_job fails with origin_unavailable.
    s2, prem2, after2, body2 = asyncio.run(
        _run_overlap(follow_rewrote_record=True, second_refresh_outcome="origin_unavailable")
    )
    assert (s2, prem2, after2) == (202, 202, 502)
    assert (body2["code"], body2["outcome"]) == ("selection_fetch_failed", "origin_unavailable")

    # Inverse completion order: new _refresh_job fails first with origin_unavailable, then
    # earlier _follow finishes afterward with succeeded before fetch=False arrives.
    async def _run_inverse_overlap() -> tuple[int, int, dict[str, Any]]:
        follow_entered = asyncio.Event()
        follow_release = asyncio.Event()
        second_entered = asyncio.Event()
        second_release = asyncio.Event()
        refresh_calls = 0
        record_stamp = (1, 100)

        class _InverseMirror(_BusyMirror):
            @property
            def canonical_origin(self) -> str:
                return repo_url

            async def resolve_link(self, selection: Any) -> UnresolvedSelection:
                del selection
                return UnresolvedSelection("ref_not_found")

            async def refresh(self) -> RefreshResult:
                nonlocal refresh_calls
                refresh_calls += 1
                if refresh_calls == 1:
                    return RefreshResult("refreshing_elsewhere", _FUTURE)
                second_entered.set()
                await second_release.wait()
                return RefreshResult("origin_unavailable", _FUTURE)

            async def refresh_running_elsewhere(self) -> bool:
                nonlocal record_stamp
                follow_entered.set()
                await follow_release.wait()
                record_stamp = (2, 200)
                return False

            async def recorded_freshness(self) -> RecordedFreshness:
                return RecordedFreshness(_FUTURE, "refresh", "succeeded", _FUTURE, record_stamp)

        coordinator = RefreshCoordinator()
        session = MirrorSession(
            _InverseMirror(_FUTURE), coordinator, follow_elsewhere=True, fetch_on_miss=True
        )
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {"refreshing": m.refreshing() or m.link_miss_refreshing()},
        )
        try:
            assert session.request_refresh(for_selection=True) == "started"
            await follow_entered.wait()
            first = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": True})  # type: ignore[arg-type]
            )
            await second_entered.wait()
            mirror_job = coordinator.job(session.mirror.key)
            assert mirror_job is not None
            second_release.set()
            await mirror_job
            follow_release.set()
            await coordinator.drain(timeout_s=5)
            after = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": False})  # type: ignore[arg-type]
            )
            return first.status_code, after.status_code, json.loads(bytes(after.body))
        finally:
            follow_release.set()
            second_release.set()
            await coordinator.aclose()

    si, afteri, bodyi = asyncio.run(_run_inverse_overlap())
    assert (si, afteri) == (202, 502)
    assert (bodyi["code"], bodyi["outcome"]) == ("selection_fetch_failed", "origin_unavailable")

    # Overlap handoff: new _refresh_job also hits refreshing_elsewhere and joins _follow.
    async def _run_overlap_handoff() -> tuple[int, int, int, dict[str, Any]]:
        follow_entered = asyncio.Event()
        follow_release = asyncio.Event()
        second_entered = asyncio.Event()
        second_release = asyncio.Event()
        refresh_calls = 0

        class _HandoffMirror(_BusyMirror):
            @property
            def canonical_origin(self) -> str:
                return repo_url

            async def resolve_link(self, selection: Any) -> UnresolvedSelection:
                del selection
                return UnresolvedSelection("ref_not_found")

            async def refresh(self) -> RefreshResult:
                nonlocal refresh_calls
                refresh_calls += 1
                if refresh_calls == 2:
                    second_entered.set()
                    await second_release.wait()
                return RefreshResult("refreshing_elsewhere", _FUTURE)

            async def refresh_running_elsewhere(self) -> bool:
                follow_entered.set()
                await follow_release.wait()
                return False

            async def recorded_freshness(self) -> RecordedFreshness:
                return RecordedFreshness(_FUTURE, "refresh", "succeeded", _FUTURE, (1, 100))

        coordinator = RefreshCoordinator()
        session = MirrorSession(
            _HandoffMirror(_FUTURE), coordinator, follow_elsewhere=True, fetch_on_miss=True
        )
        monkeypatch.setattr(source_routes, "_served_mirror", lambda _req, _cap: session)
        monkeypatch.setattr(
            source_routes,
            "source_status",
            lambda m: {"refreshing": m.refreshing() or m.link_miss_refreshing()},
        )
        try:
            assert session.request_refresh(for_selection=True) == "started"
            await follow_entered.wait()
            first = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": True})  # type: ignore[arg-type]
            )
            await second_entered.wait()
            mirror_job = coordinator.job(session.mirror.key)
            assert mirror_job is not None
            second_release.set()
            await mirror_job
            assert not coordinator.running(session.mirror.key)
            assert coordinator.running(session._elsewhere_key)

            # Still waiting on _follow after handoff.
            premature = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": False})  # type: ignore[arg-type]
            )
            follow_release.set()
            await coordinator.drain(timeout_s=5)
            after = await source_routes.api_source_link(
                _FakePostRequest({"link": later_link, "fetch": False})  # type: ignore[arg-type]
            )
            return (
                first.status_code,
                premature.status_code,
                after.status_code,
                json.loads(bytes(after.body)),
            )
        finally:
            follow_release.set()
            second_release.set()
            await coordinator.aclose()

    sh, premh, afterh, bodyh = asyncio.run(_run_overlap_handoff())
    assert (sh, premh, afterh) == (202, 202, 502)
    assert (bodyh["code"], bodyh["outcome"]) == ("selection_fetch_failed", "failed")
