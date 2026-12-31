"""Publish the CLI manuals from the same Markdown readers see on GitHub."""

import posixpath
import re
from collections.abc import Callable
from dataclasses import replace
from html import escape, unescape
from pathlib import Path
from urllib.parse import quote, urlsplit

from kpress.format import DocumentTree

from metabrowser.cli.help_topics import TOPICS
from metabrowser.embedded_resources import resolve_embedded_path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/jlevy/metabrowser"
MANUALS = {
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
        else:
            kind = "tree" if url.path.endswith("/") else "blob"
            output = f"{REPO}/{kind}/main/{quote(path, safe='/%')}"
        return f'{prefix}{escape(url._replace(path=output).geturl())}"'

    return replace(tree, html=_DESTINATION.sub(destination, tree.html))
