"""The rules a checkout served as a folder keeps, as tests a transcript cannot be.

``tests/test_cli_github_checkout_golden.py`` pins what the routes answer on a checkout. These
add the evidence no transcript gives, each with what breaks it:

- a page whose Pulls tab is never opened runs no ``gh`` and loads nothing of the cache or
  the GitHub plugin past their route tables;
- the whole flow leaves the checkout's ``.git`` byte for byte as it was, runs no Git at
  all, and works with the checkout read-only;
- nothing is written under a slug no source holds;
- a pull request's text is inert under both trust profiles, the trusted one with no
  Content-Security-Policy behind it, with the hardener removed as the mutation check.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import pull_list, pulls
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    write_pull_refresh,
)
from metabrowser.capabilities import Capabilities, set_capabilities
from tests.checkout_replica import fingerprint
from tests.github_checkout_support import HOSTILE_LINKS
from tests.github_checkout_support import fresh_checkout_state as fresh_checkout_state
from tests.github_checkout_support import pub_api as _api
from tests.github_checkout_support import pub_calls as _calls
from tests.github_checkout_support import pub_hostile_scenario as _hostile_scenario
from tests.github_checkout_support import pub_idle_job_stand as _idle_job_stand
from tests.github_checkout_support import pub_logging_tool as _logging_tool
from tests.github_checkout_support import pub_queued_at as _queued_at
from tests.github_checkout_support import pub_rendered as _rendered
from tests.github_checkout_support import pub_REPORT as _REPORT
from tests.github_checkout_support import pub_unhardened as _unhardened
from tests.github_checkout_support import pub_UNOPENED as _UNOPENED
from tests.github_checkout_support import read_only_checkout as read_only_checkout
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    Origin,
    allowlist_violations,
    blob_path,
    clone_checkout,
    files_scenario,
    install_fake_gh,
)
from tests.golden_harness import origin_identity, run_metab
from tests.required_tools import needs_git
from tests.test_plugin_public_api import (
    _CHILD_TIMEOUT_S,  # pyright: ignore[reportPrivateUsage]
    _git_source_modules_in,  # pyright: ignore[reportPrivateUsage]
)

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]


def test_an_unopened_tab_runs_no_gh_and_loads_nothing_past_the_route_tables(
    tmp_path: Path, pull_origin: Origin
) -> None:
    """The page has the tab, and nothing behind it ran: the network rule's evidence.

    A fresh interpreter, so what is loaded is what serving the page loaded. Mutation check:
    a shell that reads the cached list ahead of the tab on a checkout, or a route table that
    resolves the checkout at import, loads ``checkout`` and fails here; one that asks ``gh``
    fills its log.
    """

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    gh_log = _logging_tool(tmp_path / "bin", "gh", then=None)
    environment = {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "METABROWSER_CACHE_DIR": str(tmp_path / "home"),
    }
    result = subprocess.run(
        [sys.executable, "-c", _REPORT, str(checkout), *_UNOPENED],
        check=False,
        capture_output=True,
        text=True,
        timeout=_CHILD_TIMEOUT_S,
        env=environment,
    )
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)

    assert answer["status"] == [200] * len(_UNOPENED)
    assert answer["tab"] is True
    assert _git_source_modules_in(set(answer["loaded"])) == []
    assert "metabrowser.builtin_plugins.github.checkout" not in answer["loaded"]
    assert _calls(gh_log) == []
    assert not (tmp_path / "home").exists()


def test_the_whole_flow_writes_nothing_to_the_checkout_and_runs_no_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read_only_checkout: Path, pull_origin: Origin
) -> None:
    """Every pull route a reader's page reaches, on a checkout nobody may write.

    ``.git`` is compared byte for byte, inode and time included, so a rewrite to the same
    bytes shows. A ``git`` that logs every call, and then runs the real one, is first on
    ``PATH``: the routes run none, so nothing can have read the checkout's configuration
    either. Mutation check: a record job that fetches the head into the checkout, or reads
    a comparison from it, fails on the read-only tree and fills the log.
    """

    checkout = read_only_checkout
    before = fingerprint(checkout)
    real_git = subprocess.run(
        ["sh", "-c", "command -v git"], check=True, capture_output=True, text=True
    ).stdout.strip()
    git_log = _logging_tool(tmp_path / "git-bin", "git", then=real_git)
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PATH", f"{tmp_path / 'git-bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    monkeypatch.setenv("METABROWSER_LOG_LEVEL", "ERROR")
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    request = tmp_path / "request.json"

    flow: list[tuple[str, str, dict[str, Any] | None]] = [
        ("list", "/api/plugin/github/pulls?limit=1", None),
        ("refresh the list", "/api/plugin/github/pulls-refresh", {}),
        ("a larger display window", "/api/plugin/github/pulls-refresh", {"target": 1000}),
        ("a record", "/api/plugin/github/pull-refresh", {"number": 10, "retry": True}),
        ("one it lacks", "/api/plugin/github/pull-refresh", {"number": 7, "retry": True}),
        ("its text", "/api/plugin/github/pull-markdown?number=7&part=body", None),
        ("its files", "/api/plugin/github/pull-files-refresh", {"number": 7}),
        ("read back", "/api/plugin/github/pull?number=7", None),
    ]
    for step, route, body in flow:
        answered = _api(checkout, route, body, request)
        assert answered.exit_code == 0, (step, answered.stdout, answered.stderr)
    for shown in ("/pull/10", "/pulls", "/pull/7"):
        assert run_metab(["show", shown, "-C", str(checkout)]).exit_code == 0, shown

    assert _calls(git_log) == []
    assert fingerprint(checkout) == before
    slug = origin_identity(CANONICAL).slug
    written = blob_path(tmp_path / "home", slug, PULL_RECORD_BLOB_KIND, "7")
    assert written is not None
    record = json.loads(written.read_text(encoding="utf-8"))
    assert record["comparison"] is None
    assert record["unavailable"]["comparison"] == "no_store"


def test_comparison_on_a_recognized_checkout_without_a_store_is_no_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as provider_checkout
    from metabrowser.cache.layout import open_cache
    from metabrowser.storage_lease import cache_use_scope

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    before = fingerprint(checkout)
    resolve = provider_checkout._resolve  # pyright: ignore[reportPrivateUsage]
    resolutions: list[Path] = []

    def counted(root: Path, cache: Path) -> provider_checkout.CheckoutRepository | None:
        resolutions.append(cache)
        return resolve(root, cache)

    monkeypatch.setattr(provider_checkout, "_resolve", counted)
    route = (
        "/api/plugin/github/pull-comparison?number=7"
        f"&left={'a' * 40}&right={'b' * 40}&base_policy=merge_base"
    )
    request = tmp_path / "request.json"
    with cache_use_scope():
        response = _api(checkout, route, None, request)
        assert _api(checkout, route, None, request).payload() == response.payload()
        assert resolutions == [home]
        assert not home.exists(), "a comparison GET acquired a store"
        with cache_use_scope():
            open_cache(home)
        # A separate runtime initialized the cache, so the old observation must reload.
        assert _api(checkout, route, None, request).payload() == response.payload()
        assert resolutions == [home, home]
    assert response.exit_code == 1, response.stderr
    assert "status: 409\n" in response.stdout
    assert response.payload() == {
        "error": "this comparison has no available repository store",
        "code": "no_store",
    }
    assert fingerprint(checkout) == before


def test_legacy_checkout_records_are_leased_during_a_server_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.cache.layout import open_cache, read_layout
    from metabrowser.cache.locks import CACHE_USE_LOCK_PATH
    from metabrowser.cli.cache_maintenance import CacheMaintenanceError, cache_cleanup
    from metabrowser.storage_lease import cache_use_scope
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    with cache_use_scope():
        open_cache(home)
    layout = home / "layout.yml"
    layout.write_text(layout.read_text().replace("format: f04", "format: f03", 1))
    (home / CACHE_USE_LOCK_PATH).unlink()

    with cache_use_scope():
        response = _api(
            checkout, "/api/plugin/github/pull?number=7", None, tmp_path / "request.json"
        )
        assert response.exit_code == 0, response.stderr
        assert response.payload()["reason"] == "not_cached"
        observed = read_layout(home, shared="keep")
        assert observed is not None and observed.format == "f03"
        with pytest.raises(CacheMaintenanceError, match="the cache is in use"):
            cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)

    assert (
        cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)["status"] == "applied"
    )


def test_nothing_is_written_under_a_slug_no_source_holds(tmp_path: Path) -> None:
    """A write ahead of the claim creates nothing: no home and no orphaned source directory.

    Mutation check: create the ``pulls`` directory with ``ensure_private_directory`` alone,
    as the writes did before a checkout could reach them, and the home appears.
    """

    from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp

    home = tmp_path / "home"
    stamp = PullRefreshStamp(outcome="gh_missing", at="2026-09-17T12:00:00Z")
    with pytest.raises(FileNotFoundError):
        write_pull_refresh(
            home,
            "github-com-octo-demo-01234567890",
            7,
            stamp,
            expected=None,
        )
    assert not home.exists()


def test_pull_request_text_is_inert_under_both_profiles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """The same inert markup under the profile a checkout has and the one a mirror has.

    A checkout is served trusted, and its page has no Content-Security-Policy, which is
    asserted here; so the server's allowlist is its only line, and the page's rebuild is
    ``tests/test_inert_html.py``'s. Every text renders through it, every link left is
    http(s), and no other text reaches markup: the record is JSON, which the page paints as
    text. Neither layer reads the profile, so both servers answer the same markup. Mutation
    check: the same texts rendered by KPress alone, without the ``harden`` the server's
    Markdown child applies, each have violations.
    """

    from starlette.testclient import TestClient

    from metabrowser import server

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    for name, value in install_fake_gh(tmp_path, _hostile_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    monkeypatch.setenv("METABROWSER_LOG_LEVEL", "ERROR")
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    body = {"number": 10, "retry": True}
    fetched = _api(checkout, "/api/plugin/github/pull-refresh", body, tmp_path / "request.json")
    assert fetched.exit_code == 0, fetched.stderr

    by_profile: dict[str, dict[str, str]] = {}
    for profile, active in (("trusted", True), ("untrusted", False)):
        set_capabilities(Capabilities(active_content=active, mutations=False))
        server._set_root_dir(checkout)  # pyright: ignore[reportPrivateUsage]
        with TestClient(server.app) as client:
            shell = client.get("/pull/10")
            assert ("content-security-policy" in shell.headers) is not active, profile
            record = client.get("/api/plugin/github/pull?number=10").json()["record"]
            # What the page paints as text comes as it was written, as JSON strings.
            assert record["pull"]["title"].startswith("<img src=x")
            assert record["pull"]["labels"] == [
                {
                    "name": "<b onmouseover=alert(4)>label</b>",
                    "color": "ff0000",
                    "description": None,
                }
            ]
            assert record["pull"]["head"]["ref"] == '"><svg onload=alert(3)>'
            rendered = by_profile[profile] = _rendered(client)
            unhardened = _unhardened(record)
        for part, html in rendered.items():
            assert allowlist_violations(html, pr_text=True) == [], (profile, part)
            # Raw markup survives only as text: the corpus's script is escaped, never a tag.
            assert "<script" not in html and "onerror=" not in html, (profile, part)
            for name in HOSTILE_LINKS["refused"]:
                assert f"<a>{name}</a>" in html, (profile, part, name)
        for part, html in unhardened.items():
            assert allowlist_violations(html) != [], (profile, part)
    assert by_profile["trusted"] == by_profile["untrusted"]


@pytest.mark.parametrize("read_only_checkout", ["main", "linked"], indirect=True)
@pytest.mark.parametrize("serve_subdirectory", [False, True])
def test_checkout_comparison_fetch_uses_only_the_overlay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    read_only_checkout: Path,
    pull_origin: Origin,
    serve_subdirectory: bool,
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.cache.urls import GitSource
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout_module._RESOLVED.clear()  # pyright: ignore[reportPrivateUsage]
    checkout_module._PULLS.clear()  # pyright: ignore[reportPrivateUsage]
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)

    def remote_url_for(source: GitSource) -> str:
        return pull_origin.url if source.normalized == CANONICAL else source.normalized

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    before = fingerprint(read_only_checkout)
    common_before = fingerprint(tmp_path / "checkout")
    root = read_only_checkout / "src" if serve_subdirectory else read_only_checkout
    real_git = subprocess.run(
        ["sh", "-c", "command -v git"], check=True, capture_output=True, text=True
    ).stdout.strip()
    git_log = _logging_tool(tmp_path / "git-bin", "git", then=real_git)
    monkeypatch.setattr(
        "metabrowser.git.process.git_executable", lambda: str(git_log.parent / "git")
    )
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull-refresh"
    record = _api(root, route, {"number": 10, "retry": True}, request)
    assert record.exit_code == 0, record.stderr
    assert _after(record)["record"]["unavailable"]["comparison"] == "no_store"
    assert not list((home / "repos").iterdir())

    fetched = _api(
        root,
        route,
        {"number": 10, "retry": True, "comparison": True},
        request,
    )
    assert fetched.exit_code == 0, fetched.stderr
    after = _after(fetched)
    assert after["record"]["comparison"] is not None, after
    assert after["pin"] is None
    assert after["comparison_route"].startswith("/api/plugin/github/pull-comparison?")
    compared = _api(root, after["comparison_route"], None, request)
    assert compared.exit_code == 0, compared.stderr
    assert compared.payload()["manifest"]["files"]
    assert fingerprint(read_only_checkout) == before
    # The head's tree is read from the store beside the checkout, which stays as it was: the
    # image route admits the pair and finds the file, which is no image.
    from metabrowser.git.tree_source import GitPath

    revision = _api(
        root,
        after["image_route"] + "&side=new&path=" + GitPath.from_display("docs/draft.md").to_wire(),
        None,
        request,
    )
    assert revision.exit_code != 0
    assert '"code": "unsupported_image"' in revision.stdout, revision.stdout
    assert fingerprint(read_only_checkout) == before

    # A fresh server adopts the persisted store without acquisition or a timestamp write.
    checkout_module._RESOLVED.clear()  # pyright: ignore[reportPrivateUsage]
    checkout_module._PULLS.clear()  # pyright: ignore[reportPrivateUsage]
    calls: list[str] = []

    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        calls.append("acquire")
        raise AssertionError("a cached comparison must not acquire")

    monkeypatch.setattr("metabrowser.cache.acquire.acquire_source", forbidden)
    record_files = {
        path: (path.stat().st_mtime_ns, path.read_bytes()) for path in home.rglob("*.yml")
    }
    git_before_read = _calls(git_log)
    cached = _api(root, "/api/plugin/github/pull?number=10", None, request)
    assert cached.payload()["record"]["comparison"] == after["record"]["comparison"]
    assert cached.payload()["comparison_route"] == after["comparison_route"]
    assert calls == []
    assert _calls(git_log) == git_before_read
    assert {
        path: (path.stat().st_mtime_ns, path.read_bytes()) for path in home.rglob("*.yml")
    } == record_files
    assert fingerprint(read_only_checkout) == before

    assert fingerprint(tmp_path / "checkout") == common_before
    assert _calls(git_log), "the comparison exercises real Git"
    assert all(str(read_only_checkout) not in call for call in _calls(git_log))
    assert all(str(tmp_path / "checkout") not in call for call in _calls(git_log))


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("reader", ["another_pull", "refresh", "changes"])
def test_a_readers_request_never_waits_for_idle_comparison_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, reader: str
) -> None:
    """Review B1: idle work holds no slot, and any reader's request ends it.

    Before, the idle job held the store turn and one of two network slots through a whole
    acquisition, and the reader's job waited for it: 2.1 to 4.3 s in review D's runs.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import MAX_CONCURRENT_REFRESHES, RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    async def run() -> None:
        try:
            assert start(10, comparison=True, eager_revision="a" * 64) == "started"
            await asyncio.wait_for(started.wait(), 5)
            assert checkout_module.comparison_preparing(coordinator, repository, 10)
            free = coordinator.slot().available()
            assert free == MAX_CONCURRENT_REFRESHES, "an idle job holds no network slot"
            if reader == "another_pull":
                assert start(12) == "started"
            elif reader == "refresh":
                held = checkout_module.checkout_pulls(repository)
                assert (await held.companion(10)).request_recovery(None)
                assert start(10) == "joined"
            else:
                assert start(10, comparison=True) == "joined"
                assert not checkout_module.comparison_preparing(coordinator, repository, 10)
                release.set()
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert (
        events
        == {
            "another_pull": ["idle 10 starts", "idle 10 cancelled", "refresh 12"],
            "refresh": ["idle 10 starts", "idle 10 cancelled", "refresh 10"],
            # Changes asks for the very work the idle job is doing, which goes on as the reader's.
            "changes": ["idle 10 starts", "idle 10 ends", "comparison 10"],
        }[reader]
    )


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("prefetched", [12, 10])
def test_a_running_prefetch_does_not_cost_the_open_pull_request_its_idle_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, prefetched: int
) -> None:
    """Review A4: a background job is no reader's, so it does not make the checkout busy.

    Before, the open pull request's idle comparison was ``not_due`` while the Pulls panel's
    prefetch ran, and its page, which asks once a record revision, never asked again. Now
    another pull request's prefetch gives way to it at the store, and the open one's own
    prefetch, which fetches and compares, is promoted to the reader's.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    prefetching = asyncio.Event()

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        prefetching.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            events.append(f"refresh {companion.number} cancelled")
            raise

    monkeypatch.setattr(ServedPull, "refresh", refresh)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    async def run() -> None:
        state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]
        key = checkout_module.checkout_job_key(repository, prefetched)
        try:
            assert start(prefetched, background=True) == "started"
            await asyncio.wait_for(prefetching.wait(), 5)
            if prefetched == 10:
                assert start(10, comparison=True, eager_revision="a" * 64) == "joined"
                assert key not in state.background, "the open pull request's prefetch counts"
                coordinator.cancel(key)
            else:
                assert start(10, comparison=True, eager_revision="a" * 64) == "started"
                await asyncio.wait_for(started.wait(), 5)
                assert checkout_module.comparison_preparing(coordinator, repository, 10)
                release.set()
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert (
        events
        == {
            # The idle job's wait at the store preempts the other pull request's prefetch.
            12: ["refresh 12", "refresh 12 cancelled", "idle 10 starts", "idle 10 ends"],
            10: ["refresh 10", "refresh 10 cancelled"],
        }[prefetched]
    )


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("joining", ["metadata", "comparison", "eager_revision", "optional"])
def test_a_readers_start_that_joins_a_job_being_stopped_gets_its_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, joining: str
) -> None:
    """Bead mb-ql28 (review C1 of #721): a reader's job for pull request 11 arrived at the
    checkout's store, so the job for 12 was told to stop: a prefetch's that held the turn,
    or the optional comparison, which a reader's start for another pull request ends.
    Before 12's job had unwound the reader opened 12. The start was answered ``joined``,
    the job ended cancelled, and nothing refreshed 12 after the join."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    prefetching = asyncio.Event()
    # The first refresh of a prefetched 12 runs until it is told to stop.
    stops = [] if joining == "optional" else [True]

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 12 and stops:
            stops.pop()
            prefetching.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                events.append(f"refresh {companion.number} cancelled")
                raise
        await asyncio.sleep(0.01)
        events.append(f"refresh {companion.number} ends")

    monkeypatch.setattr(ServedPull, "refresh", refresh)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    joins: dict[str, dict[str, Any]] = {
        "metadata": {},
        "comparison": {"comparison": True},
        "eager_revision": {"comparison": True, "eager_revision": "a" * 64},
        "optional": {},
    }
    answers: list[str] = []
    counted: list[bool] = []

    async def run() -> None:
        key = checkout_module.checkout_job_key(repository, 12)
        try:
            if joining == "optional":
                assert start(12, comparison=True, eager_revision="a" * 64) == "started"
                await asyncio.wait_for(started.wait(), 5)
            else:
                assert start(12, background=True) == "started"
                await asyncio.wait_for(prefetching.wait(), 5)
            # A reader's job for another pull request: 12's job is told to stop.
            answers.append(start(11))
            await asyncio.sleep(0)
            # The reader opens 12 before its job has unwound.
            assert coordinator.job(key) is not None
            answers.append(start(12, **joins[joining]))
            # The reader's job counts from the join, in the place it takes now.
            counted.append(key in checkout_module._PULL_JOBS)  # pyright: ignore[reportPrivateUsage]
            # Asked again before the stopped job has unwound: still one job after it.
            answers.append(start(12, **joins[joining]))
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    # An optional start asked again finds the reader's jobs, and is not due.
    again = "not_due" if joining == "eager_revision" else "joined"
    assert answers == ["started", "joined", again]
    assert counted == [True]
    stopped = (
        ["idle 12 starts", "idle 12 cancelled"]
        if joining == "optional"
        else ["refresh 12", "refresh 12 cancelled"]
    )
    # The reader's job for 12 waits its turn behind 11's, and runs once.
    after = ["comparison 12"] if joining == "comparison" else ["refresh 12", "refresh 12 ends"]
    assert events == [*stopped, "refresh 11", "refresh 11 ends", *after]


@pytest.mark.usefixtures("fresh_checkout_state")
def test_the_restart_of_a_job_a_reader_joined_runs_however_many_reader_jobs_run_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review A5 of #762: the reader's job for 12 took its place among the reader's jobs
    when the reader joined it as it stopped. By the time it has unwound,
    :data:`MAX_PULL_JOBS` other reader jobs run, one of them a prefetch a reader promoted,
    which no bound refuses. The restart is no new start, so it is not refused either."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import MAX_PULL_JOBS, RefreshCoordinator

    events: list[str] = []
    repository, _started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    prefetching = asyncio.Event()
    stops = [True]

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 12 and stops:
            stops.pop()
            prefetching.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                events.append("refresh 12 cancelled")
                raise
        await asyncio.sleep(0)
        events.append(f"refresh {companion.number} ends")

    monkeypatch.setattr(ServedPull, "refresh", refresh)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    others = [11, *range(1, MAX_PULL_JOBS - 1)]
    seen: dict[str, Any] = {}

    async def run() -> None:
        key = checkout_module.checkout_job_key(repository, 12)
        jobs = checkout_module._PULL_JOBS  # pyright: ignore[reportPrivateUsage]
        try:
            assert start(12, background=True) == "started"
            await asyncio.wait_for(prefetching.wait(), 5)
            assert start(11) == "started"
            await asyncio.sleep(0)
            stopped = coordinator.job(key)
            assert stopped is not None and stopped.cancelling()
            assert start(12) == "joined"
            # The reader's other jobs fill the bound with 12's...
            seen["starts"] = [start(number) for number in others[1:]]
            assert start(99) == "too_many"
            # ...and one more joins it, a prefetch a reader opened.
            assert start(100, background=True) == "started"
            assert start(100) == "joined"
            seen["others at the restart"] = len(jobs - {key})
            # Its done callbacks, the restart among them, run before this wait's.
            await asyncio.wait({stopped}, timeout=5)
            assert stopped.done()
            for _ in range(5):
                await asyncio.sleep(0)
            restarted = coordinator.job(key)
            seen["restarted"] = restarted is not None and restarted is not stopped
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert seen["starts"] == ["started"] * (MAX_PULL_JOBS - 2)
    assert seen["others at the restart"] == MAX_PULL_JOBS
    assert seen["restarted"] is True
    assert events.count("refresh 12 ends") == 1, events


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("joining", ["metadata", "comparison", "eager_revision"])
def test_a_readers_join_of_a_prefetch_waiting_at_the_turn_stops_a_background_holder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, joining: str
) -> None:
    """Bead mb-3egb (review A1 of #762): 13's prefetch held the checkout's turn and 12's
    waited behind it. A reader opened 12 and was answered ``joined``, but the promotion
    did not tell the turn, so 12's job, which as a background one had stopped nothing when
    it arrived, waited for 13's to finish rather than to unwind. A mirror's promotion has
    told the turn since review A3 of #721 (``test_mirror_companion.py``)."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, _started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    holding = asyncio.Event()
    finish = asyncio.Event()
    twelve_done = asyncio.Event()

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 13:
            holding.set()
            try:
                await finish.wait()
            except asyncio.CancelledError:
                events.append("refresh 13 cancelled")
                raise
        await asyncio.sleep(0.01)
        events.append(f"refresh {companion.number} ends")
        if companion.number == 12:
            twelve_done.set()

    async def prepare_foreground(
        _coordinator: Any, _state: Any, _repository: Any, companion: ServedPull
    ) -> str:
        events.append(f"comparison {companion.number}")
        if companion.number == 12:
            twelve_done.set()
        return "done"

    monkeypatch.setattr(ServedPull, "refresh", refresh)
    monkeypatch.setattr(checkout_module, "_prepare_foreground", prepare_foreground)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    joins: dict[str, dict[str, Any]] = {
        "metadata": {},
        "comparison": {"comparison": True},
        "eager_revision": {"comparison": True, "eager_revision": "a" * 64},
    }
    seen: dict[str, Any] = {}

    async def run() -> None:
        try:
            assert start(13, background=True) == "started"
            await asyncio.wait_for(holding.wait(), 5)
            assert start(12, background=True) == "started"
            for _ in range(5):
                await asyncio.sleep(0)
            seen["join"] = start(12, **joins[joining])
            # 13's prefetch holds the turn until the test lets it end, which it does only
            # after 12's work, or after waiting for it in vain.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(twelve_done.wait(), 5)
            seen["before 13 could end"] = list(events)
            finish.set()
            await coordinator.drain(timeout_s=5)
        finally:
            finish.set()
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert seen["join"] == "joined"
    after = ["comparison 12"] if joining == "comparison" else ["refresh 12", "refresh 12 ends"]
    # The reader's job waits for the background holder to unwind, not to end.
    assert seen["before 13 could end"] == ["refresh 13", "refresh 13 cancelled", *after], events


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("asked", ["metadata", "comparison"])
def test_an_optional_job_a_reader_promoted_is_not_ended_by_another_readers_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, asked: str
) -> None:
    """Bead mb-qi6a (review A2 of #762): a reader's start for 12 promoted the optional
    comparison job of 12 and was answered ``joined``. A reader's start for 11 then
    cancelled that job as if it were still optional, and nothing started it again, so
    12 had no refresh, or no comparison, until its page next asked.

    Review B5 of #762: a prefetch was still ``not_due`` beside the promoted job, until
    some other reader's start forgot it as the optional one."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    working = asyncio.Event()

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 12:
            working.set()
            try:
                await asyncio.sleep(0.3)
            except asyncio.CancelledError:
                events.append("refresh 12 cancelled")
                raise
        await asyncio.sleep(0.01)
        events.append(f"refresh {companion.number} ends")

    async def prepare_foreground(
        _coordinator: Any, _state: Any, _repository: Any, companion: ServedPull
    ) -> str:
        events.append(f"comparison {companion.number}")
        if companion.number == 12:
            working.set()
            try:
                await asyncio.sleep(0.3)
            except asyncio.CancelledError:
                events.append("comparison 12 cancelled")
                raise
        events.append(f"comparison {companion.number} ends")
        return "done"

    monkeypatch.setattr(ServedPull, "refresh", refresh)
    monkeypatch.setattr(checkout_module, "_prepare_foreground", prepare_foreground)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    answers: list[str] = []

    async def run() -> None:
        try:
            assert start(12, comparison=True, eager_revision="a" * 64) == "started"
            await asyncio.wait_for(started.wait(), 5)
            # Beside the optional job a prefetch is not due...
            answers.append(start(13, background=True))
            if asked == "metadata":
                answers.append(start(12))
            else:
                answers.append(start(12, comparison=True))
            # ...but 12's job is a reader's now, not the checkout's optional one, so a
            # prefetch starts beside it, as beside any reader's job (review B5 of #762),
            # before any other reader's start and after one.
            answers.append(start(13, background=True))
            release.set()
            await asyncio.wait_for(working.wait(), 5)
            answers.append(start(11))
            answers.append(start(14, background=True))
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert answers == ["not_due", "joined", "started", "started", "started"]
    work = "refresh" if asked == "metadata" else "comparison"
    assert f"{work} 12 cancelled" not in events, events
    assert f"{work} 12 ends" in events, events


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_comparison_is_never_queued_with_or_ahead_of_a_readers_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review D2: optional work starts only on a quiet checkout.

    Before, an idle job queued behind a running job took the turn ahead of the third
    waiting reader's job, through the turn's rule that keeps a mirror refresh from
    starving: ``foreground 12, foreground 13, idle 10, foreground 14, foreground 15``.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, _started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    async def run() -> None:
        turn = checkout_module._checkout_state(repository).turn  # pyright: ignore[reportPrivateUsage]
        try:
            assert start(12) == "started"
            assert start(10, comparison=True, eager_revision="a" * 64) == "not_due"
            await coordinator.drain(timeout_s=5)
            # Even an idle job that is waiting when the readers come is ended by them.
            async with turn(lambda: True):
                assert start(10, comparison=True, eager_revision="a" * 64) == "started"
                await asyncio.sleep(0)
                assert start(11, comparison=True, eager_revision="b" * 64) == "not_due"
                for number in (12, 13, 14, 15):
                    assert start(number) == "started"
                    await asyncio.sleep(0)
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator(limit=8)
    asyncio.run(run())
    assert events == ["refresh 12", "refresh 12", "refresh 13", "refresh 14", "refresh 15"]


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_comparison_never_starts_without_a_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, tmp_path / "home")  # pyright: ignore[reportPrivateUsage]
    assert repository is not None

    async def run() -> str:
        coordinator = RefreshCoordinator()
        try:
            return checkout_module.start_pull_refresh(
                coordinator, repository, 10, "record", comparison=True, eager_revision="a" * 64
            )
        finally:
            await coordinator.aclose()

    assert asyncio.run(run()) == "not_due"


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("queued_prefetch", [False, True])
@pytest.mark.parametrize("contended", [False, True], ids=["free", "provider-contended"])
def test_selected_conversation_can_publish_while_checkout_acquisition_holds_its_turn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pull_origin: Origin,
    queued_prefetch: bool,
    contended: bool,
) -> None:
    from functools import partial

    from metabrowser import server
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh import GhResponse
    from metabrowser.checkout_store import store_turn
    from metabrowser.cli.asgi_client import ApiResponse, InProcessClient
    from metabrowser.mirror_refresh import RefreshCoordinator, refresh_coordinator
    from tests.github_pull_fixture import logged_gh_calls, pull_bodies
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None and repository.cached is None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("METABROWSER_ORIGIN_STORE", "off")
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    monkeypatch.setattr("metabrowser.builtin_plugins.github.served_pull.CORE_WAIT_TIMEOUT_S", 12)
    server._set_root_dir(checkout)  # pyright: ignore[reportPrivateUsage]
    expected = pull_bodies(pull_origin)[7]["pull"]

    async def run() -> None:
        release_parts = asyncio.Event()
        read = pulls._get  # pyright: ignore[reportPrivateUsage]

        async def read_while_held(path: str, *, etag: str | None) -> GhResponse:
            if path.startswith("repos/octo/demo/issues/7/comments?"):
                await release_parts.wait()
            return await read(path, etag=etag)

        monkeypatch.setattr(pulls, "_get", read_while_held)

        attempted = asyncio.Event()
        optional_order: list[int] = []
        read_selection = checkout_module._read_selection_during_acquisition  # pyright: ignore[reportPrivateUsage]

        async def selected_was_queued(
            coordinator: RefreshCoordinator,
            state: checkout_module._CheckoutPulls,  # pyright: ignore[reportPrivateUsage]
            number: int,
            key: str,
        ) -> bool:
            attempted.set()
            return await read_selection(coordinator, state, number, key)

        async def optional(number: int) -> None:
            optional_order.append(number)

        monkeypatch.setattr(
            checkout_module, "_read_selection_during_acquisition", selected_was_queued
        )
        async with InProcessClient(server.app) as client:
            coordinator = refresh_coordinator(server.app)
            assert coordinator is not None
            # The checkout's acquisition owns this same turn. Keep it until both readers
            # have made their requests, so metadata and Git ownership cannot be confused.
            try:
                turn = store_turn(home, repository.git_source)
                async with turn(lambda: False, acquisition=True):
                    if queued_prefetch:
                        assert (
                            checkout_module.start_pull_refresh(
                                coordinator, repository, 7, "due", background=True
                            )
                            == "started"
                        )
                        await _queued_at(turn)
                        pending = await client.get("/api/plugin/github/pull?number=7")
                        assert pending.status_code == 200
                        assert pending.json()["state"] == "pending"
                        assert pending.json()["promotable_prefetch"] is True

                    async def select() -> ApiResponse:
                        return await client.post(
                            "/api/plugin/github/pull-refresh",
                            body=b'{"number":7,"retry":true,"wait_core":true}',
                        )

                    if contended:
                        slot = coordinator.slot()
                        async with slot:
                            await slot.acquire()
                            try:
                                for number in (1, 2):
                                    coordinator.start(
                                        f"optional-{number}", partial(optional, number)
                                    )
                                await asyncio.sleep(0)
                                choosing = asyncio.create_task(select())
                                await asyncio.wait_for(attempted.wait(), timeout=5)
                            finally:
                                slot.release()
                            selected = await choosing
                            assert optional_order == [], "optional work took the selected slot"
                    else:
                        selected = await select()
                    assert selected.status_code == 202
                    assert selected.json()["refresh"] == (
                        "joined" if queued_prefetch else "started"
                    )
                    preview = selected.json()["pull"]["core_preview"]
                    assert preview is not None, "selected metadata waited for the Git store"
                    assert preview["reader"] == f"gh:{READER}"
                    assert preview["pull"]["body"] == expected["body"]
                    assert selected.json()["pull"]["record"] is None
                    assert "promotable_prefetch" not in selected.json()["pull"]

                    changes = await client.post(
                        "/api/plugin/github/pull-refresh",
                        body=b'{"number":7,"retry":true,"comparison":true}',
                    )
                    assert changes.json()["refresh"] == "joined"
                    assert checkout_module.checkout_pulls(repository).git_dir is None
                # A different PR cannot attach the store while the selected core is live.
                later = await client.post(
                    "/api/plugin/github/pull-refresh",
                    body=b'{"number":10,"retry":true,"comparison":true}',
                )
                assert later.json()["refresh"] == "started"
                await _queued_at(turn)
                still_visible = (await client.get("/api/plugin/github/pull?number=7")).json()
                assert still_visible["core_preview"]["pull"]["body"] == expected["body"]
                assert checkout_module.checkout_pulls(repository).git_dir is None
                release_parts.set()
                await coordinator.drain(timeout_s=40)
                if contended:
                    assert optional_order == [1, 2]
                answer = (await client.get("/api/plugin/github/pull?number=7")).json()
                assert answer["record"]["reader"] == f"gh:{READER}"
                assert answer["record"]["pull"]["body"] == expected["body"]
                assert answer["record"]["comparison"]["head"] == expected["head"]["sha"]
            finally:
                release_parts.set()

    asyncio.run(run())
    assert logged_gh_calls(tmp_path).count("gh api graphql core number=7") == 1


def test_comparison_fetch_joining_metadata_refresh_is_not_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh_lists import PullDataError
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, tmp_path / "home")  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    acquisitions: list[Path] = []

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=1)
        entered, release = asyncio.Event(), asyncio.Event()

        async def held_refresh(self: ServedPull, _asks: object) -> None:
            entered.set()
            await release.wait()

        async def refused(repository: checkout_module.CheckoutRepository) -> Any:
            acquisitions.append(repository.checkout_root)
            raise PullDataError("network_error", "the repository could not be read from its origin")

        monkeypatch.setattr(ServedPull, "refresh", held_refresh)
        monkeypatch.setattr(checkout_module, "_acquire_comparison", refused)
        try:
            assert (
                checkout_module.start_pull_refresh(coordinator, repository, 10, "record")
                == "started"
            )
            await asyncio.wait_for(entered.wait(), timeout=5)
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "joined"
            )
            release.set()
            await coordinator.drain(timeout_s=5)
            assert not coordinator.running(checkout_module.checkout_job_key(repository, 10))
            held = checkout_module.checkout_pulls(repository).held(10)
            assert held is not None and held.last is not None
            assert held.last["outcome"] == "network_error"
        finally:
            await coordinator.aclose()

    asyncio.run(run())
    assert acquisitions == [checkout]


def test_failed_comparison_fetch_preserves_cached_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.cache.acquire import RemoteAccessError
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    isolate_cli(tmp_path, monkeypatch)
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull-refresh"
    before = _after(_api(checkout, route, {"number": 10, "retry": True}, request))

    async def unavailable(*args: Any, **kwargs: Any) -> Any:
        raise RemoteAccessError(
            "network_unreachable", "private filesystem detail must stay internal"
        )

    monkeypatch.setattr("metabrowser.cache.acquire.acquire_source", unavailable)
    fetched = _api(checkout, route, {"number": 10, "retry": True, "comparison": True}, request)
    assert fetched.exit_code == 1
    after = _after(fetched)
    assert after["record"] == before["record"]
    assert after["last_refresh"]["outcome"] == "network_error"
    assert "private filesystem detail" not in fetched.stdout
    assert after["pin"] is None and after["comparison_route"] is None


@pytest.mark.parametrize("damage", ["partial", "alternates"])
def test_checkout_comparison_fetch_refuses_to_clone_when_borrowing_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, damage: str
) -> None:
    from metabrowser.cache import acquire
    from tests.golden_harness import isolate_cli, pinned_git
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    if damage == "partial":
        pinned_git(checkout, "config", "remote.origin.promisor", "true")
    else:
        (checkout / ".git/objects/info/alternates").write_text("/unavailable\n")
    before = fingerprint(checkout)
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    monkeypatch.setattr(acquire, "remote_url_for", lambda _source: pull_origin.url)
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull-refresh"
    initial = _after(_api(checkout, route, {"number": 10, "retry": True}, request))
    fetched = _api(checkout, route, {"number": 10, "retry": True, "comparison": True}, request)
    assert fetched.exit_code == 1, fetched.stdout
    after = _after(fetched)
    assert after["last_refresh"]["outcome"] == "lender_missing"
    assert after["record"] == initial["record"]
    assert str(checkout) not in fetched.stdout
    assert not list((home / "repos").iterdir())
    assert fingerprint(checkout) == before


@pytest.mark.parametrize(
    "damage", ["future", "missing", "corrupt", "unknown", "config_future", "config_corrupt"]
)
@pytest.mark.parametrize("rate_hold", [False, True])
def test_existing_checkout_source_refuses_unknown_cache_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pull_origin: Origin,
    damage: str,
    rate_hold: bool,
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh_lists import PullDataError
    from tests.golden_harness import isolate_cli

    isolated = isolate_cli(tmp_path, monkeypatch)
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, isolated.home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    asyncio.run(checkout_module.claim_source(repository))

    from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    reset_at = "2026-09-17T12:05:00Z" if rate_hold else None
    if rate_hold:
        pull_list.write_files_refresh(
            isolated.home,
            repository.slug,
            7,
            PullRefreshStamp(outcome="rate_limited", at="2026-09-17T12:00:00Z", reset_at=reset_at),
        )
    layout = isolated.home / "layout.yml"
    config = Path(os.environ["METABROWSER_CONFIG_DIR"]) / "config.yml"
    if damage == "missing":
        layout.unlink()
    elif damage == "corrupt":
        layout.write_text("not: [valid\n")
    elif damage == "config_corrupt":
        config.write_text("not: [valid\n")
    else:
        # The layout is at f04 and the configuration, which has its own history, at f01.
        path = config if damage == "config_future" else layout
        current, future = ("f01", "f02") if damage == "config_future" else ("f04", "f05")
        replacement = "f00" if damage == "unknown" else future
        path.write_text(path.read_text().replace(f"format: {current}", f"format: {replacement}", 1))

    def snapshot(root: Path) -> dict[str, tuple[int, int, int, bytes | str | None]]:
        entries = {}
        for path in root.rglob("*"):
            status = path.lstat()
            payload = (
                path.readlink().as_posix()
                if path.is_symlink()
                else path.read_bytes()
                if path.is_file()
                else None
            )
            entries[path.relative_to(root).as_posix()] = (
                status.st_ino,
                status.st_mtime_ns,
                status.st_mode,
                payload,
            )
        return entries

    before = snapshot(isolated.home)
    config_before = snapshot(config.parent)
    assert before and config_before
    expected_state = "newer_cache" if damage in ("future", "config_future") else "cache_unwritable"
    with pytest.raises(PullDataError) as refused:
        asyncio.run(checkout_module.claim_source(repository))
    assert refused.value.state == expected_state
    if expected_state == "newer_cache":
        if damage == "config_future":
            assert "METABROWSER_CONFIG_DIR" in str(refused.value)
            assert "--cache-clear" not in str(refused.value)
        else:
            assert "Upgrade metab" in str(refused.value)
    else:
        assert str(refused.value) == "the repository could not be recorded in the cache"

    from metabrowser.builtin_plugins.github import pull_list_refresh, pull_list_route

    async def no_account() -> str:
        raise AssertionError("a refused source must not contact gh")

    monkeypatch.setattr(pull_list_refresh, "active_account", no_account)
    with pytest.raises(PullDataError) as list_refused:
        asyncio.run(pull_list_refresh.refresh_pull_list(repository, "all"))
    assert list_refused.value.state == expected_state
    view = pull_list_route.ListView(repository, None, False)
    envelope = pull_list_route.pull_list_envelope(view, pull_list_route.ListWindow("all"))
    assert envelope["last_refresh"] is not None
    assert envelope["last_refresh"]["outcome"] == expected_state
    assert not pull_list_route.refresh_wanted(view, pull_list_route.RefreshRequest("all"))
    assert snapshot(isolated.home) == before
    assert snapshot(config.parent) == config_before

    # The real file-list worker reports failed admission in memory without touching
    # the refused cache, so a visible tree does not retry on every automatic poll.
    from metabrowser.builtin_plugins.github import pull_files_refresh, pull_files_route
    from metabrowser.mirror_refresh import RefreshCoordinator

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    async def no_provider() -> str:
        raise AssertionError("a refused cache must not contact gh")

    monkeypatch.setattr(pull_files_refresh, "active_account", no_provider)

    async def attempt() -> None:
        coordinator = RefreshCoordinator()
        try:
            await pull_files_route._run_files_refresh(  # pyright: ignore[reportPrivateUsage]
                repository, 7, None, coordinator.slot
            )
        finally:
            await coordinator.aclose()

    asyncio.run(attempt())
    view = pull_files_route.FilesView(7, repository, None, False, None)
    envelope = pull_files_route.pull_files_envelope(view, pull_files_route.FilesWindow(7))
    assert envelope["last_refresh"] is not None
    assert envelope["last_refresh"]["outcome"] == expected_state
    assert envelope["last_refresh"]["message"] == str(refused.value)
    assert envelope["last_refresh"]["reset_at"] == reset_at
    assert (
        pull_files_route.files_refresh_wanted(view, pull_files_route.FilesRefreshRequest(7, False))[
            0
        ]
        is False
    )
    assert snapshot(isolated.home) == before
    assert snapshot(config.parent) == config_before
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(seconds=61))
    due, _ = pull_files_route.files_refresh_wanted(
        view, pull_files_route.FilesRefreshRequest(7, False)
    )
    assert due is (not rate_hold)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(seconds=301))
    due, _ = pull_files_route.files_refresh_wanted(
        view, pull_files_route.FilesRefreshRequest(7, False)
    )
    assert due is True


def test_future_layout_format_propagates_from_checkout_helpers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """``FutureLayoutFormatError`` is never swallowed into ``None`` or ``cache_unwritable``."""

    from metabrowser import server
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh_lists import PullDataError
    from metabrowser.cache.layout import FutureLayoutFormatError
    from metabrowser.cache.urls import GitSource
    from tests.cache_home_fixture import build_future_home

    home = tmp_path / "future-home"
    build_future_home(home)
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    source = GitSource("https", "url", CANONICAL)

    with pytest.raises(FutureLayoutFormatError):
        checkout_module._cached_store(source, home)  # pyright: ignore[reportPrivateUsage]

    server._set_root_dir(checkout)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(FutureLayoutFormatError):
        checkout_module.resolve_served_checkout(server.app)

    repository = checkout_module.CheckoutRepository(
        home, "demo-slug", "octo", "demo", source, checkout
    )
    with pytest.raises(PullDataError) as caught:
        checkout_module._claim_source(repository)  # pyright: ignore[reportPrivateUsage]
    assert caught.value.state == "newer_cache"
    assert "Upgrade metab" in str(caught.value)


def test_future_layout_format_routes_and_ref_pulls_degrade_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pull_origin: Origin,
) -> None:
    """HTTP routes return 409 ``future_format`` and optional ref badges return ``None``."""

    import logging

    from starlette.testclient import TestClient

    from metabrowser import server
    from metabrowser.builtin_plugins.github.ref_pulls import served_ref_pulls
    from tests.cache_home_fixture import build_future_home

    home = tmp_path / "future-home"
    build_future_home(home)
    before = {
        str(p.relative_to(home)): p.read_bytes() for p in sorted(home.rglob("*")) if p.is_file()
    }
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    server._set_root_dir(checkout)  # pyright: ignore[reportPrivateUsage]

    captured: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record.getMessage())

    ref_logger = logging.getLogger("metabrowser.builtin_plugins.github.ref_pulls")
    handler = _Capture(level=logging.WARNING)
    ref_logger.addHandler(handler)
    try:
        result = asyncio.run(served_ref_pulls(server.app))
    finally:
        ref_logger.removeHandler(handler)
    assert result is None
    assert any("newer format" in message for message in captured)

    with TestClient(server.app) as client:
        response = client.get("/api/plugin/github/pulls")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "future_format"
    assert "found" in body
    assert "supported" in body
    assert "Upgrade Metabrowser" in body["error"]
    after = {
        str(p.relative_to(home)): p.read_bytes() for p in sorted(home.rglob("*")) if p.is_file()
    }
    assert after == before


@pytest.mark.parametrize(
    ("variant", "expected_state"),
    [
        ("missing", "gh_missing"),
        ("too-old", "gh_too_old"),
        ("signed-out", "not_logged_in"),
    ],
)
def test_local_checkout_browsing_stays_calm_across_all_gh_setup_states(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pull_origin: Origin,
    variant: str,
    expected_state: str,
) -> None:
    """Full local-checkout browsing across ``gh_missing``, ``gh_too_old``, and
    ``not_logged_in``: files, Overview/Git, and identity routes load cleanly without
    blocking, ``POST /api/plugin/github/status`` reports the exact setup state, and
    ``GET /api/health`` stays calm (``online``) rather than flipping ``degraded``."""

    from starlette.testclient import TestClient

    from metabrowser import server
    from metabrowser.builtin_plugins.github import gh_status

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    fixture_gh = Path(__file__).parent / "fixtures" / "github-status"
    if variant == "missing":
        empty_bin = tmp_path / "empty-bin"
        empty_bin.mkdir()
        monkeypatch.setenv("PATH", str(empty_bin))
    else:
        monkeypatch.setenv("PATH", f"{fixture_gh}{os.pathsep}{os.environ.get('PATH', '')}")
        monkeypatch.setenv("FAKE_GH_STATUS", variant)
    gh_status.forget_github_status()
    server._set_root_dir(checkout)  # pyright: ignore[reportPrivateUsage]

    try:
        with TestClient(server.app) as client:
            assert client.get("/view/").status_code == 200
            assert client.get("/api/identity").json()["kind"] == "git"
            assert client.get("/api/tree?depth=1").status_code == 200
            assert client.get("/api/git/pulse?window=all&scope=default").status_code == 200
            assert client.get("/api/updates?window=all&scope=default").status_code == 200

            status_resp = client.post("/api/plugin/github/status", json={})
            assert status_resp.status_code == 200
            assert status_resp.json()["state"] == expected_state

            # Even after `gh_status` cached the optional setup state, `/api/health` stays
            # calm (`online`) on a local checkout rather than raising an outage alarm.
            health = client.get("/api/health").json()
            assert health["level"] == "online"
            github_row = next((row for row in health["subsystems"] if row["id"] == "github"), None)
            if github_row is not None:
                assert github_row["level"] == "online"
    finally:
        gh_status.forget_github_status()
