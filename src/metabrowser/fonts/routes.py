"""HTTP routes serving configurable fontset metadata, compiled CSS, on-demand pulls, and blobs."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Final

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from metabrowser.connectivity import (
    connectivity_coordinator,
    current_connectivity,
    is_manual_offline,
)
from metabrowser.fonts.cache import blob_path, packaged_yaml_digest, pull_fontset
from metabrowser.fonts.css import compile_fontset_css
from metabrowser.fonts.downloader import MAX_FONT_FILE_BYTES, FontDownloadError, FontOfflineError
from metabrowser.fonts.registry import (
    DEFAULT_FONTSET_ID,
    FontsetEntry,
    fontset_registry,
    load_builtin_fontset_text,
)
from metabrowser.fonts.schema import FONTSET_ID_RE, SHA256_HEX_RE, read_bounded_file_bytes
from metabrowser.home import PrivateFileTooLargeError, PrivateStorageError, StorageDirectoryError
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match

MAX_PULL_REQUEST_BYTES: Final = 4 * 1024


class _PullBodyTooLargeError(ValueError):
    """Raised when `POST /api/fonts/fontsets/{id}/pull` exceeds `MAX_PULL_REQUEST_BYTES`."""


async def _read_bounded_pull_body(request: Request) -> bytes:
    raw_len = request.headers.get("content-length")
    if raw_len is not None:
        try:
            if int(raw_len) > MAX_PULL_REQUEST_BYTES:
                raise _PullBodyTooLargeError
        except ValueError:
            pass
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_PULL_REQUEST_BYTES:
            raise _PullBodyTooLargeError
        chunks.append(chunk)
    return b"".join(chunks)


def _request_is_manual_offline(request: Request) -> bool:
    coord = connectivity_coordinator(request.app) or current_connectivity()
    if coord is not None:
        return coord.manual_offline
    return is_manual_offline()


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
        if face.role == "sans" and face.style == "normal" and face.override_index is None:
            return f"/api/fonts/blobs/{face.sha256}.woff2"
    return None


def shell_font_bootstrap(
    cookie_value: str | None,
    *,
    kpress_default_sans_url: str | None = None,
) -> ShellFontBootstrap:
    """Resolve active fontset, option list, CSS href, and optional font preload for one page."""

    registry = fontset_registry()
    # Only expose renderable entries in the shell selector; unrenderable invalid custom
    # files stay visible on `GET /api/fonts/fontsets` and `metab font list` for diagnosis.
    entries = tuple(
        entry for entry in registry.list_entries() if entry.effective_fontset is not None
    )
    by_id = {entry.id: entry for entry in entries}
    active = by_id.get(cookie_value or "") or by_id[DEFAULT_FONTSET_ID]

    preload_href = _first_sans_normal_blob(active)
    if (
        preload_href is None
        and active.effective_fontset is not None
        and active.effective_fontset.delivery == "cached"
        and kpress_default_sans_url
    ):
        # Uncached webfont fontsets fall back offline to bundled same-origin Source Sans 3.
        preload_href = kpress_default_sans_url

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
            "roleSummary": entry.role_summary,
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

    manifest = entry.manifest if entry.status in ("cached", "stale") else None
    mode = "manifest" if manifest is not None else "fallback"
    etag_header = build_scoped_etag(f"fontset-css:{entry.id}:{entry.etag}:{mode}")
    if matches_if_none_match(request, etag_header):
        return Response(status_code=304, headers=etag_headers(etag_header))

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

    try:
        raw_body = await _read_bounded_pull_body(request)
    except _PullBodyTooLargeError:
        return JSONResponse({"error": "request body is too large"}, status_code=413)

    force = False
    if raw_body.strip():
        try:
            body_data: Any = json.loads(raw_body)
        except ValueError:
            return JSONResponse({"error": "request body must be valid JSON"}, status_code=400)
        if not isinstance(body_data, dict):
            return JSONResponse({"error": "request body must be a JSON object"}, status_code=400)
        raw_force = body_data.get("force", False)
        if not isinstance(raw_force, bool):
            return JSONResponse({"error": '"force" must be a boolean'}, status_code=400)
        force = raw_force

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

    def offline_response(current: FontsetEntry) -> JSONResponse:
        return JSONResponse(
            {
                "error": "Font downloads are disabled while Metabrowser is offline.",
                "code": "offline",
                "fontset": current.to_api_dict(),
            },
            status_code=503,
        )

    offline = _request_is_manual_offline(request)
    if offline and entry.fontset.delivery != "system" and (force or entry.status != "cached"):
        return offline_response(entry)

    source_text = (
        load_builtin_fontset_text(entry.id) if entry.builtin and not entry.edited else None
    )
    pkg_sha = packaged_yaml_digest(source_text.encode("utf-8")) if source_text is not None else None
    try:
        result = await asyncio.to_thread(
            pull_fontset,
            entry.fontset,
            cache_root=registry.cache_root,
            source_yaml_text=source_text,
            packaged_sha256=pkg_sha,
            materialize_installed=True,
            overwrite_installed=False,
            force=force,
            storage=registry.storage,
            is_offline=lambda: offline or _request_is_manual_offline(request),
        )
    except FontOfflineError:
        return offline_response(await asyncio.to_thread(registry.get, fontset_id) or entry)
    except (OSError, StorageDirectoryError, PrivateStorageError, PrivateFileTooLargeError) as error:
        return JSONResponse(
            {
                "error": "Font storage unavailable.",
                "detail": str(error),
                "code": "font_storage_failed",
            },
            status_code=503,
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
        data = await asyncio.to_thread(
            read_bounded_file_bytes, target, MAX_FONT_FILE_BYTES, nofollow=True
        )
    except (OSError, ValueError):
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
    "MAX_PULL_REQUEST_BYTES",
    "ShellFontBootstrap",
    "api_font_blob",
    "api_fontset_css",
    "api_fontset_pull",
    "api_fontsets",
    "shell_font_bootstrap",
]
