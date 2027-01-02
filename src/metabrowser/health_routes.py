"""``GET /api/health``: strictly in-memory server health, subsystem status, and activity meter.

Answers from memory alone — zero subprocesses, zero disk scans, and zero network calls —
and validates via strong ETag so idle polls return ``304 Not Modified`` immediately.
The route is excluded from request-span logging and :class:`~metabrowser.event_log.ActivityMeter`
counting (:func:`~metabrowser.event_log.quiet_request`) so polling never creates
self-observation feedback loops.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal, cast

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from metabrowser import event_log, network_cause

if TYPE_CHECKING:
    from metabrowser.cache.providers import SubsystemHealth
from metabrowser.checkout_revisions import checkout_revisions
from metabrowser.checkout_store import CheckoutStore, checkout_store
from metabrowser.connectivity import (
    ConnectivityCoordinator,
    ConnectivityState,
    connectivity_coordinator,
    current_connectivity,
    host_port_from_url,
    is_manual_offline,
)
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match
from metabrowser.inventory_engine.contract import (
    DiagnosticsProjection,
    DiagnosticsQuery,
    InventoryContractError,
    ReadRequest,
)
from metabrowser.inventory_engine.runtime import InventoryRuntime
from metabrowser.mirror_refresh import MirrorSession, mirror_session
from metabrowser.network_cause import TRANSPORT_CAUSES, NetworkCause, rank_causes
from metabrowser.source import SubjectNotOpenError, as_git_revision_subject, get_source_session

type ServerMode = Literal["folder", "checkout", "mirror"]
type EventLogState = Literal["recording", "paused", "disabled", "failed"]

_OFFLINE_REFRESH_OUTCOMES: Final[frozenset[str]] = frozenset(
    {
        "network_unreachable",
        "network_error",
        "connection_interrupted",
        "timed_out",
        "tls_failed",
        "proxy_auth_required",
    }
)
_DEGRADED_REFRESH_OUTCOMES: Final[frozenset[str]] = frozenset(
    {
        "server_error",
        "rate_limited",
        "fetch_failed",
        "origin_unavailable",
        "not_found_or_private",
        "failed",
    }
)


def _iso_from_epoch(epoch_s: float | None) -> str | None:
    if epoch_s is None:
        return None
    return datetime.fromtimestamp(epoch_s, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _server_mode(app: Any) -> ServerMode:
    if mirror_session(app) is not None:
        return "mirror"
    if checkout_store(app) is not None or checkout_revisions() is not None:
        return "checkout"
    try:
        subject = get_source_session().subject
    except SubjectNotOpenError:
        return "folder"
    if as_git_revision_subject(subject) is not None:
        return "mirror"
    return "folder"


def _connectivity_block(coord: ConnectivityCoordinator | None) -> dict[str, Any]:
    if coord is None:
        manual = is_manual_offline()
        state: ConnectivityState = "manual_offline" if manual else "online"
        return {
            "state": state,
            "cause": None,
            "manual_offline": manual,
            "constrained": False,
            "recovery_epoch": 0,
            "hosts": {},
            "recent_transitions": [],
        }
    snap = coord.health_snapshot()
    raw_hosts = cast("dict[str, dict[str, Any]]", snap.get("hosts", {}))
    hosts: dict[str, dict[str, Any]] = {}
    failing_causes: list[NetworkCause] = []
    for host_name, info in raw_hosts.items():
        next_probe_raw = info.get("next_probe_at")
        next_probe_at = (
            _iso_from_epoch(float(next_probe_raw))
            if isinstance(next_probe_raw, (int, float)) and not isinstance(next_probe_raw, bool)
            else None
        )
        cause = info.get("cause")
        if (
            info.get("state") in ("offline", "degraded")
            and isinstance(cause, str)
            and cause in network_cause.CAUSES
        ):
            failing_causes.append(cause)
        hosts[host_name] = {
            "state": info["state"],
            "cause": cause,
            "consecutive_failures": info["consecutive_failures"],
            "last_ok_at": info["last_ok_at"],
            "failing_since": info["failing_since"],
            "next_probe_at": next_probe_at,
            "probe": info.get("probe"),
        }
    top_cause = rank_causes(failing_causes) if failing_causes else None
    recent_transitions = cast("list[dict[str, Any]]", snap.get("recent_transitions", []))
    return {
        "state": snap["state"],
        "cause": top_cause,
        "manual_offline": bool(snap["manual_offline"]),
        "constrained": bool(snap["constrained"]),
        "recovery_epoch": int(snap["recovery_epoch"]),
        "hosts": hosts,
        "recent_transitions": recent_transitions,
    }


def _transport_probe_level(
    tracked_hosts: Mapping[str, Mapping[str, Any]] | None,
    origin_url: str | None,
) -> Literal["degraded", "offline"]:
    """Consult tracked host state so a single unconfirmed transport timeout stays degraded."""

    if not tracked_hosts or not origin_url:
        return "offline"
    host_port = host_port_from_url(origin_url)
    if host_port is None:
        return "offline"
    entry = tracked_hosts.get(host_port[0])
    if entry is None:
        return "offline"
    if entry.get("state") in {"offline", "manual_offline"}:
        return "offline"
    return "degraded"


def _mirror_subsystem(
    mirror: MirrorSession,
    *,
    manual_offline: bool,
    recovered_at: str | None = None,
    tracked_hosts: Mapping[str, Mapping[str, Any]] | None = None,
) -> SubsystemHealth:
    sync = getattr(mirror, "_sync_connectivity", None)
    if callable(sync):
        sync()
    fields = mirror.store_fields()
    last_outcome = fields["last_outcome"]
    outcome = last_outcome["outcome"] if last_outcome is not None else None
    outcome_at = last_outcome.get("at") if isinstance(last_outcome, dict) else None
    last_ok_at = fields["last_fetch_at"]
    if (
        mirror.last_probe_outcome == "ok"
        and mirror.last_probe_at is not None
        and (last_ok_at is None or mirror.last_probe_at > last_ok_at)
    ):
        last_ok_at = mirror.last_probe_at

    effective_ok_at = (
        max(ts for ts in (last_ok_at, recovered_at) if ts is not None)
        if (last_ok_at is not None or recovered_at is not None)
        else None
    )
    consecutive = mirror.consecutive_failures
    probe_failed = (
        mirror.last_probe_outcome == "failed"
        and mirror.last_probe_at is not None
        and (effective_ok_at is None or mirror.last_probe_at > effective_ok_at)
    )
    if probe_failed and consecutive == 0:
        consecutive = 1
    outcome_superseded = (
        effective_ok_at is not None
        and isinstance(outcome_at, str)
        and outcome_at <= effective_ok_at
    )
    offline_outcome_active = outcome in _OFFLINE_REFRESH_OUTCOMES and not outcome_superseded
    degraded_outcome_active = outcome in _DEGRADED_REFRESH_OUTCOMES and not outcome_superseded

    level: Literal["online", "degraded", "offline"]
    summary: str
    if manual_offline:
        level = "offline"
        summary = "Offline mode is on. Mirror updates are paused."
    elif probe_failed:
        origin_url = (
            getattr(mirror.mirror, "canonical_origin", None) or mirror.mirror.display.origin
        )
        if (
            mirror.last_probe_cause in TRANSPORT_CAUSES
            and _transport_probe_level(
                tracked_hosts, origin_url if isinstance(origin_url, str) else None
            )
            == "offline"
        ):
            level = "offline"
            summary = "Could not reach the repository origin. Showing the saved mirror."
        else:
            level = "degraded"
            summary = "Repository updates are having trouble. Showing the saved mirror."
    elif offline_outcome_active:
        level = "offline"
        summary = "Could not reach the repository origin. Showing the saved mirror."
        consecutive = max(consecutive, 1)
    elif degraded_outcome_active:
        level = "degraded"
        summary = "The last repository update did not finish. Showing the saved mirror."
        consecutive = max(consecutive, 1)
    else:
        level = "online"
        summary = "Mirror is up to date." if last_ok_at is not None else "Mirror is ready."

    return {
        "id": "mirror",
        "level": level,
        "summary": summary,
        "last_ok_at": last_ok_at,
        "refreshing": bool(fields["refreshing"]),
        "reset_at": None,
        "consecutive_failures": consecutive,
    }


def _checkout_store_subsystem(
    store: CheckoutStore,
    *,
    manual_offline: bool,
    recovered_at: str | None = None,
    tracked_hosts: Mapping[str, Mapping[str, Any]] | None = None,
) -> SubsystemHealth | None:
    snap = store.health_snapshot()
    if snap is None:
        return None
    state = snap["state"]
    reason = snap["reason"]
    refreshing = bool(snap["refreshing"])
    consecutive = int(snap["consecutive_failures"])
    next_retry_at = snap["next_retry_at"]
    last_ok_at: str | None = snap["last_fetch_at"]
    if (
        snap["last_probe_outcome"] == "ok"
        and isinstance(snap["last_probe_at"], str)
        and (last_ok_at is None or snap["last_probe_at"] > last_ok_at)
    ):
        last_ok_at = snap["last_probe_at"]

    effective_ok_at = (
        max(ts for ts in (last_ok_at, recovered_at) if ts is not None)
        if (last_ok_at is not None or recovered_at is not None)
        else None
    )
    level: Literal["online", "degraded", "offline"]
    summary: str
    if state == "ready":
        last_outcome = snap["last_outcome"]
        outcome = last_outcome["outcome"] if isinstance(last_outcome, dict) else None
        outcome_at = last_outcome.get("at") if isinstance(last_outcome, dict) else None
        probe_failed = (
            snap["last_probe_outcome"] == "failed"
            and isinstance(snap["last_probe_at"], str)
            and (effective_ok_at is None or snap["last_probe_at"] > effective_ok_at)
        )
        if probe_failed and consecutive == 0:
            consecutive = 1
        outcome_superseded = (
            effective_ok_at is not None
            and isinstance(outcome_at, str)
            and outcome_at <= effective_ok_at
        )
        offline_outcome_active = outcome in _OFFLINE_REFRESH_OUTCOMES and not outcome_superseded
        degraded_outcome_active = outcome in _DEGRADED_REFRESH_OUTCOMES and not outcome_superseded
        if manual_offline:
            level = "offline"
            summary = "Offline mode is on. Origin branch updates are paused."
        elif probe_failed:
            origin_state = store.state()
            origin_url = (
                origin_state["address"]
                if origin_state is not None and isinstance(origin_state["address"], str)
                else None
            )
            if (
                snap["last_probe_cause"] in TRANSPORT_CAUSES
                and _transport_probe_level(tracked_hosts, origin_url) == "offline"
            ):
                level = "offline"
                summary = "Could not reach the repository origin. Showing saved origin branches."
            else:
                level = "degraded"
                summary = "Origin branch updates are having trouble. Showing saved origin branches."
        elif offline_outcome_active:
            level = "offline"
            summary = "Could not reach the repository origin. Showing saved origin branches."
            consecutive = max(consecutive, 1)
        elif degraded_outcome_active:
            level = "degraded"
            summary = "The last origin branch update did not finish. Showing saved origin branches."
            consecutive = max(consecutive, 1)
        else:
            level = "online"
            summary = "Origin branches are up to date."
    elif state == "acquiring":
        if manual_offline:
            level = "offline"
            summary = "Offline mode is on. Origin branches will load when back online."
        else:
            level = "online"
            summary = "Loading origin branches from the remote repository."
    else:
        if manual_offline:
            level = "offline"
            summary = "Offline mode is on. Origin branches have not been fetched yet."
        elif reason in ("network_error", "timed_out"):
            level = "offline"
            summary = "Could not reach the repository origin to load remote branches."
            consecutive = max(consecutive, 1)
        elif reason == "not_fetched":
            level = "degraded"
            summary = "Origin branches have not been fetched yet."
        elif reason == "transport_unsupported":
            level = "degraded"
            summary = "Remote branches for this origin are not fetched automatically."
        elif reason == "not_found_or_private":
            level = "degraded"
            summary = "The repository origin was not found or needs sign-in."
        else:
            level = "degraded"
            summary = "Origin branches are not available right now."

    return {
        "id": "checkout_store",
        "level": level,
        "summary": summary,
        "last_ok_at": last_ok_at,
        "refreshing": refreshing,
        "reset_at": next_retry_at if isinstance(next_retry_at, str) else None,
        "consecutive_failures": consecutive,
    }


async def _watcher_subsystem(app: Any) -> SubsystemHealth | None:
    runtime = getattr(app.state, "inventory_runtime", None)
    if not isinstance(runtime, InventoryRuntime):
        return None
    try:
        coordinated = await runtime.coordinator.read(
            ReadRequest(queries=(DiagnosticsQuery(query_id="health-watcher"),))
        )
    except InventoryContractError:
        return None
    projection = coordinated.result.completed_projection("health-watcher")
    if not isinstance(projection, DiagnosticsProjection):
        return None
    watch_state = projection.payload.watch_state
    if watch_state == "failed":
        return {
            "id": "watcher",
            "level": "degraded",
            "summary": "Live folder watching stopped. Refresh to see recent file changes.",
            "last_ok_at": None,
            "refreshing": False,
            "reset_at": None,
            "consecutive_failures": 1,
        }
    return {
        "id": "watcher",
        "level": "online",
        "summary": "Watching folder for changes.",
        "last_ok_at": None,
        "refreshing": False,
        "reset_at": None,
        "consecutive_failures": 0,
    }


def _display_log_directory() -> str:
    """Human-readable log directory path (``~/...`` under home), zero disk I/O."""

    _, events_dir = event_log.log_directory()
    try:
        rel = events_dir.relative_to(Path.home())
        return f"~/{rel.as_posix()}"
    except ValueError:
        return str(events_dir)


def _event_log_summary() -> tuple[dict[str, str], SubsystemHealth]:
    el = event_log.health()
    state: EventLogState
    summary: str
    if el.writer == "recording":
        state = "recording"
        summary = "Recording server activity."
    elif el.writer == "paused":
        state = "paused"
        summary = "Activity log is paused and will retry."
    elif el.policy == "startup_failed" or el.writer == "unavailable":
        state = "failed"
        summary = "Activity log could not be opened."
    elif el.policy == "suppressed":
        state = "disabled"
        summary = "Activity log is turned off while viewing the log folder."
    elif el.role == "one_shot" and el.policy == "enabled":
        state = "disabled"
        summary = "Activity log is inactive in one-shot mode."
    else:
        state = "disabled"
        summary = "Activity log is turned off."

    level: Literal["online", "degraded", "offline"] = (
        "degraded" if state in ("paused", "failed") else "online"
    )
    top_block = {"state": state, "summary": summary, "directory": _display_log_directory()}
    subsystem: SubsystemHealth = {
        "id": "event_log",
        "level": level,
        "summary": summary,
        "last_ok_at": None,
        "refreshing": False,
        "reset_at": None,
        "consecutive_failures": 1 if state in ("paused", "failed") else 0,
    }
    return top_block, subsystem


def _repository_url_in_memory(app: Any) -> str | None:
    mirror = mirror_session(app)
    if mirror is not None:
        raw = getattr(mirror.mirror, "canonical_origin", None) or mirror.mirror.display.origin
        return raw if isinstance(raw, str) else None
    store = checkout_store(app)
    if store is not None:
        origin_state = store.state()
        if origin_state is not None and isinstance(origin_state["address"], str):
            return origin_state["address"]
    return None


def _overall_level(connectivity_state: str, subsystems: list[SubsystemHealth]) -> ConnectivityState:
    if connectivity_state == "manual_offline":
        return "manual_offline"
    if connectivity_state == "offline" or any(s["level"] == "offline" for s in subsystems):
        return "offline"
    if connectivity_state == "degraded" or any(s["level"] == "degraded" for s in subsystems):
        return "degraded"
    return "online"


async def _health_payload_with_clock(app: Any) -> tuple[dict[str, Any], int, int]:
    """Assemble ``GET /api/health`` plus its ``(head_slot, slot_offset_ms)`` server clock."""

    coord = connectivity_coordinator(app) or current_connectivity()
    connectivity = _connectivity_block(coord)
    manual_offline = bool(connectivity["manual_offline"])
    recovered_at = (
        coord.recovered_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if coord is not None and coord.recovered_at is not None
        else None
    )
    mode = _server_mode(app)

    tracked_hosts = cast("dict[str, dict[str, Any]]", connectivity.get("hosts", {}))
    subsystems: list[SubsystemHealth] = []
    mirror = mirror_session(app)
    if mirror is not None:
        subsystems.append(
            _mirror_subsystem(
                mirror,
                manual_offline=manual_offline,
                recovered_at=recovered_at,
                tracked_hosts=tracked_hosts,
            )
        )

    if mode == "checkout":
        store = checkout_store(app)
        if store is not None:
            store_row = _checkout_store_subsystem(
                store,
                manual_offline=manual_offline,
                recovered_at=recovered_at,
                tracked_hosts=tracked_hosts,
            )
            if store_row is not None:
                subsystems.append(store_row)

    repo_url = _repository_url_in_memory(app)
    providers_loaded = "metabrowser.cache.providers" in sys.modules
    if mode == "mirror" or repo_url is not None or bool(connectivity["hosts"]) or providers_loaded:
        # Keep metabrowser.cache.providers off the cold checkout import path
        # (test_github_checkout.py::test_an_unopened_tab_runs_no_gh_and_loads_nothing_past_the_route_tables).
        from metabrowser.cache.providers import (
            ProviderHealthContext,
            installed_providers,
            provider_health_summaries,
        )

        should_query_providers = (
            mode == "mirror"
            or repo_url is not None
            or bool(connectivity["hosts"])
            or installed_providers.cache_info().currsize > 0
        )
        if should_query_providers:
            context = ProviderHealthContext(
                app=app,
                connectivity=coord,
                mode=mode,
                repository_url=repo_url,
            )
            subsystems.extend(provider_health_summaries(context))

    if mode != "mirror":
        watcher_row = await _watcher_subsystem(app)
        if watcher_row is not None:
            subsystems.append(watcher_row)

    event_log_block, event_log_row = _event_log_summary()
    subsystems.append(event_log_row)

    from metabrowser.external_tools import external_tool_registry

    for tool_row in external_tool_registry().runtime_health_subsystems().values():
        subsystems.append(cast("SubsystemHealth", tool_row))

    level = _overall_level(str(connectivity["state"]), subsystems)
    activity, head_slot, slot_offset_ms = event_log.activity_snapshot_with_clock()

    payload = {
        "level": level,
        "mode": mode,
        "connectivity": connectivity,
        "subsystems": subsystems,
        "activity": activity,
        "event_log": event_log_block,
    }
    return payload, head_slot, slot_offset_ms


async def health_payload(app: Any) -> dict[str, Any]:
    """Assemble the strictly in-memory ``GET /api/health`` envelope for *app*."""

    payload, _head_slot, _slot_offset_ms = await _health_payload_with_clock(app)
    return payload


def _health_etag(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return build_scoped_etag(hashlib.sha256(encoded).hexdigest()[:32])


async def api_health(request: Request) -> Response:
    """``GET /api/health`` — unified in-memory reachability, subsystem health, and activity."""

    payload, head_slot, slot_offset_ms = await _health_payload_with_clock(request.app)
    etag = _health_etag(payload)
    headers = {
        **etag_headers(etag),
        "X-Activity-Slot": str(head_slot),
        "X-Activity-Slot-Offset-Ms": str(slot_offset_ms),
    }
    if matches_if_none_match(request, etag):
        return Response(status_code=304, headers=headers)
    return JSONResponse(payload, headers=headers)


HEALTH_ROUTES = [
    Route("/api/health", api_health),
]


__all__ = [
    "HEALTH_ROUTES",
    "EventLogState",
    "ServerMode",
    "api_health",
    "health_payload",
]
