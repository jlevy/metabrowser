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
from collections import deque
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
# Consecutive unconfirmed transport failures required before declaring a host "offline"
# when no failed reachability probe directly confirms unreachability. A single transient
# timeout or TLS handshake hiccup enters "degraded" first so one blip never flashes red.
OFFLINE_CONFIRMATION_FAILURES: Final[int] = 2
# Maximum recent connectivity transitions retained in memory (chronological, oldest first)
# for ``GET /api/health`` diagnostics. Bounds memory to a few kilobytes while preserving
# enough history to explain recent blips and recoveries.
RECENT_TRANSITIONS_LIMIT: Final[int] = 10
# Character cap for sanitized transition detail strings (always passed through
# :func:`~metabrowser.event_log.redact_secrets` before retention).
TRANSITION_DETAIL_MAX_CHARS: Final[int] = 160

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


def summarize_probe(probe: ProbeResult | None) -> dict[str, Any] | None:
    """Build a concise JSON-serializable reachability probe summary for ``/api/health`` and logs."""

    if probe is None:
        return None
    latency_ms = probe.connect_ms
    if latency_ms is None and probe.attempts:
        latency_ms = min(a.ms for a in probe.attempts)
    if latency_ms is None:
        latency_ms = probe.dns_ms
    return {
        "target": probe.target,
        "verdict": probe.verdict,
        "reachable": probe.reachable,
        "latency_ms": round(latency_ms, 1) if latency_ms is not None else None,
        "probed_at": probe.at_wall,
    }


def _sanitize_detail(detail: str | None) -> str | None:
    """Return a single-line, secret-redacted, length-bounded transition detail, or ``None``."""

    if detail is None:
        return None
    cleaned = " ".join(event_log.redact_secrets(detail).split())
    if not cleaned:
        return None
    if len(cleaned) > TRANSITION_DETAIL_MAX_CHARS:
        return cleaned[: TRANSITION_DETAIL_MAX_CHARS - 1].rstrip() + "…"
    return cleaned


def is_connectivity_recorded(exc: BaseException) -> bool:
    """Whether *exc* or any exception in its ``__cause__``/``__context__`` chain already
    recorded its failure on :class:`ConnectivityCoordinator`."""

    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    while stack:
        current = stack.pop()
        ident = id(current)
        if ident in seen:
            continue
        seen.add(ident)
        if bool(getattr(current, "connectivity_recorded", False)):
            return True
        cause = current.__cause__
        if cause is not None:
            stack.append(cause)
        context = current.__context__
        if context is not None and not current.__suppress_context__:
            stack.append(context)
    return False


@dataclass(frozen=True, slots=True)
class ConnectivityTransition:
    """One state transition retained in the coordinator's bounded diagnostic ring buffer."""

    at: str
    host: str | None
    from_state: ConnectivityState
    to_state: ConnectivityState
    cause: NetworkCause | None = None
    duration_s: float | None = None
    probe: dict[str, Any] | None = None
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize into a clean JSON-compatible dictionary."""

        return {
            "at": self.at,
            "host": self.host,
            "from_state": self.from_state,
            "to_state": self.to_state,
            "cause": self.cause,
            "duration_s": self.duration_s,
            "probe": dict(self.probe) if self.probe is not None else None,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class ConnectivityEvent:
    """Lightweight state-transition notification delivered to wake subscribers."""

    kind: ConnectivityEventKind
    host: str | None
    state: ConnectivityState
    recovery_epoch: int
    cause: NetworkCause | None = None
    probe: dict[str, Any] | None = None
    detail: str | None = None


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
        self._host_transport_failures: dict[str, int] = {}
        self._host_probe_targets: dict[str, tuple[int, bool]] = {}
        self._recent_transitions: deque[ConnectivityTransition] = deque(
            maxlen=RECENT_TRANSITIONS_LIMIT
        )
        self._listeners: list[ConnectivityListener] = []
        self._closed: bool = False
        self._owner_loop: asyncio.AbstractEventLoop | None = None
        self._canary_timers: dict[
            tuple[int, str], tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle, float]
        ] = {}

        # Event-loop-only state: never accessed under ``self._lock``.
        self._in_flight_probes: dict[tuple[int, str, int], asyncio.Task[ProbeResult | None]] = {}
        self._canary_tasks: set[asyncio.Task[ProbeResult | None]] = set()

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        """Bind or clear the owning server event loop for worker-thread auto-canary timers."""

        with self._lock:
            self._owner_loop = loop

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

    def _record_transition_locked(
        self,
        *,
        wall: float,
        host: str | None,
        from_state: ConnectivityState,
        to_state: ConnectivityState,
        cause: NetworkCause | None = None,
        duration_s: float | None = None,
        probe: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        if from_state == to_state:
            return
        at = _iso_utc(_utc_from_epoch(wall)) or ""
        self._recent_transitions.append(
            ConnectivityTransition(
                at=at,
                host=host,
                from_state=from_state,
                to_state=to_state,
                cause=cause,
                duration_s=duration_s,
                probe=probe,
                detail=detail,
            )
        )

    def _pop_canary_timers_locked(
        self, host: str | None = None
    ) -> list[tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]]:
        popped: list[tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]] = []
        for key in list(self._canary_timers):
            if host is None or key[1] == host:
                loop, handle, _deadline = self._canary_timers.pop(key)
                popped.append((loop, handle))
        return popped

    @staticmethod
    def _cancel_timer_handles(
        handles: Iterable[tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]],
    ) -> None:
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        for loop, handle in handles:
            if loop.is_closed():
                continue
            if running is loop:
                handle.cancel()
            else:
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(handle.cancel)

    def cancel_canary_timers(self, host: str | None = None) -> int:
        """Cancel pending auto-scheduled canary probe timers (for *host* or all hosts)."""

        norm = normalize_host(host) if host is not None else None
        with self._lock:
            popped = self._pop_canary_timers_locked(norm)
        self._cancel_timer_handles(popped)
        return len(popped)

    def _resolve_loop_for_timer(self) -> asyncio.AbstractEventLoop | None:
        try:
            loop = asyncio.get_running_loop()
            if not loop.is_closed():
                return loop
        except RuntimeError:
            pass
        with self._lock:
            owner = self._owner_loop
        if owner is not None and not owner.is_closed():
            return owner
        return None

    def _schedule_auto_canary(self, norm: str, *, deadline_wall: float, delay_s: float) -> bool:
        """Schedule at most one bounded recovery canary timer for *norm* at *deadline_wall*."""

        if self.manual_offline:
            return False
        loop = self._resolve_loop_for_timer()
        if loop is None:
            return False
        key = (id(loop), norm)
        with self._lock:
            if self._closed or self._manual_offline:
                return False
            saved_port, saved_proxy = self._host_probe_targets.get(norm, (443, False))
            existing = self._canary_timers.get(key)
            if existing is not None and not existing[1].cancelled():
                return False
        if network_cause.probe_target_for(norm, saved_port, honor_all_proxy=saved_proxy) is None:
            return False
        bounded_delay = max(0.0, delay_s)

        def _arm_on_loop() -> None:
            if loop.is_closed():
                return
            wake_to_notify: ConnectivityEvent | None = None
            cancelled_on_wake: list[tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]] = []
            with self._lock:
                wall, wake = self._advance_clocks_locked()
                if wake is not None:
                    wake_to_notify = wake
                    cancelled_on_wake = self._pop_canary_timers_locked()
                elif not (self._closed or self._manual_offline):
                    entry = self._hosts.get(norm)
                    if (
                        entry is not None
                        and entry.state in {"offline", "degraded"}
                        and entry.next_probe_at is not None
                    ):
                        existing_now = self._canary_timers.get(key)
                        if existing_now is None or existing_now[1].cancelled():
                            # Reconcile against the latest entry.next_probe_at under _lock so
                            # worker-thread interleavings never arm a stale deadline.
                            effective_deadline = entry.next_probe_at
                            if abs(effective_deadline - deadline_wall) > 1e-6:
                                effective_delay = max(0.0, effective_deadline - wall)
                            else:
                                effective_delay = bounded_delay

                            def _fire() -> None:
                                reschedule: tuple[float, float] | None = None
                                should_probe = False
                                fire_wake: ConnectivityEvent | None = None
                                fire_cancelled: list[
                                    tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]
                                ] = []
                                with self._lock:
                                    current = self._canary_timers.get(key)
                                    if current is None or current[1] is not handle:
                                        return
                                    del self._canary_timers[key]
                                    fire_wall, wake_ev = self._advance_clocks_locked()
                                    if wake_ev is not None:
                                        fire_wake = wake_ev
                                        fire_cancelled = self._pop_canary_timers_locked()
                                    elif not (self._closed or self._manual_offline):
                                        cur_entry = self._hosts.get(norm)
                                        if (
                                            cur_entry is not None
                                            and cur_entry.state in {"offline", "degraded"}
                                            and cur_entry.next_probe_at is not None
                                        ):
                                            now_ref = max(fire_wall, effective_deadline)
                                            if cur_entry.next_probe_at > now_ref + 1e-6:
                                                reschedule = (
                                                    cur_entry.next_probe_at,
                                                    max(0.0, cur_entry.next_probe_at - now_ref),
                                                )
                                            else:
                                                should_probe = True
                                if fire_cancelled:
                                    self._cancel_timer_handles(fire_cancelled)
                                if fire_wake is not None:
                                    network_cause.forget_probes()
                                    self._notify(fire_wake)
                                    return
                                if reschedule is not None:
                                    self._schedule_auto_canary(
                                        norm,
                                        deadline_wall=reschedule[0],
                                        delay_s=reschedule[1],
                                    )
                                elif should_probe:
                                    self.schedule_canary_probes((norm,))

                            handle = loop.call_later(effective_delay, _fire)
                            self._canary_timers[key] = (loop, handle, effective_deadline)
            if cancelled_on_wake:
                self._cancel_timer_handles(cancelled_on_wake)
            if wake_to_notify is not None:
                network_cause.forget_probes()
                self._notify(wake_to_notify)

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            _arm_on_loop()
        else:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(_arm_on_loop)
        return True

    def _on_wake_locked(self, wall: float) -> ConnectivityEvent | None:
        if self._manual_offline:
            return None
        now_dt = _utc_from_epoch(wall)
        self._recovery_epoch += 1
        self._recovered_at = now_dt
        was_hint_offline = self._hint == "offline"
        if was_hint_offline:
            self._hint = None
            self._offline_hint_next_probe_at = None
        recovered_any_host = False
        for name, entry in list(self._hosts.items()):
            self._host_transport_failures.pop(name, None)
            if entry.state in {"offline", "degraded"} or entry.next_probe_at is not None:
                prev_state = entry.state
                duration_s = (
                    round(max(0.0, wall - entry.failing_since.timestamp()), 1)
                    if entry.failing_since is not None
                    else None
                )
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
                if prev_state in {"offline", "degraded"}:
                    recovered_any_host = True
                    self._record_transition_locked(
                        wall=wall,
                        host=name,
                        from_state=prev_state,
                        to_state="online",
                        duration_s=duration_s,
                        detail="system wake",
                    )
        if was_hint_offline and not recovered_any_host:
            self._record_transition_locked(
                wall=wall,
                host=None,
                from_state="offline",
                to_state="online",
                detail="system wake",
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
        extra: dict[str, Any] = {}
        if event.host is not None:
            extra["host"] = event.host
        if event.cause is not None:
            extra["cause"] = event.cause
        if event.probe is not None:
            extra["probe_reachable"] = event.probe["reachable"]
            extra["probe_verdict"] = event.probe["verdict"]
            if event.probe.get("latency_ms") is not None:
                extra["probe_latency_ms"] = event.probe["latency_ms"]
        if event.detail is not None:
            extra["detail"] = event.detail
        event_log.mark(
            "connectivity",
            "connectivity.transition",
            event=event.kind,
            state=event.state,
            recovery_epoch=event.recovery_epoch,
            **extra,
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
            cancelled = self._pop_canary_timers_locked() if event is not None else []
        if cancelled:
            self._cancel_timer_handles(cancelled)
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
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
            epoch = self._recovery_epoch
        if cancelled:
            self._cancel_timer_handles(cancelled)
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
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
            state = self._overall_state_locked()
        if cancelled:
            self._cancel_timer_handles(cancelled)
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
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
            view = self._host_view_locked(norm)
        if cancelled:
            self._cancel_timer_handles(cancelled)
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

    def record_success(
        self,
        host: str,
        *,
        probe: ProbeResult | None = None,
        detail: str | None = None,
    ) -> HostConnectivity:
        """Record a successful transport contact with *host*, immediately healing it."""

        norm = normalize_host(host)
        probe_info = summarize_probe(probe)
        clean_detail = _sanitize_detail(detail)
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            now_dt = _utc_from_epoch(wall)
            prev = self._hosts.get(norm)
            self._host_transport_failures.pop(norm, None)
            cancelled = self._pop_canary_timers_locked(None if wake is not None else norm)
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
                prev_state: ConnectivityState = (
                    prev.state
                    if prev is not None
                    else ("offline" if self._hint == "offline" else "online")
                )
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
                if was_failing and prev_state in {"offline", "degraded"}:
                    duration_s = (
                        round(max(0.0, wall - prev.failing_since.timestamp()), 1)
                        if prev is not None and prev.failing_since is not None
                        else None
                    )
                    self._record_transition_locked(
                        wall=wall,
                        host=norm,
                        from_state=prev_state,
                        to_state="online",
                        duration_s=duration_s,
                        probe=probe_info,
                        detail=clean_detail,
                    )
                event = (
                    ConnectivityEvent(
                        kind="recovered",
                        host=norm,
                        state="online",
                        recovery_epoch=self._recovery_epoch,
                        probe=probe_info,
                        detail=clean_detail,
                    )
                    if was_failing
                    else None
                )
        if cancelled:
            self._cancel_timer_handles(cancelled)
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
        detail: str | None = None,
    ) -> HostConnectivity:
        """Record a failed call or probe for *host* and transition state deterministically.

        Transition rules:
        - A failed reachability probe (``probe is not None and not probe.reachable``)
          confirms unreachability and transitions directly to ``"offline"``.
        - A reachable probe (``probe is not None and probe.reachable``) proves the host
          answers TCP/DNS and transitions at most to ``"degraded"``, never ``"offline"``.
        - Without a probe (for example under ``METABROWSER_NETWORK_PROBE=0``), a single
          transient transport failure enters ``"degraded"`` first; reaching
          :data:`OFFLINE_CONFIRMATION_FAILURES` consecutive transport failures transitions
          to ``"offline"``.
        - ``"server_error"`` and ``"rate_limited"`` reset consecutive transport failures
          and transition to ``"degraded"``.
        - Entering ``"offline"`` or ``"degraded"`` sets a jittered ``next_probe_at`` and
          auto-schedules at most one bounded background canary probe timer for *host*.
        """

        norm = normalize_host(host)
        probe_info = summarize_probe(probe)
        clean_detail = _sanitize_detail(detail)
        schedule_canary: tuple[float, float] | None = None
        cancelled: list[tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]] = []
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            if wake is not None:
                cancelled = self._pop_canary_timers_locked()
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
                    failures = (prev.consecutive_failures if prev is not None else 0) + 1
                    is_transport = (probe is not None and not probe.reachable) or (
                        effective_cause in TRANSPORT_CAUSES
                    )
                    prev_transport = self._host_transport_failures.get(norm, 0)
                    transport_failures = (prev_transport + 1) if is_transport else 0
                    self._host_transport_failures[norm] = transport_failures

                    if probe is not None and not probe.reachable:
                        target_state: ConnectivityState = "offline"
                    elif probe is not None and probe.reachable:
                        # Fresh probe confirmed TCP/DNS reachability: never declare offline.
                        target_state = "degraded"
                    elif effective_cause in TRANSPORT_CAUSES:
                        target_state = (
                            "offline"
                            if transport_failures >= OFFLINE_CONFIRMATION_FAILURES
                            else "degraded"
                        )
                    elif effective_cause in _DEGRADED_CAUSES or effective_cause is None:
                        target_state = "degraded"
                    else:
                        target_state = "degraded"

                    failing_since = (
                        prev.failing_since
                        if prev is not None and prev.failing_since is not None
                        else now_dt
                    )
                    # Only arm TCP/DNS recovery canaries for transport-layer failures or
                    # offline hosts. HTTP-layer degraded causes (rate_limited, server_error)
                    # already succeeded over TCP/TLS, so a TCP canary would falsely heal them.
                    next_probe_at: float | None = None
                    if target_state == "offline" or effective_cause in TRANSPORT_CAUSES:
                        backoff = jittered_backoff(
                            self._probe_backoff_initial_s,
                            failures,
                            cap_s=self._probe_backoff_cap_s,
                            rng=self._jitter_rng,
                        )
                        next_probe_at = wall + backoff
                        schedule_canary = (next_probe_at, backoff)
                    else:
                        cancelled.extend(self._pop_canary_timers_locked(norm))

                    if probe is not None:
                        next_last_probe: ProbeResult | None = probe
                    elif effective_cause in _DEGRADED_CAUSES:
                        next_last_probe = None
                    else:
                        next_last_probe = prev.last_probe if prev is not None else None

                    prev_state: ConnectivityState = prev.state if prev is not None else "online"
                    updated = HostConnectivity(
                        host=norm,
                        state=target_state,
                        cause=effective_cause,
                        last_probe=next_last_probe,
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
                    if target_state != prev_state:
                        self._record_transition_locked(
                            wall=wall,
                            host=norm,
                            from_state=prev_state,
                            to_state=target_state,
                            cause=effective_cause,
                            probe=probe_info,
                            detail=clean_detail,
                        )
                    event = (
                        ConnectivityEvent(
                            kind="state_changed",
                            host=norm,
                            state=target_state,
                            recovery_epoch=self._recovery_epoch,
                            cause=effective_cause,
                            probe=probe_info,
                            detail=clean_detail,
                        )
                        if target_state != prev_state
                        else None
                    )
        if cancelled:
            self._cancel_timer_handles(cancelled)
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        self._notify(event)
        if schedule_canary is not None:
            self._schedule_auto_canary(
                norm, deadline_wall=schedule_canary[0], delay_s=schedule_canary[1]
            )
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
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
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
        if cancelled:
            self._cancel_timer_handles(cancelled)
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return deferred

    def needs_reachability_check(self, host: str) -> bool:
        """Whether *host* has not succeeded within :data:`RECENT_OK_TTL_S`."""

        norm = normalize_host(host)
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
            entry = self._hosts.get(norm)
            needs = True
            if (
                entry is not None
                and entry.state == "online"
                and entry.last_ok_at is not None
                and (wall - entry.last_ok_at.timestamp()) <= self._recent_ok_ttl_s
            ):
                needs = False
        if cancelled:
            self._cancel_timer_handles(cancelled)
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
        cancelled: list[tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]] = []
        clean_reason = _sanitize_detail(reason)
        with self._lock:
            wall, wake = self._advance_clocks_locked()
            if wake is not None:
                events.append(wake)
                forget_probe_cache = True
                cancelled.extend(self._pop_canary_timers_locked())
            now_dt = _utc_from_epoch(wall)

            if reason is not None:
                self._hint_reason = clean_reason
            if constrained is not None:
                self._constrained = constrained
                for name, entry in list(self._hosts.items()):
                    if entry.constrained != constrained:
                        self._hosts[name] = replace(entry, constrained=constrained)

            if manual_offline is not None:
                was_manual = self._manual_offline
                prev_overall = self._overall_state_locked()
                self._manual_offline = manual_offline
                if manual_offline and not was_manual:
                    cancelled.extend(self._pop_canary_timers_locked())
                    self._record_transition_locked(
                        wall=wall,
                        host=None,
                        from_state=prev_overall,
                        to_state="manual_offline",
                        detail=clean_reason,
                    )
                    events.append(
                        ConnectivityEvent(
                            kind="manual_offline",
                            host=None,
                            state="manual_offline",
                            recovery_epoch=self._recovery_epoch,
                            detail=clean_reason,
                        )
                    )
                elif not manual_offline and was_manual:
                    self._recovery_epoch += 1
                    self._recovered_at = now_dt
                    self._host_transport_failures.clear()
                    cancelled.extend(self._pop_canary_timers_locked())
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
                    new_overall = self._overall_state_locked()
                    self._record_transition_locked(
                        wall=wall,
                        host=None,
                        from_state="manual_offline",
                        to_state=new_overall,
                        detail=clean_reason,
                    )
                    events.append(
                        ConnectivityEvent(
                            kind="manual_offline",
                            host=None,
                            state=new_overall,
                            recovery_epoch=self._recovery_epoch,
                            detail=clean_reason,
                        )
                    )

            if hint == "online":
                prev_overall = self._overall_state_locked()
                self._hint = "online"
                self._offline_hint_next_probe_at = None
                if not self._manual_offline:
                    self._recovery_epoch += 1
                    self._recovered_at = now_dt
                    self._host_transport_failures.clear()
                    cancelled.extend(self._pop_canary_timers_locked())
                    recovered_any_host = False
                    for name, entry in list(self._hosts.items()):
                        prev_state = entry.state
                        duration_s = (
                            round(max(0.0, wall - entry.failing_since.timestamp()), 1)
                            if entry.failing_since is not None
                            else None
                        )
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
                        if prev_state in {"offline", "degraded"}:
                            recovered_any_host = True
                            self._record_transition_locked(
                                wall=wall,
                                host=name,
                                from_state=prev_state,
                                to_state="online",
                                duration_s=duration_s,
                                detail=clean_reason,
                            )
                    if not recovered_any_host and prev_overall in {"offline", "degraded"}:
                        self._record_transition_locked(
                            wall=wall,
                            host=None,
                            from_state=prev_overall,
                            to_state="online",
                            detail=clean_reason,
                        )
                    forget_probe_cache = True
                    events.append(
                        ConnectivityEvent(
                            kind="recovered",
                            host=None,
                            state=self._overall_state_locked(),
                            recovery_epoch=self._recovery_epoch,
                            detail=clean_reason,
                        )
                    )
            elif hint == "offline":
                prev_overall = self._overall_state_locked()
                self._hint = "offline"
                next_at = wall + self._probe_backoff_initial_s
                self._offline_hint_next_probe_at = next_at
                if not self._manual_offline:
                    for name, entry in list(self._hosts.items()):
                        if entry.state != "offline":
                            prev_state = entry.state
                            self._hosts[name] = replace(
                                entry,
                                state="offline",
                                failing_since=entry.failing_since or now_dt,
                                consecutive_failures=max(entry.consecutive_failures, 1),
                                next_probe_at=next_at,
                                constrained=self._constrained,
                            )
                            self._record_transition_locked(
                                wall=wall,
                                host=name,
                                from_state=prev_state,
                                to_state="offline",
                                detail=clean_reason,
                            )
                    if not self._hosts and prev_overall != "offline":
                        self._record_transition_locked(
                            wall=wall,
                            host=None,
                            from_state=prev_overall,
                            to_state="offline",
                            detail=clean_reason,
                        )
                    events.append(
                        ConnectivityEvent(
                            kind="hint",
                            host=None,
                            state=self._overall_state_locked(),
                            recovery_epoch=self._recovery_epoch,
                            detail=clean_reason,
                        )
                    )

            snap = self._snapshot_locked(None)
        if cancelled:
            self._cancel_timer_handles(cancelled)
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

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return 0
        normalized_hosts = list(dict.fromkeys(normalize_host(h) for h in hosts if h.strip()))
        cancelled: list[tuple[asyncio.AbstractEventLoop, asyncio.TimerHandle]] = []
        with self._lock:
            if self._closed or self._manual_offline:
                return 0
            remembered = dict(self._host_probe_targets)
            for host in normalized_hosts:
                cancelled.extend(self._pop_canary_timers_locked(host))
        if cancelled:
            self._cancel_timer_handles(cancelled)

        def _on_canary_done(done: asyncio.Task[ProbeResult | None]) -> None:
            self._canary_tasks.discard(done)
            if done.cancelled():
                return
            exc = done.exception()
            if exc is not None:
                log.debug("background canary probe failed: %s", exc, exc_info=exc)

        scheduled = 0
        for host in normalized_hosts:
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
            task.add_done_callback(_on_canary_done)
            scheduled += 1
        return scheduled

    def recent_transitions(self) -> list[dict[str, Any]]:
        """Return the bounded chronological ring buffer of recent connectivity transitions."""

        with self._lock:
            _wall, wake = self._advance_clocks_locked()
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
            items = [entry.to_dict() for entry in self._recent_transitions]
        if cancelled:
            self._cancel_timer_handles(cancelled)
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return items

    def health_snapshot(self) -> dict[str, Any]:
        """Return one lock-coherent connectivity snapshot for ``GET /api/health``.

        Includes concise per-host ``probe`` summaries and the bounded ``recent_transitions``
        ring buffer alongside the aggregate state fields.
        """

        with self._lock:
            _wall, wake = self._advance_clocks_locked()
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
            hosts_dict: dict[str, dict[str, Any]] = {}
            for name in sorted(self._hosts):
                view = self._host_view_locked(name)
                row = view.to_dict()
                row["probe"] = summarize_probe(view.last_probe)
                hosts_dict[name] = row
            snap: dict[str, Any] = {
                "state": self._overall_state_locked(),
                "manual_offline": self._manual_offline,
                "constrained": self._constrained,
                "recovery_epoch": self._recovery_epoch,
                "recovered_at": _iso_utc(self._recovered_at),
                "hosts": hosts_dict,
                "recent_transitions": [entry.to_dict() for entry in self._recent_transitions],
            }
        if cancelled:
            self._cancel_timer_handles(cancelled)
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return snap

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
            cancelled = self._pop_canary_timers_locked() if wake is not None else []
            snap = self._snapshot_locked(host)
        if cancelled:
            self._cancel_timer_handles(cancelled)
        if wake is not None:
            network_cause.forget_probes()
            self._notify(wake)
        return snap

    async def aclose(self) -> None:
        """Cancel pending auto-canary timers, background canary probes, and in-flight probes."""

        loop_id = id(asyncio.get_running_loop())
        with self._lock:
            self._closed = True
            self._owner_loop = None
            cancelled_timers = self._pop_canary_timers_locked()
        if cancelled_timers:
            self._cancel_timer_handles(cancelled_timers)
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
    coord.bind_loop(asyncio.get_running_loop())
    app.state.connectivity = coord
    with bind_connectivity(coord):
        try:
            yield coord
        finally:
            await coord.aclose()
            app.state.connectivity = None


__all__ = [
    "BACKOFF_JITTER_FRACTION",
    "OFFLINE_CONFIRMATION_FAILURES",
    "OFFLINE_ENV",
    "PRECONNECT_PROBE_TIMEOUT_S",
    "PROBE_BACKOFF_CAP_S",
    "PROBE_BACKOFF_INITIAL_S",
    "RECENT_OK_TTL_S",
    "RECENT_TRANSITIONS_LIMIT",
    "TRANSITION_DETAIL_MAX_CHARS",
    "WAKE_DRIFT_S",
    "ConnectivityCoordinator",
    "ConnectivityEvent",
    "ConnectivityEventKind",
    "ConnectivityHint",
    "ConnectivityListener",
    "ConnectivityState",
    "ConnectivityTransition",
    "HostConnectivity",
    "bind_connectivity",
    "connectivity_coordinator",
    "current_connectivity",
    "explicit_refresh_retry",
    "host_port_from_url",
    "is_connectivity_recorded",
    "is_manual_offline",
    "is_offline_env",
    "jittered_backoff",
    "lifespan_connectivity",
    "normalize_host",
    "summarize_probe",
    "with_explicit_refresh_retry",
]
