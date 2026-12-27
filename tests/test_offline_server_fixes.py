"""Focused invariant tests for server core offline fixes (R3, R4, R5, R12, R20, R34, R35)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import stat
import subprocess
from collections import deque
from collections.abc import AsyncGenerator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from starlette.testclient import TestClient

import metabrowser.events_route as evroute
from metabrowser import paths_safe
from metabrowser.builtin_plugins.github import (
    activity as github_activity,
)
from metabrowser.builtin_plugins.github import (
    gh,
    pull_catalog,
    pull_list,
    pull_list_route,
    pull_prefetch,
    pulls,
)
from metabrowser.builtin_plugins.github.activity import (
    ActivitySnapshot,
    GithubActivityUpdateSource,
    IssuesUpdateSource,
    PullRequestsUpdateSource,
    _SharedUpdatesSnapshot,
    read_activity_snapshot,
)
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_PROJECTION,
    CATALOG_SCHEMA,
    catalog_heads,
    catalog_search,
    clear_warm_overlay,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.cache import acquire, pull_refs
from metabrowser.cache import update as update_module
from metabrowser.cache.acquire import acquire_source
from metabrowser.cache.lender import LenderGoneError, attach_lender, read_store_lender
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.origin import REMOTE_PROBE_TIMEOUT_S
from metabrowser.cache.pull_refs import PullRefError, fetch_into_store
from metabrowser.cache.update import RefreshOutcome, update_store
from metabrowser.cache.urls import GitSource, classify_root_argument
from metabrowser.events_route import api_index_progress
from metabrowser.git import process as git_process
from metabrowser.git import repo as git_repo
from metabrowser.git.history import clear_kept_scopes
from metabrowser.git.process import GitCommandError, GitTimeoutError, detect_git_version
from metabrowser.git.ref_state import clear_ref_state_cache
from metabrowser.git.route_memo import GIT_ANSWERS
from metabrowser.server import app
from metabrowser.source import reset_source_session
from metabrowser.updates import routes as updates_routes
from metabrowser.updates.models import SourceCoverage, UpdatesScope, UpdatesWindow
from metabrowser.updates.registry import (
    UpdateSourceRequest,
    UpdateSourceResult,
    clear_registered_update_sources,
    register_update_source,
)
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.fault_injector import fault_injection
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    Origin,
    account,
    head_item,
    install_fake_gh,
    make_released_catalog,
    make_v3_catalog,
    make_v4_catalog,
    make_v5_catalog,
    scenario,
    seed_catalog,
)
from tests.inventory_harness import inventory_harness
from tests.required_tools import needs_git, require_git
from tests.test_cache_acquire import _file_source, _git, _git_env

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache and fake gh require POSIX"),
]

NOW = datetime(2026, 9, 17, 12, 0, tzinfo=UTC)
STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")
SOURCE = FixtureSource("https", CANONICAL)
HTTPS_ORIGIN = "https://github.com/octo/demo.git"


def _fingerprint(directory: Path) -> set[tuple[str, int, bytes, int]]:
    return {
        (
            path.relative_to(directory).as_posix(),
            stat.S_IMODE(path.stat().st_mode),
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in directory.rglob("*")
        if path.is_file()
    }


def _rev_parse(repo_dir: Path, rev: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo_dir), "rev-parse", "--verify", rev],
        check=True,
        capture_output=True,
        text=True,
        env=_git_env(repo_dir),
    ).stdout.strip()


def _build_local_origin_and_checkout(
    tmp_path: Path, *, shallow: bool = False
) -> tuple[Path, Path, str]:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "README.md").write_text("one\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "first")
    (work / "second.txt").write_text("two\n", encoding="utf-8")
    _git(work, "add", "second.txt")
    _git(work, "commit", "-qm", "second")
    origin = tmp_path / "origin.git"
    _git(work, "clone", "-q", "--bare", "--template=", "--", str(work), str(origin))
    checkout = tmp_path / "checkout"
    clone_args = ["clone", "-q"]
    if shallow:
        clone_args.append("--depth=1")
    clone_args.extend([f"file://{origin.resolve()}", str(checkout)])
    _git(tmp_path, *clone_args)
    return origin, checkout, _rev_parse(work, "HEAD")


def _patch_acquisition_git(monkeypatch: pytest.MonkeyPatch) -> None:
    require_git()
    version, raw = detect_git_version()
    if version is None:
        pytest.fail(f"the installed Git's version is unparseable: {raw!r}")
    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", lambda: version)
    monkeypatch.setattr("metabrowser.cache.update.require_acquisition_git", lambda: version)


def _write_dangling_ref(git_dir: Path, ref_name: str, missing_oid: str) -> None:
    ref_path = git_dir / ref_name
    ref_path.parent.mkdir(parents=True, exist_ok=True)
    ref_path.write_text(missing_oid + "\n", encoding="utf-8")


# ── R3: gh_account offline fails immediately without gh auth status ───────────


def test_r3_gh_account_offline_fails_immediately_without_auth_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    gh.forget_account()
    for name, value in install_fake_gh(tmp_path, scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)

    with fault_injection(monkeypatch) as injector:
        assert asyncio.run(gh.gh_account()) == READER
        online_calls = injector.take_calls("gh")
        assert [c.command for c in online_calls] == ["api"]

        # Offline network failure raises immediately without spawning gh auth status.
        injector.offline("dns_failed")
        with pytest.raises(gh.GhError) as offline_exc:
            asyncio.run(gh.gh_account())
        assert offline_exc.value.state == "network_error"
        offline_calls = injector.take_calls("gh")
        assert [c.command for c in offline_calls] == ["api"]

        # Blackhole timeout also fails after a single api user attempt.
        injector.blackhole(delay_s=0.05)
        with pytest.raises(gh.GhError) as timeout_exc:
            asyncio.run(gh.gh_account())
        assert timeout_exc.value.state == "network_error"
        timeout_calls = injector.take_calls("gh")
        assert [c.command for c in timeout_calls] == ["api"]

        # Signed-out (not_logged_in) STILL falls back to gh auth status for the remediation hint.
        injector.online()
        signed_out = {**scenario(pull_origin), "auth": {"stdout": '{"hosts":{}}\n', "exit": 0}}
        for name, value in install_fake_gh(tmp_path, signed_out).items():
            monkeypatch.setenv(name, value)
        with pytest.raises(gh.GhError) as auth_exc:
            asyncio.run(gh.gh_account())
        assert auth_exc.value.state == "not_logged_in"
        signed_out_calls = injector.take_calls("gh")
        assert [c.command for c in signed_out_calls] == ["api", "auth status"]
        assert account(READER)["exit"] == 0


# ── R4: https fetch network failures skip remote prune; prune uses timeout ────


def test_r4_https_fetch_network_failure_skips_remote_prune_and_prune_uses_probe_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_acquisition_git(monkeypatch)
    origin, _checkout, head_oid = _build_local_origin_and_checkout(tmp_path)
    published = asyncio.run(acquire_source(_file_source(origin), home=tmp_path / "home"))

    # Part 1: classified https fetch failure skips git remote prune completely.
    with fault_injection(monkeypatch) as injector:
        real_run_git = git_process._run_git  # pyright: ignore[reportPrivateUsage]

        async def ls_remote_ok_then_offline_fetch(args: list[str], **kwargs: Any) -> bytes:
            if "ls-remote" in args:
                return f"ref: refs/heads/main\tHEAD\n{head_oid}\tHEAD\n".encode("ascii")
            return await real_run_git(args, **kwargs)

        injector.offline("connection_reset")
        monkeypatch.setattr(update_module, "run_git", ls_remote_ok_then_offline_fetch)
        result = asyncio.run(
            update_store(published.home, published.store_key, remote_url=HTTPS_ORIGIN)
        )
        assert result.outcome is RefreshOutcome.connection_interrupted
        git_calls = injector.take_calls("git")
        assert [c.command for c in git_calls] == ["fetch"]
        assert all(c.command != "remote" for c in git_calls)

    # Part 2: unclassified ref-clash on https DOES run mirror_prune_args with REMOTE_PROBE_TIMEOUT_S.
    seen_prune_timeouts: list[float | None] = []
    fetch_attempts = 0

    async def clash_then_succeed(args: list[str], **kwargs: Any) -> bytes:
        nonlocal fetch_attempts
        if "ls-remote" in args:
            return f"ref: refs/heads/main\tHEAD\n{head_oid}\tHEAD\n".encode("ascii")
        if "remote" in args and "prune" in args:
            seen_prune_timeouts.append(kwargs.get("timeout_s"))
            return b""
        if "fetch" in args:
            fetch_attempts += 1
            if fetch_attempts == 1:
                raise GitCommandError(args, 1, "error: cannot lock ref 'refs/remotes/origin/side'")
            return b""
        return await git_process.run_git(args, **kwargs)

    monkeypatch.setattr(update_module, "run_git", clash_then_succeed)
    recovered = asyncio.run(
        update_store(published.home, published.store_key, remote_url=HTTPS_ORIGIN)
    )
    assert recovered.outcome is RefreshOutcome.succeeded
    assert fetch_attempts == 2
    assert seen_prune_timeouts == [REMOTE_PROBE_TIMEOUT_S]


# ── R5: offline update_store & fetch_into_store never mutate overlay stores ───


def test_r5_update_store_offline_preserves_overlay_dangling_refs_and_shallow_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_acquisition_git(monkeypatch)
    origin, checkout, head_oid = _build_local_origin_and_checkout(tmp_path)
    published = asyncio.run(
        acquire_source(_file_source(origin), home=tmp_path / "home", checkout=checkout)
    )
    assert read_store_lender(published.home, published.store_key) is not None

    # Create an owned shallow boundary (while checkout has none) and a dangling ref.
    owned_shallow = published.git_dir / "shallow"
    owned_shallow.unlink(missing_ok=True)
    owned_shallow.write_text(head_oid + "\n", encoding="utf-8")
    dangling_ref = "refs/pull/42/head"
    _write_dangling_ref(published.git_dir, dangling_ref, "f" * 40)

    with fault_injection(monkeypatch) as injector:
        injector.offline("dns_failed")
        result = asyncio.run(
            update_store(published.home, published.store_key, remote_url=HTTPS_ORIGIN)
        )
        assert result.outcome is RefreshOutcome.network_unreachable
        assert result.swept == ()
        git_calls = injector.take_calls("git")
        assert [c.command for c in git_calls] == ["ls-remote"]
        # Both the owned shallow boundary and dangling ref stayed completely intact.
        assert owned_shallow.is_file() and not owned_shallow.is_symlink()
        assert (published.git_dir / dangling_ref).is_file()

        # Lender check still runs BEFORE ls-remote so a missing checkout returns lender_missing
        # immediately with zero network spawns.
        moved = tmp_path / "checkout-moved"
        checkout.rename(moved)
        try:
            missing = asyncio.run(
                update_store(published.home, published.store_key, remote_url=HTTPS_ORIGIN)
            )
            assert missing.outcome is RefreshOutcome.lender_missing
            injector.assert_zero_spawns("git")
        finally:
            moved.rename(checkout)


def test_r5_fetch_into_store_offline_preserves_overlay_dangling_refs_and_shallow_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_acquisition_git(monkeypatch)
    origin, checkout, _head_oid = _build_local_origin_and_checkout(tmp_path, shallow=True)
    published = asyncio.run(
        acquire_source(_file_source(origin), home=tmp_path / "home", checkout=checkout)
    )
    lender = read_store_lender(published.home, published.store_key)
    assert lender is not None
    attach_lender(published.git_dir, lender)
    boundary = published.git_dir / "shallow"
    assert boundary.is_symlink()
    dangling_ref = "refs/pull/99/head"
    _write_dangling_ref(published.git_dir, dangling_ref, "e" * 40)

    https_source = classify_root_argument(CANONICAL)
    assert isinstance(https_source, GitSource)
    https_published = replace(published, source=https_source)
    monkeypatch.setattr(acquire, "remote_url_for", lambda _src: HTTPS_ORIGIN)

    with fault_injection(monkeypatch) as injector:
        injector.offline("dns_failed")
        with pytest.raises(PullRefError) as err:
            asyncio.run(
                pull_refs._fetch(  # pyright: ignore[reportPrivateUsage]
                    https_published,
                    ["+refs/pull/7/head:refs/pull/7/head"],
                    deepen=2,
                )
            )
        assert err.value.state == "network_error"
        git_calls = injector.take_calls("git")
        assert [c.command for c in git_calls] == ["ls-remote"]
        # Dynamic shallow symlink and dangling ref stayed intact.
        assert boundary.is_symlink()
        assert (published.git_dir / dangling_ref).is_file()

        # Lender check still runs before ls-remote and raises LenderGoneError with zero spawns.
        moved = tmp_path / "shallow-checkout-moved"
        checkout.rename(moved)
        try:
            with pytest.raises(LenderGoneError):
                asyncio.run(
                    fetch_into_store(
                        https_published,
                        ["+refs/pull/7/head:refs/pull/7/head"],
                        deepen=2,
                    )
                )
            injector.assert_zero_spawns("git")
        finally:
            moved.rename(checkout)


def test_r5_fetch_into_store_skips_ls_remote_when_no_mutation_pending_and_guards_file_deepen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_acquisition_git(monkeypatch)
    origin, checkout, head_oid = _build_local_origin_and_checkout(tmp_path)
    published = asyncio.run(
        acquire_source(_file_source(origin), home=tmp_path / "home", checkout=checkout)
    )
    assert read_store_lender(published.home, published.store_key) is not None

    # 1. Healthy online overlay store with deepen=None, no dangling refs, and no stale boundary
    #    must NOT run an extra ls-remote before git fetch.
    seen_commands: list[str] = []
    real_run_git = git_process.run_git

    async def spy_run_git(args: list[str], **kwargs: Any) -> bytes:
        for verb in ("ls-remote", "fetch"):
            if verb in args:
                seen_commands.append(verb)
                break
        return await real_run_git(args, **kwargs)

    monkeypatch.setattr(pull_refs, "run_git", spy_run_git)
    asyncio.run(
        fetch_into_store(
            published,
            ["+refs/heads/main:refs/remotes/upstream/main"],
            deepen=None,
        )
    )
    assert seen_commands == ["fetch"]

    # 2. Even on https:// origins, a clean overlay with deepen=None skips ls-remote and calls
    #    only git fetch.
    https_source = classify_root_argument(CANONICAL)
    assert isinstance(https_source, GitSource)
    https_published = replace(published, source=https_source)
    real_remote_url_for = acquire.remote_url_for
    monkeypatch.setattr(acquire, "remote_url_for", lambda _src: HTTPS_ORIGIN)
    with fault_injection(monkeypatch) as injector:
        injector.offline("dns_failed")
        with pytest.raises(PullRefError) as offline_clean:
            asyncio.run(
                pull_refs._fetch(  # pyright: ignore[reportPrivateUsage]
                    https_published,
                    ["+refs/pull/7/head:refs/pull/7/head"],
                    deepen=None,
                )
            )
        assert offline_clean.value.state == "network_error"
        assert [c.command for c in injector.take_calls("git")] == ["fetch"]

        # 3. Overlay with a stale owned boundary (even with deepen=None) DOES probe ls-remote
        #    before dropping the boundary, so offline leaves the boundary untouched.
        owned_shallow = published.git_dir / "shallow"
        owned_shallow.unlink(missing_ok=True)
        owned_shallow.write_text(head_oid + "\n", encoding="utf-8")
        with pytest.raises(PullRefError) as offline_stale:
            asyncio.run(
                pull_refs._fetch(  # pyright: ignore[reportPrivateUsage]
                    https_published,
                    ["+refs/pull/7/head:refs/pull/7/head"],
                    deepen=None,
                )
            )
        assert offline_stale.value.state == "network_error"
        assert [c.command for c in injector.take_calls("git")] == ["ls-remote"]
        assert owned_shallow.is_file() and not owned_shallow.is_symlink()

    # 4. Unreachable file:// origin with deepen=2 on a shallow overlay store probes ls-remote
    #    before own_boundary() and preserves the dynamic shallow symlink.
    monkeypatch.setattr(acquire, "remote_url_for", real_remote_url_for)
    shallow_dir = tmp_path / "shallow-case"
    shallow_dir.mkdir()
    s_origin, s_checkout, _s_head = _build_local_origin_and_checkout(shallow_dir, shallow=True)
    s_published = asyncio.run(
        acquire_source(_file_source(s_origin), home=shallow_dir / "home", checkout=s_checkout)
    )
    s_lender = read_store_lender(s_published.home, s_published.store_key)
    assert s_lender is not None
    attach_lender(s_published.git_dir, s_lender)
    s_boundary = s_published.git_dir / "shallow"
    assert s_boundary.is_symlink()

    seen_commands.clear()
    moved_origin = shallow_dir / "origin-gone.git"
    s_origin.rename(moved_origin)
    try:
        with pytest.raises(PullRefError):
            asyncio.run(
                pull_refs._fetch(  # pyright: ignore[reportPrivateUsage]
                    s_published,
                    ["+refs/heads/main:refs/remotes/upstream/main"],
                    deepen=2,
                )
            )
        assert seen_commands == ["ls-remote"]
        assert s_boundary.is_symlink()
    finally:
        moved_origin.rename(s_origin)


# ── R12: prefetch stops on github_unavailable, keeps local lists, offline guard


@pytest.mark.parametrize(
    ("outcome", "keeps_local"),
    [
        ("failed:github_unavailable", True),
        ("failed:network_error", True),
        ("failed:rate_limited", True),
        ("deferred:self_ceiling", True),
        ("failed:unexpected", False),
        ("preempted", False),
    ],
)
def test_r12_after_keeps_local_lists_on_upstream_stops_and_drops_on_unexpected_or_preempted(
    outcome: str, keeps_local: bool
) -> None:
    assert "failed:github_unavailable" in pull_prefetch._STOPS  # pyright: ignore[reportPrivateUsage]
    lane = pull_prefetch.Lane(
        queue=deque(
            [
                pull_prefetch.Item("files", 1),
                pull_prefetch.Item("record", 2),
                pull_prefetch.Item("files", 3),
            ]
        ),
        local_ready={1},
    )
    pull_prefetch._after(lane, pull_prefetch.Item("record", 9), outcome)  # pyright: ignore[reportPrivateUsage]
    remaining = [(item.kind, item.number) for item in lane.queue]
    assert remaining == ([("files", 1)] if keeps_local else [])


@pytest.mark.parametrize(
    "fetch_exc",
    [
        PullRefError("network_error", "Git could not reach the origin"),
        GitTimeoutError("git fetch timed out"),
    ],
)
def test_r12_offline_fetch_prepares_held_open_pulls_with_store_timestamp_and_drops_unheld(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fetch_exc: Exception
) -> None:
    stored_at = NOW - timedelta(hours=2)
    stored_stamp = utc_stamp(stored_at)
    monkeypatch.setattr(pulls, "utc_now", lambda: NOW)
    monkeypatch.setattr(
        "metabrowser.cache.acquire.store_last_fetch_at", lambda _published: stored_stamp
    )

    heads = {
        1: ("1" * 40, "main", None),  # open, head held in store
        2: ("2" * 40, "main", None),  # open, head NOT held in store
    }
    held_commits = {"1" * 40}
    fetch_calls = 0

    async def commits_present(_published: Any, shas: list[str]) -> set[str]:
        return held_commits & set(shas)

    async def failing_fetch(_published: Any, _numbers: list[int], **_kwargs: Any) -> None:
        nonlocal fetch_calls
        fetch_calls += 1
        raise fetch_exc

    async def branch_endpoints(_published: Any, *, head: str, base_branch: str) -> Any:
        assert base_branch == "main"
        return SimpleNamespace(base="a" * 40, head=head)

    monkeypatch.setattr(pull_refs, "commits_present", commits_present)
    monkeypatch.setattr(pull_refs, "fetch_pull_heads", failing_fetch)
    monkeypatch.setattr(pull_refs, "branch_endpoints", branch_endpoints)
    monkeypatch.setattr(pull_prefetch, "_listable_heads", lambda *_: (heads, set[int]()))

    @contextlib.asynccontextmanager
    async def store_turn(_cancel: Any) -> AsyncGenerator[None]:
        yield

    host: Any = SimpleNamespace(
        store_turn=store_turn,
        pulls=SimpleNamespace(published=SimpleNamespace(git_dir=tmp_path)),
    )
    lane = pull_prefetch.Lane(
        queue=deque(
            [
                pull_prefetch.Item("files", 1),
                pull_prefetch.Item("files", 2),
                pull_prefetch.Item("record", 3),
            ]
        )
    )

    asyncio.run(pull_prefetch._prepare_lists(host, lane))  # pyright: ignore[reportPrivateUsage]
    assert fetch_calls == 1
    # Locally held open pull request is prepared using the store's real fetch timestamp (never NOW).
    assert 1 in lane.local_ready
    assert lane.prepared[1] is not None
    assert lane.settled[1][1] == stored_at
    assert pull_prefetch._still_settled(lane.settled, {1}, NOW) == {}  # pyright: ignore[reportPrivateUsage]
    # Unheld pull request is dropped from queue so it does NOT fall through to a doomed GitHub REST call.
    assert [(item.kind, item.number) for item in lane.queue] == [("files", 1), ("record", 3)]

    # A second ask while heads_held_until is active stays offline-safe with zero extra fetches.
    lane.prepared.clear()
    lane.local_ready.clear()
    lane.queue = deque([pull_prefetch.Item("files", 1), pull_prefetch.Item("files", 2)])
    asyncio.run(pull_prefetch._prepare_lists(host, lane))  # pyright: ignore[reportPrivateUsage]
    assert fetch_calls == 1
    assert 1 in lane.local_ready
    assert [(item.kind, item.number) for item in lane.queue] == [("files", 1)]


# ── R20: /api/index/progress returns 304 within active bucket ─────────────────


def test_r20_api_index_progress_304_with_etag_headers_while_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.txt").write_text("hi\n", encoding="utf-8")
    bucket_size = evroute.INDEX_PROGRESS_UPDATE_FILES

    class _FakeReq:
        def __init__(self, app_obj: Any, headers: dict[str, str] | None = None) -> None:
            self.app = app_obj
            self.headers = {k.lower(): v for k, v in (headers or {}).items()}
            self.query_params: dict[str, str] = {}

    async def _run() -> None:
        current = evroute.IndexProgressEnvelope(
            status="scanning",
            indexed_files=1,
            max_files=500,
            truncated=False,
            complete=False,
            active=True,
            provider="python",
            contract="v1",
        )

        async def fake_read(_runtime: Any) -> tuple[evroute.IndexProgressEnvelope, str]:
            return current, "sess-r20"

        monkeypatch.setattr(evroute, "_read_index_progress", fake_read)
        async with inventory_harness(tmp_path) as harness:
            r1 = await api_index_progress(cast(Any, _FakeReq(harness.app)))
            assert r1.status_code == 200
            etag1 = r1.headers["etag"]

            # Still in bucket 0 -> 304 with etag_headers (ETag + Cache-Control).
            current = evroute.IndexProgressEnvelope(
                status="scanning",
                indexed_files=bucket_size - 1,
                max_files=500,
                truncated=False,
                complete=False,
                active=True,
                provider="python",
                contract="v1",
            )
            r2 = await api_index_progress(
                cast(Any, _FakeReq(harness.app, {"If-None-Match": etag1}))
            )
            assert r2.status_code == 304
            assert r2.headers["etag"] == etag1
            assert r2.headers["cache-control"] == "no-cache"

            # Bucket advances -> 200 with a new ETag.
            current = evroute.IndexProgressEnvelope(
                status="scanning",
                indexed_files=bucket_size,
                max_files=500,
                truncated=False,
                complete=False,
                active=True,
                provider="python",
                contract="v1",
            )
            r3 = await api_index_progress(
                cast(Any, _FakeReq(harness.app, {"If-None-Match": etag1}))
            )
            assert r3.status_code == 200
            assert r3.headers["etag"] != etag1

    asyncio.run(_run())


# ── R34: /api/updates memoizes stamped failures, skips transient ones ─────────


def test_r34_updates_memoizes_stamped_failures_and_skips_transient_or_degraded_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clear_registered_update_sources()
    GIT_ANSWERS.clear()
    clear_ref_state_cache()
    clear_kept_scopes()
    git_repo.clear_repo_cache()
    reset_source_session()
    try:
        repo = tmp_path / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "README.md").write_text("demo\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        _git(repo, "commit", "-qm", "initial")
        paths_safe._set_root_dir(repo)  # pyright: ignore[reportPrivateUsage]

        compose_calls = 0
        real_compose = updates_routes.compose_updates

        async def counted_compose(*args: Any, **kwargs: Any) -> Any:
            nonlocal compose_calls
            compose_calls += 1
            return await real_compose(*args, **kwargs)

        monkeypatch.setattr(updates_routes, "compose_updates", counted_compose)

        token_box = ["stamp:network_error:1"]

        class _StampedFailureSource:
            @property
            def id(self) -> str:
                return "stamped-failure"

            @property
            def kinds(self) -> frozenset[str]:
                return frozenset({"release"})

            async def cache_token(self, query: UpdateSourceRequest) -> str | None:
                del query
                return token_box[0]

            async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
                del query
                return UpdateSourceResult(
                    coverage=SourceCoverage(id=self.id, state="failed", reason="network_error"),
                    token=token_box[0],
                    memoizable=True,
                )

        register_update_source(_StampedFailureSource())
        client = TestClient(app)
        now_s = 1_735_689_600

        # 1. Stamped failure (memoizable=True) IS memoized across repeat 200 and 304,
        #    and ?sync=1 parsing stays intact.
        r1 = client.get("/api/updates", params={"window": "30d", "sync": "1", "now": str(now_s)})
        assert r1.status_code == 200
        assert compose_calls == 1
        etag1 = r1.headers["ETag"]

        r2 = client.get(
            "/api/updates",
            params={"window": "30d", "sync": "1", "now": str(now_s)},
            headers={"If-None-Match": etag1},
        )
        assert r2.status_code == 304
        assert compose_calls == 1

        # Token change immediately invalidates the memo.
        token_box[0] = "stamp:recovered:2"
        r3 = client.get(
            "/api/updates",
            params={"window": "30d", "sync": "1", "now": str(now_s)},
            headers={"If-None-Match": etag1},
        )
        assert r3.status_code == 200
        assert compose_calls == 2

        # 2. A source raising an exception sets memoizable=False -> never memoized.
        class _ExplodingSource:
            @property
            def id(self) -> str:
                return "exploding-source"

            @property
            def kinds(self) -> frozenset[str]:
                return frozenset({"comment"})

            async def cache_token(self, query: UpdateSourceRequest) -> str | None:
                del query
                return "const"

            async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
                del query
                raise RuntimeError("transient read failure")

        register_update_source(_ExplodingSource())
        assert (
            client.get("/api/updates", params={"window": "30d", "now": str(now_s)}).status_code
            == 200
        )
        assert (
            client.get("/api/updates", params={"window": "30d", "now": str(now_s)}).status_code
            == 200
        )
        assert compose_calls == 4

        # 3. Direct check on UpdateSourceResult default-by-construction,
        #    PullRequestsUpdateSource (pulls_degraded -> memoizable=False),
        #    IssuesUpdateSource (issues_degraded -> memoizable=False),
        #    and GithubActivityUpdateSource (stamped failure -> memoizable=True).
        assert (
            UpdateSourceResult(
                coverage=SourceCoverage(id="any-source", state="failed", reason="query_interrupted")
            ).memoizable
            is False
        )
        assert (
            UpdateSourceResult(coverage=SourceCoverage(id="any-source", state="ready")).memoizable
            is True
        )

        home = tmp_path / "home"
        build_empty_home(home)
        _stage_and_publish_source(home, SOURCE, opened=False)
        listed_repo = ListedRepository(home, SOURCE.slug, "octo", "demo")
        shared = _SharedUpdatesSnapshot(listed_repo)
        base_snap = read_activity_snapshot(
            listed_repo,
            since_s=None,
            include_open_health=False,
            include_contributors=True,
        )
        degraded_snap = replace(base_snap, pulls_degraded=True, issues_degraded=True)

        async def fake_read(_query: UpdateSourceRequest) -> ActivitySnapshot:
            return degraded_snap

        monkeypatch.setattr(shared, "read", fake_read)
        monkeypatch.setattr(
            github_activity,
            "last_refresh",
            lambda *_a, **_kw: PullRefreshStamp(
                outcome="network_error", message="offline", at=STAMP
            ),
        )
        query = UpdateSourceRequest(
            location=None,
            repo_context=None,
            window=UpdatesWindow.d30,
            scope=UpdatesScope.default,
            since_s=None,
            until_s=None,
            now_s=now_s,
        )
        pr_res = asyncio.run(PullRequestsUpdateSource(shared).read(query))
        assert pr_res.coverage.state == "failed"
        assert pr_res.coverage.reason == "query_interrupted"
        assert pr_res.memoizable is False

        issues_res = asyncio.run(IssuesUpdateSource(shared).read(query))
        assert issues_res.coverage.state == "failed"
        assert issues_res.coverage.reason == "query_interrupted"
        assert issues_res.memoizable is False

        gh_res = asyncio.run(GithubActivityUpdateSource(shared).read(query))
        assert gh_res.coverage.state == "failed"
        assert gh_res.coverage.reason == "network_error"
        assert gh_res.memoizable is True

        # 4. End-to-end against GET /api/updates: a transient issues_degraded failure is NOT
        #    cached in GIT_ANSWERS, so once issues_degraded clears to False, call 2 re-reads
        #    instead of replaying the failed query_interrupted response.
        clear_registered_update_sources()
        GIT_ANSWERS.clear()
        issues_reads = 0
        degraded_flag = [True]

        class _DegradingIssuesSource(IssuesUpdateSource):
            async def cache_token(self, query: UpdateSourceRequest) -> str | None:
                del query
                return "same-token"

            async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
                nonlocal issues_reads
                issues_reads += 1
                snap = replace(base_snap, issues_degraded=degraded_flag[0])

                async def _snap_read(_q: UpdateSourceRequest) -> ActivitySnapshot:
                    return snap

                self._shared.read = _snap_read  # type: ignore[method-assign]
                return await super().read(query)

        register_update_source(_DegradingIssuesSource(_SharedUpdatesSnapshot(listed_repo)))
        r_deg = client.get("/api/updates", params={"window": "30d", "now": str(now_s)})
        assert r_deg.status_code == 200
        assert issues_reads == 1
        deg_src = next(s for s in r_deg.json()["sources"] if s["id"] == "issues")
        assert deg_src["state"] == "failed"
        assert deg_src["reason"] == "query_interrupted"

        degraded_flag[0] = False
        r_rec = client.get("/api/updates", params={"window": "30d", "now": str(now_s)})
        assert r_rec.status_code == 200
        assert issues_reads == 2
        rec_src = next(s for s in r_rec.json()["sources"] if s["id"] == "issues")
        assert rec_src["state"] != "failed"
    finally:
        clear_registered_update_sources()
        GIT_ANSWERS.clear()
        clear_ref_state_cache()
        clear_kept_scopes()
        git_repo.clear_repo_cache()
        reset_source_session()


# ── R35: pre-v6 read-only fallback, opportunistic upgrade, degraded flag ──────


@pytest.mark.parametrize("legacy_version", [1, 3, 4, 5])
def test_r35_pre_v6_catalog_search_and_heads_work_read_only_and_upgrade_when_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy_version: int
) -> None:
    home = tmp_path / f"home-v{legacy_version}"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    repository = ListedRepository(home, SOURCE.slug, "octo", "demo")

    items = [
        head_item(
            1, "feat/auth", "Straße: 100% _ready auth", draft=True, head_repository="OCTO/Demo"
        ),
        head_item(2, "fix/token", "Token cleanup", state="closed", merged=True),
        head_item(3, "fork-only", "Fork token item", head_repository="forker/demo"),
    ]
    seed_catalog(repository, items, fetched_at=STAMP)

    if legacy_version == 1:
        make_released_catalog(repository)
    elif legacy_version == 3:
        make_v3_catalog(repository)
    elif legacy_version == 4:
        make_v4_catalog(repository)
    else:
        make_v5_catalog(repository)

    LOCAL_SQLITE_POOL.close_all()
    clear_warm_overlay()

    catalog_path = home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    pulls_dir = catalog_path.parent
    pulls_dir.chmod(0o500)
    try:
        before_ro = _fingerprint(home)
        found_unicode = catalog_search(repository, "STRASSE _READY 100%")
        assert [row["number"] for row in found_unicode["rows"]] == [1]
        assert "degraded" not in found_unicode

        found_token = catalog_search(repository, "token")
        assert [row["number"] for row in found_token["rows"]] == [3, 2]
        assert "degraded" not in found_token

        heads = catalog_heads(repository)
        assert heads.pulls is not None
        assert [head.number for head in heads.pulls] == [2, 1]

        # pull_list_route.search_catalog suppresses upgrade failure on read-only dir and still answers.
        ro_wrapped = pull_list_route.search_catalog(repository, "token")
        assert [row["number"] for row in ro_wrapped["rows"]] == [3, 2]
        assert _fingerprint(home) == before_ro
    finally:
        pulls_dir.chmod(0o700)

    # On a writable cache, search_catalog opportunistically upgrades pre-v6 -> CATALOG_SCHEMA.
    upgraded = pull_list_route.search_catalog(repository, "token")
    assert [row["number"] for row in upgraded["rows"]] == [3, 2]
    assert "degraded" not in upgraded
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(catalog_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)


def test_r35_catalog_search_surfaces_degraded_only_for_newer_or_unusable_catalogs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    repository = ListedRepository(home, SOURCE.slug, "octo", "demo")

    # 1. Absent catalog is NOT degraded.
    absent = catalog_search(repository, "token")
    assert absent == {"rows": [], "complete": False, "limited": False, "truncated": False}

    # 2. Healthy catalog has no degraded key.
    seed_catalog(repository, [head_item(1, "feat/a", "Token item")], fetched_at=STAMP)
    healthy = catalog_search(repository, "token")
    assert [row["number"] for row in healthy["rows"]] == [1]
    assert "degraded" not in healthy

    catalog_path = home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]

    # 3. Newer projection_version -> degraded="newer_cache".
    LOCAL_SQLITE_POOL.close_all()
    clear_warm_overlay()
    with contextlib.closing(sqlite3.connect(catalog_path)) as db, db:
        (raw,) = db.execute("SELECT value FROM checkpoint WHERE id=1").fetchone()
        newer = json.loads(raw) | {"projection_version": CATALOG_PROJECTION + 1}
        db.execute("UPDATE checkpoint SET value=? WHERE id=1", (json.dumps(newer),))
    newer_res = catalog_search(repository, "token")
    assert newer_res == {
        "rows": [],
        "complete": False,
        "limited": False,
        "truncated": False,
        "degraded": "newer_cache",
    }

    # 4. Newer schema user_version -> degraded="newer_cache".
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(catalog_path)) as db, db:
        db.execute("PRAGMA user_version=999")
    newer_schema_res = catalog_search(repository, "token")
    assert newer_schema_res.get("degraded") == "newer_cache"

    # 5. Unusable non-SQLite file -> degraded="catalog_unusable".
    LOCAL_SQLITE_POOL.close_all()
    catalog_path.write_bytes(b"not an sqlite database at all")
    unusable_res = catalog_search(repository, "token")
    assert unusable_res == {
        "rows": [],
        "complete": False,
        "limited": False,
        "truncated": False,
        "degraded": "catalog_unusable",
    }
