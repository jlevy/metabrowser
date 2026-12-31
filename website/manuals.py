"""Publish the CLI manuals from the same Markdown readers see on GitHub."""

import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from html import escape, unescape
from itertools import pairwise
from pathlib import Path
from urllib.parse import quote, urlsplit

from kpress.format import DocumentTree
from markdown_it import MarkdownIt

from metabrowser.cli.help_topics import TOPICS
from metabrowser.embedded_resources import resolve_embedded_path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/jlevy/metabrowser"
MANUALS = {
    "README.md": "docs/quick-start.html",
    "docs/README.md": "docs/index.html",
    **{f"docs/{topic.filename}": f"docs/{topic.name}.html" for topic in TOPICS},
}
_SCREENSHOTS = {
    "images/screenshot-files.jpg",
    "images/screenshot-commits.jpg",
    "images/screenshot-pull-request.jpg",
}
# KPress has already escaped code examples and normalized attributes to double quotes.
_DESTINATION = re.compile(r'(<a\b[^>]*?\shref="|<img\b[^>]*?\ssrc=")([^"]*)"')


def readme_sections(markdown: str) -> dict[str, str]:
    """Keep the README's Markdown intact, omitting its embedded release demo."""
    lines = markdown.splitlines(keepends=True)
    tokens = MarkdownIt().parse(markdown)
    wanted = ("Quick Start", "What It’s Built For", "Built-In Views", "Scale")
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
    command: str


def quick_start(readme: str, installation: str) -> QuickStart:
    """Use the published pair in the manuals, even if the app in Git is newer."""
    commands: list[str] = []
    images: set[str] = set()
    links: set[str] = set()
    for block in MarkdownIt().parse(readme):
        if block.type == "fence" and block.content.startswith("uvx "):
            commands.append(block.content.strip())
        for child in block.children or ():
            if child.type == "link_open":
                links.add(str(child.attrGet("href")))
            if child.type == "code_inline" and child.content.endswith(".dmg"):
                images.add(child.content)

    if len(commands) != 1 or not re.fullmatch(r"uvx metabrowser@[\w.-]+ serve \.", commands[0]):
        raise ValueError(
            "Expected a single uvx browser command for the current folder in Quick Start"
        )
    image = next(iter(images)) if len(images) == 1 else ""
    release = re.fullmatch(r"Metabrowser-(\d+\.\d+\.\d+)-arm64\.dmg", image)
    if not release:
        raise ValueError("Expected one published Mac disk image in Quick Start")
    tag = f"macos-v{release[1]}"
    release_url = f"{REPO}/releases/tag/{tag}"
    if release_url not in links:
        raise ValueError("The Quick Start disk image and release link disagree")
    minimum = re.search(r"macOS (\d+) or later", readme)
    # Match complete literals. The separate example for ./path/to/directory
    # starts with the same command as the current-folder example.
    guide = " ".join(installation.split())
    if not minimum or not all(
        item in guide for item in (minimum[0], f"`{image}`", f"`{commands[0]}`", f"({release_url})")
    ):
        raise ValueError("The installation guide and README Quick Start must agree")
    return QuickStart(
        dmg=f"{REPO}/releases/download/{tag}/{image}",
        macos=minimum[1],
        command=commands[0].removesuffix(" ."),
    )


def rewrite(
    tree: DocumentTree, source: str, save_image: Callable[[str, bytes], str]
) -> DocumentTree:
    """Resolve links in the checkout, then express them relative to the published page."""
    directory = posixpath.dirname(MANUALS.get(source, "index.html"))

    def destination(match: re.Match[str]) -> str:
        prefix, value = match.groups()
        authored = unescape(value)
        url = urlsplit(authored)
        path = resolve_embedded_path(authored, source)
        if prefix.startswith("<img"):
            if path not in _SCREENSHOTS or (ROOT / path).resolve() != ROOT / path:
                raise ValueError(f"Unapproved image in {source}: {authored}")
            image = ROOT / path
            output = posixpath.relpath(save_image(image.name, image.read_bytes()), directory)
        elif url.scheme or url.netloc or not url.path:
            return match.group()
        elif path is None:
            raise ValueError(f"Invalid link in {source}: {authored}")
        elif path in MANUALS:
            output = posixpath.relpath(MANUALS[path], directory)
            if path == "README.md" and url.fragment == "quick-start":
                # Quick Start is the page title. Keep the site navigation in view.
                url = url._replace(fragment="")
        else:
            kind = "tree" if url.path.endswith("/") else "blob"
            output = f"{REPO}/{kind}/main/{quote(path, safe='/%')}"
        return f'{prefix}{escape(url._replace(path=output).geturl())}"'

    return replace(tree, html=_DESTINATION.sub(destination, tree.html))
