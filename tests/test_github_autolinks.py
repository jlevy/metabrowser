"""Tests for pure GitHub ``#N``, ``GH-N``, and ``owner/repo#N`` Markdown autolinking."""

from __future__ import annotations

import asyncio
import time

import pytest

from metabrowser.builtin_plugins.github.pull_text_render import (
    autolink_github_references,
    render_inert_markdown,
)

BASE = "https://github.com/octo/demo/issues/101"


def test_autolinks_local_gh_and_cross_repo_references() -> None:
    text = "Fixes #42, tracks GH-7 and gh-8, and depends on other-org/lib.py#99 (see #100)."
    linked = autolink_github_references(text, link_base=BASE)
    assert linked == (
        "Fixes [#42](https://github.com/octo/demo/issues/42), "
        "tracks [GH-7](https://github.com/octo/demo/issues/7) and "
        "[gh-8](https://github.com/octo/demo/issues/8), "
        "and depends on [other-org/lib.py#99](https://github.com/other-org/lib.py/issues/99) "
        "(see [#100](https://github.com/octo/demo/issues/100))."
    )


def test_skips_code_fences_inline_code_urls_html_entities_and_existing_links() -> None:
    text = "\n".join(
        [
            "See `#12`, ``GH-34``, and [already #56](https://example.com/custom).",
            "Reference link [item #78][ref] stays untouched.",
            "Raw URL https://example.com/page#90 and https://github.com/octo/demo/issues/1#issuecomment-2 stay intact.",
            'HTML <a href="https://example.com">#11</a> and <code>#22</code> stay intact.',
            "Entity &#123; and hex #123abc and word foo#45 stay intact.",
            "```python",
            "#999 and GH-888 and octo/demo#777 inside fenced code",
            "```",
            "~~~",
            "#666 inside tilde fence",
            "~~~",
            "Outside fence: #55.",
        ]
    )
    linked = autolink_github_references(text, link_base=BASE)
    assert "`#12`" in linked
    assert "``GH-34``" in linked
    assert "[already #56](https://example.com/custom)" in linked
    assert "[item #78][ref]" in linked
    assert "https://example.com/page#90" in linked
    assert "https://github.com/octo/demo/issues/1#issuecomment-2" in linked
    assert '<a href="https://example.com">#11</a>' in linked
    assert "<code>#22</code>" in linked
    assert "&#123;" in linked
    assert "#123abc" in linked
    assert "foo#45" in linked
    assert "#999 and GH-888 and octo/demo#777 inside fenced code" in linked
    assert "#666 inside tilde fence" in linked
    assert "Outside fence: [#55](https://github.com/octo/demo/issues/55)." in linked


def test_commonmark_edge_cases_and_dot_repo_names() -> None:
    # 1. Backslash escapes keep \#123 literal while \\#123 links #123.
    assert autolink_github_references(r"Literal \#123 stays plain", link_base=BASE) == (
        r"Literal \#123 stays plain"
    )
    assert autolink_github_references(r"Escaped backslash \\#123 links", link_base=BASE) == (
        r"Escaped backslash \\[#123](https://github.com/octo/demo/issues/123) links"
    )

    # 2. Multi-line HTML <pre>, <code>, and <a> blocks stay untouched across newlines.
    for tag in ("pre", "code", "a"):
        open_tag = '<a href="https://example.com">' if tag == "a" else f"<{tag}>"
        multiline = f"{open_tag}\nfixes #123\n</{tag}>\noutside #456"
        res = autolink_github_references(multiline, link_base=BASE)
        assert f"{open_tag}\nfixes #123\n</{tag}>" in res
        assert "outside [#456](https://github.com/octo/demo/issues/456)" in res

    # 3. 4-space / tab indented code blocks at block boundaries stay untouched.
    indented = "    #123\n\nParagraph #456\n\n    #789\n\t#101"
    res = autolink_github_references(indented, link_base=BASE)
    assert res.startswith("    #123\n")
    assert "Paragraph [#456](https://github.com/octo/demo/issues/456)" in res
    assert "\n    #789\n\t#101" in res

    # 4. Link reference definitions are never rewritten.
    ref_def = "[#12]: https://example.com\n\nUse [#12] or #34."
    res_ref = autolink_github_references(ref_def, link_base=BASE)
    assert res_ref.startswith("[#12]: https://example.com\n")
    assert "[#34](https://github.com/octo/demo/issues/34)" in res_ref

    # 5. Parenthesized URLs stay intact including trailing #N fragments.
    wiki = "See https://en.wikipedia.org/wiki/Foo_(bar)#123 and (https://example.com/a_(b)#45)."
    assert autolink_github_references(wiki, link_base=BASE) == wiki

    # 6. Dot-segment repository names are never rewritten.
    dot_refs = "Ignore owner/.#1 and owner/..#2, keep #3."
    assert autolink_github_references(dot_refs, link_base=BASE) == (
        "Ignore owner/.#1 and owner/..#2, keep [#3](https://github.com/octo/demo/issues/3)."
    )


def test_autolink_is_linear_time_on_adversarial_inputs() -> None:
    cases = [
        ("unpaired_brackets", "[" * 20_000 + " #1"),
        ("repeated_refs", "#1 " * 8_000),
        ("unpaired_angles", "<" * 65_000 + " #1"),
        ("unmatched_backticks", "` `` " * 10_000 + " #1"),
    ]
    for name, payload in cases:
        start = time.perf_counter()
        result = autolink_github_references(payload, link_base=BASE)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        assert elapsed_ms < 500.0, f"{name} took {elapsed_ms:.1f} ms"
        assert "https://github.com/octo/demo/issues/1" in result


def test_non_github_link_base_leaves_text_unchanged() -> None:
    text = "Refs #42 and GH-7"
    assert autolink_github_references(text, link_base="https://example.com/issues/1") == text
    assert autolink_github_references(text, link_base="") == text


@pytest.mark.parametrize("token", ["#0", "GH-0", "gh-0", "octo/demo#0"])
def test_zero_numbers_are_not_autolinked(token: str) -> None:
    assert autolink_github_references(f"Ignore {token}.", link_base=BASE) == f"Ignore {token}."


def test_render_inert_markdown_emits_safe_anchor_for_autolinked_issue() -> None:
    html = asyncio.run(
        render_inert_markdown(
            "Tracks #99 and `not #88`.",
            source_path="issue-101-body.md",
            cache_scope="issue:body",
            link_base=BASE,
        )
    )
    assert 'href="https://github.com/octo/demo/issues/99"' in html
    assert ">#99</a>" in html
    assert "<code>not #88</code>" in html
