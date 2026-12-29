"""Starlette ASGI host for the Design System Playground.

Mounts playground routes ahead of ``metabrowser.server.app`` so every stylesheet,
KPress font face, built-in plugin bundle, live fontset registry, and JSON API
comes straight from the live checkout with zero duplicated serving logic.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TypedDict

import yaml
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from devtools.design_playground.fonts import PlaygroundCatalog, build_catalog
from metabrowser import kpress_adapter, server
from metabrowser.commit_ids import short_commit
from metabrowser.fonts import (
    DEFAULT_FONTSET_ID,
    FONTSET_MAX_BYTES,
    FontDownloadError,
    Fontset,
    FontsetRegistry,
    PullResult,
    RemoveResult,
    font_cache_root,
    fontset_registry,
    pull_fontset,
    remove_fontset,
    validate_fontset_text,
    write_font_cache_file,
)
from metabrowser.fonts.schema import FONTSET_ID_RE
from metabrowser.home import PrivateStorageError
from metabrowser.settings import client_settings_dict

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = Path(__file__).resolve().parent / "assets"

_MAX_FONTSET_BODY_BYTES = FONTSET_MAX_BYTES * 2
_INSTALLED_ALT_SUFFIXES: tuple[str, ...] = (".fontset.yaml", ".fontset.json")

_PLANETAIRE_STYLESHEETS: tuple[str, ...] = (
    "css/mono-planetaire-400-normal.css",
    "css/mono-planetaire-400-italic.css",
    "css/mono-planetaire-500-normal.css",
    "css/mono-planetaire-600-normal.css",
    "css/mono-planetaire-700-normal.css",
    "css/mono-planetaire-700-italic.css",
    "css/mono-planetaire-800-normal.css",
)

_CURATED_DOCS: tuple[tuple[str, str], ...] = (
    ("docs/design-system.md", "Design System (large spec)"),
    ("docs/dev-workflow.md", "Development Workflow"),
    ("README.md", "Repository README"),
)


class _BodyTooLargeError(ValueError):
    """Raised when a JSON request body exceeds the bounded byte limit."""


class _InvalidJsonBodyError(ValueError):
    """Raised when a request body is not valid UTF-8 JSON mapping."""


class DocChoice(TypedDict):
    """One document offered in the Large Docs tab."""

    path: str
    label: str


class CommitChoice(TypedDict):
    """One real commit offered in the Large Diffs picker."""

    sha: str
    short_sha: str
    subject: str


class PlaygroundConfig(TypedDict):
    """Bootstrap payload consumed by the playground frontend."""

    repo_name: str
    docs: list[DocChoice]
    commits: list[CommitChoice]
    catalog: PlaygroundCatalog
    fontsets: list[dict[str, object]]


def _kpress_stylesheet_links() -> str:
    """Return real stamped ``<link rel="stylesheet">`` tags for KPress and Planetaire."""

    urls = [
        kpress_adapter.kpress_static_url("css/style-tokens.css"),
        kpress_adapter.kpress_static_url("css/document.css"),
        kpress_adapter.kpress_static_url("css/components.css"),
        kpress_adapter.kpress_static_url("css/syntax.css"),
        *(kpress_adapter.kpress_static_url(rel) for rel in _PLANETAIRE_STYLESHEETS),
    ]
    return "\n".join(f'    <link rel="stylesheet" href="{url}">' for url in urls)


def _available_docs(root: Path) -> list[DocChoice]:
    """Return curated Markdown docs that exist under *root*."""

    docs: list[DocChoice] = [
        {"path": rel, "label": label} for rel, label in _CURATED_DOCS if (root / rel).is_file()
    ]
    if docs:
        return docs
    for candidate in sorted(root.glob("*.md"))[:5]:
        rel = candidate.relative_to(root).as_posix()
        docs.append({"path": rel, "label": rel})
    return docs


def _recent_commits(root: Path, limit: int = 12) -> list[CommitChoice]:
    """Read recent commits from *root* via git, degrading gracefully outside Git."""

    try:
        result = subprocess.run(
            ["git", "-C", str(root), "log", f"-n{limit}", "--format=%H%x1f%s"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    commits: list[CommitChoice] = []
    for line in result.stdout.splitlines():
        parts = line.split("\x1f", 1)
        if len(parts) == 2 and len(parts[0]) == 40:
            commits.append(
                {"sha": parts[0], "short_sha": short_commit(parts[0]), "subject": parts[1]}
            )
    return commits


def _json_for_script(value: object) -> str:
    """Serialize *value* safely for embedding inside a ``<script>`` tag."""

    return json.dumps(value).replace("<", "\\u003c")


def dump_fontset_yaml(model: Fontset) -> str:
    """Serialize a validated :class:`Fontset` to canonical YAML."""

    payload: dict[str, Any] = model.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def _pull_result_dict(result: PullResult) -> dict[str, object]:
    return {
        "id": result.fontset_id,
        "status": result.status,
        "downloadedBytes": result.downloaded_bytes,
        "totalBytes": result.total_bytes,
        "faceCount": result.face_count,
        "installedPath": str(result.installed_path) if result.installed_path is not None else None,
        "manifestPath": str(result.manifest_path) if result.manifest_path is not None else None,
        "sweptBlobs": list(result.swept_blobs),
    }


def _remove_result_dict(result: RemoveResult) -> dict[str, object]:
    return {
        "id": result.fontset_id,
        "removedManifest": result.removed_manifest,
        "removedInstalled": result.removed_installed,
        "sweptBlobs": list(result.swept_blobs),
    }


async def _read_json_object(request: Request, *, max_bytes: int) -> dict[str, object]:
    raw_len = request.headers.get("content-length")
    if raw_len is not None:
        try:
            if int(raw_len) > max_bytes:
                raise _BodyTooLargeError("request body is too large")
        except ValueError:
            pass
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise _BodyTooLargeError("request body is too large")
        chunks.append(chunk)
    raw = b"".join(chunks)
    try:
        decoded = raw.decode("utf-8")
        parsed: object = json.loads(decoded)
    except (UnicodeDecodeError, ValueError) as exc:
        raise _InvalidJsonBodyError("request body must be valid JSON") from exc
    if not isinstance(parsed, dict):
        raise _InvalidJsonBodyError("request body must be a JSON object")
    out: dict[str, object] = {}
    for key, val in parsed.items():  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(key, str):
            raise _InvalidJsonBodyError("JSON object keys must be strings")
        out[key] = val
    return out


def _save_installed_yaml_only(cache_root: Path | None, fontset_id: str, yaml_text: str) -> Path:
    """Atomically write ``fonts/installed/<id>.fontset.yml`` without downloading blobs."""

    written = write_font_cache_file(
        cache_root,
        f"fonts/installed/{fontset_id}.fontset.yml",
        yaml_text.encode("utf-8"),
    )
    installed_root = font_cache_root(cache_root) / "installed"
    for suffix in _INSTALLED_ALT_SUFFIXES:
        sibling = installed_root / f"{fontset_id}{suffix}"
        if not sibling.is_symlink():
            sibling.unlink(missing_ok=True)
    return written


def _get_registry(cache_root: Path | None, *, allow_loopback: bool = False) -> FontsetRegistry:
    if cache_root is None and not allow_loopback:
        return fontset_registry()
    return FontsetRegistry(cache_root=cache_root, allow_loopback=allow_loopback)


def create_playground_app(
    repo_root: Path | None = None,
    *,
    cache_root: Path | None = None,
    allow_loopback: bool = False,
) -> Starlette:
    """Build the Starlette ASGI app serving the playground beside ``server.app``."""

    root = (repo_root or REPO_ROOT).resolve()
    resolved_cache = cache_root.resolve() if cache_root is not None else None
    registry = _get_registry(resolved_cache, allow_loopback=allow_loopback)
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    template_path = ASSETS_DIR / "index.html"

    def list_fontsets() -> list[dict[str, object]]:
        return [entry.to_api_dict() for entry in registry.list_entries()]

    def build_config() -> PlaygroundConfig:
        return {
            "repo_name": root.name,
            "docs": _available_docs(root),
            "commits": _recent_commits(root),
            "catalog": build_catalog(),
            "fontsets": list_fontsets(),
        }

    async def playground_index(_request: Request) -> HTMLResponse:
        settings = client_settings_dict(
            syntax_highlight_max_bytes=server._SYNTAX_HIGHLIGHT_MAX_BYTES,  # pyright: ignore[reportPrivateUsage]
        )
        config = build_config()
        html = (
            template_path.read_text(encoding="utf-8")
            .replace("<!--__KPRESS_LINKS__-->", _kpress_stylesheet_links())
            .replace("__METABROWSER_SETTINGS_JSON__", _json_for_script(settings))
            .replace("__PLAYGROUND_CONFIG_JSON__", _json_for_script(config))
        )
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    async def playground_config(_request: Request) -> JSONResponse:
        return JSONResponse(build_config(), headers={"Cache-Control": "no-store"})

    async def playground_list_fontsets(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "default": DEFAULT_FONTSET_ID,
                "fontsets": list_fontsets(),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def playground_fontset_yaml(request: Request) -> JSONResponse:
        try:
            body = await _read_json_object(request, max_bytes=_MAX_FONTSET_BODY_BYTES)
        except _BodyTooLargeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=413)
        except _InvalidJsonBodyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        raw_fontset = body.get("fontset")
        if not isinstance(raw_fontset, dict):
            return JSONResponse({"error": '"fontset" must be a JSON object'}, status_code=400)

        serialized = json.dumps(raw_fontset)
        if len(serialized.encode("utf-8")) > FONTSET_MAX_BYTES:
            return JSONResponse(
                {"error": f"fontset file exceeds maximum size ({FONTSET_MAX_BYTES} bytes)"},
                status_code=413,
            )
        model, errors = validate_fontset_text(serialized, allow_loopback=allow_loopback)
        if model is None:
            return JSONResponse(
                {
                    "error": errors[0] if errors else "Invalid fontset definition.",
                    "errors": errors,
                },
                status_code=422,
            )
        return JSONResponse(
            {
                "yaml": dump_fontset_yaml(model),
                "fontset": model.model_dump(mode="json"),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def playground_fontset_import(request: Request) -> JSONResponse:
        try:
            body = await _read_json_object(request, max_bytes=_MAX_FONTSET_BODY_BYTES)
        except _BodyTooLargeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=413)
        except _InvalidJsonBodyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        raw_text = body.get("text")
        if not isinstance(raw_text, str):
            return JSONResponse({"error": '"text" must be a string'}, status_code=400)
        if len(raw_text.encode("utf-8")) > FONTSET_MAX_BYTES:
            return JSONResponse(
                {"error": f"fontset file exceeds maximum size ({FONTSET_MAX_BYTES} bytes)"},
                status_code=413,
            )

        model, errors = validate_fontset_text(raw_text, allow_loopback=allow_loopback)
        if model is None:
            return JSONResponse(
                {
                    "error": errors[0] if errors else "Invalid fontset document.",
                    "errors": errors,
                },
                status_code=422,
            )
        return JSONResponse(
            {"fontset": model.model_dump(mode="json")},
            headers={"Cache-Control": "no-store"},
        )

    async def playground_save_fontset(request: Request) -> JSONResponse:
        fontset_id = str(request.path_params.get("fontset_id") or "")
        if FONTSET_ID_RE.fullmatch(fontset_id) is None:
            return JSONResponse({"error": f"invalid fontset id: {fontset_id!r}"}, status_code=400)

        try:
            body = await _read_json_object(request, max_bytes=_MAX_FONTSET_BODY_BYTES)
        except _BodyTooLargeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=413)
        except _InvalidJsonBodyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        raw_fontset = body.get("fontset")
        if not isinstance(raw_fontset, dict):
            return JSONResponse({"error": '"fontset" must be a JSON object'}, status_code=400)

        raw_pull = body.get("pull", True)
        if not isinstance(raw_pull, bool):
            return JSONResponse({"error": '"pull" must be a boolean'}, status_code=400)
        raw_force = body.get("force", False)
        if not isinstance(raw_force, bool):
            return JSONResponse({"error": '"force" must be a boolean'}, status_code=400)

        serialized = json.dumps(raw_fontset)
        if len(serialized.encode("utf-8")) > FONTSET_MAX_BYTES:
            return JSONResponse(
                {"error": f"fontset file exceeds maximum size ({FONTSET_MAX_BYTES} bytes)"},
                status_code=413,
            )
        model, errors = validate_fontset_text(serialized, allow_loopback=allow_loopback)
        if model is None:
            return JSONResponse(
                {
                    "error": errors[0] if errors else "Invalid fontset definition.",
                    "errors": errors,
                },
                status_code=422,
            )
        if model.id != fontset_id:
            msg = f"id: body declares {model.id!r} but URL targets {fontset_id!r}"
            return JSONResponse({"error": msg, "errors": [msg]}, status_code=422)

        yaml_text = dump_fontset_yaml(model)
        pull_res: PullResult | None = None
        if raw_pull or model.delivery == "system":
            try:
                pull_res = await asyncio.to_thread(
                    pull_fontset,
                    model,
                    cache_root=resolved_cache,
                    source_yaml_text=yaml_text,
                    materialize_installed=True,
                    overwrite_installed=True,
                    force=raw_force,
                    allow_loopback=allow_loopback,
                )
            except (FontDownloadError, PrivateStorageError) as exc:
                return JSONResponse(
                    {
                        "error": "Could not download font files for this fontset.",
                        "detail": str(exc),
                    },
                    status_code=502,
                )
        else:
            try:
                await asyncio.to_thread(
                    _save_installed_yaml_only,
                    resolved_cache,
                    fontset_id,
                    yaml_text,
                )
            except (OSError, PrivateStorageError) as exc:
                return JSONResponse(
                    {
                        "error": "Could not save fontset definition to cache.",
                        "detail": str(exc),
                    },
                    status_code=500,
                )

        entries = registry.list_entries()
        entry = next((item for item in entries if item.id == fontset_id), None)
        return JSONResponse(
            {
                "yaml": yaml_text,
                "pulled": _pull_result_dict(pull_res) if pull_res is not None else None,
                "entry": entry.to_api_dict() if entry is not None else None,
                "fontsets": [item.to_api_dict() for item in entries],
            },
            headers={"Cache-Control": "no-store"},
        )

    async def playground_delete_fontset(request: Request) -> JSONResponse:
        fontset_id = str(request.path_params.get("fontset_id") or "")
        if FONTSET_ID_RE.fullmatch(fontset_id) is None:
            return JSONResponse({"error": f"invalid fontset id: {fontset_id!r}"}, status_code=400)

        removed = await asyncio.to_thread(
            remove_fontset,
            fontset_id,
            cache_root=resolved_cache,
        )
        return JSONResponse(
            {
                "removed": _remove_result_dict(removed),
                "fontsets": list_fontsets(),
            },
            headers={"Cache-Control": "no-store"},
        )

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncGenerator[Mapping[str, Any]]:
        async with server.app.router.lifespan_context(server.app) as state:
            yield state if state is not None else {}

    return Starlette(
        routes=[
            Route("/", playground_index, methods=["GET"]),
            Route("/playground/api/config", playground_config, methods=["GET"]),
            Route("/playground/api/fontsets", playground_list_fontsets, methods=["GET"]),
            Route("/playground/api/fontsets/yaml", playground_fontset_yaml, methods=["POST"]),
            Route("/playground/api/fontsets/import", playground_fontset_import, methods=["POST"]),
            Route(
                "/playground/api/fontsets/{fontset_id}",
                playground_save_fontset,
                methods=["POST"],
            ),
            Route(
                "/playground/api/fontsets/{fontset_id}",
                playground_delete_fontset,
                methods=["DELETE"],
            ),
            Mount(
                "/playground/assets",
                app=StaticFiles(directory=ASSETS_DIR),
                name="playground-assets",
            ),
            Mount("/", app=server.app),
        ],
        lifespan=lifespan,
    )
