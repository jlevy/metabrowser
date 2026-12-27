"""In-process Python fault-injection and online/offline simulation harness (Layer 1).

Patches the three production outbound chokepoints—``git.process._run_git`` (filtered to
:data:`NETWORK_VERBS`), ``builtin_plugins.github.gh._run_in`` (passing local ``--version``
and ``stack --version`` straight through), and ``network_cause._probe``—plus an optional
non-loopback socket guard. Mutable state uses one leaf ``threading.Lock`` never held
across ``await`` or I/O.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import json
import socket
import threading
import time
from collections.abc import Generator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final, Literal

import pytest

from metabrowser import event_log, network_cause
from metabrowser.builtin_plugins.github import gh as gh_module
from metabrowser.git import process as git_process
from metabrowser.network_cause import (
    Attempt,
    AttemptResult,
    NetworkCause,
    ProbeResult,
    ProbeVerdict,
)

NETWORK_VERBS: Final[frozenset[str]] = frozenset(
    {"ls-remote", "fetch", "remote", "clone", "pull", "push"}
)
LOOPBACK: Final[frozenset[str | None]] = frozenset({None, "", "localhost", "127.0.0.1", "::1"})
_LOCAL_GH: Final[frozenset[tuple[str, ...]]] = frozenset({("--version",), ("stack", "--version")})
_SPAWN_TOOLS: Final[frozenset[FaultTool]] = frozenset({"git", "gh"})
_CLEARED_ENV: Final[tuple[str, ...]] = (
    network_cause.PROBE_ENV,
    network_cause.CONTROL_ENV,
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
    "NO_PROXY",
    "no_proxy",
)
_GH_IP: Final = "140.82.112.6"
_CTRL_IP: Final = "17.253.144.10"

type FaultTool = Literal["git", "gh", "probe"]
type FaultMode = Literal[
    "online", "offline", "github_down", "blackhole", "flaky", "rate_limited", "slow_bandwidth"
]
type FaultTarget = Literal["all", "git", "gh"]
type RateLimitResource = Literal["all", "core", "graphql"]

_HTTP_REASON: Final[Mapping[int, str]] = {
    403: "Forbidden",
    429: "Too Many Requests",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout",
}
_PROBE_VERDICT: Final[Mapping[NetworkCause, ProbeVerdict]] = {
    "dns_failed": "dns_failed",
    "connect_timeout": "connect_timeout",
    "connect_refused": "connect_refused",
    "network_unreachable": "network_unreachable",
    "connect_failed": "connect_failed",
    "stalled": "connect_timeout",
    "no_answer": "connect_timeout",
}
_ATTEMPT: Final[Mapping[ProbeVerdict, AttemptResult]] = {
    "reachable": "connected",
    "connect_timeout": "timeout",
    "connect_refused": "refused",
    "network_unreachable": "unreachable",
    "connect_failed": "failed",
}
_CAUSE_DETAIL: Final[Mapping[NetworkCause, str]] = {
    "dns_failed": "Could not resolve host: api.github.com",
    "connect_refused": f"dial tcp {_GH_IP}:443: connect: connection refused",
    "connect_timeout": f"dial tcp {_GH_IP}:443: i/o timeout",
    "network_unreachable": f"dial tcp {_GH_IP}:443: connect: network is unreachable",
    "connect_failed": f"dial tcp {_GH_IP}:443: failed to connect",
    "connection_reset": "Recv failure: Connection reset by peer",
    "tls_failed": "SSL certificate problem: certificate verify failed",
    "proxy_auth_required": "CONNECT tunnel failed, response 407",
    "proxy_failed": "proxyconnect tcp: dial tcp 10.0.0.1:3128: connect: connection refused",
    "stalled": "operation timed out",
    "no_answer": "timeout awaiting response headers",
    "server_error": "The requested URL returned error: {status}",
    "rate_limited": "The requested URL returned error: 429",
    "auth_refused": "HTTP 401: Bad credentials",
    "forbidden": "HTTP 403: Resource not accessible by integration",
    "not_found": "HTTP 404: Not Found",
    "not_signed_in": "To get started with GitHub CLI, please run:  gh auth login",
}


@dataclass(frozen=True, slots=True)
class FaultCall:
    """One observed network call across the three patched seams."""

    tool: FaultTool
    command: str
    args: tuple[str, ...]
    mode: FaultMode
    outcome: str
    elapsed_ms: float
    queued_ms: float = 0.0


# Deterministic clean monotonic epoch for ``DualClock`` when callers omit
# ``start_monotonic``: avoids seeding synthetic clocks with host ``time.monotonic()``,
# whose fractional bits cause IEEE-754 rounding errors such as ``(x + 30.0) - x < 30.0``.
_DEFAULT_MONOTONIC_START_S: Final[float] = 1000.0


class DualClock:
    """Paired wall and monotonic clocks reproducing macOS ``mach_absolute_time`` sleep freeze."""

    def __init__(
        self, *, start_wall: datetime | None = None, start_monotonic: float | None = None
    ) -> None:
        base = start_wall or datetime.now(UTC).replace(microsecond=0)
        self._lock = threading.Lock()
        self._wall: datetime = (base if base.tzinfo else base.replace(tzinfo=UTC)).astimezone(UTC)
        self._monotonic: float = (
            _DEFAULT_MONOTONIC_START_S if start_monotonic is None else float(start_monotonic)
        )

    def now(self) -> datetime:
        with self._lock:
            return self._wall

    def wall_time(self) -> float:
        with self._lock:
            return self._wall.timestamp()

    def monotonic(self) -> float:
        with self._lock:
            return self._monotonic

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("seconds must be non-negative")
        with self._lock:
            self._wall += timedelta(seconds=seconds)
            self._monotonic += seconds

    def sleep_wake(self, jump_s: float = 3600.0) -> None:
        if jump_s < 0:
            raise ValueError("jump_s must be non-negative")
        with self._lock:
            self._wall += timedelta(seconds=jump_s)


@dataclass(slots=True)
class _State:
    mode: FaultMode = "online"
    cause: NetworkCause = "dns_failed"
    control_reachable: bool = False
    status: int = 503
    git_also_down: bool = False
    delay_s: float = 0.0
    target: FaultTarget = "all"
    remaining_failures: int = 0
    rate_resource: RateLimitResource = "all"
    reset_in_s: float = 900.0


def _targets(target: FaultTarget, tool: Literal["git", "gh"]) -> bool:
    return target in {"all", tool}


def _queued_ms() -> float:
    attrs = event_log.current().attrs
    raw = attrs.get("parent_queued_ms", attrs.get("queued_ms"))
    return float(raw) if isinstance(raw, int | float) else 0.0


def _git_stderr(cause: NetworkCause, *, status: int = 503) -> str:
    detail = _CAUSE_DETAIL[cause].format(status=status)
    return f"fatal: unable to access 'https://github.com/octo/demo/': {detail}"


def _gh_stderr(cause: NetworkCause, *, status: int = 503) -> bytes:
    return f"{_CAUSE_DETAIL[cause].format(status=status)}\n".encode()


def _http_completed(
    status: int, message: str, *, headers: Mapping[str, str] | None = None
) -> gh_module._Completed:
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    head = [f"HTTP/2.0 {status} {_HTTP_REASON.get(status, 'Error')}\n".encode("ascii")]
    head.extend(f"{k}: {v}\r\n".encode("latin-1") for k, v in hdrs.items())
    body = json.dumps({"message": message}).encode("utf-8")
    return gh_module._Completed(
        1, b"".join([*head, b"\r\n", body]), f"gh: HTTP {status}\n".encode("ascii")
    )


def _probe_entry(
    host: str,
    port: int,
    via_proxy: bool,
    verdict: ProbeVerdict,
    *,
    timeout_s: float,
    ip: str,
    ms: float,
    at_wall: str,
    control: ProbeResult | None = None,
) -> ProbeResult:
    attempts = () if verdict == "dns_failed" else (Attempt(ip, _ATTEMPT[verdict], round(ms, 1)),)
    return ProbeResult(
        host=host,
        port=port,
        via_proxy=via_proxy,
        verdict=verdict,
        dns_ms=None if verdict == "dns_failed" else 4.0,
        attempts=attempts,
        timeout_s=timeout_s,
        control=control,
        at=time.monotonic(),
        at_wall=at_wall,
    )


class FaultInjector:
    """Thread-safe controller for scripted Git, ``gh``, and network-probe fault modes."""

    def __init__(self, *, clock: DualClock | None = None) -> None:
        self._lock = threading.Lock()
        self._clock: DualClock = clock or DualClock()
        self._state: _State = _State()
        self._flaky_probe_state: _State | None = None
        self._last_probe_monotonic: float | None = None
        self._elapsed_since_forget: float = 0.0
        self._calls: list[FaultCall] = []
        self._refused_sockets: list[str] = []

    @property
    def clock(self) -> DualClock:
        return self._clock

    @property
    def mode(self) -> FaultMode:
        with self._lock:
            return self._state.mode

    @property
    def calls(self) -> list[FaultCall]:
        with self._lock:
            return list(self._calls)

    @property
    def refused_sockets(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._refused_sockets)

    def _set(self, state: _State) -> None:
        with self._lock:
            self._state = state
            self._flaky_probe_state = None
            self._last_probe_monotonic = None
            self._elapsed_since_forget = 0.0
        network_cause.forget_probes()

    def online(self) -> None:
        self._set(_State())

    def offline(
        self, cause: NetworkCause = "dns_failed", *, control_reachable: bool = False
    ) -> None:
        self._set(_State(mode="offline", cause=cause, control_reachable=control_reachable))

    def github_down(self, status: int = 503, *, git_also_down: bool = False) -> None:
        if not 500 <= status <= 599:
            raise ValueError(f"github_down status must be 5xx, got {status}")
        self._set(
            _State(
                mode="github_down",
                cause="server_error",
                control_reachable=True,
                status=status,
                git_also_down=git_also_down,
            )
        )

    def blackhole(self, delay_s: float = 0.15, *, target: FaultTarget = "all") -> None:
        if delay_s < 0:
            raise ValueError("delay_s must be non-negative")
        self._set(_State(mode="blackhole", cause="connect_timeout", delay_s=delay_s, target=target))

    def flaky(
        self,
        fail_count: int = 1,
        *,
        cause: NetworkCause = "connection_reset",
        target: FaultTarget = "all",
    ) -> None:
        if fail_count < 0:
            raise ValueError("fail_count must be non-negative")
        if fail_count == 0:
            self.online()
            return
        self._set(_State(mode="flaky", cause=cause, target=target, remaining_failures=fail_count))

    def rate_limited(
        self,
        resource: RateLimitResource = "all",
        *,
        reset_in_s: float = 900.0,
        status: int = 429,
    ) -> None:
        if status not in {403, 429} or reset_in_s < 0:
            raise ValueError("rate_limited requires status in {403, 429} and reset_in_s >= 0")
        self._set(
            _State(
                mode="rate_limited",
                cause="rate_limited",
                rate_resource=resource,
                reset_in_s=reset_in_s,
                status=status,
            )
        )

    def slow_bandwidth(self, delay_ms: float = 120, *, target: FaultTarget = "all") -> None:
        if delay_ms < 0:
            raise ValueError("delay_ms must be non-negative")
        self._set(_State(mode="slow_bandwidth", delay_s=delay_ms / 1000.0, target=target))

    def sleep_wake(self, jump_s: float = 3600.0) -> None:
        self._clock.sleep_wake(jump_s)
        if jump_s > 0:
            with self._lock:
                self._flaky_probe_state = None
                self._last_probe_monotonic = None
                self._elapsed_since_forget = 0.0
            network_cause.forget_probes()

    def advance(self, seconds: float) -> None:
        self._clock.advance(seconds)
        now_mono = self._clock.monotonic()
        should_forget = False
        with self._lock:
            self._elapsed_since_forget += seconds
            # Use the exact accumulated elapsed time alongside monotonic subtraction so
            # arbitrary fractional ``start_monotonic`` bases cannot miss the threshold due
            # to IEEE-754 rounding (``(x + 30.0) - x < 30.0``), while still honoring
            # direct ``clock.advance(...)`` calls made outside ``injector.advance(...)``.
            elapsed = self._elapsed_since_forget
            if self._last_probe_monotonic is not None:
                elapsed = max(elapsed, now_mono - self._last_probe_monotonic)
            if elapsed >= network_cause.PROBE_INTERVAL_S:
                should_forget = True
            if should_forget:
                self._flaky_probe_state = None
                self._last_probe_monotonic = None
                self._elapsed_since_forget = 0.0
        if should_forget:
            network_cause.forget_probes()

    def take_calls(self, tool: FaultTool | None = None) -> list[FaultCall]:
        with self._lock:
            if tool is None:
                taken, self._calls = list(self._calls), []
                return taken
            taken = [c for c in self._calls if c.tool == tool]
            self._calls = [c for c in self._calls if c.tool != tool]
            return taken

    def _matching(self, tool: FaultTool | None, *, spawns_only: bool = False) -> list[FaultCall]:
        with self._lock:
            if tool is not None:
                return [c for c in self._calls if c.tool == tool]
            return [c for c in self._calls if not spawns_only or c.tool in _SPAWN_TOOLS]

    def spawn_count(self, tool: FaultTool | None = None) -> int:
        """Count observed spawns: ``git`` + ``gh`` when *tool* is ``None``, else *tool*."""
        return len(self._matching(tool, spawns_only=True))

    def total_wait_ms(self, tool: FaultTool | None = None) -> float:
        return round(sum(c.elapsed_ms for c in self._matching(tool)), 2)

    def max_wait_ms(self, tool: FaultTool | None = None) -> float:
        return max((c.elapsed_ms for c in self._matching(tool)), default=0.0)

    def assert_zero_spawns(self, tool: FaultTool | None = None) -> None:
        unexpected = self._matching(tool, spawns_only=True)
        if unexpected:
            label = "git/gh" if tool is None else tool
            summary = ", ".join(f"{c.tool}:{c.command}({c.outcome})" for c in unexpected)
            raise AssertionError(
                f"expected zero {label} spawns, observed {len(unexpected)}: [{summary}]"
            )

    def _record(
        self,
        tool: FaultTool,
        command: str,
        args: Sequence[str],
        mode: FaultMode,
        outcome: str,
        started: float,
        queued_ms: float,
    ) -> None:
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        with self._lock:
            self._calls.append(
                FaultCall(tool, command, tuple(args), mode, outcome, elapsed, queued_ms)
            )

    def _decide(self, tool: Literal["git", "gh"]) -> _State:
        recovered = False
        with self._lock:
            snap = replace(self._state)
            if (
                self._state.mode == "flaky"
                and _targets(self._state.target, tool)
                and self._state.remaining_failures > 0
            ):
                self._state.remaining_failures -= 1
                if self._state.remaining_failures == 0:
                    if tool == "gh" and snap.cause in network_cause.TRANSPORT_CAUSES:
                        self._flaky_probe_state = snap
                    self._state = _State()
                    self._last_probe_monotonic = None
                    self._elapsed_since_forget = 0.0
                    recovered = True
        if recovered:
            network_cause.forget_probes()
        return snap

    def _probe_result(
        self,
        state: _State,
        host: str,
        port: int,
        via_proxy: bool,
        timeout_s: float,
        control: tuple[str, int] | None,
    ) -> ProbeResult:
        verdict: ProbeVerdict = "reachable"
        ctrl_verdict: ProbeVerdict | None = None
        probe_t, ms = timeout_s, 12.0
        if state.mode == "offline":
            verdict = _PROBE_VERDICT.get(state.cause, "connect_failed")
            ctrl_verdict = "reachable" if state.control_reachable else verdict
        elif state.mode == "github_down":
            ctrl_verdict = "reachable"
        elif state.mode == "blackhole" and _targets(state.target, "gh"):
            verdict = ctrl_verdict = "connect_timeout"
            probe_t, ms = state.delay_s, round(state.delay_s * 1000.0, 1)
        elif (
            state.mode == "flaky" and _targets(state.target, "gh") and state.cause in _PROBE_VERDICT
        ):
            verdict, ctrl_verdict = _PROBE_VERDICT[state.cause], "reachable"
        elif state.mode == "slow_bandwidth" and _targets(state.target, "gh"):
            ms = max(12.0, state.delay_s * 1000.0)
        at_wall = self._clock.now().strftime("%Y-%m-%dT%H:%M:%SZ")
        resolved_control = (
            control
            if control is not None
            else network_cause.control_target(via_proxy=via_proxy, platform="darwin")
        )
        ctrl = (
            None
            if resolved_control is None or ctrl_verdict is None
            else _probe_entry(
                resolved_control[0],
                resolved_control[1],
                False,
                ctrl_verdict,
                timeout_s=probe_t,
                ip=_CTRL_IP,
                ms=8.0,
                at_wall=at_wall,
            )
        )
        return _probe_entry(
            host,
            port,
            via_proxy,
            verdict,
            timeout_s=probe_t,
            ip=_GH_IP,
            ms=ms,
            at_wall=at_wall,
            control=ctrl,
        )


def _install_socket_guard(patch: pytest.MonkeyPatch, injector: FaultInjector) -> None:
    real_gai, real_conn, real_conn_ex = (
        socket.getaddrinfo,
        socket.socket.connect,
        socket.socket.connect_ex,
    )

    def _norm(host: object) -> object:
        return host.decode("ascii", errors="replace") if isinstance(host, bytes) else host

    def _refused(host: object) -> OSError:
        with injector._lock:
            injector._refused_sockets.append(str(host))
        return OSError(errno.ENETUNREACH, f"network access is refused by fault_injection: {host}")

    def _leaves(sock: socket.socket, address: object) -> str | None:
        if sock.family not in (socket.AF_INET, socket.AF_INET6) or not isinstance(address, tuple):
            return None
        host = _norm(address[0]) if address else None
        return None if host in LOOPBACK else str(host)

    def _getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if _norm(host) not in LOOPBACK:
            raise _refused(host)
        return real_gai(host, *args, **kwargs)

    def _connect(sock: socket.socket, address: Any) -> None:
        if (blocked := _leaves(sock, address)) is not None:
            raise _refused(blocked)
        real_conn(sock, address)

    def _connect_ex(sock: socket.socket, address: Any) -> int:
        if (blocked := _leaves(sock, address)) is not None:
            raise _refused(blocked)
        return real_conn_ex(sock, address)

    patch.setattr(socket, "getaddrinfo", _getaddrinfo)
    patch.setattr(socket.socket, "connect", _connect)
    patch.setattr(socket.socket, "connect_ex", _connect_ex)


@contextlib.contextmanager
def fault_injection(
    monkeypatch: pytest.MonkeyPatch | None = None,
    *,
    socket_guard: bool = True,
    clock: DualClock | None = None,
) -> Generator[FaultInjector]:
    """Install the three-chokepoint fault injector and optional non-loopback socket guard.

    All attribute and environment patches are scoped strictly to this context manager via
    an internal :meth:`pytest.MonkeyPatch.context`, so they revert deterministically on
    exit. The optional *monkeypatch* parameter is accepted for call-site convenience and
    ignored; callers that do not otherwise need the fixture may call ``fault_injection()``
    with no positional argument.
    """

    _ = monkeypatch
    injector = FaultInjector(clock=clock)
    real_run_git, real_run_in = git_process._run_git, gh_module._run_in

    async def _patched_run_git(args: Sequence[str], **kwargs: Any) -> bytes:
        sub = git_process._subcommand(args)
        if sub not in NETWORK_VERBS:
            return await real_run_git(args, **kwargs)
        state = injector._decide("git")
        started, queued_ms, outcome = time.perf_counter(), _queued_ms(), "ok"
        try:
            if state.mode == "offline" or (state.mode == "flaky" and _targets(state.target, "git")):
                outcome = f"injected:{state.cause}"
                raise git_process.GitCommandError(
                    args, 128, _git_stderr(state.cause, status=state.status)
                )
            if state.mode == "github_down" and state.git_also_down:
                outcome = f"injected:http_{state.status}"
                raise git_process.GitCommandError(
                    args, 128, _git_stderr("server_error", status=state.status)
                )
            if state.mode == "blackhole" and _targets(state.target, "git"):
                await asyncio.sleep(state.delay_s)
                outcome = "injected:timeout"
                raise git_process.GitTimeoutError(
                    f"git {' '.join(args)} exceeded {state.delay_s:g}s and was terminated"
                )
            if state.mode == "slow_bandwidth" and _targets(state.target, "git"):
                await asyncio.sleep(state.delay_s)
            try:
                return await real_run_git(args, **kwargs)
            except BaseException:
                outcome = "error"
                raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            injector._record("git", sub, args, state.mode, outcome, started, queued_ms)

    async def _patched_run_in(
        exe: str, args: Sequence[str], *, timeout_s: float, max_bytes: int, cwd: Path | None
    ) -> gh_module._Completed:
        if tuple(args) in _LOCAL_GH:
            return await real_run_in(exe, args, timeout_s=timeout_s, max_bytes=max_bytes, cwd=cwd)
        state = injector._decide("gh")
        started, queued_ms, outcome = time.perf_counter(), _queued_ms(), "ok"
        is_api = bool(args) and args[0] == "api"
        is_gql = is_api and len(args) >= 2 and args[1] == "graphql"
        cmd = (
            " ".join(args[:2])
            if tuple(args[:2]) in {("api", "graphql"), ("auth", "status")}
            else (args[0] if args else "")
        )
        try:
            if state.mode == "offline" or (state.mode == "flaky" and _targets(state.target, "gh")):
                if state.cause == "server_error" and is_api:
                    outcome = f"injected:http_{state.status}"
                    return _http_completed(state.status, _HTTP_REASON.get(state.status, "Error"))
                outcome = f"injected:{state.cause}"
                return gh_module._Completed(1, b"", _gh_stderr(state.cause, status=state.status))
            if state.mode == "github_down":
                outcome = f"injected:http_{state.status}"
                if is_api:
                    return _http_completed(state.status, _HTTP_REASON.get(state.status, "Error"))
                return gh_module._Completed(1, b"", _gh_stderr("server_error", status=state.status))
            if state.mode == "blackhole" and _targets(state.target, "gh"):
                await asyncio.sleep(state.delay_s)
                outcome = "injected:timeout"
                event_log.current().end(
                    "timeout",
                    stdout_bytes=0,
                    stderr_tail="",
                    stalled="before any answer",
                    cause="no_answer",
                )
                raise gh_module.GhError(
                    f"gh did not answer within {timeout_s:g} s",
                    state="network_error",
                    cause="no_answer",
                )
            if state.mode == "rate_limited" and is_api:
                res: Literal["core", "graphql"] = "graphql" if is_gql else "core"
                if state.rate_resource in {"all", res}:
                    outcome = f"injected:rate_limited_{state.status}"
                    reset = str(int(injector.clock.wall_time() + state.reset_in_s))
                    return _http_completed(
                        state.status,
                        "API rate limit exceeded for user ID 1.",
                        headers={
                            "X-Ratelimit-Resource": res,
                            "X-Ratelimit-Limit": "5000",
                            "X-Ratelimit-Remaining": "0",
                            "X-Ratelimit-Reset": reset,
                        },
                    )
            if state.mode == "slow_bandwidth" and _targets(state.target, "gh"):
                await asyncio.sleep(state.delay_s)
            try:
                completed = await real_run_in(
                    exe, args, timeout_s=timeout_s, max_bytes=max_bytes, cwd=cwd
                )
            except BaseException:
                outcome = "error"
                raise
            if completed.returncode != 0:
                outcome = f"exit:{completed.returncode}"
            return completed
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            injector._record("gh", cmd, args, state.mode, outcome, started, queued_ms)

    async def _patched_probe(
        host: str, port: int, via_proxy: bool, timeout_s: float, control: tuple[str, int] | None
    ) -> ProbeResult:
        now_mono = injector._clock.monotonic()
        with injector._lock:
            if injector._flaky_probe_state is not None:
                state = injector._flaky_probe_state
                injector._flaky_probe_state = None
            else:
                state = replace(injector._state)
            injector._last_probe_monotonic = now_mono
            injector._elapsed_since_forget = 0.0
        started, queued_ms = time.perf_counter(), _queued_ms()
        with event_log.span(
            "probe", f"probe {host}:{port}", attrs={"timeout_s": timeout_s, "via_proxy": via_proxy}
        ) as span:
            result = injector._probe_result(state, host, port, via_proxy, timeout_s, control)
            network_cause.remember_probe(result)
            span.set(**result.as_attrs())
            if not result.reachable:
                span.end("failed", cause=result.verdict, message=result.headline())
        injector._record(
            "probe",
            f"{host}:{port}",
            (host, str(port)),
            state.mode,
            f"probe:{result.verdict}",
            started,
            queued_ms,
        )
        return result

    with pytest.MonkeyPatch.context() as patch:
        for name in _CLEARED_ENV:
            patch.delenv(name, raising=False)
        patch.setattr(git_process, "_run_git", _patched_run_git)
        patch.setattr(gh_module, "_run_in", _patched_run_in)
        patch.setattr(network_cause, "_probe", _patched_probe)
        if socket_guard:
            _install_socket_guard(patch, injector)
        network_cause.forget_probes()
        try:
            yield injector
        finally:
            network_cause.forget_probes()


__all__ = [
    "LOOPBACK",
    "NETWORK_VERBS",
    "DualClock",
    "FaultCall",
    "FaultInjector",
    "FaultMode",
    "FaultTarget",
    "FaultTool",
    "RateLimitResource",
    "fault_injection",
]
