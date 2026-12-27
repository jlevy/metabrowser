"""Self-tests for the Layer 1 Python fault-injection and simulation harness."""

from __future__ import annotations

import asyncio
import os
import socket
import stat
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from metabrowser import network_cause
from metabrowser.builtin_plugins.github import gh, gh_budget
from metabrowser.cache.origin import (
    classify_remote_failure,
    ls_remote_head_args,
    mirror_fetch_args,
    parse_symref_head,
)
from metabrowser.git.process import (
    ACQUISITION_POLICY,
    GitCommandError,
    GitTimeoutError,
    run_git,
)
from metabrowser.git.tree_source import GitPath
from tests.fault_injector import DualClock, _gh_stderr, _git_stderr, fault_injection
from tests.github_browsing import browsing
from tests.github_pull_fixture import Origin, install_fake_gh, scenario
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="fake gh scripts require POSIX"),
]

_CORE_QUERY = "query PullCore($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { pull: pullRequest(number: $number) { number } } }"


def _install_local_gh_stub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "local-gh-bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "gh"
    script.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ]; then\n'
        '  echo "gh version 2.98.0 (2026-08-20)"\n'
        "  exit 0\n"
        "fi\n"
        'if [ "$1" = "stack" ] && [ "$2" = "--version" ]; then\n'
        '  echo "gh stack version 0.1.0"\n'
        "  exit 0\n"
        "fi\n"
        'echo "unexpected gh invocation: $*" >&2\n'
        "exit 2\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def _install_scenario_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin) -> None:
    for name, value in install_fake_gh(tmp_path, scenario(origin)).items():
        monkeypatch.setenv(name, value)


def test_every_cause_diagnostic_classifies_back_to_itself() -> None:
    for cause in network_cause.CAUSES:
        assert network_cause.classify(_git_stderr(cause)) == cause
        assert network_cause.classify(_gh_stderr(cause).decode("utf-8")) == cause


def test_offline_and_flaky_rate_limited_emit_http_429_stderr(
    tmp_path: Path, pull_origin: Origin
) -> None:
    with fault_injection() as injector:
        injector.offline("rate_limited")
        with pytest.raises(GitCommandError) as offline_err:
            asyncio.run(
                run_git(
                    ls_remote_head_args(pull_origin.url),
                    cwd=tmp_path,
                    policy=ACQUISITION_POLICY,
                )
            )
        assert network_cause.classify(offline_err.value.stderr_summary) == "rate_limited"
        assert network_cause.http_status(offline_err.value.stderr_summary) == 429

        injector.flaky(1, cause="rate_limited")
        with pytest.raises(GitCommandError) as flaky_err:
            asyncio.run(
                run_git(
                    ls_remote_head_args(pull_origin.url),
                    cwd=tmp_path,
                    policy=ACQUISITION_POLICY,
                )
            )
        assert network_cause.classify(flaky_err.value.stderr_summary) == "rate_limited"
        assert network_cause.http_status(flaky_err.value.stderr_summary) == 429


def test_fault_injection_clears_host_proxy_and_control_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host_env = {
        "HTTPS_PROXY": "http://proxy.corp:8080",
        "https_proxy": "http://proxy.corp:8080",
        "HTTP_PROXY": "http://proxy.corp:8080",
        "http_proxy": "http://proxy.corp:8080",
        "ALL_PROXY": "socks5://proxy.corp:1080",
        "all_proxy": "socks5://proxy.corp:1080",
        "NO_PROXY": "internal.corp",
        "no_proxy": "internal.corp",
        network_cause.CONTROL_ENV: "0",
    }
    for name, value in host_env.items():
        monkeypatch.setenv(name, value)

    with fault_injection() as injector:
        for name in host_env:
            assert name not in os.environ

        injector.offline("dns_failed", control_reachable=False)
        probe = asyncio.run(network_cause.probe())
        assert probe is not None
        assert probe.via_proxy is False
        assert probe.host == network_cause.PROBE_HOST
        assert probe.verdict == "dns_failed"
        assert probe.control is not None and probe.control.reachable is False

        # Explicit CONTROL_ENV=0 inside the block disables the control probe cleanly.
        monkeypatch.setenv(network_cause.CONTROL_ENV, "0")
        network_cause.forget_probes()
        probe_no_ctrl = asyncio.run(network_cause.probe())
        assert probe_no_ctrl is not None and probe_no_ctrl.control is None

    for name, value in host_env.items():
        assert os.environ.get(name) == value


def test_incremental_clock_advances_expire_cached_probes() -> None:
    with fault_injection() as injector:
        injector.offline("dns_failed", control_reachable=False)

        async def run() -> None:
            # Advancing before the first probe must not prematurely expire that probe.
            injector.advance(20.0)
            p1 = await network_cause.probe()
            assert p1 is not None
            assert injector.spawn_count("probe") == 1

            # Two 10 s steps (20 s < PROBE_INTERVAL_S) reuse the cached probe.
            injector.advance(10.0)
            injector.advance(10.0)
            p_cached = await network_cause.probe()
            assert p_cached is p1
            assert injector.spawn_count("probe") == 1

            # Four more 10 s steps (six 10 s steps = 60 s > PROBE_INTERVAL_S) expire it.
            for _ in range(4):
                injector.advance(10.0)
            p2 = await network_cause.probe()
            assert p2 is not None and p2 is not p1
            assert injector.spawn_count("probe") == 2

        asyncio.run(run())


def test_advance_expires_probes_exactly_across_fractional_monotonic_bases() -> None:
    """``FaultInjector.advance(PROBE_INTERVAL_S)`` expires cached probes even when an
    explicit ``start_monotonic`` triggers IEEE-754 ``(x + 30.0) - x < 30.0`` rounding,
    and ``DualClock()`` defaults to a deterministic clean monotonic base."""

    assert DualClock().monotonic() == DualClock().monotonic() == 1000.0

    interval = network_cause.PROBE_INTERVAL_S
    bases = [100.0 + i * 0.123456789 for i in range(500)]
    rounding_down = [x for x in bases if (x + interval) - x < interval]
    assert len(rounding_down) >= 10, "test bases must exercise IEEE-754 subtraction rounding"

    async def check_base(start_monotonic: float) -> None:
        clock = DualClock(start_monotonic=start_monotonic)
        with fault_injection(clock=clock) as injector:
            injector.offline("dns_failed", control_reachable=False)
            first = await network_cause.probe()
            assert first is not None and first.verdict == "dns_failed"
            assert injector.spawn_count("probe") == 1
            # Single exact step equal to PROBE_INTERVAL_S must expire the cached probe.
            injector.advance(interval)
            second = await network_cause.probe()
            assert second is not None and second is not first
            assert injector.spawn_count("probe") == 2
            # Three 10 s steps summing to PROBE_INTERVAL_S also expire it reliably.
            for _ in range(3):
                injector.advance(interval / 3)
            third = await network_cause.probe()
            assert third is not None and third is not second
            assert injector.spawn_count("probe") == 3

    async def run() -> None:
        for base in rounding_down:
            await check_base(base)

    asyncio.run(run())


def test_mixed_clock_and_injector_advance_expires_probes_on_fractional_bases() -> None:
    """Mixing direct ``clock.advance(...)`` and ``injector.advance(...)`` calls expires
    cached probes at exact ``PROBE_INTERVAL_S`` boundaries even under rounding-down
    fractional ``start_monotonic`` bases."""

    interval = network_cause.PROBE_INTERVAL_S
    candidates = [100.123456789, *(100.0 + i * 0.123456789 for i in range(1, 200))]
    rounding_down = [x for x in candidates if (x + interval) - x < interval]
    assert 100.123456789 in rounding_down
    assert len(rounding_down) >= 10

    async def check_mixed(start_monotonic: float) -> None:
        clock = DualClock(start_monotonic=start_monotonic)
        assert clock.elapsed_monotonic() == 0.0
        assert clock.monotonic() == start_monotonic
        with fault_injection(clock=clock) as injector:
            injector.offline("dns_failed", control_reachable=False)
            first = await network_cause.probe()
            assert first is not None and injector.spawn_count("probe") == 1

            # Direct clock.advance(25) followed by injector.advance(5) must expire exactly.
            clock.advance(interval - 5.0)
            injector.advance(5.0)
            second = await network_cause.probe()
            assert second is not None and second is not first
            assert injector.spawn_count("probe") == 2

            # Interleaved injector.advance + clock.advance + injector.advance also exact.
            injector.advance(10.0)
            clock.advance(interval - 15.0)
            injector.advance(5.0)
            third = await network_cause.probe()
            assert third is not None and third is not second
            assert injector.spawn_count("probe") == 3

            # Sub-threshold mixed advance retains cache; closing remainder expires it.
            clock.advance(interval - 1.0)
            injector.advance(0.5)
            cached = await network_cause.probe()
            assert cached is third
            assert injector.spawn_count("probe") == 3
            injector.advance(0.5)
            fourth = await network_cause.probe()
            assert fourth is not None and fourth is not third
            assert injector.spawn_count("probe") == 4

            expected_elapsed = 3.0 * interval
            assert clock.elapsed_monotonic() == expected_elapsed
            assert clock.monotonic() == start_monotonic + expected_elapsed

    async def run() -> None:
        for base in rounding_down:
            await check_mixed(base)

    asyncio.run(run())


def test_cancelled_blackhole_and_slow_bandwidth_record_cancelled_outcome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    _install_scenario_gh(tmp_path, monkeypatch, pull_origin)

    with fault_injection() as injector:

        async def run() -> None:
            injector.blackhole(delay_s=0.5)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(
                    run_git(
                        ls_remote_head_args(pull_origin.url),
                        cwd=tmp_path,
                        policy=ACQUISITION_POLICY,
                    ),
                    timeout=0.02,
                )
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(gh.gh_api("repos/octo/demo/pulls/7"), timeout=0.02)

            blackhole_calls = injector.take_calls()
            assert [(c.tool, c.mode, c.outcome) for c in blackhole_calls] == [
                ("git", "blackhole", "cancelled"),
                ("gh", "blackhole", "cancelled"),
            ]

            injector.slow_bandwidth(delay_ms=500)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(
                    run_git(
                        ls_remote_head_args(pull_origin.url),
                        cwd=tmp_path,
                        policy=ACQUISITION_POLICY,
                    ),
                    timeout=0.02,
                )
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(gh.gh_api("repos/octo/demo/pulls/7"), timeout=0.02)

            slow_calls = injector.take_calls()
            assert [(c.tool, c.mode, c.outcome) for c in slow_calls] == [
                ("git", "slow_bandwidth", "cancelled"),
                ("gh", "slow_bandwidth", "cancelled"),
            ]

        asyncio.run(run())


def test_flaky_final_failure_reports_transient_fault_to_diagnostic_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    _install_scenario_gh(tmp_path, monkeypatch, pull_origin)

    with fault_injection() as injector:

        async def run() -> None:
            # fail_count=1: final (and only) flaky failure still exposes dns_failed to probe().
            injector.flaky(1, cause="dns_failed")
            with pytest.raises(gh.GhError) as err1:
                await gh.gh_api("repos/octo/demo/pulls/7")
            assert err1.value.cause == "dns_failed"
            assert injector.mode == "online"
            probe1 = network_cause.recent_probe()
            assert probe1 is not None and probe1.verdict == "dns_failed"
            assert probe1.control is not None and probe1.control.reachable is True

            # Subsequent call succeeds immediately, and expired probe reflects recovery.
            recovered = await gh.gh_api("repos/octo/demo/pulls/7")
            assert recovered.status == 200
            injector.advance(network_cause.PROBE_INTERVAL_S)
            probe_after = await network_cause.probe()
            assert probe_after is not None and probe_after.verdict == "reachable"

            # fail_count=2: both failures 1 and 2 produce consistent dns_failed probes.
            injector.flaky(2, cause="dns_failed")
            for _ in range(2):
                with pytest.raises(gh.GhError) as err_n:
                    await gh.gh_api("repos/octo/demo/pulls/7")
                assert err_n.value.cause == "dns_failed"
                probe_n = network_cause.recent_probe()
                assert probe_n is not None and probe_n.verdict == "dns_failed"
            assert injector.mode == "online"
            assert (await gh.gh_api("repos/octo/demo/pulls/7")).status == 200

        asyncio.run(run())


def test_local_git_and_local_gh_pass_through_while_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_local_gh_stub(tmp_path, monkeypatch)
    bare = tmp_path / "local.git"

    with fault_injection(monkeypatch) as injector:
        injector.offline()

        async def run() -> tuple[bytes, str | None, bool]:
            await run_git(["init", "--bare", "--template=", str(bare)], cwd=tmp_path)
            refs = await run_git(["for-each-ref"], cwd=bare)
            version = await gh.gh_version(timeout_s=5.0)
            stack_ok = await gh.gh_stack_available()
            return refs, version, stack_ok

        refs, version, stack_ok = asyncio.run(run())
        assert refs == b""
        assert (bare / "HEAD").is_file()
        assert version == "2.98.0"
        assert stack_ok is True
        injector.assert_zero_spawns()
        assert injector.calls == []


def test_git_ls_remote_and_fetch_follow_scripted_transitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    mirror = tmp_path / "mirror.git"

    with fault_injection(monkeypatch) as injector:

        async def run() -> None:
            await run_git(["init", "--bare", "--template=", str(mirror)], cwd=tmp_path)
            injector.assert_zero_spawns()

            # Online ls-remote and fetch against the local bare fixture repo work.
            ls_out = await run_git(
                ls_remote_head_args(pull_origin.url), cwd=mirror, policy=ACQUISITION_POLICY
            )
            head_ref, head_oid = parse_symref_head(ls_out)
            assert head_ref == "refs/heads/topic" and head_oid == pull_origin["topic"]
            await run_git(
                mirror_fetch_args(pull_origin.url, prune=False),
                cwd=mirror,
                policy=ACQUISITION_POLICY,
            )
            online_calls = injector.take_calls("git")
            assert [c.command for c in online_calls] == ["ls-remote", "fetch"]
            assert all(c.outcome == "ok" and c.mode == "online" for c in online_calls)

            # Offline rejects Git network commands with classified curl/Git stderr.
            injector.offline("dns_failed")
            with pytest.raises(GitCommandError) as failed_ls:
                await run_git(
                    ls_remote_head_args(pull_origin.url), cwd=mirror, policy=ACQUISITION_POLICY
                )
            assert network_cause.classify(failed_ls.value.stderr_summary) == "dns_failed"
            assert classify_remote_failure(failed_ls.value.stderr_summary) == "network_unreachable"

            with pytest.raises(GitCommandError) as failed_fetch:
                await run_git(
                    mirror_fetch_args(pull_origin.url, prune=False),
                    cwd=mirror,
                    policy=ACQUISITION_POLICY,
                )
            assert (
                classify_remote_failure(failed_fetch.value.stderr_summary) == "network_unreachable"
            )

            # Blackhole raises GitTimeoutError fast (<0.5 s).
            injector.blackhole(delay_s=0.05)
            started = time.monotonic()
            with pytest.raises(GitTimeoutError):
                await run_git(
                    ls_remote_head_args(pull_origin.url), cwd=mirror, policy=ACQUISITION_POLICY
                )
            assert time.monotonic() - started < 0.5

            # github_down leaves Git online unless git_also_down=True.
            injector.github_down(503, git_also_down=False)
            await run_git(
                ls_remote_head_args(pull_origin.url), cwd=mirror, policy=ACQUISITION_POLICY
            )
            injector.github_down(503, git_also_down=True)
            with pytest.raises(GitCommandError) as down_git:
                await run_git(
                    ls_remote_head_args(pull_origin.url), cwd=mirror, policy=ACQUISITION_POLICY
                )
            assert classify_remote_failure(down_git.value.stderr_summary) == "server_error"

            # Dynamic recovery back to online works immediately.
            injector.online()
            recovered = await run_git(
                ls_remote_head_args(pull_origin.url), cwd=mirror, policy=ACQUISITION_POLICY
            )
            assert parse_symref_head(recovered)[1] == pull_origin["topic"]

            # Local store reads remain unaffected throughout.
            refs = await run_git(["for-each-ref", "refs/remotes/origin/topic"], cwd=mirror)
            assert pull_origin["topic"].encode("ascii") in refs

        asyncio.run(run())


def test_gh_api_and_graphql_cover_all_fault_modes_and_probes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    _install_scenario_gh(tmp_path, monkeypatch, pull_origin)

    with fault_injection(monkeypatch) as injector:

        async def run() -> None:
            # 1. Online baseline (REST + GraphQL).
            rest = await gh.gh_api("repos/octo/demo/pulls/7")
            assert rest.status == 200
            gql = await gh.gh_graphql(_CORE_QUERY, {"owner": "octo", "name": "demo", "number": 7})
            assert gql["repository"]["pull"]["number"] == 7
            assert injector.spawn_count("gh") == 2
            injector.take_calls()

            # 2. Offline -> network_error + probe with control.reachable is False.
            injector.offline("dns_failed", control_reachable=False)
            with pytest.raises(gh.GhError) as offline_err:
                await gh.gh_api("repos/octo/demo/pulls/7")
            assert offline_err.value.state == "network_error"
            assert offline_err.value.cause == "dns_failed"
            probe = network_cause.recent_probe()
            assert probe is not None and probe.reachable is False
            assert probe.control is not None and probe.control.reachable is False
            assert injector.spawn_count() == 1
            assert injector.spawn_count("probe") == 1

            # 3. github_down(503) -> GhServerError + probe with control.reachable is True.
            injector.github_down(503)
            with pytest.raises(gh.GhServerError) as down_err:
                await gh.gh_api("repos/octo/demo/pulls/7")
            assert down_err.value.status == 503 and down_err.value.cause == "server_error"
            with pytest.raises(gh.GhServerError) as gql_down:
                await gh.gh_graphql(_CORE_QUERY, {"owner": "octo", "name": "demo", "number": 7})
            assert gql_down.value.status == 503
            down_probe = await network_cause.probe()
            assert down_probe is not None and down_probe.reachable is True
            assert down_probe.control is not None and down_probe.control.reachable is True

            # 4. flaky(1) -> 1st attempt gets connection_reset, D6 fast-fail retry
            # recovers within the same gh_api call; flaky(2) exceeds the 1-retry cap.
            injector.take_calls()
            injector.flaky(1, cause="connection_reset")
            recovered = await gh.gh_api("repos/octo/demo/pulls/7")
            assert recovered.status == 200
            assert injector.mode == "online"
            flaky_calls = injector.take_calls("gh")
            assert [call.outcome for call in flaky_calls] == ["injected:connection_reset", "ok"]

            injector.flaky(2, cause="connection_reset")
            with pytest.raises(gh.GhError) as flaky_err:
                await gh.gh_api("repos/octo/demo/pulls/7")
            assert flaky_err.value.state == "network_error"
            assert flaky_err.value.cause == "connection_reset"
            assert injector.mode == "online"
            recovered_after = await gh.gh_api("repos/octo/demo/pulls/7")
            assert recovered_after.status == 200

            # 5. rate_limited("core") -> populates gh_budget hold & observation; graphql unaffected.
            now = injector.clock.now()
            injector.rate_limited("core", reset_in_s=900.0, status=429)
            with pytest.raises(gh.GhError) as limit_err:
                await gh.gh_api("repos/octo/demo/pulls/7", now=now)
            assert limit_err.value.state == "rate_limited"
            assert limit_err.value.reset_at is not None
            assert gh_budget.held_until(now) == limit_err.value.reset_at
            observed = gh_budget.observations(now)
            assert observed["core"]["remaining"] == 0 and observed["core"]["limit"] == 5000
            assert gh_budget.admission(["core"], now=now).reason == "rate_hold"
            gql_ok = await gh.gh_graphql(
                _CORE_QUERY, {"owner": "octo", "name": "demo", "number": 7}, now=now
            )
            assert gql_ok["repository"]["pull"]["number"] == 7

            # rate_limited("graphql", status=403) also exercises 403 rate-limit path.
            gh_budget.forget()
            injector.rate_limited("graphql", reset_in_s=600.0, status=403)
            with pytest.raises(gh.GhError) as gql_limit:
                await gh.gh_graphql(
                    _CORE_QUERY, {"owner": "octo", "name": "demo", "number": 7}, now=now
                )
            assert gql_limit.value.state == "rate_limited"
            assert gh_budget.observations(now)["graphql"]["remaining"] == 0

            # 6. blackhole(0.05) -> completes in <0.5 s via _explained_silence + probe.
            injector.blackhole(delay_s=0.05)
            started = time.monotonic()
            with pytest.raises(gh.GhError) as hole_err:
                await gh.gh_api("repos/octo/demo/pulls/7")
            assert time.monotonic() - started < 0.5
            assert hole_err.value.state == "network_error"
            assert hole_err.value.cause == "connect_timeout"

            # 7. slow_bandwidth(50) -> succeeds with bounded latency.
            injector.take_calls()
            injector.slow_bandwidth(delay_ms=50)
            slow_resp = await gh.gh_api("repos/octo/demo/pulls/7")
            assert slow_resp.status == 200
            assert injector.max_wait_ms("gh") >= 40.0
            assert injector.total_wait_ms("gh") >= 40.0

        asyncio.run(run())


def test_flaky_countdown_is_atomic_under_concurrent_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    _install_scenario_gh(tmp_path, monkeypatch, pull_origin)

    with fault_injection(monkeypatch) as injector:
        injector.flaky(2, cause="connection_reset")

        async def attempt() -> str:
            try:
                resp = await gh.gh_api("repos/octo/demo/pulls/7")
                return f"ok:{resp.status}"
            except gh.GhError as exc:
                return f"err:{exc.cause}"

        async def run() -> list[str]:
            return list(await asyncio.gather(*(attempt() for _ in range(5))))

        results = asyncio.run(run())
        injected = [
            call
            for call in injector.calls
            if call.tool == "gh" and call.outcome == "injected:connection_reset"
        ]
        assert len(injected) == 2
        assert results.count("ok:200") == 5
        assert injector.mode == "online"


def test_dual_clock_sleep_wake_advances_wall_while_freezing_monotonic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    clock = DualClock(start_wall=start, start_monotonic=500.0)
    with fault_injection(monkeypatch, clock=clock) as injector:
        assert injector.clock is clock
        assert clock.now() == start
        assert clock.wall_time() == start.timestamp()
        assert clock.monotonic() == 500.0

        injector.sleep_wake(3600.0)
        assert clock.now() == start + timedelta(seconds=3600)
        assert clock.wall_time() == start.timestamp() + 3600.0
        assert clock.monotonic() == 500.0

        injector.advance(45.5)
        assert clock.now() == start + timedelta(seconds=3645.5)
        assert clock.monotonic() == 545.5


def test_socket_guard_blocks_non_loopback_and_allows_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with fault_injection(monkeypatch, socket_guard=True) as injector:
        with (
            socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client,
            pytest.raises(OSError, match="fault_injection"),
        ):
            client.connect(("192.0.2.1", 443))
        assert "192.0.2.1" in injector.refused_sockets

        with pytest.raises(OSError, match="fault_injection"):
            socket.getaddrinfo("example.com", 443)
        assert "example.com" in injector.refused_sockets

        # Loopback sockets still work for local test servers.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
                client.connect(("127.0.0.1", port))

    # After context exit, assert_zero_spawns behavior and unpatched probe env are restored.
    assert os.environ.get(network_cause.PROBE_ENV) == "0"


def test_assert_zero_spawns_raises_with_clear_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pull_origin: Origin
) -> None:
    with fault_injection(monkeypatch) as injector:
        injector.offline()
        with pytest.raises(GitCommandError):
            asyncio.run(
                run_git(
                    ls_remote_head_args(pull_origin.url),
                    cwd=tmp_path,
                    policy=ACQUISITION_POLICY,
                )
            )
        with pytest.raises(AssertionError, match=r"expected zero git/gh spawns"):
            injector.assert_zero_spawns()
        assert len(injector.take_calls("git")) == 1
        injector.assert_zero_spawns()


def test_warm_cloud_mirror_serves_cached_routes_offline_with_zero_spawns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    answers = scenario(pull_origin)

    with (
        fault_injection(monkeypatch, socket_guard=True) as injector,
        browsing(tmp_path, monkeypatch, pull_origin, answers) as session,
    ):
        # Warm the pull list catalog and cached pull-request record while online.
        list_warm = session.post(
            "/api/plugin/github/pulls-refresh", {"state": "open", "target": 20}
        )
        assert list_warm.status_code in (200, 202), list_warm.text
        session.settle()

        pull_warm = session.post("/api/plugin/github/pull-refresh", {"number": 7, "retry": True})
        assert pull_warm.status_code in (200, 202), pull_warm.text
        session.settle()

        warm_calls = injector.take_calls()
        assert any(call.tool == "git" for call in warm_calls)
        assert any(call.tool == "gh" for call in warm_calls)

        # Cut off the network mid-session with non-loopback socket guard active.
        injector.offline("dns_failed", control_reachable=False)

        file_resp = session.get("/api/file", path=GitPath.from_display("README.md").to_wire())
        assert file_resp.status_code == 200, file_resp.text
        assert "# Demo" in file_resp.text

        pull_resp = session.get("/api/plugin/github/pull", number="7")
        assert pull_resp.status_code == 200, pull_resp.text
        assert pull_resp.json()["record"]["pull"]["number"] == 7

        pulls_resp = session.get("/api/plugin/github/pulls", state="open")
        assert pulls_resp.status_code == 200, pulls_resp.text
        assert any(row["number"] == 7 for row in pulls_resp.json()["rows"])

        session.settle()
        injector.assert_zero_spawns()
        assert injector.calls == []
        assert injector.refused_sockets == ()
