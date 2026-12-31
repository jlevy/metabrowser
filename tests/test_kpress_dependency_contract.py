"""KPress is Metabrowser's required, released rendering dependency."""

from __future__ import annotations

import re
import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

from kpress import runtime
from kpress.contract import (
    PUBLIC_CSS_VARIABLES,
    PUBLIC_DIAGRAM_SCRIPT_MODULES,
    PUBLIC_FRAGMENT_CSS_VARIABLES,
)
from kpress.runtime import KPressRenderRequest, get_static_asset
from pytest import MonkeyPatch

from metabrowser.kpress_adapter import DIAGRAM_MODULES, render_kpress_view
from tests.test_design_vocabulary import _rules_of

PROJECT_FILE = Path(__file__).resolve().parent.parent / "pyproject.toml"
SOURCE_DIR = PROJECT_FILE.parent / "src" / "metabrowser"


# The repository an unreleased KPress commit is built from while a Metabrowser change
# waits on it (pyproject.toml, `[tool.uv.sources]`). publish.yml refuses a release while
# any source is set.
KPRESS_REPOSITORY = "https://github.com/jlevy/kpress"


def _kpress_selection() -> tuple[str, dict[str, str] | None]:
    """The KPress requirement and, when it is built from a commit, that commit's source."""

    project = tomllib.loads(PROJECT_FILE.read_text(encoding="utf-8"))
    pins = [d for d in project["project"]["dependencies"] if d.startswith("kpress")]
    assert len(pins) == 1, pins
    sources = project.get("tool", {}).get("uv", {}).get("sources", {})
    return pins[0], sources.get("kpress")


def test_kpress_is_a_required_runtime_dependency_with_one_selection() -> None:
    """A release pins KPress exactly; a commit build names KPress's repository and commit."""

    project = tomllib.loads(PROJECT_FILE.read_text(encoding="utf-8"))
    pin, source = _kpress_selection()
    if source is None:
        assert re.fullmatch(r"kpress==\d+\.\d+\.\d+", pin), pin
    else:
        # Never a workspace, path, or branch: a branch moves with `uv lock --upgrade` and
        # is deleted when its pull request merges. The commit is the one uv.lock records.
        assert set(source) == {"git", "rev"}, source
        assert source["git"] == KPRESS_REPOSITORY, source
        assert re.fullmatch(r"[0-9a-f]{40}", source["rev"]), source
        lock = (PROJECT_FILE.parent / "uv.lock").read_text(encoding="utf-8")
        assert f'#{source["rev"]}"' in lock, "uv.lock does not record the pinned commit"
        assert re.fullmatch(r"kpress>=\d+\.\d+\.\d+\.dev\d+", pin), pin
    assert "kpress" not in project["project"].get("optional-dependencies", {})
    assert "kpress" not in project.get("dependency-groups", {}).get("dev", [])


def test_the_kpress_selection_is_the_one_reviewed_for_the_cool_off() -> None:
    """The selection and its supply-chain record move together.

    KPress is first-party and exempt from the cool-off, but the exemption is
    per-selection: each release, or the commit a change is built from, is reviewed
    against its predecessor. Changing the selection without updating that record would
    leave the exemption naming a version nobody ships, which reads as reviewed when it
    is not.
    """

    pin, source = _kpress_selection()
    recorded = f"`{pin}`" if source is None else f"`kpress` commit `{source['rev'][:7]}`"
    policy = (PROJECT_FILE.parent / "SUPPLY-CHAIN-SECURITY.md").read_text(encoding="utf-8")
    assert recorded in policy, f"{recorded} is not recorded in SUPPLY-CHAIN-SECURITY.md"


def test_the_diagram_modules_are_the_ones_kpress_names() -> None:
    """The shell names them without importing KPress; an untrusted page admits only these."""

    assert DIAGRAM_MODULES == PUBLIC_DIAGRAM_SCRIPT_MODULES


def test_markdown_uses_the_kpress_toc_only_when_the_document_has_one(
    monkeypatch: MonkeyPatch,
) -> None:
    """The former reserved-rail cache entry cannot answer the auto layout."""

    render = runtime.render_view

    def seed_reserved_rail(request: KPressRenderRequest) -> dict[str, Any]:
        if request.source_path == "short.md":
            old = render(replace(request, toc_rail="reserved"))
            assert 'data-kpress-toc-rail="reserved"' in old["html"]
        return render(request)

    monkeypatch.setattr(runtime, "render_view", seed_reserved_rail)

    short = "# Short\n\nOne paragraph."
    for _ in range(2):
        html = render_kpress_view(
            source_text=short,
            source_path="short.md",
            kind="markdown",
            view="document",
            ext=".md",
            mtime_hash="toc-short",
            size=len(short.encode()),
        )["html"]
        assert "data-kpress-toc-rail" not in html
        assert "data-kpress-toc-toggle" not in html

    text = "\n\n".join(
        f"## Section {number}\n\n" + "A sentence about the document. " * 24 for number in range(9)
    )
    for _ in range(2):
        html = render_kpress_view(
            source_text=text,
            source_path="long.md",
            kind="markdown",
            view="document",
            ext=".md",
            mtime_hash="toc-long",
            size=len(text.encode()),
            frontmatter={"thumbnail_url": "thumbnail.png"},
        )["html"]
        assert "data-kpress-toc-toggle" in html
        assert "data-kpress-toc-rail" not in html
        assert html.index('class="thumbnail kpress-image"') < html.index(
            'class="kpress-prose kpress-long-text"'
        )

    rules = {
        " ".join(selector.split()): declarations
        for selector, declarations in _rules_of(
            SOURCE_DIR / "builtin_plugins" / "markdown" / "markdown.css"
        )
    }
    document = ".metabrowser-markdown-document > .kpress-doc"
    layout = f"{document} > .kpress-doc-layout"
    gutter = rules[f"{document}:has(> .kpress-doc-layout > .kpress-toc)"]
    assert gutter["--kpress-doc-gutter"] == "var(--kpress-toc-toggle-clearance)"
    assert gutter["padding-inline-start"] == "0"
    toggle = rules[f"{layout} > .kpress-toc-toggle"]
    assert toggle["left"] == "auto"
    assert toggle["right"] == "0.75rem"
    toc_layout = f"{layout}:has(> .kpress-toc)"
    assert rules[toc_layout]["grid-template-areas"] == '"prose toc"'
    assert " ".join(rules[f"{toc_layout}:has(> .thumbnail)"]["grid-template-areas"].split()) == (
        '"thumbnail toc" "prose toc"'
    )
    assert rules[f"{layout} > .thumbnail"]["grid-area"] == "thumbnail"
    table = rules[f'{document} .kpress-table-wrap[data-kpress-table-scale="wide"]']
    assert rules[f".preview-pane > {layout} > .kpress-long-text > .kpress-table-wrap"] == table
    assert table["width"] == "max-content"
    assert table["min-width"] == "100%"
    assert (
        " ".join(table["max-width"].split())
        == "calc( 100cqw - 2 * (var(--content-padding-x) + var(--kpress-column-inset)) -"
        " var(--reading-inset, 0px) - var(--markdown-table-toc-space, 0px) )"
    )


def test_embedded_readme_keeps_wide_tables_inside_the_panel() -> None:
    """A clipping Overview card must leave the table's own scroll area reachable."""

    rules = {
        " ".join(selector.split()): declarations
        for selector, declarations in _rules_of(
            SOURCE_DIR / "builtin_plugins" / "markdown" / "markdown.css"
        )
    }
    embedded = (
        ".folder-overview-panel-document > .metabrowser-markdown-document > .kpress-doc "
        '.kpress-table-wrap[data-kpress-table-scale="wide"]'
    )
    assert rules[embedded]["max-width"] == "100%"
    with_toc = (
        ".metabrowser-markdown-document > .kpress-doc "
        "> .kpress-doc-layout:where(:has(> .kpress-toc)) "
        '.kpress-table-wrap[data-kpress-table-scale="wide"]'
    )
    assert rules[with_toc]["max-width"] == "100%"


def test_runtime_has_no_optional_kpress_branch() -> None:
    adapter = (SOURCE_DIR / "kpress_adapter.py").read_text(encoding="utf-8")
    server = (SOURCE_DIR / "server.py").read_text(encoding="utf-8")

    assert "KPressUnavailableError" not in adapter
    assert "KPressUnavailableError" not in server
    assert "kpress_unavailable" not in server


def _kpress_rule(css: str, selector: str) -> str:
    """The declarations of the rule whose selector list is exactly *selector*."""

    uncommented = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    for selectors, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", uncommented):
        if selectors.strip() == selector:
            return declarations
    raise AssertionError(f"KPress ships no rule for {selector!r}")


def test_pinned_kpress_owns_the_inline_code_base_style() -> None:
    css = get_static_asset("css/document.css").content.decode("utf-8")
    code_block = _kpress_rule(css, ".kpress code,\n.kpress-code")
    inline_block = _kpress_rule(css, ".kpress code:not(pre code)")
    fenced_block = _kpress_rule(css, ".kpress-code")

    assert "background: var(--kpress-doc-surface-bg);" in code_block
    assert "font-family: var(--kpress-font-mono, ui-monospace, monospace);" in code_block
    assert "font-size: var(--kpress-font-size-mono);" in code_block
    for block in (inline_block, fenced_block):
        assert "border: 1px solid var(--kpress-code-border);" in block
        assert "border-radius: var(--kpress-code-radius);" in block
    assert "padding: 0.1em 0.25em;" in inline_block


def _kpress_values(css: str, selector: str, prop: str) -> list[str]:
    """Each value KPress gives *prop* in a rule that lists exactly *selector*."""

    uncommented = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)

    def _norm(raw: str) -> str:
        return re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", " ".join(raw.split())))

    return [
        value.strip()
        for selectors, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", uncommented)
        if _norm(selector) in (_norm(one) for one in selectors.split(","))
        for value in re.findall(rf"(?:^|;)\s*{re.escape(prop)}\s*:\s*([^;]+)", declarations)
    ]


def _is_toc_entry(selector: str) -> bool:
    """Whether *selector* styles a table-of-contents entry, its link, or its title, in any
    state: the last compound starts with the tag or class, as `a.active` or `a:hover` does."""

    subject = re.split(r"\s*[>+~]\s*|\s+", selector.strip())[-1]
    return "kpress-toc" in selector and (
        re.match(r"(?:a|li)\b|\.kpress-toc-(?:title|level-\d)", subject) is not None
    )


def test_pinned_kpress_owns_the_toc_insets() -> None:
    """KPress sets each table-of-contents entry's inset, and the host restates none of it.

    KPress 0.3.6 pulled an entry's first line back by a 1em hanging indent against a
    1.3rem base, which put the text about 5px from the active bar, so Metabrowser dropped
    the indent and re-set the insets from a 0.75rem base with KPress's 0.7rem step per
    level, the CONTENTS title on the same base so it aligns with level-1 text. KPress
    0.3.8 ships exactly that, as `padding-inline-start` so a right-to-left document
    mirrors it, and the host's rules left. This fails if a release restores the hanging
    indent, the old base, or the old step, or if the host takes any of it back.
    """

    components = get_static_asset("css/components.css").content.decode("utf-8")
    uncommented = re.sub(r"/\*.*?\*/", "", components, flags=re.DOTALL)
    toc_rules = [
        (selectors.strip(), declarations)
        for selectors, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", uncommented)
        if "kpress-toc" in selectors
    ]
    insets = {
        level: _kpress_values(components, f".kpress-toc-level-{level} > a", "padding-inline-start")
        for level in range(1, 7)
    }

    assert [selectors for selectors, body in toc_rules if "text-indent" in body] == []
    assert [selectors for selectors, body in toc_rules if "padding-left" in body] == []
    # The 0.75rem base, then 0.7rem a level.
    assert insets == {
        1: ["0.75rem"],
        2: ["1.45rem"],
        3: ["2.15rem"],
        4: ["2.85rem"],
        5: ["3.55rem"],
        6: ["4.25rem"],
    }
    assert _kpress_values(components, ".kpress-toc-title", "padding-inline-start") == ["0.75rem"]

    inset = re.compile(
        r"(?:^|;)\s*(?:text-indent|padding(?:-left|-right|-inline(?:-start|-end)?)?)\s*:"
    )
    restated: list[str] = []
    for path in sorted(SOURCE_DIR.rglob("*.css")):
        css = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
        for selectors, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            for selector in selectors.split(","):
                if _is_toc_entry(selector) and inset.search(declarations):
                    restated.append(f"{path.relative_to(PROJECT_FILE.parent)}: {selector.strip()}")
    assert restated == []


def test_file_overviews_legend_rail_copies_the_kpress_toc_inset() -> None:
    """Shared companion-rail padding tokens match KPress's table-of-contents inset, so a
    release that moves it fails here.

    On a wide pane (`>= 70rem`) every Family A companion rail — File Overview's legend,
    Repo Pulse's About rail, and GitHub PR/Issue metadata rails — shares the contents'
    15rem track and inline padding via `--companion-rail-padding-start` / `-end` in
    `static/styles.css`, and File Overview's legend label gap takes the entries' 2px mark
    and 0.75rem level-1 inset (`folder/overview.css`). CSS cannot read another element's
    padding, and KPress exposes none of these as a custom property, so the copy is pinned
    on both sides. `tests/test_overview_readme_toc_chrome.py` measures alignment in Chrome.
    """

    components = get_static_asset("css/components.css").content.decode("utf-8")
    assert _kpress_values(components, ".kpress-toc", "padding") == ["0.5rem 0.7rem 1rem 1.2rem"]
    assert _kpress_values(components, ".kpress-toc a", "border-inline-start") == [
        "2px solid transparent"
    ]
    assert _kpress_values(components, ".kpress-toc-level-1 > a", "padding-inline-start") == [
        "0.75rem"
    ]

    shell = (SOURCE_DIR / "static" / "styles.css").read_text(encoding="utf-8")
    assert _kpress_values(shell, ":root", "--companion-rail-padding-start") == ["1.2rem"]
    assert _kpress_values(shell, ":root", "--companion-rail-padding-end") == ["0.7rem"]
    assert _kpress_values(shell, ":root", "--companion-rail-width") == ["15rem"]
    assert _kpress_values(shell, ":root", "--companion-rail-gap") == ["3rem"]

    overview = (SOURCE_DIR / "builtin_plugins" / "folder" / "overview.css").read_text(
        encoding="utf-8"
    )
    pulse = (SOURCE_DIR / "builtin_plugins" / "folder" / "pulse.css").read_text(encoding="utf-8")
    rail = (
        ".file-overview-body:has(.file-type-summary-legend:not([hidden])) .file-type-summary-share"
    )
    item = (
        ".file-overview-body:has(.file-type-summary-legend:not([hidden]))"
        " .file-type-summary-legend-item"
    )
    assert _kpress_values(overview, rail, "padding-inline") == [
        "var(--companion-rail-padding-start) var(--companion-rail-padding-end)"
    ]
    assert _kpress_values(overview, item, "gap") == [
        "calc(2px + 0.75rem - var(--mb-distribution-track-height))"
    ]
    assert _kpress_values(pulse, ".repo-pulse-body .repo-pulse-rail", "padding-inline") == [
        "var(--companion-rail-padding-start) var(--companion-rail-padding-end)"
    ]


def test_the_app_owns_the_palette_and_corners_of_every_kpress_fragment() -> None:
    """Every KPress fragment in the page takes the app's color and corner tokens.

    A rendered Markdown diff mounts its `article.kpress` in the diff plugin's host, not
    under `.metabrowser-kpress-host`, so a bridge keyed on that host left it in KPress's
    own palette: with 0.3.8, KPress's border and muted tones on its quote rule, quoted
    text, and code edges, KPress's text and link colors, and a darker ground than the
    page's in the dark theme. The bridge keys on `.kpress` anywhere in the page, in one place.
    `tests/test_diff_markdown_fold_chrome.py` measures the diff's quote and code against a
    document's in both themes.
    """

    bridged = {
        "--kpress-doc-bg",
        "--kpress-doc-text",
        "--kpress-doc-muted",
        "--kpress-doc-border",
        "--kpress-doc-link",
        "--kpress-doc-accent",
        "--kpress-doc-surface-hover",
        "--kpress-doc-surface-selected",
        "--kpress-code-border",
        "--kpress-radius-sm",
        "--kpress-radius-md",
        "--kpress-radius-lg",
        "--kpress-code-radius",
    }
    assert bridged <= set(PUBLIC_CSS_VARIABLES)
    assert {
        "--kpress-doc-accent",
        "--kpress-doc-surface-hover",
        "--kpress-doc-surface-selected",
    } <= set(PUBLIC_FRAGMENT_CSS_VARIABLES)
    keyed: dict[str, set[str]] = {}
    for selector, declarations in _rules_of(SOURCE_DIR / "static" / "styles.css"):
        for token in bridged & declarations.keys():
            keyed.setdefault(token, set()).add(selector)
    elsewhere = [
        f"{path.relative_to(PROJECT_FILE.parent)}: {token}"
        for path in sorted(SOURCE_DIR.rglob("*.css"))
        if path != SOURCE_DIR / "static" / "styles.css"
        for token in sorted(bridged)
        if re.search(rf"{re.escape(token)}\s*:", path.read_text(encoding="utf-8"))
    ]
    diff = (SOURCE_DIR / "builtin_plugins" / "diff" / "diff-markdown.js").read_text(
        encoding="utf-8"
    )

    assert keyed == {token: {":root .kpress", ":root .kpress-tooltip"} for token in bridged}
    assert elsewhere == []
    assert 'rendered.className = "kpress kpress-inert diff-markdown";' in diff


def test_host_bridges_one_mono_stack_into_kpress_documents() -> None:
    """Shell code and document code draw in one face.

    --font-mono and KPress's --kpress-host-font-mono hook both read --app-mono, a name
    only the host declares. A bridge through --font-mono would not reach the document:
    KPress redeclares --font-mono inside `.kpress` as var(--kpress-font-mono).
    """

    root: dict[str, str] = {}
    for selector, declarations in _rules_of(SOURCE_DIR / "static" / "styles.css"):
        if selector == ":root":
            root.update(declarations)
    tokens = get_static_asset("css/style-tokens.css").content.decode("utf-8")

    assert root["--font-mono"] == "var(--app-mono)"
    assert root["--kpress-host-font-mono"] == "var(--app-mono)"
    assert re.search(r"--kpress-font-mono:\s*var\(\s*--kpress-host-font-mono,", tokens)
    assert "--app-mono" not in tokens


def test_host_unifies_inline_and_block_code_chrome() -> None:
    """The host decides the code edge through KPress's two public tokens alone.

    KPress applies `--kpress-code-border` and `--kpress-code-radius` to inline and block
    code alike (the test above), so a host rule restating either on embedded code would
    be a second place the same decision lives.
    """

    styles = (SOURCE_DIR / "static" / "styles.css").read_text(encoding="utf-8")
    code_border = "--code-border: color-mix(in srgb, var(--border) 55%, transparent);"
    code_selector = re.compile(r"\b(?:code|pre)\b|kpress-code")
    restated = [
        selector
        for selector, declarations in _rules_of(SOURCE_DIR / "static" / "styles.css")
        if ".metabrowser-kpress-host .kpress" in selector
        and code_selector.search(selector)
        and {"border", "border-radius", "padding"} & declarations.keys()
    ]

    assert code_border in styles
    assert "--kpress-code-border: var(--code-border);" in styles
    assert "--kpress-code-radius: var(--radius-document);" in styles
    assert restated == []
    assert "--inline-code-border" not in styles


def test_kpress_host_monospace_css_never_uses_a_dotted_border() -> None:
    code_selector = re.compile(r"\b(?:code|pre|mono|monospace)\b", re.IGNORECASE)
    dotted_border = re.compile(
        r"(?:border(?:-[a-z-]+)?\s*:[^;{}]*\bdotted\b|border-style\s*:\s*dotted)",
        re.IGNORECASE,
    )
    offenders: list[str] = []
    for path in sorted(SOURCE_DIR.rglob("*.css")):
        css = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
        for selector, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if ".metabrowser-kpress-host" not in selector or not code_selector.search(selector):
                continue
            if dotted_border.search(declarations):
                offenders.append(f"{path.relative_to(PROJECT_FILE.parent)}: {selector.strip()}")
    document = get_static_asset("css/document.css").content.decode("utf-8")

    # The host sets only the edge's color; KPress names the style, and names it solid.
    assert "border: 1px solid var(--kpress-code-border);" in _kpress_rule(
        document, ".kpress code:not(pre code)"
    )
    assert "border: 1px solid var(--kpress-code-border);" in _kpress_rule(document, ".kpress-code")
    assert not offenders, f"dotted KPress-host code borders: {offenders}"


def test_host_resets_every_non_toc_kpress_scrollbar_width_rule() -> None:
    """Every non-TOC KPress ``scrollbar-width`` rule is reset under ``::-webkit-scrollbar``.

    Blink and WebKit ignore ``::-webkit-scrollbar`` whenever ``scrollbar-width`` is
    anything other than ``auto``, so a future KPress release adding ``scrollbar-width:
    thin`` to a new scroll surface would silently widen that bar unless ``styles.css``
    resets it. ``.kpress-toc`` is intentionally excluded and pinned separately by the
    print/TOC contract tests.
    """

    kpress_selectors: set[str] = set()
    for asset in ("css/document.css", "css/components.css"):
        css = get_static_asset(asset).content.decode("utf-8")
        uncommented = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
        for selector_list, declarations in re.findall(r"([^{}@]+)\{([^{}]*)\}", uncommented):
            width_match = re.search(r"scrollbar-width\s*:\s*([^;]+)", declarations)
            if width_match is None or width_match.group(1).strip() == "auto":
                continue
            for raw_sel in selector_list.split(","):
                sel = " ".join(raw_sel.split())
                if sel and sel != ".kpress-toc":
                    kpress_selectors.add(sel)

    assert kpress_selectors, "expected KPress stylesheets to declare non-TOC scrollbar-width rules"

    styles = (SOURCE_DIR / "static" / "styles.css").read_text(encoding="utf-8")
    uncommented_styles = re.sub(r"/\*.*?\*/", "", styles, flags=re.DOTALL)
    reset_match = re.search(
        r"@supports\s+selector\(::-webkit-scrollbar\)\s*\{\s*:root\s*:is\((.+?)\)\s*\{([^}]*)\}\s*\}",
        uncommented_styles,
        re.DOTALL,
    )
    assert reset_match is not None, "missing @supports selector(::-webkit-scrollbar) KPress reset"
    reset_selectors = {
        " ".join(part.split()) for part in reset_match.group(1).split(",") if part.strip()
    }
    reset_decls = reset_match.group(2)
    assert "scrollbar-width: auto;" in reset_decls
    assert "scrollbar-color: auto;" in reset_decls

    missing = sorted(kpress_selectors - reset_selectors)
    assert not missing, (
        "KPress non-TOC scrollbar-width selectors missing from styles.css ::-webkit-scrollbar reset: "
        f"{missing}"
    )


def test_kpress_renders_latex_delimiters_fenced_math_and_leading_dollar_cells() -> None:
    """KPress renders \\(...\\), block \\[...\\], ```math, inline $$, and leading-$ cells."""

    source = (
        "# Review of \\(s(11) \\ge 3.81\\)\n\n"
        "Prior work (Nagamochi \\[7\\], Stromquist \\[8\\]) stays literal.\n\n"
        "We obtain\n\\[\ns(11) \\ge \\frac{191}{50}\n\\]\n"
        "so that $$s(n + 2k + 1) \\le s(n) + 1.$$\n\n"
        "```math\ns(40) > \\frac{335427}{50000}\n```\n\n"
        "| Bound |\n| --- |\n| $g_0$ from Lemma 5.4 |\n"
    )
    rendered = render_kpress_view(
        source_text=source,
        source_path="math-delimiters.md",
        kind="markdown",
        view="document",
        ext=".md",
        mtime_hash="math-delimiters-v1",
        size=len(source.encode("utf-8")),
    )
    html = rendered["html"]
    assert any("katex" in a["public_url"] for a in rendered["assets"]["assets"])
    assert html.count('class="kpress-math kpress-math-inline"') == 2
    assert html.count('class="kpress-math kpress-math-display"') == 3
    assert "(Nagamochi [7], Stromquist [8])" in html
    assert 'class="language-math"' not in html
    assert ">$g_0$" not in html
    assert not rendered.get("diagnostics")
