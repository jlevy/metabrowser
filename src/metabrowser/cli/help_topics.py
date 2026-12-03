"""Read the manuals from the installed package or from an editable checkout."""

from __future__ import annotations

import posixpath
import re
import sys
from dataclasses import dataclass
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import typer
from markdown_it import MarkdownIt

from metabrowser import __version__
from metabrowser.errors import CLIError


@dataclass(frozen=True)
class Topic:
    name: str
    filename: str
    description: str


TOPICS = (
    Topic("installation", "guide-installation.md", "Install the CLI, the Mac app, or the skill"),
    Topic("concepts", "metabrowser-concepts.md", "Roots, sources, addresses, models, and views"),
    Topic("design", "metabrowser-system-design.md", "Metabrowser system design and principles"),
    Topic("cli", "reference-cli.md", "Command-line modes, configuration, and exit status"),
    Topic("agent-workflows", "agent-workflows.md", "Choose an agent workflow"),
    Topic(
        "present", "agent-presenting-targets.md", "Open a page for someone in the app or a browser"
    ),
    Topic(
        "inspect", "agent-inspecting-data.md", "Inspect files, logs, and comparisons from the CLI"
    ),
    Topic(
        "review-workflow",
        "agent-pull-request-workflows.md",
        "Read changes and publish a review guide",
    ),
    Topic("pull-requests", "reference-plugin-github.md", "Pull-request and stack comparisons"),
    Topic("interface", "guide-ui-walkthrough.md", "Walk through Files, Commits, and Pulls"),
    Topic(
        "guided-review",
        "spec-guided-pull-requests.md",
        "Use and write pull-request and stack guides",
    ),
    Topic("files", "reference-files.md", "File, folder, search, and live-update views"),
    Topic("history", "reference-git-history.md", "Git revisions, history, and diffs"),
    Topic("sessions", "reference-plugin-agents.md", "Agent session and log views"),
    Topic(
        "working-with-agents",
        "guide-working-with-agents.md",
        "Ask an agent to show or inspect content",
    ),
    Topic("macos", "guide-macos-app.md", "Use the native Mac app and choose its runtime"),
    Topic("keyboard", "reference-keyboard-shortcuts.md", "Navigate and act with keyboard controls"),
    Topic("plugin-quickstart", "plugin-quickstart.md", "Build and validate a first plugin"),
    Topic("plugins", "plugin-sdk-reference.md", "Plugin manifests, browser SDK, and data hooks"),
)
_TOPIC_BY_NAME = {topic.name: topic for topic in TOPICS}
_BUNDLED_DOCS = {f"docs/{topic.filename}" for topic in TOPICS}

# Keep the rest of the Markdown as written. Code spans win before ordinary
# inline destinations and link definitions, and parsed code blocks are skipped.
_LINK = re.compile(
    r"(?<!`)(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<prefix>(?<!\\)\]\([ \t\n]*|^ {0,3}\[[^\]\n]+\]:[ \t]*(?:\n[ \t]*)?)"
    r"(?P<destination><[^<>\n]*>|[^\s()<>]+)",
    re.MULTILINE | re.DOTALL,
)


def _source_ref(version: str) -> str:
    if re.fullmatch(r"\d+\.\d+\.\d+", version):
        return f"v{version}"
    development = re.fullmatch(r"\d+\.\d+\.\d+\.dev\d+\+([0-9a-f]{7,64})", version)
    return development.group(1) if development else "main"


def _docs_root() -> tuple[Traversable, str]:
    package = files("metabrowser")
    bundled = package.joinpath("docs")
    if bundled.is_dir():
        return bundled, _source_ref(__version__)

    if isinstance(package, Path) and package.parent.name == "src":
        # Hatch's editable install points to src/ and does not copy build resources.
        return package.parent.parent / "docs", "main"
    return bundled, "main"


def _read_topic(directory: Traversable, topic: Topic) -> str:
    try:
        return directory.joinpath(topic.filename).read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CLIError(f"missing manual for {topic.name!r}; reinstall Metabrowser") from exc


def _size(markdown: str) -> str:
    words = len(markdown.split())
    return f"~{words / 1000:.1f}k words" if words >= 1000 else f"~{words} words"


def _link_destination(destination: str, *, ref: str, terminal: bool, image: bool) -> str:
    target = urlsplit(destination)
    if not target.path or target.scheme or target.netloc or target.path.startswith("/"):
        return destination
    path = posixpath.normpath(posixpath.join("docs", target.path))
    if path in _BUNDLED_DOCS and not terminal:
        return destination
    path = quote(path, safe="/%")
    if image:
        return urlunsplit(
            (
                "https",
                "raw.githubusercontent.com",
                f"/jlevy/metabrowser/{ref}/{path}",
                target.query,
                target.fragment,
            )
        )
    kind = "tree" if target.path.endswith("/") else "blob"
    return urlunsplit(
        (
            "https",
            "github.com",
            f"/jlevy/metabrowser/{kind}/{ref}/{path}",
            target.query,
            target.fragment,
        )
    )


def _manual_links(markdown: str, *, ref: str, terminal: bool) -> str:
    """Point repo-only links to GitHub and leave code examples and anchors intact."""

    parser = MarkdownIt("js-default")
    tokens = parser.parse(markdown)
    image_sources = {
        child.attrGet("src")
        for token in tokens
        for child in token.children or ()
        if child.type == "image"
    }

    def rebase(match: re.Match[str]) -> str:
        if match.group("ticks"):
            return match.group()
        raw = match.group("destination")
        angle = raw.startswith("<")
        target = raw[1:-1] if angle else raw
        destination = _link_destination(
            target, ref=ref, terminal=terminal, image=parser.normalizeLink(target) in image_sources
        )
        return match.group("prefix") + (f"<{destination}>" if angle else destination)

    # Use the Markdown block parser for fences, including nested examples and
    # indented code. Its line map retains the source text and all existing wraps.
    lines = markdown.splitlines(keepends=True)
    parts: list[str] = []
    end = 0
    for token in tokens:
        if token.type not in {"fence", "code_block", "html_block"} or token.map is None:
            continue
        start, stop = token.map
        parts.append(_LINK.sub(rebase, "".join(lines[end:start])))
        parts.append("".join(lines[start:stop]))
        end = stop
    parts.append(_LINK.sub(rebase, "".join(lines[end:])))
    return "".join(parts)


def print_topic(name: str) -> None:
    """List manuals or print one as Markdown."""
    if name != "index" and name not in _TOPIC_BY_NAME:
        raise typer.BadParameter(
            f"unknown topic {name!r}; use 'metab --help-topic index' to list topics",
            param_hint="--help-topic",
        )
    directory, ref = _docs_root()
    if name == "index":
        typer.echo("Manuals (metab --help-topic TOPIC)")
        width = max(len(topic.name) for topic in TOPICS)
        for topic in TOPICS:
            size = _size(_read_topic(directory, topic))
            typer.echo(f"  {topic.name:<{width}}  {size:>12}  {topic.description}")
        return

    markdown = _manual_links(
        _read_topic(directory, _TOPIC_BY_NAME[name]), ref=ref, terminal=sys.stdout.isatty()
    )
    typer.echo(markdown, nl=False)
