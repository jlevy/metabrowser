"""Starlette routes for plugin assets, backend inspection, and remote data hooks."""

from __future__ import annotations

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


BACKEND_ROUTES: list[Route] = [
    Route("/api/plugins/assets", api_plugins_assets, methods=["GET"]),
    Route("/api/backends", api_backends, methods=["GET"]),
    Route("/api/backends/{backend_id}/log", api_backend_log, methods=["GET"]),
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
