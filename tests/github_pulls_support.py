"""Shared fixtures and helpers extracted from ``tests/test_github_pulls.py``."""

from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
import threading
import time
from collections.abc import Awaitable, Callable, Generator, Iterable, Iterator
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal, cast
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import gh_lists, pulls
from metabrowser.builtin_plugins.github.gh import (
    GhResponse,
)
from metabrowser.builtin_plugins.github.pull_catalog import read_pull_status
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    PullRecord,
    read_pull_record,
)
from metabrowser.builtin_plugins.github.pull_route import PullView
from metabrowser.builtin_plugins.github.pull_status import PullStatus
from metabrowser.builtin_plugins.github.pull_status_store import (
    CheckProbes,
)
from metabrowser.builtin_plugins.github.served_pull import (
    ServedPulls,
)
from metabrowser.cache.acquire import PublishedSource, acquire_source
from metabrowser.cache.repository_store import open_revision
from metabrowser.cache.served_mirror import StoreMirror
from metabrowser.cache.urls import GitSource, RepositorySelection
from metabrowser.cli.app import create_cli
from metabrowser.git import repo as git_repo
from metabrowser.git.tree_source import GitRevisionSubject
from metabrowser.mirror_refresh import (
    serve_mirror,
)
from metabrowser.server import app
from metabrowser.source import attach_subject
from metabrowser.source_routes import PIN_CHANGED_HEADER, PIN_HEADER
from tests.git_pin_harness import git_env
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    Origin,
    graph_core_data,
    graph_core_entry,
    graph_status_entry,
    install_fake_gh,
    ok,
    page,
    pull_bodies,
    put_raw_blob,
    scenario,
)
from tests.held_port import listener_on
from tests.loop_gate import held_until
from tests.test_cache_acquire import _allow_installed_git

SOURCE = GitSource(transport="https", form="url", normalized=CANONICAL)


@dataclass
class _Stand:
    origin: Origin
    published: PublishedSource
    tmp_path: Path
    monkeypatch: pytest.MonkeyPatch

    def answer(self, answers: dict[str, Any]) -> None:
        for name, value in install_fake_gh(self.tmp_path, answers).items():
            self.monkeypatch.setenv(name, value)

    def calls(self) -> list[dict[str, Any]]:
        log = self.tmp_path / "fake-gh-log.jsonl"
        if not log.exists():
            return []
        entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        log.unlink()
        return entries

    def refresh(self, number: int) -> PullRecord:
        return asyncio.run(pulls.refresh_pull_request(self.published, number))

    def record(self, number: int) -> PullRecord | str:
        return read_pull_record(self.published.home, self.published.slug, number)


@pytest.fixture
def stand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin) -> _Stand:
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    _allow_installed_git(monkeypatch)
    origin = pull_origin
    local = origin.url
    monkeypatch.setattr(
        "metabrowser.cache.acquire.remote_url_for",
        lambda source: local if source.normalized == CANONICAL else source.normalized,  # pyright: ignore[reportUnknownLambdaType, reportUnknownMemberType]
    )
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    stand = _Stand(origin, None, tmp_path, monkeypatch)  # pyright: ignore[reportArgumentType]
    stand.answer(scenario(origin))
    stand.published = asyncio.run(acquire_source(SOURCE, home=home))
    stand.calls()
    return stand


def _api(answers: dict[str, Any], path: str, entry: Any) -> dict[str, Any]:
    return {**answers, "api": {**answers["api"], path: entry}}


def _move_origin_ref(stand: _Stand, ref: str, commit: str) -> None:
    subprocess.run(
        ["git", "--git-dir", str(stand.origin.path), "update-ref", ref, commit],
        check=True,
        capture_output=True,
        env=git_env(stand.tmp_path),
    )


def _move_pull_head(stand: _Stand, commit: str) -> None:
    _move_origin_ref(stand, "refs/pull/7/head", commit)


def _gh_commands(stand: _Stand) -> list[str]:
    """Each logged gh call as its command, with the ETag a conditional one sent."""

    commands: list[str] = []
    for call in stand.calls():
        args: list[str] = call["args"]
        sent = next((arg for arg in args if arg.startswith("If-None-Match: ")), None)
        named = "auth status" if args[:2] == ["auth", "status"] else f"api {args[-1]}"
        commands.append(named + (f" [{sent.split(': ', 1)[1]}]" if sent else ""))
    return commands


@pytest.fixture
def pinned_pull(stand: _Stand) -> Iterator[tuple[_Stand, TestClient]]:
    """Pull request 7 cached, its head pinned, and served beside the mirror as the CLI does."""

    with _serving_pinned(stand) as client:
        yield stand, client


@pytest.fixture
def pinned_pull_on_one_worker(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[_Stand, TestClient]]:
    """``pinned_pull`` on a server whose default executor runs one thread.

    On it, a step that keeps a worker thread while it waits for work that needs one waits
    forever, which on the production pool only CPython's miscount makes possible (see
    ``tests/loop_gate.py``).
    """

    from metabrowser import events_route

    monkeypatch.setattr(events_route, "DEFAULT_EXECUTOR_WORKERS", 1)
    with _serving_pinned(stand) as client:
        # The patch reaches the pool only while the lifespan reads that global. Were the
        # size to come from elsewhere, the server would run its full pool and the tests on
        # this fixture would pass whatever production keeps a worker for, so check it.
        assert client.portal is not None

        async def pool_size() -> int:
            loop: Any = asyncio.get_running_loop()
            return loop._default_executor._max_workers

        assert client.portal.call(pool_size) == 1, "the server's pool is not one thread"
        yield stand, client


@contextlib.contextmanager
def _serving_pinned(stand: _Stand) -> Generator[TestClient]:
    stand.refresh(7)
    selected = replace(SOURCE, selection=RepositorySelection(kind="pull-request", pull_request=7))
    published = replace(stand.published, source=selected)

    async def _pin() -> GitRevisionSubject:
        subject = await open_revision(
            home=published.home,
            store_key=published.store_key,
            commit_oid=stand.origin["fork_head"],
            store_identity=published.store_id,
            ref="refs/pull/7/head",
        )
        await subject.aclose()
        return subject

    attach_subject(asyncio.run(_pin()))
    serve_mirror(
        StoreMirror.from_published(published),
        pull_request=7,
        pull_requests=ServedPulls(published),
    )
    git_repo.clear_repo_cache()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def _read(client: TestClient, number: int, *, etag: str | None = None) -> Any:
    headers = {} if etag is None else {"if-none-match": etag}
    return client.get("/api/plugin/github/pull", params={"number": number}, headers=headers)


def _changed(body: dict[str, Any]) -> set[str]:
    return {
        (change.get("new") or change.get("old"))["path"] for change in body["manifest"]["files"]
    }


def _status_calls(stand: _Stand) -> list[str]:
    return [
        call["args"][call["args"].index("-F") + 1]
        for call in stand.calls()
        if any(arg.startswith("query=query PullStatus(") for arg in call["args"])
    ]


_JSON = {"content-type": "application/json"}

_REFRESH_ROUTE = "/api/plugin/github/pull-refresh"

_ASK_7 = {"number": 7, "retry": True}


def _answering_head(stand: _Stand, head: str) -> dict[str, Any]:
    """The scenario, with pull request 7's head at *head* and no checks on it yet."""

    answers = scenario(stand.origin)
    path = "repos/octo/demo/pulls/7"
    body = answers["api"][path]["body"]
    answers = _api(answers, path, ok(path, {**body, "head": {**body["head"], "sha": head}}))
    for part, empty in (
        ("check-runs", {"total_count": 0, "check_runs": []}),
        ("status", {"state": "pending", "statuses": []}),
    ):
        listed = page(f"repos/octo/demo/commits/{head}/{part}")
        answers = _api(answers, listed, ok(listed, empty))
    return answers


def _serve(url: str) -> Any:
    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_class,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = CliRunner().invoke(cast(Any, create_cli()), ["serve", url, "--no-open"])
    if result.exit_code == 0:
        assert server_class.call_args.args[0].app is app
    return result


def _serving_repository_url(stand: _Stand, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    result = _serve(CANONICAL)
    assert result.exit_code == 0, result.output


def _gh_reads(stand: _Stand) -> list[list[str]]:
    return [call["args"] for call in stand.calls() if call["args"][:1] == ["api"]]


async def _attended_refresh(session: Any) -> Any:
    return session.request_companion_refresh("due")


def _gated_mirror_fetch(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """Hold the mirror's fetch, and with it the store's turn, until the event is set."""

    release = threading.Event()
    original = StoreMirror.refresh

    async def gated(self: StoreMirror) -> Any:
        await held_until(release, 30)
        return await original(self)

    monkeypatch.setattr(StoreMirror, "refresh", gated)
    return release


def _at(monkeypatch: pytest.MonkeyPatch, seconds: float) -> datetime:
    """Move the server's clocks, the record's and the mirror's, *seconds* past the fetch."""

    now = FETCHED_AT + timedelta(seconds=seconds)
    monkeypatch.setattr(pulls, "utc_now", lambda: now)
    monkeypatch.setattr("metabrowser.mirror_refresh._now_utc", lambda: now)
    return now


def _quiet(session: Any, numbers: Iterable[int] = (7,)) -> None:
    deadline = time.monotonic() + 30
    while session.refreshing() or any(session.pull_refreshing(number) for number in numbers):
        assert time.monotonic() < deadline, "a refresh did not finish"
        time.sleep(0.01)


def _read_the_record(calls: list[str]) -> bool:
    """Whether pull request 7's record was read: its REST pull, which a read of the status
    alone never asks for."""

    return any(call.startswith("gh api repos/octo/demo/pulls/7") for call in calls)


# A text past a shortened deadline: the shape the review of mb-273l timed at 23.1 s for 239 KB
# takes seconds at the text bound, far past 0.2 s.
_SLOW_TEXT = "[" * 100 + "%" * (60 * 1024)

REFUSED_TEXT_FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "github-pull-text-refusal.json"
)

# How long the selected-core scenario's three reads stay held when nothing opens them, as
# this module's refresh stubs are bounded. A hold that gives up lets its read go on, so a
# stall at the scenario's POST fails that one test instead of ending the run at the
# suite's timeout, as it did in mb-xorh.
CORE_HOLD_S: Final = 30.0

# How long the one-thread scenario below may take before it counts as stuck: its held
# reads, five then, and its requests took 0.3 to 0.4 s on 3.14t (2026-11-17). Stuck, it waits until
# its holds give up, so the bound has to sit well past a loaded run and under CORE_HOLD_S.
ONE_WORKER_SCENARIO_S: Final = 20.0


def _exercise_selected_core_wait(
    pinned_pull: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    *,
    revoke_in_thread: bool = False,
    settle_in_get: Literal["same_pin", "switch_pin", "captured_snapshot"] | None = None,
    release: threading.Event | None = None,
) -> None:
    """Hold pull request 8's three reads while its core is staged, then settle it.

    *release* opens the holds; a caller that bounds the scenario passes its own, to open
    them when the bound passes.
    """

    stand, client = pinned_pull
    answers = scenario(stand.origin)
    answers["api"]["repos/octo/demo/pulls/8"]["body"]["body"] = "Early **core** description"
    answers["api"]["graphql:core:8"] = graph_core_entry(
        answers["api"]["repos/octo/demo/pulls/8"]["body"]
    )
    stand.answer(answers)
    release = threading.Event() if release is None else release
    started: set[str] = set()
    gave_up: list[str] = []
    read_list, get = pulls._read_list, pulls._get  # pyright: ignore[reportPrivateUsage]

    async def hold(path: str) -> None:
        started.add(path)
        if not await held_until(release, CORE_HOLD_S):
            gave_up.append(path)

    async def held_list(path: str, **kwargs: Any) -> Any:
        await hold(path)
        return await read_list(path, **kwargs)

    async def held_get(path: str, **kwargs: Any) -> Any:
        assert "/commits/" not in path, "a record reads no checks"
        return await get(path, **kwargs)

    monkeypatch.setattr(pulls, "_read_list", held_list)
    monkeypatch.setattr(pulls, "_get", held_get)
    try:
        response = client.post(
            "/api/plugin/github/pull-refresh",
            headers={"content-type": "application/json"},
            json={"number": 8, "retry": True, "wait_core": True},
        )
        assert response.status_code == 202, response.text
        envelope = response.json()["pull"]
        assert envelope["state"] == "pending" and envelope["refreshing"]
        assert envelope["record"] is None
        assert envelope["record_revision"] is None and envelope["fetched_at"] is None
        assert envelope["comparison_route"] is None
        preview = envelope["core_preview"]
        assert preview["source"] == CANONICAL and preview["number"] == 8
        assert preview["reader"] == f"gh:{READER}"
        assert preview["pull"]["number"] == 8
        assert preview["pull"]["body"] == "Early **core** description"
        assert preview["comparison_state"] == "pending"
        assert len(preview["revision"]) == 64
        assert set(preview) == {
            "source",
            "number",
            "reader",
            "observed_at",
            "revision",
            "pull",
            "comparison_state",
        }
        assert len(started) == 3
        assert stand.record(8) == "not_cached"
        first = client.get("/api/plugin/github/pull?number=8")
        assert first.json()["core_preview"] == preview
        assert (
            client.get(
                "/api/plugin/github/pull?number=8", headers={"if-none-match": first.headers["etag"]}
            ).status_code
            == 304
        )
        if settle_in_get == "captured_snapshot":
            _assert_full_after_captured_snapshot(client, monkeypatch, first, release)
        elif settle_in_get is not None:
            new_pin = stand.origin["base"] if settle_in_get == "switch_pin" else None
            _assert_selected_full_wait(client, monkeypatch, first, release, new_pin=new_pin)
        if revoke_in_thread:
            from metabrowser.builtin_plugins.github import pull_route

            entered, release_worker = threading.Event(), threading.Event()
            captured: list[PullView] = []
            responses: list[Any] = []
            original = pull_route.pull_answer

            def blocked(view: PullView) -> Any:
                answer = original(view)
                if view.number == 8 and answer[0]["core_preview"] is not None:
                    captured.append(view)
                    entered.set()
                    assert release_worker.wait(5)
                return answer

            monkeypatch.setattr(pull_route, "pull_answer", blocked)
            stand.calls()
            thread = threading.Thread(
                target=lambda: responses.append(
                    client.get(
                        "/api/plugin/github/pull?number=8",
                        headers={"if-none-match": first.headers["etag"]},
                    )
                )
            )
            thread.start()
            try:
                assert entered.wait(5)
                view = captured[0]
                assert view.core_preview is not None
                assert client.portal is not None

                def revoke() -> None:
                    assert view.host is not None
                    published = view.host.pulls.published
                    assert isinstance(published, PublishedSource)
                    view.host.pulls.bind(replace(published, fetched=not published.fetched))

                client.portal.call(revoke)
            finally:
                release_worker.set()
                thread.join(5)
            assert not thread.is_alive() and len(responses) == 1
            revoked = responses[0]
            assert revoked.status_code == 200 and revoked.json()["core_preview"] is None
            assert revoked.headers["etag"] != first.headers["etag"]
            assert (
                client.get(
                    "/api/plugin/github/pull?number=8",
                    headers={"if-none-match": revoked.headers["etag"]},
                ).status_code
                == 304
            )
            assert stand.calls() == []
    finally:
        release.set()
    deadline = time.monotonic() + 5
    final = client.get("/api/plugin/github/pull?number=8").json()
    while time.monotonic() < deadline:
        final = client.get("/api/plugin/github/pull?number=8").json()
        if not final["refreshing"]:
            break
        time.sleep(0.005)
    assert not final["refreshing"] and final["core_preview"] is None
    assert final["record"] is not None and isinstance(stand.record(8), PullRecord)
    # A read that gave up went on, so a stalled request answered late and the rest may
    # have passed: the stall is the failure.
    assert not gave_up, f"held reads gave up before the test opened them: {sorted(gave_up)}"


def _assert_full_after_captured_snapshot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, pending: Any, release: threading.Event
) -> None:
    from metabrowser.builtin_plugins.github import pull_route

    original = pull_route.pull_answer
    captured, resume = threading.Event(), threading.Event()
    responses: list[Any] = []
    initial = pending.json()
    revision = initial["core_preview"]["revision"]
    route = "/api/plugin/github/pull?number=8"

    def hold_snapshot(view: PullView) -> Any:
        answer = original(view)
        envelope = answer[0]
        if view.number == 8 and envelope["core_preview"] is not None:
            assert (
                envelope["core_preview"] == initial["core_preview"] and envelope["record"] is None
            )
            captured.set()
            assert resume.wait(10)
        return answer

    monkeypatch.setattr(pull_route, "pull_answer", hold_snapshot)
    read = threading.Thread(
        target=lambda: responses.append(
            client.get(
                f"{route}&wait_full_after={revision}",
                headers={"if-none-match": pending.headers["etag"], PIN_HEADER: initial["pin"]},
            )
        )
    )
    read.start()
    try:
        assert captured.wait(5)
        release.set()
        _drain_visible_cores(client)
        complete = client.get(route).json()
        assert not complete["refreshing"] and complete["record"] is not None
        assert read.is_alive()
    finally:
        release.set()
        resume.set()
        read.join(10)
    assert not read.is_alive() and len(responses) == 1
    answered = responses[0]
    assert answered.status_code == 200 and answered.headers["etag"] != pending.headers["etag"]
    assert answered.json() == complete


def _assert_selected_full_wait(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    pending: Any,
    release: threading.Event,
    *,
    new_pin: str | None,
) -> None:
    from metabrowser.builtin_plugins.github import served_pull as served_module
    from metabrowser.builtin_plugins.github.pull_route import pull_host

    route = "/api/plugin/github/pull?number=8"
    revision = pending.json()["core_preview"]["revision"]
    opted = f"{route}&wait_full_after={revision}"
    headers = {"if-none-match": pending.headers["etag"], PIN_HEADER: pending.json()["pin"]}
    # A matching conditional response remains a 304 when the bounded wait expires.
    with monkeypatch.context() as patcher:
        patcher.setattr(served_module, "FULL_WAIT_TIMEOUT_S", 0, raising=False)
        assert client.get(opted, headers=headers).status_code == 304
    assert client.get(f"{route}&wait_full_after={'0' * 64}", headers=headers).status_code == 304
    assert client.get(f"{route}&wait_full_after=wrong").status_code == 400
    assert client.portal is not None
    replies: list[Any] = []
    responded = threading.Event()

    def read() -> None:
        try:
            replies.append(client.get(opted, headers=headers))
        finally:
            responded.set()

    async def waiting_or_returned() -> bool:
        host = pull_host(app)
        assert host is not None
        kept = host.pulls.held(8)
        assert kept is not None
        async with asyncio.timeout(5):
            while not responded.is_set():
                if getattr(kept, "_full_waiter", None) is not None:
                    return True
                await asyncio.sleep(0.001)
        return False

    # Make the fixture independent of host scheduling during concurrent TestClient calls.
    # The separate zero-timeout case exercises the timeout path without a real sleep.
    monkeypatch.setattr(served_module, "FULL_WAIT_TIMEOUT_S", 5, raising=False)
    thread = threading.Thread(target=read)
    thread.start()
    try:
        assert client.portal.call(waiting_or_returned), (
            "the selected GET returned before settlement"
        )
        assert client.get(route, headers=headers).status_code == 304
        assert client.get(opted, headers=headers).status_code == 304
        assert not responded.is_set()
        if new_pin is not None:
            switched = client.post("/api/source/pin", json={"oid": new_pin}, headers=_JSON)
            assert switched.status_code == 200, switched.text
            assert switched.json()["changed"] and switched.json()["status"]["pin"] == new_pin
            unclaimed = client.get(opted)
            assert unclaimed.status_code == 200 and unclaimed.json()["pin"] == new_pin
            assert not responded.is_set()
        release.set()
    finally:
        release.set()
        thread.join(10)
    assert not thread.is_alive() and len(replies) == 1
    complete = replies[0]
    if new_pin is not None:
        body = complete.json()
        assert (complete.status_code, body.get("code"), body.get("pin")) == (
            409,
            "pin_changed",
            new_pin,
        )
        assert complete.headers[PIN_CHANGED_HEADER] == new_pin
        assert complete.headers["cache-control"] == "no-store"
        assert "etag" not in complete.headers and "record" not in body
        return
    assert complete.status_code == 200 and complete.headers["etag"] != pending.headers["etag"]
    assert complete.json()["record"]["pull"]["body"] == "Early **core** description"
    assert complete.json()["core_preview"] is None


@dataclass
class _CoreGate:
    release: asyncio.Event
    core: dict[str, Any]
    accounts: tuple[str, ...] = (READER,)
    viewer: str = READER
    started: int = 0
    finished: int = 0
    account_reads: int = 0
    core_reads: int = 0
    parts_started: asyncio.Event = dataclass_field(default_factory=asyncio.Event)
    core_started: asyncio.Event = dataclass_field(default_factory=asyncio.Event)
    release_core: asyncio.Event | None = None
    second_core: asyncio.Event | None = None
    release_second: asyncio.Event | None = None

    def install(self, stand: _Stand, monkeypatch: pytest.MonkeyPatch) -> None:
        async def account() -> str:
            self.account_reads += 1
            return self.accounts[min(self.account_reads - 1, len(self.accounts) - 1)]

        async def part() -> None:
            self.started += 1
            if self.started == 3:
                self.parts_started.set()
            try:
                await self.release.wait()
            finally:
                self.finished += 1

        async def core() -> dict[str, Any]:
            self.core_reads += 1
            self.core_started.set()
            if self.release_core is not None:
                await self.release_core.wait()
            body = json.loads(json.dumps(self.core))
            if self.second_core is not None and self.core_reads == 2:
                self.second_core.set()
                assert self.release_second is not None
                await self.release_second.wait()
            if self.second_core is not None and self.core_reads == 1:
                body["head"]["sha"] = stand.origin["fork_earlier"]
            return body

        async def graph(query: str, variables: Any, **_kwargs: Any) -> dict[str, Any]:
            assert query == pulls._CORE_QUERY
            assert variables == {"owner": "octo", "name": "demo", "number": 7}
            return graph_core_data(await core(), reader=self.viewer)

        async def get(path: str, **_kwargs: Any) -> GhResponse:
            assert "/pulls/7" in path, "a record reads no checks"
            return GhResponse(200, {}, json.dumps(await core()).encode())

        async def listed(_path: str, **_kwargs: Any) -> gh_lists.ListRead:
            await part()
            return gh_lists.ListRead([], False, False, None)

        monkeypatch.setattr(pulls, "active_account", account)
        monkeypatch.setattr(pulls, "gh_graphql", graph)
        monkeypatch.setattr(pulls, "_get", get)
        monkeypatch.setattr(pulls, "_read_list", listed)


def _core_gate(stand: _Stand, monkeypatch: pytest.MonkeyPatch) -> _CoreGate:
    gate = _CoreGate(
        asyncio.Event(), scenario(stand.origin)["api"]["repos/octo/demo/pulls/7"]["body"]
    )
    gate.install(stand, monkeypatch)
    return gate


# H80 draft: fixed GraphQL answer from the same deterministic core fixture.
def _h80_graph_answer(rest: dict[str, Any], *, viewer: str = READER) -> dict[str, Any]:
    return graph_core_data(rest, reader=viewer)


_PREPARE_CORES = "/api/plugin/github/pull-cores-prepare"


def _drain_visible_cores(client: TestClient) -> None:
    from metabrowser.mirror_refresh import drain_refreshes

    assert client.portal is not None
    client.portal.call(partial(drain_refreshes, app, timeout_s=5))


def _visible_core_fixture(
    pinned_pull: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    *,
    sibling: bool = False,
    visible: tuple[int, ...] | None = None,
    provider_stamp: str | None = None,
    untrustworthy: bool = False,
    hold_batch: Callable[[], Awaitable[None]] | None = None,
    lane: Literal["visible", "background"] | None = None,
) -> tuple[dict[str, Any], dict[int, dict[str, Any]], list[tuple[int, ...]]]:
    from metabrowser.builtin_plugins.github import pull_cores
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    home, slug = stand.published.home, stand.published.slug
    entries = scenario(stand.origin)["api"]
    numbers = (8, 9, 7) if sibling else (8, 7)
    rest = {number: entries[f"repos/octo/demo/pulls/{number}"]["body"] for number in numbers}
    catalog = seed_catalog(
        ListedRepository(home, slug, "octo", "demo"), list(rest.values()), reader=READER
    )
    if untrustworthy:
        bad = put_raw_blob(home, slug, PULL_RECORD_BLOB_KIND, "8", b"{}")
        bad.unlink()
        bad.symlink_to("missing-untrusted-target")
    calls: list[tuple[int, ...]] = []

    async def graph(query: str, variables: dict[str, str | int], **_kwargs: Any) -> dict[str, Any]:
        requested = tuple(
            int(value) for key, value in variables.items() if key.startswith("n") and key != "name"
        )
        calls.append(requested)
        assert variables["owner"] == "octo" and variables["name"] == "demo"
        assert "potentialMergeCommit" in query
        if hold_batch is not None:
            await hold_batch()
        data = graph_core_data(rest[8])
        repo = data["repository"]
        repo.pop("pull")
        for i, number in enumerate(requested):
            core = graph_core_data(rest[number])["repository"]["pull"]
            if provider_stamp is not None:
                core["updatedAt"] = provider_stamp
            repo[f"p{i}"] = core
        return data

    monkeypatch.setattr(pull_cores, "gh_graphql", graph)
    owner = {"id": "visible-8", "generation": catalog.generation("all")}
    ask: dict[str, Any] = {"state": "all", "window": owner, "numbers": list(visible or numbers)}
    if lane is not None:
        ask["lane"] = lane
    started = client.post(_PREPARE_CORES, json=ask)
    assert started.status_code == 202
    assert started.json() == {
        "preparation": "started",
        "status_route": "/api/plugin/github/pull?number=8",
    }
    if hold_batch is None:
        _drain_visible_cores(client)
    return ask, rest, calls


def _core_job_state() -> tuple[bool, object]:
    """Whether a core job runs for the served source, and the window that owns its cores."""
    from metabrowser.builtin_plugins.github.pull_cores import preparation_key
    from metabrowser.builtin_plugins.github.pull_route import pull_host

    host = pull_host(app)
    assert host is not None and host.coordinator is not None
    window = host.pulls.core_window
    running = host.coordinator.running(preparation_key(host.pulls.source))
    return running, window.ask.owner if window is not None else None


# Each route that may start a refresh for a reader's own click: the module and name of the
# start it calls inside ``_whose``, and what else its body must name.
_RETRY_ROUTES: Final[dict[str, tuple[str, str, dict[str, Any]]]] = {
    "pull-refresh": ("pull_route", "start_refresh", {"number": 7}),
    "pulls-refresh": ("pull_list_route", "start_refresh", {}),
    "stacks-refresh": ("pull_stacks_route", "start_refresh", {}),
    "labels-refresh": ("pull_labels_route", "start_refresh", {}),
    "pull-files-refresh": ("pull_files_route", "start_files_refresh", {"number": 7}),
}


def _unfinished_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    """The catalog the walk reads, with its backfill not done, as a first visit's is."""

    from metabrowser.builtin_plugins.github import pull_cores

    real = pull_cores.read_catalog

    def catalog(home: Path, slug: str) -> Any:
        state = real(home, slug)
        return (
            None
            if state is None
            else state.model_copy(update={"done": {**state.done, "all": False}})
        )

    monkeypatch.setattr(pull_cores, "read_catalog", catalog)


def _ninth(walk: dict[str, Any]) -> dict[str, Any]:
    """The background walk's next batch after the rows on screen, pull request 9."""

    return {
        **walk,
        "window": {**walk["window"], "id": "walk-9"},
        "numbers": [9],
        "lane": "background",
    }


_TIMELINE_ROUTE = "/api/plugin/github/pull-timeline"
_TIMELINE_REFRESH_ROUTE = "/api/plugin/github/pull-timeline-refresh"


def _timeline_page(
    record: PullRecord,
    nodes: list[dict[str, Any]],
    cursor: str | None,
    *,
    reader: str = READER,
    base_ref: str | None = None,
) -> dict[str, Any]:
    return {
        "viewer": {"login": reader},
        "repository": {
            "nameWithOwner": "octo/demo",
            "pullRequest": {
                "number": record.number,
                "baseRefName": record.pull.base.ref if base_ref is None else base_ref,
                "baseRefOid": "f" * 40,  # The provider target tip can advance.
                "headRefOid": record.pull.head.sha,
                "timelineItems": {
                    "nodes": nodes,
                    "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
                },
            },
        },
    }


_PREFETCH_ROUTE = "/api/plugin/github/pulls-prefetch"

# Each gh request a prefetch of pull request 8 makes is held this long, so its refresh holds
# the store's turn for seconds, as a real one does (4.7 to 7.0 s, MAX_PULL_JOBS's note).
_SLOW_S = 2.0


def _until(client: TestClient, number: int, *, deadline_s: float = 30.0) -> float:
    """Poll the pull route as a page does until *number* has a record; when that was.

    Then wait for its job to end, which observes the mirror after the record is written,
    so the next step does not find a reader's job still running.
    """

    deadline = time.monotonic() + deadline_s
    while _read(client, number).json()["record"] is None:
        assert time.monotonic() < deadline, f"pull request {number} was not read"
        time.sleep(0.01)
    read = time.monotonic()
    while _read(client, number).json()["refreshing"]:
        assert time.monotonic() < deadline, f"pull request {number}'s job did not end"
        time.sleep(0.01)
    return read


def _api_paths(stand: _Stand) -> list[str]:
    """The repository paths asked for, leaving out the account check's ``user``.

    A GraphQL query is named by its operation, as ``graphql PullStatus``.
    """

    def asked(args: list[str]) -> str:
        if "graphql" in args:
            query = next(arg for arg in args if arg.startswith("query="))
            return "graphql " + query.removeprefix("query=query ").split("(", 1)[0]
        return args[-1]

    paths = (asked(call["args"]) for call in stand.calls() if call["args"][:1] == ["api"])
    return sorted(path for path in paths if path != "user")


_STATUS_QUERY: Final = "graphql PullStatus"

ISSUE_PATH = "repos/octo/demo/issues/7"


def _probe(
    stand: _Stand,
    record: PullRecord,
    *,
    checks: bool,
    etags: dict[str, str] | None = None,
    seen: pulls.IssueSeen | None = None,
    mergeability: bool = False,
    status: PullStatus | None = None,
    probes: CheckProbes | None = None,
) -> pulls.PullProbe:
    """One probe, comparing with *status*, by default the one the stand keeps."""

    kept = read_pull_status(stand.published.home, stand.published.slug, record.number)
    return asyncio.run(
        pulls.probe_pull_request(
            stand.published,
            record,
            etags=etags or {},
            checks=checks,
            seen=seen,
            mergeability=mergeability,
            status=kept if status is None else status,
            probes=probes,
        )
    )


def _sent_etags(stand: _Stand) -> list[tuple[str, str | None]]:
    """Each ``gh api`` call's path and the ETag it sent, if it was conditional."""

    sent: list[tuple[str, str | None]] = []
    for call in stand.calls():
        args: list[str] = call["args"]
        etag = next((arg for arg in args if arg.startswith("If-None-Match: ")), None)
        sent.append((args[-1], etag.split(": ", 1)[1] if etag else None))
    return sent


def _computing(stand: _Stand) -> dict[str, Any]:
    """The stand's answers while GitHub computes whether 7 can merge, in REST and GraphQL."""

    answers = scenario(stand.origin)
    pull_path = "repos/octo/demo/pulls/7"
    body = answers["api"][pull_path]["body"]
    computing = {**body, "state": "open", "merged": False, "mergeable": None}
    shape = {"mergeable": "UNKNOWN", "mergeStateStatus": "UNKNOWN", "reviewDecision": None}
    parts = {**pull_bodies(stand.origin)[7], "pull": computing}
    answers = _api(answers, pull_path, ok(pull_path, computing))
    return _api(answers, "graphql:status:7:start", graph_status_entry(parts, shape=shape))


# Public re-exports for sibling split test modules (avoiding private-usage lint).
pub_Stand = _Stand
pub_api = _api
pub_move_origin_ref = _move_origin_ref
pub_move_pull_head = _move_pull_head
pub_gh_commands = _gh_commands
pub_serving_pinned = _serving_pinned
pub_read = _read
pub_changed = _changed
pub_status_calls = _status_calls
pub_JSON = _JSON
pub_REFRESH_ROUTE = _REFRESH_ROUTE
pub_ASK_7 = _ASK_7
pub_answering_head = _answering_head
pub_serve = _serve
pub_serving_repository_url = _serving_repository_url
pub_gh_reads = _gh_reads
pub_attended_refresh = _attended_refresh
pub_gated_mirror_fetch = _gated_mirror_fetch
pub_at = _at
pub_quiet = _quiet
pub_read_the_record = _read_the_record
pub_SLOW_TEXT = _SLOW_TEXT
pub_exercise_selected_core_wait = _exercise_selected_core_wait
pub_assert_full_after_captured_snapshot = _assert_full_after_captured_snapshot
pub_assert_selected_full_wait = _assert_selected_full_wait
pub_CoreGate = _CoreGate
pub_core_gate = _core_gate
pub_h80_graph_answer = _h80_graph_answer
pub_PREPARE_CORES = _PREPARE_CORES
pub_drain_visible_cores = _drain_visible_cores
pub_visible_core_fixture = _visible_core_fixture
pub_core_job_state = _core_job_state
pub_RETRY_ROUTES = _RETRY_ROUTES
pub_unfinished_catalog = _unfinished_catalog
pub_ninth = _ninth
pub_TIMELINE_ROUTE = _TIMELINE_ROUTE
pub_TIMELINE_REFRESH_ROUTE = _TIMELINE_REFRESH_ROUTE
pub_timeline_page = _timeline_page
pub_PREFETCH_ROUTE = _PREFETCH_ROUTE
pub_SLOW_S = _SLOW_S
pub_until = _until
pub_api_paths = _api_paths
pub_STATUS_QUERY = _STATUS_QUERY
pub_probe = _probe
pub_sent_etags = _sent_etags
pub_computing = _computing
