"""Starlette ASGI host for the Design System Playground.

Mounts playground routes ahead of ``metabrowser.server.app`` so every stylesheet,
KPress font face, built-in plugin bundle, and JSON API comes straight from the
live checkout with zero duplicated serving logic.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TypedDict

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from devtools.design_playground.fonts import PlaygroundCatalog, build_catalog
from metabrowser import kpress_adapter, server
from metabrowser.commit_ids import short_commit
from metabrowser.settings import client_settings_dict

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = Path(__file__).resolve().parent / "assets"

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


def create_playground_app(repo_root: Path | None = None) -> Starlette:
    """Build the Starlette ASGI app serving the playground beside ``server.app``."""

    root = (repo_root or REPO_ROOT).resolve()
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    template_path = ASSETS_DIR / "index.html"

    def build_config() -> PlaygroundConfig:
        return {
            "repo_name": root.name,
            "docs": _available_docs(root),
            "commits": _recent_commits(root),
            "catalog": build_catalog(),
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

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncGenerator[Mapping[str, Any]]:
        async with server.app.router.lifespan_context(server.app) as state:
            yield state if state is not None else {}

    return Starlette(
        routes=[
            Route("/", playground_index, methods=["GET"]),
            Route("/playground/api/config", playground_config, methods=["GET"]),
            Mount(
                "/playground/assets",
                app=StaticFiles(directory=ASSETS_DIR),
                name="playground-assets",
            ),
            Mount("/", app=server.app),
        ],
        lifespan=lifespan,
    )
