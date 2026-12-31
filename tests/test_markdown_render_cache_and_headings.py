"""Coverage for zero-POST Markdown heading anchors, render cache, hover warm, and nav scroll shadow."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from starlette.testclient import TestClient

from metabrowser import server
from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parent.parent
RENDER_CACHE_JS = (
    Path(__file__).resolve().parent / "dom" / "markdown-render-cache-and-headings-behavior.js"
)
HOVER_NAV_JS = Path(__file__).resolve().parent / "dom" / "hover-render-and-nav-shadow-behavior.js"


def test_markdown_render_cache_and_post_render_headings_behavior() -> None:
    require_node()
    result = subprocess.run(
        ["node", str(RENDER_CACHE_JS), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=50,
        check=False,
    )
    assert result.returncode == 0, (
        f"Markdown render cache & headings failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    assert "markdown render cache & headings OK" in result.stdout


def test_hover_markdown_warm_and_nav_scroll_shadow_behavior() -> None:
    require_node()
    result = subprocess.run(
        ["node", str(HOVER_NAV_JS), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=50,
        check=False,
    )
    assert result.returncode == 0, (
        f"Hover render & nav shadow failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    assert "hover render & nav shadow OK" in result.stdout


def test_get_kpress_render_plus_post_render_anchors_matches_obsidian_headings(
    tmp_path: Path,
) -> None:
    """Ordinary Markdown renders via GET /api/kpress/render (zero POST bytes) and
    `attachObsidianHeadingAnchors` attaches exact hierarchical Obsidian heading IDs."""
    require_node()
    source = (
        "# Title\n\n"
        "## Section\n\n"
        "### Child\n\n"
        "```markdown\n# Fenced Heading\n```\n\n"
        "Setext &amp; `Code`\n"
        "-------------------\n\n"
        "## Section\n\n"
        "# A | B\n"
    )
    doc_path = tmp_path / "doc.md"
    doc_path.write_text(source, encoding="utf-8")
    server._set_root_dir(tmp_path)
    response = TestClient(server.app).get(
        "/api/kpress/render",
        params={"path": "doc.md", "view": "rendered", "profile": "document"},
    )
    assert response.status_code == 200
    html = response.json()["html"]

    # Feed real KPress HTML headings into production attachObsidianHeadingAnchors via Node.
    script = (
        "import fs from 'node:fs';"
        "import { pathToFileURL } from 'node:url';"
        "const [modUrl, rawHtml] = process.argv.slice(1);"
        "const { attachObsidianHeadingAnchors } = await import(modUrl);"
        "const headingRe = /<h([1-6])\\b[^>]*>([\\s\\S]*?)<\\/h\\1>/gi;"
        "const stripTags = (s) => s.replace(/<[^>]*>/g, '')"
        "  .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '\"');"
        "const headings = [];"
        "const doc = { createElement: (t) => ({ tagName: t.toUpperCase(), attrs: new Map(),"
        "  setAttribute(k, v){ this.attrs.set(k, String(v)); },"
        "  getAttribute(k){ return this.attrs.get(k) ?? null; } }) };"
        "for (const m of rawHtml.matchAll(headingRe)) {"
        "  const h = { nodeType: 1, tagName: 'H' + m[1], ownerDocument: doc,"
        "    textContent: stripTags(m[2]), childNodes: [], spans: [],"
        "    prepend(...els){ this.spans.unshift(...els); } };"
        "  headings.push(h);"
        "}"
        "const root = { ownerDocument: doc, querySelector: () => null,"
        "  querySelectorAll: (sel) => sel.includes('h1') ? headings : [] };"
        "attachObsidianHeadingAnchors(root);"
        "console.log(JSON.stringify(headings.map((h) => h.spans.map((s) => s.getAttribute('id')))));"
    )
    place_url = (REPO_ROOT / "src/metabrowser/builtin_plugins/markdown/place-rendered.js").as_uri()
    run = subprocess.run(
        ["node", "--input-type=module", "-e", script, place_url, html],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert json.loads(run.stdout) == [
        ["obsidian-heading-Title"],
        ["obsidian-heading-Title#Section", "obsidian-heading-Section"],
        [
            "obsidian-heading-Title#Section#Child",
            "obsidian-heading-Section#Child",
            "obsidian-heading-Child",
        ],
        ["obsidian-heading-Title#Setext & Code", "obsidian-heading-Setext & Code"],
        [],
        ["obsidian-heading-A | B"],
    ]
