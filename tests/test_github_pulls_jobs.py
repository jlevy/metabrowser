"""Split part 3 of ``tests/test_github_pulls.py`` for balanced CI sharding."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import signal
import subprocess
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import gh_lists, pull_catalog, pulls
from metabrowser.builtin_plugins.github.gh import (
    GhError,
    gh_account,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_BODY_BYTES,
    MAX_PULL_COMMITS,
    PULL_RECORD_BLOB_KIND,
    PULL_RECORD_PROJECTION,
    RECORD_REFRESH_OP_KIND,
    PullRecord,
    PullRequest,
    read_pull_refresh,
    serialize_pull_record,
    write_pull_record,
)
from metabrowser.builtin_plugins.github.pulls import PullDataError
from metabrowser.builtin_plugins.github.served_pull import (
    ServedPull,
    ServedPulls,
    served_pull,
)
from metabrowser.cache import pull_refs
from metabrowser.cache.paths import source_pulls_catalog
from metabrowser.cache.resolve import store_ignores_case
from metabrowser.git import process as git_process
from metabrowser.git import repo as git_repo
from metabrowser.git.process import kill_live_process_groups, repository_store_target
from metabrowser.mirror_refresh import (
    serve_mirror,
)
from metabrowser.server import app
from tests.git_pin_harness import git_env
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    blob_path,
    ok,
    page,
    put_raw_blob,
    scenario,
)
from tests.github_pulls_support import CORE_HOLD_S, ONE_WORKER_SCENARIO_S, REFUSED_TEXT_FIXTURE
from tests.github_pulls_support import pinned_pull as pinned_pull
from tests.github_pulls_support import pinned_pull_on_one_worker as pinned_pull_on_one_worker
from tests.github_pulls_support import pub_answering_head as _answering_head
from tests.github_pulls_support import pub_api as _api
from tests.github_pulls_support import pub_core_gate as _core_gate
from tests.github_pulls_support import (
    pub_exercise_selected_core_wait as _exercise_selected_core_wait,
)
from tests.github_pulls_support import pub_h80_graph_answer as _h80_graph_answer
from tests.github_pulls_support import pub_JSON as _JSON
from tests.github_pulls_support import pub_move_pull_head as _move_pull_head
from tests.github_pulls_support import pub_read as _read
from tests.github_pulls_support import pub_REFRESH_ROUTE as _REFRESH_ROUTE
from tests.github_pulls_support import pub_serve as _serve
from tests.github_pulls_support import pub_SLOW_TEXT as _SLOW_TEXT
from tests.github_pulls_support import pub_Stand as _Stand
from tests.github_pulls_support import stand as stand
from tests.golden_harness import read_recording, settle
from tests.loop_gate import held_until
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def test_gh_runs_in_a_group_the_stop_path_can_kill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A gh that is still answering when the server stops is killed, and then forgotten."""

    pid_file = tmp_path / "gh-pid"
    started = tmp_path / "gh-started"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    # Only shell builtins before the exec, so the group never holds a second process. An
    # external `mv` here was still running when the stop came, and killed as an orphan it
    # stayed in the group until init reaped it, so the group outlived the stop on CI.
    gh.write_text(
        f'#!/bin/sh\necho $$ > "{pid_file}"\n: > "{started}"\nexec sleep 50\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}{os.pathsep}{os.environ['PATH']}")

    async def stopped_while_asking() -> int:
        asking = asyncio.ensure_future(gh_account())
        deadline = time.monotonic() + 20
        while not started.exists():
            assert time.monotonic() < deadline, "gh did not start"
            await asyncio.sleep(0.01)
        pid = int(pid_file.read_text(encoding="utf-8"))
        # gh can start before its spawn returns and registers the group, and a stop in
        # that window is stop_process_groups' case, which kill_live_process_groups leaves
        # alone: stopped then, gh ran on to its own deadline, as it did on 3.14t in CI run
        # 44032890807. This test is of a gh still answering, so it waits for the group.
        while pid not in git_process._LIVE_PROCESS_GROUPS:
            assert time.monotonic() < deadline, "gh's group was never registered"
            await asyncio.sleep(0.01)
        try:
            # The leader of a group of its own, so the kill cannot reach this process.
            assert os.getpgid(pid) == pid != os.getpgid(0)
            kill_live_process_groups()
            # Ended by the signal, not by gh's own deadline, which is a different error.
            with pytest.raises(GhError, match=f"gh exited -{signal.SIGKILL.value} "):
                await asyncio.wait_for(asking, 20)
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        return pid

    pid = asyncio.run(stopped_while_asking())
    with pytest.raises(ProcessLookupError):
        os.killpg(pid, 0)
    assert pid not in git_process._LIVE_PROCESS_GROUPS


def test_a_base_branch_the_store_spells_otherwise_is_neither_fetched_nor_compared_from(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``Feature/x`` kept as ``feature/x``: writing it would pass for a fold, so base.sha."""

    async def ignores_case(target: Any) -> bool:
        return True

    async def listed(target: Any) -> dict[str, str]:
        return {"refs/remotes/origin/feature/x": stand.origin["base"]}

    specs: list[list[str]] = []
    git = pull_refs.run_git

    async def recording(args: list[str], **kwargs: Any) -> bytes:
        if "fetch" in args:
            specs.append([arg for arg in args if arg.startswith("+")])
        return await git(args, **kwargs)

    monkeypatch.setattr(pull_refs, "store_ignores_case", ignores_case)
    monkeypatch.setattr(pull_refs, "mirror_refs", listed)
    monkeypatch.setattr(pull_refs, "run_git", recording)
    published = stand.published
    assert not asyncio.run(pull_refs.base_branch_usable(published, "Feature/x"))
    assert asyncio.run(pull_refs.base_branch_usable(published, "feature/x"))
    head = asyncio.run(pull_refs.fetch_pull_head(published, 7, base_branch="Feature/x"))
    assert head == stand.origin["fork_head"]
    assert specs == [["+refs/pull/7/head:refs/pull/7/head"]]
    endpoints = asyncio.run(
        pull_refs.comparison_endpoints(
            published,
            head=stand.origin["fork_head"],
            base_sha=stand.origin["topic"],
            base_branch="Feature/x",
            open_pull=True,
        )
    )
    assert endpoints.base_from == "base_sha"


@pytest.mark.macos_tier
def test_a_base_branch_folded_on_disk_does_not_fail_the_record(stand: _Stand) -> None:
    """On a case-insensitive filesystem only: the store keeps ``Feature/x`` as ``feature/x``."""

    target = repository_store_target(git_dir=stand.published.git_dir)
    if not asyncio.run(store_ignores_case(target)):
        pytest.skip("the store's filesystem tells letter case apart")
    env = git_env(stand.tmp_path)
    store = str(stand.published.git_dir)
    origin = str(stand.tmp_path / "github-pull-origin.git")
    topic, base = stand.origin["topic"], stand.origin["base"]
    for git_dir, ref, oid in (
        (store, "refs/remotes/origin/feature/y", base),
        (store, "refs/remotes/origin/feature/x", base),
        (origin, "refs/heads/Feature/x", topic),
    ):
        subprocess.run(
            ["git", "--git-dir", git_dir, "update-ref", ref, oid],
            check=True,
            capture_output=True,
            env=env,
        )
    answers = scenario(stand.origin)
    path = "repos/octo/demo/pulls/7"
    body = answers["api"][path]["body"]
    moved = {**body, "base": {**body["base"], "ref": "Feature/x", "sha": topic}}
    stand.answer(_api(answers, path, ok(path, moved)))
    record = stand.refresh(7)
    assert record.comparison is not None and record.comparison.base_from == "base_sha"


def test_an_unusable_refresh_stamp_is_no_stamp(stand: _Stand) -> None:
    stand.refresh(7)
    home, slug = stand.published.home, stand.published.slug
    pull_catalog.write_pull_op(
        home,
        slug,
        RECORD_REFRESH_OP_KIND,
        7,
        '{"outcome": "succeeded", "at": "2026-13-45T25:61:61Z"}',
    )
    assert read_pull_refresh(home, slug, 7) is None
    served = served_pull(stand.published, 7)
    assert served.last is None and served.fetched_at == "2026-09-17T12:00:00Z"


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        ({"last_refresh": {"outcome": "succeeded"}}, None),
        ({"last_refresh": {"outcome": "refreshing_elsewhere"}}, "refreshing_elsewhere"),
        ({"last_outcome": {"operation": "refresh", "outcome": "refreshing_elsewhere"}}, None),
        ({"last_outcome": {"operation": "refresh", "outcome": "fetch_failed"}}, "fetch_failed"),
    ],
)
def test_a_one_shot_refresh_is_judged_by_its_own_outcome(
    status: dict[str, Any], outcome: str | None
) -> None:
    from metabrowser.cli import api_cli
    from metabrowser.cli.asgi_client import ApiResponse

    after = ApiResponse(200, json.dumps({"refreshing": False, **status}).encode())
    judged = api_cli._refresh_outcome(after)  # pyright: ignore[reportPrivateUsage]
    assert judged == (False, outcome)


def test_a_one_shot_refresh_still_running_after_its_wait_is_an_error(tmp_path: Path) -> None:
    """The command's wait ran out, and leaving stops the refresh, so it did not finish;
    however the last one ended, that is not this one's success."""

    from metabrowser.cli import api_cli
    from metabrowser.cli.asgi_client import ApiResponse
    from metabrowser.errors import CLIError

    running = {"refreshing": True, "last_refresh": {"outcome": "succeeded"}}
    with pytest.raises(CLIError, match="did not finish"):
        api_cli._emit_api_response(  # pyright: ignore[reportPrivateUsage]
            "/api/plugin/github/pull-refresh",
            ApiResponse(202, b"{}"),
            "skipped",
            fmt="json",
            normalize_root=tmp_path,
            after=(
                "/api/plugin/github/pull?number=7",
                ApiResponse(200, json.dumps(running).encode()),
            ),
        )


def test_a_served_pull_requests_newer_commit_is_fetched_for_a_pin(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server asked to pin a fork commit newer than the record refreshes the PR too."""

    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    monkeypatch.setattr(pulls, "utc_now", lambda: datetime.now(UTC).replace(microsecond=0))
    earlier, head = stand.origin["fork_earlier"], stand.origin["fork_head"]
    _move_pull_head(stand, earlier)
    stand.answer(_answering_head(stand, earlier))
    try:
        result = _serve(f"{CANONICAL}/pull/7")
        assert result.exit_code == 0, result.output
        with TestClient(app) as client:
            settle(client)
            _move_pull_head(stand, head)
            stand.answer(scenario(stand.origin))
            asked = client.post("/api/source/pin", json={"oid": head}, headers=_JSON)
            assert asked.status_code == 202, asked.text
            settle(client)
            taken = client.post("/api/source/pin", json={"oid": head}, headers=_JSON)
            assert taken.status_code == 200, taken.text
            assert taken.json()["status"]["pin"] == head
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


@pytest.mark.parametrize(
    ("value", "kept"),
    [
        (6, 6),
        (0, 0),
        (MAX_PULL_COMMITS, MAX_PULL_COMMITS),
        (MAX_PULL_COMMITS + 1, None),
        (-1, None),
        (True, None),
        ("6", None),
        (None, None),
    ],
)
def test_the_commit_count_is_kept_only_within_its_bound(value: object, kept: int | None) -> None:
    """A count outside the bound is dropped when GitHub sends it and refused in a record."""

    assert pulls._count(value) == kept
    if type(value) is int:
        recorded = read_recording("github-pull-page-responses.json")["current"]["body"]
        stored = {**recorded["record"]["pull"], "commits": value}
        if kept is None:
            with pytest.raises(ValidationError):
                PullRequest.model_validate(stored)
        else:
            assert PullRequest.model_validate(stored).commits == kept


def test_the_parts_are_in_flight_together_and_read_as_they_did_in_sequence(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three requests at once, and a record whose bytes do not say in what order they answered."""
    real = gh_lists.gh_api
    running = 0
    most = 0
    seen: list[str] = []

    async def counted(path: str, **kwargs: Any) -> Any:
        nonlocal running, most
        running += 1
        most = max(most, running)
        seen.append(path)
        # Later parts answer sooner, the opposite of the order they were asked in.
        await asyncio.sleep(0.05 / len(seen))
        try:
            return await real(path, **kwargs)
        finally:
            running -= 1

    monkeypatch.setattr(gh_lists, "gh_api", counted)
    stand.answer(scenario(stand.origin))
    record = stand.refresh(7)
    assert most == 3, "the pull is read first, for its head, and then the other three together"
    assert seen[0] == "repos/octo/demo/pulls/7"
    # The ETags are written in the order the parts are named, whichever answered first.
    parts = ["/issues/7/comments", "/pulls/7/reviews", "/pulls/7/comments"]
    written = [next(i for i, part in enumerate(parts) if part in p) for p in list(record.etags)[1:]]
    assert written == sorted(written) and len(written) > 1


def test_the_first_refusal_in_order_is_the_one_raised(stand: _Stand) -> None:
    """A refusal reads as it did in sequence, whichever part got its answer first."""
    answers = scenario(stand.origin)
    refused = {"status": 404, "body": {"message": "Not Found"}}
    answers = _api(answers, page("repos/octo/demo/pulls/7/reviews"), refused)
    answers = _api(answers, page("repos/octo/demo/pulls/7/comments"), {"status": 500, "body": {}})
    stand.answer(answers)
    with pytest.raises(pulls.PullDataError) as raised:
        stand.refresh(7)
    assert raised.value.state == "not_found_or_private"


@pytest.mark.parametrize("attended", [False, True])
def test_pull_routes_require_a_number_before_reading_or_refreshing(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch, attended: bool
) -> None:
    stand, client = pinned_pull
    settle(client)
    if not attended:
        serve_mirror(None)
    stand.calls()

    def forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("a missing number must be refused before looking up a pull request")

    monkeypatch.setattr("metabrowser.builtin_plugins.github.pull_route.pull_host", forbidden)
    monkeypatch.setattr(ServedPulls, "companion", forbidden)
    monkeypatch.setattr(git_process, "run_git", forbidden)
    expected = {"error": '"number" is a pull-request number', "code": "invalid_request"}
    for route in ("pull", "pull-markdown?part=body"):
        response = client.get(f"/api/plugin/github/{route}")
        assert (response.status_code, response.json()) == (400, expected)
    for body in ({}, {"retry": True}, {"retry": False}):
        response = client.post(_REFRESH_ROUTE, json=body, headers=_JSON)
        assert (response.status_code, response.json()) == (400, expected)
    assert stand.calls() == []


@pytest.mark.parametrize("value", ["", "null", "true", "0", "-7", "7.0", "7x"])
def test_pull_routes_refuse_invalid_numbers(
    pinned_pull: tuple[_Stand, TestClient], value: str
) -> None:
    stand, client = pinned_pull
    stand.calls()
    for route in ("pull", "pull-markdown"):
        response = client.get(
            f"/api/plugin/github/{route}", params={"number": value, "part": "body"}
        )
        assert (response.status_code, response.json()["code"]) == (400, "invalid_request")
    for number in (None, value, True):
        response = client.post(_REFRESH_ROUTE, json={"number": number}, headers=_JSON)
        assert (response.status_code, response.json()["code"]) == (400, "invalid_request")
    assert stand.calls() == []


def test_duplicate_numbers_keep_the_last_value_rule(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    stand, client = pinned_pull
    stand.calls()
    last = client.get("/api/plugin/github/pull?number=7&number=8")
    assert (last.status_code, last.json()["number"], last.json()["reason"]) == (
        200,
        8,
        "not_cached",
    )
    for route in ("pull", "pull-markdown"):
        refused = client.get(f"/api/plugin/github/{route}?number=7&number=&part=body")
        assert (refused.status_code, refused.json()["code"]) == (400, "invalid_request")
    accepted = client.post(_REFRESH_ROUTE, content=b'{"number": null, "number": 8}', headers=_JSON)
    assert (
        accepted.status_code,
        accepted.json()["refresh"],
        accepted.json()["pull"]["number"],
    ) == (200, "not_cached", 8)
    refused = client.post(_REFRESH_ROUTE, content=b'{"number": 7, "number": null}', headers=_JSON)
    assert (refused.status_code, refused.json()["code"]) == (400, "invalid_request")
    assert stand.calls() == []


@pytest.mark.parametrize("metadata_first", [False, True])
def test_pull_record_publications_serialize_both_writer_orderings(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch, metadata_first: bool
) -> None:
    from threading import Event

    from metabrowser.builtin_plugins.github import pull_record
    from metabrowser.cache.locks import source_alias_lock

    shared = stand.refresh(7)
    assert shared.comparison is not None
    metadata = shared.model_copy(update={"comparison": None, "unavailable": {}})
    initial = metadata.model_copy(
        update={"pull": metadata.pull.model_copy(update={"title": "initial"})}
    )
    write_pull_record(stand.published.home, stand.published.slug, initial)
    listed = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    first_record = metadata if metadata_first else shared
    second_record = shared if metadata_first else metadata
    first_record = first_record.model_copy(
        update={"pull": first_record.pull.model_copy(update={"title": "first"})}
    )
    second_record = second_record.model_copy(
        update={"pull": second_record.pull.model_copy(update={"title": "second"})}
    )
    entered, release, second_validated = Event(), Event(), Event()
    real_upsert = pull_record.upsert_blob_meta
    serialize = pull_record.serialize_pull_record
    first_shas: set[str] = set()

    def delayed(db: Any, meta: Any) -> Any:
        if meta.blob_sha256 in first_shas:
            entered.set()
            assert release.wait(10)
        return real_upsert(db, meta)

    def validated(record: PullRecord) -> bytes:
        data = serialize(record)
        if record.pull.title == "first":
            first_shas.add(hashlib.sha256(data).hexdigest())
        if record.pull.title == "second":
            second_validated.set()
        return data

    monkeypatch.setattr(pull_record, "upsert_blob_meta", delayed)
    monkeypatch.setattr(pull_record, "serialize_pull_record", validated)

    async def run() -> None:
        first = asyncio.create_task(
            pulls._write(listed if metadata_first else stand.published, first_record)
        )  # pyright: ignore[reportPrivateUsage]
        second = None
        try:
            assert await held_until(entered, 5)
            # WAL BEGIN IMMEDIATE serializes writers without holding source_alias_lock.
            with source_alias_lock(stand.published.home, stand.published.slug, blocking=False):
                pass
            assert await asyncio.to_thread(stand.record, 7) == initial, "readers wait for no lock"
            second = asyncio.create_task(
                pulls._write(stand.published if metadata_first else listed, second_record)
            )  # pyright: ignore[reportPrivateUsage]
            assert await held_until(second_validated, 5)
            assert not second.done(), "the other canonical writer bypassed the WAL write lock"
            release.set()
            await asyncio.wait_for(first, 5)
            saved = await asyncio.wait_for(second, 5)
            assert saved.pull.title == "second"
            assert saved.comparison == shared.comparison
            assert "comparison" not in saved.unavailable
            assert await asyncio.to_thread(stand.record, 7) == saved
        finally:
            release.set()
            await first
            if second is not None:
                await second

    asyncio.run(run())


@pytest.mark.parametrize("metadata_only", [False, True])
def test_cancelled_pull_publication_does_not_write_after_its_lock_is_released(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch, metadata_only: bool
) -> None:
    import sqlite3
    from threading import Event

    from metabrowser.cache import local_sqlite

    original = stand.refresh(7)
    changed = original.model_copy(
        update={"pull": original.pull.model_copy(update={"title": "abandoned"})}
    )
    published = (
        ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
        if metadata_only
        else stand.published
    )
    entered = Event()
    real_sleep = local_sqlite._sleep_cancelable  # pyright: ignore[reportPrivateUsage]

    def waiting(seconds: float) -> None:
        entered.set()
        real_sleep(seconds)

    monkeypatch.setattr(local_sqlite, "_sleep_cancelable", waiting)
    catalog_path = stand.published.home / source_pulls_catalog(stand.published.slug)
    blocker = sqlite3.connect(catalog_path, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:

        async def cancel() -> None:
            job = asyncio.create_task(pulls._write(published, changed))  # pyright: ignore[reportPrivateUsage]
            assert await held_until(entered, 5)
            assert not job.done()
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(job, 5)
            assert await asyncio.to_thread(stand.record, 7) == original

        asyncio.run(cancel())
        blocker.execute("ROLLBACK")
    finally:
        blocker.close()
    assert stand.record(7) == original
    saved = asyncio.run(pulls._write(published, changed))  # pyright: ignore[reportPrivateUsage]
    assert saved.pull.title == "abandoned" and stand.record(7) == saved


def test_metadata_publication_refits_after_merge_and_preserves_record_on_stage_failure(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_record
    from metabrowser.cache import provider_blobs

    shared = stand.refresh(7)
    assert shared.comparison is not None
    unclaimed = stand.tmp_path / "unclaimed"
    with pytest.raises(FileNotFoundError, match="no source is published"):
        write_pull_record(unclaimed, stand.published.slug, shared)
    assert not unclaimed.exists()
    listed = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    limit = len(serialize_pull_record(shared)) + 1000
    monkeypatch.setattr(pull_record, "MAX_PULL_RECORD_BYTES", limit)
    # Consume the usual spare space to exercise merging at the exact byte budget.
    monkeypatch.setattr(pull_record, "_FLAG_SLACK_BYTES", 0)
    metadata = shared.model_copy(
        update={
            "comparison": None,
            "pull": shared.pull.model_copy(update={"body": "x" * MAX_BODY_BYTES}),
        }
    )
    merged = asyncio.run(pulls._write(listed, metadata))  # pyright: ignore[reportPrivateUsage]
    assert merged.comparison == shared.comparison
    assert merged.pull.body_truncated and len(serialize_pull_record(merged)) <= limit
    assert stand.record(7) == merged

    def refused(*_args: Any, **_kwargs: Any) -> Any:
        raise PermissionError("private path detail")

    monkeypatch.setattr(provider_blobs, "stage_blob", refused)
    with pytest.raises(PullDataError) as error:
        asyncio.run(pulls._write(listed, metadata))  # pyright: ignore[reportPrivateUsage]
    assert error.value.state == "cache_unwritable"
    assert str(error.value) == (
        "the record of pull request #7 could not be written to the cache: the file system "
        "refused it. To clear the GitHub cache of octo/demo, run `echo '{}' | "
        "metab api /api/plugin/github/cache-clear -C https://github.com/octo/demo --data -`, "
        "then retry"
    )
    assert "private path detail" not in str(error.value)
    assert stand.record(7) == merged


def test_author_and_merger_avatars_come_from_existing_detail_responses(stand: _Stand) -> None:
    answers = scenario(stand.origin)
    wanted = "https://avatars.githubusercontent.com/u/123?s=40"
    for entry in answers["api"].values():
        body = entry.get("body")
        records = body if isinstance(body, list) else [body]
        for item in records:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("user"), dict):
                item["user"]["avatar_url"] = "https://avatars.githubusercontent.com/u/123?v=4"
            if "merged_by" in item:
                item["merged_by"] = {
                    "login": "merger",
                    "avatar_url": "https://avatars.githubusercontent.com/in/456?size=100",
                }
    stand.answer(answers)
    record = stand.refresh(7)
    assert record.pull.author_avatar_url == wanted
    assert record.pull.merged_by_avatar_url == "https://avatars.githubusercontent.com/in/456?s=40"
    assert record.issue_comments and all(
        item.author_avatar_url == wanted for item in record.issue_comments
    )
    assert record.reviews and all(item.author_avatar_url == wanted for item in record.reviews)
    assert record.review_comments and all(
        item.author_avatar_url == wanted for item in record.review_comments
    )
    stand.calls()
    path = blob_path(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    assert path is not None
    old = json.loads(path.read_bytes())
    del old["projection_version"]
    actors = [old["pull"], *old["issue_comments"], *old["reviews"], *old["review_comments"]]
    for actor in actors:
        del actor["author_avatar_url"]
    del old["pull"]["merged_by_avatar_url"]
    old_path = put_raw_blob(
        stand.published.home,
        stand.published.slug,
        PULL_RECORD_BLOB_KIND,
        "7",
        json.dumps(old).encode("utf-8"),
    )
    old_bytes = old_path.read_bytes()
    cached = stand.record(7)
    assert isinstance(cached, PullRecord) and cached.projection_version == 0
    assert cached.pull.author_avatar_url is None and stand.calls() == []
    stand.answer({**answers, "api_failure": {"stderr": "HTTP 503: Service Unavailable"}})
    with pytest.raises(PullDataError):
        stand.refresh(7)
    assert old_path.read_bytes() == old_bytes
    stand.calls()
    stand.answer(answers)
    upgraded = stand.refresh(7)
    assert upgraded.projection_version == PULL_RECORD_PROJECTION
    assert upgraded.pull.author_avatar_url == wanted
    assert all(item.author_avatar_url == wanted for item in upgraded.issue_comments)
    # The pull request's own REST reads; the account check's ``user`` is conditional on
    # the account, not on a record, and its status is one GraphQL query, never conditional.
    sent = [
        call["args"]
        for call in stand.calls()
        if call["args"][0] == "api" and call["args"][-1] != "user" and "graphql" not in call["args"]
    ]
    assert sent and not any(arg.startswith("If-None-Match: ") for args in sent for arg in args)
    assert not any("users/" in str(args) for args in sent)
    warm = stand.refresh(7)
    assert warm.pull.author_avatar_url == wanted
    assert warm.projection_version == PULL_RECORD_PROJECTION
    reused = [
        call["args"]
        for call in stand.calls()
        if call["args"][0] == "api" and call["args"][-1] != "user" and "graphql" not in call["args"]
    ]
    assert len(reused) == len(sent) == 4
    assert all(any(arg.startswith("If-None-Match: ") for arg in args) for args in reused)


def test_a_record_of_bare_label_names_is_shown_neutral_until_its_refresh_colors_it(
    stand: _Stand,
) -> None:
    """A record of projection 1, as 0.12.0 and the builds since wrote it, names its labels.

    It is read as it is, each label without a color or a description, so its chips are
    neutral and nothing is asked of GitHub. Its next refresh asks for every part without an
    ETag, since a 304 would keep the names alone, and colors them.
    """

    stand.answer(scenario(stand.origin))
    record = stand.refresh(7)
    assert [label.model_dump() for label in record.pull.labels] == [
        {
            "name": "enhancement",
            "color": "2700af",
            "description": "A label's description is its chip's tooltip",
        }
    ]
    stand.calls()
    path = blob_path(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    assert path is not None
    old = json.loads(path.read_bytes())
    old["projection_version"] = 1
    old["pull"]["labels"] = ["enhancement"]
    put_raw_blob(
        stand.published.home,
        stand.published.slug,
        PULL_RECORD_BLOB_KIND,
        "7",
        json.dumps(old).encode("utf-8"),
    )
    cached = stand.record(7)
    assert isinstance(cached, PullRecord) and cached.projection_version == 1
    assert [label.model_dump() for label in cached.pull.labels] == [
        {"name": "enhancement", "color": None, "description": None}
    ]
    assert stand.calls() == []
    upgraded = stand.refresh(7)
    assert upgraded.projection_version == PULL_RECORD_PROJECTION
    assert upgraded.pull.labels == record.pull.labels
    # The pull request's own reads; the account check's ``user`` is conditional on the
    # account, not on a record.
    sent = [
        call["args"]
        for call in stand.calls()
        if call["args"][0] == "api" and call["args"][-1] != "user"
    ]
    assert sent and not any(arg.startswith("If-None-Match: ") for args in sent for arg in args)


def test_markdown_revision_tracks_content_not_refresh_metadata(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same-second changes invalidate HTML; warm reads reuse one parsed content digest."""
    from metabrowser.builtin_plugins.github import pull_route

    stand, client = pinned_pull
    stand.calls()
    pull_route._PARSED.clear()
    hashed: list[dict[str, Any]] = []
    digest = pull_route._record_revision

    def counting(dumped: dict[str, Any]) -> str:
        hashed.append(dumped)
        return digest(dumped)

    monkeypatch.setattr(pull_route, "_record_revision", counting)
    first = _read(client, 7).json()
    revision = first["record_revision"]
    assert isinstance(revision, str) and len(revision) == 64
    for _ in range(5):
        assert _read(client, 7).json()["record_revision"] == revision
    markdown = client.get(
        "/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"}
    ).json()
    assert markdown["record_revision"] == revision and len(hashed) == 1
    # Canonical ordering and all ownership/content fields are part of the identity.
    dumped = hashed[0]
    assert digest(dict(reversed(list(dumped.items())))) == revision
    for field, value in (
        ("reader", "gh:another-reader"),
        ("source", "https://github.com/o/r"),
        ("number", 8),
    ):
        assert digest({**dumped, field: value}) != revision
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    refreshed = record.model_copy(
        update={
            "fetched_at": (FETCHED_AT + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "etags": {**record.etags, "fixture": '"new-provider-tag"'},
        }
    )
    write_pull_record(stand.published.home, stand.published.slug, refreshed)
    same = _read(client, 7).json()
    assert same["fetched_at"] != first["fetched_at"]
    assert same["record_revision"] == revision and len(hashed) == 2
    newer = refreshed.model_copy(
        update={
            "pull": refreshed.pull.model_copy(update={"body": "Different text in the same second."})
        }
    )
    write_pull_record(stand.published.home, stand.published.slug, newer)
    changed = _read(client, 7).json()
    assert changed["fetched_at"] == same["fetched_at"]
    assert changed["record_revision"] != revision and len(hashed) == 3
    markdown = client.get(
        "/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"}
    ).json()
    assert markdown["record_revision"] == changed["record_revision"]
    assert "Different text in the same second." in markdown["html"]
    assert stand.calls() == []


def test_markdown_response_keeps_the_record_it_actually_rendered(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A replacement during rendering cannot pair old text with a newer revision."""
    from metabrowser.diff.markdown_projection_worker import InertRender, ProjectionWorker

    stand, client = pinned_pull
    first = _read(client, 7).json()
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    newer = record.model_copy(
        update={
            "pull": record.pull.model_copy(
                update={"body": "A replacement published while rendering."}
            )
        }
    )
    render = ProjectionWorker.render_inert
    replaced = False

    async def replace_during_render(
        worker: ProjectionWorker, request: InertRender
    ) -> dict[str, Any]:
        nonlocal replaced
        if not replaced:
            replaced = True
            assert request.source_text == record.pull.body
            await asyncio.to_thread(
                write_pull_record, stand.published.home, stand.published.slug, newer
            )
        return await render(worker, request)

    monkeypatch.setattr(ProjectionWorker, "render_inert", replace_during_render)
    old = client.get(
        "/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"}
    ).json()
    current = _read(client, 7).json()
    assert old["fetched_at"] == current["fetched_at"]
    assert old["record_revision"] == first["record_revision"] != current["record_revision"]
    assert "replacement published" not in old["html"]
    fresh = client.get(
        "/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"}
    ).json()
    assert fresh["record_revision"] == current["record_revision"]
    assert "A replacement published while rendering." in fresh["html"]


def test_a_text_past_the_render_deadline_is_refused_and_refused_again_at_once(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pull request text renders in the Markdown child; one past its deadline is refused.

    The answer is the one ``tests/dom/github-pull-text-refusal-session.js`` gives the page,
    from ``tests/fixtures/github-pull-text-refusal.json``, which this pins to the route.
    The refusal is kept by the text, so asking again renders nothing.
    """
    from metabrowser.diff import markdown_projection_worker as worker_module
    from metabrowser.diff.markdown_projection_worker import ProjectionWorker

    monkeypatch.setattr(worker_module, "_RENDER_DEADLINE_S", 0.2)
    exchanges: list[int] = []
    exchange = ProjectionWorker._exchange_render  # pyright: ignore[reportPrivateUsage]

    async def counted(
        self: ProjectionWorker, process: asyncio.subprocess.Process, frame: bytes
    ) -> object:
        exchanges.append(process.pid)
        return await exchange(self, process, frame)

    monkeypatch.setattr(ProjectionWorker, "_exchange_render", counted)
    stand, client = pinned_pull
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    slow = record.model_copy(update={"pull": record.pull.model_copy(update={"body": _SLOW_TEXT})})
    write_pull_record(stand.published.home, stand.published.slug, slow)
    params = {"number": 7, "part": "body"}
    refused = client.get("/api/plugin/github/pull-markdown", params=params)
    again = client.get("/api/plugin/github/pull-markdown", params=params)
    body: dict[str, Any] = refused.json()
    answer = {"status": refused.status_code, "body": body}
    assert answer == {
        "status": 422,
        "body": {
            "code": "render_deadline",
            "error": "Rendering took longer than 0.2 seconds, so it was stopped",
            "deadline_ms": 200,
            "remembered": False,
            "number": 7,
            "part": "body",
        },
    }
    assert (again.status_code, again.json()) == (422, {**body, "remembered": True})
    assert len(exchanges) == 1, "the kept refusal renders nothing"
    assert json.loads(REFUSED_TEXT_FIXTURE.read_text(encoding="utf-8")) == answer


def test_a_pull_read_starts_the_markdown_child_its_texts_will_need(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A served page's first read starts the child, so its first text does not wait for a
    start; a one-shot read, as `--api` makes, starts none (review A of #527, A16)."""
    from metabrowser.diff import markdown_projection_worker as worker_module
    from metabrowser.diff.markdown_projection_worker import shared_worker

    _stand, client = pinned_pull

    def starting() -> bool:
        worker = shared_worker()
        return worker._process is not None or worker._starting is not None  # pyright: ignore[reportPrivateUsage]

    # A worker no request has used yet: the one these reads reach, which the server's
    # lifespan stops as it ends.
    shared_worker.cache_clear()
    _read(client, 7)
    one_shot = starting()
    monkeypatch.setattr(worker_module._SERVING, "pages", True)  # pyright: ignore[reportPrivateUsage]
    _read(client, 7)
    assert one_shot is False
    assert starting() is True


def test_an_uncacheable_read_keeps_its_parsed_record_revision(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file appearing after the cache-key stat still answers a coherent parsed record."""
    from metabrowser.builtin_plugins.github import pull_route

    _stand, client = pinned_pull
    monkeypatch.setattr(pull_route, "_file_stamp", lambda *_args: None)
    core = _read(client, 7).json()
    markdown = client.get(
        "/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"}
    ).json()
    assert core["record"] is not None
    assert isinstance(core["record_revision"], str)
    assert markdown["record_revision"] == core["record_revision"]


def test_selected_core_wait_publishes_no_unread_parts(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _exercise_selected_core_wait(pinned_pull, monkeypatch)


def test_revoked_core_cannot_escape_an_already_captured_get_worker(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _exercise_selected_core_wait(pinned_pull, monkeypatch, revoke_in_thread=True)


@pytest.mark.parametrize("settlement", ["same_pin", "switch_pin"])
def test_selected_full_wait_returns_the_settled_conditional_read(
    pinned_pull: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    settlement: Literal["same_pin", "switch_pin"],
) -> None:
    _exercise_selected_core_wait(pinned_pull, monkeypatch, settle_in_get=settlement)


def test_h82_selected_publication_during_snapshot(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _exercise_selected_core_wait(pinned_pull, monkeypatch, settle_in_get="captured_snapshot")


@pytest.mark.parametrize(
    ("revoke_in_thread", "settle_in_get"),
    [(False, None), (True, None), (False, "same_pin"), (False, "switch_pin")],
    ids=["core", "revoked", "same_pin", "switch_pin"],
)
def test_a_selected_core_wait_and_its_settlement_run_on_one_worker_thread(
    pinned_pull_on_one_worker: tuple[_Stand, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    revoke_in_thread: bool,
    settle_in_get: Literal["same_pin", "switch_pin"] | None,
) -> None:
    """The selected-core scenarios answer while their three reads are held, on one thread.

    The hold is a read in flight, as GitHub's slow answer is, and nothing in the refresh,
    its ``wait_core`` request, or the reads that settle it may keep a worker thread while
    it waits for work that needs one. The production pool starts a thread for each job it
    has none idle for, so only CPython's miscount (``tests/loop_gate.py``) brings it to the
    state a one-thread pool is always in: every live thread busy, the next job queued.
    A hold kept in a worker thread then queues the request's own next step behind it, as
    ``asyncio.to_thread(release.wait)`` did in mb-xorh. The snapshot scenario keeps one
    worker in its captured read on purpose, so it is not run here.
    """

    assert ONE_WORKER_SCENARIO_S < CORE_HOLD_S, "a stuck scenario would end before it counts"
    release = threading.Event()
    failures: list[BaseException] = []

    def exercise() -> None:
        try:
            _exercise_selected_core_wait(
                pinned_pull_on_one_worker,
                monkeypatch,
                revoke_in_thread=revoke_in_thread,
                settle_in_get=settle_in_get,
                release=release,
            )
        except BaseException as exc:
            failures.append(exc)

    thread = threading.Thread(target=exercise, name="one-worker-scenario", daemon=True)
    thread.start()
    thread.join(ONE_WORKER_SCENARIO_S)
    stuck = thread.is_alive()
    # Open the holds either way, so a stuck scenario unwinds before the server stops.
    release.set()
    thread.join(ONE_WORKER_SCENARIO_S)
    assert not stuck, "a request waited on the one worker thread its own held reads kept"
    if failures:
        raise failures[0]


@pytest.mark.parametrize("when", ["before_preview", "after_preview"])
def test_selected_core_account_change_revokes_and_drains_without_publication(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    entered, release_stamp = threading.Event(), threading.Event()
    keep_stamp = pulls._keep_stamp

    def hold_stamp(*args: Any) -> None:
        entered.set()
        assert release_stamp.wait(5)
        keep_stamp(*args)

    monkeypatch.setattr(pulls, "_keep_stamp", hold_stamp)

    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        gate.viewer = "changed" if when == "before_preview" else READER
        gate.accounts = (READER,) if when == "before_preview" else (READER, "changed")
        held = ServedPull(stand.published, 7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        if when == "after_preview":
            await held.wait_for_core()
            assert held.core_preview is not None
            assert held.core_preview["reader"] == f"gh:{READER}"
            gate.release.set()
        try:
            assert await held_until(entered, 5)
            assert held.core_preview is None
        finally:
            release_stamp.set()
            await asyncio.wait_for(job, 5)
        assert held.core_preview is None
        assert held.last is not None and held.last["outcome"] == "account_changed"
        assert gate.started == gate.finished == (0 if when == "before_preview" else 3)
        assert gate.account_reads == (1 if when == "before_preview" else 2)
        assert stand.record(7) == "not_cached"

    asyncio.run(run())


def test_selected_core_is_revoked_when_the_source_observes_another_reader(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        repository = ServedPulls(stand.published)
        held = await repository.companion(7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        try:
            await held.wait_for_core()
            preview = held.core_preview
            assert preview is not None
            waiter = asyncio.create_task(held.wait_for_full(preview))
            await asyncio.sleep(0)
            repository.observe_reader(stand.published, "gh:another-reader")
            assert await asyncio.wait_for(waiter, timeout=2)
            assert held.core_preview is None and not job.done()
        finally:
            gate.release.set()
            await asyncio.wait_for(job, timeout=5)

    asyncio.run(run())


@pytest.mark.parametrize("end_wait", ["cancel", "rebind"])
def test_selected_full_wait_does_not_own_the_refresh(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch, end_wait: str
) -> None:
    from metabrowser.builtin_plugins.github import served_pull as served_module

    monkeypatch.setattr(served_module, "FULL_WAIT_TIMEOUT_S", 5)

    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        held = ServedPull(stand.published, 7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        try:
            await held.wait_for_core()
            preview = held.core_preview
            assert preview is not None
            waiter = asyncio.create_task(held.wait_for_full(preview))
            await asyncio.sleep(0)
            assert held._full_waiter is not None
            assert not await held.wait_for_full(preview)
            if end_wait == "cancel":
                waiter.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await waiter
                assert held.core_preview is preview
            else:
                held.bind(replace(stand.published, store_id="rebound-store"))
                assert await asyncio.wait_for(waiter, 1)
                assert held.core_preview is None
            assert held._full_waiter is None and not job.done()
        finally:
            gate.release.set()
            await asyncio.wait_for(job, 5)

    asyncio.run(run())


def test_selected_core_does_not_add_auth_or_replace_an_existing_full_record(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = stand.refresh(7)
    held = served_pull(stand.published, 7)

    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        await gate.parts_started.wait()
        await held.wait_for_core()
        assert not job.done()
        assert held.core_preview is None
        assert stand.record(7) == original
        gate.release.set()
        await asyncio.wait_for(job, 5)
        assert gate.account_reads == 2
        assert held.last is not None and held.last["outcome"] == "succeeded"

    asyncio.run(run())


def test_selected_core_head_retry_removes_the_old_attempt_before_the_next_core(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        gate.second_core, gate.release_second = asyncio.Event(), asyncio.Event()
        gate.release.set()
        held = ServedPull(stand.published, 7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        await asyncio.wait_for(gate.second_core.wait(), 5)
        assert held.core_preview is None
        assert stand.record(7) == "not_cached"
        gate.release_second.set()
        await asyncio.wait_for(job, 5)
        assert gate.core_reads == 2 and gate.account_reads == 4
        assert held.core_preview is None
        assert held.last is not None and held.last["outcome"] == "succeeded"
        final = stand.record(7)
        assert isinstance(final, PullRecord) and final.pull.head.sha == stand.origin["fork_head"]

    asyncio.run(run())


def test_selected_core_binding_change_rejects_an_inflight_viewer_checked_core(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        gate.release_core = asyncio.Event()
        held = ServedPull(stand.published, 7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        await asyncio.wait_for(gate.core_started.wait(), 5)
        held.bind(replace(stand.published, store_id="rebound-store"))
        gate.release_core.set()
        await asyncio.wait_for(gate.parts_started.wait(), 5)
        assert held.core_preview is None
        gate.release.set()
        await asyncio.wait_for(job, 5)
        assert held.core_preview is None

    asyncio.run(run())


@pytest.mark.parametrize("finish", ["cancel_waiter", "timeout_waiter", "cancel_job"])
def test_selected_core_wait_owns_no_producer_and_has_one_lease(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch, finish: str
) -> None:
    from metabrowser.builtin_plugins.github import served_pull as served_module

    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        gate.release_core = asyncio.Event()
        held = ServedPull(stand.published, 7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        await asyncio.wait_for(gate.core_started.wait(), 5)
        waiter = asyncio.create_task(held.wait_for_core())
        await asyncio.sleep(0)
        assert held._core_waiter
        await held.wait_for_core()
        assert not waiter.done() and not job.done()
        if finish == "timeout_waiter":
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            monkeypatch.setattr(served_module, "CORE_WAIT_TIMEOUT_S", 0)
            await held.wait_for_core()
            assert not held._core_waiter and not job.done()
        elif finish == "cancel_waiter":
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            assert not held._core_waiter and not job.done()
        else:
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job
            await waiter
            assert gate.finished == gate.started == 0
            assert held.core_preview is None and stand.record(7) == "not_cached"
            return
        gate.release_core.set()
        gate.release.set()
        await asyncio.wait_for(job, 5)
        assert held.last is not None and held.last["outcome"] == "succeeded"

    asyncio.run(run())


def test_selected_checkout_core_has_no_store_or_git_acquisition(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:

    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")

    async def forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("metadata-only checkout acquired or fetched Git")

    monkeypatch.setattr(pulls, "fetch_pull_head", forbidden)
    monkeypatch.setattr(pulls, "_with_comparison", forbidden)

    async def run() -> None:
        gate = _core_gate(stand, monkeypatch)
        held = ServedPull(repository, 7)
        held.request_core_preview()
        job = asyncio.create_task(held.refresh({"record"}))
        await held.wait_for_core()
        assert held.core_preview is not None
        assert held.core_preview["comparison_state"] == "no_store"
        held.bind(stand.published)
        assert held.core_preview is None
        gate.release.set()
        await asyncio.wait_for(job, 5)
        assert held.core_preview is None
        record = stand.record(7)
        assert isinstance(record, PullRecord) and record.unavailable["comparison"] == "no_store"

    asyncio.run(run())


@pytest.mark.parametrize(
    "extra",
    [
        {"wait_core": "yes", "retry": True},
        {"wait_core": True},
        {"wait_core": True, "retry": True, "comparison": True},
        {"wait_core": True, "retry": True, "recovery": {"base": "a" * 40, "head": "b" * 40}},
    ],
)
def test_core_wait_request_requires_only_a_selected_metadata_retry(extra: dict[str, Any]) -> None:
    from metabrowser.builtin_plugins.github.pull_route import PullRequestError, refresh_request

    with pytest.raises(PullRequestError, match="wait_core"):
        refresh_request({"number": 7, **extra})


@pytest.mark.parametrize("number", [7, 8, 9, 10])
def test_h80_graph_core_keeps_the_complete_validated_rest_model(stand: _Stand, number: int) -> None:
    rest = scenario(stand.origin)["api"][f"repos/octo/demo/pulls/{number}"]["body"]
    answer = _h80_graph_answer(rest)
    assert pulls._graph_pull(answer["repository"]["pull"], number) == pulls._pull(rest, number)
