"""Publish the CLI manuals from the same Markdown readers see on GitHub."""

import json
import os
import posixpath
import re
import subprocess
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from html import escape, unescape
from itertools import pairwise
from pathlib import Path
from typing import cast
from urllib.parse import SplitResult, quote, unquote, urlsplit

import yaml
from kpress.format import DocumentTree, parse_markdown
from markdown_it import MarkdownIt

from metabrowser.cli.help_topics import TOPICS
from metabrowser.embedded_resources import resolve_embedded_path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/jlevy/metabrowser"
REPO_INDEX_ROUTE = "repo/index.html"
REPO_INDEX_SOURCE = "index.md"
SKILL_SOURCE = "skills/metabrowser/SKILL.md"
SKILL_DIRECTORY = "skills/metabrowser"
_SKILL_SUPPORT_FILES = ("skills/metabrowser/agents/openai.yaml",)
_REPO_MAIN_PREFIX_RE = re.compile(rf"^{re.escape(REPO)}/(blob|tree)/main/(.+)$")
_GIT_LOCAL_ENV_VARS = (
    "GIT_COMMON_DIR",
    "GIT_DIR",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_WORK_TREE",
)
_EXCLUDED_MIRROR_ROOTS = frozenset(
    {".agents", ".claude", ".codex", ".git", ".tbd", ".venv", "vendor"}
)
# Measured mirror bounds (2027-01-02):
# - 700 KiB Markdown cap keeps CHANGELOG.md (623 KiB), docs/design-system.md (487 KiB,
#   100+ incoming #fragment anchors from curated manuals), and arch-parity-registry.md
#   (279 KiB) rendered in full while stubbing generated reports like
#   explorations/performance-loop/report.md (829 KiB -> 7.33 MiB HTML, 22,971 warnings).
# - 256 KiB raw cap keeps LICENSE, CLI/plugin modules, and schemas verbatim while
#   stubbing large bundles and logs; active web formats, .env files, .jsonl/.ndjson data
#   logs, and non-UTF-8 binaries are never served verbatim from /raw/.
MAX_MIRROR_MARKDOWN_BYTES = 700 * 1024
MAX_MIRROR_RAW_BYTES = 256 * 1024
_ACTIVE_RAW_EXTENSIONS = frozenset({".html", ".htm", ".svg", ".xhtml"})
_DATA_LOG_RAW_EXTENSIONS = frozenset({".jsonl", ".ndjson"})
MANUALS = {
    "README.md": "docs/quick-start.html",
    "docs/README.md": "docs/index.html",
    SKILL_SOURCE: "docs/skill.html",
    **{f"docs/{topic.filename}": f"docs/{topic.name}.html" for topic in TOPICS},
}
MANUAL_TITLE_OVERRIDES: dict[str, str] = {
    "docs/skill.html": "Agent Skill",
}
# Grouped left-rail navigation for the static /docs/ document browser.
# Every published manual route must appear here exactly once.
NAV_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Start Here",
        (
            ("Documentation Index", "docs/index.html"),
            ("Quick Start", "docs/quick-start.html"),
            ("Installation", "docs/installation.html"),
            ("The macOS App", "docs/macos.html"),
            ("Working with Agents", "docs/working-with-agents.html"),
        ),
    ),
    (
        "Agent Workflows",
        (
            ("Agent Workflows", "docs/agent-workflows.html"),
            ("Agent Skill", "docs/skill.html"),
            ("Presenting Targets", "docs/present.html"),
            ("Inspecting Data", "docs/inspect.html"),
            ("Pull Request Workflows", "docs/review-workflow.html"),
        ),
    ),
    (
        "Features and Formats",
        (
            ("CLI Reference", "docs/cli.html"),
            ("Files and Live Updates", "docs/files.html"),
            ("Git History", "docs/history.html"),
            ("Pull Requests and Stacks", "docs/pull-requests.html"),
            ("Agent Sessions", "docs/sessions.html"),
            ("Guided Reviews", "docs/guided-review.html"),
            ("Keyboard Shortcuts", "docs/keyboard.html"),
        ),
    ),
    (
        "Design and Concepts",
        (
            ("Concepts", "docs/concepts.html"),
            ("System Design Principles", "docs/design.html"),
        ),
    ),
    (
        "Plugins",
        (
            ("Plugin Quickstart", "docs/plugin-quickstart.html"),
            ("Plugin SDK Reference", "docs/plugins.html"),
        ),
    ),
)
# Concise, unique <meta name="description"> summaries for every published manual.
MANUAL_DESCRIPTIONS: dict[str, str] = {
    "docs/quick-start.html": "Install Metabrowser on macOS, Linux, or Windows and explore built-in views for files, Git history, structured data, and pull requests.",
    "docs/index.html": "Browse every Metabrowser manual: installation, macOS app, agent workflows, CLI reference, architecture, and plugins.",
    "docs/installation.html": "Install Metabrowser.app on Apple silicon macOS or install the metab CLI with uv, configure Git and gh, and add the Agent Skill.",
    "docs/concepts.html": "Understand Metabrowser roots, sources, addresses, models, views, and how the browser and CLI share one representation.",
    "docs/design.html": "Read Metabrowser’s system design, offline-first caching principles, single-surface architecture, and product trade-offs.",
    "docs/cli.html": "Reference for every metab subcommand, flag, environment variable, remote SSH tunnel option, output format, and exit code.",
    "docs/agent-workflows.html": "Guide coding agents to open targets in Metabrowser, inspect files and structured data, and author pull request review guides.",
    "docs/skill.html": "Operational Agent Skill (SKILL.md) for coding agents to open targets, inspect files and logs, and write Guided Reviews with metab.",
    "docs/present.html": "Open folders, files, GitHub URLs, diffs, and stack pages in Metabrowser.app or a web browser using metab open and metab serve.",
    "docs/inspect.html": "Query directory inventories, file rollups, Git history, tables, and plugin APIs headlessly from scripts and coding agents.",
    "docs/review-workflow.html": "Inspect pull requests, multi-PR stacks, and large diffs offline with metab, and write or refresh Guided Reviews.",
    "docs/pull-requests.html": "Browse cached GitHub pull requests, issues, diffs past GitHub.com limits, and stacked PR comparisons offline or live.",
    "docs/guided-review.html": "Specification for Guided Reviews and stacked PR guides: YAML block format, step resolution, staleness checks, and CLI parity.",
    "docs/files.html": "Explore large directories, live file-age grouping, treemaps, Markdown, JSON, YAML, CSV, JSONL, SQLite, and SoftSchema views.",
    "docs/history.html": "Navigate multi-branch Git commit history, revision comparisons, file history, and syntax-highlighted split diffs locally.",
    "docs/sessions.html": "Browse Codex, Claude Code, and Gemini agent session logs, prompts, tool calls, and live file changes inside Metabrowser.",
    "docs/working-with-agents.html": "Install the Metabrowser Agent Skill and collaborate with coding agents to inspect workspaces, logs, and pull requests.",
    "docs/macos.html": "Use Metabrowser.app on macOS: native windows, CLI discovery, setup flow, custom metab paths, and diagnostics.",
    "docs/keyboard.html": "Complete reference of Metabrowser single-key navigation, Quick Search, diff stepping, and panel keyboard shortcuts.",
    "docs/plugin-quickstart.html": "Build a custom Metabrowser view plugin in two files with HTML, JavaScript, and optional Python data handlers.",
    "docs/plugins.html": "Reference for the Metabrowser plugin manifest, window.metabrowser SDK, data hooks, table sources, and container boundaries.",
}
_SCREENSHOTS = {
    "images/screenshot-commits.jpg",
}
# KPress has already escaped code examples and normalized attributes to double quotes.
_DESTINATION = re.compile(r'(<a\b[^>]*?\shref="|<img\b[^>]*?\ssrc=")([^"]*)"')
# Match backslash escapes and inline code spans (never crossing blank lines) before
# Markdown link destinations and non-footnote reference definitions; block code and
# HTML blocks are skipped via MarkdownIt, and destinations are gated against parsed AST targets.
_MD_LINK = re.compile(
    r"(?P<escape>\\.)"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)*?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<prefix>(?<!\\)\]\([ \t\n]*|^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*(?:\n[ \t]*)?)"
    r"(?P<destination><[^<>\n]*>|(?:[^\s()<>]|\([^\s()<>]*\))+)",
    re.MULTILINE | re.DOTALL,
)


def _image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Read pixel width and height from PNG or JPEG headers without external dependencies."""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        index = 2
        sof_markers = {
            0xC0,
            0xC1,
            0xC2,
            0xC3,
            0xC5,
            0xC6,
            0xC7,
            0xC9,
            0xCA,
            0xCB,
            0xCD,
            0xCE,
            0xCF,
        }
        while index + 4 <= len(data):
            if data[index] != 0xFF:
                break
            while index < len(data) and data[index] == 0xFF:
                index += 1
            if index >= len(data):
                break
            marker = data[index]
            index += 1
            if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                continue
            if index + 2 > len(data):
                break
            length = int.from_bytes(data[index : index + 2], "big")
            if length < 2:
                break
            if marker in sof_markers and index + 7 <= len(data):
                height = int.from_bytes(data[index + 3 : index + 5], "big")
                width = int.from_bytes(data[index + 5 : index + 7], "big")
                return width, height
            index += length
    return None


def relative_href(target_route: str, directory: str) -> str:
    """Express a published route relative to ``directory``, canonicalizing ``index.html`` to ``/``."""
    href = posixpath.relpath(target_route, directory)
    if href == "index.html":
        return "./"
    if href.endswith("/index.html"):
        return href[: -len("index.html")]
    return href


def _directory_index_route(dir_rel: str, mirror_plan: "RepoMirrorPlan | None") -> str | None:
    """Return the published HTML route representing ``dir_rel``, if one exists."""
    if mirror_plan is not None and dir_rel in mirror_plan.directories:
        return mirror_plan.directories[dir_rel]
    readme_rel = f"{dir_rel}/README.md"
    if readme_rel in MANUALS:
        return MANUALS[readme_rel]
    if mirror_plan is not None:
        return mirror_plan.html_route(readme_rel)
    return None


def _repo_target_info(
    current_route: str,
    source: str | None,
    mirror_plan: "RepoMirrorPlan | None",
) -> tuple[str, bool]:
    """Return ``(repo_rel, is_dir_index)`` for a mirrored ``/repo/...`` route."""
    if current_route == REPO_INDEX_ROUTE:
        return "", True
    if source:
        if (
            mirror_plan is not None
            and source.endswith("/index.md")
            and source.removesuffix("/index.md") in mirror_plan.directories
        ):
            return source.removesuffix("/index.md"), True
        if source.endswith("/index.md") and current_route.endswith("/index.html"):
            return source.removesuffix("/index.md"), True
        return source, False
    rel = current_route.removeprefix("repo/")
    if rel.endswith("/index.html"):
        return rel.removesuffix("/index.html"), True
    return rel, False


def _nearest_repo_parent(
    repo_rel: str,
    current_route: str,
    mirror_plan: "RepoMirrorPlan | None",
) -> tuple[str, str] | None:
    """Return ``(dir_rel, route)`` for the closest mirrored ``/repo/`` ancestor directory."""
    parent = posixpath.dirname(repo_rel)
    while parent:
        route = _directory_index_route(parent, mirror_plan)
        if (
            route is not None
            and route.startswith("repo/")
            and route not in {current_route, REPO_INDEX_ROUTE}
        ):
            return parent, route
        parent = posixpath.dirname(parent)
    return None


def render_sidebar(
    current_route: str,
    *,
    source: str | None = None,
    title: str | None = None,
    mirror_plan: "RepoMirrorPlan | None" = None,
) -> str:
    """Render the left navigation rail for the static two-pane /docs/ and /repo/ browser."""
    nav_routes = [route for _, items in NAV_GROUPS for _, route in items]
    if set(nav_routes) != set(MANUALS.values()) or len(nav_routes) != len(MANUALS):
        raise ValueError("NAV_GROUPS must cover every published manual route exactly once")
    directory = posixpath.dirname(current_route)
    groups: list[str] = []
    for group_title, items in NAV_GROUPS:
        links: list[str] = []
        for label, route in items:
            href = relative_href(route, directory)
            active = route == current_route
            cls = "mb-doc-nav-item active" if active else "mb-doc-nav-item"
            current = ' aria-current="page"' if active else ""
            links.append(f'<a class="{cls}" href="{escape(href)}"{current}>{escape(label)}</a>')
        groups.append(
            f'<div class="mb-doc-nav-group">'
            f'<div class="mb-doc-nav-title">{escape(group_title)}</div>'
            f"{''.join(links)}"
            f"</div>"
        )
    if current_route.startswith("repo/"):
        repo_links: list[str] = []
        if current_route == REPO_INDEX_ROUTE:
            index_href = relative_href(REPO_INDEX_ROUTE, directory)
            repo_links.append(
                f'<a class="mb-doc-nav-item active" href="{escape(index_href)}" '
                'aria-current="page">Repository Mirror</a>'
            )
        else:
            index_href = relative_href(REPO_INDEX_ROUTE, directory)
            repo_links.append(
                f'<a class="mb-doc-nav-item" href="{escape(index_href)}">Repository Mirror</a>'
            )
            repo_rel, is_dir_index = _repo_target_info(current_route, source, mirror_plan)
            nearest_parent = _nearest_repo_parent(repo_rel, current_route, mirror_plan)
            if nearest_parent is not None:
                parent_rel, parent_route = nearest_parent
                parent_href = relative_href(parent_route, directory)
                repo_links.append(
                    f'<a class="mb-doc-nav-item mb-doc-nav-item-parent" '
                    f'href="{escape(parent_href)}">{escape(parent_rel)}/</a>'
                )
            path_label = f"{repo_rel}/" if is_dir_index and repo_rel else repo_rel
            clean_title = (title or "").strip().strip("`") or path_label or current_route
            active_href = relative_href(current_route, directory)
            if path_label and clean_title != path_label:
                inner = (
                    f'<span class="mb-doc-nav-label">{escape(clean_title)}</span>'
                    f'<span class="mb-doc-nav-path">{escape(path_label)}</span>'
                )
            else:
                inner = (
                    f'<span class="mb-doc-nav-label mb-doc-nav-label-mono">'
                    f"{escape(clean_title)}</span>"
                )
            repo_links.append(
                f'<a class="mb-doc-nav-item mb-doc-nav-item-repo active" '
                f'href="{escape(active_href)}" aria-current="page">{inner}</a>'
            )
        groups.append(
            '<div class="mb-doc-nav-group mb-doc-nav-group-repo">'
            '<div class="mb-doc-nav-title">Repository</div>'
            f"{''.join(repo_links)}"
            "</div>"
        )
    return (
        '<aside class="mb-doc-sidebar" id="doc-sidebar" aria-label="Manuals">'
        f"{''.join(groups)}"
        "</aside>"
        '<div class="mb-doc-backdrop" id="doc-backdrop" hidden></div>'
    )


def render_repo_breadcrumb(
    current_route: str,
    source: str,
    *,
    mirror_plan: "RepoMirrorPlan | None" = None,
) -> str:
    """Render a clickable hierarchy breadcrumb above mirrored ``/repo/...`` articles."""
    if not current_route.startswith("repo/"):
        return ""
    directory = posixpath.dirname(current_route)
    docs_href = relative_href(MANUALS["docs/README.md"], directory)
    items: list[str] = [f'<li><a href="{escape(docs_href)}">Docs</a></li>']
    if current_route == REPO_INDEX_ROUTE:
        items.append(
            '<li aria-current="page"><span class="mb-doc-breadcrumb-current">Repository</span></li>'
        )
    else:
        repo_href = relative_href(REPO_INDEX_ROUTE, directory)
        items.append(f'<li><a href="{escape(repo_href)}">Repository</a></li>')
        repo_rel, is_dir_index = _repo_target_info(current_route, source, mirror_plan)
        parts = [part for part in repo_rel.split("/") if part]
        for idx, segment in enumerate(parts[:-1], start=1):
            dir_prefix = "/".join(parts[:idx])
            dir_route = _directory_index_route(dir_prefix, mirror_plan)
            if dir_route is not None and dir_route != current_route:
                seg_href = relative_href(dir_route, directory)
                items.append(f'<li><a href="{escape(seg_href)}">{escape(segment)}</a></li>')
            else:
                items.append(
                    f'<li><span class="mb-doc-breadcrumb-segment">{escape(segment)}</span></li>'
                )
        if parts:
            leaf = f"{parts[-1]}/" if is_dir_index else parts[-1]
            items.append(
                f'<li aria-current="page"><span class="mb-doc-breadcrumb-current">'
                f"{escape(leaf)}</span></li>"
            )
    return (
        '<nav class="mb-doc-breadcrumb kpress-no-print" aria-label="Breadcrumb">'
        f'<ol class="mb-doc-breadcrumb-list">{"".join(items)}</ol>'
        "</nav>"
    )


def readme_sections(markdown: str) -> dict[str, str]:
    """Keep the README's Markdown intact, omitting its embedded release demo."""
    lines = markdown.splitlines(keepends=True)
    tokens = MarkdownIt().parse(markdown)
    wanted = ("Quick Start", "What It’s Built For", "Built-In Views", "Scale", "Security")
    # Only real top-level headings and the demo marker end a section.
    # A heading or an HTML comment inside a fenced example is literal text.
    boundaries: list[tuple[int, str]] = []
    for index, token in enumerate(tokens):
        if token.level or not token.map:
            continue
        start = token.map[0]
        if token.type == "html_block" and token.content.startswith(
            "<!-- vidtk:metabrowser-demo -->"
        ):
            boundaries.append((start, ""))
        elif token.type == "heading_open":
            if token.tag in {"h1", "h2"}:
                boundaries.append((start, tokens[index + 1].content))
            # Quick Start becomes the page title. Promote its subheadings too.
            if boundaries and boundaries[-1][1] == "Quick Start":
                lines[start] = lines[start].removeprefix("#")
    boundaries.append((len(lines), ""))
    sections: dict[str, str] = {}
    for (start, title), (end, _) in pairwise(boundaries):
        if title in wanted:
            if title in sections:
                raise ValueError(f"Duplicate README section: {title}")
            sections[title] = "".join(lines[start:end]).strip()
    missing = [title for title in wanted if title not in sections]
    if missing:
        raise ValueError(f"Missing README manual sections: {', '.join(missing)}")
    return {title: sections[title] for title in wanted}


@dataclass(frozen=True)
class QuickStart:
    dmg: str
    macos: str
    version: str
    command: str


@dataclass(frozen=True)
class FeatureCard:
    title: str
    body_html: str


@dataclass(frozen=True)
class PublishedMacOSRelease:
    """The promoted downloadable macOS release and the CLI version it requires."""

    version: str
    minimum_cli: str


PUBLISHED_RELEASE_PATH = Path("apps/macos/PUBLISHED_RELEASE.json")


def _reject_image(_name: str, _data: bytes) -> str:
    raise ValueError("Unexpected image in README homepage section")


def _unwrap_single_paragraph(html: str) -> str:
    stripped = html.strip()
    if stripped.startswith("<p>") and stripped.endswith("</p>") and stripped.count("<p>") == 1:
        return stripped[3:-4]
    return stripped


def _extract_h2_section(markdown: str, heading: str) -> str:
    """Return the raw Markdown body under one top-level ``## <heading>`` section."""
    lines = markdown.splitlines(keepends=True)
    tokens = MarkdownIt().parse(markdown)
    boundaries: list[tuple[int, str]] = []
    for index, token in enumerate(tokens):
        if token.level or not token.map:
            continue
        if token.type == "heading_open" and token.tag in {"h1", "h2"}:
            boundaries.append((token.map[0], tokens[index + 1].content))
    boundaries.append((len(lines), ""))
    matches = [
        "".join(lines[start:end]).strip()
        for (start, title), (end, _) in pairwise(boundaries)
        if title == heading
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one README section titled {heading!r}, found {len(matches)}")
    return matches[0]


def readme_intro_paragraphs(markdown: str) -> tuple[str, ...]:
    """Extract the opening orientation paragraphs before ``## Quick Start`` as raw Markdown."""
    tokens = MarkdownIt().parse(markdown)
    paragraphs: list[str] = []
    for index, token in enumerate(tokens):
        if token.level:
            continue
        if token.type == "heading_open" and token.tag == "h2":
            break
        if token.type == "paragraph_open":
            paragraphs.append(tokens[index + 1].content.strip())
    if not paragraphs:
        raise ValueError(
            "Expected opening orientation paragraphs in README.md before ## Quick Start"
        )
    return tuple(paragraphs)


def readme_intro_html(
    markdown: str,
    save_image: Callable[[str, bytes], str] | None = None,
    *,
    mirror_plan: "RepoMirrorPlan | None" = None,
) -> str:
    """Parse the opening orientation paragraphs before ``## Quick Start`` for index.html."""
    paragraphs = readme_intro_paragraphs(markdown)
    tree = parse_markdown("\n\n".join(paragraphs), title="", trust_mode="sanitized")
    rewritten = rewrite(
        tree,
        "README.md",
        _reject_image if save_image is None else save_image,
        target_route="index.html",
        mirror_plan=mirror_plan,
    )
    return rewritten.html.strip()


def readme_intro_markdown(
    markdown: str,
    save_image: Callable[[str, bytes], str] | None = None,
    *,
    mirror_plan: "RepoMirrorPlan | None" = None,
) -> str:
    """Return the README opening orientation paragraphs with links rewritten for index.md."""
    paragraphs = readme_intro_paragraphs(markdown)
    return rewrite_markdown(
        "\n\n".join(paragraphs),
        "README.md",
        _reject_image if save_image is None else save_image,
        target_route="index.html",
        mirror_plan=mirror_plan,
    ).strip()


def readme_feature_bullets(markdown: str) -> tuple[tuple[str, str], ...]:
    """Extract ``## What It’s Built For`` bullets as ``(title, body_markdown)`` pairs."""
    section = _extract_h2_section(markdown, "What It’s Built For")
    tokens = MarkdownIt().parse(section)
    bullets: list[tuple[str, str]] = []
    in_list = False
    list_depth = 0
    for index, token in enumerate(tokens):
        if token.type == "bullet_list_open":
            list_depth += 1
            if list_depth == 1:
                in_list = True
        elif token.type == "bullet_list_close":
            if list_depth == 1:
                in_list = False
                break
            list_depth -= 1
        elif in_list and list_depth == 1 and token.type == "list_item_open":
            inlines: list[str] = []
            cursor = index + 1
            item_depth = 1
            while cursor < len(tokens) and item_depth > 0:
                item_token = tokens[cursor]
                if item_token.type == "list_item_open":
                    item_depth += 1
                elif item_token.type == "list_item_close":
                    item_depth -= 1
                elif item_token.type in {"bullet_list_open", "ordered_list_open"}:
                    raise ValueError(
                        "Nested lists are not supported inside README What It’s Built For bullets"
                    )
                elif item_token.type == "inline":
                    inlines.append(item_token.content.strip())
                cursor += 1
            if not inlines:
                raise ValueError("Empty bullet in README What It’s Built For")
            if len(inlines) != 1:
                raise ValueError(
                    "Expected a single paragraph per bullet in README What It’s Built For"
                )
            inline_content = inlines[0]
            match = re.match(r"^\*\*(.+?)\*\*\s+(.*)$", inline_content, flags=re.DOTALL)
            if match is None:
                raise ValueError(
                    f"Expected '**Title.** Body' bullet in What It’s Built For: {inline_content!r}"
                )
            title = match.group(1).strip().rstrip(".")
            body_md = match.group(2).strip()
            bullets.append((title, body_md))
    if not bullets:
        raise ValueError("No feature bullets found under README What It’s Built For")
    return tuple(bullets)


def readme_feature_cards(
    markdown: str,
    save_image: Callable[[str, bytes], str] | None = None,
    *,
    mirror_plan: "RepoMirrorPlan | None" = None,
) -> tuple[FeatureCard, ...]:
    """Parse ``## What It’s Built For`` bullets into homepage cards with rewritten links."""
    image_handler = _reject_image if save_image is None else save_image
    cards: list[FeatureCard] = []
    for title, body_md in readme_feature_bullets(markdown):
        tree = parse_markdown(body_md, title="", trust_mode="sanitized")
        rewritten = rewrite(
            tree,
            "README.md",
            image_handler,
            target_route="index.html",
            mirror_plan=mirror_plan,
        )
        cards.append(FeatureCard(title=title, body_html=_unwrap_single_paragraph(rewritten.html)))
    return tuple(cards)


def readme_built_for_note_markdown(markdown: str) -> str:
    """Return the raw trailing note paragraph under ``## What It’s Built For`` if present."""
    section = _extract_h2_section(markdown, "What It’s Built For")
    tokens = MarkdownIt().parse(section)
    saw_list_close = False
    paragraphs: list[str] = []
    for index, token in enumerate(tokens):
        if token.level:
            continue
        if token.type == "bullet_list_close":
            saw_list_close = True
        elif saw_list_close and token.type == "paragraph_open":
            paragraphs.append(tokens[index + 1].content.strip())
    if not paragraphs:
        return ""
    if len(paragraphs) > 1:
        raise ValueError(
            "Expected at most one trailing note paragraph under README What It’s Built For, "
            f"found {len(paragraphs)}"
        )
    return paragraphs[0]


def readme_built_for_note_html(
    markdown: str,
    save_image: Callable[[str, bytes], str] | None = None,
    *,
    mirror_plan: "RepoMirrorPlan | None" = None,
) -> str:
    """Return the trailing note paragraph under ``## What It’s Built For`` if present."""
    note = readme_built_for_note_markdown(markdown)
    if not note:
        return ""
    tree = parse_markdown(note, title="", trust_mode="sanitized")
    rewritten = rewrite(
        tree,
        "README.md",
        _reject_image if save_image is None else save_image,
        target_route="index.html",
        mirror_plan=mirror_plan,
    )
    return _unwrap_single_paragraph(rewritten.html)


def published_macos_release(root: Path | None = None) -> PublishedMacOSRelease:
    """Read the promoted macOS app release record from ``apps/macos/PUBLISHED_RELEASE.json``."""
    base = ROOT if root is None else root
    raw: object = json.loads((base / PUBLISHED_RELEASE_PATH).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{PUBLISHED_RELEASE_PATH} must contain a JSON object")
    mapping = cast(dict[str, object], raw)
    version = mapping.get("version")
    minimum_cli = mapping.get("minimum_cli")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version.strip()):
        raise ValueError(f"Invalid published macOS app version: {version!r}")
    if not isinstance(minimum_cli, str) or not re.fullmatch(r"\d+\.\d+\.\d+", minimum_cli.strip()):
        raise ValueError(f"Invalid published macOS minimum_cli: {minimum_cli!r}")
    return PublishedMacOSRelease(version=version.strip(), minimum_cli=minimum_cli.strip())


def published_macos_version(root: Path | None = None) -> str:
    """Read the latest published macOS app version from ``apps/macos/PUBLISHED_RELEASE.json``."""
    return published_macos_release(root).version


def quick_start(
    readme: str,
    installation: str,
    macos_version: str | None = None,
) -> QuickStart:
    """Build homepage quick-start targets from the published macOS version and shared manuals."""
    commands: list[str] = []
    for block in MarkdownIt().parse(readme):
        if block.type == "fence" and block.content.startswith("uvx "):
            commands.append(block.content.strip())

    if len(commands) != 1 or not re.fullmatch(r"uvx metabrowser@[\w.-]+ open \.", commands[0]):
        raise ValueError("Expected a single uvx open command for the current folder in Quick Start")
    version = (published_macos_version() if macos_version is None else macos_version).strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"Invalid published macOS app version: {version!r}")
    tag = f"macos-v{version}"
    image = f"Metabrowser-{version}-arm64.dmg"
    minimum = re.search(r"macOS (\d+) or later", readme)
    # Match complete literals. The separate example for ./path/to/directory
    # starts with the same command as the current-folder example.
    guide = " ".join(installation.split())
    if not minimum or not all(item in guide for item in (minimum[0], f"`{commands[0]}`")):
        raise ValueError("The installation guide and README Quick Start must agree")
    return QuickStart(
        dmg=f"{REPO}/releases/download/{tag}/{image}",
        macos=minimum[1],
        version=version,
        command=commands[0].removesuffix(" ."),
    )


def split_yaml_frontmatter(markdown: str) -> tuple[str, str]:
    """Split a leading YAML frontmatter block from its Markdown body, preserving raw bytes."""
    if not markdown.startswith("---\n"):
        return "", markdown
    match = re.search(r"\n---(?:\n|$)", markdown[4:])
    if match is None:
        return "", markdown
    split_at = 4 + match.end()
    return markdown[:split_at], markdown[split_at:]


def strip_yaml_frontmatter(markdown: str) -> str:
    """Return the Markdown body without a leading YAML frontmatter block."""
    _, body = split_yaml_frontmatter(markdown)
    return body.lstrip("\n")


def extract_markdown_title(markdown: str, *, fallback: str) -> str:
    """Derive a clean page title from frontmatter, first H1 heading, or fallback path."""
    front, body = split_yaml_frontmatter(markdown)
    if front:
        raw_yaml = front[4 : front.rfind("\n---")]
        try:
            parsed = yaml.safe_load(raw_yaml)
        except yaml.YAMLError:
            parsed = None
        if isinstance(parsed, dict):
            fm_title = cast(dict[object, object], parsed).get("title")
            if isinstance(fm_title, str) and fm_title.strip():
                return fm_title.strip().rstrip(".")
    in_fence = False
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not in_fence and line.startswith("# "):
            title = line.removeprefix("# ").replace("**", "").replace("*", "").strip().rstrip(".")
            if title:
                return title
    return fallback


def mirror_markdown_html_route(rel: str) -> str:
    """Published HTML route for a mirrored repository Markdown file."""
    return f"repo/{rel.removesuffix('.md')}.html"


def mirror_markdown_md_route(rel: str) -> str:
    """Published Markdown twin route for a mirrored repository Markdown file."""
    return f"repo/{rel}"


def mirror_raw_route(rel: str) -> str:
    """Published raw UTF-8 route for a mirrored non-Markdown repository file."""
    return f"raw/{rel}"


def mirror_dir_html_route(rel: str) -> str:
    """Published directory index HTML route for a mirrored repository directory."""
    return f"repo/{rel.rstrip('/')}/index.html"


def mirror_dir_md_route(rel: str) -> str:
    """Published directory index Markdown route for a mirrored repository directory."""
    return f"repo/{rel.rstrip('/')}/index.md"


def mirror_stub_html_route(rel: str) -> str:
    """Published HTML route for a stubbed (oversized/non-raw) repository target."""
    if rel.endswith(".md"):
        return mirror_markdown_html_route(rel)
    return f"repo/{rel}.html"


def mirror_stub_md_route(rel: str) -> str:
    """Published Markdown twin route for a stubbed repository target."""
    if rel.endswith(".md"):
        return mirror_markdown_md_route(rel)
    return f"repo/{rel}.md"


@dataclass(frozen=True)
class StubMirror:
    """Metadata for a repository target published as a compact stub page instead of verbatim."""

    html_route: str
    md_route: str
    size_bytes: int
    reason: str


def _raw_mirror_block_reason(root: Path, rel: str, size_bytes: int) -> str | None:
    """Return a concise stub reason when ``rel`` must not be served verbatim under ``/raw/``."""
    name = Path(rel).name.lower()
    suffix = Path(rel).suffix.lower()
    if suffix in _ACTIVE_RAW_EXTENSIONS:
        return "Active web formats (.html, .htm, .svg, .xhtml) are not served verbatim from /raw/."
    if suffix == ".env" or name == ".env" or name.startswith(".env.") or name.endswith(".env"):
        return "Environment files (.env) are not served verbatim from /raw/."
    if suffix in _DATA_LOG_RAW_EXTENSIONS:
        return "Line-delimited data logs (.jsonl, .ndjson) are not mirrored verbatim."
    if size_bytes > MAX_MIRROR_RAW_BYTES:
        return (
            f"File exceeds the {MAX_MIRROR_RAW_BYTES // 1024} KiB static raw mirror limit "
            f"({size_bytes:,} bytes)."
        )
    try:
        (root / rel).read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return "Binary or non-UTF-8 files are not served verbatim from /raw/."
    return None


@lru_cache(maxsize=4)
def tracked_repo_files(root: Path = ROOT) -> frozenset[str]:
    """Return regular checked-in repository paths via ``git ls-files`` (fail-closed)."""
    env = os.environ.copy()
    for name in _GIT_LOCAL_ENV_VARS:
        env.pop(name, None)
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if result.returncode != 0:
        raise ValueError(f"Could not enumerate checked-in files via git ls-files in {root}")
    root_resolved = root.resolve()
    tracked: set[str] = set()
    for rel in result.stdout.split("\0"):
        if not rel:
            continue
        parts = Path(rel).parts
        if not parts or parts[0] in _EXCLUDED_MIRROR_ROOTS:
            continue
        candidate = root / rel
        if candidate.is_symlink() or not candidate.is_file():
            continue
        if candidate.resolve() != root_resolved / rel:
            continue
        tracked.add(rel)
    return frozenset(tracked)


@dataclass(frozen=True)
class RepoMirrorPlan:
    """Transitively collected checked-in repository targets published on the static site."""

    markdown_files: dict[str, str]
    raw_files: dict[str, str]
    stub_files: dict[str, StubMirror]
    directories: dict[str, str]
    tracked: frozenset[str]
    tracked_dirs: frozenset[str]

    def html_route(self, rel: str) -> str | None:
        if rel == "website/index.md":
            return "index.html"
        if rel in MANUALS:
            return MANUALS[rel]
        if rel in self.markdown_files:
            return self.markdown_files[rel]
        if rel in self.raw_files:
            return self.raw_files[rel]
        if rel in self.stub_files:
            return self.stub_files[rel].html_route
        if rel in self.directories:
            return self.directories[rel]
        return None

    def markdown_route(self, rel: str) -> str | None:
        if rel == "website/index.md":
            return "index.md"
        if rel in MANUALS:
            return Path(MANUALS[rel]).with_suffix(".md").as_posix()
        if rel in self.markdown_files:
            return mirror_markdown_md_route(rel)
        if rel in self.raw_files:
            return self.raw_files[rel]
        if rel in self.stub_files:
            return self.stub_files[rel].md_route
        if rel in self.directories:
            return mirror_dir_md_route(rel)
        return None

    def is_stub(self, rel: str) -> bool:
        return rel in self.stub_files


def _resolve_repo_target(url: SplitResult, authored: str, source: str) -> tuple[str, bool] | None:
    """Resolve a local link or ``github.com/.../(blob|tree)/main/...`` URL to ``(rel, is_dir)``."""
    if url.scheme in ("http", "https"):
        base_url = url._replace(query="", fragment="").geturl()
        match = _REPO_MAIN_PREFIX_RE.match(base_url)
        if match is None:
            return None
        kind, raw_rel = match.group(1), match.group(2)
        is_dir_hint = kind == "tree" or raw_rel.endswith("/")
        decoded = unquote(raw_rel).rstrip("/")
        rel = resolve_embedded_path(decoded, "")
        if rel is None or not rel:
            raise ValueError(f"Invalid repository link in {source}: {authored}")
        return rel, is_dir_hint
    if url.scheme or url.netloc or not url.path:
        return None
    rel = resolve_embedded_path(authored, source)
    if rel is None:
        raise ValueError(f"Invalid link in {source}: {authored}")
    return rel, url.path.endswith("/")


def _target_route_for(
    rel: str,
    *,
    is_dir_hint: bool,
    markdown: bool,
    mirror_plan: RepoMirrorPlan | None,
    source: str,
    authored: str,
) -> str:
    """Map a normalized repository path to its published site route."""
    if rel == "website/index.md":
        return "index.md" if markdown else "index.html"
    if rel in MANUALS:
        return Path(MANUALS[rel]).with_suffix(".md").as_posix() if markdown else MANUALS[rel]
    if mirror_plan is not None:
        target = mirror_plan.markdown_route(rel) if markdown else mirror_plan.html_route(rel)
        if target is None:
            raise ValueError(f"Unmirrored repository link in {source}: {authored} -> {rel}")
        return target
    if is_dir_hint:
        return mirror_dir_md_route(rel) if markdown else mirror_dir_html_route(rel)
    if rel.endswith(".md"):
        return mirror_markdown_md_route(rel) if markdown else mirror_markdown_html_route(rel)
    return mirror_raw_route(rel)


def _extract_markdown_link_hrefs(markdown: str, parser: MarkdownIt) -> list[str]:
    """Return every non-image Markdown link destination parsed from ``markdown``."""
    env: dict[str, object] = {}
    tokens = parser.parse(strip_yaml_frontmatter(markdown), env)
    hrefs: list[str] = []
    for token in tokens:
        for child in token.children or ():
            if child.type == "link_open":
                href = child.attrGet("href")
                if isinstance(href, str):
                    hrefs.append(href)
    references = env.get("references")
    if isinstance(references, dict):
        for ref in cast(dict[object, object], references).values():
            if isinstance(ref, dict):
                href = cast(dict[object, object], ref).get("href")
                if isinstance(href, str):
                    hrefs.append(href)
    return hrefs


def discover_repo_mirrors(
    seed_sources: Mapping[str, str],
    *,
    root: Path = ROOT,
    tracked: frozenset[str] | None = None,
) -> RepoMirrorPlan:
    """Collect the bounded transitive closure of checked-in repo targets linked from the site."""
    checked_in = tracked_repo_files(root) if tracked is None else tracked
    tracked_dirs_set: set[str] = set()
    for rel in checked_in:
        parent = posixpath.dirname(rel)
        while parent and parent not in tracked_dirs_set:
            tracked_dirs_set.add(parent)
            parent = posixpath.dirname(parent)
    tracked_dirs = frozenset(tracked_dirs_set)

    markdown_files: dict[str, str] = {}
    raw_files: dict[str, str] = {}
    stub_files: dict[str, StubMirror] = {}
    directories: dict[str, str] = {}

    def _classify_non_md(rel: str) -> None:
        if rel in raw_files or rel in stub_files:
            return
        size_bytes = (root / rel).stat().st_size
        reason = _raw_mirror_block_reason(root, rel, size_bytes)
        if reason is None:
            raw_files[rel] = mirror_raw_route(rel)
        else:
            stub_files[rel] = StubMirror(
                html_route=mirror_stub_html_route(rel),
                md_route=mirror_stub_md_route(rel),
                size_bytes=size_bytes,
                reason=reason,
            )

    for support_file in _SKILL_SUPPORT_FILES:
        if support_file in checked_in:
            _classify_non_md(support_file)
            parent_dir = posixpath.dirname(support_file)
            if parent_dir in tracked_dirs and parent_dir != SKILL_DIRECTORY:
                directories[parent_dir] = mirror_dir_html_route(parent_dir)

    parser = MarkdownIt("commonmark", {"html": True})
    queue: deque[tuple[str, str]] = deque(seed_sources.items())
    seen_md: set[str] = set(seed_sources)

    while queue:
        src, text = queue.popleft()
        for authored in _extract_markdown_link_hrefs(text, parser):
            url = urlsplit(authored)
            resolved = _resolve_repo_target(url, authored, src)
            if resolved is None:
                continue
            rel, _is_dir_hint = resolved
            if rel == "website/index.md" or rel in MANUALS:
                continue
            if rel in checked_in:
                if rel.endswith(".md"):
                    if rel in markdown_files or rel in stub_files:
                        continue
                    size_bytes = (root / rel).stat().st_size
                    if size_bytes > MAX_MIRROR_MARKDOWN_BYTES:
                        stub_files[rel] = StubMirror(
                            html_route=mirror_stub_html_route(rel),
                            md_route=mirror_stub_md_route(rel),
                            size_bytes=size_bytes,
                            reason=(
                                f"Markdown document exceeds the "
                                f"{MAX_MIRROR_MARKDOWN_BYTES // 1024} KiB static mirror limit "
                                f"({size_bytes:,} bytes)."
                            ),
                        )
                        continue
                    try:
                        md_text = (root / rel).read_bytes().decode("utf-8")
                    except UnicodeDecodeError:
                        stub_files[rel] = StubMirror(
                            html_route=mirror_stub_html_route(rel),
                            md_route=mirror_stub_md_route(rel),
                            size_bytes=size_bytes,
                            reason="File is not valid UTF-8 and cannot be rendered as Markdown.",
                        )
                        continue
                    markdown_files[rel] = mirror_markdown_html_route(rel)
                    if rel not in seen_md:
                        seen_md.add(rel)
                        queue.append((rel, md_text))
                else:
                    _classify_non_md(rel)
            elif rel in tracked_dirs:
                directories.setdefault(rel, mirror_dir_html_route(rel))
            else:
                raise ValueError(
                    f"Broken or untracked repository link in {src}: {authored} -> {rel}"
                )

    # Assert strict route uniqueness so a directory `foo/` and `foo/index.md` can never collide.
    published_routes: dict[str, str] = {
        "index.html": "website/index.md",
        "index.md": "website/index.md",
        REPO_INDEX_ROUTE: "repo/index.md",
        "repo/index.md": "repo/index.md",
    }

    def _claim(route: str, owner: str) -> None:
        if route in published_routes:
            raise ValueError(
                f"Published route collision on {route!r}: {published_routes[route]!r} vs {owner!r}"
            )
        published_routes[route] = owner

    for src, route in MANUALS.items():
        _claim(route, src)
        _claim(Path(route).with_suffix(".md").as_posix(), src)
    for rel, route in markdown_files.items():
        _claim(route, rel)
        _claim(mirror_markdown_md_route(rel), rel)
    for rel, route in raw_files.items():
        _claim(route, rel)
    for rel, stub in stub_files.items():
        _claim(stub.html_route, rel)
        _claim(stub.md_route, rel)
    for dir_rel, route in directories.items():
        _claim(route, f"{dir_rel}/")
        _claim(mirror_dir_md_route(dir_rel), f"{dir_rel}/")

    return RepoMirrorPlan(
        markdown_files=dict(sorted(markdown_files.items())),
        raw_files=dict(sorted(raw_files.items())),
        stub_files=dict(sorted(stub_files.items())),
        directories=dict(sorted(directories.items())),
        tracked=checked_in,
        tracked_dirs=tracked_dirs,
    )


def _format_byte_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MiB ({size_bytes:,} bytes)"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.1f} KiB ({size_bytes:,} bytes)"
    return f"{size_bytes:,} bytes"


def render_stub_markdown(rel: str, stub: StubMirror) -> str:
    """Build a compact self-hosted stub page for an oversized or non-raw repository file."""
    return (
        f"# `{rel}`\n\n"
        "This checked-in repository file is not mirrored verbatim on `metabrowser.dev`.\n\n"
        f"- **Repository path:** `{rel}`\n"
        f"- **Size:** {_format_byte_size(stub.size_bytes)}\n"
        f"- **Reason:** {stub.reason}\n\n"
        "## Read Locally in Metabrowser\n\n"
        "Open the repository directly with `metab` (or `uvx`) and press `T` to jump to "
        f"`{rel}`:\n\n"
        "```shell\n"
        f"uvx metabrowser@latest open {REPO}\n"
        "```\n\n"
        f"You can also browse the repository at [GitHub]({REPO}).\n"
    )


def render_directory_index_markdown(dir_rel: str, plan: RepoMirrorPlan) -> str:
    """Build a Markdown directory listing for a mirrored checked-in repository directory."""
    direct_subdirs = sorted(sub for sub in plan.tracked_dirs if posixpath.dirname(sub) == dir_rel)
    direct_files = sorted(rel for rel in plan.tracked if posixpath.dirname(rel) == dir_rel)
    lines: list[str] = [
        f"# `{dir_rel}/`",
        "",
        f"Checked-in files in `{dir_rel}/` from the Metabrowser repository.",
        "",
    ]
    if direct_subdirs:
        lines.extend(["## Subdirectories", ""])
        for sub in direct_subdirs:
            name = posixpath.basename(sub)
            if sub in plan.directories:
                lines.append(f"- [{name}/]({name}/)")
            else:
                lines.append(f"- `{name}/`")
        lines.append("")
    if direct_files:
        lines.extend(["## Files", ""])
        for rel in direct_files:
            name = posixpath.basename(rel)
            if plan.html_route(rel) is not None:
                lines.append(f"- [{name}]({name})")
            else:
                lines.append(f"- `{name}`")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_repo_index_markdown(plan: RepoMirrorPlan, *, root: Path = ROOT) -> str:
    """Build the ``/repo/`` root orientation page indexing mirrored repository trees."""

    def _entry_line(rel: str) -> str:
        if rel in plan.markdown_files:
            title = extract_markdown_title(
                (root / rel).read_text(encoding="utf-8"), fallback=posixpath.basename(rel)
            )
            if title and title != rel and title != posixpath.basename(rel):
                return f"- [{title}]({rel}) (`{rel}`)"
        return f"- [`{rel}`]({rel})"

    all_doc_rels = sorted({*plan.markdown_files, *plan.stub_files})
    root_docs = [rel for rel in all_doc_rels if "/" not in rel]
    top_docs = [rel for rel in all_doc_rels if rel.startswith("docs/") and rel.count("/") == 1]

    project_entries: list[str] = []
    for rel in ("docs/project/README.md", "docs/font-notes/README.md"):
        if rel in plan.markdown_files:
            project_entries.append(_entry_line(rel))
    for dir_rel in sorted(plan.directories):
        if dir_rel.startswith("docs/project/"):
            project_entries.append(f"- [`{dir_rel}/`]({dir_rel}/)")

    other_entries: list[str] = []
    for rel in (
        "apps/macos/README.md",
        "explorations/README.md",
        "explorations/performance-loop/README.md",
    ):
        if rel in plan.markdown_files:
            other_entries.append(_entry_line(rel))
    for dir_rel in sorted(plan.directories):
        if not dir_rel.startswith("docs/project/"):
            other_entries.append(f"- [`{dir_rel}/`]({dir_rel}/)")

    lines: list[str] = [
        "# Repository Mirror",
        "",
        "Browse checked-in repository documentation, architecture references, benchmarks, "
        "and project records mirrored from the Metabrowser repository. For the curated "
        "user and agent manuals, see the [Documentation Index](docs/README.md).",
        "",
    ]
    if root_docs:
        lines.extend(["## Repository Root", ""])
        lines.extend(_entry_line(rel) for rel in root_docs)
        lines.append("")
    if top_docs:
        lines.extend(["## Top-Level Documentation", ""])
        lines.extend(_entry_line(rel) for rel in top_docs)
        lines.append("")
    if project_entries:
        lines.extend(["## Architecture and Project Records", ""])
        lines.extend(project_entries)
        lines.append("")
    if other_entries:
        lines.extend(["## Other Mirrored Trees", ""])
        lines.extend(other_entries)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def rewrite(
    tree: DocumentTree,
    source: str,
    save_image: Callable[[str, bytes], str],
    *,
    target_route: str | None = None,
    mirror_plan: RepoMirrorPlan | None = None,
) -> DocumentTree:
    """Resolve links in the checkout, then express them relative to the published page."""
    if target_route is not None:
        route = target_route
    elif source in MANUALS:
        route = MANUALS[source]
    elif mirror_plan is not None and (planned := mirror_plan.html_route(source)) is not None:
        route = planned
    else:
        route = "index.html"
    directory = posixpath.dirname(route)

    def destination(match: re.Match[str]) -> str:
        prefix, value = match.groups()
        authored = unescape(value)
        url = urlsplit(authored)
        if prefix.startswith("<img"):
            path = resolve_embedded_path(authored, source)
            if path not in _SCREENSHOTS or (ROOT / path).resolve() != ROOT / path:
                raise ValueError(f"Unapproved image in {source}: {authored}")
            image = ROOT / path
            data = image.read_bytes()
            output = posixpath.relpath(save_image(image.name, data), directory)
            dims = _image_dimensions(data)
            attrs = f' width="{dims[0]}" height="{dims[1]}" decoding="async"' if dims else ""
            return f'{prefix}{escape(output)}"{attrs}'
        resolved = _resolve_repo_target(url, authored, source)
        if resolved is None:
            return match.group()
        path, is_dir_hint = resolved
        target = _target_route_for(
            path,
            is_dir_hint=is_dir_hint,
            markdown=False,
            mirror_plan=mirror_plan,
            source=source,
            authored=authored,
        )
        output = quote(relative_href(target, directory), safe="/%")
        if (path == "README.md" and url.fragment == "quick-start") or (
            mirror_plan is not None and mirror_plan.is_stub(path)
        ):
            # Quick Start is the page title; stubbed pages omit source heading anchors.
            url = url._replace(fragment="")
        rewritten = url._replace(scheme="", netloc="", path=output).geturl()
        return f'{prefix}{escape(rewritten)}"'

    return replace(tree, html=_DESTINATION.sub(destination, tree.html))


def rewrite_markdown(
    markdown: str,
    source: str,
    save_image: Callable[[str, bytes], str],
    *,
    target_route: str | None = None,
    mirror_plan: RepoMirrorPlan | None = None,
) -> str:
    """Rewrite Markdown links and images for published .md twins, leaving code untouched."""
    if target_route is not None:
        route = target_route
    elif source in MANUALS:
        route = MANUALS[source]
    elif mirror_plan is not None and (planned := mirror_plan.html_route(source)) is not None:
        route = planned
    else:
        route = "index.html"
    directory = posixpath.dirname(route)
    frontmatter, body = split_yaml_frontmatter(markdown)
    parser = MarkdownIt("commonmark", {"html": True})
    env: dict[str, object] = {}
    tokens = parser.parse(body, env)
    image_sources: set[str] = set()
    link_destinations: set[str] = set()
    for token in tokens:
        for child in token.children or ():
            if child.type == "image":
                src = child.attrGet("src")
                if isinstance(src, str):
                    image_sources.add(src)
            elif child.type == "link_open":
                href = child.attrGet("href")
                if isinstance(href, str):
                    link_destinations.add(href)
    references = env.get("references")
    if isinstance(references, dict):
        for ref in cast(dict[object, object], references).values():
            if isinstance(ref, dict):
                href = cast(dict[object, object], ref).get("href")
                if isinstance(href, str):
                    link_destinations.add(href)

    # Validate every AST-parsed image up front so unapproved images cannot bypass rewriting.
    for src in image_sources:
        img_path = resolve_embedded_path(src, source)
        if img_path not in _SCREENSHOTS or (ROOT / img_path).resolve() != ROOT / img_path:
            raise ValueError(f"Unapproved image in {source}: {src}")

    parsed_destinations = image_sources | link_destinations

    def destination(match: re.Match[str]) -> str:
        if match.group("escape") or match.group("ticks"):
            return match.group()
        raw = match.group("destination")
        angle = raw.startswith("<")
        authored = raw[1:-1] if angle else raw
        normalized = parser.normalizeLink(authored)
        if normalized not in parsed_destinations:
            return match.group()
        url = urlsplit(authored)
        if normalized in image_sources:
            path = resolve_embedded_path(authored, source)
            if path not in _SCREENSHOTS or (ROOT / path).resolve() != ROOT / path:
                raise ValueError(f"Unapproved image in {source}: {authored}")
            image = ROOT / path
            data = image.read_bytes()
            output = posixpath.relpath(save_image(image.name, data), directory)
            return match.group("prefix") + (f"<{output}>" if angle else output)
        resolved = _resolve_repo_target(url, authored, source)
        if resolved is None:
            return match.group()
        path, is_dir_hint = resolved
        md_target = _target_route_for(
            path,
            is_dir_hint=is_dir_hint,
            markdown=True,
            mirror_plan=mirror_plan,
            source=source,
            authored=authored,
        )
        output = quote(posixpath.relpath(md_target, directory), safe="/%")
        if (path == "README.md" and url.fragment == "quick-start") or (
            mirror_plan is not None and mirror_plan.is_stub(path)
        ):
            url = url._replace(fragment="")
        rewritten = url._replace(scheme="", netloc="", path=output).geturl()
        return match.group("prefix") + (f"<{rewritten}>" if angle else rewritten)

    lines = body.splitlines(keepends=True)
    parts: list[str] = []
    end = 0
    for token in tokens:
        if token.type not in {"fence", "code_block", "html_block"} or token.map is None:
            continue
        start, stop = token.map
        if start < end:
            continue
        parts.append(_MD_LINK.sub(destination, "".join(lines[end:start])))
        parts.append("".join(lines[start:stop]))
        end = stop
    parts.append(_MD_LINK.sub(destination, "".join(lines[end:])))
    return frontmatter + "".join(parts)
