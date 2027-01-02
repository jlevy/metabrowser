"""Plugin-static and data-hook Starlette routes.

Routes are mounted by the server at startup based on the discovered
plugins:

- ``GET /plugin-static/<plugin>/<resource>`` — serves files from the
  plugin's directory. Path-traversal-guarded; ETag matches the existing
  /api/file helper. The shell addresses them as
  ``/plugin-static/<plugin>/@<digest>/<resource>``, a stamp of the whole
  directory (:mod:`metabrowser.asset_stamps`), and the answer there is
  immutable while the stamp is current, and sent from memory, compressed once
  (:mod:`metabrowser.encoded_assets`); the unstamped address is revalidated.
- ``GET|POST /api/plugin/<plugin>/<route>`` — dispatches to the Python
  sidekick callable declared in the manifest's ``[[data_hook]]`` block.

Both routes are namespaced by the plugin's ``[plugin].name`` field; two
plugins cannot collide.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import mimetypes
import sys
from collections.abc import Awaitable, Callable, Mapping
from inspect import isawaitable, iscoroutinefunction
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from metabrowser.cache.layout import FutureLayoutFormatError

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from strif import file_mtime_hash

from metabrowser import server_timing
from metabrowser.asset_stamps import StampedTree, TreeStamp, content_digest, split_stamp
from metabrowser.directory_content import DirectoryRef
from metabrowser.encoded_assets import EncodedAssetResponse, file_loader
from metabrowser.http_caching import (
    build_scoped_etag,
    editable_install,
    matches_if_none_match,
    stamped_asset_cache_control,
)
from metabrowser.plugin_loader.discovery import LoadedPlugin

LOG = logging.getLogger(__name__)


# ── /plugin-static/<plugin>/<resource> ─────────────────────────


def _safe_join(static_root: Path, relative: str) -> Path | None:
    """Resolve ``relative`` against ``static_root`` and reject path-traversal."""
    if not relative:
        return None
    candidate = (static_root / relative).resolve()
    try:
        candidate.relative_to(static_root.resolve())
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    return candidate


def plugin_tree_is_live(plugin: LoadedPlugin) -> bool:
    """Whether a plugin's files can change while this process runs.

    An operator's plugin directory can, and so can a plugin of an editable install: a
    built-in one when Metabrowser itself is, an entry-point one when its distribution is.
    """
    if plugin.source.startswith("local:"):
        return True
    if plugin.source.startswith("entry-point:"):
        return editable_install(plugin.source.removeprefix("entry-point:"))
    return editable_install("metabrowser")


def plugin_asset_trees(plugins: list[LoadedPlugin]) -> dict[str, StampedTree]:
    """One :class:`StampedTree` per plugin, shared by the shell that names its assets and
    the route that serves them."""
    return {
        plugin.name: StampedTree(plugin.static_root, live=plugin_tree_is_live(plugin))
        for plugin in plugins
    }


def plugin_asset_prefix(name: str, stamp: TreeStamp | None) -> str:
    """The path a page addresses *name*'s files under: stamped when the tree is."""
    if stamp is None:
        return f"/plugin-static/{name}"
    return f"/plugin-static/{name}/@{stamp.digest}"


def _make_plugin_static_handler(
    plugins: dict[str, LoadedPlugin],
    trees: Mapping[str, StampedTree],
) -> Callable[[Request], Awaitable[Response]]:
    """Build the /plugin-static/{plugin}/{path:path} handler.

    Serves base (built-in, entry-point, operator-directory) plugin assets from
    disk with immutable content-stamped caching, and falls back to the active
    request's remote worktree overlay (verified by exact manifest byte length
    and SHA-256) when a remote backend plugin is mounted.
    """

    async def handler(request: Request) -> Response:
        plugin_name = request.path_params["plugin"]
        stamp_digest, rel = split_stamp(request.path_params["path"])
        plugin = plugins.get(plugin_name)
        if plugin is None:
            return await _serve_remote_plugin_static(request, plugin_name, stamp_digest, rel)
        resolved = _safe_join(plugin.static_root, rel)
        if resolved is None:
            return PlainTextResponse(f"not found: {rel}", status_code=404)

        # The shared validator, so this really is the shape /api/file uses.
        etag = build_scoped_etag(file_mtime_hash(resolved))
        tree = trees.get(plugin_name)
        stamp = tree.latest() if tree is not None and stamp_digest is not None else None
        current = (
            stamp is not None and stamp.digest == stamp_digest and stamp.holds(rel, resolved.stat())
        )
        headers = {"ETag": etag, "Cache-Control": stamped_asset_cache_control(current=current)}
        if matches_if_none_match(request, etag):
            return Response(status_code=304, headers=headers)

        media_type, _ = mimetypes.guess_type(str(resolved))
        digest = stamp.digests.get(rel) if current and stamp is not None else None
        if digest is not None:
            # The bytes the stamp names, from memory, compressed once (H115).
            return EncodedAssetResponse(
                key=digest,
                load=file_loader(resolved, digest, content_digest),
                headers=headers,
                media_type=media_type or "application/octet-stream",
            )
        # Off the event loop: the largest built-in asset is a few hundred KB, an operator's
        # plugin directory has no bound.
        with server_timing.phase("read"):
            body = await asyncio.to_thread(resolved.read_bytes)
        return Response(
            content=body,
            status_code=200,
            media_type=media_type or "application/octet-stream",
            headers=headers,
        )

    return handler


async def _serve_remote_plugin_static(
    request: Request,
    plugin_name: str,
    stamp_digest: str | None,
    rel: str,
) -> Response:
    """Proxy one manifest-verified static asset from an active remote backend."""
    from metabrowser.backends.protocol import (
        BackendAssetMismatchError,
        BackendError,
        BackendProtocolError,
    )
    from metabrowser.plugin_loader.runtime import effective_plugin_runtime

    runtime = effective_plugin_runtime(request.app, request)
    remote_plugin = runtime.remote_plugins_by_name.get(plugin_name)
    if remote_plugin is None:
        return PlainTextResponse(f"unknown plugin '{plugin_name}'", status_code=404)
    asset_entry = remote_plugin.asset_entry(rel)
    if asset_entry is None:
        return PlainTextResponse(f"not found: {rel}", status_code=404)

    expected_stamp = runtime.remote_stamp_digest(remote_plugin)
    current = stamp_digest is not None and stamp_digest == expected_stamp
    etag = build_scoped_etag(asset_entry.sha256)
    headers = {
        "ETag": etag,
        "Cache-Control": stamped_asset_cache_control(current=current),
        "X-Content-Type-Options": "nosniff",
    }
    if matches_if_none_match(request, etag):
        return Response(status_code=304, headers=headers)

    client = runtime.backend_clients.get(remote_plugin.backend_id)
    if client is None:
        return PlainTextResponse(
            f"backend '{remote_plugin.backend_id}' unavailable",
            status_code=503,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
    try:
        fetched = await client.fetch_static_asset(plugin_name, asset_entry)
    except (BackendAssetMismatchError, BackendProtocolError) as exc:
        LOG.warning(
            "remote plugin static asset %s/%s failed integrity check: %s",
            plugin_name,
            rel,
            exc,
        )
        return PlainTextResponse(
            f"backend asset integrity failure for {plugin_name}/{rel}",
            status_code=502,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
    except BackendError as exc:
        LOG.warning(
            "remote plugin static asset %s/%s unavailable: %s",
            plugin_name,
            rel,
            exc,
        )
        return PlainTextResponse(
            f"backend unavailable for {plugin_name}/{rel}",
            status_code=503,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    guessed_type, _ = mimetypes.guess_type(rel)
    media_type = fetched.content_type or guessed_type or "application/octet-stream"
    return Response(
        content=fetched.body,
        status_code=200,
        media_type=media_type,
        headers=headers,
    )


# ── /api/plugin/<plugin>/<route> data-hook dispatcher ──────────


def _hook_response_headers(app: ASGIApp) -> ASGIApp:
    """Set the host's MIME sniffing policy on the emitted hook response."""

    async def send_response(scope: Scope, receive: Receive, send: Send) -> None:
        async def add_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                # Work on the outgoing headers so streaming responses and reusable
                # Response instances need no special handling.
                message.setdefault("headers", [])
                MutableHeaders(scope=message)["X-Content-Type-Options"] = "nosniff"
            await send(message)

        await app(scope, receive, add_headers)

    return send_response


def _resolve_sidekick(spec: str) -> Callable[[Request], Awaitable[Response] | Response]:
    """Import a sidekick callable from a ``module:callable`` spec."""
    module_name, _, attr = spec.partition(":")
    module = importlib.import_module(module_name)
    fn = getattr(module, attr)
    if not callable(fn):
        raise TypeError(f"sidekick {spec} is not callable")
    return cast(Callable[[Request], Awaitable[Response] | Response], fn)


FolderOffer = Callable[[Path], bool]
DirectoryOffer = Callable[[DirectoryRef], Awaitable[bool]]
# A file kind's offered view: the file's leading logical bytes, at most
# `CONTENT_PREDICATE_MAX_BYTES` + 1 of them, and its logical extension.
FileOffer = Callable[[bytes, str], bool]


def resolve_folder_offers(plugins: list[LoadedPlugin]) -> dict[str, FolderOffer | None]:
    """Each offered folder view's predicate, by view id; ``None`` where it never applies.

    A view whose predicate cannot be imported, or that an operator directory's
    JavaScript-only plugin declares, maps to ``None``: the server then never offers it,
    rather than offering it everywhere, and the log says why.
    """

    return {
        view_id: cast(FolderOffer | None, predicate)
        for (kind, view_id), predicate in _resolve_offers(plugins).items()
        if kind == "folder"
    }


def resolve_file_offers(plugins: list[LoadedPlugin]) -> dict[tuple[str, str], FileOffer | None]:
    """Each offered file view's predicate, by kind and view id; ``None`` where it never
    applies, for the same reasons as :func:`resolve_folder_offers`. A view id is unique
    only within its kind: the delimited, SQLite, and structured kinds each have a
    ``table`` view."""

    return {
        key: cast(FileOffer | None, predicate)
        for key, predicate in _resolve_offers(plugins).items()
        if key[0] != "folder"
    }


def resolve_directory_offers(plugins: list[LoadedPlugin]) -> dict[str, DirectoryOffer | None]:
    return {
        view_id: cast(DirectoryOffer | None, predicate)
        for (_, view_id), predicate in _resolve_offers(plugins, directories=True).items()
    }


def _resolve_offers(
    plugins: list[LoadedPlugin], *, directories: bool = False
) -> dict[tuple[str, str], Callable[..., Any] | None]:
    offers: dict[tuple[str, str], Callable[..., Any] | None] = {}
    for plugin in plugins:
        for view in plugin.manifest.view:
            spec = view.directory_offer if directories else view.offer
            key = (view.kind, view.id)
            if spec is None:
                offers.pop(key, None)
                continue
            if plugin.source.startswith("local:"):
                LOG.warning(
                    "metabrowser local plugin '%s' offers %s view %s through Python; "
                    "operator-directory plugins are JavaScript-only, so it is never offered",
                    plugin.name,
                    view.kind,
                    view.id,
                )
                offers[key] = None
                continue
            module_name, _, attr = spec.partition(":")
            try:
                predicate = getattr(importlib.import_module(module_name), attr)
                if not callable(predicate) or (directories and not iscoroutinefunction(predicate)):
                    raise TypeError(f"{spec} does not have the required callable type")
            except (ImportError, AttributeError, TypeError) as exc:
                LOG.warning(
                    "metabrowser plugin '%s' %s view %s is never offered: %s",
                    plugin.name,
                    view.kind,
                    view.id,
                    exc,
                )
                offers[key] = None
                continue
            offers[key] = predicate
    return offers


def _make_data_hook_handler(
    plugin: LoadedPlugin,
    route: str,
) -> Callable[[Request], Awaitable[Response]]:
    """Build the /api/plugin/{plugin}/{route} handler for one data hook."""
    matching = [dh for dh in plugin.manifest.data_hook if dh.route == route]
    if not matching:
        raise ValueError(f"plugin '{plugin.name}' has no data hook for route '{route}'")
    spec = matching[0]
    if spec.sidekick is None:
        raise ValueError(f"plugin '{plugin.name}' data hook '{route}' has no Python sidekick")
    sidekick = _resolve_sidekick(spec.sidekick)

    def _plugin_error_response(detail: str) -> JSONResponse:
        # `error` is what the view says (plugin-sdk.js fetchPluginData); `detail`, which
        # may name an exception's type, is the agent's (docs/design-system-messages.md).
        return JSONResponse(
            {
                "type": "plugin_error",
                "plugin": plugin.name,
                "route": route,
                "error": "Could not load this view's data.",
                "detail": detail,
                "warning": (
                    "Metabrowser returned a degraded plugin warning instead "
                    "of a server 500. Check the server log for the traceback."
                ),
            },
            headers={"Cache-Control": "no-store"},
        )

    def _response_detail(response: Response) -> str:
        body = getattr(response, "body", b"")
        if isinstance(body, bytes) and body:
            text = body.decode("utf-8", errors="replace")
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                return text
            if isinstance(payload, dict):
                detail = payload.get("detail") or payload.get("error")
                if detail:
                    return str(detail)
            return text
        return f"HTTP {response.status_code}"

    async def handler(request: Request) -> Response:
        try:
            # Synchronous sidekicks run in the threadpool: this dispatcher is
            # itself async, so calling them inline would execute their full
            # (bounded, but real) parse/read work on the event loop —
            # Starlette's own sync-endpoint path offloads the same way.
            if iscoroutinefunction(sidekick):
                result: Response | Any = await sidekick(request)
            else:
                result = await run_in_threadpool(sidekick, request)
                if isawaitable(result):
                    result = await result
        except Exception as exc:
            layout_mod = sys.modules.get("metabrowser.cache.layout")
            if layout_mod is not None and isinstance(exc, layout_mod.FutureLayoutFormatError):
                future = cast("FutureLayoutFormatError", exc)
                kind = "configuration" if future.storage == "configuration" else "cache"
                LOG.warning(
                    "metabrowser data-hook %s/%s refused future %s format (%s > %s)",
                    plugin.name,
                    route,
                    kind,
                    future.found,
                    future.supported,
                )
                return JSONResponse(
                    {
                        "error": (
                            f"Metabrowser's {kind} was written by a newer release. "
                            "Upgrade Metabrowser to read it."
                        ),
                        "detail": str(future),
                        "code": "future_format",
                        "found": future.found,
                        "supported": future.supported,
                    },
                    status_code=409,
                )
            LOG.exception(
                "metabrowser data-hook %s/%s raised %s",
                plugin.name,
                route,
                type(exc).__name__,
            )
            return _plugin_error_response(f"{type(exc).__name__}: {exc}")
        if isinstance(result, Response):
            if result.status_code >= 500:
                LOG.warning(
                    "metabrowser data-hook %s/%s returned HTTP %s; degrading",
                    plugin.name,
                    route,
                    result.status_code,
                )
                return _plugin_error_response(_response_detail(result))
            return result
        return JSONResponse(result)

    return handler


# ── Route assembly ─────────────────────────────────────────────


def build_plugin_routes(
    plugins: list[LoadedPlugin], *, asset_trees: Mapping[str, StampedTree] | None = None
) -> list[Route]:
    """Return the full list of plugin-static + data-hook Starlette routes.

    Order: one global static route (handles every plugin via path params)
    plus one route per declared data hook. The static route uses path
    params so a single Starlette Route handles the whole namespace; data
    hooks get one route each so their HTTP methods can vary per hook.

    *asset_trees* are the stamps the shell names the plugins' assets with
    (:func:`plugin_asset_trees`); without them every answer is revalidated.
    """
    plugins_by_name = {p.name: p for p in plugins}
    routes: list[Route] = [
        Route(
            "/plugin-static/{plugin}/{path:path}",
            endpoint=_make_plugin_static_handler(plugins_by_name, asset_trees or {}),
            methods=["GET"],
            name="plugin-static",
        ),
    ]
    for plugin in plugins:
        if plugin.source.startswith("local:") and plugin.manifest.data_hook:
            LOG.warning(
                "metabrowser local plugin '%s' declares Python data hooks; "
                "operator-directory plugins are JavaScript-only, so the hooks are ignored",
                plugin.name,
            )
            continue
        for hook in plugin.manifest.data_hook:
            try:
                handler = _make_data_hook_handler(plugin, hook.route)
            except (ImportError, AttributeError, TypeError, ValueError) as exc:
                LOG.warning(
                    "metabrowser plugin '%s' data-hook %s skipped: %s",
                    plugin.name,
                    hook.route,
                    exc,
                )
                continue
            routes.append(
                Route(
                    f"/api/plugin/{plugin.name}/{hook.route}",
                    endpoint=handler,
                    methods=hook.methods,
                    name=f"plugin-data-hook-{plugin.name}-{hook.route}",
                    middleware=[Middleware(_hook_response_headers)],
                )
            )
    return routes
