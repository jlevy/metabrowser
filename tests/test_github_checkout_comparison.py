"""Split part 2 of ``tests/test_github_checkout.py`` for balanced CI sharding."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import pulls
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    write_pull_refresh,
)
from metabrowser.cache.identity import name_suffixes
from metabrowser.cache.paths import (
    SOURCES,
    legacy_pulls_directory,
    source_pulls_catalog,
    source_pulls_directory,
)
from tests.checkout_replica import fingerprint
from tests.github_checkout_support import fresh_checkout_state as fresh_checkout_state
from tests.github_checkout_support import pub_api as _api
from tests.github_checkout_support import pub_calls as _calls
from tests.github_checkout_support import pub_checkout_repository as _checkout_repository
from tests.github_checkout_support import pub_logging_tool as _logging_tool
from tests.github_checkout_support import pub_origin_only_commit as _origin_only_commit
from tests.github_checkout_support import pub_push_unfetched_branches as _push_unfetched_branches
from tests.github_checkout_support import pub_REFRESH as _REFRESH
from tests.github_checkout_support import pub_Session as _Session
from tests.github_checkout_support import pub_slow_git as _slow_git
from tests.github_checkout_support import pub_subcommand as _subcommand
from tests.github_pull_fixture import (
    ANOTHER_READER,
    FETCHED_AT,
    READER,
    Origin,
    blob_path,
    clone_checkout,
    files_scenario,
    install_fake_gh,
    ok,
)
from tests.loop_gate import held_until
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]


def test_other_pull_read_crossing_attachment_uses_store_for_every_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from threading import Event

    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github import served_pull as served_module
    from metabrowser.builtin_plugins.github.pull_record import PullRecord, read_pull_record
    from metabrowser.mirror_refresh import RefreshCoordinator
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    entered, release = Event(), Event()
    read = served_module.served_pull

    def delayed_read(published: Any, number: int) -> served_module.ServedPull:
        held = read(published, number)
        if number == 7:
            entered.set()
            assert release.wait(10)
        return held

    monkeypatch.setattr(served_module, "served_pull", delayed_read)

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=2)
        group = checkout_module.checkout_pulls(repository)
        reading = asyncio.create_task(group.companion(7))
        try:
            assert await held_until(entered, 5)
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            await coordinator.drain(timeout_s=10)
            assert group.git_dir is not None
            release.set()
            held = await reading
            assert held.published is group.published
            assert await group.companion(7) is held
            for comparison in (False, True):
                assert (
                    checkout_module.start_pull_refresh(
                        coordinator, repository, 7, "record", comparison=comparison
                    )
                    == "started"
                )
                await coordinator.drain(timeout_s=10)
                record = read_pull_record(home, repository.slug, 7)
                assert isinstance(record, PullRecord)
                assert record.comparison is not None, record.unavailable
                assert held.published is group.published
        finally:
            release.set()
            await reading
            await coordinator.aclose()

    asyncio.run(run())


@pytest.mark.usefixtures("fresh_checkout_state")
def test_visible_core_preparation_leaves_checkout_git_and_full_records_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from tests.github_pull_fixture import catalog_entries, graph_core_data, pull_bodies, scenario
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    entry = pull_bodies(pull_origin)[7]["pull"]
    data = graph_core_data(entry)
    data["repository"]["p0"] = data["repository"].pop("pull")
    key = "graphql:visible-cores:7"
    answers = scenario(pull_origin)
    answers["api"].update(catalog_entries([entry]))
    answers["api"][key] = ok(key, {"data": data})
    for name, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(name, value)
    request = tmp_path / "request.json"
    listing = _api(checkout, "/api/plugin/github/pulls-refresh", {"retry": True}, request)
    assert listing.exit_code == 0, listing.stdout
    catalog = _after(listing)
    before = fingerprint(checkout)
    git_log = _logging_tool(tmp_path / "no-git", "git", then=None)
    monkeypatch.setenv("PATH", f"{git_log.parent}{os.pathsep}{os.environ['PATH']}")

    result = _api(
        checkout,
        "/api/plugin/github/pull-cores-prepare",
        {
            "state": catalog["list"],
            "window": {"id": "checkout-7", "generation": catalog["generation"]},
            "numbers": [7],
        },
        request,
    )
    assert result.exit_code == 0, result.stdout
    answer = _after(result)
    assert answer["record"] is None and answer["refreshing"] is False
    assert answer["core_preview"]["comparison_state"] == "not_started"
    assert answer["core_preview"]["pull"]["body"] == entry["body"]
    assert _calls(git_log) == [] and fingerprint(checkout) == before
    for source_dir in (home / SOURCES).iterdir():
        slug = source_dir.name
        # No record: not as a blob, and not as the file earlier releases kept.
        for directory in (source_pulls_directory(slug), legacy_pulls_directory(slug)):
            assert not (home / directory / "7.json").exists()
        assert blob_path(home, slug, PULL_RECORD_BLOB_KIND, "7") is None


@pytest.mark.usefixtures("fresh_checkout_state")
def test_publication_rebinds_checkout_records_to_the_claimed_slug(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.cache import acquire
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull?number=10"
    assert _api(checkout, route, None, request).payload()["state"] == "absent"
    other = clone_checkout(pull_origin, tmp_path / "other-checkout")
    assert _api(other, route, None, request).payload()["state"] == "absent"
    choose = acquire.cache_slug

    def longer_slug(transport: Any, address: str, source_id: str, **kwargs: Any) -> str:
        # Inject the admitted collision chooser; publication and route reads remain real.
        short = choose(transport, address, source_id, **kwargs)
        return short.rpartition("-")[0] + "-" + name_suffixes(source_id)[1]

    monkeypatch.setattr(acquire, "cache_slug", longer_slug)
    refreshed = _api(
        checkout, "/api/plugin/github/pull-refresh", {"number": 10, "retry": True}, request
    )
    assert refreshed.exit_code == 0, refreshed.stdout
    after = _after(refreshed)
    assert after["record"] is not None, after
    assert after["record"]["pull"]["number"] == 10
    assert _api(checkout, route, None, request).payload()["record"] == after["record"]
    assert _api(other, route, None, request).payload()["record"] == after["record"]
    listed = [
        source.name
        for source in (home / SOURCES).iterdir()
        if (home / source_pulls_catalog(source.name)).is_file()
    ]
    assert len(listed) == 1 and len(listed[0].rpartition("-")[2]) == 19
    claimed_slug = listed[0]
    assert blob_path(home, claimed_slug, PULL_RECORD_BLOB_KIND, "10") is not None


@pytest.mark.usefixtures("fresh_checkout_state")
def test_metadata_refresh_preserves_only_the_same_readers_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.pull_record import (
        PullRecord,
        read_pull_record,
        write_pull_record,
    )
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None and repository.cached is None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)

    async def run() -> None:
        published = await checkout_module._acquire_comparison(repository)  # pyright: ignore[reportPrivateUsage]
        original = await pulls.refresh_pull_request(published, 10)
        assert original.comparison is not None
        for change in ("none", "head", "base", "branch", "state", "reader", "comparison_head"):
            cached = original
            if change == "comparison_head":
                cached = original.model_copy(
                    update={"comparison": original.comparison.model_copy(update={"head": "f" * 40})}
                )
            await asyncio.to_thread(write_pull_record, home, published.slug, cached)
            pull = original.pull
            if change in ("head", "base"):
                side = getattr(pull, change).model_copy(update={"sha": "f" * 40})
                pull = pull.model_copy(update={change: side})
            elif change == "branch":
                pull = pull.model_copy(
                    update={"base": pull.base.model_copy(update={"ref": "other"})}
                )
            elif change == "state":
                pull = pull.model_copy(
                    update={"state": "closed" if pull.state == "open" else "open"}
                )
            reader = "gh:other" if change == "reader" else original.reader
            incoming = original.model_copy(
                update={"pull": pull, "reader": reader, "comparison": None}
            )

            async def account(reader: str = reader) -> str:
                return reader.removeprefix("gh:")

            async def api(
                *args: Any, change: str = change, incoming: PullRecord = incoming, **kwargs: Any
            ) -> PullRecord:
                assert (kwargs["previous"] is None) == (change == "reader")
                return incoming

            monkeypatch.setattr(pulls, "active_account", account)
            monkeypatch.setattr(pulls, "_read_api", api)
            refreshed = await pulls.refresh_pull_request(repository, 10)
            assert read_pull_record(home, published.slug, 10) == refreshed
            assert refreshed.comparison == (original.comparison if change == "none" else None), (
                change
            )
            assert refreshed.unavailable.get("comparison") == (
                None if change == "none" else "no_store"
            ), change

    asyncio.run(run())


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("outcome", ["success", "cancel", "failure"])
def test_acquisition_keeps_its_active_companion_bound_after_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, outcome: str
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.pull_record import PullRecord, read_pull_record
    from metabrowser.builtin_plugins.github.served_pull import MAX_KEPT_PULLS
    from metabrowser.mirror_refresh import RefreshCoordinator
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    acquire = checkout_module._acquire_comparison  # pyright: ignore[reportPrivateUsage]

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=1)
        entered, release = asyncio.Event(), asyncio.Event()
        state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]

        async def delayed(repository: checkout_module.CheckoutRepository) -> Any:
            entered.set()
            await release.wait()
            if outcome == "failure":
                raise pulls.PullDataError("network_error", "the origin is unavailable")
            return await acquire(repository)

        monkeypatch.setattr(checkout_module, "_acquire_comparison", delayed)
        try:
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            await asyncio.wait_for(entered.wait(), 5)
            active = state.pulls.held(10)
            assert active is not None
            for number in range(100, 100 + MAX_KEPT_PULLS):
                await state.pulls.companion(number)
            assert state.pulls.held(10) is active
            if outcome == "cancel":
                await coordinator.aclose()
            elif outcome == "failure":
                release.set()
                await coordinator.drain(timeout_s=10)
                assert active.last is not None and active.last["outcome"] == "network_error"
                assert state.pulls.git_dir is None
            else:
                release.set()
                await coordinator.drain(timeout_s=10)
                record = read_pull_record(home, repository.slug, 10)
                assert isinstance(record, PullRecord)
                assert record.comparison is not None, record.unavailable
                assert active.published is state.pulls.published
                assert (await state.pulls.companion(10)).published is state.pulls.published
            assert state.pulls.active is None
        finally:
            release.set()
            await coordinator.aclose()

    asyncio.run(run())


@pytest.mark.usefixtures("fresh_checkout_state")
def test_metadata_refresh_keeps_comparison_published_during_its_api_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None and repository.cached is None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    api = pulls._read_api  # pyright: ignore[reportPrivateUsage]

    async def run() -> None:
        published = await checkout_module._acquire_comparison(repository)  # pyright: ignore[reportPrivateUsage]
        entered, release = asyncio.Event(), asyncio.Event()
        first = True

        async def delayed(*args: Any, **kwargs: Any) -> Any:
            nonlocal first
            if first:
                first = False
                assert kwargs["previous"] is None
                entered.set()
                await release.wait()
            return await api(*args, **kwargs)

        monkeypatch.setattr(pulls, "_read_api", delayed)
        metadata = asyncio.create_task(pulls.refresh_pull_request(repository, 10))
        try:
            await asyncio.wait_for(entered.wait(), 5)
            shared = await pulls.refresh_pull_request(published, 10)
            assert shared.comparison is not None
            release.set()
            refreshed = await metadata
            assert refreshed.comparison == shared.comparison
            assert "comparison" not in refreshed.unavailable
            assert read_pull_record(home, published.slug, 10) == refreshed
        finally:
            release.set()
            await metadata

    asyncio.run(run())


@pytest.mark.usefixtures("fresh_checkout_state")
def test_conversation_alone_never_creates_a_store_or_runs_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Idle preparation needs a store a reader's Changes attached (Review D1).

    Before, an idle request acquired an overlay store, fetching every branch and tag the
    checkout lacked, and every later Conversation refresh then fetched into it: 21 Git
    calls for the idle request and 22 and 18 with 2 and 1 origin fetches for the two
    refreshes below, in review D's measurement. Mutation check: drop the store condition
    from ``start_pull_refresh`` and the route, and the idle request starts that acquisition.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.after({"number": 10, "retry": True})
    assert record["record"]["unavailable"]["comparison"] == "no_store"
    idle = session.post({"number": 10, "prepare_comparison": record["record_revision"]})
    assert idle.payload()["refresh"] == "not_due"
    for number in (9, 10):
        assert session.after({"number": number, "retry": True})["comparison_route"] is None
    assert session.git() == []
    assert not list((session.home / "repos").iterdir())
    assert fingerprint(session.checkout) == session.before


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_comparison_fetches_only_its_pull_request_into_the_attached_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Optional work costs what its comparison needs, not what the origin has since gained."""

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    stamp = session.stamp(9)
    _push_unfetched_branches(pull_origin, 25)
    refs = session.store_refs()

    stale = session.post({"number": 9, "prepare_comparison": "a" * 64})
    assert stale.payload()["refresh"] == "not_due"
    after = session.after({"number": 9, "prepare_comparison": record["record_revision"]})
    assert after["comparison_route"] is not None, after
    assert after["fetched_at"] == record["fetched_at"]
    assert after["last_refresh"] == record["last_refresh"]
    assert session.stamp(9) == stamp
    calls = session.git()
    # The head by its pull-request ref and the observed base by its commit: nothing else.
    fetches = [call.split() for call in calls if _subcommand(call) == "fetch"]
    base = record["record"]["pull"]["base"]["sha"]
    wanted = [words[-1].split(":")[0].removeprefix("+") for words in fetches]
    assert wanted == ["refs/pull/9/head", base], fetches
    assert not any(_subcommand(call) == "ls-remote" for call in calls), calls
    assert not any("later-" in ref for ref in session.store_refs())
    assert len(session.store_refs()) <= len(refs) + 1
    assert session.gh() == []

    again = session.post({"number": 9, "prepare_comparison": record["record_revision"]})
    assert again.payload()["refresh"] == "not_due"
    clicked = session.after({"number": 9, "retry": True, "comparison": True})
    assert clicked["comparison_route"] == after["comparison_route"]
    assert session.gh() == []
    assert fingerprint(session.checkout) == session.before


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_failed_idle_comparison_reports_nothing_and_is_not_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Idle work never writes the refresh stamp (Review A1).

    Before, the failure became ``last_refresh``, and Conversation said the last refresh
    failed for work the reader never asked for.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    stamp = session.stamp(9)
    moved = pull_origin.path.with_name("moved-origin.git")
    pull_origin.path.rename(moved)
    try:
        idle = session.after({"number": 9, "prepare_comparison": record["record_revision"]})
        assert idle["last_refresh"] == record["last_refresh"]
        assert idle["record_revision"] == record["record_revision"]
        assert session.stamp(9) == stamp
        assert [_subcommand(call) for call in session.git()].count("fetch") == 1
        again = session.post({"number": 9, "prepare_comparison": record["record_revision"]})
        assert again.payload()["refresh"] == "not_due"
        assert session.git() == []
    finally:
        moved.rename(pull_origin.path)
    assert session.gh() == []


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_comparison_from_the_cached_record_keeps_the_metadata_stamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Only a metadata read writes a success stamp (Review A1).

    Before, a comparison prepared from the cached record stamped success at the time of
    the click, though nothing was read from GitHub.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.after({"number": 10, "retry": True})
    stamp = session.stamp(10)
    session.gh()
    session.now(FETCHED_AT + timedelta(seconds=30))
    changes = session.after({"number": 10, "retry": True, "comparison": True})
    assert changes["comparison_route"] is not None
    assert session.gh() == []
    assert session.stamp(10) == stamp
    assert changes["last_refresh"]["at"] == "2026-09-17T12:00:00Z"


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("why", ["stale", "rate_limited", "another_reader"])
def test_changes_reads_github_first_unless_the_cached_record_is_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, why: str
) -> None:
    """A stale record, a failure since it, or another reader's record is refreshed first.

    Review A2: before, Changes prepared any cached record of the same source with
    no GitHub read, and a rate limit's stamp was replaced by a success nothing read.
    """
    from metabrowser.builtin_plugins.github.pull_record import (
        PullRefreshStamp,
        read_pull_record,
        write_pull_record,
    )

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.after({"number": 10, "retry": True})
    session.gh()
    clicked_at = FETCHED_AT + timedelta(seconds=40)
    held = session.state().pulls
    if why == "stale":
        clicked_at = FETCHED_AT + timedelta(days=2)
    elif why == "rate_limited":
        write_pull_refresh(
            held.home,
            held.slug,
            10,
            PullRefreshStamp(
                outcome="rate_limited",
                message="GitHub's API rate limit was reached",
                reset_at="2026-09-17T13:00:00Z",
                at="2026-09-17T12:00:30Z",
            ),
            expected=None,
        )
    else:
        cached = read_pull_record(held.home, held.slug, 10)
        assert not isinstance(cached, str)
        write_pull_record(
            held.home, held.slug, cached.model_copy(update={"reader": f"gh:{ANOTHER_READER}"})
        )
    session.now(clicked_at)
    changes = session.after({"number": 10, "retry": True, "comparison": True})
    assert changes["comparison_route"] is not None, changes
    assert session.gh(), "the comparison request read GitHub"
    assert changes["fetched_at"] == clicked_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert changes["last_refresh"] == {
        "outcome": "succeeded",
        "message": None,
        "reset_at": None,
        "at": changes["fetched_at"],
    }
    assert changes["record"]["reader"] == f"gh:{READER}"


@pytest.mark.usefixtures("fresh_checkout_state")
def test_attaching_a_store_keeps_the_observed_reader_for_reader_scoped_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review B2: the bind no longer forgets the reader, and no refresh follows it.

    Each check below admits data of any reader when the observed reader is ``None``, as it
    was after the bind before; the last assertions show that for the two that read cores.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_members
    from metabrowser.builtin_plugins.github.pull_core_cache import (
        read_cached_core,
        write_cached_cores,
    )
    from metabrowser.builtin_plugins.github.pull_cores import CoreRequest, cached_batch
    from metabrowser.builtin_plugins.github.pull_list import ListedRepository
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record, write_pull_record
    from metabrowser.builtin_plugins.github.served_pull import cached_comparison_record
    from tests.github_pull_fixture import list_entries, list_page, seed_catalog

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    held = session.state().pulls
    assert held.git_dir is not None
    assert held.observed_reader == f"gh:{READER}"
    published = held.published

    # The comparison and the idle job admit only the observed reader's record.
    mine = read_pull_record(held.home, held.slug, 10)
    assert not isinstance(mine, str)
    theirs = mine.model_copy(update={"reader": f"gh:{ANOTHER_READER}"})
    write_pull_record(held.home, held.slug, theirs, store_id=published.store_id)
    assert cached_comparison_record(published, held.observed_reader, 10) is None
    # An image of that record's comparison is refused: the pair is not admitted.
    from metabrowser.git.tree_source import GitPath

    envelope = session.get("/api/plugin/github/pull?number=10").payload()
    query = envelope["comparison_route"].split("?", 1)[1]
    readme = GitPath.from_display("README.md").to_wire()
    snapshot = session.get(f"/api/plugin/github/pull-image?{query}&side=new&path={readme}")
    assert snapshot.exit_code != 0, snapshot.stdout
    assert '"code": "snapshot_expired"' in snapshot.stdout, snapshot.stdout

    # Core admission and cached cores refuse another reader's catalog.
    lists = list_entries(pull_origin)
    items = [*lists[list_page("all")]["body"], *lists[list_page("all", 2)]["body"]]
    repository = ListedRepository(held.home, held.slug, "octo", "demo")
    catalog = seed_catalog(repository, items, reader=ANOTHER_READER)
    ask = CoreRequest("all", "octo", catalog.generation("all"), (10,))
    _, members = catalog_members(held.home, held.slug, "all", (10,))
    write_cached_cores(held.home, held.slug, catalog, members, {10: mine.pull}, FETCHED_AT)
    held.observe_catalog(catalog)
    assert held.observed_reader == f"gh:{READER}"
    assert cached_batch(held, ask) is None
    assert read_cached_core(held.home, held.slug, 10, reader=held.observed_reader) is None
    # The mutation: the reader the bind used to forget.
    held.observed_reader = None
    assert cached_batch(held, ask) is not None
    assert read_cached_core(held.home, held.slug, 10, reader=held.observed_reader) is not None


def test_a_catalog_from_another_account_changes_the_reader_after_a_bind() -> None:
    """Review E5: a store bind keeps the catalog the reader was observed with.

    So after ``gh auth switch`` a catalog the other account writes changes the observed
    reader whether or not a store was attached meanwhile. A bind to another source forgets
    both.
    """
    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github.pull_list import ListedRepository
    from metabrowser.builtin_plugins.github.served_pull import ServedPulls

    listed = ListedRepository(home=Path("/nonexistent"), slug="s", owner="octo", repo="demo")

    def store(source: str) -> Any:
        normalized = SimpleNamespace(normalized=source)
        return SimpleNamespace(source=normalized, home=listed.home, slug="s", git_dir=None)

    def catalog(reader: str, epoch: str) -> Any:
        return SimpleNamespace(source=listed.source, repository_id="R", reader=reader, epoch=epoch)

    readers: dict[bool, str | None] = {}
    for bind in (False, True):
        served = ServedPulls(listed)
        served.observe_catalog(catalog("gh:alice", "e1"))
        served.observe_reader(listed, "gh:alice")
        if bind:
            served.bind(store(listed.source))
        served.observe_catalog(catalog("gh:bob", "e2"))
        readers[bind] = served.observed_reader
    assert readers == {False: "gh:bob", True: "gh:bob"}
    served.bind(store("https://github.com/octo/other"))
    assert served.observed_reader is None and served.core_catalog_identity is None


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("winner_compared", [True, False])
def test_a_comparison_that_loses_publication_adopts_the_winner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, winner_compared: bool
) -> None:
    """Review A6: the checkout job adopts a record another writer published first.

    A winner with a comparison ends the request; one without it is read from GitHub again.
    """
    from metabrowser.builtin_plugins.github.pull_record import PullRecord

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    stamp = session.stamp(9)
    real = pulls.write_pull_record
    winners: list[PullRecord] = []

    def first_writer_wins(home: Any, slug: str, record: PullRecord, **kwargs: Any) -> Any:
        if record.number == 9 and not winners:
            update: dict[str, Any] = {"fetched_at": "2026-09-17T12:00:05Z"}
            if not winner_compared:
                update["comparison"] = None
            winners.append(record.model_copy(update=update))
            real(home, slug, winners[0], store_id=kwargs.get("store_id"))
        return real(home, slug, record, **kwargs)

    monkeypatch.setattr(pulls, "write_pull_record", first_writer_wins)
    changes = session.after({"number": 9, "retry": True, "comparison": True})
    assert winners
    if winner_compared:
        assert changes["fetched_at"] == "2026-09-17T12:00:05Z"
        assert changes["comparison_route"] is not None
        assert session.gh() == []
        assert session.stamp(9) == stamp
    else:
        assert session.gh(), "a winner without a comparison is read again"
        assert changes["comparison_route"] is not None


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_failed_idle_comparison_leaves_the_shared_record_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E1 on #348: idle work publishes only a computed comparison.

    The record names a base only the origin has, and the origin is gone. Before, the idle
    request wrote `fetch_failed` into the record every server reads, so Conversation said
    Changes could not be read and Changes stopped asking for the comparison by itself.
    """
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record, write_pull_record
    from metabrowser.builtin_plugins.github.served_pull import record_revision

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    held = session.state().pulls
    current = read_pull_record(held.home, held.slug, 10)
    assert not isinstance(current, str) and current.comparison is not None
    base = _origin_only_commit(pull_origin, current.pull.base.sha)
    observed = current.model_copy(
        update={
            "comparison": None,
            "unavailable": {**current.unavailable, "comparison": "no_store"},
            "pull": current.pull.model_copy(
                update={"base": current.pull.base.model_copy(update={"sha": base})}
            ),
        }
    )
    write_pull_record(held.home, held.slug, observed)
    revision = record_revision(observed.model_dump(mode="json"))
    stamp = session.stamp(10)
    moved = pull_origin.path.with_name("moved-origin.git")
    pull_origin.path.rename(moved)
    try:
        idle = session.after({"number": 10, "prepare_comparison": revision})
        assert [_subcommand(call) for call in session.git()].count("fetch") == 1
        again = session.post({"number": 10, "prepare_comparison": revision})
        assert again.payload()["refresh"] == "not_due", "the failed revision is not tried again"
    finally:
        moved.rename(pull_origin.path)
    assert read_pull_record(held.home, held.slug, 10) == observed
    assert idle["record"]["unavailable"]["comparison"] == "no_store"
    assert idle["state"] == "stale", "Changes still finds the record to ask about"
    assert session.stamp(10) == stamp and session.gh() == []


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_work_never_deepens_an_uncertain_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E1: deepening fetches more than the head and base, so only a reader's runs it."""
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record
    from metabrowser.cache.pull_refs import BaseUncertainError

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    deepened: list[int] = []

    async def uncertain(_published: Any, **kwargs: Any) -> Any:
        raise BaseUncertainError(base_commit=kwargs["base_sha"], base_from="base_sha")

    async def deepen(_published: Any, number: int, **_kwargs: Any) -> Any:
        deepened.append(number)
        raise AssertionError("idle work must not deepen")

    monkeypatch.setattr(pulls, "comparison_endpoints", uncertain)
    monkeypatch.setattr(pulls, "deepen_until_certain", deepen)
    held = session.state().pulls
    before = read_pull_record(held.home, held.slug, 9)
    session.after({"number": 9, "prepare_comparison": record["record_revision"]})
    assert deepened == []
    assert read_pull_record(held.home, held.slug, 9) == before


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("failure", ["git_unavailable", "disk_full"])
def test_a_failed_changes_is_reported_after_its_own_pending_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, failure: str
) -> None:
    """Review E3: the failure stamp describes the pending record this request wrote.

    Before, the stamp expected the record from before the request and was refused, and
    the failure was not kept in memory either, so the envelope still said `succeeded`.
    """
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record
    from metabrowser.cache.pull_refs import BaseUncertainError
    from metabrowser.git.process import GitUnavailableError

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    real_endpoints = pulls.comparison_endpoints

    async def uncertain(_published: Any, **kwargs: Any) -> Any:
        raise BaseUncertainError(base_commit=kwargs["base_sha"], base_from="base_sha")

    async def deepen(published: Any, _number: int, **kwargs: Any) -> Any:
        if failure == "git_unavailable":
            raise GitUnavailableError("could not run git: resource temporarily unavailable")
        return await real_endpoints(
            published,
            head=kwargs["head"],
            base_sha=kwargs["uncertain"].base_commit,
            base_branch=None,
            open_pull=False,
        )

    writes: list[str | None] = []
    real_write = pulls.write_pull_record

    def write(home: Any, slug: str, record: Any, **kwargs: Any) -> Any:
        if record.number == 9:
            writes.append(record.unavailable.get("comparison"))
            if failure == "disk_full" and len(writes) == 2:
                raise OSError(28, "No space left on device")
        return real_write(home, slug, record, **kwargs)

    monkeypatch.setattr(pulls, "comparison_endpoints", uncertain)
    monkeypatch.setattr(pulls, "deepen_until_certain", deepen)
    monkeypatch.setattr(pulls, "write_pull_record", write)
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    asked = _api(
        session.checkout,
        _REFRESH,
        {"number": 9, "retry": True, "comparison": True},
        session.request,
    )
    assert asked.exit_code == 1, "a one-shot request reports the failure"
    changes = _after(asked)
    held = session.state().pulls
    on_disk = read_pull_record(held.home, held.slug, 9)
    assert not isinstance(on_disk, str)
    assert on_disk.unavailable["comparison"] == "base_uncertain"
    expected = "git_failed" if failure == "git_unavailable" else "cache_unwritable"
    assert changes["last_refresh"]["outcome"] == expected
    stamp = json.loads(session.stamp(9))
    assert stamp["outcome"] == expected


@pytest.mark.usefixtures("fresh_checkout_state")
def test_changes_that_promoted_a_failing_idle_fetch_does_not_repeat_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E4: the idle failure a reader promoted becomes the reader's, fetched once.

    Before, the reader waited for the idle fetch to fail and then for its own second
    fetch: 4.21 s over two attempts in review E's run.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    calls = _slow_git(tmp_path, monkeypatch, "refs/pull/9/head", 1)
    moved = pull_origin.path.with_name("moved-origin.git")
    repository = _checkout_repository()

    async def run() -> None:
        coordinator = RefreshCoordinator()
        try:
            assert (
                checkout_module.start_pull_refresh(
                    coordinator,
                    repository,
                    9,
                    "record",
                    comparison=True,
                    eager_revision=record["record_revision"],
                )
                == "started"
            )
            for _ in range(400):
                if calls.exists():
                    break
                await asyncio.sleep(0.025)
            assert calls.exists(), "the idle fetch never started"
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 9, "record", comparison=True
                )
                == "joined"
            )
            await coordinator.drain(timeout_s=30)
        finally:
            await coordinator.aclose()

    pull_origin.path.rename(moved)
    try:
        asyncio.run(run())
    finally:
        moved.rename(pull_origin.path)
    assert len(calls.read_text().split()) == 1
    companion = session.state().pulls.held(9)
    assert companion is not None and companion.last is not None
    assert companion.last["outcome"] == "fetch_failed"


@pytest.mark.usefixtures("fresh_checkout_state")
def test_changes_waits_for_another_process_cold_open_without_a_network_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E6: a reader's acquisition waits out another process's holding nothing.

    Before, the job held one of the two network slots for the whole wait, up to
    `RESERVATION_WAIT_S`, and reported a generic message without the lock's name.
    """
    import threading

    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.cache import acquire as acquire_module
    from metabrowser.cache.identity import source_identity
    from metabrowser.cache.layout import open_cache
    from metabrowser.cache.locks import source_acquisition_lock, source_acquisition_lock_name
    from metabrowser.mirror_refresh import MAX_CONCURRENT_REFRESHES, RefreshCoordinator

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    home = tmp_path / "home"
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _s: pull_origin.url)
    monkeypatch.setattr(acquire_module, "RESERVATION_WAIT_S", 1.0)
    source = repository.git_source
    source_id = source_identity(source.transport, source.normalized)
    opened = open_cache(home).home
    ready, done = threading.Event(), threading.Event()
    held: list[Any] = []

    def other_process() -> None:
        held.append(source_acquisition_lock(opened, source_id))
        ready.set()
        done.wait(10)
        held[0].release()

    thread = threading.Thread(target=other_process)
    thread.start()
    assert ready.wait(5)
    free: list[int] = []

    async def run() -> None:
        coordinator = RefreshCoordinator()
        try:
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            key = checkout_module.checkout_job_key(repository, 10)
            while coordinator.running(key):
                free.append(coordinator.slot()._value)  # pyright: ignore[reportPrivateUsage]
                await asyncio.sleep(0.05)
        finally:
            await coordinator.aclose()

    try:
        asyncio.run(run())
    finally:
        done.set()
        thread.join(5)
    assert free and min(free) == MAX_CONCURRENT_REFRESHES
    companion = checkout_module.checkout_pulls(repository).held(10)
    assert companion is not None and companion.last is not None
    assert companion.last["outcome"] == "refreshing_elsewhere"
    assert source_acquisition_lock_name(source_id) in (companion.last["message"] or "")


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_due_automatic_refresh_promotes_idle_work_to_a_metadata_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E8: an automatic refresh no longer joins idle work that reads nothing."""
    from functools import partial

    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github import pull_route
    from metabrowser.mirror_refresh import RefreshCoordinator

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    calls = _slow_git(tmp_path, monkeypatch, "refs/pull/9/head", 2)
    repository = _checkout_repository()
    outcome: dict[str, Any] = {}

    async def run() -> None:
        coordinator = RefreshCoordinator()
        host = pull_route.PullHost(
            checkout_module.checkout_pulls(repository),
            lambda n: coordinator.running(checkout_module.checkout_job_key(repository, n)),
            partial(checkout_module.start_pull_refresh, coordinator, repository),
            partial(
                checkout_module.start_pull_refresh,
                coordinator,
                repository,
                ask="record",
                comparison=True,
            ),
            coordinator,
            lambda n, rev: checkout_module.start_pull_refresh(
                coordinator, repository, n, "record", comparison=True, eager_revision=rev
            ),
            partial(checkout_module.comparison_preparing, coordinator, repository),
        )
        try:
            idle = pull_route.RefreshRequest(9, False, prepare_comparison=record["record_revision"])
            assert await pull_route.start_refresh(host, idle) == "started"
            for _ in range(400):
                if calls.exists():
                    break
                await asyncio.sleep(0.025)
            automatic = pull_route.RefreshRequest(9, False)
            outcome["automatic"] = await pull_route.start_refresh(host, automatic)
            outcome["preparing"] = host.preparing is not None and host.preparing(9)
            await coordinator.drain(timeout_s=30)
        finally:
            await coordinator.aclose()

    asyncio.run(run())
    assert outcome == {"automatic": "joined", "preparing": False}
    assert any("pulls/9" in call for call in session.gh()), "the promoted job read GitHub"


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_reader_s_failure_is_reported_even_when_its_stamp_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E3: this server reports a failed Changes whatever the disk now holds.

    Another writer's newer observation refuses the stamp, as it should; before, the
    in-memory outcome was dropped with it, and the reader saw `succeeded`.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh_lists import PullDataError
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record, write_pull_record

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    held = session.state().pulls
    observed = read_pull_record(held.home, held.slug, 9)
    assert not isinstance(observed, str)
    newer = observed.model_copy(update={"fetched_at": "2026-09-17T12:00:05Z"})
    write_pull_record(held.home, held.slug, newer)
    stamp = session.stamp(9)

    async def run() -> Any:
        companion = await held.companion(9)
        await checkout_module._keep_comparison_failure(  # pyright: ignore[reportPrivateUsage]
            companion,
            _checkout_repository(),
            PullDataError("network_error", "the origin is unavailable"),
            expected=observed,
        )
        return companion

    companion = asyncio.run(run())
    assert session.stamp(9) == stamp, "the stamp describes no newer observation"
    assert companion.last is not None and companion.last["outcome"] == "network_error"


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("kept", [True, False], ids=["kept", "off"])
def test_the_prefetchs_attach_keeps_no_store_where_none_of_the_origin_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, kept: bool
) -> None:
    """Review B1 of #762: with ``METABROWSER_ORIGIN_STORE=0`` the Pulls tab's prefetch still
    attached the checkout's store for its lists of changed files, which fetched the origin,
    though no reader asked for a comparison. Now it attaches none and each list goes to
    GitHub; kept, it attaches the store as before."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.checkout_store import ORIGIN_STORE_ENV
    from tests.golden_harness import isolate_cli

    if kept:
        monkeypatch.delenv(ORIGIN_STORE_ENV, raising=False)
    else:
        monkeypatch.setenv(ORIGIN_STORE_ENV, "0")
    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    fetched: list[str] = []

    def origin_url(_source: object) -> str:
        fetched.append("origin")
        return pull_origin.url

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", origin_url)

    async def run() -> object:
        async with checkout_module.checkout_store_turn(repository, lambda: None):
            return await checkout_module.attach_store_for_lists(repository)

    attached = asyncio.run(run())
    state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]
    assert (attached is not None, state.pulls.git_dir is not None, bool(fetched)) == (
        kept,
        kept,
        kept,
    )


@pytest.mark.usefixtures("fresh_checkout_state", "keeps_origin_store")
def test_the_prefetchs_attach_gives_way_to_a_readers_and_binds_one_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """The prefetch attaches a checkout's store at the store turn as background work: a
    reader's comparison that starts waiting cancels it and attaches its own, and a later
    attach finds that store and binds nothing again (:mod:`.pull_prefetch`)."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    acquire = checkout_module._acquire_comparison  # pyright: ignore[reportPrivateUsage]

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=1)
        state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]
        entered = asyncio.Event()
        calls = 0

        async def delayed(repository: checkout_module.CheckoutRepository) -> Any:
            nonlocal calls
            calls += 1
            if calls == 1:
                # The prefetch's attach waits here until a reader preempts it.
                entered.set()
                await asyncio.Event().wait()
            return await acquire(repository)

        monkeypatch.setattr(checkout_module, "_acquire_comparison", delayed)

        async def prefetch_attach() -> object:
            me = asyncio.current_task()
            assert me is not None
            async with checkout_module.checkout_store_turn(repository, me.cancel):
                return await checkout_module.attach_store_for_lists(repository)

        background = asyncio.create_task(prefetch_attach())
        try:
            await asyncio.wait_for(entered.wait(), 5)
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            await asyncio.wait((background,), timeout=5)
            assert background.cancelled()
            await coordinator.drain(timeout_s=10)
            bound = state.pulls.published
            assert state.pulls.git_dir is not None
            again = asyncio.create_task(prefetch_attach())
            assert await asyncio.wait_for(again, 5) is bound
            assert state.pulls.published is bound
            assert calls == 2
        finally:
            background.cancel()
            await coordinator.aclose()

    asyncio.run(run())
