"""HTTP routes serving configurable fontset metadata, compiled CSS, on-demand pulls, and blobs."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from metabrowser.fonts.cache import blob_path, pull_fontset
from metabrowser.fonts.css import compile_fontset_css
from metabrowser.fonts.downloader import FontDownloadError
from metabrowser.fonts.registry import (
    DEFAULT_FONTSET_ID,
    FontsetEntry,
    fontset_registry,
    load_builtin_fontset_text,
)
from metabrowser.fonts.schema import FONTSET_ID_RE, SHA256_HEX_RE
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match


@dataclass(frozen=True, slots=True)
class ShellFontBootstrap:
    """Server-rendered fontset state injected into the HTML shell `<head>` and `#app-font-select`."""

    entries: tuple[FontsetEntry, ...]
    active: FontsetEntry
    preload_href: str | None
    client_map: dict[str, dict[str, object]]

    @property
    def fontset_ids(self) -> list[str]:
        return [entry.id for entry in self.entries]


def _first_sans_normal_blob(entry: FontsetEntry) -> str | None:
    if entry.manifest is None or entry.status != "cached":
        return None
    for face in entry.manifest.faces:
        if face.role == "sans" and face.style == "normal":
            return f"/api/fonts/blobs/{face.sha256}.woff2"
    return None


def shell_font_bootstrap(
    cookie_value: str | None,
    *,
    kpress_clean_sans_url: str | None = None,
) -> ShellFontBootstrap:
    """Resolve active fontset, option list, CSS href, and optional font preload for one page."""

    registry = fontset_registry()
    entries = registry.list_entries()
    by_id = {entry.id: entry for entry in entries}
    active = by_id.get(cookie_value or "") or by_id[DEFAULT_FONTSET_ID]

    preload_href = _first_sans_normal_blob(active)
    if preload_href is None and active.id == DEFAULT_FONTSET_ID and kpress_clean_sans_url:
        # Clean falls back offline to KPress's bundled same-origin Source Sans 3.
        preload_href = kpress_clean_sans_url

    client_map: dict[str, dict[str, object]] = {}
    for entry in entries:
        eff = entry.effective_fontset
        client_map[entry.id] = {
            "id": entry.id,
            "label": entry.label,
            "status": entry.status,
            "delivery": eff.delivery if eff is not None else "cached",
            "etag": entry.etag,
            "cssUrl": entry.css_url,
        }

    return ShellFontBootstrap(
        entries=entries,
        active=active,
        preload_href=preload_href,
        client_map=client_map,
    )


async def api_fontsets(_request: Request) -> JSONResponse:
    """GET /api/fonts/fontsets — list all curated built-in and custom installed fontsets."""

    registry = fontset_registry()
    entries = registry.list_entries()
    return JSONResponse(
        {
            "default": DEFAULT_FONTSET_ID,
            "fontsets": [entry.to_api_dict() for entry in entries],
        },
        headers={"Cache-Control": "no-cache"},
    )


async def api_fontset_css(request: Request) -> Response:
    """GET /api/fonts/fontsets/{fontset_id}.css — compile validated fontset + manifest to CSS."""

    fontset_id = str(request.path_params.get("fontset_id") or "")
    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        return JSONResponse({"error": "invalid fontset id"}, status_code=404)

    registry = fontset_registry()
    entry = registry.get(fontset_id)
    if entry is None or entry.effective_fontset is None:
        return JSONResponse({"error": f"unknown fontset {fontset_id!r}"}, status_code=404)

    etag_header = build_scoped_etag(f"fontset-css:{entry.id}:{entry.etag}")
    if matches_if_none_match(request, etag_header):
        return Response(status_code=304, headers=etag_headers(etag_header))

    manifest = entry.manifest if entry.status in ("cached", "stale") else None
    css_body = compile_fontset_css(entry.effective_fontset, manifest)
    headers = etag_headers(etag_header)
    headers["X-Content-Type-Options"] = "nosniff"
    return Response(
        content=css_body,
        media_type="text/css; charset=utf-8",
        headers=headers,
    )


async def api_fontset_pull(request: Request) -> JSONResponse:
    """POST /api/fonts/fontsets/{fontset_id}/pull — pull fontset `.woff2` blobs into cache."""

    fontset_id = str(request.path_params.get("fontset_id") or "")
    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        return JSONResponse({"error": "invalid fontset id"}, status_code=404)

    force = False
    raw_body = await request.body()
    if raw_body.strip():
        try:
            body_data: Any = json.loads(raw_body)
        except ValueError:
            return JSONResponse({"error": "request body must be valid JSON"}, status_code=400)
        if not isinstance(body_data, dict):
            return JSONResponse({"error": "request body must be a JSON object"}, status_code=400)
        force = bool(body_data.get("force", False))

    registry = fontset_registry()
    entry = registry.get(fontset_id)
    if entry is None:
        return JSONResponse({"error": f"unknown fontset {fontset_id!r}"}, status_code=404)
    if entry.status == "invalid" or entry.fontset is None:
        return JSONResponse(
            {
                "error": f"fontset {fontset_id!r} has validation errors",
                "code": "invalid_fontset",
                "errors": list(entry.errors),
                "fontset": entry.to_api_dict(),
            },
            status_code=422,
        )

    source_text = (
        load_builtin_fontset_text(entry.id)
        if entry.builtin and entry.installed_path is None
        else None
    )
    try:
        result = await asyncio.to_thread(
            pull_fontset,
            entry.fontset,
            cache_root=registry.cache_root,
            source_yaml_text=source_text,
            materialize_installed=True,
            overwrite_installed=False,
            force=force,
        )
    except FontDownloadError as error:
        return JSONResponse(
            {
                "error": f"Could not download fontset {fontset_id!r}.",
                "detail": str(error),
                "code": "font_download_failed",
                "fontset": entry.to_api_dict(),
            },
            status_code=502,
        )

    refreshed = registry.get(fontset_id) or entry
    return JSONResponse(
        {
            "pulled": {
                "id": result.fontset_id,
                "status": result.status,
                "downloadedBytes": result.downloaded_bytes,
                "totalBytes": result.total_bytes,
                "faceCount": result.face_count,
                "sweptBlobs": list(result.swept_blobs),
            },
            "fontset": refreshed.to_api_dict(),
        },
        headers={"Cache-Control": "no-cache"},
    )


async def api_font_blob(request: Request) -> Response:
    """GET /api/fonts/blobs/{sha256}.woff2 — serve one content-addressed cached font blob."""

    sha256 = str(request.path_params.get("sha256") or "")
    if SHA256_HEX_RE.fullmatch(sha256) is None:
        return JSONResponse({"error": "invalid blob digest"}, status_code=404)

    registry = fontset_registry()
    if sha256 not in registry.known_blob_digests():
        return JSONResponse({"error": "font blob not found"}, status_code=404)

    target = blob_path(registry.cache_root, sha256)
    try:
        data = await asyncio.to_thread(target.read_bytes)
    except OSError:
        return JSONResponse({"error": "font blob not found"}, status_code=404)

    return Response(
        content=data,
        media_type="font/woff2",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


FONT_ROUTES: list[Route] = [
    Route("/api/fonts/fontsets", api_fontsets),
    Route("/api/fonts/fontsets/{fontset_id}.css", api_fontset_css),
    Route("/api/fonts/fontsets/{fontset_id}/pull", api_fontset_pull, methods=["POST"]),
    Route("/api/fonts/blobs/{sha256}.woff2", api_font_blob),
]

__all__ = [
    "FONT_ROUTES",
    "ShellFontBootstrap",
    "api_font_blob",
    "api_fontset_css",
    "api_fontset_pull",
    "api_fontsets",
    "shell_font_bootstrap",
]
