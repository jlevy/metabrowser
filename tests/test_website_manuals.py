"""Publication boundaries for links and images in the shared Markdown."""

from pathlib import Path

import pytest
from kpress.format import parse_markdown

from website import manuals


def test_links_resolve_from_the_source_and_travel_from_the_output() -> None:
    def render(source: str, markdown: str) -> str:
        tree = parse_markdown(markdown, title="", trust_mode="sanitized")
        return manuals.rewrite(tree, source, lambda *_: pytest.fail("unexpected image")).html

    home = render(
        "website/index.md",
        """
[Install](../docs/guide-installation.md#install-metab)
[Docs](../docs/README.md)
[Home](index.md#examples)
""",
    )
    assert 'href="docs/installation.html#install-metab"' in home
    assert 'href="docs/"' in home
    assert 'href="./#examples"' in home
    quick_start = render("website/index.md", "[Quick Start](../README.md#quick-start)")
    assert 'href="docs/quick-start.html"' in quick_start
    page = render(
        "docs/guide-installation.md",
        """
[Index](README.md?one=1&two=2#start-here)
[Overview](../website/index.md#examples)
[Same page](#install-metab)
[Other](https://example.org/README.md)
[Contributor guide](dev-workflow.md#python)
[Source](../src/metabrowser/)
`[Example](README.md)`
""",
    )
    assert 'href="./?one=1&amp;two=2#start-here"' in page
    assert 'href="../#examples"' in page
    assert 'href="index.html' not in page
    assert 'href="../index.html' not in page
    assert 'href="#install-metab"' in page
    assert 'href="https://example.org/README.md"' in page
    assert (
        'href="https://github.com/jlevy/metabrowser/blob/main/docs/dev-workflow.md#python"' in page
    )
    assert 'href="https://github.com/jlevy/metabrowser/tree/main/src/metabrowser"' in page
    assert "[Example](README.md)" in page
    sidebar = manuals.render_sidebar("docs/installation.html")
    assert 'href="./"' in sidebar
    assert 'href="index.html"' not in sidebar


def test_readme_manual_selects_source_sections() -> None:
    markdown = (
        "# Product\n\nIntroduction.\n\n"
        "## Quick Start\n\n[Install](docs/guide-installation.md).\n\n"
        "```markdown\n## Fake heading\n<!-- vidtk:metabrowser-demo -->\n```\n\n"
        "### Next step\n\nRun the command.\n\n"
        "<!-- vidtk:metabrowser-demo -->\n<video>demo</video>\n"
        "<!-- /vidtk:metabrowser-demo -->\n\nDemo caption.\n\n"
        "## What It’s Built For\n\n- Read **files**.\n\n"
        "## Built-In Views\n\n### Tables\n\nView rows.\n\n"
        "## Other topic\n\nUnrelated material.\n\n"
        "## Scale\n\n[Benchmark](docs/benchmark-scale.md).\n\n"
        "## Security\n\nLocal tool.\n\n"
        "## Documentation\n\nOther procedures.\n"
    )
    result = manuals.readme_sections(markdown)
    assert result["Quick Start"] == (
        "# Quick Start\n\n[Install](docs/guide-installation.md).\n\n"
        "```markdown\n## Fake heading\n<!-- vidtk:metabrowser-demo -->\n```\n\n"
        "## Next step\n\nRun the command."
    )
    assert "### Tables\n\nView rows." in result["Built-In Views"]
    assert "Local tool." in result["Security"]
    assert all("Unrelated material." not in section for section in result.values())


def test_quick_start_follows_the_published_release_and_rejects_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    readme = """# Quick Start

Apple silicon, macOS 27 or later.

```shell
uvx metabrowser@1.0.0 serve .
```
"""
    guide = "macOS 27 or later. Run `uvx metabrowser@1.0.0 serve .`."
    (tmp_path / "apps/macos").mkdir(parents=True)
    (tmp_path / "apps/macos/PUBLISHED_RELEASE.json").write_text(
        '{"version": "1.2.3", "minimum_cli": "0.21.0"}\n', encoding="utf-8"
    )
    monkeypatch.setattr(manuals, "ROOT", tmp_path)
    actions = manuals.quick_start(readme, guide)
    assert actions.dmg.endswith("download/macos-v1.2.3/Metabrowser-1.2.3-arm64.dmg")
    assert actions.macos == "27"
    assert actions.version == "1.2.3"
    assert actions.command + " ." in guide
    with pytest.raises(ValueError, match="Invalid published macOS app version"):
        manuals.quick_start(readme, guide, macos_version="macos-v1.2.3")
    with pytest.raises(ValueError, match="must agree"):
        manuals.quick_start(readme, guide.replace("1.0.0", "latest"), macos_version="1.2.3")
    with pytest.raises(ValueError, match="must agree"):
        manuals.quick_start(
            readme, guide.replace("serve .", "serve ./notes"), macos_version="1.2.3"
        )
    with pytest.raises(ValueError, match="uvx"):
        manuals.quick_start(
            readme.replace("serve .", "serve . && echo extra"), guide, macos_version="1.2.3"
        )


def test_readme_manual_reports_missing_source_sections() -> None:
    with pytest.raises(ValueError, match="Missing README manual sections:.*Scale"):
        manuals.readme_sections("## Quick Start\n\nRun it.\n")


def test_readme_intro_html_parses_paragraphs_and_rewrites_links() -> None:
    markdown = (
        '<p align="center"><img src="images/metabrowser-icon.png" alt="icon"></p>\n\n'
        '<h1 align="center">Metabrowser</h1>\n\n'
        "First paragraph with [install](docs/guide-installation.md#install-metab).\n\n"
        "Second paragraph mentioning `metab` and [concepts](docs/metabrowser-concepts.md).\n\n"
        "Third paragraph explaining extensibility.\n\n"
        "## Quick Start\n\nLater paragraph.\n"
    )
    html = manuals.readme_intro_html(markdown)
    assert html.count("<p>") == 3
    assert 'href="docs/installation.html#install-metab"' in html
    assert 'href="docs/concepts.html"' in html
    assert "<code>metab</code>" in html
    assert "Later paragraph" not in html

    with pytest.raises(ValueError, match="Expected opening orientation paragraphs"):
        manuals.readme_intro_html("# Title\n\n## Quick Start\n")


def test_readme_feature_cards_and_note_parse_and_rewrite_links() -> None:
    markdown = (
        "## What It’s Built For\n\n"
        "- **Fast browsing.** Open [files](docs/reference-files.md#reading-files) at "
        "[scale](docs/benchmark-scale.md).\n"
        "- **Keyboard flow.** Use [shortcuts](docs/reference-keyboard-shortcuts.md).\n\n"
        "See [System Design](docs/metabrowser-system-design.md) for rationale.\n\n"
        "## Built-In Views\n\n- Other.\n"
    )
    cards = manuals.readme_feature_cards(markdown)
    assert len(cards) == 2
    assert cards[0].title == "Fast browsing"
    assert 'href="docs/files.html#reading-files"' in cards[0].body_html
    assert (
        'href="https://github.com/jlevy/metabrowser/blob/main/docs/benchmark-scale.md"'
        in cards[0].body_html
    )
    assert cards[1].title == "Keyboard flow"
    assert 'href="docs/keyboard.html"' in cards[1].body_html

    note = manuals.readme_built_for_note_html(markdown)
    assert 'href="docs/design.html"' in note

    with pytest.raises(ValueError, match=r"Expected '\*\*Title\.\*\* Body'"):
        manuals.readme_feature_cards("## What It’s Built For\n\n- Missing bold lead.\n")

    with pytest.raises(ValueError, match="single paragraph per bullet"):
        manuals.readme_feature_cards(
            "## What It’s Built For\n\n- **Title.** First.\n\n  Second paragraph.\n"
        )

    with pytest.raises(ValueError, match="Nested lists are not supported"):
        manuals.readme_feature_cards("## What It’s Built For\n\n- **Title.** Body.\n  - Nested.\n")

    with pytest.raises(ValueError, match="at most one trailing note paragraph"):
        manuals.readme_built_for_note_html(
            "## What It’s Built For\n\n- **Title.** Body.\n\nFirst note.\n\nSecond note.\n"
        )


def test_only_public_screenshots_can_be_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manuals, "ROOT", tmp_path)
    images = tmp_path / "images"
    images.mkdir()
    (images / "screenshot-commits.jpg").write_bytes(b"public")

    def save_image(name: str, data: bytes) -> str:
        assert name == "screenshot-commits.jpg" and data == b"public"
        return "assets/commits-123.jpg"

    tree = parse_markdown(
        "![Commits](../images/screenshot-commits.jpg)", title="", trust_mode="sanitized"
    )
    page = manuals.rewrite(tree, "docs/README.md", save_image)
    assert 'src="../assets/commits-123.jpg"' in page.html

    private = images / "screenshot-draft.jpg"
    private.write_bytes(b"draft")
    (images / "screenshot-files.jpg").symlink_to(private)
    for target in (
        "../images/screenshot-draft.jpg",
        "../images/screenshot-files.jpg",
        "../../images/screenshot-commits.jpg",
        "https://example.org/image.jpg",
    ):
        tree = parse_markdown(f"![Image]({target})", title="", trust_mode="sanitized")
        with pytest.raises(ValueError, match="image"):
            manuals.rewrite(tree, "docs/README.md", lambda *_: pytest.fail("published draft"))
