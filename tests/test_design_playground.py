"""Tests for the dev-only Design System Playground Starlette host."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, cast

from devtools.design_playground.fonts import build_catalog
from devtools.design_playground.server import REPO_ROOT, create_playground_app
from metabrowser.cli.asgi_client import InProcessClient


def test_playground_catalog_declares_all_required_roles_and_monospace_candidates() -> None:
    catalog = build_catalog()
    mono_ids = {item["id"] for item in catalog["mono"]}
    assert {
        "platform-mono",
        "planetaire-mono",
        "source-code-pro",
        "google-sans-code",
        "commit-mono",
        "ibm-plex-mono",
        "geist-mono",
        "jetbrains-mono",
        "fira-code",
    }.issubset(mono_ids)
    assert all(item["step"] == 10 for item in catalog["weights"])
    # Initial load must never pull Google Fonts automatically.
    assert catalog["sans"][0]["google_css"] is None
    assert catalog["serif"][0]["google_css"] is None
    assert catalog["mono"][0]["google_css"] is None


def test_playground_asgi_serves_shell_assets_and_real_metabrowser_routes() -> None:
    app = create_playground_app(REPO_ROOT)

    async def exercise() -> None:
        async with InProcessClient(cast(Any, app), label="design-playground") as client:
            index = await client.get("/")
            assert index.status_code == 200
            html = index.text()
            assert "Design System Playground" in html
            # No external stylesheet <link> on initial load; Google Fonts load strictly on demand.
            assert 'href="https://fonts.googleapis.com' not in html
            assert "/static/styles.css" in html
            assert "/plugin-static/diff/styles.css" in html
            assert "/kpress-static/" in html

            config_resp = await client.get("/playground/api/config")
            assert config_resp.status_code == 200
            payload = config_resp.json()
            assert payload["repo_name"] == REPO_ROOT.name
            assert any(doc["path"] == "docs/design-system.md" for doc in payload["docs"])

            for asset in (
                "/playground/assets/playground.css",
                "/playground/assets/tuner.js",
                "/playground/assets/tabs.js",
                "/static/styles.css",
                "/plugin-static/diff/styles.css",
            ):
                resp = await client.get(asset)
                assert resp.status_code == 200, asset
                assert len(resp.body) > 0, asset

            doc_resp = await client.get("/api/kpress/render?path=README.md&view=document")
            assert doc_resp.status_code == 200
            rendered = doc_resp.json()
            assert "<h1" in rendered["html"]

    asyncio.run(exercise())


def test_playground_handles_non_git_folder_cleanly(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_text("# Notes\n\nPlain folder check.\n", encoding="utf-8")
    app = create_playground_app(tmp_path)

    async def exercise() -> None:
        async with InProcessClient(cast(Any, app), label="design-playground-plain") as client:
            config_resp = await client.get("/playground/api/config")
            assert config_resp.status_code == 200
            payload = config_resp.json()
            assert payload["commits"] == []
            assert payload["docs"] == [{"path": "notes.md", "label": "notes.md"}]

    asyncio.run(exercise())
