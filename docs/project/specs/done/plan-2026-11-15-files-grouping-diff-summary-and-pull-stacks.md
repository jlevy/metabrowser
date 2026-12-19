# Feature: Files Grouping, a Diff Summary, Pull Stack Groups, and the Conversation Timeline

**Date:** 2026-11-15 (last updated 2026-11-17)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Done, merged after 0.12.0, so it first ships in the next release.
The stack’s last pull request, #479, merged on 2026-11-16 (UTC), and the three of its
own on `main` (#487, #484, and #491) on 2026-11-17 (UTC).

## Overview

Nine changes from the owner’s requests of 2026-11-15, a follow-up on the Files Group by
menu, a rule for tooltips, the Conversation’s rhythm and headings, a rule for commit and
pull request titles, navigation that reveals the item, label colors, Group by’s speed on
a large folder, a design-system consistency pass over all of them, a Pulls row’s two
lines, one Diff summary at a page’s top, a cached label set, and a Diff summary that
opens in the page’s flow, from the same day.
Six more followed from later requests: heading tallies, a diff toolbar with no rule and
count summaries with bold numbers, the pull request header’s lines and its Diff
summary’s wait, Home, a comparison kept and read ahead, and the Diff summary’s status
letters. They landed as one native GitHub stack of twenty-eight pull requests on `main`,
all merged:

1. **Menus:** one pattern for groups inside a menu, with group headings at the row
   inset, and filter menus that fit their rows and the window.
2. **Files:** a Group by menu becomes the Files tab’s main control, with Show ignored
   beside it (`mb-x1h6`), and the three filters move into the drawer.
3. **Rendered Markdown diffs:** the unchanged-blocks fold expands in place, with no
   border.
4. **Diff summary:** one collapsible tree of changed files with folder roll-ups,
   replacing the count line at the top of a multi-file diff.
5. **Pulls:** the pull requests of each native stack grouped under a “Stack #N” row,
   always on (`mb-vmwh`); rows that name no branches (`mb-ghff`) and put a member’s
   place before its number (`mb-dzsi`); one tighter slot for a row’s chevrons and icons
   (`mb-hmv7`); and pull request numbers in bold (`mb-vrvs`).
6. **Conversation and header:** a pull request’s commit rows match its comments in size
   and spacing, with a timeline line joining them (`mb-xz1r`); and its page header gives
   the branches a line of their own (`mb-fon5`), leads the row of ages with the state
   badge (`mb-4ydo`), ends the author’s row with the stack chip (`mb-cf0l`), and starts
   the title at the left edge with its number at the right (`mb-z416`).
7. **Sans headings:** an h2 in sans Markdown (chrome prose, or a document under the sans
   reading font) is upright; serif documents keep the italic.
8. **Stack keys:** Control-N and Control-P walk a pull request’s stack, freeing `N` and
   `P`, and `P` then opens the Pulls tab.
9. **Narrow toolbars:** the navigation’s toolbars and its tab bar wrap when the pane is
   too narrow for them, by one design-system rule with a set line height (`mb-nm4z`).
10. **Group by menu:** its rows read “By age” and “By file type”, as its closed trigger
    does (`mb-4mir`); `A`, `T`, and `N` choose them while it is open (`mb-ibo4`); and
    every key that opens a menu puts focus in it (`mb-spqw`).
11. **Tooltips:** the Pulls column shows no tooltips, and elsewhere a tooltip appears
    only when it adds information that is not already visible (`mb-8mpo`).
12. **Conversation rhythm and headings:** every two consecutive events are one token
    apart (`mb-w7rt`), and every event’s heading reads “author verb age”, with a chip
    only for a review state the verb does not say (`mb-novh`).
13. **Title prefixes:** a conventional-commit prefix that starts a commit’s or a pull
    request’s title, such as `feat(ledger):`, is regular weight and the rest bold,
    wherever a title appears (`mb-z57p`).
14. **Navigation reveals the item:** every route to an item reveals it in its tab
    (`mb-6y0g`).
15. **Label colors:** a pull request’s labels are colored as github.com colors them, at
    our chip’s size, with a label’s description as its tooltip (`mb-9qob`).
16. **Group by speed:** every group is read from one pass over the index (`mb-navs`),
    and a choice shows at once and while it waits (`mb-75l5`).
17. **Consistency in code:** what a design-system review of changes 1 to 16 found in
    their code and stylesheets, fixed in place (`mb-xlla`, under `mb-r5jr`).
18. **Consistency in docs:** what the same review found in the design system, the user
    docs, this plan, and the CHANGELOG, whose Unreleased block then reads as one change
    from 0.12.0 (`mb-vg55`).
19. **Pulls rows:** a Pulls row’s first line is its chevron, state icon, stack place,
    number, author, and age, and its second the whole title alone to the pane’s edge
    (`mb-lkkt`, `mb-3cbf`).
20. **Diff summary at the top:** a commit’s page and a pull request’s page each show one
    Diff summary, collapsed, at the page’s top, whose header is the counts of files and
    lines, in place of a commit’s stats block and of the summary in Changes (`mb-pb35`).
21. **Label color cache:** each repository’s whole label set is cached, so a label a
    record cached before label colors names alone is colored on first paint (`mb-varu`).
22. **Diff summary in the flow:** an opened Diff summary has no scroll bar of its own
    and grows in the page’s flow, drawing the rows in view, and its tree steps in from
    its header one `--tree-indent` a level, as nested rows do elsewhere (`mb-hi4l`).
23. **Heading tallies:** a group or section heading’s tally sits beside its name after “
    · ”, in one shell primitive, and a Pulls stack group’s row shows none (`mb-mcjd`,
    `mb-yk0i`).
24. **Toolbar rule and bold counts:** a diff’s toolbar draws no rule under the Split |
    Unified chooser (`mb-a073`), and every count summary bolds its numbers and keeps its
    words regular (`mb-roa9`).
25. **Header lines and the summary’s wait:** a pull request’s freshness line is one of
    its header’s metadata lines, with text actions, and a pull request with no labels
    has no labels row (`mb-2u08`); the header’s Diff summary row holds the pending
    placeholder while its comparison is read (`mb-onr2`).
26. **Home:** the folder’s name at the top of the navigation, `0`, and Shift-0 show the
    folder’s home view as a fresh load shows it, in the page (`mb-5lzl`).
27. **Comparison kept and read ahead:** a pull request’s comparison is kept for the
    document, so a revisit draws its Diff summary in the paint that shows its record,
    and the Pulls tab reads ahead the comparisons a reader is likely to open next
    (`mb-neg9`).
28. **Diff summary letters:** the Diff summary’s header says each status as the letter
    its rows carry, in its status’s color, with muted dots and commas (`mb-vb51`); a
    commit’s hover card says its changes in the same words (`mb-khm6`); and the brief
    change line is one component (`mb-9ekj`, its first half).

Three more pieces of this work landed as pull requests of their own on `main`, outside
the stack, each with its row in [Stack Order](#stack-order) and its phase: the brief
change line in each Pulls stack heading, the second half of `mb-9ekj` (#484); a Pulls
row’s third line, its pull request’s brief change line, which carries the row’s chevron
for its changed files (`mb-3zc8`, #491); and one header design for a commit’s page and a
pull request’s page (`mb-26zj`, #487).

Each change has a bead under epic `mb-eevh` that quotes the owner’s words verbatim.
This plan records the decisions that cross beads, the stack order, and what each pull
request must prove.

## Goals

- **Menus** (`mb-s6vu`, `mb-1wfn`):
  - A menu group’s heading sits at the menu’s row inset, not indented to the rows’
    labels.
  - Every menu that groups rows uses one documented pattern that plugins can reach.
  - The Files type filter menu takes its natural height, up to about 16 rows, and always
    stays inside the window.
- **Files Group by** (`mb-sogv`):
  - “Group by” leads the Files filter row, and Show ignored follows it (`mb-x1h6`). Its
    values are No grouping (the default), By age, and By file type, which read the same
    in the menu and on its closed trigger (`mb-4mir`).
  - The three filters (Modified within, File type, Minimum file size) move into the
    chevron drawer.
  - When grouping is on, the tree splits into headed sections.
    Each section holds a full tree of the items in its group, under the active filters.
  - File type groups list Documentation before Code, in the filter and in Group by
    alike.
- **Diff fold** (`mb-m5dd`): a rendered Markdown diff’s “N unchanged blocks” fold has no
  border or box, and opening it shows the hidden blocks in place.
- **Diff summary** (`mb-epw2`):
  - Every multi-file diff opens with a Diff summary, collapsed by default.
  - Its header reads like “35 files changed · 2 A, 3 D, 30 M · +1,234 −3,423” (Phase
    28).
  - Opened, it is the tree of changed files the Pulls tab shows under a pull request,
    and a closed folder shows its rolled-up line counts.
- **Pull stack groups** (`mb-cm61`, `mb-vmwh`): the Pulls tab groups the pull requests
  of each native stack under a “Stack #N” row, whenever the stacks are known.
  The row is open by default and holds the stack’s pull requests, each of which still
  opens to its changed files.
- **Conversation timeline** (`mb-g3ao`):
  - Commit rows use the same type scale and spacing as the comments and reviews around
    them.
  - A timeline line joins the commits, comments and reviews, the way GitHub’s pull
    request page does.
- **Sans headings** (`mb-l4vm`): KPress italicizes `.kpress-prose h2`. That italic stays
  in serif documents, and an h2 in any sans context is upright.
  The h4 and h6 italics are unchanged.
- **Stack keys** (`mb-lnqj`): next and previous in a stack move from `N` and `P` to
  Control-N and Control-P, so the letters are free.
  The registry accepts a declared Control chord, Control alone and never from a text
  field, written `⌃N`, and only on macOS and iOS, where Control reaches the page.
- **Pulls tab key** (`mb-6rfu`): `P` opens the Pulls tab by the main tabs’ own letter
  mechanism, as `F` opens Files and `H` Commits; `R` is freed.
- **Narrow toolbars** (`mb-nm4z`): in a pane too narrow for one line, every navigation
  toolbar wraps at its natural break, so no control is cut, scrolled out of reach, or
  cut short, with a line height and gap from tokens; one that fits stays one line.
- **Title prefixes** (`mb-z57p`): a conventional-commit prefix such as `feat(ledger):`
  that starts a commit’s or a pull request’s title is regular weight and the rest of the
  title keeps its weight, everywhere a title appears; any other title is unchanged.
- **Navigation reveals the item** (`mb-6y0g`): going to a file, a pull request, or a
  commit by any route switches the nav to its tab, opens the folders or stack that hold
  it, and selects and scrolls to its row.
- **Consistency** (`mb-r5jr`): every change above uses the design system’s tokens and
  shared classes, each rule is stated once in its section, no section describes a
  replaced layout, and the CHANGELOG’s Unreleased block describes each feature in its
  final state.

## Non-Goals

- **Follow-ups found in review and along the way,** which have their own beads:
  `mb-cz9v` (the wiki parser’s heading regexes); `mb-o11s` (KPress’s `:root` aliases
  replacing the shell’s font tokens), fixed in #475; `mb-yp9p` (commits that answer
  after a pull request’s Conversation has painted go after everything, Review comments
  included, rather than in time order); `mb-xb2y` (Control-N and Control-P do nothing on
  a pull request page reached by Back or Forward); `mb-i3df` (an active filter trigger’s
  contrast in the light theme, below WCAG AA); and `mb-rlp4` (a commit author’s GitHub
  avatar).
- **Visual restyling** beyond what each bead names.
- **New stack data:** the stack groups use the native stack envelope the Pulls tab
  already reads (`builtin_plugins/github/pull-stacks.js`).

## Background

- **Menus:**
  - `.menu-section-label` in `static/styles.css` carries a 32 px left inset that lines a
    heading up with the row text, not with the menu’s edge.
  - `.chip-menu-panel` caps every filter menu at `max-height: 320px`, which holds about
    8 rows.
- **Files:**
  - `renderNavFilterBar` in `static/app.js` puts Modified within and File type on the
    always-visible row, and Minimum file size and Show ignored in the drawer.
  - The age options (`FILTER_RECENCY_OPTIONS`) are cumulative windows.
  - The type groups come from `data/file-rollup-format/recommended-file-types.json`, in
    the order code, docs, data, archives, media, other.
- **Diff fold:** `appendBlocks` in `builtin_plugins/diff/diff-markdown.js` folds long
  runs of unchanged blocks into a `<details>` element inside the diff’s KPress article,
  and the article’s `details` styling gives it a box.
- **Diff summary:**
  - `renderDiffToolbar` in `builtin_plugins/diff/diff-view.js` draws “N changed files +A
    −D” for every multi-file diff: a pull request’s Changes, the Git commit view, and
    diff files.
  - The Pulls tab’s tree of a pull request’s changed files is
    `builtin_plugins/github/pull-files-tree.js` (the browserless model) and
    `pull-files-view.js` (the paint).
    Its folder rows show no line counts.
- **Pull stacks:**
  - `pull-stacks.js` indexes native stacks by pull request number.
    A pull request can belong to more than one stack.
  - The Pulls rows show a stack position badge such as “2/4”.
  - Stack metadata is optional, and core pull request data never waits for it.
- **Conversation:** `pull-page.js` draws a commit event as `.github-pull-commit`
  (subject, “committed <age>”, short SHA), styled smaller and closer together than the
  comments `textBlock` draws.
  Nothing joins the timeline’s events.

## Design

### Stack Order

Pull requests 1 to 28 are one native stack, linked with `gh stack link`, each based on
the one below it. The rows after them are the pull requests of their own on `main` that
finished the work, each with its phase below:

| # | Branch | Beads | Why it sits here |
| --- | --- | --- | --- |
| 1 | `claude/menu-group-pattern` | `mb-s6vu`, `mb-1wfn`, this plan | The group heading pattern that pull requests 2 and 5 reuse |
| 2 | `claude/menu-groups-height` | `mb-sogv`, `mb-x1h6` | Reuses the heading pattern for the Files tree’s group headings |
| 3 | `claude/diff-fold-inline` | `mb-m5dd` | Stacked to serialize merges, with no code dependency on the layer below; shares `diff/styles.css` with pull request 4 |
| 4 | `claude/diff-summary` | `mb-epw2` | Shares the Pulls tree model with pull request 5 |
| 5 | `claude/pulls-stack-groups` | `mb-cm61`, `mb-vmwh`, `mb-ghff`, `mb-dzsi`, `mb-hmv7`, `mb-vrvs` | Groups the Pulls rows that pull request 4’s model serves |
| 6 | `claude/pull-timeline` | `mb-g3ao`, `mb-xz1r`, `mb-fon5`, `mb-4ydo`, `mb-cf0l`, `mb-z416` | Restyles the pull request page that #438 and pull request 4 change |
| 7 | `claude/sans-h2-upright` | `mb-l4vm` | Stacked to serialize merges, with no code dependency on the layer below; extends #438’s prose-face rule and Chrome session |
| 8 | `claude/keymap-ctrl-np` | `mb-lnqj`, `mb-6rfu` | Stacked to serialize merges; changes the Pulls tab’s stack keys that pull request 5 documents |
| 9 | `claude/nav-toolbar-wrap` | `mb-nm4z` | On pull request 8; wraps the Files row pull request 2 made and the Pulls toolbar pull request 5 changed |
| 10 | `claude/menu-keys` | `mb-4mir`, `mb-ibo4`, `mb-spqw` | On pull request 9; changes the Group by menu that pull request 2 adds, on the Files filter row as pull requests 4 and 9 left it |
| 11 | `claude/tooltips-substantive` | `mb-8mpo` | On pull request 10; removes the tooltips of the Pulls rows that pull request 5 draws, and hides the shell’s tips that repeat visible text, on the Files row as pull requests 9 and 10 leave it |
| 12 | `claude/conversation-rhythm` | `mb-w7rt`, `mb-novh` | On pull request 11; respaces and reheads the Conversation that pull requests 6 and 7 leave, on the page as pull request 11 leaves its tips |
| 13 | `claude/title-prefix-weight` | `mb-z57p` | On pull request 12; draws the titles of the Pulls rows, the pull request page, and its Conversation that pull requests 5, 6, 11, and 12 change |
| 14 | `claude/reveal-on-navigate` | `mb-6y0g` | On pull request 13; reveals items in the Files tree pull request 2 groups and the Pulls stack groups pull request 5 adds, and notes beside the Pulls rows pull requests 11 and 13 change |
| 15 | `claude/github-label-colors` | `mb-9qob` | On pull request 14; colors the labels of the pull request header whose title pull request 13 draws, and stores their colors and descriptions in the records |
| 16 | `claude/group-by-speed` | `mb-navs`, `mb-75l5` | On pull request 15; changes Group by’s server read, its prefetch, and its wait, which pull requests 2 and 10 made, beside the reveal into the Files tree that pull request 14 adds |
| 17 | `claude/ds-consistency-code` | `mb-xlla` | On pull request 16; fixes in code and stylesheets what the consistency review (`mb-r5jr`) found in pull requests 1 to 16, with each fix’s test |
| 18 | `claude/ds-consistency-docs` | `mb-vg55` | On pull request 17; brings the design system, the user docs, this plan, and the CHANGELOG to the state pull request 17 leaves |
| 19 | `claude/pulls-rows-two-lines` | `mb-lkkt`, `mb-3cbf` | On pull request 18; lays a Pulls row out on two lines |
| 20 | `claude/diff-summary-top` | `mb-pb35` | On pull request 19; moves the Diff summary to the top of the commit and pull request pages, under the header whose rows pull requests 13 and 19 change |
| 21 | `claude/label-color-cache` | `mb-varu` | On pull request 20; caches the label set whose colors pull request 15 draws, for the records pull request 15 left naming their labels alone |
| 22 | `claude/diff-summary-expand` | `mb-hi4l` | On pull request 21; opens the Diff summary’s tree in the page’s flow and indents it from its header, in the places pull request 20 gives it, on the rows pull request 17 shares |
| 23 | `claude/group-heading-tally` | `mb-mcjd`, `mb-yk0i` | On pull request 22 (#472); sets a heading’s tally beside its name, on the Files Group by sections pull request 2 adds and on the Review comments heading, and takes it off the Pulls stack rows pull request 5 adds |
| 24 | `claude/diff-toolbar-rule` | `mb-a073`, `mb-roa9` | On pull request 23 (#473); drops the rule under a diff’s toolbar, whose Diff summary header pull request 22 makes its tree’s root, and bolds the numbers of every count summary, that header among them |
| 25 | `claude/pull-header-status` | `mb-2u08`, `mb-onr2` | On pull request 24 (#474); respaces the pull request header’s labels row and status line, and holds the pending placeholder in the Diff summary row pull request 20 adds |
| 26 | `claude/folder-home` | `mb-5lzl` | On pull request 25 (#476); makes the folder’s name and `0` go home, resetting the main tabs pull request 14 reveals into, the Files tab’s Group by and filters pull requests 2, 10, and 16 change, and the tooltips pull request 11 trims |
| 27 | `claude/comparison-cache` | `mb-neg9` | On pull request 26 (#477); keeps the comparison the Diff summary of pull request 20 is drawn from for the document, so a revisit draws it in the paint that shows the record, and warms it from the Pulls tab, beside the wait pull request 25 shows |
| 28 | `claude/diff-summary-letters` | `mb-vb51`, `mb-khm6`, `mb-9ekj` (its first half) | On pull request 27 (#478), and merged on `main` once #478 had; rewords the Diff summary’s header that pull request 4 adds and pull request 24 bolds, as status letters in the colors the change letters of pull request 4’s tree take, says a commit’s hover card in the same words, makes the brief change line after the file count one component, and resizes the pending placeholder pull request 25 holds in its row |
| 29 | `claude/stack-change-lines` | `mb-9ekj` (its second half) | On `main`, after pull request 28 merged (#484); draws the brief change line that pull request 28 makes one component on each Pulls stack heading pull request 5 adds, read from a new route that accumulates the stack’s members’ own changed files from the cache, within a read cap of its own apart from the one pull request 27 sets |
| 30 | `claude/pulls-row-change-line` | `mb-3zc8`: `mb-d0a3`, `mb-h0ml`, `mb-1l4i` | On pull request 29 (#484), as #491; gives each Pulls row a third line, its pull request’s brief change line, summed by the one function pull request 29 accumulates a stack with, and moves the row’s chevron for its changed files onto it |
| 31 | `claude/commit-pull-header-parity` | `mb-26zj`: `mb-kisi`, `mb-nunw`, `mb-s3g8` (its glyph) | On `main` as #487, merged before pull request 29; brings the commit page’s header to the structure, line size, and author identity of the pull request page’s header, whose lines pull requests 6 and 25 lay out and whose last, the Diff summary’s, pull request 20 adds |

- **History:** each branch merges its parent’s tip into itself, and the bottom branch
  merges `main`. Local branches that were never pushed may be rebased once to put them
  on their parent; after the first push, no rebase and no force-push.
  A fix on a lower layer reaches the layers above by merging each owning branch’s tip
  into the layer above it, bottom up, never by `gh stack rebase`.
- **Opening the stack:** the stack opened as drafts after #437 and #438 merged.
- **Merging:** the stack merged in order, bottom up, in five merges to `main`: pull
  requests 1 to 9 at `afda3599f`, 10 at `53d5a1ad2`, 11 to 13 at `509e0ed2f`, 14 to 27
  at `1dcbe93f1`, and 28 at `7da81ab57`. Pull requests 31, 29, and 30 then merged on
  `main` on their own, at `6579c0d41`, `f13d7cd25`, and `ae554dda8`.

### Menus

- A group’s heading uses the menu’s row inset.
- A group is a heading, a separator, and its rows, in an element with `role="group"` and
  `aria-labelledby`, under one documented class.
- The type filter menu’s cap is measured from the row height rather than written as
  pixels. The menu is capped by the space between its trigger and the window’s edge,
  re-measured on open and on resize, and scrolls inside itself past that.
  The age menu keeps its natural height in any window tall enough to hold it.

### Files Group By

- **Row:** Group by, then Show ignored (`mb-x1h6`, the owner’s follow-up of 2026-11-15),
  then Clear and the chevron at the trailing edge; a Git revision has no Show ignored.
  The chevron’s badge counts only the drawer’s three filters, since the row shows Show
  ignored’s own state, and Clear resets all four, keeping the grouping.
  The row fits the default 299 px pane at its widest, measured in Chrome; in a narrower
  pane, or the system font set, it wraps ([Narrow Toolbars](#narrow-toolbars)).
- **Age groups:** disjoint bands built from the age filter’s windows: Live; then Past
  hour, Past day, Past week and Past month, each holding only what the earlier windows
  don’t; then Older. A Git revision source has no modification times, so it doesn’t offer
  By age.
- **File type groups:** the taxonomy’s groups, with Documentation before Code, then
  Data, Archives and Media in their current order, and Other last for files in no group.
  The order is defined in one place and shared by every surface that lists the groups.
  If the rollup format treats group order as part of a published contract, the order
  lives in one shared presentation place instead, and the pull request says why.
- **Sections:** sections appear in group order, and a group left empty by the filters is
  not shown. A section’s heading uses the menu group pattern and carries the group’s
  count, beside its name ([Heading Tallies](#heading-tallies)).
- **Persistence:** the choice persists the way the filter state does.
- **Keys:** the filter shortcuts keep working once the filters move into the drawer.
  Group by, on the row, is `1`, and the drawer’s filters keep their numbers whether or
  not the drawer is open; a filter’s number opens the drawer with its menu.
  With the menu open and focused, `N`, `A`, and `T` choose No grouping, By age, and By
  file type (`mb-ibo4`), in the menu’s own scope, so `T` is Quick Search everywhere
  else; the convention is one section of `docs/design-system.md`, “Keys in a Menu”.
  Every way a filter menu opens, a number or a key on its trigger, focuses its checked
  row through one path in the filter controls, and Escape gives focus back to the
  trigger (`mb-spqw`).
- **Section semantics:** a Files section takes the `.group-heading` look and names its
  section and its tree through `aria-labelledby`; it keeps the tree’s own semantics, a
  `role="tree"` per section, and takes no `role="group"`, which in a tree means a tree
  item’s children.
- **Parity:** membership, ordering and counts belong to a route or model reached through
  `metab`, with a nontrivial golden.

### Diff Fold

- The fold has no border, box or background, closed or open.
- Opening it inserts the hidden blocks in place, laid out like their neighbours.
- Lazy mounting, opening a fold from an in-page link, and the rule that a toggle never
  selects text are unchanged.
- The change is scoped to the diff; a document’s own `<details>` elsewhere keeps its
  look.

### Diff Summary

- **One component:** a diff-plugin component used by every multi-file diff host but the
  Git commit view, whose commit summary carries the totals, so the view keeps one set of
  them (docs/design-system.md, Git Commit Summary).
  It is built on the Pulls tab’s tree model, shared rather than copied, so the Pulls
  tab’s tree gains the same folder roll-ups.
- **Header:**
  - It lists only the statuses that are non-zero, in a fixed order: added, removed,
    modified, renamed, then any other status.
  - Numbers use the shell’s formatting, line counts use the existing `diff-stat-add` and
    `diff-stat-del` tokens with U+2212 as the minus sign, and “(estimated)” stays when
    the totals aren’t exact.
  - The header is the disclosure toggle, collapsed by default.
- **Tree:**
  - Folders are toggles, and a chain of single folders is drawn as one row.
  - A file row shows its status badge and line counts, and activating it jumps the diff
    to that file.
  - A closed folder shows the rolled-up line counts of everything inside it.
- **Mounting:** the tree mounts lazily on first open and has a disposal path.

### Pull Stack Groups

- **Always on** (`mb-vmwh`, the owner’s decision after review A on #450): the Pulls tab
  always groups by stack once the stacks are known, with no toolbar control.
  A Group by stack chip fit in no form at the default 299 px pane.

- **Stack rows:**
  - Each stack with at least one pull request in the current list gets a row reading
    “Stack #N”, with the number of its pull requests in its accessible name rather than
    on the row ([Heading Tallies](#heading-tallies)). The row is open by default.
  - Under it are the stack’s pull requests present in the list, in the order the pull
    request page’s stack menu uses (top of the stack first), each keeping its own toggle
    for its changed files.
  - Pull requests in no stack follow the stacks, in the list’s own order.

- **Shared membership:** a pull request in more than one stack appears once, under the
  first stack that lists it, and its place names the others.

- **Missing or stale stack data:** the list stays flat, and nothing waits for the stack
  poller.

- **Keyboard:** a stack row is a tree row, like a folder, for the Pulls keys (J, K, and
  the expand and collapse keys).

- **Parity:** grouping, ordering and membership belong to the browserless Pulls model,
  with a session and golden.

- **More of each title** (the owner’s requests after review A on #450): a Pulls row
  names no branches (`mb-ghff`); the pull request’s page keeps them.
  A stack member’s place sits before its number on the metadata line, “1/6 · #455”, with
  no stack icon of its own, so the title’s line holds only the title and the age
  (`mb-dzsi`). A tree row’s chevrons and icons share one slightly tighter slot,
  `--tree-icon-slot`, 14px where they had 16 (`mb-hmv7`). A pull request’s number is
  bold wherever it names the pull request, through one token, `--pull-number-weight`
  (`mb-vrvs`). The Pulls column shows no tooltips, and elsewhere a tooltip appears only
  when it adds information that is not already visible (`mb-8mpo`).

- **One stack design** (the owner’s added requirement): the Pulls tab’s stack groups and
  the pull request page’s stack button and menu (`pull-page.js`) share one design,
  stated once in a “Stacks” section of `docs/design-system.md`. It covers:
  - the “Stack #N” label: gray, all caps and tracked, in the label register of the stack
    menu’s heading, at the inset `mb-s6vu` sets for menu group headings;
  - the position: after its icon on the stack button, and before the number, with no
    icon, in a Pulls row (`mb-dzsi`);
  - member rows: title, position, number, and the current pull request’s mark;
  - member order;
  - links and their hover and focus states;
  - the stack button’s tip, and the accessible names that stand in for tips in the Pulls
    column, which has none (`mb-8mpo`).

  The stack group row’s header uses that label, and its hover, focus and link behavior
  match the member rows’ wherever the two do the same thing.
  Every surface that labels a stack its own way moves onto the shared classes and
  tokens. A test pins that the stack menu’s heading and the group row’s header resolve to
  the same label tokens, and that member order matches the stack menu’s.

### Conversation Timeline

- **Type:** commit rows use the timeline’s type scale, not a smaller size of their own.
  Their metadata ("committed 1d ago", the short SHA) takes the same quiet treatment as a
  comment’s.
- **Spacing:** commits and comments are spaced by one rhythm
  ([Conversation Rhythm and Headings](#conversation-rhythm-and-headings)).
- **The line:** a timeline line runs down the Conversation tab and joins every two
  adjacent events, following the structure of GitHub’s pull request page but not its
  assets or brand. It breaks wherever something that is not an event, such as Review
  comments or a note, stands between two events, so commits that answer after the
  conversation has painted, which go after everything, get a run of their own until
  `mb-yp9p` puts them in time order.
- **Docs:** the rule is stated once in `docs/design-system.md`, using existing tokens.

### Pull Request Header

The owner’s follow-ups of 2026-11-15 to pull request 6, each its own bead:

- **Branches** (`mb-fon5`): the head and base branches leave the author’s sentence for a
  line of their own under it, one line in every state.
- **State** (`mb-4ydo`): the state badge (Draft, Open, Merged, Closed) leads the row of
  ages, “[Draft] Opened 9h ago · updated …”, instead of the author’s row.
- **Stack chip** (`mb-cf0l`): the stack chip leaves the end of the labels row for the
  right end of the author’s row, under the end of the title, so a late chip lands in the
  row’s empty end: no author shift and no reserved gap.
  Where the row has no room left, the sentence is cut short at its end rather than moved
  or wrapped.
- **Title** (`mb-z416`): the title’s icon and text start at the header’s left edge and
  its number ends on the right edge, over the stack chip, for every title length; a
  short title no longer sits centred.

### Conversation Rhythm and Headings

The owner’s follow-ups of 2026-11-15 to the Conversation, pull request 12, on
`claude/conversation-rhythm`:

- **Rhythm** (`mb-w7rt`): every two consecutive events are one token apart, card to
  card, card to commit, commit to card, and commit to commit alike, a card measured by
  its border and a commit by its text, roomier than the 12 px cards had.
  It replaces `mb-xz1r`’s “at least as far” with equal.
- **Headings** (`mb-novh`): every event’s heading is the author, a plain verb, and the
  age; a boxed chip only for a review state the verb does not say (Approved, Changes
  requested, Dismissed), so a plain review is no longer boxed as “Reviewed”.

### Sans Headings

- One scoped rule in the shell’s prose styles sets h2 upright (`font-style: normal`)
  wherever the prose face is sans.
  It keys on the two places #438 points the prose hook at sans, not on each surface: its
  selectors are `.chrome-prose .kpress-prose h2` and
  `html[data-prose-font="sans"] .kpress-prose h2`. The `md-body` fallback needs no rule,
  because it sets no italic.
- An h2 keeps its size, weight and spacing; serif documents keep KPress’s italic.
- The rule is stated once in `docs/design-system.md`, beside “Serif Is for Documents”.

### Stack Keys

- Control-N and Control-P are the registry’s only chords (`CONTROL_CHORD_KEYS`). A chord
  matches Control alone, so AltGr’s Control and Alt types its character, and never in a
  text field, where macOS moves the caret with it.
- The chords are bound only where Control reaches the page, macOS and iOS, read from the
  page’s navigator; on Windows and Linux, Ctrl+N and Ctrl+P stay the browser’s, a new
  window and Print, and the stack menu walks the stack.
  Help, the Shift strip, and badges write the chord `⌃N`. The rule is stated once, in
  “Control Chords” in `docs/design-system.md`.
- `P` is the Pulls tab’s entry in `MAIN_TABS` (`static/main-tabs.js`), reserved in
  `keymap.py`; Commits keeps `H`, since `C` is Charts’ and Conversation’s view tab key.

### Label Colors

- GitHub gives each label a `color`, six hex digits, and a `description`, in REST and
  GraphQL alike. The selected pull request’s core asks for both, and the pull request’s
  REST read already had them; the catalog’s page asks for each label’s name alone, as
  before. A color that is not six hex digits is kept as none, and its chip is neutral.
- The page sets github.com’s `--label-*` properties on the chip and `github/styles.css`
  states github.com’s formula once, in both themes; the rule and why it is written in
  `rgb()` and `hsl()` are in “Label Colors” in `docs/design-system.md`. The constants
  and the rounding were read from github.com’s stylesheets and rendered labels on
  2026-11-15.
- A record keeps each label as its name, color, and description, and a catalog row its
  name alone: no row draws labels, and the header’s colors and tooltips come from the
  record or its core, never from a row (decided in review of `mb-9qob`, 2026-11-15, and
  in review A of #465). A record raises `PULL_RECORD_PROJECTION` to 2 and reads a label
  an earlier projection named alone as one without a color, so what an earlier build
  cached is still shown, its labels neutral, until a refresh reads it in full.
  The catalog vouches for no record of an earlier projection, closed or open
  (`record_freshness` in `pull_freshness.py`), so opening one past its freshness window
  refreshes it, once. A core cached before label colors, which has no projection, is
  drawn neutral until its record arrives.
- Colors in rows were measured and left out.
  On 2026-11-15, on the catalog’s page of the 100 newest pull requests,
  kubernetes/kubernetes’s (981 labels) went from 84,678 to 101,355 bytes with colors,
  where descriptions too made it 174,997, and its average stored row from 646 to 901
  bytes; cli/cli’s (105 labels) went from 63,097 to 64,882 bytes.
  Every page stayed at a GraphQL cost of 1. Nothing reads a row’s colors, and storing
  them would have raised `CATALOG_PROJECTION`, which rescans every cached catalog in
  full and prepares every cached core again.

### Narrow Toolbars

- **The decision** (the owner, 2026-11-15, `mb-nm4z`): “on narrow screens wrap when
  narrow on the tabs” and “make sure line height on tabs is appropriate too.
  This should be a consistent design system that works everywhere.
  Tabs containers become too narrow.”
- **One rule,** stated once in `docs/design-system.md` (“Navigation Toolbars Wrap”), for
  the Files filter row, the Pulls toolbar, the Commits tally, and the tab bar.
  The rows of controls are one primitive, `.nav-toolbar-row`, with
  `--nav-toolbar-line-height` (a chip’s height) and `--nav-toolbar-gap` between lines,
  between controls, and around them.
  A row breaks between its controls in order; the trailing group (Clear and the chevron,
  Reload) moves down whole and right-aligned.
  The Commits tally wraps as text, and the tab bar between its tabs.
- **A segmented group** that its whole line cannot hold, the Pulls Show group below
  about 218 px, takes the cluster layout until it can, fitted by `filterControls.bind`,
  the one exception beside “segmented controls never wrap”.
- **Reload** in the Pulls toolbar is held to a line’s height, a chip’s, 2 px shorter.
- **Measured first** in headless Chrome at every pane width from 179 to 420 px, in both
  font sets and both themes; the break widths are in the design system and beside the
  rules in `styles.css`, for the Pulls toolbar without the Stacks chip that pull request
  5 removed.

### Title Prefixes

- **The split** (`mb-z57p`): one pure function, `titlePrefix` in `static/formatters.js`,
  finds a type of lowercase letters, an optional scope of one or more characters other
  than parentheses, an optional `!`, and the colon, at most 16 code points, followed by
  whitespace and more of the title.
  Anything else has no prefix and is drawn as before.
- **One markup, one rule:** `titleNodes` and `titleHtml` beside it put the prefix in a
  `span.title-prefix`, the SDK’s `metabrowser.titleNodes` hands its title to the same
  function, and one rule in the shell’s stylesheet sets the span’s weight from
  `--weight-normal`. No new token: the one rule is the one place the weight is set.
- **Surfaces:** a Pulls row, the pull request page’s title, its stack menu, its
  Conversation’s commits, Quick Search’s pull requests, the Commits tab’s rows, a
  commit’s page, and its tooltip.
  Quick Search has no commit results.
  A Commits tab row’s subject, regular before, is bold, so the rule shows there too (see
  Open Questions); the row keeps its 22 px and its one line, measured in headless Chrome
  before and after.
- **Records:** the rule is stated once in `docs/design-system.md`, “Titles”, beside
  “Pull Request Numbers”.
  The split is a session owner, `shell.title-prefix`, and the weights a paint exemption,
  `shell.title-prefix-weight`, read in Chrome.

### Navigation Reveals the Item

- `static/main-tabs.js` holds the rule (`revealPlan`) and the one path every route takes
  (its controller’s `reveal`): the address’s tab comes to the front, and the tab’s panel
  reveals the item. Files reveals through `app.js`’s `revealFileRow`, Pulls through
  `pulls-nav.js` and the list’s `setCurrent`, and Commits from its own landing, after it
  reads history.
- The exceptions are stated once, in “Navigation Reveals the Item” in
  `docs/design-system.md`: focus stays where the reader is; a tab’s button keeps its
  panel’s place; a step within the item shown reveals nothing; a filtered file, a pull
  request outside the list, and a commit outside the history read are named or left,
  each with its reason.
- The decisions run browserlessly in `tests/dom/nav-reveal-session.js`, pinned by
  `cli-ui-nav-reveal.tryscript.md` (`navigation.reveal-item`), and the Commits wait for
  history in `tests/dom/git-commit-history-session.js`, pinned by
  `cli-ui-git-commit-history.tryscript.md` (`git.commit-history-landing`). The rows in
  view after each route are checked in headless Chrome
  (`tests/test_nav_reveal_chrome.py`, `navigation.reveal-item-paint`).

### Group By Speed and Feedback

The owner’s report of 2026-11-15 on pull request 12: choosing a grouping “does nothing”.
On a folder of 270,000 files, `/api/tree?group_by=type&depth=2` took 4.5 to 5.6 s warm,
against 5 ms for the ungrouped tree.

- **One pass** (`mb-navs`): the provider reads every group from one pass over the index
  at one version, through a `grouped_tree` query (`GroupedTreeQuery`) whose groups each
  answer exactly as their own filtered tree; `/api/tree?group_by=` makes one such read,
  so its output, and its golden, are unchanged.
- **Prefetch** (`mb-navs`): opening the menu asks for nothing; pressing a row, or moving
  to it with the arrow keys, asks for that grouping alone.
  Two passes at once each took twice as long as one.
- **Feedback** (`mb-75l5`): the trigger reads a choice in the frame it is made; past the
  quiet period the tree dims and the scan row reads “Grouping by file type…”; a newer
  choice or No grouping cancels the load on its way; a file change keeps a prefetched
  answer, which the choice takes and then refreshes; a refresh asked for during a
  choice’s first load waits for it; and a reveal (pull request 14) made meanwhile lands
  once the sections paint.
  In headless Chrome the trigger always read the choice at once; what the first-click
  case reproduced was the wait: a file change between the menu opening and the choice
  dropped the prefetch, each refresh during the load discarded it and began again, and
  the two prefetches the open menu ran at once each took twice as long as one.

### Diff Summary at the Top

The owner’s report of 2026-11-15: a commit showed its counts twice, once as `M`, `A`,
and `D` file counts with line totals, and once in its diff; the counts belong in the
toggleable summary, at the top of both the commit page and the pull request page, not in
the Changes tab.

- **One summary, one wording:** each page has one Diff summary, whose header’s words are
  the shared model’s (`describeChanges`); the commit summary’s change stats remain only
  in the hover summary, which has no diff.
- **Placement:** a commit’s diff draws its summary in the commit summary’s place
  (`summaryHost`), for one file too; a pull request’s page draws its own as the header’s
  last row on every tab, through the diff view’s `summary`, from the comparison the
  prefetch reads or Changes read, and its Changes diff draws none (`summary: false`).
- **Nothing moves:** the row is held at a row’s height from first paint and the
  summary’s header is one line, cut short at its end; measured in Chrome 152 from 980 to
  320 px, the summary arriving moved no row and not the tab bar.

### Diff Summary in the Flow

The owner’s request of 2026-11-15: “We should also drop the scroll bar when it expands
and make sure that when it expands, it’s indented consistently the correct amount, just
like the nested indentations.”

- **No scroll bar:** an opened tree is as tall as its rows, in the page’s flow, and
  clips only while it travels open; it draws the rows in the window’s view of it and
  `SUMMARY_ROWS_OVERSCAN` more each way, and hears the page’s scrolls.
- **No new bound:** its length is bounded by the comparison’s 2,000 files; measured in
  Chrome on synthetic patches of 106, 600, and 2,000 files, the rows showed 8 to 57 ms
  after a press, the document held at most 116 rows, and scrolling kept its frames.
- **One step a level:** the first level starts one `--tree-indent` in from the header,
  its chevron from the header’s chevron and its name from the header’s words, and each
  level one more, in a diff’s toolbar, under a commit’s identity, and in a pull
  request’s header; the rows give back the header’s inset and pull
  (`--diff-summary-header-inset`, `--diff-summary-toggle-pull`).

### Heading Tallies

The owner’s request of 2026-11-15: a Files section heading such as “Older” right-aligned
its file count; folders keep their right-aligned size totals, but a larger group’s tally
belongs beside its heading after the small bullet, and a Pulls stack’s heading needs no
tally of its pull requests, since it is obvious.

- **Beside the name:** a heading that counts what it heads sets the count after “ · ” on
  its line, through one shell primitive, `.heading-tally`: a Files Group by section’s
  heading and a pull request page’s Review comments, which had its count in parentheses
  (`mb-mcjd`). A Files section’s name is cut short before the count wraps or leaves the
  line; the numeral is bold and its words regular, through `--count-numeral-weight`.
- **No tally on a stack’s row:** a Pulls stack group’s row shows its label alone, and
  its accessible name still says its size (`mb-yk0i`).

### Pull Request Header Lines

The owner’s report of 2026-11-16, on a pull request with no labels: the “Fetched just
now via GitHub CLI” line “has a lot o vertical space above it”, and “it should just be
part of the same metadata lines”.

- **Cause:** two holds of the header’s first-paint rule (the design system’s “Regions
  Keep Their Boxes”). The labels row was always there, empty and 20 px tall, so labels
  arriving would move nothing; and Refresh, a bordered `.btn` whose slot ends the status
  line on every tab, made that line 26 px.
  Measured in Chrome 152, the line stood 32 px under the row of ages, against 6 px
  between the header’s other rows.
- **The freshness line is a metadata line** (`mb-2u08`): Refresh or Fetch and Switch to
  the head are text actions, a line tall, as Browse code is, so the line is the row of
  ages’ 18 px, one 6 px gap under it.
- **No empty labels row:** a pull request with no labels has no labels row and no gap.
  The row is held only while the record is on its way, since labels come with the record
  or its core: a record with labels lands moving nothing, and one with none takes the
  row away in the one paint that changes the header and the body together.
  A label’s color, which the repository’s label set may bring later, changes no chip’s
  box.
- **The Diff summary’s wait** (`mb-onr2`), the owner’s request of 2026-11-16: the
  summary “takes a little longer to load on a PR view”, and while it does the page
  should show “a gray block and the slight color changes (like we do in other parts of
  the app consistently)”, “so that the layout doesn’t shift”.
  The row holds the shell’s pending placeholder, the navigation tally’s block
  (`.tally-pending`) after the quiet period (`.mb-delayed-loading`), from the row’s
  start and as wide as a summary of one status; the summary replaces it in place, and a
  read that draws none leaves the row empty, as pull request 20 left it.
  A commit’s page stages its summary out of sight with its diff, so it does not wait in
  view and needs none.

### Comparison Kept and Read Ahead

The owner’s report of 2026-11-16: the Diff summary “takes a little longer to load on a
PR view”, and “When I browse different diffs, I see a delay repeatedly.
It should never delay after the second time because we should have fetched and cached
it, and ideally cached it up front”.

- **Cause** (`mb-neg9`): not the server, nor the browser’s cache.
  Both answered a revisit: the comparison route keeps each answer in memory, so a repeat
  ran no Git and took 2.4 ms, and it is immutable at its address, so a revisit in Chrome
  was read from the disk cache with no request.
  What waited was the page.
  A page is mounted again on every visit, and its prefetch, which held nothing past its
  page, read the comparison again only once the browser was idle, then parsed it and
  drew the summary. Measured in headless Chrome 152 on the GitHub stand-in, with three
  pull requests of 26 to 121 files at a load average of 9 to 12: a revisit’s summary
  arrived 22 to 50 ms after the click, and 175 to 238 ms at four times slower CPU, of
  which the wait for idle was 156 to 164 ms.
  The app’s WebKit has no `requestIdleCallback`, so there the wait is the 250 ms of
  quiet after a press: with a real press and no `requestIdleCallback`, a revisit’s
  summary arrived 253 to 256 ms after it.
- **Measured after:** a revisit sends no request and draws its summary with its record,
  13 to 20 ms after the click, 57 to 73 ms at four times slower CPU, and 16 to 19 ms
  with no `requestIdleCallback`; a first visit to a row rested on for 250 ms draws it 13
  to 55 ms after the click, where it was 283 to 343 ms.
  Measured again after review A, at a load average of 19 to 47: 16 to 27 ms, 46 to 63 ms
  at four times slower CPU, and 16 to 23 ms with no `requestIdleCallback`, a pull
  request first opened on Changes included, whose comparison was then requested once
  rather than twice; a first visit to a rested row, 9 to 12 ms.
- **The keep:** what a page reads is kept for the document, keyed by the comparison’s
  route, which names both commits, the build, and the store, within 16 MiB of JSON,
  measured over this repository’s 192 merged pull requests; a request on its way is
  shared. A revisit draws the summary in the paint that shows the record, and Changes
  mounts from the same answer.
  A moved head names another route.
- **Read ahead:** the Pulls tab warms the keep for the open pull request, the rows the
  pointer or focus rested on, the open pull request’s stack neighbours, and its list
  neighbours, one at a time on idle and behind any page’s own read, with no GitHub
  request.
- **After review A of #478** (`mb-s3ck`): a page opened on Changes reads through the
  keep too, so its next visit is drawn from it; a mount taken while its page waits for
  idle leaves with the page; the keep reads the comparison alone, and the first screen’s
  rendered Markdown is the page’s own to ask for, under its own signal; each warm counts
  against the hourly cap before its record is read, and each outcome holds for the
  record’s freshness window; a warm’s record read is not a view (`warm=1`); and a Pulls
  tab hidden, parked, or offline empties the warmer’s queue.

### API Changes

- **Files Group by** needs the grouping reached through `metab`: either a parameter on
  an existing tree or recent route, or a new route.
  Its parity row and golden arrive with it.
- **The Diff summary and the pull stack groups** read data the routes already answer:
  `pull-files`, a commit’s diff totals, and the stack envelope.
  Any new field arrives with its route’s golden.
- **Labels** in `/api/plugin/github/pull` and `/api/plugin/github/pull-cores-prepare`
  become objects of name, color, and description, which those routes’ goldens print;
  `/api/plugin/github/pulls` keeps each label’s name alone.

## Implementation Plan

### Phase 1: Menu Group Pattern and Filter Menu Height (pull request 1)

- [x] `mb-s6vu`: inventory every menu that groups rows; one group pattern at the row
  inset; document it in `docs/design-system.md` and for plugins.
- [x] `mb-1wfn`: the type filter menu fits its rows up to about 16 and stays inside the
  window; the age menu is unchanged.

### Phase 2: Files Group By (pull request 2)

- [x] `mb-sogv`: the Group by control, the drawer layout, age and type groups, the
  shared type order, sections, persistence, and the route or model with its golden.
- [x] `mb-x1h6`: Show ignored on the row after Group by, and a badge that counts only
  the drawer’s filters.

### Phase 3: Diff Fold in Place (pull request 3)

- [x] `mb-m5dd`: a borderless fold that expands in place.

### Phase 4: Diff Summary (pull request 4)

- [x] `mb-epw2`: the shared tree model with folder roll-ups, the summary component in
  every multi-file diff host, and the Pulls tab’s tree on the same model.

### Phase 5: Pull Stack Groups (pull request 5)

- [x] `mb-cm61`: stack rows, ordering, shared membership, fallbacks and keys, with the
  model’s session and golden.
- [x] `mb-vmwh`: grouping always on, with no toolbar control.
- [x] `mb-ghff`: a Pulls row names no branches; the pull request’s page keeps them.
- [x] `mb-dzsi`: a member’s place before its number on the metadata line, with no stack
  icon on its row.
- [x] `mb-hmv7`: one tighter slot, `--tree-icon-slot`, for a tree row’s chevrons and
  icons.
- [x] `mb-vrvs`: a pull request’s number in bold wherever it names the pull request,
  through `--pull-number-weight`.

### Phase 6: Conversation Timeline (pull request 6)

- [x] `mb-g3ao`: commit rows on the timeline’s type scale and spacing, and the timeline
  line joining every event.
- [x] `mb-xz1r`: a run of commits stands at least as far from a comment as one commit
  from the next.
- [x] `mb-fon5`: the branches on a line of their own under the author’s sentence.
- [x] `mb-4ydo`: the state badge leads the row of ages.
- [x] `mb-cf0l`: the stack chip at the right end of the author’s row.
- [x] `mb-z416`: the title’s number at the header’s right edge, over the stack chip.

### Phase 7: Sans Headings (pull request 7)

- [x] `mb-l4vm`: an upright h2 in every sans context, pinned by an h2 check added to
  #438’s Chrome session.

### Phase 8: Stack Keys (pull request 8)

- [x] `mb-lnqj`: Control-N and Control-P walk the stack; the registry’s Control chord,
  its guards, its platform naming, and the keymap goldens, sessions, Help copy, and
  docs.
- [x] `mb-6rfu`: `P` opens the Pulls tab; `R` is freed, and the reserved table,
  sessions, goldens, and docs say so.

### Phase 9: Narrow Toolbars (pull request 9)

- [x] `mb-nm4z`: one wrap rule for every navigation toolbar and the tab bar, with token
  line spacing, the segmented group’s cluster fallback, and the Files, Pulls, and
  Commits Chrome tests sweeping every pane width in both font sets.

### Phase 10: The Group By Menu (pull request 10)

- [x] `mb-4mir`: Group by’s rows read “By age” and “By file type”, as its trigger does,
  pinned in Chrome and in the Group by session’s golden.
- [x] `mb-ibo4`: Group by’s rows take `N`, `A`, and `T` while it is open and has focus,
  shown by the Shift reveal and in Help’s Menus group, with one menu-key convention in
  the design system; the key reveal session and its golden, and a Chrome check.
- [x] `mb-spqw`: every key that opens a menu focuses its checked row through one path in
  the filter controls, and Escape gives focus back to the trigger; the key reveal
  session and the filter controls behavior test, and a Chrome check of
  `document.activeElement`.

### Phase 11: Tooltips Add Information (pull request 11)

- [x] `mb-8mpo`: no tooltip on a Pulls row, a stack row, or their parts; the rule stated
  once in the design system; the app’s other tooltips audited, those that repeat visible
  text removed and the owner’s decisions on the borderline ones applied; the shell shows
  a tip equal to its element’s text, or to a box’s inside it, only while that text is
  cut short; checks in `devtools/check_tooltips.py` and its own test, and the Pulls and
  Files Chrome tests.

### Phase 12: Conversation Rhythm and Headings (pull request 12)

- [x] `mb-w7rt`: one rhythm between every two consecutive events.
- [x] `mb-novh`: every event’s heading reads alike.

### Phase 13: Title Prefixes (pull request 13)

- [x] `mb-z57p`: the split and its golden session, the shared helper on every title
  surface, the one weight rule, the Chrome weights, and the docs.

### Phase 14: Navigation Reveals the Item (pull request 14)

- [x] `mb-6y0g`: every route to an item reveals it in its tab, with one shared path, its
  exceptions in `docs/design-system.md`, a browserless session and golden, and a Chrome
  check.

### Phase 15: Label Colors (pull request 15)

- [x] `mb-9qob`: a pull request’s queries ask for each label’s color and description;
  the record keeps both under a raised projection, and the catalog vouches for no record
  of an earlier one, which a refresh reads in full; the catalog’s rows keep names alone;
  the chips are painted by github.com’s formula in both themes at our chip’s size, with
  a label’s description as its tooltip; the routes’ goldens print them; and a Chrome
  check holds a pale, a dark, a very pale, a white, an indigo, and a gray label to the
  formula and to github.com’s own computed colors, and a colorless and a malformed one
  to the neutral chip.

### Phase 16: Group By Speed and Feedback (pull request 16)

- [x] `mb-navs`: the provider’s one-pass grouped read, its conformance test against each
  group’s filtered tree, a route test that a grouping costs one read, and the prefetch
  on a pressed row or one the arrow keys reach; the measurements in the design system’s
  “Grouping the Files Tree”.
- [x] `mb-75l5`: the trigger in the choice’s frame, the dimmed tree under the scan row’s
  words, cancelling, kept prefetches, refreshes that wait, and a reveal that lands after
  the sections paint; in the Group by session and its golden, and in the Files Chrome
  test with the grouped requests held.

### Phase 17: Consistency in Code (pull request 17)

- [x] `mb-xlla`: each code finding of the consistency review (`mb-r5jr`) fixed in the
  layer’s code or stylesheet: existing tokens and shared classes in place of local
  literals and copies, and the menu, stack, and loading behavior the design system
  states, each with its test.

### Phase 18: Consistency in Docs (pull request 18)

- [x] `mb-vg55`: the CHANGELOG’s Unreleased block reads as one change from 0.12.0, with
  each feature in its final state; the design system, the user docs, and this plan
  describe the stack as pull request 17 leaves it, each rule stated once with links from
  the other sections, and with no bead IDs in the design system.

### Phase 19: Pulls Rows (pull request 19)

- [x] `mb-lkkt`: the number’s line first, “1/4 · #113 · jlevy” with the age at the row’s
  end, then the title under the age to the row’s end; the number’s line one line at
  every width, its author giving way first and its place after; measured in Chrome from
  420 to 180 px and pinned in the Pulls stacks and header Chrome tests and the
  stylesheet’s tests.
- [x] `mb-3cbf`: the chevron and the state icon lead the first line, in their 14 px
  slots and centered on the number’s line, and the title is alone on the second, from
  the text column to the row’s end; the row stays 43 px, the stack row’s and members’
  chevrons and an open pull request’s files keep their columns; measured in the same
  Chrome tests, whose check of the glyphs’ line fails on the layout that put them on the
  title’s line.

### Phase 20: Diff Summary at the Top (pull request 20)

- [x] `mb-pb35`: one Diff summary at the top of the commit page and of the pull request
  page, on every tab; the commit page’s stats block removed; the pull request header’s
  last row held from first paint and measured in Chrome to move nothing; pinned in the
  diff view, git panel, pull page mount, and prefetch sessions, the prefetch golden, the
  header Chrome test, and the design vocabulary.

### Phase 21: Label Color Cache (pull request 21)

- [x] `mb-varu`: the repository’s label set is fetched once and cached per repository,
  read on demand by a job of its own when a page shows a label named alone that the set
  lacks, at most once in its age, and a chip takes its color and description from it
  whenever its record lacks them; a `metab` route and golden, a browserless session of
  the page’s ask and fast poll, and a Chrome check of a bare-names record’s chip colored
  on first paint.

### Phase 22: Diff Summary in the Flow (pull request 22)

- [x] `mb-hi4l`: an opened Diff summary with no scroll bar of its own, in the page’s
  flow, drawn a window at a time against the page’s scroll, measured on 106, 600, and
  2,000 files; its tree one `--tree-indent` a level in from its header in a patch’s
  toolbar, a commit’s page, and a pull request’s header; pinned in the changed-file
  rows, commit summary, and header Chrome tests and the diff view session.

### Phase 23: Heading Tallies (pull request 23)

- [x] `mb-mcjd`: a group or section heading’s tally sits beside its name after “ · ”, on
  its line, in one shell primitive; the Files Group by sections and the Review comments
  heading take it, and folder rows keep their right-aligned totals; measured in Chrome
  at the default pane and the 180 px minimum, with the accessible names pinned.
- [x] `mb-yk0i`: a Pulls stack group’s row shows no tally, its size kept in its
  accessible name; the stack groups’ session and golden and the stacks Chrome test
  updated.

### Phase 24: Toolbar Rule and Bold Counts (pull request 24)

- [x] `mb-a073`: the diff’s toolbar draws no rule under the Split | Unified chooser, on
  a commit’s page, a pull request’s Changes, and a patch, where the Diff summary’s
  header is its tree’s root; the first file card’s border, 12 px below, is the one line;
  measured in Chrome on a patch and a commit’s page.
- [x] `mb-roa9`: every count summary bolds its numbers, `.summary-number`, and keeps its
  words regular, stated once in the design system (“Count Summaries Bold Their
  Numbers”): the Diff summary’s header and fallback line, the Files totals and filter
  remark, the Commits tally, the Pulls count, a pull request’s Checks summary, and a
  commit’s files outside the folder; held without a browser per surface and in Chrome on
  the Diff summary, the Files totals and filter remark, the Commits tally, and the Pulls
  count, each number inline with its words.

### Phase 25: Pull Request Header Lines and the Summary’s Wait (pull request 25)

- [x] `mb-2u08`: the freshness line is one of the header’s metadata lines, its Refresh,
  Fetch, and Switch to the head text actions, and a pull request with no labels has no
  labels row, held only while the record is on its way; measured in Chrome 152 at 560,
  420, and 360 px in both themes, with a header Chrome check that fails on the old
  layout, and pinned in the page mount session, the reserved-chrome and design
  vocabulary tests, and the design system.
- [x] `mb-onr2`: the header’s Diff summary row holds the shell’s pending placeholder
  while its comparison is read, and is empty once a read draws none; the prefetch tells
  the page of a failed read; measured in Chrome 152 at 560, 420, and 360 px in both
  themes by the header Chrome session’s `summary-wait` part, which fails on the old
  page, and pinned in the page mount and prefetch sessions and their goldens.

### Phase 26: Home (pull request 26)

- [x] `mb-5lzl`: the folder’s name at the top of the nav, `0`, and Shift-0 show the
  served folder’s home view as a fresh load of `/view/` shows it, in the page: Files in
  front with the root drawn again at its default view, every tab’s destination and
  scroll forgotten, so Pulls opens its list and a pull request from it opens on
  Conversation, and the Files tab’s filters, Group by, drawer, and open folders a fresh
  load’s, and the Pulls list’s stacks, opened file lists, and Tab stop too: each panel
  resets its own part by a `home` the tab controller calls, with no request.
  The name hugs its text with a crumb’s hover and focus ring and is named “Home:” and
  its text; its tooltip shows details only, and a click neither shows nor hides it.
  `0` is reserved, bound on the name, and listed in Help, the Shift reveal, and the
  keymap; the digit-row match covers `Digit0`. Run browserlessly in the preview pane,
  key reveal, Pulls host, and Pulls stack groups sessions and their goldens, and in
  headless Chrome by `tests/test_folder_home_chrome.py`, which fails on the old code.

### Phase 27: Comparison Kept and Read Ahead (pull request 27)

- [x] `mb-neg9`: a pull request’s comparison is kept for the document, so a revisit
  draws its Diff summary in the paint that shows its record, with no request, and the
  Pulls tab reads ahead the comparisons a reader opens next; measured in headless Chrome
  on the GitHub stand-in before and after, pinned in the prefetch session and the Pulls
  prefetch behavior session and their goldens, each of which fails on the old code, and
  a server test that a repeated comparison runs no Git.
  After review A, measured again, a page first opened on Changes is kept too, and the
  `summary-wait` part of `tests/test_github_pull_header_chrome.py` holds in Chrome that
  a revisit’s summary is in the frame that paints its record.

### Phase 28: Diff Summary Letters (pull request 28)

- [x] `mb-vb51`: the Diff summary’s header reads “19 files changed · 10 A, 5 D, 4 M ·
  +1,234 −567”, each status the letter its rows carry in its status’s color, the dots
  and commas muted, and its accessible name in words; one rule in the design system, a
  count summary’s separators and list punctuation muted (`.summary-punctuation`) and
  painted from the shared count parts, which a pull request’s Checks summary takes too;
  the pull request header’s pending placeholder re-measured in headless Chrome to 14.5
  em; pinned in the Diff summary session and golden, the diff view session, and the
  design vocabulary test, and in Chrome in both themes by the changed-file rows test and
  the header session’s `summary-wait` part, each of which fails on the old wording.
  Review A’s round (`mb-bvl2`): the count parts have one painter, formatters.js’s, which
  the SDK exposes as `metabrowser.countPartsNodes` and the Diff summary and the Checks
  summary paint through, pinned once in `tests/dom/count-parts-session.js`; what a
  change set holds is said once, by `changeSummary`, and a commit’s hover card says it
  in the Diff summary’s words and paint (`mb-khm6`); each dot is one item with the group
  before it, so a wrap breaks after it; a line without a name says a comma in each dot’s
  place; and “(estimated)” is muted.
  `mb-9ekj`, its component half: the brief change line, “10 A, 5 D, 4 M · +1,234 −567”,
  is one component, `.change-line`, which formatters.js’s `changeLine` builds and
  `changeLineNodes` and `changeLineHtml` paint, and the SDK exposes as
  `metabrowser.changeLine` and `metabrowser.changeLineNodes`, two additive methods; the
  Diff summary’s header and fallback line, a commit’s hover card, and a commit page’s
  totals line draw it, pinned in `tests/dom/count-parts-session.js` and its golden.
  Its use in the Pulls tab’s stack headings is not in this pull request.
  Review B’s round: the commit page’s header and hover card are swept 1 px apart, with a
  control that shows the sweep can fail; the totals line writes its spaces, so it reads
  right without the diff plugin’s stylesheet; and the startup scripts’ growth, 2,340
  bytes compressed after the comments were cut, is recorded beside the budget.

### Phase 29: Stack Change Lines (pull request 29)

- [x] `mb-9ekj`: each “Stack #N” heading in the Pulls tab shows its stack’s brief change
  line, “Stack #286 · 10 A, 5 D, 4 M · +1,234 −567”, drawn through the SDK’s one
  component. The numbers are the stack’s combined change, the accumulation of its
  members’ own changed files, merged or open: each member’s cached list, the one its
  expanded row shows, every file once with a composed status and every member’s lines
  summed (`pull_change_sums.py`), which a new cache-only route, `GET stack-change`,
  accumulates with no GitHub call, no fetch, and no Git, and keeps by each member’s list
  file; summing each layer’s own file counts would count a file twice that two layers
  change. Measured on GitHub’s lists of #446’s 28 members and #218’s 46: 754 and 1,925
  files summed per pull request, 263 and 672 accumulated.
  #446’s 16 cached lists read and accumulate in 6 to 16 ms, a repeat in 0.2 ms.
  The line is read for the stacks the list draws, when the browser is idle, once for
  each stack’s members and their heads, within the lines’ own hourly cap, and kept in
  the document’s comparison keep; the heading holds the pending placeholder only while
  its stack’s read is on its way, its name saying the change is pending, and shows
  nothing for a stack whose change cannot be had.
  Review A’s round: the stack’s change no longer starts at the bottom’s record, whose
  base could be older than the base the top sits on, so the line counted the base
  branch’s own changes (A1); asked what a merged stack shows, the owner decided “A stack
  should simply be an accumulation of PRs, so it makes no sense to hide the diff.
  The stack historically is the set of PRs it consists of,” so the change is the
  members’ own, accumulated.
  The lines are read again when a stack’s identity changes, not every five minutes
  against the warms’ hourly cap, which with ten or more stacks drawn they spent (A2); a
  failed read keeps the line it had (A3); a stack with no line never waits again (A4);
  and a list that stops short is answered `too_large` and kept (A8). Review B’s round:
  the answer names the members not yet settled, a list missing or read for an older
  head, and the lane reads such a stack again, silently, and when the prefetch or a row
  reports a member’s list, so a list fetched after the first read reaches the heading
  (B1); the prefetch asks for the lists a drawn stack lacks, in places kept for them
  (B2); a member the list holds no row of is taken as unchanged (B3); inexact totals say
  “(estimated)” (B4); and each list is folded in as it is read (B5). Pinned by the
  route’s server test and CLI golden, the stack lines session and golden, and in
  headless Chrome from 420 px to 180 px in both themes, where nothing moves when the
  line arrives, the row stays one line, and the line’s statuses give way first and the
  whole line goes where its totals have no room.

### Phase 30: Pulls Row Change Lines (pull request 30)

- [x] `mb-d0a3`: each pull request’s row in the Pulls tab has a third line, its brief
  change line, “21 A, 7 D, 15 M · +1,234 −567”, with no file total, drawn through the
  SDK’s one component.
  It sums the pull request’s cached list of changed files, the one its expanded row
  shows, with the one function a stack’s line accumulates its members with
  (`pull_change_sums.py`), so a stack of one says what its row says.
  A new cache-only route, `GET pull-files-summary`, answers every row the list draws in
  one request, with no GitHub call and no Git, and keeps each sum by its list file.
  Measured on this repository’s own lists of pull requests 440 to 488: 100 rows in 0.7
  to 1.0 ms once summed, 293 to 411 bytes a listed row.
  The line is read again when the row’s head moves, when the prefetch lane reports it
  listed the row’s files, or when the row’s tree reads another refresh’s list; the row
  holds the pending placeholder meanwhile, from its first paint, so nothing moves when
  the line arrives.
- [x] `mb-h0ml`: the row’s chevron for its changed files moves to that line, the row’s
  one child item, which alone toggles the files; they start collapsed, a press on the
  row opens the pull request and expands nothing, and no row expands on its own.
- [x] `mb-1l4i`: Up and Down walk the pull requests and expand nothing; Right goes to
  the change line, where Enter and Space toggle the files, Right opens or enters them,
  Left closes them and then goes back to the row, and Up goes back too.
  Pinned by the route’s server test and CLI golden, the row lines session and golden,
  the Pulls sessions, and in headless Chrome from 420 px to 180 px in both themes.

### Phase 31: One Page Header (pull request 31)

- [x] `mb-26zj`: the commit page’s and the pull request page’s headers share one design
  and differ only where a commit is not a pull request, as the design system’s “Page
  Headers” and “Actor Identity” state.
  Every line under each title is at the body size, the Diff summary’s included
  (`mb-kisi`). Both headers are a shell `.page-header` whose lines hold the shared parts
  in one order, title, author, age, and Diff summary, and a person is one shell
  component, `metabrowser.actorIdentity` and `metabrowser.actorIdentityHtml`, an
  avatar’s box and then the bold name (`mb-nunw`). Where there is no avatar, the box
  holds a neutral person glyph from first paint, so an avatar that arrives later moves
  nothing (the first part of `mb-s3g8`). Pinned in headless Chrome by
  `tests/test_page_header_chrome.py`, which fails on the old headers, and by the actor
  identity session and its golden.
  A commit author’s GitHub avatar is not in this plan: it continues as `mb-rlp4`, under
  `mb-s3g8`.

## Testing Strategy

- **Parity:** follow `AGENTS.md`. Data semantics belong to a route or model reached
  through `metab`, with a golden.
  Interaction state machines run browserlessly against the production JavaScript, with a
  session and golden. Only paint stays browser-only, and each exemption names its
  behavior, why a browserless form would be dishonest, and its evidence.
- **Measurement:** measure in headless Chrome through `tests/dom/chrome-session.mjs`,
  not in the app’s built-in browser pane.
  Each pull request’s body carries its measurements, and the large-list features include
  first paint and open times measured against the current behavior.
  Before and after screenshots are kept with the local evidence and shown to the owner
  on request.
- **Red, then green:** every new test fails on `main` before its fix.
- **CI:** each pull request runs the full gate.
  Local runs are focused tests plus `make -o install lint-check`.
- **Review:** each pull request gets a senior review (review A, round 1) before it
  merges, with follow-up rounds kept proportionate.

## Rollout Plan

Pull requests 1 to 28 shipped as drafts in one native stack and merged in order, and 29
to 31 shipped on `main` on their own; [Stack Order](#stack-order) records the merge
commits.
A phase is ticked when its pull request merges, and its beads close then, except
`mb-s3g8`, which stays open for `mb-rlp4`. This plan moved to `docs/project/specs/done/`
once the last pull request in Stack Order had merged.

## Open Questions

- **Stack grouping default (answered, `mb-vmwh`):** grouping is always on when the
  repository has native stack metadata, with no option to turn it off.
- **Shared membership (left undecided):** should a pull request in two stacks appear
  under each, rather than once under the first?
  What shipped is once, under the first stack that lists it, with its place naming the
  others ([Pull Stack Groups](#pull-stack-groups)).
- **Open folders in the Diff summary (answered):** an open folder shows its line counts
  too, as a Files folder keeps its size whichever way it is turned.
- **A Commits tab row’s weight (answered from the request, `mb-z57p`):** a Commits tab
  row’s subject is bold, as every other title is, so its prefix reads regular against
  the rest. The owner asked for the rule “anywhere it’s a commit title or a PR title”,
  and that “Regular commit messages that don’t match that regex should just be bold as
  usual”. The question was: the subject was regular, so its prefix looked as the rest
  did; should it turn bold so the rule shows there?
  The owner may reverse this.

## References

- **Beads:** epic `mb-eevh`; `mb-s6vu`, `mb-1wfn`, `mb-sogv`, `mb-m5dd`, `mb-epw2`,
  `mb-cm61`, `mb-g3ao`, `mb-l4vm`, `mb-lnqj`, `mb-6rfu`; `mb-x1h6`, a follow-up to
  `mb-sogv`; `mb-vmwh`, `mb-ghff`, `mb-dzsi`, `mb-hmv7`, and `mb-vrvs`, follow-ups on
  pull request 5; `mb-xz1r`, `mb-fon5`, `mb-4ydo`, `mb-cf0l`, and `mb-z416`, follow-ups
  on pull request 6; `mb-nm4z`, a follow-up to `mb-x1h6`; `mb-4mir`, `mb-ibo4`, and
  `mb-spqw`, follow-ups on the Group by menu; `mb-8mpo`, the tooltips; `mb-w7rt` and
  `mb-novh`, the Conversation’s rhythm and headings; `mb-z57p`, the title prefixes;
  `mb-6y0g`; `mb-9qob`, the label colors; `mb-navs` and `mb-75l5`, Group by’s speed and
  feedback on a large folder; `mb-r5jr`, the consistency pass, with `mb-xlla` and
  `mb-vg55`; `mb-lkkt` and `mb-3cbf`, a Pulls row’s two lines; `mb-pb35`, the Diff
  summary at a page’s top; `mb-varu`, the label color cache; `mb-hi4l`, the Diff summary
  in the page’s flow; `mb-mcjd` and `mb-yk0i`, the heading tallies; `mb-a073` and
  `mb-roa9`, the diff toolbar’s rule and the count summaries’ bold numbers; `mb-2u08`
  and `mb-onr2`, the header’s lines and the Diff summary’s wait; `mb-5lzl`, Home;
  `mb-neg9`, the comparison kept and read ahead; `mb-vb51`, `mb-khm6`, and `mb-9ekj`,
  the Diff summary’s letters and the brief change line, with `mb-bvl2`, review A’s round
  on pull request 28; `mb-3zc8`, with `mb-d0a3`, `mb-h0ml`, and `mb-1l4i`, a Pulls row’s
  change line; and `mb-26zj`, the shared header design, with `mb-kisi`, `mb-nunw`, and
  `mb-s3g8` (its glyph).
- **Earlier pull requests from the same round:**
  - Merged: #433 (`mb-i1wy`), #436 (`mb-jeb5`), #439 (`mb-yfxc`), #435 (`mb-42wk`), #437
    (`mb-a9be`), #438 (`mb-k838`).
  - Deferred: the open follow-ups under [Non-Goals](#non-goals).
- **Project docs:**
  - [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
  - [Design system](../../../design-system.md)
  - [Development](../../../dev-workflow.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
