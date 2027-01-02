"""Starlette routes for plugin assets, backend inspection, and remote data hooks."""

from __future__ import annotations

import json
import logging
from typing import Any

from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from metabrowser.backends.protocol import (
    MAX_REQUEST_BODY_BYTES,
    BackendError,
    redact_secrets,
    validate_backend_id,
)
from metabrowser.backends.registry import TrustRegistryError
from metabrowser.backends.supervisor import BackendSupervisor
from metabrowser.plugin_loader.runtime import BackendManager, effective_plugin_runtime
from metabrowser.plugin_loader.static_assets import _hook_response_headers

LOG = logging.getLogger(__name__)


def _plugin_error_response(
    plugin_name: str,
    route: str,
    backend_id: str,
    detail: str,
) -> JSONResponse:
    return JSONResponse(
        {
            "type": "plugin_error",
            "plugin": plugin_name,
            "route": route,
            "backend": backend_id,
            "error": "Could not load this view's data.",
            "detail": detail,
            "warning": (
                "Metabrowser returned a degraded plugin warning instead "
                "of a server 500. Check the backend log for details."
            ),
        },
        headers={"Cache-Control": "no-store"},
    )


async def _read_bounded_body(request: Request, max_bytes: int) -> bytes | None:
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


async def api_plugins_assets(request: Request) -> JSONResponse:
    """``GET /api/plugins/assets`` — current plugin asset manifest for the active source."""
    runtime = effective_plugin_runtime(getattr(request, "app", None), request)
    return JSONResponse(
        runtime.build_asset_config_payload(),
        headers={"Cache-Control": "no-store"},
    )


async def api_backends(request: Request) -> JSONResponse:
    """``GET /api/backends`` — status of external and supervised plugin backends."""
    app_obj = getattr(request, "app", None)
    runtime = effective_plugin_runtime(app_obj, request)
    manager: BackendManager | None = getattr(
        getattr(app_obj, "state", None), "backend_manager", None
    )
    if manager is None or runtime is not manager.worktree_snapshot:
        return JSONResponse(
            {
                "server_instance_id": runtime.server_instance_id,
                "generation": 0,
                "overlay_digest": "base",
                "backends": [],
                "diagnostics": [],
            },
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(manager.backends_payload(), headers={"Cache-Control": "no-store"})


async def api_backend_log(request: Request) -> JSONResponse:
    """``GET /api/backends/{backend_id}/log`` — bounded redacted diagnostic log lines."""
    raw_id = str(request.path_params.get("backend_id", ""))
    try:
        backend_id = validate_backend_id(raw_id)
    except ValueError:
        return JSONResponse(
            {
                "error": (
                    "Backend identifier is invalid; use letters, digits, hyphens, or underscores."
                )
            },
            status_code=400,
        )
    app_obj = getattr(request, "app", None)
    runtime = effective_plugin_runtime(app_obj, request)
    manager: BackendManager | None = getattr(
        getattr(app_obj, "state", None), "backend_manager", None
    )
    if manager is None or runtime is not manager.worktree_snapshot:
        return JSONResponse({"error": f"unknown backend '{backend_id}'"}, status_code=404)
    payload = manager.backend_log_payload(backend_id)
    if payload is None:
        return JSONResponse({"error": f"unknown backend '{backend_id}'"}, status_code=404)
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


async def api_remote_plugin_hook(request: Request) -> Response:
    """Dynamic ``/api/plugin/{plugin}/{route}`` proxy for active remote backend hooks."""
    plugin_name = str(request.path_params.get("plugin", ""))
    route_name = str(request.path_params.get("route", ""))
    app_obj = getattr(request, "app", None)
    runtime = effective_plugin_runtime(app_obj, request)
    hook = runtime.remote_hooks.get((plugin_name, route_name))
    if hook is None:
        base_plugin = runtime.base_plugins_by_name.get(plugin_name)
        if base_plugin is not None:
            for dh in base_plugin.manifest.data_hook:
                if dh.route == route_name:
                    return PlainTextResponse(
                        "Method Not Allowed",
                        status_code=405,
                        headers={"Allow": ", ".join(dh.methods)},
                    )
        return JSONResponse(
            {"error": f"unknown plugin hook '{plugin_name}/{route_name}'"},
            status_code=404,
            headers={"Cache-Control": "no-store"},
        )
    method = request.method.upper()
    if method not in hook.methods:
        return JSONResponse(
            {"error": f"method {method} not allowed"},
            status_code=405,
            headers={"Cache-Control": "no-store"},
        )
    client = runtime.backend_clients.get(hook.backend_id)
    if client is None:
        return _plugin_error_response(
            plugin_name,
            route_name,
            hook.backend_id,
            f"backend '{hook.backend_id}' is not connected",
        )

    body = b""
    if method in ("POST", "PUT", "PATCH"):
        read_body = await _read_bounded_body(request, MAX_REQUEST_BODY_BYTES)
        if read_body is None:
            return JSONResponse(
                {"error": "request body exceeds maximum hook body size"},
                status_code=413,
                headers={"Cache-Control": "no-store"},
            )
        body = read_body

    manager: BackendManager | None = getattr(
        getattr(app_obj, "state", None), "backend_manager", None
    )
    incoming_headers = dict(request.headers.items())
    query_string = request.url.query
    try:
        proxied = await client.call_hook(
            plugin_name,
            route_name,
            method=method,
            allowed_methods=hook.methods,
            query_string=query_string,
            incoming_headers=incoming_headers,
            body=body,
        )
    except BackendError as exc:
        if manager is not None:
            manager.record_runtime_error(hook.backend_id, exc)
        safe_detail = redact_secrets(f"{type(exc).__name__}: {exc}", ())
        LOG.warning(
            "remote plugin data-hook %s/%s (backend '%s') failed: %s",
            plugin_name,
            route_name,
            hook.backend_id,
            safe_detail,
        )
        return _plugin_error_response(plugin_name, route_name, hook.backend_id, safe_detail)

    if manager is not None:
        manager.record_runtime_success(hook.backend_id)
    headers: dict[str, Any] = dict(proxied.headers)
    headers.setdefault("cache-control", "no-store")
    content_type = headers.pop("content-type", "application/json")
    return Response(
        content=proxied.body,
        status_code=proxied.status,
        media_type=content_type,
        headers=headers,
    )


def _is_loopback_request(request: Request) -> bool:
    client = getattr(request, "client", None)
    host = getattr(client, "host", None) if client is not None else None
    # Starlette's in-process TestClient reports "testclient" on the ASGI scope.
    if host not in ("127.0.0.1", "::1", "testclient"):
        return False
    host_header = (request.headers.get("host") or "").strip().lower()
    if host_header:
        hostname = (
            host_header.rsplit(":", 1)[0]
            if not host_header.startswith("[")
            else host_header.split("]", 1)[0].lstrip("[")
        )
        if hostname not in ("127.0.0.1", "localhost", "::1", "testserver"):
            return False
    return True


async def _parse_optional_json_object(request: Request) -> dict[str, Any]:
    raw = await _read_bounded_body(request, 64 * 1024)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON body: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


async def api_backend_enable(request: Request) -> JSONResponse:
    """``POST /api/backends/{backend_id}/enable`` — loopback-only start for an approved backend."""
    if not _is_loopback_request(request):
        return JSONResponse(
            {"code": "loopback_required", "error": "backend toggles require a loopback client"},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    try:
        backend_id = validate_backend_id(str(request.path_params.get("backend_id", "")))
    except ValueError:
        return JSONResponse(
            {
                "error": (
                    "Backend identifier is invalid; use letters, digits, hyphens, or underscores."
                )
            },
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    app_obj = getattr(request, "app", None)
    runtime = effective_plugin_runtime(app_obj, request)
    manager: BackendManager | None = getattr(
        getattr(app_obj, "state", None), "backend_manager", None
    )
    supervisor: BackendSupervisor | None = getattr(
        getattr(app_obj, "state", None), "backend_supervisor", None
    )
    if manager is None or supervisor is None or runtime is not manager.worktree_snapshot:
        return JSONResponse(
            {
                "code": "worktree_required",
                "error": "backend toggles require a trusted local worktree",
            },
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    try:
        body = await _parse_optional_json_object(request)
    except ValueError as exc:
        return JSONResponse(
            {"error": "Request body must be a JSON object.", "detail": str(exc)},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    expected_digest = body.get("launch_digest")
    if expected_digest is not None and not isinstance(expected_digest, str):
        return JSONResponse(
            {"error": "launch_digest must be a string"},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    try:
        entry = await supervisor.enable_approved(backend_id, expected_digest=expected_digest)
    except TrustRegistryError as exc:
        return JSONResponse(
            {
                "code": "registry_corrupt",
                "error": "Backend trust registry could not be verified.",
                "detail": str(exc),
            },
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    except PermissionError as exc:
        is_digest_changed = "digest_changed" in str(exc)
        code = "digest_changed" if is_digest_changed else "approval_required"
        reader_msg = (
            f"Backend '{backend_id}' launch specification changed; re-approve it from the CLI."
            if is_digest_changed
            else f"Backend '{backend_id}' requires CLI approval before it can start."
        )
        return JSONResponse(
            {"code": code, "error": reader_msg, "detail": str(exc)},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    except LookupError as exc:
        return JSONResponse(
            {
                "code": "not_found",
                "error": f"Backend '{backend_id}' was not found for this checkout.",
                "detail": str(exc),
            },
            status_code=404,
            headers={"Cache-Control": "no-store"},
        )
    except Exception as exc:
        return JSONResponse(
            {
                "code": "start_failed",
                "error": f"Could not start backend '{backend_id}'.",
                "detail": str(exc),
            },
            status_code=502,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        {
            "backend": entry,
            "generation": manager.generation,
            "overlay_digest": manager.worktree_snapshot.overlay_digest,
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_backend_disable(request: Request) -> JSONResponse:
    """``POST /api/backends/{backend_id}/disable`` — loopback-only stop for a running backend."""
    if not _is_loopback_request(request):
        return JSONResponse(
            {"code": "loopback_required", "error": "backend toggles require a loopback client"},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    try:
        backend_id = validate_backend_id(str(request.path_params.get("backend_id", "")))
    except ValueError:
        return JSONResponse(
            {
                "error": (
                    "Backend identifier is invalid; use letters, digits, hyphens, or underscores."
                )
            },
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    app_obj = getattr(request, "app", None)
    runtime = effective_plugin_runtime(app_obj, request)
    manager: BackendManager | None = getattr(
        getattr(app_obj, "state", None), "backend_manager", None
    )
    supervisor: BackendSupervisor | None = getattr(
        getattr(app_obj, "state", None), "backend_supervisor", None
    )
    if manager is None or supervisor is None or runtime is not manager.worktree_snapshot:
        return JSONResponse(
            {
                "code": "worktree_required",
                "error": "backend toggles require a trusted local worktree",
            },
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    stopped = await supervisor.stop_backend(backend_id)
    if not stopped:
        return JSONResponse(
            {"code": "not_found", "error": f"backend '{backend_id}' is not running"},
            status_code=404,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        {
            "disabled": backend_id,
            "generation": manager.generation,
            "overlay_digest": manager.worktree_snapshot.overlay_digest,
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_backend_restart(request: Request) -> JSONResponse:
    """``POST /api/backends/{backend_id}/restart`` — loopback-only restart after re-verifying trust."""
    if not _is_loopback_request(request):
        return JSONResponse(
            {"code": "loopback_required", "error": "backend toggles require a loopback client"},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    try:
        backend_id = validate_backend_id(str(request.path_params.get("backend_id", "")))
    except ValueError:
        return JSONResponse(
            {
                "error": (
                    "Backend identifier is invalid; use letters, digits, hyphens, or underscores."
                )
            },
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    app_obj = getattr(request, "app", None)
    runtime = effective_plugin_runtime(app_obj, request)
    manager: BackendManager | None = getattr(
        getattr(app_obj, "state", None), "backend_manager", None
    )
    supervisor: BackendSupervisor | None = getattr(
        getattr(app_obj, "state", None), "backend_supervisor", None
    )
    if manager is None or supervisor is None or runtime is not manager.worktree_snapshot:
        return JSONResponse(
            {
                "code": "worktree_required",
                "error": "backend toggles require a trusted local worktree",
            },
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    try:
        body = await _parse_optional_json_object(request)
    except ValueError as exc:
        return JSONResponse(
            {"error": "Request body must be a JSON object.", "detail": str(exc)},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    expected_digest = body.get("launch_digest")
    if expected_digest is not None and not isinstance(expected_digest, str):
        return JSONResponse(
            {"error": "launch_digest must be a string"},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )
    try:
        entry = await supervisor.restart_approved(backend_id, expected_digest=expected_digest)
    except TrustRegistryError as exc:
        return JSONResponse(
            {
                "code": "registry_corrupt",
                "error": "Backend trust registry could not be verified.",
                "detail": str(exc),
            },
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    except PermissionError as exc:
        is_digest_changed = "digest_changed" in str(exc)
        code = "digest_changed" if is_digest_changed else "approval_required"
        reader_msg = (
            f"Backend '{backend_id}' launch specification changed; re-approve it from the CLI."
            if is_digest_changed
            else f"Backend '{backend_id}' requires CLI approval before it can start."
        )
        return JSONResponse(
            {"code": code, "error": reader_msg, "detail": str(exc)},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )
    except LookupError as exc:
        return JSONResponse(
            {
                "code": "not_found",
                "error": f"Backend '{backend_id}' was not found for this checkout.",
                "detail": str(exc),
            },
            status_code=404,
            headers={"Cache-Control": "no-store"},
        )
    except Exception as exc:
        return JSONResponse(
            {
                "code": "start_failed",
                "error": f"Could not restart backend '{backend_id}'.",
                "detail": str(exc),
            },
            status_code=502,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        {
            "backend": entry,
            "generation": manager.generation,
            "overlay_digest": manager.worktree_snapshot.overlay_digest,
        },
        headers={"Cache-Control": "no-store"},
    )


BACKEND_ROUTES: list[Route] = [
    Route("/api/plugins/assets", api_plugins_assets, methods=["GET"]),
    Route("/api/backends", api_backends, methods=["GET"]),
    Route("/api/backends/{backend_id}/log", api_backend_log, methods=["GET"]),
    Route("/api/backends/{backend_id}/enable", api_backend_enable, methods=["POST"]),
    Route("/api/backends/{backend_id}/disable", api_backend_disable, methods=["POST"]),
    Route("/api/backends/{backend_id}/restart", api_backend_restart, methods=["POST"]),
]

REMOTE_PLUGIN_HOOK_ROUTE: Route = Route(
    "/api/plugin/{plugin}/{route}",
    endpoint=api_remote_plugin_hook,
    methods=["GET", "POST"],
    name="plugin-remote-data-hook",
    middleware=[Middleware(_hook_response_headers)],
)


__all__ = [
    "BACKEND_ROUTES",
    "REMOTE_PLUGIN_HOOK_ROUTE",
    "api_backend_log",
    "api_backends",
    "api_plugins_assets",
    "api_remote_plugin_hook",
]
