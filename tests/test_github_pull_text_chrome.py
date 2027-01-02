"""The space around a heading in a pull request's text, laid out by headless Chrome.

A heading belongs to the section it opens, so it sits nearer what follows it than what
precedes it, and inside a text that space is KPress's, the same as a document's
(docs/design-system.md, "The Pull Request Page", "Text"). Margins and their collapsing are
layout, which no browserless DOM computes, so ``tests/dom/github-pull-text-chrome.mjs``
measures KPress's render of these texts, rebuilt by the production inert path, in the page's
card and in a document's frame.

Before the card's padding was the content inset, a heading that opened a text sat 8 px
under the card head and kept 16 px below it, in Chrome 152 and in WebKit (macOS 26.5)
alike, while the same h2 inside a text had 32 px above it.

Without Chrome this skips (``require_chrome`` in ``tests/required_tools.py``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from metabrowser import kpress_adapter
from metabrowser.fonts import (
    BUILTIN_FONTSET_IDS,
    FontsetManifest,
    ResolvedFontFace,
    compile_fontset_css,
    load_builtin_fontset,
)
from metabrowser.inert_html import harden
from metabrowser.settings import DOC_MAX_CHARS_DEFAULT
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).resolve().parent / "dom" / "github-pull-text-chrome.mjs"
# A cold Chrome start in CI has taken 28.2 s (tests/test_github_pull_header_chrome.py, whose
# launch bound this shares); the measurement itself took under 2 s on a Mac.
SESSION_TIMEOUT_S = 48
# The bound, the session's process group stopped after it, and the profile's teardown
# (tests/process_group.py), with 10 s for the render and the copy of KPress's files;
# tests/test_process_group.py holds the sum under the module's timeout.
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)

# Each level after each kind of block a description holds, and an h2 opening it.
DESCRIPTION = "\n\n".join(
    [
        "## Summary",
        "The first paragraph.",
        *(
            part
            for heading in ("##", "#", "###")
            for part in (
                f"{heading} After a paragraph",
                "A paragraph.",
                "- A list item.\n- Another list item.",
                f"{heading} After a list",
                "A paragraph.",
                "```\nmake test\n```",
                f"{heading} After a code block",
                "A paragraph.",
                "> A quoted line.",
                f"{heading} After a blockquote",
                "A paragraph.",
            )
        ),
    ]
)
# A comment and a review opening with the other two levels, plus a table-heavy comment
# covering heading+table proximity (h2..h4) and compact table vertical rhythm (mb-tysg).
TABLE_COMMENT = "\n\n".join(
    [
        "## Summary Table",
        "| Key | Value |\n| --- | --- |\n| Alpha | 1 |\n| Beta | 2 |",
        "A paragraph between tables.",
        "| Col A | Col B |\n| --- | --- |\n| X | Y |",
        "### Findings Table",
        "| Finding | Severity |\n| --- | --- |\n| A1 | High |",
        "#### Nested Details Table",
        "| Item | State |\n| --- | --- |\n| Done | Pass |",
        "A paragraph before blockquote.",
        "> | Quoted | Cell |\n> | --- | --- |\n> | 1 | 2 |",
    ]
)
TEXTS = {
    "body": DESCRIPTION,
    "issue_comment/1": "# Opens a comment\n\nA paragraph.",
    "review/2": "### Opens a review\n\nA paragraph.",
    "issue_comment/3": TABLE_COMMENT,
}


def _rendered(text: str) -> str:
    """What ``pull_markdown.render_part`` answers for *text*: KPress's render, hardened."""

    rendered = kpress_adapter.render_kpress_view(
        source_text=text,
        source_path="pull-7-text.md",
        kind="markdown",
        view="document",
        ext=".md",
        mtime_hash="pull-text-spacing",
        size=len(text.encode()),
        include_toc="off",
    )
    return harden(str(rendered["html"]), "https://github.com/octo/demo/pull/7")


def _kpress_static(into: Path) -> list[str]:
    """KPress's tokens and the faces they name, and the document stylesheets a text loads."""

    sheets = [
        str(asset["path"])
        for asset in kpress_adapter.document_stylesheets()["assets"]
        if asset.get("loading") == "stylesheet"
    ]
    for sheet in {"css/style-tokens.css", *sheets}:
        target = into / sheet
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(kpress_adapter.get_kpress_static_asset(sheet).content)
    tokens = (into / "css" / "style-tokens.css").read_text(encoding="utf-8")
    for relative in sorted(set(re.findall(r'url\("\.\./([^"]+)"\)', tokens))):
        target = into / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(kpress_adapter.get_kpress_static_asset(relative).content)
    return sheets


PARITY_MARKDOWN = "\n\n".join(
    [
        "A representative paragraph long enough to wrap across multiple lines in both standalone "
        "Markdown documents and boxed pull request cards so live measure parity can be verified.",
        "> A quoted paragraph inside a card should reclaim the wide trailing margin that "
        "standalone essays reserve on the right edge.",
        "- First unordered list item.\n- Second unordered list item.",
        "1. First ordered list item.\n2. Second ordered list item.",
    ]
)
PARITY_FONTSETS = BUILTIN_FONTSET_IDS


def _parity_fontset_css() -> str:
    """Compile production fontset rules for the measure-parity sweep across fontsets."""

    chunks: list[str] = []
    for fontset_id in PARITY_FONTSETS:
        fontset = load_builtin_fontset(fontset_id)
        faces = [
            ResolvedFontFace(
                role=role,
                weight="300 800",
                style="normal",
                unicode_range="U+0000-00FF",
                sha256=hashlib.sha256(f"{fontset_id}:{role}".encode()).hexdigest(),
                size_bytes=42_000,
                source_url=f"https://fonts.gstatic.com/{fontset_id}-{role}.woff2",
            )
            for role in ("sans", "serif")
        ]
        manifest = FontsetManifest(
            fontset_id=fontset_id,
            sources_digest=hashlib.sha256(fontset_id.encode()).hexdigest(),
            pulled_at="2027-01-01T00:00:00Z",
            faces=faces,
        )
        chunks.append(compile_fontset_css(fontset, manifest))
    return "\n".join(chunks)


def test_a_heading_is_nearer_its_section_than_what_precedes_it_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    sheets = _kpress_static(tmp_path / "kpress")
    spacing_input = tmp_path / "input.json"
    spacing_input.write_text(
        json.dumps(
            {
                "sheets": sheets,
                "texts": [{"part": part, "html": _rendered(text)} for part, text in TEXTS.items()],
                "document": _rendered(DESCRIPTION),
                "parityHtml": _rendered(PARITY_MARKDOWN),
                "parityFontsets": list(PARITY_FONTSETS),
                "docMaxChars": DOC_MAX_CHARS_DEFAULT,
                "fontsetCss": _parity_fontset_css(),
            }
        ),
        encoding="utf-8",
    )
    # The session leads a process group of its own, which Chrome joins, and the whole group
    # is stopped however it ends; its profile is the fixture's to remove.
    result = run_in_own_group(
        [require_node(), str(SESSION)],
        timeout_s=SESSION_TIMEOUT_S,
        env={
            **os.environ,
            "CHROME_BIN": chrome,
            "CHROME_PROFILES": str(chrome_profile),
            "KPRESS_STATIC": str(tmp_path / "kpress"),
            "SPACING_INPUT": str(spacing_input),
        },
    )
    if result.timed_out:
        pytest.fail(f"the session ran past {SESSION_TIMEOUT_S} s:\n{result.stderr}")
    # What it measured, shown with the case's output when it fails.
    print(result.stderr)
    assert result.returncode == 0, result.stderr or result.stdout
    passed = re.fullmatch(r"pull text spacing in Chrome: (\d+) checks passed\n", result.stdout)
    assert passed is not None and int(passed.group(1)) > 0, result.stdout
