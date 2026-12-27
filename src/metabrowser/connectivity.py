"""App-scoped upstream reachability coordinator, sleep-wake drift detector, and offline gate.

Every subsystem that talks to a remote host (Git origins, repository providers, CLI
acquisition, and background refreshers) shares one :class:`ConnectivityCoordinator` owned
by the application lifespan (:func:`lifespan_connectivity`) and bound through a
:class:`~contextvars.ContextVar` (:func:`current_connectivity`, :func:`bind_connectivity`).
Core remains consumer-agnostic: hosts are plain normalized hostnames, never provider names.

Concurrency and lock ordering:
- ``ConnectivityCoordinator._lock`` is a Tier 5 leaf :class:`threading.Lock` protecting
  only in-memory host snapshots, counters, and subscriber registration. It is NEVER held
  across ``await``, I/O, or subscriber callbacks.
- Single-flight probe coalescing uses an event-loop-only dictionary
  (``_in_flight_probes``) untouched under ``_lock``.

Timers and sleep/wake recovery:
- Retry deadlines (``next_probe_at``) are wall-clock epoch seconds, clamped against
  backward NTP jumps so a clock step back cannot extend a hold.
- Whenever wall time advances faster than monotonic time by more than
  :data:`WAKE_DRIFT_S` (as after macOS sleep, where ``mach_absolute_time`` pauses),
  transient failure holds clear immediately, ``recovery_epoch`` increments, and
  lightweight wake subscribers are notified.

Explicit offline mode (``--offline`` / ``METABROWSER_OFFLINE``):
- ``manual_offline=True`` guarantees zero outbound network even on ``retry=True`` until
  explicitly cleared via :meth:`ConnectivityCoordinator.set_manual_offline` or
  ``POST /api/source/connectivity``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import random
import threading
import time
from collections.abc import AsyncGenerator, Callable, Generator, Iterable, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Final, Literal
from urllib.parse import urlsplit

from metabrowser import event_log, network_cause
from metabrowser.network_cause import (
    PROBE_INTERVAL_S,
    PROBE_TIMEOUT_S,
    TRANSPORT_CAUSES,
    NetworkCause,
    ProbeResult,
    rank_causes,
)

log = logging.getLogger(__name__)

# Environment switch enabling explicit manual offline mode across CLI and server lifespans.
OFFLINE_ENV: Final = "METABROWSER_OFFLINE"
_TRUTHY: Final[frozenset[str]] = frozenset({"1", "true", "yes", "on"})

# Wall-clock minus monotonic drift above this threshold indicates host sleep/wake.
WAKE_DRIFT_S: Final[float] = 30.0
# Half-open single-canary backoff bounds while a host is auto-detected offline.
PROBE_BACKOFF_INITIAL_S: Final[float] = 5.0
PROBE_BACKOFF_CAP_S: Final[float] = 30.0
# A host that succeeded within this window needs no pre-connect reachability probe.
RECENT_OK_TTL_S: Final[float] = PROBE_INTERVAL_S
# Pre-connect TCP/DNS probe ceiling, bounding blackholed hosts to <= 3 s instead of 300 s.
PRECONNECT_PROBE_TIMEOUT_S: Final[float] = PROBE_TIMEOUT_S
# ±15% jitter factor applied to exponential retry backoffs to avoid multi-window stampedes.
BACKOFF_JITTER_FRACTION: Final[float] = 0.15

# Causes that represent remote server degradation rather than complete transport loss.
_DEGRADED_CAUSES: Final[frozenset[NetworkCause]] = frozenset({"server_error", "rate_limited"})
# Non-transport application answers (401/403/404/not_signed_in) never mark the network offline.
_NON_NETWORK_CAUSES: Final[frozenset[NetworkCause]] = frozenset(
    {"auth_refused", "forbidden", "not_found", "not_signed_in"}
)

type ConnectivityState = Literal["online", "degraded", "offline", "manual_offline"]
type ConnectivityHint = Literal["online", "offline"]
type ConnectivityEventKind = Literal["state_changed", "recovered", "wake", "hint", "manual_offline"]


def is_offline_env(environ: Mapping[str, str] | None = None) -> bool:
    """Whether ``METABROWSER_OFFLINE`` enables manual offline mode."""

    env = os.environ if environ is None else environ
    return env.get(OFFLINE_ENV, "").strip().lower() in _TRUTHY


def normalize_host(host: str) -> str:
    """Normalize a hostname for dictionary keys (lowercase, no brackets or trailing dot)."""

    cleaned = host.strip().lower().rstrip(".")
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    return cleaned


def host_port_from_url(url: str) -> tuple[str, int] | None:
    """Extract ``(normalized_host, port)`` from an ``http://`` or ``https://`` URL, else ``None``."""

    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.hostname:
        return None
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError:
        return None
    return normalize_host(parts.hostname), port


def jittered_backoff(
    base_s: float,
    failures: int,
    *,
    cap_s: float,
    jitter: float = BACKOFF_JITTER_FRACTION,
    rng: Callable[[], float] | None = None,
) -> float:
    """Compute bounded exponential backoff with ±*jitter* spread (deterministic with *rng*)."""

    if base_s <= 0 or cap_s <= 0:
        return 0.0
    exponent = min(max(failures - 1, 0), 30)
    raw = min(base_s * (2**exponent), cap_s)
    if jitter <= 0:
        return raw
    sample = random.random() if rng is None else rng()
    factor = 1.0 + (2.0 * sample - 1.0) * jitter
    return max(0.0, raw * factor)


def _utc_from_epoch(epoch_s: float) -> datetime:
    return datetime.fromtimestamp(epoch_s, tz=UTC)


def _iso_utc(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class ConnectivityEvent:
    """Lightweight state-transition notification delivered to wake subscribers."""

    kind: ConnectivityEventKind
    host: str | None
    state: ConnectivityState
    recovery_epoch: int
    cause: NetworkCause | None = None


@dataclass(frozen=True, slots=True)
class HostConnectivity:
    """Immutable snapshot of one remote host's observed reachability state."""

    host: str
    state: ConnectivityState
    cause: NetworkCause | None = None
    last_probe: ProbeResult | None = None
    last_ok_at: datetime | None = None
    failing_since: datetime | None = None
    consecutive_failures: int = 0
    next_probe_at: float | None = None
    recovery_epoch: int = 0
    recovered_at: datetime | None = None
    constrained: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize into a clean JSON-compatible dictionary."""

        return {
            "host": self.host,
            "state": self.state,
            "cause": self.cause,
            "last_probe": self.last_probe.as_attrs() if self.last_probe is not None else None,
            "last_ok_at": _iso_utc(self.last_ok_at),
            "failing_since": _iso_utc(self.failing_since),
            "consecutive_failures": self.consecutive_failures,
            "next_probe_at": round(self.next_probe_at, 3)
            if self.next_probe_at is not None
            else None,
            "recovery_epoch": self.recovery_epoch,
            "recovered_at": _iso_utc(self.recovered_at),
            "constrained": self.constrained,
        }


type ConnectivityListener = Callable[[ConnectivityEvent], object]


class ConnectivityCoordinator:
    """Per-application upstream reachability coordinator.

    Tracks per-host reachability state under a Tier 5 leaf lock, detects host sleep/wake
    via paired wall and monotonic clocks, coalesces probes per event loop, and exposes
    pull-based ``recovery_epoch`` plus lightweight transition subscriptions.
    """

    def __init__(
        self,
        *,
        manual_offline: bool | None = None,
        wall_time: Callable[[], float] | None = None,
        monotonic: Callable[[], float] | None = None,
        wake_drift_s: float = WAKE_DRIFT_S,
        probe_backoff_initial_s: float = PROBE_BACKOFF_INITIAL_S,
        probe_backoff_cap_s: float = PROBE_BACKOFF_CAP_S,
        recent_ok_ttl_s: float = RECENT_OK_TTL_S,
        jitter_rng: Callable[[], float] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._wall_time: Callable[[], float] = wall_time or time.time
        self._monotonic: Callable[[], float] = monotonic or time.monotonic
        self._wake_drift_s = wake_drift_s
        self._probe_backoff_initial_s = probe_backoff_initial_s
        self._probe_backoff_cap_s = probe_backoff_cap_s
        self._recent_ok_ttl_s = recent_ok_ttl_s
        self._jitter_rng = jitter_rng

        self._last_wall: float = self._wall_time()
        self._last_mono: float = self._monotonic()
        self._manual_offline: bool = (
            is_offline_env() if manual_offline is None else bool(manual_offline)
        )
        self._constrained: bool = False
        self._hint: ConnectivityHint | None = None
        self._hint_reason: str | None = None
        self._offline_hint_next_probe_at: float | None = None
        self._recovery_epoch: int = 0
        self._recovered_at: datetime | None = None
        self._hosts: dict[str, HostConnectivity] = {}
        self._host_probe_targets: dict[str, tuple[int, bool]] = {}
        self._listeners: list[ConnectivityListener] = []

        # Event-loop-only state: never accessed under ``self._lock``.
        self._in_flight_probes: dict[tuple[int, str, int], asyncio.Task[ProbeResult | None]] = {}
        self._canary_tasks: set[asyncio.Task[ProbeResult | None]] = set()

    # ── Clocks and wake-drift detection ────────────────────────────────────

    def now_epoch(self) -> float:
        """Current wall-clock epoch seconds from this coordinator's clock."""

        return self._wall_time()

    def now_utc(self) -> datetime:
        """Current UTC datetime from this coordinator's wall clock."""

        return _utc_from_epoch(self._wall_time())

    def _advance_clocks_locked(self) -> tuple[float, ConnectivityEvent | None]:
        """Advance paired clocks under ``_lock``, clamping backward jumps and handling wake."""

        wall = self._wall_time()
        mono = self._monotonic()
        delta_wall = wall - self._last_wall
        delta_mono = mono - self._last_mono
        self._last_wall = wall
        self._last_mono = mono

        # Clamp future wall-clock deadlines on backward NTP jumps so holds never stretch.
        if delta_wall < 0:
            ceiling = wall + self._probe_backoff_cap_s
            if (
                self._offline_hint_next_probe_at is not None
                and self._offline_hint_next_probe_at > ceiling
            ):
                self._offline_hint_next_probe_at = ceiling
            for name, entry in list(self._hosts.items()):
                if entry.next_probe_at is not None and entry.next_probe_at > ceiling:
                    self._hosts[name] = replace(entry, next_probe_at=ceiling)
            return wall, None

        drift = delta_wall - delta_mono
        if delta_wall > 0 and drift > self._wake_drift_s:
            return wall, self._on_wake_locked(wall)
        return wall, None

    def _on_wake_locked(self, wall: float) -> ConnectivityEvent | None:
        if self._manual_offline:
            return None
        now_dt = _utc_from_epoch(wall)
        self._recovery_epoch += 1
        self._recovered_at = now_dt
        if self._hint == "offline":
            self._hint = None
            self._offline_hint_next_probe_at = None
        for name, entry in list(self._hosts.items()):
            if entry.state in {"offline", "degraded"} or entry.next_probe_at is not None:
                self._hosts[name] = HostConnectivity(
                    host=name,
                    state="online",
                    cause=None,
                    last_probe=None,
                    last_ok_at=entry.last_ok_at,
                    failing_since=None,
                    consecutive_failures=0,
                    next_probe_at=None,
                    recovery_epoch=self._recovery_epoch,
                    recovered_at=now_dt,
                    constrained=self._constrained,
                )
        return ConnectivityEvent(
            kind="wake",
            host=None,
            state=self._overall_state_locked(),
            recovery_epoch=self._recovery_epoch,
        )

    def _notify(self, event: ConnectivityEvent | None) -> None:
        if event is None:
            return
        event_log.mark(
            "connectivity",
            "connectivity.transition",
            event=event.kind,
            state=event.state,
            recovery_epoch=event.recovery_epoch,
            **({"host": event.host} if event.host is not None else {}),
            **({"cause": event.cause} if event.cause is not None else {}),
        )
        with self._lock:
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback(event)
            except Exception:
                log.debug("connectivity subscriber failed", exc_info=True)

    def check_wake(self) -> bool:
        """Check paired clocks for sleep-wake drift; clear holds and notify if detected."""

        with self._lock:
            _wall, event = self._advance_clocks_locked()
        if event is not None:
            network_cause.forget_probes()
            self._notify(event)
            return True
        return False

    # ── Read-only state queries ────────────────────────────────────────────

    @property
    def manual_offline(self) -> bool:
        with self._lock:
            return self._manual_offline

    @property
    def constrained(self) -> bool:
        with self._lock:
            return self._constrained

    @property
    def recovery_epoch(self) -> int:
        with self._lock:
            _wall, wake = self._advance_clocks_locked()
            epoch = self._recovery_epoch
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return epoch

    @property
    def recovered_at(self) -> datetime | None:
        with self._lock:
            return self._recovered_at

    def _overall_state_locked(self) -> ConnectivityState:
        if self._manual_offline:
            return "manual_offline"
        if any(entry.state == "offline" for entry in self._hosts.values()):
            return "offline"
        if self._hint == "offline":
            return "offline"
        if any(entry.state == "degraded" for entry in self._hosts.values()):
            return "degraded"
        return "online"

    def overall_state(self) -> ConnectivityState:
        """Aggregate state across manual offline, hints, and all tracked hosts."""

        with self._lock:
            _wall, wake = self._advance_clocks_locked()
            state = self._overall_state_locked()
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return state

    def _default_host_locked(self, norm: str) -> HostConnectivity:
        if self._manual_offline:
            state: ConnectivityState = "manual_offline"
            next_probe: float | None = None
        elif self._hint == "offline":
            state = "offline"
            next_probe = self._offline_hint_next_probe_at
        else:
            state = "online"
            next_probe = None
        return HostConnectivity(
            host=norm,
            state=state,
            cause=None,
            last_probe=None,
            last_ok_at=None,
            failing_since=None,
            consecutive_failures=0,
            next_probe_at=next_probe,
            recovery_epoch=self._recovery_epoch,
            recovered_at=self._recovered_at,
            constrained=self._constrained,
        )

    def _host_view_locked(self, norm: str) -> HostConnectivity:
        entry = self._hosts.get(norm)
        if entry is None:
            return self._default_host_locked(norm)
        if self._manual_offline and entry.state != "manual_offline":
            return replace(entry, state="manual_offline", constrained=self._constrained)
        if entry.constrained != self._constrained:
            return replace(entry, constrained=self._constrained)
        return entry

    def host_state(self, host: str) -> HostConnectivity:
        """Return the current immutable :class:`HostConnectivity` snapshot for *host*."""

        norm = normalize_host(host)
        with self._lock:
            _wall, wake = self._advance_clocks_locked()
            view = self._host_view_locked(norm)
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return view

    # ── Subscriptions ──────────────────────────────────────────────────────

    def subscribe(self, callback: ConnectivityListener) -> Callable[[], None]:
        """Register a lightweight transition listener; returns an idempotent unsubscribe handle."""

        with self._lock:
            self._listeners.append(callback)

        def unsubscribe() -> None:
            with self._lock, contextlib.suppress(ValueError):
                self._listeners.remove(callback)

        return unsubscribe

    # ── State mutations (record_success / record_failure / hints) ──────────

    def record_success(self, host: str, *, probe: ProbeResult | None = None) -> HostConnectivity:
        """Record a successful transport contact with *host*, immediately healing it."""

        norm = normalize_host(host)
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            now_dt = _utc_from_epoch(wall)
            prev = self._hosts.get(norm)
            was_failing = (
                prev is not None
                and (prev.state in {"offline", "degraded"} or prev.consecutive_failures > 0)
            ) or self._hint == "offline"
            if self._manual_offline:
                updated = HostConnectivity(
                    host=norm,
                    state="manual_offline",
                    cause=None,
                    last_probe=probe if probe is not None and probe.reachable else None,
                    last_ok_at=now_dt,
                    failing_since=None,
                    consecutive_failures=0,
                    next_probe_at=None,
                    recovery_epoch=self._recovery_epoch,
                    recovered_at=self._recovered_at,
                    constrained=self._constrained,
                )
                self._hosts[norm] = updated
                event: ConnectivityEvent | None = None
            else:
                if self._hint == "offline":
                    self._hint = None
                    self._offline_hint_next_probe_at = None
                if was_failing:
                    self._recovery_epoch += 1
                    self._recovered_at = now_dt
                recovered_at = now_dt if was_failing else (prev.recovered_at if prev else None)
                updated = HostConnectivity(
                    host=norm,
                    state="online",
                    cause=None,
                    last_probe=probe if probe is not None and probe.reachable else None,
                    last_ok_at=now_dt,
                    failing_since=None,
                    consecutive_failures=0,
                    next_probe_at=None,
                    recovery_epoch=self._recovery_epoch,
                    recovered_at=recovered_at,
                    constrained=self._constrained,
                )
                self._hosts[norm] = updated
                event = (
                    ConnectivityEvent(
                        kind="recovered",
                        host=norm,
                        state="online",
                        recovery_epoch=self._recovery_epoch,
                    )
                    if was_failing
                    else None
                )
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        self._notify(event)
        return updated

    def record_failure(
        self,
        host: str,
        cause: NetworkCause | None,
        *,
        probe: ProbeResult | None = None,
    ) -> HostConnectivity:
        """Record a failed call or probe for *host* and transition state deterministically.

        Works identically when *probe* is ``None`` (for example under
        ``METABROWSER_NETWORK_PROBE=0``): :data:`TRANSPORT_CAUSES` transition to
        ``"offline"`` and ``"server_error"`` / ``"rate_limited"`` transition to
        ``"degraded"``.
        """

        norm = normalize_host(host)
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            if self._manual_offline:
                view = self._host_view_locked(norm)
                event: ConnectivityEvent | None = None
            else:
                now_dt = _utc_from_epoch(wall)
                prev = self._hosts.get(norm)
                effective_cause = _resolve_effective_cause(cause, probe)

                if effective_cause in _NON_NETWORK_CAUSES and (probe is None or probe.reachable):
                    view = self._host_view_locked(norm)
                    event = None
                else:
                    if probe is not None and not probe.reachable:
                        target_state: ConnectivityState = "offline"
                    elif effective_cause in TRANSPORT_CAUSES:
                        target_state = "offline"
                    elif effective_cause in _DEGRADED_CAUSES or effective_cause is None:
                        target_state = "degraded"
                    else:
                        target_state = "degraded"

                    failures = (prev.consecutive_failures if prev is not None else 0) + 1
                    failing_since = (
                        prev.failing_since
                        if prev is not None and prev.failing_since is not None
                        else now_dt
                    )
                    next_probe_at: float | None = None
                    if target_state == "offline":
                        backoff = jittered_backoff(
                            self._probe_backoff_initial_s,
                            failures,
                            cap_s=self._probe_backoff_cap_s,
                            rng=self._jitter_rng,
                        )
                        next_probe_at = wall + backoff

                    prev_state = prev.state if prev is not None else "online"
                    updated = HostConnectivity(
                        host=norm,
                        state=target_state,
                        cause=effective_cause,
                        last_probe=probe
                        if probe is not None
                        else (prev.last_probe if prev else None),
                        last_ok_at=prev.last_ok_at if prev is not None else None,
                        failing_since=failing_since,
                        consecutive_failures=failures,
                        next_probe_at=next_probe_at,
                        recovery_epoch=self._recovery_epoch,
                        recovered_at=prev.recovered_at if prev is not None else None,
                        constrained=self._constrained,
                    )
                    self._hosts[norm] = updated
                    view = updated
                    event = (
                        ConnectivityEvent(
                            kind="state_changed",
                            host=norm,
                            state=target_state,
                            recovery_epoch=self._recovery_epoch,
                            cause=effective_cause,
                        )
                        if target_state != prev_state
                        else None
                    )
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        self._notify(event)
        return view

    # ── Circuit breaker & pre-connect reachability gate ────────────────────

    def should_defer(self, host: str, *, retry: bool = False) -> HostConnectivity | None:
        """Return a :class:`HostConnectivity` snapshot if outbound work to *host* should defer.

        - Under ``manual_offline``: ALWAYS defers (even when ``retry=True``), guaranteeing
          zero outbound network until ``set_manual_offline(False)``.
        - When ``retry=True`` and not ``manual_offline``: bypasses auto-detected holds.
        - While auto-detected ``offline`` with ``retry=False``: defers while wall time is
          before ``next_probe_at``; once wall time reaches ``next_probe_at``, claims one
          half-open canary slot by pushing ``next_probe_at`` forward and returns ``None``.
        """

        norm = normalize_host(host)
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            deferred: HostConnectivity | None = None
            if self._manual_offline:
                deferred = self._host_view_locked(norm)
            elif retry:
                deferred = None
            else:
                entry = self._hosts.get(norm)
                if entry is None:
                    if self._hint == "offline":
                        next_at = self._offline_hint_next_probe_at
                        if next_at is not None and wall < next_at:
                            deferred = self._default_host_locked(norm)
                        else:
                            # Single half-open canary under an offline hint.
                            self._offline_hint_next_probe_at = wall + self._probe_backoff_initial_s
                            deferred = None
                elif entry.state == "offline":
                    if entry.next_probe_at is not None and wall < entry.next_probe_at:
                        deferred = self._host_view_locked(norm)
                    else:
                        # Single half-open canary: advance next_probe_at under the leaf lock
                        # so concurrent callers defer instead of stampeding.
                        backoff = jittered_backoff(
                            self._probe_backoff_initial_s,
                            max(entry.consecutive_failures, 1),
                            cap_s=self._probe_backoff_cap_s,
                            rng=self._jitter_rng,
                        )
                        self._hosts[norm] = replace(entry, next_probe_at=wall + backoff)
                        deferred = None
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return deferred

    def needs_reachability_check(self, host: str) -> bool:
        """Whether *host* has not succeeded within :data:`RECENT_OK_TTL_S`."""

        norm = normalize_host(host)
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            entry = self._hosts.get(norm)
            needs = True
            if (
                entry is not None
                and entry.state == "online"
                and entry.last_ok_at is not None
                and (wall - entry.last_ok_at.timestamp()) <= self._recent_ok_ttl_s
            ):
                needs = False
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return needs

    def _remember_probe_target(self, host: str, port: int, honor_all_proxy: bool) -> None:
        norm = normalize_host(host)
        with self._lock:
            self._host_probe_targets[norm] = (port, honor_all_proxy)

    async def probe_host(
        self,
        host: str,
        port: int = 443,
        *,
        timeout_s: float = PRECONNECT_PROBE_TIMEOUT_S,
        honor_all_proxy: bool = False,
        bypass_cache: bool = False,
    ) -> ProbeResult | None:
        """Run a single-flight coalesced TCP/DNS probe of *host*:*port* and update state."""

        norm = normalize_host(host)
        self._remember_probe_target(norm, port, honor_all_proxy)
        if self.manual_offline:
            return None
        loop_id = id(asyncio.get_running_loop())
        key = (loop_id, norm, port)
        task = self._in_flight_probes.get(key)
        if task is None or task.done():

            async def _run_once() -> ProbeResult | None:
                result = await network_cause.probe_host(
                    norm,
                    port,
                    timeout_s=timeout_s,
                    honor_all_proxy=honor_all_proxy,
                    bypass_cache=bypass_cache,
                )
                if result is not None:
                    if result.reachable:
                        self.record_success(norm, probe=result)
                    else:
                        self.record_failure(norm, result.cause, probe=result)
                return result

            task = asyncio.create_task(_run_once(), name=f"metab-probe:{norm}:{port}")
            self._in_flight_probes[key] = task

            def _forget(done: asyncio.Task[ProbeResult | None]) -> None:
                if self._in_flight_probes.get(key) is done:
                    del self._in_flight_probes[key]

            task.add_done_callback(_forget)
        return await asyncio.shield(task)

    async def ensure_reachable(
        self,
        host: str,
        port: int = 443,
        *,
        retry: bool = False,
        honor_all_proxy: bool = False,
        timeout_s: float = PRECONNECT_PROBE_TIMEOUT_S,
    ) -> HostConnectivity:
        """Pre-connect reachability gate used before blocking Git/HTTP calls.

        Fast-defers when the circuit breaker is open or ``manual_offline`` is set; skips
        probing when *host* succeeded recently; otherwise runs one bounded probe (<= 3 s)
        to turn 300 s blackhole hangs into fast typed failures.
        """

        self._remember_probe_target(host, port, honor_all_proxy)
        deferred = self.should_defer(host, retry=retry)
        if deferred is not None:
            return deferred
        if not retry and not self.needs_reachability_check(host):
            return self.host_state(host)
        await self.probe_host(
            host,
            port,
            timeout_s=timeout_s,
            honor_all_proxy=honor_all_proxy,
            bypass_cache=retry,
        )
        return self.host_state(host)

    # ── External hints and manual offline toggle ───────────────────────────

    def set_manual_offline(self, enabled: bool, *, reason: str | None = None) -> dict[str, Any]:
        """Explicitly turn manual offline mode on or off and return the updated snapshot."""

        return self.apply_hint(manual_offline=enabled, reason=reason)

    def apply_hint(
        self,
        *,
        hint: ConnectivityHint | None = None,
        constrained: bool | None = None,
        manual_offline: bool | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Apply an external reachability hint (browser, native app, or ``POST /api/source/connectivity``)."""

        events: list[ConnectivityEvent] = []
        forget_probe_cache = False
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            if wake is not None:
                events.append(wake)
                forget_probe_cache = True
            now_dt = _utc_from_epoch(wall)

            if reason is not None:
                self._hint_reason = reason
            if constrained is not None:
                self._constrained = constrained
                for name, entry in list(self._hosts.items()):
                    if entry.constrained != constrained:
                        self._hosts[name] = replace(entry, constrained=constrained)

            if manual_offline is not None:
                was_manual = self._manual_offline
                self._manual_offline = manual_offline
                if manual_offline and not was_manual:
                    events.append(
                        ConnectivityEvent(
                            kind="manual_offline",
                            host=None,
                            state="manual_offline",
                            recovery_epoch=self._recovery_epoch,
                        )
                    )
                elif not manual_offline and was_manual:
                    self._recovery_epoch += 1
                    self._recovered_at = now_dt
                    if self._hint == "offline":
                        self._hint = None
                        self._offline_hint_next_probe_at = None
                    for name, entry in list(self._hosts.items()):
                        self._hosts[name] = HostConnectivity(
                            host=name,
                            state="online",
                            cause=None,
                            last_probe=None,
                            last_ok_at=entry.last_ok_at,
                            failing_since=None,
                            consecutive_failures=0,
                            next_probe_at=None,
                            recovery_epoch=self._recovery_epoch,
                            recovered_at=now_dt,
                            constrained=self._constrained,
                        )
                    forget_probe_cache = True
                    events.append(
                        ConnectivityEvent(
                            kind="manual_offline",
                            host=None,
                            state=self._overall_state_locked(),
                            recovery_epoch=self._recovery_epoch,
                        )
                    )

            if hint == "online":
                self._hint = "online"
                self._offline_hint_next_probe_at = None
                if not self._manual_offline:
                    self._recovery_epoch += 1
                    self._recovered_at = now_dt
                    for name, entry in list(self._hosts.items()):
                        self._hosts[name] = HostConnectivity(
                            host=name,
                            state="online",
                            cause=None,
                            last_probe=None,
                            last_ok_at=entry.last_ok_at,
                            failing_since=None,
                            consecutive_failures=0,
                            next_probe_at=None,
                            recovery_epoch=self._recovery_epoch,
                            recovered_at=now_dt,
                            constrained=self._constrained,
                        )
                    forget_probe_cache = True
                    events.append(
                        ConnectivityEvent(
                            kind="recovered",
                            host=None,
                            state=self._overall_state_locked(),
                            recovery_epoch=self._recovery_epoch,
                        )
                    )
            elif hint == "offline":
                self._hint = "offline"
                next_at = wall + self._probe_backoff_initial_s
                self._offline_hint_next_probe_at = next_at
                if not self._manual_offline:
                    for name, entry in list(self._hosts.items()):
                        if entry.state != "offline":
                            self._hosts[name] = replace(
                                entry,
                                state="offline",
                                failing_since=entry.failing_since or now_dt,
                                consecutive_failures=max(entry.consecutive_failures, 1),
                                next_probe_at=next_at,
                                constrained=self._constrained,
                            )
                    events.append(
                        ConnectivityEvent(
                            kind="hint",
                            host=None,
                            state=self._overall_state_locked(),
                            recovery_epoch=self._recovery_epoch,
                        )
                    )

            snap = self._snapshot_locked(None)
        if forget_probe_cache:
            network_cause.forget_probes()
        for event in events:
            self._notify(event)
        return snap

    def failing_hosts(self) -> tuple[str, ...]:
        """Return currently tracked hosts whose state is ``offline`` or ``degraded``."""

        with self._lock:
            return tuple(
                sorted(
                    name
                    for name, entry in self._hosts.items()
                    if entry.state in {"offline", "degraded"}
                )
            )

    def schedule_canary_probes(
        self,
        hosts: Iterable[str],
        *,
        port: int | None = None,
        honor_all_proxy: bool | None = None,
    ) -> int:
        """Schedule one coalesced background canary probe per host in *hosts*.

        When *port* or *honor_all_proxy* is omitted, reuses each host's last observed
        ``(port, honor_all_proxy)`` from :meth:`ensure_reachable` / :meth:`probe_host`
        (defaulting to ``(443, False)``).
        """

        if self.manual_offline:
            return 0
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return 0
        with self._lock:
            remembered = dict(self._host_probe_targets)
        scheduled = 0
        for host in dict.fromkeys(normalize_host(h) for h in hosts if h.strip()):
            saved_port, saved_proxy = remembered.get(host, (443, False))
            target_port = saved_port if port is None else port
            target_proxy = saved_proxy if honor_all_proxy is None else honor_all_proxy
            if (
                network_cause.probe_target_for(host, target_port, honor_all_proxy=target_proxy)
                is None
            ):
                continue
            task = asyncio.create_task(
                self.probe_host(host, target_port, honor_all_proxy=target_proxy, bypass_cache=True),
                name=f"metab-canary-probe:{host}:{target_port}",
            )
            self._canary_tasks.add(task)
            task.add_done_callback(self._canary_tasks.discard)
            scheduled += 1
        return scheduled

    # ── Serialization & lifecycle ──────────────────────────────────────────

    def _snapshot_locked(self, host: str | None) -> dict[str, Any]:
        if host is not None:
            norm = normalize_host(host)
            view = self._host_view_locked(norm)
            return {
                "state": view.state,
                "manual_offline": self._manual_offline,
                "constrained": self._constrained,
                "recovery_epoch": self._recovery_epoch,
                "recovered_at": _iso_utc(self._recovered_at),
                "hosts": {norm: view.to_dict()},
            }
        hosts_dict = {name: self._host_view_locked(name).to_dict() for name in sorted(self._hosts)}
        return {
            "state": self._overall_state_locked(),
            "manual_offline": self._manual_offline,
            "constrained": self._constrained,
            "recovery_epoch": self._recovery_epoch,
            "recovered_at": _iso_utc(self._recovered_at),
            "hosts": hosts_dict,
        }

    def snapshot(self, host: str | None = None) -> dict[str, Any]:
        """Return a JSON-serializable connectivity snapshot (overall or for *host*)."""

        with self._lock:
            _wall, wake = self._advance_clocks_locked()
            snap = self._snapshot_locked(host)
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return snap

    async def aclose(self) -> None:
        """Cancel any pending background canary and shielded in-flight probes on this loop."""

        loop_id = id(asyncio.get_running_loop())
        canary_tasks = list(self._canary_tasks)
        self._canary_tasks.clear()
        probe_keys = [key for key in list(self._in_flight_probes) if key[0] == loop_id]
        probe_tasks: list[asyncio.Task[ProbeResult | None]] = []
        for key in probe_keys:
            task = self._in_flight_probes.pop(key, None)
            if task is not None:
                probe_tasks.append(task)
        tasks = [*canary_tasks, *probe_tasks]
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def _resolve_effective_cause(
    cause: NetworkCause | None, probe: ProbeResult | None
) -> NetworkCause | None:
    candidates: list[NetworkCause] = []
    if cause is not None:
        candidates.append(cause)
    if probe is not None and not probe.reachable and probe.cause is not None:
        candidates.append(probe.cause)
    return rank_causes(candidates)


# ── App-scoped ownership & ContextVar binding ──────────────────────────────

_CURRENT_CONNECTIVITY: ContextVar[ConnectivityCoordinator | None] = ContextVar(
    "metabrowser_connectivity", default=None
)
_EXPLICIT_REFRESH_RETRY: ContextVar[bool] = ContextVar(
    "metabrowser_explicit_refresh_retry", default=False
)


def explicit_refresh_retry() -> bool:
    """Whether the current refresh task is an explicit reader retry."""

    return _EXPLICIT_REFRESH_RETRY.get()


@contextlib.contextmanager
def with_explicit_refresh_retry(retry: bool) -> Generator[None]:
    """Bind explicit reader-retry intent for pre-connect gates inside ``mirror.refresh()``."""

    token = _EXPLICIT_REFRESH_RETRY.set(retry)
    try:
        yield
    finally:
        _EXPLICIT_REFRESH_RETRY.reset(token)


def current_connectivity() -> ConnectivityCoordinator | None:
    """Return the :class:`ConnectivityCoordinator` bound to the current task or thread."""

    return _CURRENT_CONNECTIVITY.get()


def is_manual_offline() -> bool:
    """Whether explicit manual offline mode is active via bound coordinator or environment."""

    coord = _CURRENT_CONNECTIVITY.get()
    if coord is not None:
        return coord.manual_offline
    return is_offline_env()


@contextlib.contextmanager
def bind_connectivity(
    coordinator: ConnectivityCoordinator | None,
) -> Generator[ConnectivityCoordinator | None]:
    """Bind *coordinator* to the current context for the duration of the block."""

    token = _CURRENT_CONNECTIVITY.set(coordinator)
    try:
        yield coordinator
    finally:
        _CURRENT_CONNECTIVITY.reset(token)


def connectivity_coordinator(app: Any) -> ConnectivityCoordinator | None:
    """Return the app-scoped :class:`ConnectivityCoordinator` on *app.state*, if open."""

    coord = getattr(app.state, "connectivity", None)
    return coord if isinstance(coord, ConnectivityCoordinator) else None


@asynccontextmanager
async def lifespan_connectivity(
    app: Any, *, coordinator: ConnectivityCoordinator | None = None
) -> AsyncGenerator[ConnectivityCoordinator]:
    """Own one fresh app-scoped :class:`ConnectivityCoordinator` for *app*'s lifespan.

    Must be entered BEFORE :func:`~metabrowser.mirror_refresh.lifespan_refresh` and
    :func:`~metabrowser.checkout_store.lifespan_checkout_store` so background tasks inherit
    the bound coordinator through :data:`_CURRENT_CONNECTIVITY`.
    """

    coord = (
        coordinator
        if coordinator is not None
        else ConnectivityCoordinator(manual_offline=is_manual_offline())
    )
    app.state.connectivity = coord
    with bind_connectivity(coord):
        try:
            yield coord
        finally:
            await coord.aclose()
            app.state.connectivity = None


__all__ = [
    "BACKOFF_JITTER_FRACTION",
    "OFFLINE_ENV",
    "PRECONNECT_PROBE_TIMEOUT_S",
    "PROBE_BACKOFF_CAP_S",
    "PROBE_BACKOFF_INITIAL_S",
    "RECENT_OK_TTL_S",
    "WAKE_DRIFT_S",
    "ConnectivityCoordinator",
    "ConnectivityEvent",
    "ConnectivityEventKind",
    "ConnectivityHint",
    "ConnectivityListener",
    "ConnectivityState",
    "HostConnectivity",
    "bind_connectivity",
    "connectivity_coordinator",
    "current_connectivity",
    "explicit_refresh_retry",
    "host_port_from_url",
    "is_manual_offline",
    "is_offline_env",
    "jittered_backoff",
    "lifespan_connectivity",
    "normalize_host",
    "with_explicit_refresh_retry",
]
