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
[Skill](https://github.com/jlevy/metabrowser/blob/main/skills/metabrowser/SKILL.md)
[License](https://github.com/jlevy/metabrowser/blob/main/LICENSE)
`[Example](README.md)`
""",
    )
    assert 'href="./?one=1&amp;two=2#start-here"' in page
    assert 'href="../#examples"' in page
    assert 'href="index.html' not in page
    assert 'href="../index.html' not in page
    assert 'href="#install-metab"' in page
    assert 'href="https://example.org/README.md"' in page
    assert 'href="../repo/docs/dev-workflow.html#python"' in page
    assert 'href="../repo/src/metabrowser/"' in page
    assert 'href="skill.html"' in page
    assert 'href="../raw/LICENSE"' in page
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
uvx metabrowser@1.0.0 open .
```
"""
    guide = "macOS 27 or later. Run `uvx metabrowser@1.0.0 open .`."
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
        manuals.quick_start(readme, guide.replace("open .", "open ./notes"), macos_version="1.2.3")
    with pytest.raises(ValueError, match="uvx"):
        manuals.quick_start(
            readme.replace("open .", "open . && echo extra"), guide, macos_version="1.2.3"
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
    assert 'href="repo/docs/benchmark-scale.html"' in cards[0].body_html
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
    (images / "screenshot-commits.jpg").unlink()
    (images / "screenshot-commits.jpg").symlink_to(private)
    for target in (
        "../images/screenshot-draft.jpg",
        "../images/screenshot-commits.jpg",
        "../../images/screenshot-commits.jpg",
        "https://example.org/image.jpg",
    ):
        tree = parse_markdown(f"![Image]({target})", title="", trust_mode="sanitized")
        with pytest.raises(ValueError, match="image"):
            manuals.rewrite(tree, "docs/README.md", lambda *_: pytest.fail("published draft"))


def test_rewrite_markdown_resolves_links_images_and_preserves_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def render_md(source: str, markdown: str, *, target_route: str | None = None) -> str:
        return manuals.rewrite_markdown(
            markdown,
            source,
            lambda *_: pytest.fail("unexpected image"),
            target_route=target_route,
        )

    home = render_md(
        "website/index.md",
        "[Install](../docs/guide-installation.md#install-metab) and "
        "[Quick Start](../README.md#quick-start)",
    )
    assert "[Install](docs/installation.md#install-metab)" in home
    assert "[Quick Start](docs/quick-start.md)" in home

    doc = render_md(
        "docs/guide-installation.md",
        """[Index](README.md?one=1&two=2#start-here)
[Same page](#install-metab)
[External](https://example.org/README.md)
[Mail](mailto:docs@example.org)
[Contributor guide](dev-workflow.md#python)
[Source](../src/metabrowser/)
[RefLink][idx]

[idx]: README.md#manuals
[^1]: README.md is prose, not a link definition.

Inline `[Example](README.md)` stays untouched.

```markdown
[Fenced](README.md)
```

    [Indented](README.md)

<div>
[HtmlBlock](README.md)
</div>
""",
    )
    assert "[Index](index.md?one=1&two=2#start-here)" in doc
    assert "[Same page](#install-metab)" in doc
    assert "[External](https://example.org/README.md)" in doc
    assert "[Mail](mailto:docs@example.org)" in doc
    assert "[Contributor guide](../repo/docs/dev-workflow.md#python)" in doc
    assert "[Source](../repo/src/metabrowser/index.md)" in doc
    assert "[idx]: index.md#manuals" in doc
    assert "[^1]: README.md is prose, not a link definition." in doc
    assert "Inline `[Example](README.md)` stays untouched." in doc
    assert "```markdown\n[Fenced](README.md)\n```" in doc
    assert "    [Indented](README.md)" in doc
    assert "<div>\n[HtmlBlock](README.md)\n</div>" in doc

    with pytest.raises(ValueError, match="Invalid link"):
        render_md("docs/guide-installation.md", "[Escape](../../outside.md)")

    # Screenshot rewriting and unapproved image rejection match HTML rewrite().
    monkeypatch.setattr(manuals, "ROOT", tmp_path)
    images = tmp_path / "images"
    images.mkdir()
    (images / "screenshot-commits.jpg").write_bytes(b"public")
    private = images / "screenshot-draft.jpg"
    private.write_bytes(b"draft")

    rewritten_img = manuals.rewrite_markdown(
        "![Commits](../images/screenshot-commits.jpg)",
        "docs/README.md",
        lambda name, data: (
            "assets/commits-123.jpg"
            if (name == "screenshot-commits.jpg" and data == b"public")
            else pytest.fail("unexpected image")
        ),
    )
    assert rewritten_img == "![Commits](../assets/commits-123.jpg)"

    (images / "screenshot-commits.jpg").unlink()
    (images / "screenshot-commits.jpg").symlink_to(private)
    for bad_target in (
        "../images/screenshot-draft.jpg",
        "../images/screenshot-commits.jpg",
        "../images/bad_(1).jpg",
        "../../images/screenshot-commits.jpg",
        "https://example.org/image.jpg",
    ):
        with pytest.raises(ValueError, match="Unapproved image"):
            manuals.rewrite_markdown(
                f"![Image]({bad_target})",
                "docs/README.md",
                lambda *_: pytest.fail("published draft"),
            )

    # Balanced parentheses in link paths, escaped/unmatched backticks, stray ](prose), and backslashes.
    edge_doc = render_md(
        "docs/guide-installation.md",
        r"""[Parens](notes_(1).md#sec)
\`not code\` [AfterEscaped](README.md)
Unmatched `backtick

[AfterBlankLine](README.md)
Stray prose foo](other.md) stays literal.
""",
    )
    assert "[Parens](../repo/docs/notes_%281%29.md#sec)" in edge_doc
    assert r"\`not code\` [AfterEscaped](index.md)" in edge_doc
    assert "[AfterBlankLine](index.md)" in edge_doc
    assert "Stray prose foo](other.md) stays literal." in edge_doc

    with pytest.raises(ValueError, match="Invalid link"):
        render_md("docs/guide-installation.md", r"[Backslash](..\outside.md)")


def test_yaml_frontmatter_and_skill_rewrite_preserve_frontmatter() -> None:
    skill = (
        "---\n"
        "name: metabrowser\n"
        "description: Demo skill.\n"
        "---\n"
        "# Metabrowser\n\n"
        "See [Changelog](https://github.com/jlevy/metabrowser/blob/main/CHANGELOG.md) "
        "and [Install](https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#install-metab).\n"
    )
    assert manuals.strip_yaml_frontmatter(skill).startswith("# Metabrowser\n")
    assert manuals.extract_markdown_title(skill, fallback="fallback") == "Metabrowser"
    fm_only = "---\ntitle: Experiment 46.\n---\nBody without H1.\n"
    assert manuals.extract_markdown_title(fm_only, fallback="fallback") == "Experiment 46"
    assert manuals.extract_markdown_title("Plain prose.\n", fallback="repo/x.md") == "repo/x.md"

    rewritten_md = manuals.rewrite_markdown(
        skill,
        manuals.SKILL_SOURCE,
        lambda *_: pytest.fail("unexpected image"),
        target_route="docs/skill.html",
    )
    assert rewritten_md.startswith("---\nname: metabrowser\ndescription: Demo skill.\n---\n")
    assert "[Changelog](../repo/CHANGELOG.md)" in rewritten_md
    assert "[Install](installation.md#install-metab)" in rewritten_md


def test_discover_repo_mirrors_enforces_checked_in_boundary(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "LICENSE").write_text("AGPL", encoding="utf-8")
    (tmp_path / "docs/extra.md").write_text(
        "# Extra\n\nSee [Code](../src/tool.py) and [Dir](../src/).\n", encoding="utf-8"
    )
    (tmp_path / "src/tool.py").write_text("print(1)\n", encoding="utf-8")
    (tmp_path / "untracked.md").write_text("# Secret\n", encoding="utf-8")

    tracked = frozenset({"LICENSE", "docs/extra.md", "src/tool.py"})
    plan = manuals.discover_repo_mirrors(
        {
            "website/index.md": "[License](../LICENSE) [Extra](../docs/extra.md)",
        },
        root=tmp_path,
        tracked=tracked,
    )
    assert plan.markdown_files == {"docs/extra.md": "repo/docs/extra.html"}
    assert plan.raw_files == {"LICENSE": "raw/LICENSE", "src/tool.py": "raw/src/tool.py"}
    assert plan.directories == {"src": "repo/src/index.html"}
    dir_md = manuals.render_directory_index_markdown("src", plan)
    assert "- [tool.py](tool.py)" in dir_md

    with pytest.raises(ValueError, match="Broken or untracked repository link"):
        manuals.discover_repo_mirrors(
            {"website/index.md": "[Secret](../untracked.md)"},
            root=tmp_path,
            tracked=tracked,
        )


def test_discover_repo_mirrors_bounds_unsafe_raw_oversized_md_and_route_collisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "assets_src").mkdir()
    (tmp_path / "docs/big.md").write_text(
        "# Huge\n\n[ShouldNotCrawl](never.md)\n" + ("x" * 2048), encoding="utf-8"
    )
    (tmp_path / "docs/never.md").write_text("# Never\n", encoding="utf-8")
    (tmp_path / "assets_src/page.html").write_text("<script>alert(1)</script>", encoding="utf-8")
    (tmp_path / "assets_src/icon.svg").write_text("<svg></svg>", encoding="utf-8")
    (tmp_path / "assets_src/sample.env").write_text("KEY=1\n", encoding="utf-8")
    (tmp_path / "assets_src/data.jsonl").write_text('{"a":1}\n', encoding="utf-8")
    (tmp_path / "assets_src/bin.dat").write_bytes(b"\xff\xfe\x00\x01")
    (tmp_path / "assets_src/huge.txt").write_text("y" * 2048, encoding="utf-8")
    (tmp_path / "assets_src/ok.py").write_text("x = 1\n", encoding="utf-8")

    monkeypatch.setattr(manuals, "MAX_MIRROR_MARKDOWN_BYTES", 512)
    monkeypatch.setattr(manuals, "MAX_MIRROR_RAW_BYTES", 512)
    tracked = frozenset(
        {
            "docs/big.md",
            "docs/never.md",
            "assets_src/page.html",
            "assets_src/icon.svg",
            "assets_src/sample.env",
            "assets_src/data.jsonl",
            "assets_src/bin.dat",
            "assets_src/huge.txt",
            "assets_src/ok.py",
        }
    )
    seed = (
        "[Big](../docs/big.md#sec) "
        "[Html](../assets_src/page.html) "
        "[Svg](../assets_src/icon.svg) "
        "[Env](../assets_src/sample.env) "
        "[Jsonl](../assets_src/data.jsonl) "
        "[Bin](../assets_src/bin.dat) "
        "[Huge](../assets_src/huge.txt) "
        "[Ok](../assets_src/ok.py)"
    )
    plan = manuals.discover_repo_mirrors({"website/index.md": seed}, root=tmp_path, tracked=tracked)
    assert plan.raw_files == {"assets_src/ok.py": "raw/assets_src/ok.py"}
    assert "docs/never.md" not in plan.markdown_files
    assert set(plan.stub_files) == {
        "docs/big.md",
        "assets_src/page.html",
        "assets_src/icon.svg",
        "assets_src/sample.env",
        "assets_src/data.jsonl",
        "assets_src/bin.dat",
        "assets_src/huge.txt",
    }
    assert plan.stub_files["docs/big.md"].html_route == "repo/docs/big.html"
    assert plan.stub_files["assets_src/page.html"].html_route == "repo/assets_src/page.html.html"
    stub_md = manuals.render_stub_markdown("docs/big.md", plan.stub_files["docs/big.md"])
    assert "uvx metabrowser@latest open https://github.com/jlevy/metabrowser" in stub_md
    assert "/blob/main/" not in stub_md

    # Links to stubbed pages drop #fragments cleanly so stubs never emit dangling anchors.
    rewritten = manuals.rewrite_markdown(
        "[Big](../docs/big.md#sec)",
        "website/index.md",
        lambda *_: pytest.fail("unexpected image"),
        target_route="index.html",
        mirror_plan=plan,
    )
    assert rewritten == "[Big](repo/docs/big.md)"

    # Directory + foo/index.md route collision must fail closed.
    (tmp_path / "collide").mkdir()
    (tmp_path / "collide/index.md").write_text("# Collide\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Published route collision"):
        manuals.discover_repo_mirrors(
            {"website/index.md": "[Dir](../collide/) [Idx](../collide/index.md)"},
            root=tmp_path,
            tracked=frozenset({"collide/index.md"}),
        )


def test_readme_intro_markdown_shares_single_source_with_html() -> None:
    markdown = (
        "# Metabrowser\n\n"
        "First paragraph with [install](docs/guide-installation.md#install-metab).\n\n"
        "Second paragraph mentioning `metab` and [concepts](docs/metabrowser-concepts.md).\n\n"
        "## Quick Start\n\nLater paragraph.\n"
    )
    intro_md = manuals.readme_intro_markdown(markdown)
    assert "[install](docs/installation.md#install-metab)" in intro_md
    assert "[concepts](docs/concepts.md)" in intro_md
    assert "`metab`" in intro_md
    assert "Later paragraph" not in intro_md


def test_repo_sidebar_breadcrumb_and_index_orientation(tmp_path: Path) -> None:
    (tmp_path / "docs/project/architecture").mkdir(parents=True)
    (tmp_path / "docs/project/specs/active").mkdir(parents=True)
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\nReleases.\n", encoding="utf-8")
    (tmp_path / "docs/benchmark-scale.md").write_text("# Scale Benchmark\n", encoding="utf-8")
    (tmp_path / "docs/project/README.md").write_text(
        "# Project Design\n\n[Arch](architecture/arch-plugin.md) [Active](specs/active/)\n",
        encoding="utf-8",
    )
    (tmp_path / "docs/project/architecture/arch-plugin.md").write_text(
        "# Plugin System\n", encoding="utf-8"
    )
    (tmp_path / "docs/project/specs/active/plan.md").write_text("# Plan\n", encoding="utf-8")

    tracked = frozenset(
        {
            "CHANGELOG.md",
            "docs/benchmark-scale.md",
            "docs/project/README.md",
            "docs/project/architecture/arch-plugin.md",
            "docs/project/specs/active/plan.md",
        }
    )
    plan = manuals.discover_repo_mirrors(
        {
            "website/index.md": (
                "[Changelog](../CHANGELOG.md) "
                "[Bench](../docs/benchmark-scale.md) "
                "[Project](../docs/project/README.md)"
            )
        },
        root=tmp_path,
        tracked=tracked,
    )

    # /repo/index.html highlights Repository Mirror and links back to Docs.
    root_sidebar = manuals.render_sidebar(manuals.REPO_INDEX_ROUTE, mirror_plan=plan)
    assert root_sidebar.count('aria-current="page"') == 1
    assert 'href="./" aria-current="page">Repository Mirror</a>' in root_sidebar
    root_crumb = manuals.render_repo_breadcrumb(
        manuals.REPO_INDEX_ROUTE, manuals.REPO_INDEX_SOURCE, mirror_plan=plan
    )
    assert 'href="../docs/">Docs</a>' in root_crumb
    assert '<span class="mb-doc-breadcrumb-current">Repository</span>' in root_crumb

    # Nested architecture page links to its nearest mirrored ancestor (docs/project/) in sidebar
    # and keeps unindexed intermediate folders as plain breadcrumb segments.
    arch_route = "repo/docs/project/architecture/arch-plugin.html"
    arch_src = "docs/project/architecture/arch-plugin.md"
    arch_sidebar = manuals.render_sidebar(
        arch_route, source=arch_src, title="Plugin System", mirror_plan=plan
    )
    assert arch_sidebar.count('aria-current="page"') == 1
    assert 'href="../../../">Repository Mirror</a>' in arch_sidebar
    assert 'href="../README.html">docs/project/</a>' in arch_sidebar
    assert '<span class="mb-doc-nav-label">Plugin System</span>' in arch_sidebar
    assert (
        '<span class="mb-doc-nav-path">docs/project/architecture/arch-plugin.md</span>'
        in arch_sidebar
    )

    arch_crumb = manuals.render_repo_breadcrumb(arch_route, arch_src, mirror_plan=plan)
    assert 'href="../../../../docs/">Docs</a>' in arch_crumb
    assert 'href="../../../">Repository</a>' in arch_crumb
    assert 'href="../README.html">project</a>' in arch_crumb
    assert '<span class="mb-doc-breadcrumb-segment">architecture</span>' in arch_crumb
    assert '<span class="mb-doc-breadcrumb-current">arch-plugin.md</span>' in arch_crumb

    # A directory README never self-links its own folder segment in breadcrumbs or sidebar.
    proj_route = "repo/docs/project/README.html"
    proj_sidebar = manuals.render_sidebar(
        proj_route, source="docs/project/README.md", title="Project Design", mirror_plan=plan
    )
    assert "mb-doc-nav-item-parent" not in proj_sidebar
    proj_crumb = manuals.render_repo_breadcrumb(
        proj_route, "docs/project/README.md", mirror_plan=plan
    )
    assert '<span class="mb-doc-breadcrumb-segment">project</span>' in proj_crumb

    # Directory index pages show trailing slash and link up to docs/project/.
    dir_route = "repo/docs/project/specs/active/index.html"
    dir_src = "docs/project/specs/active/index.md"
    dir_sidebar = manuals.render_sidebar(
        dir_route, source=dir_src, title="`docs/project/specs/active/`", mirror_plan=plan
    )
    assert 'href="../../README.html">docs/project/</a>' in dir_sidebar
    assert 'href="./" aria-current="page">' in dir_sidebar
    dir_crumb = manuals.render_repo_breadcrumb(dir_route, dir_src, mirror_plan=plan)
    assert '<span class="mb-doc-breadcrumb-current">active/</span>' in dir_crumb

    # /repo/index.md groups root, top-level docs, and project records.
    repo_index_md = manuals.render_repo_index_markdown(plan, root=tmp_path)
    assert repo_index_md.startswith("# Repository Mirror\n")
    assert "[Changelog](CHANGELOG.md)" in repo_index_md
    assert "[Scale Benchmark](docs/benchmark-scale.md)" in repo_index_md
    assert "[Project Design](docs/project/README.md)" in repo_index_md
    assert "[`docs/project/specs/active/`](docs/project/specs/active/)" in repo_index_md
