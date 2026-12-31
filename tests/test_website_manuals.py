"""Publication boundaries for links and images in the shared Markdown."""

from pathlib import Path

import pytest
from kpress.format import parse_markdown

from website import manuals


def test_links_resolve_from_the_source_and_travel_from_the_output() -> None:
    def render(source: str, markdown: str) -> str:
        tree = parse_markdown(markdown, title="", trust_mode="sanitized")
        return manuals.rewrite(tree, source, lambda *_: pytest.fail("unexpected image")).html

    home = render("website/index.md", "[Install](../docs/guide-installation.md#install-metab)")
    assert 'href="docs/installation.html#install-metab"' in home
    page = render(
        "docs/guide-installation.md",
        """
[Index](README.md?one=1&two=2#start-here)
[Same page](#install-metab)
[Other](https://example.org/README.md)
[Contributor guide](dev-workflow.md#python)
[Source](../src/metabrowser/)
`[Example](README.md)`
""",
    )
    assert 'href="index.html?one=1&amp;two=2#start-here"' in page
    assert 'href="#install-metab"' in page
    assert 'href="https://example.org/README.md"' in page
    assert (
        'href="https://github.com/jlevy/metabrowser/blob/main/docs/dev-workflow.md#python"' in page
    )
    assert 'href="https://github.com/jlevy/metabrowser/tree/main/src/metabrowser"' in page
    assert "[Example](README.md)" in page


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
