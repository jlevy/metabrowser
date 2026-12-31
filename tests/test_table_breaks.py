"""Unit and integration tests for Markdown table-cell `<wbr>` break insertion."""

from __future__ import annotations

import re

import pytest

from metabrowser.diff.markdown_projection import project_markdown_diff
from metabrowser.inert_html import harden
from metabrowser.kpress_adapter import render_kpress_view
from metabrowser.table_breaks import (
    MIN_BREAKABLE_TOKEN_LEN,
    insert_table_cell_breaks,
    split_breakable_token,
)
from tests.test_markdown_diff_projection import _patch  # pyright: ignore[reportPrivateUsage]

_TAG_RE = re.compile(r"<[^>]+>")


def _strip_wbr(html: str) -> str:
    return html.replace("<wbr>", "")


@pytest.mark.parametrize(
    "token",
    [
        "Configuration",
        "Internationalization",
        "electroencephalography",
        "foo.py",
        "src/app.js",
        "roles.sans",
        "0.92x",
        "v0.20.0",
        "2026-12-31",
        "parseTokens()",
        "FontsetManifest",
        "HostedRepository/v1",
        "123456789.012345",
    ],
)
def test_plain_words_short_tokens_and_numbers_never_split(token: str) -> None:
    assert split_breakable_token(token) == [token]


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        (
            "src/metabrowser/fonts/css.py",
            ["src/", "metabrowser/", "fonts/", "css.py"],
        ),
        (
            "/api/fonts/fontsets/<id>.css?v=<etag>",
            ["/api/", "fonts/", "fontsets/", "<id>.css?", "v=<etag>"],
        ),
        (
            "https://github.com/octo/demo/pull/7/files",
            ["https://", "github.com/", "octo/", "demo/", "pull/", "7/", "files"],
        ),
        (
            "DEFAULT_ACCENT_RUN_BUDGET",
            ["DEFAULT_", "ACCENT_", "RUN_", "BUDGET"],
        ),
        (
            "compile_fontset_css()",
            ["compile_", "fontset_", "css()"],
        ),
        (
            "state_5.sqlite",
            ["state_", "5.sqlite"],
        ),
        (
            "types.d.ts.map",
            ["types.", "d.ts.map"],
        ),
        (
            "metabrowser.cache:RepositoryStore/v1",
            ["metabrowser.", "cache:", "RepositoryStore/v1"],
        ),
        (
            "std::unordered_map::iterator",
            ["std::", "unordered_", "map::", "iterator"],
        ),
        (
            "MarkdownReconciliationCoordinator",
            ["Markdown", "Reconciliation", "Coordinator"],
        ),
        (
            "XMLHttpRequestFactoryService",
            ["XML", "Http", "Request", "Factory", "Service"],
        ),
        (
            "roles.sans.overrides.default",
            ["roles.", "sans.", "overrides.", "default"],
        ),
        (
            "C:\\Users\\demo\\project\\index.html",
            ["C:\\", "Users\\", "demo\\", "project\\", "index.html"],
        ),
    ],
)
def test_structured_technical_tokens_split_at_clean_delimiters(
    token: str, expected: list[str]
) -> None:
    assert len(token) >= MIN_BREAKABLE_TOKEN_LEN
    parts = split_breakable_token(token)
    assert parts == expected
    assert "".join(parts) == token


def test_only_table_cells_receive_wbr_and_text_content_is_invariant() -> None:
    html = (
        "<p><code>src/metabrowser/fonts/css.py</code></p>"
        "<h2><code>DEFAULT_ACCENT_RUN_BUDGET</code></h2>"
        "<table><thead><tr><th><code>roles.sans.overrides</code></th></tr></thead>"
        "<tbody><tr><td>See <code>src/metabrowser/fonts/css.py</code> for Configuration.</td>"
        "</tr></tbody></table>"
    )
    out = insert_table_cell_breaks(html)
    assert "<p><code>src/metabrowser/fonts/css.py</code></p>" in out
    assert "<h2><code>DEFAULT_ACCENT_RUN_BUDGET</code></h2>" in out
    assert "<th><code>roles.<wbr>sans.<wbr>overrides</code></th>" in out
    assert (
        "<td>See <code>src/<wbr>metabrowser/<wbr>fonts/<wbr>css.py</code> for Configuration.</td>"
        in out
    )
    assert _strip_wbr(out) == html


def test_skip_subtrees_and_raw_style_script_text_stay_verbatim() -> None:
    html = (
        "<style>.kpress > table { color: red; }</style>"
        "<script>const ok = a > b && c < d;</script>"
        "<table><tr>"
        "<td><pre><code>src/metabrowser/fonts/css.py</code></pre></td>"
        '<td><span class="katex">src/metabrowser/fonts/css.py</span></td>'
        '<td><div class="kpress-diagram-source">DEFAULT_ACCENT_RUN_BUDGET</div></td>'
        "<td><svg><text>src/metabrowser/fonts/css.py</text></svg></td>"
        "<td><code>src/metabrowser/fonts/css.py</code></td>"
        "</tr></table>"
    )
    out = insert_table_cell_breaks(html)
    # Raw text elements are never HTML-escaped when the document also has a table.
    assert "<style>.kpress > table { color: red; }</style>" in out
    assert "<script>const ok = a > b && c < d;</script>" in out
    # Skipped subtrees inside table cells stay untouched.
    assert "<pre><code>src/metabrowser/fonts/css.py</code></pre>" in out
    assert '<span class="katex">src/metabrowser/fonts/css.py</span>' in out
    assert '<div class="kpress-diagram-source">DEFAULT_ACCENT_RUN_BUDGET</div>' in out
    assert "<svg><text>src/metabrowser/fonts/css.py</text></svg>" in out
    # Regular cell inline code still receives clean breaks.
    assert "<td><code>src/<wbr>metabrowser/<wbr>fonts/<wbr>css.py</code></td>" in out


def test_html_entities_inside_cells_preserve_escaping_and_break_cleanly() -> None:
    html = "<table><tr><td><code>/api/items?foo=bar&amp;baz=qux</code> &lt;ok&gt;</td></tr></table>"
    out = insert_table_cell_breaks(html)
    assert "&amp;" in out
    assert "&amp;amp;" not in out
    assert "&lt;ok&gt;" in out
    assert "<wbr>" in out
    assert _strip_wbr(out) == html


def test_kpress_render_and_inert_hardener_preserve_void_wbr() -> None:
    md = "| Path | Word |\n| --- | --- |\n| `src/metabrowser/fonts/css.py` | Configuration |\n"
    rendered = render_kpress_view(
        source_text=md,
        source_path="table.md",
        kind="markdown",
        view="document",
        ext=".md",
        mtime_hash="test-table-breaks",
        size=len(md),
        include_toc="off",
        asset_url_prefix="/api/kpress",
    )
    body = str(rendered["html"])
    assert "src/<wbr>metabrowser/<wbr>fonts/<wbr>css.py" in body
    assert "Configuration" in body
    assert "Config<wbr>" not in body

    hardened = harden(body)
    assert "src/<wbr>metabrowser/<wbr>fonts/<wbr>css.py" in hardened
    assert "</wbr>" not in hardened
    # Removing tags leaves exact original plain text.
    assert "src/metabrowser/fonts/css.py" in _TAG_RE.sub("", hardened)


def test_rendered_markdown_diff_tables_receive_wbr_breaks() -> None:
    before = b"| Path | Note |\n| --- | --- |\n| `src/metabrowser/fonts/old_css.py` | Old |\n"
    after = (
        b"| Path | Note |\n| --- | --- |\n| `src/metabrowser/fonts/new_css.py` | Configuration |\n"
    )
    projected = project_markdown_diff(
        old=before, new=after, patch=_patch(before, after), namespace="comparison/table.md"
    )
    assert projected["status"] == "ready"
    blocks = projected["blocks"]
    joined = "\n".join(str(block.get("html") or "") for block in blocks)
    assert "src/<wbr>metabrowser/<wbr>fonts/<wbr>new_<wbr>css.py" in joined
    assert "</wbr>" not in joined
