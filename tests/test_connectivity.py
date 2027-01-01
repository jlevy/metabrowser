"""Tests for app-scoped ConnectivityCoordinator, sleep/wake recovery, pre-connect gates,
lock-free pull_refs waits, POST /api/source/connectivity, and CLI --offline."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import time
from collections.abc import AsyncGenerator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from metabrowser import network_cause, server
from metabrowser.cache import acquire, pull_refs
from metabrowser.cache.acquire import RemoteAccessError, acquire_source
from metabrowser.cache.locks import store_fetch_lock
from metabrowser.cache.providers import url_reducers
from metabrowser.cache.pull_refs import PullRefError, fetch_into_store
from metabrowser.cache.urls import GitSource, classify_root_argument
from metabrowser.cli import git_pin_cli
from metabrowser.cli.app import create_cli
from metabrowser.cli.selection import PullOpen
from metabrowser.connectivity import (
    OFFLINE_ENV,
    WAKE_DRIFT_S,
    ConnectivityCoordinator,
    ConnectivityEvent,
    bind_connectivity,
    connectivity_coordinator,
    current_connectivity,
    host_port_from_url,
    is_manual_offline,
    is_offline_env,
    jittered_backoff,
)
from metabrowser.errors import CLIError
from metabrowser.git.process import GitCommandError, detect_git_version
from metabrowser.settings import SSE_HEARTBEAT_INTERVAL_S
from tests.fault_injector import DualClock, fault_injection
from tests.required_tools import needs_git, require_git
from tests.test_cache_acquire import _file_source, _git

runner = CliRunner()
_cli: Any = create_cli()
_JSON = {"content-type": "application/json"}


def _start_clock() -> DualClock:
    return DualClock(start_wall=datetime(2026, 12, 25, 12, 0, tzinfo=UTC), start_monotonic=1000.0)


def _patch_acquisition_git(monkeypatch: pytest.MonkeyPatch) -> None:
    require_git()
    version, raw = detect_git_version()
    if version is None:
        pytest.fail(f"installed Git version is unparseable: {raw!r}")
    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", lambda: version)


# ── Helpers and environment parsing ───────────────────────────────────────────


def test_is_offline_env_and_url_helpers() -> None:
    for truthy in ("1", "true", "TRUE", "yes", "Yes", "on", " ON "):
        assert is_offline_env({OFFLINE_ENV: truthy}) is True
    for falsy in ("", "0", "false", "no", "off", "maybe"):
        assert is_offline_env({OFFLINE_ENV: falsy}) is False
    assert host_port_from_url("https://GitHub.com./octo/demo") == ("github.com", 443)
    assert host_port_from_url("http://example.org:8080/repo") == ("example.org", 8080)
    assert host_port_from_url("file:///tmp/origin.git") is None
    assert host_port_from_url("not-a-url") is None
    # Deterministic jitter with injected rng.
    assert jittered_backoff(10.0, 1, cap_s=60.0, jitter=0.15, rng=lambda: 0.0) == pytest.approx(8.5)
    assert jittered_backoff(10.0, 1, cap_s=60.0, jitter=0.15, rng=lambda: 1.0) == pytest.approx(
        11.5
    )
    assert jittered_backoff(10.0, 5, cap_s=60.0, jitter=0.0) == 60.0


# ── Core state machine, probe() -> None, half-open canary, manual_offline ────


def test_coordinator_transitions_from_cause_even_when_probe_returns_none() -> None:
    """Under METABROWSER_NETWORK_PROBE=0 (default in tests), probe_host returns None;
    record_failure MUST still transition state from TRANSPORT_CAUSES and server_error."""

    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=clock.wall_time,
        monotonic=clock.monotonic,
        jitter_rng=lambda: 0.5,
    )
    events: list[ConnectivityEvent] = []
    unsub = coord.subscribe(events.append)

    assert asyncio.run(coord.probe_host("api.github.com")) is None
    assert coord.overall_state() == "online"

    # Server error -> degraded (does not defer, no TCP canary armed), resets consecutive transport count.
    degraded = coord.record_failure("api.github.com", "server_error")
    assert degraded.state == "degraded"
    assert degraded.cause == "server_error"
    assert degraded.next_probe_at is None
    assert coord.should_defer("api.github.com") is None

    # First unconfirmed transport failure (probe=None) stays degraded (does not defer) and sets next_probe_at.
    first_transport = coord.record_failure("api.github.com", "dns_failed")
    assert first_transport.state == "degraded"
    assert first_transport.cause == "dns_failed"
    assert first_transport.consecutive_failures == 2
    assert (
        first_transport.next_probe_at is not None
        and first_transport.next_probe_at > clock.wall_time()
    )
    assert coord.should_defer("api.github.com") is None

    # Second consecutive transport failure confirms offline with wall-clock next_probe_at.
    offline = coord.record_failure("api.github.com", "dns_failed")
    assert offline.state == "offline"
    assert offline.cause == "dns_failed"
    assert offline.consecutive_failures == 3
    assert offline.next_probe_at is not None and offline.next_probe_at > clock.wall_time()
    assert coord.should_defer("api.github.com") is not None

    # Non-network application answers never mark the host offline.
    coord.record_success("api.github.com")
    assert coord.host_state("api.github.com").state == "online"
    assert coord.recovery_epoch == 1
    assert coord.recovered_at == clock.now()
    still_online = coord.record_failure("api.github.com", "not_found")
    assert still_online.state == "online"
    assert coord.record_failure("api.github.com", "auth_refused").state == "online"

    # Subscribers saw state transitions (online->degraded, degraded->offline, recovered); unsubscribe stops delivery.
    assert [e.kind for e in events] == ["state_changed", "state_changed", "recovered"]
    unsub()
    unsub()  # idempotent
    coord.record_failure("api.github.com", "connect_timeout")
    assert len(events) == 3


def test_half_open_single_canary_and_manual_offline_bypass_rules() -> None:
    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=clock.wall_time,
        monotonic=clock.monotonic,
        probe_backoff_initial_s=5.0,
        probe_backoff_cap_s=30.0,
        jitter_rng=lambda: 0.5,
    )
    # Single unprobed transport failure enters degraded first (does not defer).
    first = coord.record_failure("github.com", "connect_timeout")
    assert first.state == "degraded"
    assert first.next_probe_at == pytest.approx(clock.wall_time() + 5.0)
    assert coord.should_defer("github.com", retry=False) is None

    # Second consecutive transport failure confirms offline with 10s backoff (2nd failure).
    failed = coord.record_failure("github.com", "connect_timeout")
    assert failed.state == "offline"
    assert failed.next_probe_at == pytest.approx(clock.wall_time() + 10.0)

    # Before next_probe_at: automatic calls defer; explicit retry bypasses auto-detected hold.
    clock.advance(9.0)
    assert coord.should_defer("github.com", retry=False) is not None
    assert coord.should_defer("github.com", retry=True) is None

    # At next_probe_at: ONLY the first caller gets the single half-open canary; the second defers.
    clock.advance(1.5)
    assert coord.should_defer("github.com", retry=False) is None
    second = coord.should_defer("github.com", retry=False)
    assert second is not None and second.state == "offline"

    # Manual offline ALWAYS defers, even when retry=True, until explicitly disabled.
    snap = coord.set_manual_offline(True, reason="airplane")
    assert snap["state"] == "manual_offline" and snap["manual_offline"] is True
    for retry in (False, True):
        deferred = coord.should_defer("github.com", retry=retry)
        assert deferred is not None and deferred.state == "manual_offline"

    # Disabling manual offline bumps recovery_epoch and allows traffic again.
    before_epoch = coord.recovery_epoch
    after = coord.set_manual_offline(False, reason="landed")
    assert after["state"] == "online" and after["manual_offline"] is False
    assert after["recovery_epoch"] == before_epoch + 1
    assert coord.should_defer("github.com", retry=False) is None


def test_sleep_wake_drift_clears_holds_in_zero_ms_and_clamps_backward_clock_jump() -> None:
    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=clock.wall_time,
        monotonic=clock.monotonic,
        probe_backoff_initial_s=5.0,
        probe_backoff_cap_s=30.0,
        jitter_rng=lambda: 0.5,
    )
    events: list[ConnectivityEvent] = []
    coord.subscribe(events.append)

    # Enter offline with exponential backoff.
    coord.record_failure("github.com", "dns_failed")
    coord.record_failure("github.com", "dns_failed")
    assert coord.should_defer("github.com") is not None
    assert coord.recovery_epoch == 0

    # Simulate macOS laptop sleep for 1 hour: wall advances 3600 s, monotonic stays frozen.
    clock.sleep_wake(3600.0)
    assert coord.check_wake() is True
    assert coord.recovery_epoch == 1
    assert coord.recovered_at == clock.now()
    host = coord.host_state("github.com")
    assert host.state == "online"
    assert host.consecutive_failures == 0
    assert host.next_probe_at is None
    assert coord.should_defer("github.com") is None
    assert events[-1].kind == "wake"

    # Sleep/wake must NOT lift explicit manual_offline.
    coord.set_manual_offline(True)
    clock.sleep_wake(3600.0)
    assert coord.check_wake() is False
    assert coord.manual_offline is True
    assert coord.should_defer("github.com", retry=True) is not None
    coord.set_manual_offline(False)

    # Backward NTP wall-clock jump clamps next_probe_at instead of stretching holds.
    coord.record_failure("github.com", "connect_timeout")
    back_wall = [clock.wall_time()]
    back_mono = [clock.monotonic()]
    ntp_coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=lambda: back_wall[0],
        monotonic=lambda: back_mono[0],
        probe_backoff_initial_s=5.0,
        probe_backoff_cap_s=30.0,
        jitter_rng=lambda: 0.5,
    )
    ntp_coord.record_failure("github.com", "connect_timeout")
    back_wall[0] -= 600.0  # NTP jumps clock back 10 minutes
    state = ntp_coord.host_state("github.com")
    assert state.next_probe_at is not None
    assert state.next_probe_at <= back_wall[0] + 30.0
    assert WAKE_DRIFT_S == 30.0


# ── Single-flight probes & pre-connect reachability under FaultInjector ──────


def test_single_flight_probe_coalescing_and_ensure_reachable_with_fault_injector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=clock.wall_time,
        monotonic=clock.monotonic,
        jitter_rng=lambda: 0.5,
    )
    with fault_injection(monkeypatch, clock=clock) as injector:
        injector.blackhole(delay_s=0.05)

        async def burst() -> list[network_cause.ProbeResult | None]:
            return list(
                await asyncio.gather(*(coord.probe_host("github.com", 443) for _ in range(5)))
            )

        results = asyncio.run(burst())
        assert len(results) == 5
        assert all(r is not None and r.verdict == "connect_timeout" for r in results)
        # All 5 concurrent callers coalesced into a single probe and one failure increment.
        assert len(injector.take_calls("probe")) == 1
        snap = coord.host_state("github.com")
        assert snap.state == "offline"
        assert snap.cause == "connect_timeout"
        assert snap.consecutive_failures == 1

        # Immediate ensure_reachable fast-defers with zero extra probes.
        deferred = asyncio.run(coord.ensure_reachable("github.com", 443, honor_all_proxy=True))
        assert deferred.state == "offline"
        assert len(injector.take_calls("probe")) == 0

        # Online hint + network restored -> canary probe succeeds and heals host.
        injector.online()
        coord.apply_hint(hint="online", reason="wifi_up")
        healed = asyncio.run(coord.ensure_reachable("github.com", 443, honor_all_proxy=True))
        assert healed.state == "online"
        assert len(injector.take_calls("probe")) == 1

        # Recently-succeeded host skips probing on subsequent ensure_reachable calls.
        cached_ok = asyncio.run(coord.ensure_reachable("github.com", 443, honor_all_proxy=True))
        assert cached_ok.state == "online"
        assert len(injector.take_calls("probe")) == 0


# ── POST /api/source/connectivity & server lifespan / settings wiring ────────


def test_source_connectivity_route_all_modes_validation_canary_and_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    (folder / "README.md").write_text("hi\n", encoding="utf-8")
    server._set_root_dir(folder)  # pyright: ignore[reportPrivateUsage]

    with TestClient(server.app) as client:
        coord1 = connectivity_coordinator(server.app)
        assert coord1 is not None

        # METABROWSER_SETTINGS exposes SSE_HEARTBEAT_INTERVAL_MS matching server constant.
        shell = client.get("/view/")
        assert shell.status_code == 200
        match = re.search(r"window\.METABROWSER_SETTINGS=(\{.*?\});</script>", shell.text)
        assert match is not None
        settings = json.loads(match.group(1))
        assert settings["SSE_HEARTBEAT_INTERVAL_MS"] == int(SSE_HEARTBEAT_INTERVAL_S * 1000)

        # Plain folder accepts empty body, hints, manual_offline toggle, and returns 200.
        r0 = client.post("/api/source/connectivity", json={}, headers=_JSON)
        assert r0.status_code == 200
        assert r0.json()["state"] == "online"

        r1 = client.post(
            "/api/source/connectivity",
            json={"hint": "offline", "constrained": True, "reason": "browser_offline"},
            headers=_JSON,
        )
        assert r1.status_code == 200
        assert r1.json()["state"] == "offline"
        assert r1.json()["constrained"] is True

        r2 = client.post(
            "/api/source/connectivity",
            json={"manual_offline": True, "reason": "user_toggle"},
            headers=_JSON,
        )
        assert r2.status_code == 200
        assert r2.json()["state"] == "manual_offline"
        assert r2.json()["manual_offline"] is True

        # Strict validation rejects bad types, values, unknown keys, and overlong reason.
        for bad in (
            {"hint": "maybe"},
            {"constrained": "yes"},
            {"manual_offline": 1},
            {"reason": "x" * 300},
            {"extra": True},
        ):
            resp = client.post("/api/source/connectivity", json=bad, headers=_JSON)
            assert resp.status_code == 400 and resp.json()["code"] == "invalid_request", bad

        # Hint "online" triggers a single canary probe for previously-failing hosts.
        with fault_injection(monkeypatch) as injector:
            injector.online()
            coord1.set_manual_offline(False)
            coord1.record_failure("api.github.com", "dns_failed")
            coord1.record_failure("api.github.com", "dns_failed")
            assert coord1.host_state("api.github.com").state == "offline"
            recovered = client.post(
                "/api/source/connectivity",
                json={"hint": "online", "constrained": False, "reason": "wake"},
                headers=_JSON,
            )
            assert recovered.status_code == 200
            assert recovered.json()["state"] == "online"
            assert recovered.json()["recovery_epoch"] >= 2
            # Give the background canary probe a brief moment to complete in the portal loop.
            deadline = time.monotonic() + 2.0
            while not injector.calls and time.monotonic() < deadline:
                time.sleep(0.01)
            probe_calls = injector.take_calls("probe")
            assert len(probe_calls) == 1
            assert probe_calls[0].command == "api.github.com:443"

    # App-scoped isolation: a second lifespan starts with a brand-new coordinator.
    with TestClient(server.app) as client2:
        coord2 = connectivity_coordinator(server.app)
        assert coord2 is not None and coord2 is not coord1
        assert client2.post("/api/source/connectivity", json={}, headers=_JSON).json() == {
            "state": "online",
            "manual_offline": False,
            "constrained": False,
            "recovery_epoch": 0,
            "recovered_at": None,
            "hosts": {},
        }


# ── cache/pull_refs.py: lock-free flock wait, pre-connect gate, typed causes ──


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="POSIX flock and owner-only cache required")
def test_pull_refs_lock_free_wait_does_not_hold_network_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R10 / D3: while waiting on a busy cross-process fetch lock, NetworkSlots is NOT held."""

    _patch_acquisition_git(monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "trunk")
    (work / "README.md").write_text("hello\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "first")
    origin = tmp_path / "origin.git"
    _git(work, "clone", "-q", "--bare", "--template=", "--", str(work), str(origin))
    home = tmp_path / "home"
    published = asyncio.run(acquire_source(_file_source(origin), home=home))

    # Add a second commit on the origin to fetch.
    (work / "two.txt").write_text("two\n", encoding="utf-8")
    _git(work, "add", "two.txt")
    _git(work, "commit", "-qm", "second")
    _git(work, "push", "-q", str(origin), "trunk")

    # Hold the store's fetch lock externally while fetch_into_store starts waiting.
    external = store_fetch_lock(published.home, published.store_key)
    slot_held = False
    slot_held_while_external_busy = False
    slot_entered = 0

    @contextlib.asynccontextmanager
    async def spy_slot() -> AsyncGenerator[None]:
        nonlocal slot_held, slot_held_while_external_busy, slot_entered
        slot_entered += 1
        slot_held = True
        if external.held:
            slot_held_while_external_busy = True
        try:
            yield
        finally:
            slot_held = False

    monkeypatch.setattr(pull_refs, "FETCH_LOCK_RETRY_S", 0.02)

    async def run() -> None:
        task = asyncio.create_task(
            fetch_into_store(
                published,
                ["+refs/heads/trunk:refs/remotes/origin/trunk"],
                slot_factory=spy_slot,
            )
        )
        # Let fetch_into_store hit the busy flock several times.
        await asyncio.sleep(0.08)
        assert not slot_held, "NetworkSlots MUST NOT be held while waiting on busy flock"
        assert slot_entered == 0
        external.release()
        await task

    try:
        asyncio.run(run())
    finally:
        if external.held:
            external.release()

    assert slot_entered == 1
    assert not slot_held_while_external_busy


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="POSIX owner-only cache required")
def test_pull_refs_pre_connect_gate_and_typed_remote_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A3 / R31: pre-connect gate fails fast with zero git spawns; typed causes preserved."""

    _patch_acquisition_git(monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "README.md").write_text("hello\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "first")
    origin = tmp_path / "origin.git"
    _git(work, "clone", "-q", "--bare", "--template=", "--", str(work), str(origin))
    home = tmp_path / "home"
    published = asyncio.run(acquire_source(_file_source(origin), home=home))
    https_source = classify_root_argument("https://github.com/octo/demo")
    assert isinstance(https_source, GitSource)
    https_published = replace(published, source=https_source)
    monkeypatch.setattr(acquire, "remote_url_for", lambda _s: "https://github.com/octo/demo")

    # 1. Pre-connect gate under blackhole fails via probe with zero git spawns.
    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False, wall_time=clock.wall_time, monotonic=clock.monotonic
    )
    with fault_injection(monkeypatch, clock=clock) as injector, bind_connectivity(coord):
        injector.blackhole(delay_s=0.05)
        with pytest.raises(PullRefError) as err:
            asyncio.run(pull_refs.fetch_pull_head(https_published, 1))
        assert err.value.state == "network_error"
        assert err.value.remote_state == "timed_out"
        assert err.value.cause == "connect_timeout"
        injector.assert_zero_spawns("git")

    # 2. Specific remote failure states are preserved on PullRefError instead of collapsing.
    for stderr, expected_remote_state, expected_cause in (
        ("SSL certificate problem: certificate verify failed", "tls_failed", "tls_failed"),
        ("CONNECT tunnel failed, response 407", "proxy_auth_required", "proxy_auth_required"),
        ("The requested URL returned error: 429", "rate_limited", "rate_limited"),
        ("The requested URL returned error: 503", "server_error", "server_error"),
    ):

        async def _fail_git(*_a: Any, _msg: str = stderr, **_kw: Any) -> bytes:
            raise GitCommandError(["fetch"], 128, _msg)

        monkeypatch.setattr(pull_refs, "run_git", _fail_git)
        with pytest.raises(PullRefError) as caught:
            asyncio.run(pull_refs.fetch_pull_head(https_published, 1))
        assert caught.value.state == "network_error"
        assert caught.value.remote_state == expected_remote_state
        assert caught.value.cause == expected_cause


# ── cache/acquire.py & CLI --offline ─────────────────────────────────────────


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="POSIX owner-only cache required")
def test_acquire_source_offline_warm_hit_succeeds_and_cold_miss_fails_before_first_clone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_acquisition_git(monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "README.md").write_text("hello\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "first")
    origin = tmp_path / "origin.git"
    _git(work, "clone", "-q", "--bare", "--template=", "--", str(work), str(origin))

    https_source = classify_root_argument("https://github.com/octo/demo")
    assert isinstance(https_source, GitSource)
    home = tmp_path / "home"

    # Cold miss under manual_offline fails fast BEFORE check_first_clone().
    first_clone_called = False

    async def spy_check_first_clone(*_a: Any, **_kw: Any) -> None:
        nonlocal first_clone_called
        first_clone_called = True

    monkeypatch.setattr(acquire, "check_first_clone", spy_check_first_clone)
    with bind_connectivity(ConnectivityCoordinator(manual_offline=True)):
        with pytest.raises(RemoteAccessError) as missed:
            asyncio.run(acquire_source(https_source, home=home))
        assert missed.value.state == "network_unreachable"
        assert "offline mode is active" in str(missed.value)
        assert not first_clone_called

    # Seed the cache online (via local replica seam), then confirm warm hit succeeds offline!
    monkeypatch.setattr(acquire, "remote_url_for", lambda _s: f"file://{origin.resolve()}")
    seeded = asyncio.run(acquire_source(https_source, home=home))
    with (
        fault_injection(monkeypatch) as injector,
        bind_connectivity(ConnectivityCoordinator(manual_offline=True)),
    ):
        warm = asyncio.run(acquire_source(https_source, home=home))
        assert warm.store_id == seeded.store_id
        injector.assert_zero_spawns()


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="POSIX owner-only cache required")
def test_git_pin_cli_passes_fetch_never_under_manual_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_acquisition_git(monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "README.md").write_text("hello\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "first")
    origin = tmp_path / "origin.git"
    _git(work, "clone", "-q", "--bare", "--template=", "--", str(work), str(origin))
    home = tmp_path / "home"
    pr_url = classify_root_argument("https://github.com/octo/demo/pull/7", reducers=url_reducers())
    assert isinstance(pr_url, GitSource)
    assert pr_url.selection is not None and pr_url.selection.pull_request == 7
    monkeypatch.setattr(acquire, "remote_url_for", lambda _s: f"file://{origin.resolve()}")
    monkeypatch.setattr(acquire, "check_first_clone", lambda *_a, **_kw: asyncio.sleep(0))
    published = asyncio.run(acquire_source(pr_url, home=home))

    seen_fetches: list[str] = []

    async def fake_acquire(*_a: Any, **_kw: Any) -> Any:
        return published

    async def fake_open_pull(_pub: Any, number: int, *, fetch: str, anchor: Any = None) -> PullOpen:
        del anchor
        seen_fetches.append(fetch)
        return PullOpen(number=number, pin=None, unavailable="offline")

    monkeypatch.setattr(git_pin_cli, "acquire_for_cli", fake_acquire)
    monkeypatch.setattr(git_pin_cli, "open_pull_for_cli", fake_open_pull)

    with bind_connectivity(ConnectivityCoordinator(manual_offline=True)):
        selected = asyncio.run(git_pin_cli._select(pr_url, allow_pending=True, serving=True))  # pyright: ignore[reportPrivateUsage]
    assert seen_fetches == ["never"]
    assert selected.published.store_id == published.store_id


def test_cli_offline_flag_wiring_and_refusals(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    (folder / "README.md").write_text("hi\n", encoding="utf-8")
    body = tmp_path / "empty.json"
    body.write_text("{}", encoding="utf-8")

    # Supported subcommands accept --offline without leaving METABROWSER_OFFLINE set.
    res = runner.invoke(
        _cli,
        ["api", "--offline", "/api/source/connectivity", "-C", str(folder), "--data", str(body)],
    )
    assert res.exit_code == 0, res.output
    assert '"state": "manual_offline"' in res.output
    assert os.environ.get(OFFLINE_ENV) is None
    assert current_connectivity() is None
    assert not is_manual_offline()

    # Check --help exposes --offline on serve, open, show, api, doctor, check.
    for cmd in ("serve", "open", "show", "api", "doctor", "check"):
        help_res = runner.invoke(_cli, [cmd, "--help"])
        assert help_res.exit_code == 0 and "--offline" in help_res.output, cmd

    # Explicitly refuse metab fetch --offline and metab remote --offline with CLIError.
    fetch_res = runner.invoke(_cli, ["fetch", "--offline", "https://github.com/octo/demo"])
    assert fetch_res.exit_code != 0
    assert isinstance(fetch_res.exception, CLIError)
    assert "--offline is not valid with `metab fetch`" in str(fetch_res.exception)

    remote_res = runner.invoke(_cli, ["remote", "--offline", "example.org:/srv/repo"])
    assert remote_res.exit_code != 0
    assert isinstance(remote_res.exception, CLIError)
    assert "--offline is not valid with `metab remote`" in str(remote_res.exception)


# ── Review A regressions: A3, A4 (mirror/origin_tip), A6, A12 ────────────────


def test_a6_coordinator_aclose_cancels_shielded_in_flight_probes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A6: aclose() cancels both _canary_tasks and shielded _in_flight_probes tasks."""

    started = asyncio.Event()
    never = asyncio.Event()

    async def hung_probe(
        host: str,
        port: int = 443,
        *,
        timeout_s: float = 3.0,
        honor_all_proxy: bool = False,
        bypass_cache: bool = False,
    ) -> network_cause.ProbeResult | None:
        del host, port, timeout_s, honor_all_proxy, bypass_cache
        started.set()
        await never.wait()
        return None

    monkeypatch.setattr(network_cause, "probe_target_for", lambda h, p, **_kw: (h, p, False))
    monkeypatch.setattr(network_cause, "probe_host", hung_probe)

    async def scenario() -> None:
        coord = ConnectivityCoordinator(manual_offline=False)
        assert coord.schedule_canary_probes(["api.github.com"]) == 1
        await asyncio.wait_for(started.wait(), timeout=2.0)
        assert len(coord._in_flight_probes) == 1  # pyright: ignore[reportPrivateUsage]
        inner_task = next(iter(coord._in_flight_probes.values()))  # pyright: ignore[reportPrivateUsage]
        assert not inner_task.done()

        await coord.aclose()
        assert coord._canary_tasks == set()  # pyright: ignore[reportPrivateUsage]
        assert coord._in_flight_probes == {}  # pyright: ignore[reportPrivateUsage]
        assert inner_task.done() and inner_task.cancelled()

    asyncio.run(scenario())


def test_a12_schedule_canary_probes_preserves_per_host_port_and_proxy_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A12: schedule_canary_probes() reuses remembered (port, honor_all_proxy) per host."""

    seen: list[tuple[str, int, bool]] = []

    async def spy_probe(
        host: str,
        port: int = 443,
        *,
        timeout_s: float = 3.0,
        honor_all_proxy: bool = False,
        bypass_cache: bool = False,
    ) -> network_cause.ProbeResult:
        del timeout_s, bypass_cache
        seen.append((host, port, honor_all_proxy))
        return network_cause.ProbeResult(
            host=host,
            port=port,
            via_proxy=False,
            verdict="connect_timeout",
            dns_ms=1.0,
            attempts=(),
            timeout_s=3.0,
            control=None,
            at=time.monotonic(),
            at_wall="2026-12-25T12:00:00Z",
        )

    monkeypatch.setattr(network_cause, "probe_target_for", lambda h, p, **_kw: (h, p, False))
    monkeypatch.setattr(network_cause, "probe_host", spy_probe)

    async def scenario() -> None:
        clock = _start_clock()
        coord = ConnectivityCoordinator(
            manual_offline=False, wall_time=clock.wall_time, monotonic=clock.monotonic
        )
        try:
            status = await coord.ensure_reachable("git.example.com", 8443, honor_all_proxy=True)
            assert status.state == "offline"
            seen.clear()
            assert coord.schedule_canary_probes(["git.example.com"]) == 1
            tasks = list(coord._canary_tasks)  # pyright: ignore[reportPrivateUsage]
            await asyncio.gather(*tasks)
            assert seen == [("git.example.com", 8443, True)]
        finally:
            await coord.aclose()

    asyncio.run(scenario())


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="POSIX owner-only cache required")
def test_a4_update_store_and_origin_tip_pre_connect_gate_fail_fast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A4: update_store() and StoreMirror.origin_tip() gate https:// origins via
    is_manual_offline() and ensure_reachable(..., honor_all_proxy=True) with zero git spawns."""

    from metabrowser.cache.served_mirror import StoreMirror
    from metabrowser.cache.update import RefreshOutcome, update_store
    from metabrowser.mirror_refresh import PROBED_REF_PREFIX, OriginProbeError

    _patch_acquisition_git(monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "README.md").write_text("hello\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "first")
    origin = tmp_path / "origin.git"
    _git(work, "clone", "-q", "--bare", "--template=", "--", str(work), str(origin))
    home = tmp_path / "home"
    published = asyncio.run(acquire_source(_file_source(origin), home=home))
    https_source = classify_root_argument("https://github.com/octo/demo")
    assert isinstance(https_source, GitSource)
    https_published = replace(published, source=https_source)
    mirror = StoreMirror.from_published(https_published)
    monkeypatch.setattr(acquire, "remote_url_for", lambda _s: "https://github.com/octo/demo")

    # 1. Blackhole fails fast via ensure_reachable (<= 3 s) with zero git spawns.
    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False, wall_time=clock.wall_time, monotonic=clock.monotonic
    )
    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        fi.blackhole(delay_s=0.05)
        upd = asyncio.run(
            update_store(home, published.store_key, remote_url="https://github.com/octo/demo")
        )
        assert upd.outcome is RefreshOutcome.timed_out
        assert upd.connectivity_recorded is True
        fi.assert_zero_spawns("git")

        with pytest.raises(OriginProbeError) as probe_err:
            asyncio.run(mirror.origin_tip(f"{PROBED_REF_PREFIX}main"))
        assert probe_err.value.connectivity_recorded is True
        fi.assert_zero_spawns("git")

    # 2. Manual offline fails fast with zero git spawns even on explicit retry=True.
    offline_coord = ConnectivityCoordinator(manual_offline=True)
    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(offline_coord):
        upd_offline = asyncio.run(
            update_store(
                home, published.store_key, remote_url="https://github.com/octo/demo", retry=True
            )
        )
        assert upd_offline.outcome is RefreshOutcome.network_unreachable
        assert upd_offline.connectivity_recorded is True
        with pytest.raises(OriginProbeError) as probe_offline:
            asyncio.run(mirror.origin_tip(f"{PROBED_REF_PREFIX}main"))
        assert probe_offline.value.connectivity_recorded is True
        fi.assert_zero_spawns("git")


@needs_git
@pytest.mark.skipif(os.name != "posix", reason="POSIX owner-only cache required")
def test_a3_foreground_comparison_releases_network_slot_during_external_flock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A3: pulls.prepare_pull_comparison(..., slot_factory=rc.slot) waits on a busy external
    store_fetch_lock OUTSIDE Tier 3 NetworkSlots so peer jobs can still acquire the slot."""

    import subprocess
    import threading

    from metabrowser.builtin_plugins.github import pulls
    from metabrowser.builtin_plugins.github.pull_record import (
        PULL_RECORD_PROJECTION,
        PULL_RECORD_SCHEMA,
        PullRecord,
        PullRequest,
        PullSide,
        Truncation,
    )
    from metabrowser.mirror_refresh import RefreshCoordinator

    _patch_acquisition_git(monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    (work / "README.md").write_text("v1\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "base")
    base_sha = subprocess.check_output(
        ["git", "-C", str(work), "rev-parse", "HEAD"], text=True
    ).strip()
    origin = tmp_path / "origin.git"
    _git(work, "clone", "-q", "--bare", "--template=", "--", str(work), str(origin))

    home = tmp_path / "home"
    published = asyncio.run(acquire_source(_file_source(origin), home=home))

    # Add a PR head commit only in origin so fetch_pull_head must fetch into the store.
    (work / "README.md").write_text("v2\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "pr change")
    head_sha = subprocess.check_output(
        ["git", "-C", str(work), "rev-parse", "HEAD"], text=True
    ).strip()
    _git(work, "push", "-q", str(origin), "HEAD:refs/pull/7/head")

    record = PullRecord(
        schema_version=PULL_RECORD_SCHEMA,
        projection_version=PULL_RECORD_PROJECTION,
        source="https://github.com/octo/demo",
        number=7,
        fetched_at="2026-12-25T12:00:00Z",
        reader="gh:octo",
        etags={},
        pull=PullRequest(
            number=7,
            title="Test PR",
            body="",
            body_truncated=False,
            state="open",
            draft=False,
            merged=False,
            merged_by=None,
            commits=1,
            merge_commit_sha=None,
            labels=(),
            author="octo",
            created_at="2026-12-25T11:00:00Z",
            updated_at="2026-12-25T12:00:00Z",
            merged_at=None,
            closed_at=None,
            base=PullSide(ref="main", sha=base_sha, repository=None),
            head=PullSide(ref="topic", sha=head_sha, repository=None),
            html_url="https://github.com/octo/demo/pull/7",
        ),
        issue_comments=(),
        reviews=(),
        review_comments=(),
        comparison=None,
        unavailable={"comparison": "no_store"},
        truncated=Truncation(
            issue_comments=False, reviews=False, review_comments=False, text=False
        ),
    )
    pulls.write_pull_record(published.home, published.slug, record)

    held = threading.Event()
    release = threading.Event()

    def hold_external_lock() -> None:
        with store_fetch_lock(published.home, published.store_key):
            held.set()
            release.wait(timeout=10.0)

    async def scenario() -> None:
        rc = RefreshCoordinator(limit=1)
        holder = threading.Thread(target=hold_external_lock, daemon=True)
        holder.start()
        assert held.wait(timeout=5.0)
        try:
            task = asyncio.create_task(
                pulls.prepare_pull_comparison(published, record, slot_factory=rc.slot)
            )
            await asyncio.sleep(0.15)
            # External flock is still held -> Tier 3 NetworkSlots MUST remain free!
            assert not task.done()
            assert not rc.slot().locked()
            async with asyncio.timeout(1.0), rc.slot():
                pass
            release.set()
            prepared = await asyncio.wait_for(task, timeout=10.0)
            assert prepared is not None and prepared.comparison is not None
            assert prepared.comparison.head == head_sha
        finally:
            release.set()
            holder.join(timeout=5.0)
            await rc.aclose()

    asyncio.run(scenario())


# ── Robustness Layer 1: mb-r99f, mb-b311, mb-w67y ────────────────────────────


def _reachable_probe(
    host: str = "api.github.com",
    *,
    latency_ms: float = 55.0,
    at_wall: str = "2026-12-25T12:00:00Z",
) -> network_cause.ProbeResult:
    return network_cause.ProbeResult(
        host=host,
        port=443,
        via_proxy=False,
        verdict="reachable",
        dns_ms=6.2,
        attempts=(network_cause.Attempt("140.82.112.6", "connected", latency_ms),),
        timeout_s=3.0,
        control=None,
        at=time.monotonic(),
        at_wall=at_wall,
    )


def _unreachable_probe(
    host: str = "api.github.com",
    *,
    verdict: network_cause.ProbeVerdict = "connect_timeout",
    at_wall: str = "2026-12-25T12:00:00Z",
) -> network_cause.ProbeResult:
    attempts = (
        ()
        if verdict == "dns_failed"
        else (network_cause.Attempt("20.172.24.160", "timeout", 2000.0),)
    )
    return network_cause.ProbeResult(
        host=host,
        port=443,
        via_proxy=False,
        verdict=verdict,
        dns_ms=None if verdict == "dns_failed" else 5.0,
        attempts=attempts,
        timeout_s=2.0,
        control=None,
        at=time.monotonic(),
        at_wall=at_wall,
    )


def test_reachable_probe_caps_transport_timeout_at_degraded_and_records_probe_summary() -> None:
    """mb-r99f: A reachable TCP probe keeps a transport timeout at degraded (never offline),
    even across repeated timeouts, while an unreachable probe transitions immediately to offline."""

    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=clock.wall_time,
        monotonic=clock.monotonic,
        jitter_rng=lambda: 0.5,
    )
    reachable = _reachable_probe(latency_ms=55.0)
    first = coord.record_failure(
        "api.github.com", "connect_timeout", probe=reachable, detail="TLS handshake timeout"
    )
    assert first.state == "degraded"
    assert first.cause == "connect_timeout"
    assert first.consecutive_failures == 1
    assert first.last_probe == reachable
    assert coord.should_defer("api.github.com") is None

    # Even a second timeout with a reachable probe stays degraded, NEVER offline.
    second = coord.record_failure(
        "api.github.com", "connect_timeout", probe=reachable, detail="TLS handshake timeout"
    )
    assert second.state == "degraded"
    assert second.consecutive_failures == 2
    assert coord.should_defer("api.github.com") is None

    # Once a fresh probe proves the host is unreachable, it transitions to offline immediately.
    unreachable = _unreachable_probe(verdict="connect_timeout")
    third = coord.record_failure("api.github.com", "connect_timeout", probe=unreachable)
    assert third.state == "offline"
    assert coord.should_defer("api.github.com") is not None

    # And on a fresh host, a single failed reachability probe confirms offline on failure #1.
    other = coord.record_failure(
        "git.example.com",
        "dns_failed",
        probe=_unreachable_probe("git.example.com", verdict="dns_failed"),
    )
    assert other.state == "offline"
    assert other.consecutive_failures == 1


def test_auto_canary_timer_self_heals_backs_off_deduplicates_and_cancels_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """mb-b311: record_failure() auto-schedules one bounded recovery canary timer per host,
    heals automatically on success, backs off on continued failure, cancels on record_success()
    and aclose(), and leaks zero timers."""

    async def scenario() -> None:
        # 1. Self-heal from degraded/offline automatically via bounded timer.
        probed = asyncio.Event()
        probe_calls: list[str] = []
        should_succeed = [True]

        async def fake_probe_host(
            host: str,
            port: int = 443,
            *,
            timeout_s: float = 3.0,
            honor_all_proxy: bool = False,
            bypass_cache: bool = False,
        ) -> network_cause.ProbeResult:
            del port, timeout_s, honor_all_proxy, bypass_cache
            probe_calls.append(host)
            probed.set()
            if should_succeed[0]:
                return _reachable_probe(host, latency_ms=18.5)
            return _unreachable_probe(host, verdict="connect_timeout")

        monkeypatch.setattr(network_cause, "probe_target_for", lambda h, p, **_kw: (h, p, False))
        monkeypatch.setattr(network_cause, "probe_host", fake_probe_host)

        clock = _start_clock()
        coord = ConnectivityCoordinator(
            manual_offline=False,
            wall_time=clock.wall_time,
            monotonic=clock.monotonic,
            probe_backoff_initial_s=0.01,
            probe_backoff_cap_s=0.04,
            jitter_rng=lambda: 0.5,
        )
        try:
            coord.record_failure(
                "api.github.com",
                "connect_timeout",
                probe=_reachable_probe(latency_ms=42.0),
                detail="TLS handshake timeout",
            )
            assert coord.host_state("api.github.com").state == "degraded"
            assert len(coord._canary_timers) == 1  # pyright: ignore[reportPrivateUsage]

            # A second failure while a timer is pending does NOT duplicate the timer.
            coord.record_failure("api.github.com", "connect_timeout", probe=_reachable_probe())
            assert len(coord._canary_timers) == 1  # pyright: ignore[reportPrivateUsage]

            # Auto-canary fires and heals the host automatically back to online.
            await asyncio.wait_for(probed.wait(), timeout=2.0)
            # Wait for the canary task to complete record_success().
            tasks = list(coord._canary_tasks)  # pyright: ignore[reportPrivateUsage]
            if tasks:
                await asyncio.gather(*tasks)
            assert probe_calls == ["api.github.com"]
            assert coord.host_state("api.github.com").state == "online"
            assert coord.recovery_epoch == 1
            assert coord._canary_timers == {}  # pyright: ignore[reportPrivateUsage]

            # 2. Failed auto-canary reschedules with exponential backoff (still 1 timer).
            probed.clear()
            probe_calls.clear()
            should_succeed[0] = False
            coord_backoff = ConnectivityCoordinator(
                manual_offline=False,
                wall_time=clock.wall_time,
                monotonic=clock.monotonic,
                probe_backoff_initial_s=0.01,
                probe_backoff_cap_s=0.04,
                jitter_rng=lambda: 0.5,
            )
            try:
                coord_backoff.record_failure(
                    "api.github.com", "connect_timeout", probe=_unreachable_probe()
                )
                assert coord_backoff.host_state("api.github.com").state == "offline"
                first_deadline = coord_backoff.host_state("api.github.com").next_probe_at
                await asyncio.wait_for(probed.wait(), timeout=2.0)
                tasks = list(coord_backoff._canary_tasks)  # pyright: ignore[reportPrivateUsage]
                if tasks:
                    await asyncio.gather(*tasks)
                assert len(probe_calls) >= 1
                assert coord_backoff.host_state("api.github.com").consecutive_failures >= 2
                second_deadline = coord_backoff.host_state("api.github.com").next_probe_at
                assert first_deadline is not None and second_deadline is not None
                assert second_deadline > first_deadline
                assert len(coord_backoff._canary_timers) <= 1  # pyright: ignore[reportPrivateUsage]
            finally:
                await coord_backoff.aclose()

            # 3. Real request succeeding via record_success() cancels pending timer cleanly.
            probed.clear()
            probe_calls.clear()
            coord_cancel = ConnectivityCoordinator(
                manual_offline=False,
                wall_time=clock.wall_time,
                monotonic=clock.monotonic,
                probe_backoff_initial_s=5.0,
                probe_backoff_cap_s=30.0,
                jitter_rng=lambda: 0.5,
            )
            try:
                coord_cancel.record_failure(
                    "api.github.com", "connect_timeout", probe=_unreachable_probe()
                )
                assert len(coord_cancel._canary_timers) == 1  # pyright: ignore[reportPrivateUsage]
                coord_cancel.record_success("api.github.com")
                assert coord_cancel._canary_timers == {}  # pyright: ignore[reportPrivateUsage]
                await asyncio.sleep(0.02)
                assert probe_calls == []

                # 4. aclose() cancels pending timers with zero leaks and blocks further arming.
                coord_cancel.record_failure(
                    "api.github.com", "connect_timeout", probe=_unreachable_probe()
                )
                assert len(coord_cancel._canary_timers) == 1  # pyright: ignore[reportPrivateUsage]
                await coord_cancel.aclose()
                assert coord_cancel._canary_timers == {}  # pyright: ignore[reportPrivateUsage]
                coord_cancel.record_failure(
                    "api.github.com", "connect_timeout", probe=_unreachable_probe()
                )
                assert coord_cancel._canary_timers == {}  # pyright: ignore[reportPrivateUsage]
                await asyncio.sleep(0.02)
                assert probe_calls == []
            finally:
                await coord_cancel.aclose()
        finally:
            await coord.aclose()

    asyncio.run(scenario())


def test_recent_transitions_ring_buffer_bounds_duration_and_redacts_secrets() -> None:
    """mb-w67y: recent_transitions is bounded to RECENT_TRANSITIONS_LIMIT, computes recovery
    duration_s, includes probe summaries, and redacts any secret/token text in detail."""

    from metabrowser.connectivity import RECENT_TRANSITIONS_LIMIT, TRANSITION_DETAIL_MAX_CHARS

    clock = _start_clock()
    coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=clock.wall_time,
        monotonic=clock.monotonic,
        jitter_rng=lambda: 0.5,
    )
    secret_detail = (
        "TLS handshake timeout Authorization: Bearer ghp_1234567890abcdefghijklmnop1234567890 "
        "https://alice:supersecret@api.github.com/user " + ("x" * 240)
    )
    coord.record_failure(
        "api.github.com",
        "connect_timeout",
        probe=_reachable_probe(latency_ms=55.4),
        detail=secret_detail,
    )
    clock.advance(12.5)
    coord.record_success("api.github.com", probe=_reachable_probe(latency_ms=21.0))

    transitions = coord.recent_transitions()
    assert len(transitions) == 2
    t_fail, t_recover = transitions
    assert t_fail["host"] == "api.github.com"
    assert t_fail["from_state"] == "online"
    assert t_fail["to_state"] == "degraded"
    assert t_fail["cause"] == "connect_timeout"
    assert t_fail["duration_s"] is None
    assert t_fail["probe"] == {
        "target": "api.github.com:443",
        "verdict": "reachable",
        "reachable": True,
        "latency_ms": 55.4,
        "probed_at": "2026-12-25T12:00:00Z",
    }
    assert t_fail["detail"] is not None
    assert len(t_fail["detail"]) <= TRANSITION_DETAIL_MAX_CHARS
    assert "ghp_" not in t_fail["detail"]
    assert "supersecret" not in t_fail["detail"]

    assert t_recover["host"] == "api.github.com"
    assert t_recover["from_state"] == "degraded"
    assert t_recover["to_state"] == "online"
    assert t_recover["duration_s"] == pytest.approx(12.5)
    assert t_recover["probe"]["reachable"] is True
    assert t_recover["probe"]["latency_ms"] == 21.0

    # Ring buffer never exceeds RECENT_TRANSITIONS_LIMIT and keeps the newest entries.
    for idx in range(RECENT_TRANSITIONS_LIMIT + 4):
        clock.advance(1.0)
        coord.record_failure("api.github.com", "server_error", detail=f"HTTP 503 #{idx}")
        clock.advance(1.0)
        coord.record_success("api.github.com")
    bounded = coord.recent_transitions()
    assert len(bounded) == RECENT_TRANSITIONS_LIMIT
    assert bounded[-2]["detail"] == f"HTTP 503 #{RECENT_TRANSITIONS_LIMIT + 3}"
    assert bounded[-1]["to_state"] == "online"

    # Defensive copy: mutating a returned probe dict must not mutate retained history.
    coord.record_failure(
        "api.github.com",
        "connect_timeout",
        probe=_reachable_probe(latency_ms=33.0),
        detail="TLS handshake timeout",
    )
    snap1 = coord.recent_transitions()
    assert snap1[-1]["probe"] is not None
    snap1[-1]["probe"]["verdict"] = "tampered"
    snap2 = coord.recent_transitions()
    assert snap2[-1]["probe"]["verdict"] == "reachable"


def test_http_degraded_causes_do_not_arm_tcp_canary_or_falsely_heal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review HIGH #1: HTTP-layer degraded causes (rate_limited, server_error) never set
    next_probe_at, never arm a TCP auto-canary, and cancel any pre-existing transport timer."""

    probe_calls: list[str] = []

    async def spy_probe_host(
        host: str,
        port: int = 443,
        *,
        timeout_s: float = 3.0,
        honor_all_proxy: bool = False,
        bypass_cache: bool = False,
    ) -> network_cause.ProbeResult:
        del port, timeout_s, honor_all_proxy, bypass_cache
        probe_calls.append(host)
        return _reachable_probe(host, latency_ms=10.0)

    monkeypatch.setattr(network_cause, "probe_target_for", lambda h, p, **_kw: (h, p, False))
    monkeypatch.setattr(network_cause, "probe_host", spy_probe_host)

    async def scenario() -> None:
        clock = _start_clock()
        coord = ConnectivityCoordinator(
            manual_offline=False,
            wall_time=clock.wall_time,
            monotonic=clock.monotonic,
            probe_backoff_initial_s=0.01,
            probe_backoff_cap_s=0.04,
            jitter_rng=lambda: 0.5,
        )
        try:
            for cause in ("rate_limited", "server_error"):
                snap = coord.record_failure("api.github.com", cause)
                assert snap.state == "degraded"
                assert snap.next_probe_at is None
                assert coord._canary_timers == {}  # pyright: ignore[reportPrivateUsage]
            await asyncio.sleep(0.04)
            assert probe_calls == []
            assert coord.host_state("api.github.com").state == "degraded"

            # A pre-existing transport canary timer is cancelled if an HTTP degraded answer arrives.
            coord.record_failure(
                "api.github.com", "connect_timeout", probe=_reachable_probe(latency_ms=40.0)
            )
            assert len(coord._canary_timers) == 1  # pyright: ignore[reportPrivateUsage]
            snap_rl = coord.record_failure("api.github.com", "rate_limited")
            assert snap_rl.state == "degraded"
            assert snap_rl.next_probe_at is None
            assert coord._canary_timers == {}  # pyright: ignore[reportPrivateUsage]
            await asyncio.sleep(0.04)
            assert probe_calls == []
            assert coord.host_state("api.github.com").state == "degraded"
        finally:
            await coord.aclose()

    asyncio.run(scenario())


def test_worker_thread_auto_canary_arming_cancellation_and_stale_fire_safety(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review HIGH #2, MEDIUM #4, LOW #7: bind_loop() enables worker-thread (asyncio.to_thread)
    auto-canary arming and cancellation, and a stale _fire() handle never cancels a newer timer."""

    probed = asyncio.Event()
    probe_calls: list[str] = []

    async def spy_probe_host(
        host: str,
        port: int = 443,
        *,
        timeout_s: float = 3.0,
        honor_all_proxy: bool = False,
        bypass_cache: bool = False,
    ) -> network_cause.ProbeResult:
        del port, timeout_s, honor_all_proxy, bypass_cache
        probe_calls.append(host)
        probed.set()
        return _reachable_probe(host, latency_ms=12.0)

    monkeypatch.setattr(network_cause, "probe_target_for", lambda h, p, **_kw: (h, p, False))
    monkeypatch.setattr(network_cause, "probe_host", spy_probe_host)

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        clock = _start_clock()
        coord = ConnectivityCoordinator(
            manual_offline=False,
            wall_time=clock.wall_time,
            monotonic=clock.monotonic,
            probe_backoff_initial_s=0.01,
            probe_backoff_cap_s=0.04,
            jitter_rng=lambda: 0.5,
        )
        coord.bind_loop(loop)
        try:
            # 1. Worker-thread record_failure arms a canary on the bound loop and heals host.
            await asyncio.to_thread(
                coord.record_failure,
                "api.github.com",
                "connect_timeout",
                probe=_reachable_probe(latency_ms=30.0),
            )
            await asyncio.wait_for(probed.wait(), timeout=2.0)
            tasks = list(coord._canary_tasks)  # pyright: ignore[reportPrivateUsage]
            if tasks:
                await asyncio.gather(*tasks)
            assert probe_calls == ["api.github.com"]
            assert coord.host_state("api.github.com").state == "online"

            # 2. Worker-thread record_success cancels a worker-thread armed timer before it fires.
            probed.clear()
            probe_calls.clear()
            coord2 = ConnectivityCoordinator(
                manual_offline=False,
                wall_time=clock.wall_time,
                monotonic=clock.monotonic,
                probe_backoff_initial_s=5.0,
                probe_backoff_cap_s=30.0,
                jitter_rng=lambda: 0.5,
            )
            coord2.bind_loop(loop)
            try:
                await asyncio.to_thread(
                    coord2.record_failure,
                    "api.github.com",
                    "connect_timeout",
                    probe=_reachable_probe(),
                )
                # Yield a turn so loop.call_soon_threadsafe(_arm_on_loop) runs.
                await asyncio.sleep(0)
                assert len(coord2._canary_timers) == 1  # pyright: ignore[reportPrivateUsage]
                await asyncio.to_thread(coord2.record_success, "api.github.com")
                await asyncio.sleep(0)
                assert probe_calls == []
                assert coord2._canary_timers == {}  # pyright: ignore[reportPrivateUsage]
            finally:
                await coord2.aclose()

            # 3. Stale _fire() callback whose handle was replaced in _canary_timers returns cleanly
            # without deleting the newer timer or scheduling a probe.
            probed.clear()
            probe_calls.clear()
            coord3 = ConnectivityCoordinator(
                manual_offline=False,
                wall_time=clock.wall_time,
                monotonic=clock.monotonic,
                probe_backoff_initial_s=10.0,
                probe_backoff_cap_s=30.0,
                jitter_rng=lambda: 0.5,
            )
            try:
                coord3.record_failure(
                    "api.github.com", "connect_timeout", probe=_unreachable_probe()
                )
                key = (id(loop), "api.github.com")
                stale_loop, stale_handle, stale_deadline = coord3._canary_timers[key]  # pyright: ignore[reportPrivateUsage]
                assert stale_loop is loop
                newer_handle = loop.call_later(60.0, lambda: None)
                coord3._canary_timers[key] = (loop, newer_handle, stale_deadline + 10.0)  # pyright: ignore[reportPrivateUsage]
                try:
                    # Run the stale timer's callback directly (as if cancel hadn't executed yet).
                    stale_handle._run()  # pyright: ignore[reportPrivateUsage]
                    assert coord3._canary_timers[key][1] is newer_handle  # pyright: ignore[reportPrivateUsage]
                    assert not newer_handle.cancelled()
                    assert probe_calls == []
                finally:
                    stale_handle.cancel()
                    newer_handle.cancel()
            finally:
                await coord3.aclose()
        finally:
            await coord.aclose()

    asyncio.run(scenario())


def test_is_connectivity_recorded_walks_cause_and_context_chains_safely() -> None:
    """Review MEDIUM #5: is_connectivity_recorded() walks multi-hop chains without cycling."""

    from metabrowser.connectivity import is_connectivity_recorded

    class _FlaggedError(Exception):
        connectivity_recorded = True

    root = _FlaggedError("recorded")
    mid = RuntimeError("wrapped")
    mid.__cause__ = root
    outer = ValueError("outer")
    outer.__context__ = mid
    assert is_connectivity_recorded(outer) is True

    # Suppressed context does not falsely report recorded.
    suppressed = ValueError("suppressed")
    suppressed.__context__ = root
    suppressed.__suppress_context__ = True
    assert is_connectivity_recorded(suppressed) is False

    # Cycle-safe when unflagged exceptions reference each other.
    a = RuntimeError("a")
    b = RuntimeError("b")
    a.__cause__ = b
    b.__cause__ = a
    assert is_connectivity_recorded(a) is False
