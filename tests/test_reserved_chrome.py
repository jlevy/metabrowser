"""Chrome whose box is decided at first paint and does not depend on later data.

Geometry is the browser's, so these pin the rules that decide it: the slot a region
keeps while its content is absent, in line units where text sets the height, so the
same rule holds in WebKit, whose font metrics differ from Chrome's. Each region named
here moved the content beside or below it when it appeared or disappeared; the
measurements are in explorations/performance-loop/design-rule-measurements.md and the
rules' comments.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC = REPO_ROOT / "src" / "metabrowser" / "static"


def _css() -> str:
    return (STATIC / "styles.css").read_text(encoding="utf-8")


def _rule(css: str, selector: str) -> str:
    match = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match is not None, f"selector not found: {selector}"
    return match.group(1)


def _function(source: str, name: str) -> str:
    """A function declared at any depth, up to the closing brace at its own indent."""

    match = re.search(rf"(?m)^( *)(?:async )?function {name}\(", source)
    assert match is not None, name
    end = source.index(f"\n{match.group(1)}}}\n", match.start())
    return source[match.start() : end]


def test_both_panes_keep_their_scrollbar_gutter() -> None:
    """Scrollbars are classic, so primary panes hold their custom gutter whether overflowing or not.

    Firefox uses `scrollbar-gutter: stable;` with `overflow-y: auto;`. In WebKit,
    `overflow-y: auto; scrollbar-gutter: stable;` falls back to OS scroller metrics (17 px
    classic / 0 px overlay) while idle, so `@supports selector(::-webkit-scrollbar)` pairs
    every `scrollbar-gutter:` declaration across core and built-in plugin CSS with
    `overflow-y: scroll;` after its base rule and (for printed panes) before `@media print`,
    where `.preview-pane` resets to `overflow: visible;` (`mb-o81f`).
    """

    css = _css()
    stripped_css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    assert "*::-webkit-scrollbar {" in stripped_css, (
        "scrollbars are no longer classic; revisit this"
    )

    # Guard built-in plugin stylesheets too so no plugin adds an unguarded scrollbar-gutter.
    plugin_gutter_hits: list[str] = []
    for plugin_css in sorted((STATIC.parent / "builtin_plugins").glob("**/*.css")):
        stripped_plugin = re.sub(
            r"/\*.*?\*/", "", plugin_css.read_text(encoding="utf-8"), flags=re.DOTALL
        )
        if re.search(r"\bscrollbar-gutter\s*:", stripped_plugin):
            plugin_gutter_hits.append(str(plugin_css.relative_to(REPO_ROOT)))
    assert plugin_gutter_hits == [], (
        f"unguarded scrollbar-gutter in plugin CSS: {plugin_gutter_hits}"
    )

    stable_selectors = re.findall(
        r"(?m)^(\.[a-z0-9_-]+)\s*\{[^}]*scrollbar-gutter:\s*stable;[^}]*\}",
        stripped_css,
    )
    all_gutter_decls = re.findall(r"\bscrollbar-gutter\s*:", stripped_css)
    assert len(all_gutter_decls) == len(stable_selectors), (
        "every scrollbar-gutter declaration in styles.css must be a top-level single-class "
        "`scrollbar-gutter: stable;` rule paired with a ::-webkit-scrollbar override"
    )
    assert {".tree-content", ".preview-pane", ".network-status-body"} <= set(stable_selectors), (
        stable_selectors
    )

    # Locate the `@media print` block that resets `.preview-pane` to `overflow: visible;`.
    print_preview_start: int | None = None
    for media_match in re.finditer(r"@media\s+print\s*\{", stripped_css):
        depth = 1
        pos = media_match.end()
        while pos < len(stripped_css) and depth > 0:
            if stripped_css[pos] == "{":
                depth += 1
            elif stripped_css[pos] == "}":
                depth -= 1
            pos += 1
        block = stripped_css[media_match.end() : pos - 1]
        for rule_match in re.finditer(r"([^{}]+)\{([^{}]*)\}", block):
            selectors = {s.strip() for s in rule_match.group(1).split(",")}
            if ".preview-pane" in selectors and "overflow: visible;" in rule_match.group(2):
                print_preview_start = media_match.start()
                break
        if print_preview_start is not None:
            break
    assert print_preview_start is not None, (
        "missing @media print rule resetting .preview-pane to overflow: visible;"
    )

    for selector in stable_selectors:
        base_match = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", stripped_css)
        assert base_match is not None, selector
        assert "scrollbar-gutter: stable;" in base_match.group(1), selector
        webkit_rule = re.search(
            r"@supports selector\(::-webkit-scrollbar\)\s*\{\s*"
            + re.escape(selector)
            + r"\s*\{([^}]*)\}\s*\}",
            stripped_css,
        )
        assert webkit_rule is not None, f"missing ::-webkit-scrollbar override for {selector}"
        assert "overflow-y: scroll;" in webkit_rule.group(1), selector
        assert webkit_rule.start() > base_match.end(), (
            f"override for {selector} must follow base rule in cascade"
        )
        if selector in {".tree-content", ".preview-pane"}:
            assert webkit_rule.end() < print_preview_start, (
                f"override for {selector} must precede @media print"
            )
    assert "padding: 2px var(--pane-header-padding-x) 2px" in _rule(css, ".tree-item")
    assert "padding: 2px var(--pane-header-padding-x) 2px" in _rule(
        css, ".tree-item.tree-page-more"
    )


def test_every_tab_fills_one_toolbar_slot_at_one_height() -> None:
    """The top of the navigation is one toolbar slot, filled by the tab in front.

    The Files filters, the Commits tally, and the Pulls filters stand in one another's
    place at one height while each is one line, in line units, so what is under the slot
    starts at one y on every tab. The filter bar alone hid on Commits and Pulls and moved
    the panel 37 px. In a pane too narrow for a toolbar's line, it wraps rather than being
    cut or scrolled, and the slot grows by the lines it adds (`.nav-toolbar-row`); Chrome
    measures that at every pane width (tests/dom/nav-toolbar-wrap.mjs).
    """

    css = _css()
    assert "--nav-toolbar-line-height: var(--chip-height);" in css
    assert "--nav-toolbar-gap: 6px;" in css
    assert (
        "--nav-toolbar-height: calc(var(--nav-toolbar-line-height) + 2 * "
        "var(--nav-toolbar-gap) + 1px);"
    ) in css
    assert "1.5 *" in css[css.index("--chip-height: calc(") :][:120], "chips are in line units"
    toolbar = _rule(css, ".nav-toolbar")
    # One line's height at least, its lines' when it wraps; never a line it scrolls along.
    assert "min-height: var(--nav-toolbar-height);" in toolbar
    assert "white-space" not in toolbar and "overflow" not in toolbar
    assert ".nav-toolbar::-webkit-scrollbar" not in css
    assert "min-height: var(--nav-toolbar-height);" in _rule(css, ".nav-filter-bar")
    assert "display: none;" in _rule(css, ".nav-filter-bar[hidden],\n.nav-toolbar[hidden]")
    assert ".nav-filter-bar[inert]" not in css
    # The rows of controls wrap between them, a line and a gap at a time, every control one
    # line tall; in the slot a row keeps the gap above and below its lines.
    row = _rule(css, ".nav-toolbar-row")
    assert "flex-wrap: wrap;" in row and "gap: var(--nav-toolbar-gap);" in row
    assert "min-width: 0;" in row
    assert "min-block-size: var(--nav-toolbar-line-height);" in _rule(css, ".nav-toolbar-row > *")
    assert "max-block-size: var(--nav-toolbar-line-height);" in _rule(
        css, ".nav-toolbar-row > :not(.chip-group)"
    )
    in_slot = _rule(css, ".nav-toolbar > .nav-toolbar-row")
    assert "padding-block: var(--nav-toolbar-gap);" in in_slot and "flex: 1 1 auto;" in in_slot
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert '<div class="nav-filter-bar-main nav-toolbar-row">' in app
    panel = (GITHUB / "pulls-panel.js").read_text(encoding="utf-8")
    assert 'filters.classList.add("nav-toolbar-row");' in panel
    # The Commits tally is a metadata line, and one line of that is the slot's height, so in
    # the slot it keeps its own padding above and below and gives up only its inset and rule;
    # it wraps as the line does.
    tally = _rule(css, ".nav-toolbar > .nav-metadata")
    assert "padding-inline: 0;" in tally and "border-bottom: none;" in tally
    assert "padding-block" not in tally and "min-height" not in tally
    assert "flex-wrap" not in tally
    pulls = _rule(_github_css(), ".github-pulls-filters:where(.nav-toolbar > *)")
    assert "position: static;" in pulls and "padding-inline: 0;" in pulls
    assert "flex:" not in pulls and "padding-block" not in pulls
    tabs = (STATIC / "main-tabs.js").read_text(encoding="utf-8")
    activate = _function(tabs, "activateNavPanel")
    assert 'document.querySelectorAll("[data-nav-toolbar]")' in activate
    assert ".dataset.navToolbar !== panelId" in activate


def test_the_files_tree_holds_its_first_paint_until_its_toolbar_is_filled() -> None:
    """The shell ships the Files toolbar one line tall around the pending placeholder, and
    app.js fills it. In a pane too narrow for its row the filled bar wraps, and the tree
    under it, which the shell paints before any script runs, moved 30 px at the narrowest
    pane, its rows with it when they were shown first (mb-a5pa, mb-kiqm). So the tree is
    hidden while the bar holds the placeholder, unless an alert was written into it or the
    bar is behind another tab's toolbar, and app.js fills the bar just before it draws the
    tree's first rows, so no row waits. The hold ends at a bound, so a bar that is never
    filled does not hide the tree for good; its measurement is beside the rule.
    tests/test_files_totals_stable_chrome.py measures that no load shifts and that the
    tree shows at the bound when filter-controls.js fails.
    """

    css = _css()
    hold = _rule(
        css,
        ".nav-filter-bar:not([hidden]):has(.tally-pending) ~ .tree-content:not(:has(> "
        '[role="alert"]))',
    )
    assert "visibility: hidden;" in hold
    # The bound: the quiet period's own keyframes show the tree a second in.
    assert "animation: mb-delayed-loading-reveal 0s linear 1s forwards;" in hold
    reveal = re.search(r"@keyframes mb-delayed-loading-reveal \{\s*to \{([^}]*)\}", css)
    assert reveal is not None and "visibility: visible;" in reveal.group(1)
    # The placeholder the hold waits on is the one the server puts in the bar, and the bar
    # app.js draws replaces it.
    server = (REPO_ROOT / "src" / "metabrowser" / "server.py").read_text(encoding="utf-8")
    assert "pending_tally = '<span class=\"count tally-pending\"></span>'" in server
    assert 'data-nav-toolbar="files"{filter_bar_behind}>{pending_tally}</div>' in server
    assert server.index("{source_ref_row}") < server.index('id="nav-filter-bar"')
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "bar.innerHTML = main + drawer;" in _function(app, "renderNavFilterBar")
    # Filled in the task that draws the first rows, before them, so the rows are never
    # held and a landed row is scrolled to under the settled bar.
    assert "\nrenderNavFilterBar();\nrenderInitialTreeRows();\n" in app


def test_the_shortcut_strip_keeps_one_row_until_it_is_filled() -> None:
    """The strip always holds Help once filled, so before then it holds a row's height."""

    rule = _rule(_css(), ".nav-shortcut-hints[hidden]")
    assert "visibility: hidden;" in rule
    assert "display: none" not in rule
    # A keycap is 1.5 lines of the strip's own type, so the reservation is in line units:
    # the row's height token, which the chevron is placed on too (mb-yw18), plus the rule.
    assert "min-height: calc(1px + var(--nav-shortcut-row-height));" in rule, rule
    assert re.search(
        r"--nav-shortcut-row-height: calc\([^;]*1\.5 \* var\(--kbd-font-size\)\);", _css()
    )
    keycap = _rule(_css(), ".kbd")
    assert "line-height: 1.5;" in keycap
    assert "font-size: var(--kbd-font-size);" in keycap
    assert "--kbd-font-size: var(--ui-small-font-size);" in _css()
    assert "font-size: var(--kbd-font-size);" in _rule(_css(), ".nav-shortcut-hints")


def _view_tab_markup() -> str:
    composition = (STATIC / "view-composition.js").read_text(encoding="utf-8")
    return _function(composition, "renderTabs")


def test_every_file_has_a_view_tab_bar() -> None:
    """A kind with one view, or none, starts its content where a kind with two does."""

    render = _view_tab_markup()
    # Only the view keys wait for a second view; the bar itself does not. The one test of
    # the length past "any views" is the key gate, and the gate decides only the key.
    lengths = re.findall(r"views\.length\s*(?:[<>]=?|[!=]==)\s*\d+", render)
    assert lengths == ["views.length === 0", "views.length > 1"], lengths
    assert [line.strip() for line in render.splitlines() if "keyedBar" in line] == [
        "const keyedBar = views.length > 1;",
        '(keyedBar ? viewKey : "") +',
    ], "keyedBar gates something besides the key"
    assert '<div class="tab-bar" role="tablist">' in render
    assert '<span class="tab-btn tab-slot">&nbsp;</span>' in render
    slot = _rule(_css(), ".tab-slot")
    # It takes a tab's padding and type from .tab-btn, and a button's line-height.
    assert "visibility: hidden;" in slot
    assert "line-height: normal;" in slot


def test_only_a_bar_of_two_views_carries_their_keys(tmp_path: Path) -> None:
    """A lone view's tab has no other view to switch to, so it publishes no key.

    The server already strips such a key (``keymap.live_view_keys``), so no page it serves
    can show the gate. Render the compositor's markup on a list of one view and a list
    of two, each declaring a key.
    """

    script = tmp_path / "view-tab-bar.js"
    script.write_text(
        "const fs = require('node:fs');\n"
        "const vm = require('node:vm');\n"
        "const window = {};\n"
        "vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), {window});\n"
        "const lists = [\n"
        "  [{ id: 'source', label: 'Source', key: 's' }],\n"
        "  [{ id: 'rendered', label: 'Document', key: 'd' }, { id: 'source', label: 'Source', key: 's' }],\n"
        "];\n"
        "for (const views of lists) {\n"
        "  const prepared = views.map((view) => ({view, renderer: null}));\n"
        "  console.log(window.MetabrowserViewComposition.renderTabs(prepared, views[0].id, String));\n"
        "}\n",
        encoding="utf-8",
    )
    one, two = subprocess.run(
        [require_node(), str(script), str(STATIC / "view-composition.js")],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout.splitlines()
    assert one.startswith('<div class="tab-bar" role="tablist"><button class="tab-btn active"')
    assert 'role="tab" aria-selected="true" data-tab="source"' in one
    assert "data-view-key" not in one
    assert re.findall(r'data-view-key="(\w)"', two) == ["d", "s"]


def test_print_takes_no_slot_in_the_header_or_the_document() -> None:
    """The print button left the header, and in the document's card it reserves nothing.

    In the header it came and went with the view, so it kept a hidden slot: toggling
    `hidden` alone had moved the size label 32 px on a view switch. It is now in the
    rendered document's card (mb-07a1), absolute in the card's padding, so it has no slot
    to keep; tests/dom/document-print-chrome.mjs measures that nothing moves.
    """

    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "file-header-print" not in app
    assert "updatePrintButton" not in app
    assert ".file-header-print" not in _css()
    markdown = (STATIC.parent / "builtin_plugins" / "markdown" / "markdown.css").read_text(
        encoding="utf-8"
    )
    rule = _rule(markdown, "  .metabrowser-markdown-document .metabrowser-print-indicator")
    assert "position: absolute;" in rule


def test_a_runs_status_badge_is_as_wide_as_its_widest_label() -> None:
    """Live becomes Run ended in place; the badge's slot is the widest label's from the start.

    A sizer of every label the badge can show sits beside it in a one-column grid, at no
    height. As a pseudo-element of the inline-block badge the sizer was laid beside the
    label, and Run ended arriving widened the badge and moved the header. The header Chrome
    session checks that nothing moves (tests/dom/github-pull-header-chrome.mjs).
    """

    css = _css()
    # The view header draws the badge (view-header.js); the live tail in app.js relabels it.
    header = (STATIC / "view-header.js").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    labels = set(re.findall(r'badge-(?:running|live|completed|failed)">([^<]+)<', header))
    labels |= set(re.findall(r'badge\.textContent = "([^"]+)"', app))
    assert labels == {"Running", "Live", "Done", "Failed", "Run ended"}, labels
    sizers = re.search(r"const RUN_STATUS_SIZERS = \[([^\]]*)\]", header)
    assert sizers is not None
    assert set(re.findall(r'"([^"]+)"', sizers.group(1))) == labels
    render = _function(header, "renderBadges")
    assert (
        '<span class="file-header-badge-slot">${statusBadge}${RUN_STATUS_SIZERS}</span>' in render
    )
    slot = _rule(css, ".file-header-badge-slot")
    assert "display: inline-grid;" in slot and "flex-shrink: 0;" in slot
    assert "justify-self: stretch;" in _rule(css, ".file-header-badge-slot > .file-header-badge")
    sizer = _rule(css, ".file-header-badge-slot > .file-header-badge-sizer")
    assert "block-size: 0;" in sizer and "visibility: hidden;" in sizer
    assert "::after" not in css.split(".badge-completed {")[0].split("/* A run's status badge")[-1]


GITHUB = REPO_ROOT / "src" / "metabrowser" / "builtin_plugins" / "github"


def _github_css() -> str:
    return (GITHUB / "styles.css").read_text(encoding="utf-8")


def test_a_title_holds_two_lines_and_never_more() -> None:
    """A pull request's title was 1 to 3 lines, 30 px each, under the tab bar's feet.

    It is cut short at two lines. A record's title is its own one or two lines, and the
    author's line is `--page-title-gap` under it: a held second line stood between a one-line
    title and its author, 36.5 px of space where a two-line title had 6 (mb-wcbc). The commit
    view's subject is the same heading, and holds no line either. The title while the record
    is on its way, where the Pulls tab has no row to title it with, holds two, the most a
    record's title takes, and a record seen landing on it keeps them
    (`.github-pull-title-held`, set by pull-page.js), so the record lands moving nothing
    (review A on #608).
    """

    css = _github_css()
    assert not re.search(r"(?m)^\.github-pull-title\s*\{", css)
    assert "min-height" not in _rule(css, ".github-pull-title-with-state")
    clamp = _rule(css, ".github-pull-title-text")
    assert "-webkit-line-clamp: 2;" in clamp and "line-clamp: 2;" in clamp
    assert "overflow: hidden;" in clamp
    cold = _rule(css, ".github-pull-title:not(.github-pull-title-with-state)")
    assert "-webkit-line-clamp: 2;" in cold and "line-clamp: 2;" in cold
    assert not re.search(r"(?m)^\.git-commit-subject\.page-heading\s*\{", _css())


def test_the_state_row_is_one_line_held_by_a_strut() -> None:
    """Tier 2 unites author, action, ages, comments, note, and stack chip; Tier 4 holds branches + Browse code."""

    css = _github_css()
    meta = _rule(css, ".github-pull-meta")
    assert "flex-wrap: nowrap;" in meta and "white-space: nowrap;" in meta
    primary = _rule(css, ".github-pull-meta-primary")
    assert "flex-wrap: nowrap;" in primary and "min-width: 0;" in primary
    details = _rule(css, ".github-pull-meta-details")
    assert "min-width: 0;" in details and "overflow: hidden;" in details
    # Tier 4 holds `<head> → <base>` on the left and `Browse code` on the right, wrapping
    # cleanly on ultra-narrow viewports so long branch names never collide with Browse code.
    branches = _rule(css, ".github-pull-branches")
    assert "flex-wrap: wrap;" in branches and "justify-content: space-between;" in branches
    assert "min-width: 0;" in branches
    assert ".github-pull-meta .git-ref" not in css
    assert ".github-pull-branches .git-ref" not in css
    # The sentence gives way in its action first.
    action = _rule(css, ".github-pull-meta-details > .github-pull-action")
    assert "flex: 0 1000 auto;" in action and "min-width: 0;" in action
    # The author gives way next, down to its avatar's box and a little of the name.
    author = _rule(css, ".github-pull-meta-details > .github-pull-identity")
    assert "flex: 0 100 auto;" in author and "overflow: hidden;" in author
    floor = "min-width: calc(var(--actor-avatar-size) + var(--actor-identity-gap) + 1.75em);"
    assert floor in author
    assert ":has(.github-pull-avatar)" not in css
    name = _rule(css, ".github-pull-meta-details .github-pull-author")
    assert "min-width: 0;" in name and "text-overflow: ellipsis;" in name
    strut = _rule(css, ".github-pull-stack-strut")
    assert "width: 0;" in strut and "visibility: hidden;" in strut
    assert "block-size: var(--badge-height);" in strut
    page = (GITHUB / "pull-page.js").read_text(encoding="utf-8")
    ui = (GITHUB / "github-ui.js").read_text(encoding="utf-8")
    assert "btn github-pull-stack-trigger github-pull-stack-strut" in ui
    # Tier 2's parts live in `pageHeaderParts` (`github-ui.js`), shared across PR, Issue, and Stack.
    assert 'row: h("div", { class: "github-pull-meta page-header-line" }, [lead]),' in ui
    assert 'const primary = h("span", { class: "github-pull-meta-primary" }, [details]);' in ui
    assert 'const lead = h("span", { class: "github-pull-meta-lead" }, [primary, note]);' in ui
    # Ages give way first (`flex-shrink: 100000`) while trailing links (`flex: none`) stay whole.
    ages = _rule(css, ".github-pull-meta-primary > .github-pull-ages")
    assert "text-overflow: ellipsis;" in ages and "min-width: 0;" in ages
    assert "flex: none;" in _rule(css, ".github-pull-meta-primary > .github-pull-ages-links")
    assert "placeChildren(stateRow, [meta.lead, metaStrut]);" in page
    assert "github-pull-refresh" not in page and "github-pull-refresh" not in css
    assert 'h("div", { class: "github-pull-branches page-header-line" })' in ui


def test_the_state_badge_is_as_wide_as_the_widest_state() -> None:
    """State and readiness badges size naturally without invisible sizer padding."""

    css = _github_css()
    states = (GITHUB / "pull-state.js").read_text(encoding="utf-8")
    labels = re.findall(r'label: "([A-Z][a-z]+)"', states)
    assert set(labels) == {"Open", "Draft", "Merged", "Closed"}, labels
    page = (GITHUB / "pull-page.js").read_text(encoding="utf-8")
    assert 'const stateSlot = h("span", { class: "github-pull-state-slot" });' in page
    assert "badgeSizers" not in page
    assert "readinessSizers" not in page
    slot = _rule(css, ".github-pull-state-slot")
    assert "display: inline-flex;" in slot and "flex: none;" in slot
    readiness = _rule(css, ".github-pull-readiness-slot")
    assert "display: inline-flex;" in readiness and "flex: none;" in readiness
    assert ".github-pull-badge-sizer" not in css
    assert ".github-pull-badge::before" not in css and ".github-pull-badge::after" not in css


def test_labels_have_a_row_while_unknown_or_present() -> None:
    """Tier 3 unites state badges, readiness/type badges, and GitHub labels in one wrapping row.

    Always present from first paint through settled so unlabelled PRs, Issues, and Stacks
    keep zero vertical shift on landing.
    """

    css = _github_css()
    rule = _rule(css, ".github-pull-labels")
    assert "flex-wrap: wrap;" in rule
    assert "overflow" not in rule
    labels = _rule(css, ".github-pull-label-list")
    assert "flex-wrap: wrap;" in labels and "min-width: 0;" in labels
    page = (GITHUB / "pull-page.js").read_text(encoding="utf-8")
    ui = (GITHUB / "github-ui.js").read_text(encoding="utf-8")
    # The row is the header's builder's (`pageHeaderParts` in github-ui.js).
    assert 'labels: { row: h("div", { class: "github-pull-labels" }, [list]), list },' in ui
    # Both loaded and cold headers keep Tier 3 directly beneath Tier 2 (`stateRow`).
    assert "children.push(titleRow, stateRow, labelsRow, branchesRow);" in page
    assert "children.push(stateRow, labelsRow, branchesRow);" in page


def test_the_stack_chip_ends_the_row_of_ages_under_the_number() -> None:
    """Stack buttons sit on line 1 in `.github-pull-title-row` beside View on GitHub (`mb-wzpf`).

    Matching View on GitHub's 24 px height (`--view-header-counterpart-height`) and 16 px icon
    (`--counterpart-icon-size`), `.github-pull-stacks` hides on non-stacked PRs so non-stacked
    headers leave zero trailing gap before `.view-header-end`. `tests/dom/github-pull-header-chrome.mjs`
    and `HeaderLayoutWebKitTests.swift` measure exact centerline and height parity.
    """

    css = _github_css()
    page = (GITHUB / "pull-page.js").read_text(encoding="utf-8")
    assert "placeChildren(titleRow, [title, stackColumn, counterpartSlot]);" in page
    title_row = _rule(css, ".github-pull-title-row")
    assert "position: relative;" in title_row
    assert "minmax(min(100%, 7.5rem), 1fr)" in title_row
    assert "grid-auto-columns: minmax(0, auto);" in title_row
    stacks = _rule(css, ".github-pull-stacks")
    assert "display: flex;" in stacks and "min-width: 0;" in stacks
    assert (
        "block-size: calc(var(--page-title-font-size) * var(--page-title-line-height));" in stacks
    )
    assert "display: none;" in _rule(css, ".github-pull-stacks[hidden]")
    trigger = _rule(css, ".github-pull-stack-trigger")
    assert "block-size: var(--view-header-counterpart-height);" in trigger
    trigger_icon = _rule(css, ".github-pull-stack-trigger > .github-pull-stack-icon")
    assert "width: var(--counterpart-icon-size);" in trigger_icon
    assert "height: var(--counterpart-icon-size);" in trigger_icon
    lead = _rule(css, ".github-pull-meta-lead")
    assert "margin-inline-start" not in lead
    assert "padding-inline-end" not in _rule(css, ".github-pull-meta")
    assert "flex: 1 1 0;" in lead and "max-width: max-content;" in lead
    position = _rule(css, ".github-pull-stack-trigger > .github-pull-stack-position")
    assert "min-width: 0;" in position and "text-overflow: ellipsis;" in position
    menu = _rule(css, ".github-pull-stack-menu")
    assert "inset-inline-end: 0;" in menu and "inset-inline-start" not in menu
    assert "var(--view-header-counterpart-height)" in menu


def test_the_freshness_note_ends_the_authors_row_in_a_slot_of_its_widest_age() -> None:
    """One time, on the author's row, whole or gone, and the age ticking moves nothing (mb-ne91).

    The note's slot is one grid cell holding the note and a hidden copy at its widest age, so
    its width is the same from "just now" to "59 min ago". The row's lead wraps, so a note
    that cannot be whole beside the sentence leaves the line, dot and all, and the sentence
    keeps its width; github-pull-header-chrome.mjs measures both (A2 of review A on #506).
    """
    css = _github_css()
    note = _rule(css, ".github-pull-note")
    assert "color: var(--muted);" in note and "flex: 0 1 auto;" in note
    assert "min-width: 0;" in note
    lead = _rule(css, ".github-pull-meta-lead")
    for declaration in ("flex-wrap: wrap;", "height: 1lh;", "overflow: hidden;", "min-width: 0;"):
        assert declaration in lead, declaration
    assert "display: none;" in _rule(css, ".github-pull-meta-details[hidden]")
    assert "display: none;" in _rule(css, ".github-pull-note[hidden]")
    slot = _rule(css, ".github-pull-freshness-slot")
    assert "display: inline-grid;" in slot and "minmax(0, max-content)" in slot
    sizer = _rule(css, ".github-pull-freshness-sizer")
    assert "grid-area: 1 / 1;" in sizer and "visibility: hidden;" in sizer
    assert "font-variant-numeric: var(--tabular-numerals);" in sizer
    assert "grid-area: 1 / 1;" in _rule(css, ".github-pull-freshness-slot > .github-pull-freshness")
    page = (GITHUB / "pull-page.js").read_text(encoding="utf-8")
    ui = (GITHUB / "github-ui.js").read_text(encoding="utf-8")
    note = 'const note = h("span", { class: "github-pull-note" }, [\n    sep,\n'
    assert note in ui, "Refresh is not in the note, which can leave the line"
    # A note cut short, alone on the row before a record, carries its text as a tooltip.
    assert "const line = tipWhenCut(" in ui
    # One time, never two: no "Checked … · fetched …".
    assert "Checked ${" not in page and "Checked ${" not in ui


def test_the_status_row_is_one_line_there_while_it_has_something_to_say() -> None:
    css = _github_css()
    status = _rule(css, ".github-pull-status")
    assert "flex-wrap: nowrap;" in status
    assert "display: none;" in _rule(css, ".github-pull-status[hidden]")
    assert "font-variant-numeric: var(--tabular-numerals);" in _rule(css, ".github-pull-freshness")
    # The offers end the row, so a message's width moves none of them.
    end = _rule(css, ".github-pull-status-end")
    assert "margin-inline-start: auto;" in end and "flex: 0 1 auto;" in end
    # An offer's sentence gives way before its control; what that lays out to, at every
    # pane width, is checked in Chrome (tests/test_github_pull_header_chrome.py).
    assert "text-overflow: ellipsis;" in _rule(css, ".github-pull-offer-text")
    assert "flex: none;" in _rule(css, ".github-pull-offer > :is(button, a)")
    page = (GITHUB / "pull-page.js").read_text(encoding="utf-8")
    ui = (GITHUB / "github-ui.js").read_text(encoding="utf-8")
    # The row is a metadata line, a line of the page header's body size tall (mb-2u08,
    # mb-kisi), which its class sets (`.page-header-line`): its controls are text actions, a
    # line tall, never bordered .btn boxes, which made it 26 px against 18.
    assert "font-size" not in status
    assert 'h("div", { class: "github-pull-status page-header-line" })' in ui
    # Whether it shows is read from what the paint put on it, not from the DOM (A4 of review A
    # on #506); the browserless sessions hold it (github-pull-page-mount-behavior.js).
    assert "status.hidden = noteRow && statusText.length === 0 && ending.length === 0;" in page
    # The page has no Refresh of its own (mb-ablv): the status row's remedy, Retry or Fetch,
    # is a text action first among the offers at its end, never cut short.
    assert 'class: "github-pull-text-action github-pull-remedy"' in ui
    assert "btn github-pull-remedy" not in page and "btn github-pull-remedy" not in ui
    assert "flex: none;" in _rule(css, ".github-pull-status-end > .github-pull-remedy")
    # Shown while the row says what it is for, and while a refresh it asked for has not yet
    # started, disabled, keeping its number (B2 of review B on #506).
    assert "const remedyShown = asks && (model.canRefresh || waiting);" in page
    assert 'remedy.setAttribute("aria-disabled", "true");' in page
    waits = _rule(css, '.github-pull-text-action[aria-disabled="true"]')
    assert "color: var(--muted);" in waits and "cursor: default;" in waits
    assert "if (model.canRefresh) {" not in page
    assert 'h("span", { class: "github-pull-status-end" })' in ui
    assert "placeChildren(end, ending);" in page
    assert 'status.append(h("span", { class: "github-pull-offer" }' not in page
    # A failure carries its remedy, so it is the one text the row lets wrap.
    failed = _rule(css, ".github-pull-status.github-pull-status-failed")
    assert "flex-wrap: wrap;" in failed and "white-space: normal;" in failed
    # A rate limit's hold asks nothing of the reader and lifts by itself: it is said in the
    # note's place, so it adds no line (A3 of review A on #506).
    assert "model.failure !== null && model.failureHold !== true" in page
    assert "model.failureHold = true;" in page
    assert "? (hold ?? model.freshness)" in page


def test_the_pulls_metadata_uses_the_shared_line_boxes() -> None:
    """Each is a metadata line, which reserves its own line box (`.nav-metadata`)."""

    line = _rule(_css(), ".nav-metadata")
    assert "min-height: 1lh;" in line and "box-sizing: content-box;" in line
    css = _github_css()
    # The repository total gives way on the shared line, keeping the state tally visible.
    assert ".github-pulls-status {" not in css
    total = _rule(css, ".github-pulls-total-line")
    assert "white-space: nowrap;" in total
    assert "text-overflow: ellipsis;" in _rule(css, ".github-pulls-total-lead")
    assert "flex: none;" in _rule(css, ".github-pulls-total-scope")
    assert ".github-pulls-connection" not in css
    panel = (GITHUB / "pulls-panel.js").read_text(encoding="utf-8")
    assert "status.hidden" not in panel and "connection.hidden" not in panel
    assert 'h("p", { class: "github-pulls-status nav-metadata" })' in panel
    assert "mb.mountOperationalStatus(" in panel


def test_the_pulls_rows_use_inline_ages_and_filter_counts_keep_their_widths() -> None:
    css = _github_css()
    columns = re.search(r"grid-template-columns:\s*([^;]*);", _rule(css, ".github-pulls-row"))
    assert columns is not None
    # A pull request's link is one column, its run and its last line, across the row from the
    # state icon in the slot to the row's end (mb-85op, mb-pw8t); a stack's row is one line,
    # its chevron's slot, its heading, and the age's column a pull request's last line has
    # (mb-tvhs).
    # The state icon is the tree's one icon slot (mb-hmv7), on the row's inset, with no empty
    # slot before it (mb-3vil); a stack's row has one too, its chevron's.
    assert " ".join(columns.group(1).split()) == "minmax(0, 1fr)"
    stack_columns = re.search(
        r"grid-template-columns:\s*([^;]*);",
        _rule(css, ".github-pulls-row.github-pulls-stack-row"),
    )
    assert stack_columns is not None
    assert stack_columns.group(1) == "var(--tree-icon-slot) minmax(0, 1fr)"
    tail = _rule(css, ".github-pulls-row > .github-pulls-tail")
    assert "display: flex;" in tail
    assert "gap: var(--tree-inline-age-gap);" in tail
    assert "margin-inline-start: var(--tree-inline-age-gap);" in _rule(
        _css(), ".tree-item-age-inline"
    )
    # The rows' one gap and the text column's offset, which every indent sums (A8 of review A
    # on #506).
    assert "column-gap: var(--github-pull-row-gap);" in _rule(css, ".github-pulls-row")
    assert "  --github-pull-row-gap: var(--tree-icon-gap);\n" in css
    column = (
        "--github-pull-row-text-column: calc(var(--tree-icon-slot) + var(--github-pull-row-gap));"
    )
    assert column in css
    assert "var(--tree-icon-slot) + 6px" not in css
    # Inline control tallies on Pulls/Issues filter chips use the shell's shared
    # `.control-tally` primitive with uniform `--control-tally-gap` spacing (never
    # fixed `min-width` + right alignment, which opens a wide gap after short counts).
    assert ".github-pulls-filters .count" not in css
    shell_css = _css()
    tally_rule = _rule(shell_css, ".control-tally,\n.tab-btn[data-count]::after")
    assert "margin-inline-start: var(--control-tally-gap);" in tally_rule
    assert "font-variant-numeric: var(--tabular-numerals);" in tally_rule
    assert "color: var(--muted);" in tally_rule
    assert "min-width:" not in tally_rule
    assert "text-align:" not in tally_rule
    pending_rule = _rule(
        shell_css,
        ".control-tally.tally-pending,\n.control-tally.tally-pending.tally-pending-narrow",
    )
    assert "width: 2.5ch;" in pending_rule


def test_a_pulls_rows_title_comes_first_and_runs_to_the_end() -> None:
    """Row 1 holds title + upper-right #N; Row 2 holds avatar, age, comments, and lower-right diff toggle."""

    panel = (GITHUB / "pulls-panel.js").read_text(encoding="utf-8")
    assert "[heading, tail, said]," in panel
    build = _function(panel, "buildRow")
    assert 'h("span", { class: "github-pulls-tail" }, [run.by, updated, change])' in build
    toggle = build[build.index('{ class: "github-pulls-change disclosure-toggle collapsed"') :]
    assert toggle.index("changeLine,") < toggle.index('"github-pulls-toggle"')
    css = _github_css()
    assert re.search(
        r"\.github-pulls-row > \.github-pulls-heading,\s*\.github-pull-stack-member\s*"
        r"\{[^}]*grid-template-columns: var\(--tree-icon-slot\) minmax\(0, 1fr\) auto;",
        css,
    )
    copy = _rule(css, ".github-pull-row-copy")
    assert "overflow-wrap: anywhere;" in copy and "white-space: normal;" in copy
    assert "line-clamp" not in copy
    end = _rule(css, ".github-pull-row-end")
    assert "align-self: start;" in end and "white-space: nowrap;" in end
    assert ".github-pulls-heading > .github-pulls-tail" not in css
    assert "--github-pulls-lines-room: 5.6em;" in _rule(css, ".github-pulls-row")
    assert "width: var(--github-pulls-lines-room);" in _rule(css, ".github-pulls-change-pending")
    assert "margin-inline-start: 0.25em;" in _rule(
        css, ".github-pulls-change > .github-pulls-toggle"
    )
    # Where the line has no room for the lines, they give way whole to an ellipsis, never
    # broken onto a second line, and the chevron and the age stay.
    line = _rule(css, ".github-pulls-change > .github-pulls-change-line")
    assert "overflow: hidden;" in line and "text-overflow: ellipsis;" in line
    assert "flex-wrap: nowrap;" in _rule(
        css, ".github-pulls-change > .github-pulls-change-line > .change-line"
    )
    assert "flex: none;" in _rule(css, ".github-pulls-toggle")
    assert ".github-pulls-byline" not in css and ".github-pulls-when" not in css
    # Nothing of the row's old change line is left: no grid of its own, no line that gives way.
    for gone in (".github-pulls-meta", ".github-pulls-line", ".github-pulls-change > :is("):
        assert gone not in css, gone
    assert re.findall(r"(?m)^(\.github-pulls[^{\n]*)\{[^}]*grid-row: 2;", css) == []
