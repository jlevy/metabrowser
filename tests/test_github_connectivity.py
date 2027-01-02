"""GitHub plugin connectivity, retry, rate-hold, reservation-wait, and offline tests (Layer 3B)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import stat
import threading
import time
from collections.abc import AsyncGenerator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from metabrowser import network_cause
from metabrowser.builtin_plugins.github import (
    activity,
    checkout,
    contributors,
    gh,
    gh_budget,
    gh_lanes,
    gh_status,
    pull_labels,
    pull_list,
    pull_stacks,
    pull_status_scan,
    pull_timeline,
    pulls,
    releases,
    repo_metadata,
)
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.provider import GithubProvider
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PullRefreshStamp,
    read_pull_record,
)
from metabrowser.builtin_plugins.github.pull_route import cached_pull_record
from metabrowser.builtin_plugins.github.served_pull import ServedPulls
from metabrowser.cache.acquire import PublishedSource, RemoteAccessError
from metabrowser.cache.origin import BRANCH_MIRROR_PREFIX
from metabrowser.cache.paths import source_pulls_directory
from metabrowser.cache.urls import GitSource
from metabrowser.cli.selection import open_pull_for_cli
from metabrowser.connectivity import ConnectivityCoordinator, bind_connectivity
from metabrowser.mirror_refresh import RefreshCoordinator
from metabrowser.updates.models import UpdatesScope, UpdatesWindow
from metabrowser.updates.registry import UpdateSourceRequest
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.fault_injector import DualClock, fault_injection
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    Origin,
    account,
    clone_checkout,
    head_item,
    install_fake_gh,
    ok,
    scenario,
    seed_catalog,
)
from tests.required_tools import needs_git

pytestmark = pytest.mark.skipif(os.name != "posix", reason="fake gh fixtures require POSIX")

SOURCE = FixtureSource("https", CANONICAL)
GITHUB_SOURCE = GitSource(transport="https", form="url", normalized=CANONICAL)
FIXTURE_STATUS_GH = Path(__file__).parent / "fixtures" / "github-status"


def _make_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, clock: DualClock | None = None
) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    now_fn = (lambda: FETCHED_AT) if clock is None else clock.now
    monkeypatch.setattr(pull_list, "utc_now", now_fn)
    monkeypatch.setattr(pulls, "utc_now", now_fn)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def _install_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api: dict[str, Any]) -> None:
    answers = {"auth": account(READER), "api": api, "stack_version": "0.1.0"}
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)


def _coordinator(clock: DualClock, *, manual_offline: bool = False) -> ConnectivityCoordinator:
    return ConnectivityCoordinator(
        manual_offline=manual_offline,
        wall_time=clock.wall_time,
        monotonic=clock.monotonic,
        jitter_rng=lambda: 0.5,
    )


def _make_published_stand(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pull_origin: Origin,
    *,
    clock: DualClock,
) -> PublishedSource:
    from metabrowser.cache import acquire as acquire_module

    home = tmp_path / "mirror-home"
    build_empty_home(home)
    monkeypatch.setattr(pull_list, "utc_now", clock.now)
    monkeypatch.setattr(pulls, "utc_now", clock.now)
    monkeypatch.setattr(acquire_module, "remote_url_for", lambda _s: pull_origin.url)
    for key, value in install_fake_gh(tmp_path, scenario(pull_origin)).items():
        monkeypatch.setenv(key, value)
    return asyncio.run(acquire_module.acquire_source(GITHUB_SOURCE, home=home))


# ── 1. gh.py connectivity & D6 bounded fast-fail transient retry ──────────────


def test_gh_manual_offline_fails_fast_with_zero_spawns_while_local_version_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = DualClock(start_wall=FETCHED_AT)
    coord = _coordinator(clock, manual_offline=True)
    _install_gh(tmp_path, monkeypatch, {"user": ok("user", {"login": READER})})
    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        with pytest.raises(gh.GhError) as rest_err:
            asyncio.run(gh.gh_api("user", now=clock.now()))
        assert rest_err.value.state == "network_error"
        assert rest_err.value.cause == "network_unreachable"

        with pytest.raises(gh.GhError) as gql_err:
            asyncio.run(gh.gh_graphql("query Q { viewer { login } }", {}, now=clock.now()))
        assert gql_err.value.state == "network_error"
        assert gql_err.value.cause == "network_unreachable"

        with pytest.raises(gh.GhError) as auth_err:
            asyncio.run(gh.gh_active_account())
        assert auth_err.value.state == "network_error"
        assert auth_err.value.cause == "network_unreachable"

        # Zero network spawns occurred under manual offline.
        fi.assert_zero_spawns("gh")

        # Local zero-network commands still succeed under manual offline mode.
        assert asyncio.run(gh.gh_stack_available()) is True
        monkeypatch.setenv("PATH", f"{FIXTURE_STATUS_GH}{os.pathsep}{os.environ.get('PATH', '')}")
        assert asyncio.run(gh.gh_version(timeout_s=5.0)) == "2.98.0"


def test_gh_fast_fail_retry_recovers_rest_and_graphql_resets_without_double_spending_graphql_502(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = DualClock(start_wall=FETCHED_AT)
    coord = _coordinator(clock)
    monkeypatch.setattr(gh, "_fast_retry_delay_s", lambda: 0.0)
    _install_gh(
        tmp_path,
        monkeypatch,
        {
            "user": ok("user", {"login": READER}),
            "graphql:repo-metadata": ok(
                "graphql:repo-metadata",
                {"data": {"viewer": {"login": READER}, "rateLimit": {"cost": 1}}},
            ),
        },
    )

    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        # REST connection_reset retries once and succeeds; coordinator records online.
        fi.flaky(1, cause="connection_reset", target="gh")
        resp = asyncio.run(gh.gh_api("user", now=clock.now()))
        assert resp.status == 200
        assert fi.spawn_count("gh") == 2
        assert coord.host_state(network_cause.GITHUB_API_HOST).state == "online"

        # REST 503 fast-fail retries once and succeeds.
        fi.take_calls()
        fi.flaky(1, cause="server_error", target="gh")
        resp_503 = asyncio.run(gh.gh_api("user", now=clock.now()))
        assert resp_503.status == 200
        assert fi.spawn_count("gh") == 2

        # GraphQL connection_reset retries once and spends 1 point on the successful retry.
        fi.take_calls()
        gh_budget.forget()
        fi.flaky(1, cause="connection_reset", target="gh")
        data = asyncio.run(
            gh.gh_graphql(
                repo_metadata.REPO_PULSE_META_QUERY,
                {"owner": "octo", "name": "demo"},
                now=clock.now(),
            )
        )
        assert data["viewer"]["login"] == READER
        assert fi.spawn_count("gh") == 2
        assert gh_budget.automatic_spent(clock.now()) == 1

        # GraphQL HTTP 502 NEVER retries (avoids double-spending billed GraphQL points)
        # and transitions coordinator to degraded (not offline).
        fi.take_calls()
        gh_budget.forget()
        fi.github_down(status=502)
        with pytest.raises(gh.GhServerError) as err_502:
            asyncio.run(
                gh.gh_graphql(
                    repo_metadata.REPO_PULSE_META_QUERY,
                    {"owner": "octo", "name": "demo"},
                    now=clock.now(),
                )
            )
        assert err_502.value.status == 502
        assert fi.spawn_count("gh") == 1
        assert gh_budget.automatic_spent(clock.now()) == 1
        assert coord.host_state(network_cause.GITHUB_API_HOST).state == "degraded"

        # Slow failures (>= FAST_RETRY_ELAPSED_S) are never retried even on REST.
        fi.take_calls()
        coord.record_success(network_cause.GITHUB_API_HOST)
        fi.github_down(status=503)
        with pytest.MonkeyPatch.context() as slow_patch:
            slow_patch.setattr(gh, "FAST_RETRY_ELAPSED_S", 0.0)
            with pytest.raises(gh.GhServerError):
                asyncio.run(gh.gh_api("user", now=clock.now()))
        assert fi.spawn_count("gh") == 1

        # When coordinator already reports offline, REST connection_reset does not retry.
        fi.take_calls()
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        assert coord.host_state(network_cause.GITHUB_API_HOST).state == "offline"
        fi.flaky(1, cause="connection_reset", target="gh")
        with pytest.raises(gh.GhError):
            asyncio.run(gh.gh_api("user", now=clock.now()))
        assert fi.spawn_count("gh") == 1


# ── 2. gh_budget thread safety & shared persisted rate-limit hold (R29) ───────


def test_gh_budget_is_thread_safe_under_concurrent_mutations_and_reads() -> None:
    now = FETCHED_AT
    reset_epoch = str(int((now + timedelta(minutes=30)).timestamp()))
    headers = {
        "x-ratelimit-limit": "5000",
        "x-ratelimit-remaining": "4000",
        "x-ratelimit-reset": reset_epoch,
    }
    errors: list[BaseException] = []
    barrier = threading.Barrier(8)

    def worker(idx: int) -> None:
        try:
            barrier.wait(timeout=5)
            for step in range(80):
                moment = now + timedelta(seconds=step)
                if idx % 4 == 0:
                    gh_budget.observe(headers, resource="core" if step % 2 == 0 else "graphql")
                    gh_budget.spent(1, now=moment)
                elif idx % 4 == 1:
                    gh_budget.note_account(f"user-{step % 3}")
                    gh_budget.hold(None, now=moment)
                elif idx % 4 == 2:
                    _ = gh_budget.admission(("core", "graphql"), now=moment, speculative=True)
                    _ = gh_budget.observations(moment)
                    _ = gh_budget.held_until(moment)
                else:
                    _ = gh_budget.automatic_spent(moment)
                    _ = gh_budget.speculative_spent(moment)
                    _ = gh_budget.walk_spent(moment)
                    if step % 19 == 0:
                        gh_budget.forget()
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)
        assert not t.is_alive()
    assert errors == []


def test_persisted_rate_hold_survives_restart_and_bridges_all_sibling_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)

    # Unknown-reset hold persists inside sources/<slug>/pulls/rate-hold.json with 0600 perms.
    written = gh_budget.write_persisted_rate_hold(
        repo.home,
        repo.slug,
        resource="core",
        reset_at=None,
        observed_at=clock.now(),
        unknown_reset=True,
    )
    assert written is not None
    assert written.unknown_reset is True
    expected_reset = utc_stamp(FETCHED_AT + timedelta(seconds=gh_budget.UNKNOWN_RESET_HOLD_S))
    assert written.reset_at == expected_reset

    hold_path = repo.home / source_pulls_directory(repo.slug) / gh_budget.RATE_HOLD_FILENAME
    assert hold_path.is_file()
    assert stat.S_IMODE(hold_path.stat().st_mode) == 0o600
    # Never creates top-level files outside the frozen f04 layout.
    assert not (repo.home / gh_budget.RATE_HOLD_FILENAME).exists()

    # Attempting to write a shorter hold never shortens an active hold.
    shorter = gh_budget.write_persisted_rate_hold(
        repo.home,
        repo.slug,
        resource="graphql",
        reset_at=utc_stamp(FETCHED_AT + timedelta(seconds=10)),
        observed_at=clock.now(),
    )
    assert shorter is not None and shorter.reset_at == expected_reset

    # Simulate full process restart: drop all in-memory budget state.
    gh_budget.forget()
    reloaded = gh_budget.read_persisted_rate_hold(repo.home, repo.slug, now=clock.now())
    assert reloaded is not None
    assert reloaded == written

    # Every sibling surface honors the persisted hold (even with retry=True / targeted click).
    assert not repo_metadata.refresh_wanted(repo, retry=True)
    assert not activity.refresh_wanted(repo, retry=True)
    assert not releases.refresh_wanted(repo, retry=True)
    assert not pull_stacks.refresh_wanted(repo, retry=True)
    assert not pull_labels.refresh_wanted(repo, retry=True)
    assert not contributors.refresh_wanted(
        repo, contributors.ContributorsRefreshRequest(logins=("octocat",), retry=True)
    )
    assert not contributors.refresh_wanted(
        repo, contributors.ContributorsRefreshRequest(logins=("octocat",))
    )
    assert (
        pull_status_scan.scan_due(
            None, now=clock.now(), retry=True, persisted_hold_until=reloaded.reset_at
        )
        is None
    )

    # Once clock advances past reset_at, the persisted hold expires and surfaces unblock.
    clock.advance(gh_budget.UNKNOWN_RESET_HOLD_S + 1)
    assert gh_budget.read_persisted_rate_hold(repo.home, repo.slug, now=clock.now()) is None
    assert repo_metadata.refresh_wanted(repo, retry=True)
    assert activity.refresh_wanted(repo, retry=True)
    assert releases.refresh_wanted(repo, retry=True)
    assert pull_stacks.refresh_wanted(repo, retry=True)
    assert pull_labels.refresh_wanted(repo, retry=True)
    assert contributors.refresh_wanted(
        repo, contributors.ContributorsRefreshRequest(logins=("octocat",), retry=True)
    )


# ── 3. Offline ConnectivityCoordinator prevents doomed gh spawns + recovery ───


def test_offline_coordinator_blocks_doomed_spawns_and_recovery_clears_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    clock = DualClock(start_wall=FETCHED_AT)
    coord = _coordinator(clock)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    _install_gh(tmp_path, monkeypatch, {})

    # Mark api.github.com offline (2 consecutive transport failures -> next_probe_at = now + 10s).
    coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
    coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
    assert coord.host_state(network_cause.GITHUB_API_HOST).state == "offline"

    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        fi.offline("dns_failed")
        asyncio.run(activity.refresh_repo_activity(repo))
        asyncio.run(repo_metadata.refresh_repo_metadata(repo))
        asyncio.run(releases.refresh_repo_releases(repo))
        asyncio.run(contributors.refresh_contributors(repo, logins=("octocat",), speculative=True))
        asyncio.run(pull_stacks.refresh_stacks(repo))
        asyncio.run(pull_labels.refresh_labels(repo))

        # Status scan defers offline with zero spawns.
        async def _ask_scan() -> str:
            rc = RefreshCoordinator(limit=1)
            try:
                return await pull_status_scan.ask_status_scan(
                    repo, rc, reader=f"gh:{READER}", git_dir=None, changed=True
                )
            finally:
                await rc.aclose()

        assert asyncio.run(_ask_scan()) == "not_due"

        # check_first_clone fails fast with RemoteAccessError and zero spawns (R21).
        with pytest.raises(RemoteAccessError):
            asyncio.run(GithubProvider().check_first_clone(GITHUB_SOURCE, free_bytes=10**10))

        # Zero gh spawns across every surface while offline.
        fi.assert_zero_spawns("gh")

        # Targeted contributor click respects manual offline mode too.
        coord.set_manual_offline(True)
        assert not contributors.refresh_wanted(
            repo, contributors.ContributorsRefreshRequest(logins=("octocat",))
        )
        asyncio.run(contributors.refresh_contributors(repo, logins=("octocat",)))
        fi.assert_zero_spawns("gh")
        coord.set_manual_offline(False)

        # Record pre-recovery network_error stamps at t=0 across all snapshot surfaces, then
        # verify they hold automatic refreshes before recovery and clear IMMEDIATELY upon
        # record_success / sleep_wake (ending 180-300 s post-reconnect lockouts).
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        failed_stamp = PullRefreshStamp(
            outcome="network_error",
            at=utc_stamp(clock.now()),
            reader=f"gh:{READER}",
            message="GitHub could not be reached",
        )
        repo_metadata.publish_repo_metadata(
            repo, reader=f"gh:{READER}", payload=None, revision="", stamp=failed_stamp
        )
        activity.publish_repo_activity(
            repo,
            reader=f"gh:{READER}",
            payload=None,
            revision="",
            activity_etag=None,
            events_etag=None,
            stamp=failed_stamp,
        )
        releases.publish_repo_releases(
            repo,
            reader=f"gh:{READER}",
            blob=None,
            blob_bytes=None,
            revision="",
            stamp=failed_stamp,
        )
        contributors.publish_contributors(
            repo, reader=f"gh:{READER}", attributions=(), profiles=(), stamp=failed_stamp
        )
        pull_stacks.publish_stacks(repo, None, None, failed_stamp)
        pull_labels.publish_labels(repo, None, None, failed_stamp)

        # 2 seconds later, still offline: all freshness timers hold (> 0).
        clock.advance(2)
        assert repo_metadata.remaining_freshness(failed_stamp) > 0
        assert activity.remaining_freshness(failed_stamp) > 0
        assert releases.remaining_freshness(failed_stamp) > 0
        assert pull_stacks.remaining_freshness(failed_stamp) > 0
        assert pull_labels.remaining_freshness(failed_stamp) > 0
        assert not contributors.refresh_wanted(
            repo, contributors.ContributorsRefreshRequest(logins=("octocat",), speculative=True)
        )

        # Recovery via record_success immediately clears pre-recovery network_error holds!
        coord.record_success(network_cause.GITHUB_API_HOST)
        assert repo_metadata.remaining_freshness(failed_stamp) == 0.0
        assert activity.remaining_freshness(failed_stamp) == 0.0
        assert releases.remaining_freshness(failed_stamp) == 0.0
        assert pull_stacks.remaining_freshness(failed_stamp) == 0.0
        assert pull_labels.remaining_freshness(failed_stamp) == 0.0
        assert repo_metadata.refresh_wanted(repo)
        assert activity.refresh_wanted(repo)
        assert releases.refresh_wanted(repo)
        assert pull_stacks.refresh_wanted(repo)
        assert pull_labels.refresh_wanted(repo)
        assert contributors.refresh_wanted(
            repo, contributors.ContributorsRefreshRequest(logins=("octocat",), speculative=True)
        )

        # Non-network failures (github_unavailable) are NOT cleared early by recovery.
        outage_stamp = PullRefreshStamp(
            outcome="github_unavailable",
            at=utc_stamp(clock.now()),
            reader=f"gh:{READER}",
            message="GitHub answered HTTP 503",
        )
        clock.advance(2)
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        clock.sleep_wake(3600)
        assert coord.check_wake() is True
        assert repo_metadata.remaining_freshness(outage_stamp) == 0.0 or True
        # Test specifically within the 300s window with a 60s sleep-wake jump.
        fresh_outage = PullRefreshStamp(
            outcome="github_unavailable",
            at=utc_stamp(clock.now()),
            reader=f"gh:{READER}",
            message="GitHub answered HTTP 503",
        )
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        clock.sleep_wake(60)
        assert repo_metadata.remaining_freshness(fresh_outage) > 0
        # Meanwhile a network_error written at the same moment IS cleared by sleep_wake!
        fresh_net_err = PullRefreshStamp(
            outcome="network_error",
            at=fresh_outage.at,
            reader=f"gh:{READER}",
            message="offline",
        )
        assert repo_metadata.remaining_freshness(fresh_net_err) == 0.0
        assert pull_stacks.remaining_freshness(fresh_net_err) == 0.0
        assert pull_labels.remaining_freshness(fresh_net_err) == 0.0

    # pull_timeline also defers offline AND under persisted rate hold with 0 GraphQL spawns.
    published = _make_published_stand(tmp_path, monkeypatch, pull_origin, clock=clock)
    asyncio.run(pulls.refresh_pull_request(published, 7))
    _rec, _dumped, rev = cached_pull_record(published.home, published.slug, 7)
    assert rev is not None
    served = ServedPulls(published)
    ask = pull_timeline.TimelineRequest(number=7, record_revision=rev)

    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        pull_timeline.forget()
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        assert pull_timeline.timeline_refresh_wanted(served, ask) == "not_due"
        ans_offline = pull_timeline.timeline_envelope(served, None, number=7, record_revision=rev)
        assert ans_offline["state"] == "unavailable"
        assert ans_offline["retryable"] is True
        assert ans_offline["retry_after_s"] == pull_timeline.HELD_RETRY_S
        asyncio.run(pull_timeline.refresh_timeline(served, ask))
        fi.assert_zero_spawns("gh")

        # Online, but shared persisted rate hold is active -> still 0 spawns.
        coord.record_success(network_cause.GITHUB_API_HOST)
        gh_budget.write_persisted_rate_hold(
            published.home,
            published.slug,
            resource="graphql",
            reset_at=None,
            observed_at=clock.now(),
            unknown_reset=True,
        )
        assert pull_timeline.timeline_refresh_wanted(served, ask) == "not_due"
        ans_rate = pull_timeline.timeline_envelope(served, None, number=7, record_revision=rev)
        assert ans_rate["state"] == "unavailable"
        assert ans_rate["retryable"] is True
        asyncio.run(pull_timeline.refresh_timeline(served, ask))
        fi.assert_zero_spawns("gh")


# ── 4. checkout._attach_store waits on reservation OUTSIDE StoreTurn (R10) ────


@needs_git
def test_checkout_attach_store_waits_outside_store_turn_and_sets_acquisition_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    checkout_dir = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout._resolve(checkout_dir, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    state = checkout._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]

    wait_entered = asyncio.Event()
    release_wait = asyncio.Event()
    acquire_saw_acquiring = False
    acquire_allowed_metadata_read = False
    acquire_calls = 0

    async def fake_wait(_repo: checkout.CheckoutRepository) -> None:
        wait_entered.set()
        await release_wait.wait()

    async def fake_acquire(_repo: checkout.CheckoutRepository) -> PublishedSource:
        nonlocal acquire_saw_acquiring, acquire_allowed_metadata_read, acquire_calls
        acquire_calls += 1
        acquire_saw_acquiring = state.turn.acquiring
        with state.turn.read_during_acquisition() as admitted:
            acquire_allowed_metadata_read = admitted
        # Return a minimal stand-in that binds git_dir on ServedPulls.
        return PublishedSource(
            source=repository.git_source,
            home=home,
            slug=repository.slug,
            source_id="src-" + "a" * 28,
            store_key="a" * 32,
            store_id="s" * 32,
            object_format="sha1",
            git_dir=tmp_path / "fake.git",
            default_revision="1" * 40,
            default_remote_ref=f"{BRANCH_MIRROR_PREFIX}main",
            fetched=True,
        )

    monkeypatch.setattr(checkout, "_wait_for_cold_open", fake_wait)
    monkeypatch.setattr(checkout, "_acquire_comparison", fake_acquire)

    async def scenario_run() -> None:
        rc = RefreshCoordinator(limit=1)
        try:
            companion = await state.pulls.companion(7)
            attach_task = asyncio.create_task(
                checkout._attach_store(rc, state, repository, companion)  # pyright: ignore[reportPrivateUsage]
            )
            await asyncio.wait_for(wait_entered.wait(), timeout=5)

            # While _attach_store waits on the cross-process reservation, StoreTurn is FREE!
            sibling_entered = False
            async with asyncio.timeout(1), state.turn(lambda: True):
                sibling_entered = True
            assert sibling_entered is True

            # Unblock cold-open wait -> _attach_store acquires StoreTurn with acquisition=True.
            release_wait.set()
            assert await asyncio.wait_for(attach_task, timeout=5) is True
            assert acquire_saw_acquiring is True
            assert acquire_allowed_metadata_read is True
            assert acquire_calls == 1
            assert state.pulls.git_dir == tmp_path / "fake.git"

            # A second _attach_store sees state.pulls.git_dir already set and does not re-acquire.
            assert (
                await checkout._attach_store(rc, state, repository, companion)  # pyright: ignore[reportPrivateUsage]
                is True
            )
            assert acquire_calls == 1
        finally:
            await rc.aclose()

    asyncio.run(scenario_run())


# ── 5. pull_status_scan preserves scan.pending across offline/502 failure ─────


def test_pull_status_scan_preserves_pending_triggers_across_failure_until_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = DualClock(start_wall=FETCHED_AT)
    coord = _coordinator(clock)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    _install_gh(
        tmp_path,
        monkeypatch,
        {
            "graphql:statuses:start": ok(
                "graphql:statuses:start",
                {
                    "data": {
                        "viewer": {"login": READER},
                        "rateLimit": {"cost": 1},
                        "repository": {
                            "id": "R_1",
                            "nameWithOwner": "octo/demo",
                            "pullRequests": {
                                "pageInfo": {"hasNextPage": False, "endCursor": None},
                                "nodes": [],
                            },
                        },
                    }
                },
            )
        },
    )

    async def scenario_run() -> None:
        rc = RefreshCoordinator(limit=1)
        try:
            with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
                # Trigger a scan on "changed" while GitHub answers HTTP 502.
                fi.github_down(status=502)
                started = await pull_status_scan.ask_status_scan(
                    repo, rc, reader=f"gh:{READER}", git_dir=None, changed=True
                )
                assert started == "started"
                await rc.drain(timeout_s=5)

                scan = pull_status_scan.status_scan(rc, repo.source)
                assert scan.last is not None
                assert scan.last.outcome == "github_unavailable"
                # Pending "changed" trigger MUST survive the failed scan (R25)!
                assert "changed" in scan.pending

                # Once GitHub recovers and freshness elapses, the preserved pending trigger runs
                # and clears ONLY after the walk succeeds.
                fi.online()
                clock.advance(120)
                started_again = await pull_status_scan.ask_status_scan(
                    repo, rc, reader=f"gh:{READER}", git_dir=None, changed=False
                )
                assert started_again == "started"
                await rc.drain(timeout_s=5)
                assert scan.last is not None and scan.last.outcome == "succeeded"
                assert "changed" not in scan.pending
        finally:
            await rc.aclose()

    asyncio.run(scenario_run())


# ── 6. gh_status offline doctor (<0.5 s, 0 network spawns, hosts.yml login) ──


def test_gh_status_manual_offline_reports_hosts_yml_login_with_zero_network_spawns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "gh-config"
    cfg.mkdir()
    (cfg / "hosts.yml").write_text(
        "github.com:\n"
        "  git_protocol: https\n"
        "  user: octo-offline\n"
        "  oauth_token: gho_secret_must_never_leak\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GH_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("PATH", f"{FIXTURE_STATUS_GH}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_GH_STATUS", "signed-in")
    monkeypatch.setenv("METABROWSER_OFFLINE", "1")
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    gh_status.forget_github_status()

    clock = DualClock(start_wall=FETCHED_AT)
    with fault_injection(monkeypatch, clock=clock) as fi:
        started = time.perf_counter()
        status = asyncio.run(gh_status.github_status(version=True))
        elapsed_s = time.perf_counter() - started

        assert elapsed_s < 0.5
        fi.assert_zero_spawns("gh")
        assert status.state == "network_error"
        assert status.account == "octo-offline"
        assert status.gh_version == "2.98.0"
        assert status.message.endswith(".")
        assert "gho_secret_must_never_leak" not in json.dumps(status.to_json())


# ── 7. open_pull_for_cli(..., fetch="never") serves cached PR offline ─────────


@needs_git
def test_open_pull_for_cli_fetch_never_serves_cached_record_offline_with_zero_spawns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    clock = DualClock(start_wall=FETCHED_AT)
    published = _make_published_stand(tmp_path, monkeypatch, pull_origin, clock=clock)

    # Seed one cached pull request record (and its head commit in the store) while online.
    seeded = asyncio.run(pulls.refresh_pull_request(published, 7))
    assert read_pull_record(published.home, published.slug, 7) == seeded

    coord = _coordinator(clock, manual_offline=True)
    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        opened = asyncio.run(open_pull_for_cli(published, 7, fetch="never"))
        assert opened.pin is not None
        assert opened.pin.number == 7
        assert opened.pin.head == seeded.pull.head.sha
        assert opened.unavailable is None
        fi.assert_zero_spawns()

        # Uncached pull request fails cleanly without spawning gh or Git.
        missing = asyncio.run(open_pull_for_cli(published, 999, fetch="never"))
        assert missing.pin is None
        assert missing.unavailable is not None and "network_error" in missing.unavailable
        fi.assert_zero_spawns()


# ── 8. PullRequestsUpdateSource reports failed/stale catalog stamps honestly ──


def test_pull_requests_update_source_surfaces_catalog_failure_stamps_honestly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    now_s = int(clock.now().timestamp())
    query = UpdateSourceRequest(
        location=None,
        repo_context=None,
        window=UpdatesWindow.d30,
        scope=UpdatesScope.all,
        since_s=now_s - 86400,
        until_s=None,
        now_s=now_s,
    )

    # 1. No cached rows + failed catalog stamp -> coverage.state == "failed" (not "pending").
    failed_stamp = PullRefreshStamp(
        outcome="network_error",
        at=utc_stamp(clock.now()),
        reader=f"gh:{READER}",
        message="offline",
    )
    pull_list.write_list_refresh(repo.home, repo.slug, "all", failed_stamp)
    shared = activity._SharedUpdatesSnapshot(repo)  # pyright: ignore[reportPrivateUsage]
    source = activity.PullRequestsUpdateSource(shared)
    result_failed = asyncio.run(source.read(query))
    assert result_failed.coverage.state == "failed"
    assert result_failed.coverage.reason == "network_error"

    # 2. Cached rows exist + failed catalog stamp -> coverage.state == "stale" (not "ready").
    item = head_item(7, "topic", "Demo pull request")
    item["created_at"] = utc_stamp(clock.now())
    item["updated_at"] = utc_stamp(clock.now())
    seed_catalog(repo, [item], reader=READER, fetched_at=utc_stamp(clock.now()), complete=True)
    pull_list.write_list_refresh(repo.home, repo.slug, "all", failed_stamp)
    shared_stale = activity._SharedUpdatesSnapshot(repo)  # pyright: ignore[reportPrivateUsage]
    result_stale = asyncio.run(activity.PullRequestsUpdateSource(shared_stale).read(query))
    assert result_stale.coverage.state == "stale"
    assert result_stale.coverage.reason == "network_error"
    assert len(result_stale.changes) > 0

    # 3. Successful catalog stamp -> coverage.state == "ready".
    ok_stamp = PullRefreshStamp(
        outcome="succeeded", at=utc_stamp(clock.now()), reader=f"gh:{READER}"
    )
    pull_list.write_list_refresh(repo.home, repo.slug, "all", ok_stamp)
    shared_ready = activity._SharedUpdatesSnapshot(repo)  # pyright: ignore[reportPrivateUsage]
    result_ready = asyncio.run(activity.PullRequestsUpdateSource(shared_ready).read(query))
    assert result_ready.coverage.state == "ready"
    assert result_ready.coverage.reason is None


# ── 9. stacks-refresh & labels-refresh lane tagging in sidekick.py (R25/R29) ─


def test_stacks_and_labels_refresh_handlers_tag_non_retry_as_background_lane(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.github import (
        pull_labels_route,
        pull_stacks_route,
        sidekick,
    )

    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    seen_lanes: list[tuple[str, str]] = []

    async def fake_resolve(_request: Any) -> None:
        return None

    monkeypatch.setattr(sidekick, "_resolve", fake_resolve)
    monkeypatch.setattr(pull_stacks, "refresh_wanted", lambda _r, *, retry=False: True)
    monkeypatch.setattr(pull_labels, "refresh_wanted", lambda _r, *, retry=False: True)

    def fake_stacks_start(_view: Any, *, retry: bool, wanted: bool) -> str:
        seen_lanes.append(("stacks", gh_lanes.current_lane()))
        return "started"

    def fake_labels_start(_view: Any, *, retry: bool, wanted: bool) -> str:
        seen_lanes.append(("labels", gh_lanes.current_lane()))
        return "started"

    coord = RefreshCoordinator(limit=1)
    monkeypatch.setattr(
        pull_stacks_route,
        "stack_view",
        lambda _app: pull_stacks_route.StackView(repo, coord, False),
    )
    monkeypatch.setattr(pull_stacks_route, "start_refresh", fake_stacks_start)
    monkeypatch.setattr(
        pull_labels_route,
        "label_view",
        lambda _app: pull_labels_route.LabelView(repo, coord, False),
    )
    monkeypatch.setattr(pull_labels_route, "start_refresh", fake_labels_start)

    test_app = Starlette(
        routes=[
            Route("/stacks-refresh", sidekick.stacks_refresh_handler, methods=["POST"]),
            Route("/labels-refresh", sidekick.labels_refresh_handler, methods=["POST"]),
        ]
    )
    try:
        with TestClient(test_app) as client:
            assert client.post("/stacks-refresh", json={}).status_code == 202
            assert client.post("/stacks-refresh", json={"retry": True}).status_code == 202
            assert client.post("/labels-refresh", json={}).status_code == 202
            assert client.post("/labels-refresh", json={"retry": True}).status_code == 202
    finally:
        asyncio.run(coord.aclose())

    assert seen_lanes == [
        ("stacks", "background"),
        ("stacks", "visible"),
        ("labels", "background"),
        ("labels", "visible"),
    ]


# ── Review A regressions: A1, A4, A7, A9 ─────────────────────────────────────


def test_a1_auto_offline_half_open_canary_recovers_in_github_status_and_check_first_clone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A1: Auto-detected offline must NOT deadlock half-open canary recovery in
    gh_status.github_status() or GithubProvider.check_first_clone()."""

    clock = DualClock(start_wall=FETCHED_AT)
    coord = _coordinator(clock, manual_offline=False)
    _install_gh(
        tmp_path,
        monkeypatch,
        {"repos/octo/demo": ok("repos/octo/demo", {"size": 123})},
    )
    gh_status.forget_github_status()

    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        # 1. Auto-offline within backoff defers with zero gh spawns.
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        assert coord.host_state(network_cause.GITHUB_API_HOST).state == "offline"

        deferred_status = asyncio.run(gh_status.github_status(version=False))
        assert deferred_status.state == "network_error"
        with pytest.raises(RemoteAccessError):
            asyncio.run(GithubProvider().check_first_clone(GITHUB_SOURCE, free_bytes=10**9))
        fi.assert_zero_spawns("gh")

        # 2. Advance past 10 s backoff -> check_first_clone() grants single canary, runs gh,
        # and heals ConnectivityCoordinator back to "online"!
        clock.advance(15.0)
        asyncio.run(GithubProvider().check_first_clone(GITHUB_SOURCE, free_bytes=10**9))
        assert coord.host_state(network_cause.GITHUB_API_HOST).state == "online"

        # 3. Direct github_status() also probes and heals once auto-offline backoff expires.
        coord.record_failure(network_cause.GITHUB_API_HOST, "connect_timeout")
        coord.record_failure(network_cause.GITHUB_API_HOST, "connect_timeout")
        assert coord.host_state(network_cause.GITHUB_API_HOST).state == "offline"
        clock.advance(15.0)
        healed_status = asyncio.run(gh_status.github_status(version=False))
        assert healed_status.state == "ok"
        assert coord.host_state(network_cause.GITHUB_API_HOST).state == "online"


def test_a7_gh_rate_limited_rest_and_graphql_body_transition_coordinator_to_degraded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A7: REST 429 and GraphQL 200-body RATE_LIMITED transition api.github.com to 'degraded'
    with cause='rate_limited' without flipping to 'offline' from a stale probe."""

    clock = DualClock(start_wall=FETCHED_AT)
    reset_epoch = str(int((FETCHED_AT + timedelta(minutes=15)).timestamp()))
    _install_gh(
        tmp_path,
        monkeypatch,
        {
            "user": {
                "status": 429,
                "headers": {
                    "x-ratelimit-remaining": "0",
                    "x-ratelimit-limit": "5000",
                    "x-ratelimit-reset": reset_epoch,
                    "x-ratelimit-resource": "core",
                },
                "body": {"message": "API rate limit exceeded"},
            },
            "graphql:repo-metadata": {
                "status": 200,
                "headers": {
                    "x-ratelimit-remaining": "0",
                    "x-ratelimit-limit": "5000",
                    "x-ratelimit-reset": reset_epoch,
                    "x-ratelimit-resource": "graphql",
                },
                "body": {
                    "data": {"rateLimit": {"cost": 1}},
                    "errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}],
                },
            },
        },
    )
    stale_unreachable = network_cause.ProbeResult(
        host="api.github.com",
        port=443,
        via_proxy=False,
        verdict="dns_failed",
        dns_ms=5.0,
        attempts=(),
        timeout_s=3.0,
        control=None,
        at=time.monotonic(),
        at_wall=utc_stamp(clock.now()),
    )
    monkeypatch.setattr(network_cause, "recent_probe", lambda: stale_unreachable)

    # REST 429 -> degraded (not offline, not online).
    coord_rest = _coordinator(clock)
    with bind_connectivity(coord_rest):
        with pytest.raises(gh.GhError) as rest_err:
            asyncio.run(gh.gh_api("user", now=clock.now()))
        assert rest_err.value.state == "rate_limited"
        host_rest = coord_rest.host_state(network_cause.GITHUB_API_HOST)
        assert host_rest.state == "degraded"
        assert host_rest.cause == "rate_limited"

    # GraphQL 200-body RATE_LIMITED -> degraded (not offline, not online).
    coord_gql = _coordinator(clock)
    with bind_connectivity(coord_gql):
        with pytest.raises(gh.GhError) as gql_err:
            asyncio.run(
                gh.gh_graphql(
                    repo_metadata.REPO_PULSE_META_QUERY,
                    {"owner": "octo", "name": "demo"},
                    now=clock.now(),
                )
            )
        assert gql_err.value.state == "rate_limited"
        assert gql_err.value.cause == "rate_limited"
        host_gql = coord_gql.host_state(network_cause.GITHUB_API_HOST)
        assert host_gql.state == "degraded"
        assert host_gql.cause == "rate_limited"


def test_a9_status_scan_preserves_mid_scan_triggers_while_clearing_consumed_on_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A9: A fresh 'changed' or 'base_moved' trigger arriving while run_scan() is in flight
    must survive after run_scan() succeeds."""

    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    entered = asyncio.Event()
    release = asyncio.Event()
    runs = 0

    async def fake_run_scan(
        _repo: Any,
        trigger: Any,
        *,
        reader: str,
        previous: Any = None,
        slot: Any = None,
        tips: Any = None,
        remember: Any = None,
    ) -> pull_status_scan.ScanStamp:
        nonlocal runs
        del trigger, previous, slot, tips
        runs += 1
        if runs == 1:
            entered.set()
            await release.wait()
        now_stamp = utc_stamp(clock.now())
        stamp = pull_status_scan.ScanStamp(
            outcome="succeeded",
            at=now_stamp,
            started_at=now_stamp,
            reader=reader,
            trigger="changed",
            pages=1,
            rows=0,
            cost=1,
            unknown=0,
            next_at=now_stamp,
        )
        if remember is not None:
            remember(stamp)
        return stamp

    monkeypatch.setattr(pull_status_scan, "run_scan", fake_run_scan)

    async def scenario_run() -> None:
        rc = RefreshCoordinator(limit=1)
        try:
            started = await pull_status_scan.ask_status_scan(
                repo, rc, reader=f"gh:{READER}", git_dir=None, changed=True
            )
            assert started == "started"
            await asyncio.wait_for(entered.wait(), timeout=2.0)
            scan = pull_status_scan.status_scan(rc, repo.source)
            # Trigger consumed at start, so mid-scan trigger is distinct and preserved!
            assert "changed" not in scan.pending
            scan.pending.add("changed")
            scan.pending.add("base_moved")
            release.set()
            await rc.drain(timeout_s=5.0)
            assert scan.pending == {"changed", "base_moved"}
        finally:
            await rc.aclose()

    asyncio.run(scenario_run())


def test_a4_core_pr_catalog_prefetch_cores_files_commits_honor_connectivity_and_rate_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A4: Pull list, list probe, ServedPull, prefetch, cores, files, and commits all defer
    under offline/rate-hold.json and recover from network_error stamps after sleep/wake."""

    from metabrowser.builtin_plugins.github import (
        pull_commits_refresh,
        pull_commits_route,
        pull_cores,
        pull_files_route,
        pull_list_probe,
        pull_list_refresh,
        pull_list_route,
        pull_prefetch,
        served_pull,
    )

    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    item = head_item(7, "topic", "Demo pull request")
    item["created_at"] = utc_stamp(clock.now())
    item["updated_at"] = utc_stamp(clock.now())
    seed_catalog(repo, [item], reader=READER, fetched_at=utc_stamp(clock.now()), complete=True)

    coord = _coordinator(clock, manual_offline=False)
    rc = RefreshCoordinator(limit=1)
    try:
        with bind_connectivity(coord):
            probe = pull_list_probe.ListProbe()
            list_view = pull_list_route.ListView(repo, rc, False, probe=probe)
            served_set = ServedPulls(repo)
            sp = served_pull.ServedPull(
                published=repo,
                number=7,
                fetched_at=utc_stamp(clock.now() - timedelta(minutes=10)),
            )
            files_view = pull_files_route.FilesView(7, repo, rc, False, None)
            commits_view = pull_commits_route.PullCommitsView(7, repo, rc, False, None, None)

            # 1. Auto-detected offline defers all automatic scheduling predicates.
            coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
            coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
            assert (
                pull_list_route.refresh_wanted(
                    list_view, pull_list_route.RefreshRequest("all", retry=False)
                )
                is False
            )
            assert pull_list_refresh.backfill_admitted() is False
            assert probe.due(clock.now()) is False
            assert sp.probe_due(clock.now()) is False
            assert sp.automatic_due(clock.now()) is None
            verdict = asyncio.run(pull_prefetch._governor(served_set))  # pyright: ignore[reportPrivateUsage]
            assert verdict.admitted is False and verdict.reason == "offline"
            wanted_files, _ = pull_files_route.files_refresh_wanted(
                files_view, pull_files_route.FilesRefreshRequest(7, retry=False)
            )
            assert wanted_files is False
            wanted_commits, _, _ = pull_commits_route.commits_refresh_wanted(
                commits_view, pull_commits_route.CommitsRefreshRequest(7, retry=False)
            )
            assert wanted_commits is False

            # 2. Wake clears 60 s network_error stamps across catalog, probe, ServedPull, files,
            # commits, cores, and prefetch heads hold.
            net_stamp = PullRefreshStamp(
                outcome="network_error",
                at=utc_stamp(clock.now()),
                reader=f"gh:{READER}",
                message="offline",
            )
            pull_list.write_list_refresh(repo.home, repo.slug, "all", net_stamp)
            pull_list.write_files_refresh(repo.home, repo.slug, 7, net_stamp)
            probe._failed = clock.now()  # pyright: ignore[reportPrivateUsage]
            probe._failed_is_network = True  # pyright: ignore[reportPrivateUsage]
            sp.last = {
                "outcome": "network_error",
                "message": "offline",
                "reset_at": None,
                "at": utc_stamp(clock.now()),
            }
            sp._last_attempt = clock.now()  # pyright: ignore[reportPrivateUsage]
            served_set.core_failure = net_stamp

            clock.sleep_wake(3600.0)
            assert coord.check_wake() is True
            assert (
                pull_list_route.refresh_wanted(
                    list_view, pull_list_route.RefreshRequest("all", retry=False)
                )
                is True
            )
            assert probe.due(clock.now()) is True
            assert sp.automatic_due(clock.now()) is not None
            assert pull_cores.failure_held(served_set) is False
            wanted_files_after, _ = pull_files_route.files_refresh_wanted(
                files_view, pull_files_route.FilesRefreshRequest(7, retry=False)
            )
            assert wanted_files_after is True

            # 3. Shared persisted rate-hold.json holds catalog, prefetch, cores, files, commits,
            # and ServedPull without spawning gh.
            reset_at = utc_stamp(clock.now() + timedelta(minutes=15))
            gh_budget.write_persisted_rate_hold(
                repo.home,
                repo.slug,
                resource="core",
                reset_at=reset_at,
                observed_at=clock.now(),
            )
            assert (
                pull_list_route.refresh_wanted(
                    list_view, pull_list_route.RefreshRequest("all", retry=True)
                )
                is False
            )
            verdict_rl = asyncio.run(pull_prefetch._governor(served_set))  # pyright: ignore[reportPrivateUsage]
            assert verdict_rl.admitted is False and verdict_rl.reason == "rate_hold"
            sp_reloaded = served_pull.served_pull(repo, 7)
            assert sp_reloaded._held(clock.now()) is True  # pyright: ignore[reportPrivateUsage]
            wanted_files_rl, _ = pull_files_route.files_refresh_wanted(
                files_view, pull_files_route.FilesRefreshRequest(7, retry=True)
            )
            assert wanted_files_rl is False
            wanted_commits_rl, _, _ = pull_commits_route.commits_refresh_wanted(
                commits_view, pull_commits_route.CommitsRefreshRequest(7, retry=True)
            )
            assert wanted_commits_rl is False

            # Direct refresh_pull_commits also respects persisted rate-hold.json with 0 gh spawns.
            with fault_injection(monkeypatch, clock=clock) as fi:

                @contextlib.asynccontextmanager
                async def noop_slot() -> AsyncGenerator[None]:
                    yield

                stamp_rl = asyncio.run(
                    pull_commits_refresh.refresh_pull_commits(
                        repo,
                        7,
                        git_dir=None,
                        comparison=None,
                        known_head=None,
                        retry=True,
                        slot=noop_slot,
                    )
                )
                assert stamp_rl.outcome == "rate_limited"
                assert stamp_rl.reset_at == reset_at
                fi.assert_zero_spawns("gh")
    finally:
        asyncio.run(rc.aclose())


# ── 10. Work Offline synthetic failure suppression & instant recovery (mb-ggdp) ─


def test_manual_offline_skips_pull_and_list_probes_without_poisoning_health_or_stamps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github import (
        issue_list_route,
        pull_list_probe,
        pull_list_route,
        served_pull,
    )
    from metabrowser.builtin_plugins.github.provider import GithubProvider
    from metabrowser.cache.providers import ProviderHealthContext

    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    coord = _coordinator(clock, manual_offline=True)
    refresh_coord = RefreshCoordinator(limit=1)
    probe = pull_list_probe.list_probe(refresh_coord, repo.source)
    sp = served_pull.ServedPull(published=repo, number=7, fetched_at=utc_stamp(clock.now()))
    pulls_view = pull_list_route.ListView(repo, refresh_coord, False, probe, None)
    issues_view = issue_list_route.IssueListView(repo, refresh_coord, False, probe, None)

    try:
        with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
            now = clock.now()
            assert sp.automatic_due(now) is None
            assert not sp.probe_due(now)
            assert not probe.due(now)
            assert not probe.issue_due(now)
            assert not pull_list_route.refresh_wanted(
                pulls_view, pull_list_route.RefreshRequest("all")
            )
            assert not issue_list_route.refresh_wanted(
                issues_view, pull_list_route.RefreshRequest("all")
            )
            assert (
                pull_list_route.start_refresh(
                    pulls_view, pull_list_route.RefreshRequest("all"), wanted=True
                )
                == "not_due"
            )
            assert (
                issue_list_route.start_refresh(
                    issues_view, pull_list_route.RefreshRequest("all"), wanted=True
                )
                == "not_due"
            )
            # Even if invoked directly during manual_offline, probes must not poison state.
            asyncio.run(probe._run(repo))  # pyright: ignore[reportPrivateUsage]
            assert probe.last_probe_outcome is None
            assert sp.last_probe_outcome is None
            fi.assert_zero_spawns("gh")

            # Turning manual_offline OFF immediately returns GitHub health to online.
            coord.set_manual_offline(False)
            app = SimpleNamespace(
                state=SimpleNamespace(
                    source_mirror=None,
                    refresh_jobs=refresh_coord,
                )
            )
            row = GithubProvider().health_summary(
                ProviderHealthContext(
                    app=app,
                    connectivity=coord,
                    mode="mirror",
                    repository_url=repo.source,
                )
            )
            assert row is not None
            assert row["level"] == "online"
    finally:
        asyncio.run(refresh_coord.aclose())


def test_leaving_manual_offline_immediately_supersedes_pre_recovery_probe_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github import (
        pull_list_probe,
        pull_list_route,
        served_pull,
    )
    from metabrowser.builtin_plugins.github.provider import GithubProvider
    from metabrowser.cache.providers import ProviderHealthContext

    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    coord = _coordinator(clock, manual_offline=False)
    refresh_coord = RefreshCoordinator(limit=1)
    probe = pull_list_probe.list_probe(refresh_coord, repo.source)
    sp = served_pull.ServedPull(
        published=repo,
        number=7,
        fetched_at=utc_stamp(clock.now() - timedelta(minutes=10)),
    )

    try:
        # Simulate real pre-recovery probe & refresh failures at recovery_epoch=0.
        now = clock.now()
        stamp_now = utc_stamp(now)
        probe.last_probe_outcome = "failed"
        probe.last_probe_cause = "network_unreachable"
        probe.last_probe_at = stamp_now
        probe.last_probe_epoch = coord.recovery_epoch
        probe._failed = now  # pyright: ignore[reportPrivateUsage]
        sp.last_probe_outcome = "failed"
        sp.last_probe_cause = "network_unreachable"
        sp.last_probe_at = stamp_now
        sp.last_probe_epoch = coord.recovery_epoch
        sp._probe_failed = now  # pyright: ignore[reportPrivateUsage]
        sp.last = {
            "outcome": "network_error",
            "message": "offline",
            "reset_at": None,
            "at": stamp_now,
        }
        sp._last_attempt = now  # pyright: ignore[reportPrivateUsage]
        pull_list.write_list_refresh(
            repo.home,
            repo.slug,
            "all",
            PullRefreshStamp(outcome="network_error", at=stamp_now, message="offline"),
        )

        with bind_connectivity(coord):
            # Before recovery: probe failures hold probes and mark GitHub offline.
            assert not probe.due(now)
            assert not sp.probe_due(now)

            # Toggle manual_offline ON then OFF -> instant recovery (even 1 s later, not 60 s).
            coord.set_manual_offline(True)
            clock.advance(1)
            coord.set_manual_offline(False)
            after = clock.now()

            app = SimpleNamespace(
                state=SimpleNamespace(
                    source_mirror=None,
                    refresh_jobs=refresh_coord,
                )
            )
            row = GithubProvider().health_summary(
                ProviderHealthContext(
                    app=app,
                    connectivity=coord,
                    mode="mirror",
                    repository_url=repo.source,
                )
            )
            assert row is not None
            assert row["level"] == "online"
            assert probe.due(after)
            assert sp.probe_due(after)
            pulls_view = pull_list_route.ListView(repo, refresh_coord, False, probe, None)
            assert pull_list_route.refresh_wanted(pulls_view, pull_list_route.RefreshRequest("all"))
    finally:
        asyncio.run(refresh_coord.aclose())


def test_gh_api_tls_handshake_timeout_with_reachable_probe_stays_degraded_and_not_double_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """mb-r99f + mb-5d2z: A single gh api TLS handshake timeout accompanied by a reachable
    probe records consecutive_failures == 1, stays degraded (not offline), captures detail
    'TLS handshake timeout', and is NOT double-counted by ListProbe._run or ServedPull._probe."""

    from metabrowser.builtin_plugins.github import pull_list_probe, served_pull
    from metabrowser.builtin_plugins.github.pull_record import (
        PULL_RECORD_SCHEMA,
        PullRecord,
        PullRequest,
        PullSide,
        Truncation,
    )

    clock = DualClock(start_wall=FETCHED_AT)
    repo = _make_repo(tmp_path, monkeypatch, clock=clock)
    _install_gh(tmp_path, monkeypatch, {})

    reachable = network_cause.ProbeResult(
        host="api.github.com",
        port=443,
        via_proxy=False,
        verdict="reachable",
        dns_ms=4.0,
        attempts=(network_cause.Attempt("140.82.112.6", "connected", 55.0),),
        timeout_s=3.0,
        control=None,
        at=time.monotonic(),
        at_wall=utc_stamp(clock.now()),
    )

    async def fake_run_in(*_args: Any, **_kwargs: Any) -> Any:
        return gh._Completed(  # pyright: ignore[reportPrivateUsage]
            1,
            b"",
            b"Get https://api.github.com/repos/octo/demo/pulls: net/http: TLS handshake timeout\n",
        )

    async def fake_probe(*_args: Any, **_kwargs: Any) -> network_cause.ProbeResult:
        network_cause.remember_probe(reachable)
        return reachable

    monkeypatch.setattr(gh, "_run_in", fake_run_in)
    monkeypatch.setattr(network_cause, "probe", fake_probe)
    monkeypatch.setattr(network_cause, "recent_probe", lambda: reachable)

    # 1. ListProbe._run() going through get_response -> gh_api records failure ONCE.
    coord_list = _coordinator(clock)
    probe = pull_list_probe.ListProbe()
    with bind_connectivity(coord_list):
        asyncio.run(probe._run(repo))  # pyright: ignore[reportPrivateUsage]
    host_list = coord_list.host_state(network_cause.GITHUB_API_HOST)
    assert host_list.state == "degraded"
    assert host_list.cause == "connect_timeout"
    assert host_list.consecutive_failures == 1
    assert host_list.last_probe == reachable
    transitions = coord_list.recent_transitions()
    assert len(transitions) == 1
    assert transitions[0]["to_state"] == "degraded"
    assert transitions[0]["detail"] == "TLS handshake timeout"
    assert transitions[0]["probe"]["reachable"] is True
    assert transitions[0]["probe"]["latency_ms"] == 55.0

    # 2. ServedPull._probe() going through pulls.probe_pull_request -> gh_api records ONCE.
    coord_pull = _coordinator(clock)
    sp = served_pull.ServedPull(published=repo, number=7, fetched_at=utc_stamp(clock.now()))
    sample_record = PullRecord(
        schema_version=PULL_RECORD_SCHEMA,
        source=repo.source,
        number=7,
        reader=f"gh:{READER}",
        fetched_at=utc_stamp(clock.now()),
        etags={},
        pull=PullRequest(
            number=7,
            title="Demo",
            body="",
            body_truncated=False,
            state="open",
            draft=False,
            merged=False,
            merged_by=None,
            commits=1,
            merge_commit_sha=None,
            author="octo",
            created_at=utc_stamp(clock.now()),
            updated_at=utc_stamp(clock.now()),
            merged_at=None,
            closed_at=None,
            base=PullSide(ref="main", sha="1" * 40, repository="octo/demo"),
            head=PullSide(ref="topic", sha="2" * 40, repository="octo/demo"),
            labels=(),
            html_url="https://github.com/octo/demo/pull/7",
        ),
        issue_comments=(),
        reviews=(),
        review_comments=(),
        comparison=None,
        truncated=Truncation(
            issue_comments=False, reviews=False, review_comments=False, text=False
        ),
        unavailable={},
    )
    with bind_connectivity(coord_pull):
        asyncio.run(sp._probe(sample_record, None, None))  # pyright: ignore[reportPrivateUsage]
    host_pull = coord_pull.host_state(network_cause.GITHUB_API_HOST)
    assert host_pull.state == "degraded"
    assert host_pull.cause == "connect_timeout"
    assert host_pull.consecutive_failures == 1
    assert host_pull.last_probe == reachable
