# Feature: Optical Vertical Alignment and View on GitHub Button Polish

**Date:** 2026-12-28 (last updated 2026-12-28)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Implemented (beads `mb-fs7w`, `mb-pkkb`; tentative open-question defaults
tracked in `mb-ykf7`)

## Overview

Measurements in headless Chrome across both themes (`light` and `dark`) and both
interface font sets (`clean` Source Sans 3 Variable and `system` SF Pro) show that
Metabrowser currently mixes four incompatible vertical-alignment mechanisms across
headers, buttons, chips, badges, menus, tabs, and inline icons.
The symptoms are most visible on the repository home page, where the **View on GitHub**
split button (`.counterpart-group`) appears muted (`color: var(--muted)`, `4.62:1` on
`--viz-surface` in light mode), sits `1.95 px` below the title’s x-height centerline
(`3.50–4.50 px` below the leading folder icon, extending `8.00 px` below the title
baseline), and lifts its internal GitHub mark `1.21 px` above its adjacent chevron.
The same root causes repeat across `.btn`, `.chip`, `.tab-btn`, `.menu-item`,
`.summary-toggle`, `.file-header-badge`, `.github-pull-badge`, `.git-ref`,
`.tree-item-icon`, `.link-destination-icon`, and `.view-header-standing-icon`.

This plan establishes one **correct-by-construction optical vertical-alignment
contract** across the entire browser shell and built-in plugins:

```text
icon visual-ink centerline == text x-height centerline (0.5ex above baseline) == container vertical centerline
```

Every SVG carries centered artwork inside its own `viewBox`, every text-bearing control
trims and centers on the x-height band (`text-box: trim-both ex alphabetic`) within a
block container or text flex item, every inline or heading-row icon aligns to the
adjacent text’s x-height centerline via standard CSS (`vertical-align: middle` or flex
`align-items: center`), ad-hoc pixel offsets (`--text-icon-offset-y`, `--nav-icon-lift`,
`--badge-icon-vertical-align`, `--file-tab-align-adjust`, and per-kind root-mark
translates) are retired, and `.counterpart-open` receives full primary ink
(`var(--text)`) as a documented design-system exception.
Automated static, icon-catalog, and headless Chrome tests enforce every invariant so
misalignment cannot silently return.

## Goals

- **View on GitHub button prominence and alignment:** raise `.counterpart-open` to full
  primary ink (`color: var(--text)`) in both themes as a documented exception, remove
  the spurious `-1 px` lift on `.counterpart-mark > svg`, and align `.view-header-end`
  and `.view-header-icon` vertically to the title’s x-height centerline across
  repository roots, subfolders, files, commits, pull requests, stacks, and issues
  (single-line and wrapping titles alike).
- **One alignment invariant inside every control:** center every icon’s true visual-ink
  bounds (`getBBox()`, including rotated glyphs such as `.toggle-chevron`) and every
  mixed-case or lowercase text label’s x-height centerline (`0.5ex` above baseline;
  `baseline - 0.5ex` in screen Y coordinates) on the control’s inner vertical midpoint
  across `.btn`, `.icon-btn`, `.chip`, `.chip-group`, `.chip-menu-trigger`,
  `.counterpart-open`, `.counterpart-more`, `.tab-btn`, `.menu-seg`, `.menu-item`,
  `.summary-toggle`, `.section-disclosure-trigger`, `.fold-expander`,
  `.file-header-badge`, `.github-pull-badge`, `.github-pull-label`,
  `.github-pull-required`, `.repo-pulse-topic`, `.folder-activity-feed-pill`,
  `.git-ref`, `.github-pull-stack-trigger`, `.table-live-pill`, `.table-stored-mark`,
  `.table-chip`, `.table-ref`, `.kbd`, and `.tree-container-badge`.
- **Same invariant outside buttons:** align `.view-header-icon`,
  `.view-header-standing-icon`, `.category-icon`, `.link-destination-icon`,
  `.tree-item-icon`, `.menu-item-icon`, `.search-palette-icon`,
  `.repo-pulse-inline-icon`, `.link-card-mark`, `.header-root-kind`,
  `.github-pull-state-icon`, `.github-issue-state-icon`, `.github-pull-readiness-icon`,
  `.github-pull-stack-icon`, `.github-pull-card-head`, and `.diff-file-bar` to the same
  x-height centerline without per-site pixel translates.
- **Self-centered SVG artwork:** normalize the `viewBox` vertical origin of all nine
  off-center SVGs (including the chip check CSS mask) and fix `_svg_markup_for_entry`’s
  JSDoc match on `milestone` so every drawn icon in `icon-catalog.yaml` centers its ink
  within its own `viewBox`, eliminating per-icon CSS compensations.
- **Lockstep documentation and automated enforcement:** update every affected section of
  `docs/design-system.md` and `docs/design-system-icons.md` atomically with the code,
  and guard the invariants in `tests/test_design_vocabulary.py`,
  `tests/test_icon_catalog.py`, `tests/test_view_header_chrome.py`,
  `tests/test_badge_alignment_chrome.py`, and `tests/test_text_icons_chrome.py`.

## Non-Goals

- Adding new neutral gray color tokens to the core palette unless an open question is
  resolved in favor of a dedicated mid-tone token.
- Changing control box heights (`--compact-chip-height`, `--badge-height`,
  `--chip-height`, `--ui-row-height`, `--section-bar-height`,
  `--pane-header-row-height`) or semantic corner-radius policy established in
  [Badge, chip, and icon system rigor](../done/plan-2026-12-24-badge-chip-and-icon-system-rigor.md).
- Changing server API routes, CLI output schemas, or persisted cache formats.
- Modifying native Swift/AppKit views in `apps/macos/` (macOS
  `apps/macos/Sources/ShellCore/Folders/RootMark.swift` embeds its own Swift copy of
  `markup` and `viewBox`, kept in sync with `source-kind-glyphs.json` by `RootMarkTests`
  in `FolderChooserTests.swift`; verify `RootMarkTests` stays green if
  `source-kind-glyphs.json` adds a `viewBox` field).

## Background

All measurements below were captured on 2026-12-28 in headless Google Chrome (scale
factor `1`, `tests/dom/chrome-session.mjs`) against the production stylesheets and
KPress font assets across all four `(theme, font)` combinations: `light`/`dark` and
`clean` (`Source Sans 3 Variable`) / `system` (`system-ui`, SF Pro on macOS). Signed Y
deltas use screen coordinates: **negative** means the subject sits **above** the target
centerline; **positive** means it sits **below**.

### 1. Color Token Audit (`View on GitHub` Ink)

Exact OKLCH declarations from `src/metabrowser/static/styles.css` and Chrome-computed
WCAG 2.1 relative-luminance contrast ratios against every relevant resting and hover
surface:

| Token | Theme | Declared OKLCH | Hex | vs `--viz-surface` / `--bg` | vs `--sidebar-bg` | vs `--hover-bg` |
| --- | --- | --- | --- | --- | --- | --- |
| `--text` | Light | `oklch(21.6% 0 89.9)` | `#1a1a1a` | **17.48:1** | 16.71:1 | 15.28:1 |
| `--header-text` | Light | `oklch(32.1% 0 89.9)` | `#333333` | **12.64:1** | 12.09:1 | 11.05:1 |
| `--viz-text-meta` | Light | `oklch(37.6% 0.031 259.8)` | `#384252` | **10.18:1** | 9.73:1 | 8.90:1 |
| `--muted` | Light | `oklch(56.1% 0.016 244.4)` | `#6d767e` | **4.62:1** | 4.42:1 | 4.04:1 |
| `--text` | Dark | `oklch(93.7% 0.007 247.9)` | `#e7ebef` | **14.88:1** | 13.01:1 | 10.28:1 |
| `--header-text` | Dark | `oklch(92.1% 0.009 247.9)` | `#e0e6eb` | **14.17:1** | 12.40:1 | 9.80:1 |
| `--viz-text-meta` | Dark | `oklch(80.5% 0.018 259.9)` | `#b9c0cb` | **9.74:1** | 8.52:1 | 6.73:1 |
| `--muted` | Dark | `oklch(74.1% 0.019 256.7)` | `#a4acb7` | **7.79:1** | 6.81:1 | 5.39:1 |

**Key conclusion:** the core chrome palette has **no** mid-tone darker gray that works
harmoniously across both themes.

- `--header-text` is meaningfully darker than `--muted` in light mode (`L=32.1%`,
  `12.64:1`), but in dark mode (`L=92.1%`, `14.17:1`) it is only `1.6%` lightness below
  `--text` (`L=93.7%`, `14.88:1`), making it functionally indistinguishable from
  `--text` while semantically tied to `--header-bg`.
- `--viz-text-meta` (`10.18:1` light, `9.74:1` dark) belongs to the process-graph
  `--viz-*` token plane and carries a chromatic blue-slate tint (`C=0.031`, `H=259.8`)
  rather than matching core neutral chrome.
- `--muted` drops to `4.62:1` on `--viz-surface` in light mode (`4.04:1` on
  `--hover-bg`), making the `16 px` solid GitHub mark look recessive beside the bold
  `24 px` `--text` repository title.
- Setting `.counterpart-open` to **`color: var(--text)`** (`17.48:1` light, `14.88:1`
  dark) matches `.btn` foreground ink and gives the primary external-navigation landmark
  appropriate visual weight in both themes without adding a single-consumer color token.

### 2. Header Geometry Audit (`.view-header` and `.page-header`)

Measured on a `24 px` bold title (`--page-title-line-height: 1.25` → `30 px` line box):

- **Clean (Source Sans 3):** baseline sits `22.00 px` below line-box top
  (`cap = 15.83 px`, `ex = 11.91 px`, `exMid = 16.05 px`, `capMid = 14.09 px`).
- **System (SF Pro):** baseline sits `24.00 px` below line-box top (`cap = 16.91 px`,
  `ex = 12.61 px`, `exMid = 17.70 px`, `capMid = 15.55 px`)—a **`2.00 px` baseline
  shift** inside the same `30 px` line box.

| Header Surface | Font | `.view-header-icon` ink vs `firstExMid` | `.counterpart-group` mid vs `lastExMid` | Button mid vs Icon ink mid | Button bottom below baseline | `.counterpart-mark` ink err | `.counterpart-more` chevron err |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Repo root (`folderGit2`) | Clean | `-1.55 px` | **`+1.95 px`** | **`+3.50 px`** | `8.00 px` | **`-1.21 px`** | `0.00 px` |
| Repo root (`folderGit2`) | System | **`-3.20 px`** | `+0.30 px` | **`+3.50 px`** | `6.00 px` | **`-1.21 px`** | `0.00 px` |
| Subfolder (`folder`) | Clean | **`-2.55 px`** | **`+1.95 px`** | **`+4.50 px`** | `8.00 px` | **`-1.21 px`** | `0.00 px` |
| Subfolder (`folder`) | System | **`-4.20 px`** | `+0.30 px` | **`+4.50 px`** | `6.00 px` | **`-1.21 px`** | `0.00 px` |
| Mirror root (`folderCloud`) / File (`doc`) | Clean | `-2.05 px` | **`+1.95 px`** | **`+4.00 px`** | `8.00 px` | **`-1.21 px`** | `0.00 px` |
| Mirror root (`folderCloud`) / File (`doc`) | System | **`-3.70 px`** | `+0.30 px` | **`+4.00 px`** | `6.00 px` | **`-1.21 px`** | `0.00 px` |
| Commit (`.git-commit-title-row`) | Clean | — | **`+1.95 px`** | — | `8.00 px` | **`-1.21 px`** | `0.00 px` |
| Pull request, single-line (`.github-pull-title-row`) | Clean / System | — | `-1.05 px` / **`-2.70 px`** | — | `5.00 px` / `3.00 px` | **`-1.21 px`** | `0.00 px` |
| **Issue (`issue-page.js`)** | Clean / System | — | **`+37.95 px` / `+36.30 px`** | — | **`44.00 px` / `42.00 px`** | **`-1.21 px`** | `0.00 px` |

Every pixel of header misalignment traces to five concrete defects:

1. **`.view-header-end { vertical-align: bottom; }` (`static/styles.css`):** pins the
   `24 px` split button to the bottom of the `30 px` line box (`y = 6..30`, midpoint
   `18.00 px`), extending `8.00 px` below the Clean baseline (`+1.95 px` below `exMid`,
   `+3.91 px` below `capMid`).
2. **`.view-header-icon` combines flex `align-items: flex-start`, `height: 1lh`, and
   `translate: 0 -1px`:** centers the icon on the untrimmed `30 px` line-box midpoint
   (`15.00 px`, ignoring SF Pro’s `2.00 px` lower baseline), then applies
   `.file-identity-icon > svg { translate: 0 var(--text-icon-offset-y); }` (`-1.00 px`)
   and leaves `folder`/`folderDot` (`-0.50 px`) and `folderGit2` (`+0.50 px`)
   uncompensated—producing a **`3.50–4.50 px` vertical step** between the leading folder
   icon and the trailing GitHub button on the same line.
3. **`.counterpart-mark > svg` receives blanket `translate: 0 -1px`
   (`static/styles.css`) plus `-0.21 px` `viewBox` drift:** shifts the GitHub mark
   **`1.21 px` above** the `.counterpart-open` inner center (`3.26 px` top clearance vs
   `5.69 px` bottom clearance) and **`1.21 px` higher** than the chevron inside
   `.counterpart-more` (`0.00 px`).
4. **`.github-pull-title-row > .view-header-end`
   (`builtin_plugins/github/styles.css`):** uses
   `margin-block-end: calc((var(--page-title-font-size) * var(--page-title-line-height) - var(--view-header-counterpart-height)) / 2)`
   (`3 px`), which centers on the geometric `30 px` line-box midpoint (`15.00 px`)
   rather than `exMid` (`16.05 px` Clean / `17.70 px` System), leaving the button
   `-1.05 px` (Clean) and `-2.70 px` (System) high.
5. **Issue page structural defect (`builtin_plugins/github/issue-page.js:1509, 1640`):**
   appends `counterpartCorner` directly into the `.page-header` flex column instead of
   wrapping `[heading, counterpartCorner]` in `.github-pull-title-row` as `pull-page.js`
   and `stack-page.js` do, dropping the button onto its own line `36–38 px` below the
   issue title.

### 3. All-Controls Vertical Centering Audit

Non-mutating baseline and `getBBox()` measurements across production controls:

| Control | Outer / Inner Height | Current Mechanism | Clean `exErr` / `svgInkErr` | System `exErr` / `svgInkErr` | Defect |
| --- | --- | --- | --- | --- | --- |
| `.btn` (`Refresh`, `buggy_pipe`) | `26 / 24 px` | Untrimmed `line-height: 1.5` | `+0.09 px` / — | **`+0.84 px`** / — | Sits low in System font |
| `.chip`, `.chip-group > .chip` | `24 / 22 px` | Untrimmed `line-height: 1.5` | `+0.09 px` / — | **`+0.84 px`** / — | Sits low in System font |
| `.chip-menu-trigger` (`Any type` with caret) | `24 / 22 px` | Flex, untrimmed text and `0.00 px` caret | `+0.09 px` / `0.00 px` | **`+0.84 px`** / `0.00 px` | Text drops `0.84 px` below caret in System |
| `.counterpart-open` / `.counterpart-more` | `24 / 22 px` | Flex with `-1 px` lift on mark | — / **`-1.21 px`** vs `0.00 px` | — / **`-1.21 px`** vs `0.00 px` | Mark `1.21 px` above center and chevron |
| `.tab-btn` (`OVERVIEW`, `SOURCE`) | `30 / 28 px` (Clean), **`28 / 26 px` (System)** | Asymmetric pad `7px` top / `4px` bot, untrimmed `normal` | **`+2.02 px`** / — | **`+2.78 px`** / — | Pushed low; shrinks `2 px` under `--section-bar-height` in System |
| `.menu-seg` (`sun`/`moon`/`serif`/`sans`) | `30 / 30 px` | Flex centered | — / `0.00 px` (`serif`: **`+0.33 px`**) | — / `0.00 px` (`serif`: **`+0.33 px`**) | `serif` path off-center by `+0.5` vb units |
| `.menu-item` (`Copy Link`, `Open in Browser`) | `29–30 px` (Clean), `28–30 px` (System) | Flex, untrimmed text with `-1 px` icon lift | `+0.59 px` / **`-1.00 px`** | **`+1.34 px`** / **`-1.00 px`** | **`1.59–2.34 px` vertical split** between icon and label |
| `.summary-toggle` (`8 files changed` with chev) | `24 / 24 px` | Flex, untrimmed `normal` and `0.00 px` chev | `+0.60 px` / `0.00 px` | **`+1.82 px`** / `0.00 px` | Text sits `1.82 px` below chevron in System |
| `.section-disclosure-trigger` (`Details`) | `21 / 21 px` | Flex, untrimmed `1.5` and `::after` mask | `+0.10 px` / `0.00 px` | **`+1.82 px`** / `0.00 px` | Text sits `1.82 px` below chevron in System |
| `.fold-expander` | `24 / 22 px` | Flex, untrimmed `normal` and `::before` mask | `+0.59 px` / `0.00 px` | **`+1.34 px`** / `0.00 px` | Text sits `1.34 px` below icon in System |
| `.file-header-badge` (`Running`, `running`) | `20 / 20 px` | `text-box: trim-both cap alphabetic` | **`+0.98 px`** / — | **`+1.00 px`** / — | Lowercase and mixed-case sit `~1 px` low |
| `.github-pull-badge` (`Checks failing`, `Met`) | `20 / 18 px` | `cap alphabetic` and `--badge-icon-vertical-align` | **`+0.98 px`** / **`+0.48 px`** | **`+1.00 px`** / **`+0.48 px`** | Text low by `1 px`; icon splits the difference (`+0.48 px`, `checkCheck` `+0.34 px`) |
| `.github-pull-label` (`bug`), `.repo-pulse-topic`, `.github-pull-required` | `16 / 14 px` | `text-box: trim-both cap alphabetic` | **`+1.04 px`** / — | **`+1.06 px`** / — | Descender clearance collapses to **`0.36–0.55 px`** (`2.40 px` top) |
| `.git-ref` (`fix/buggy_pipe`) compact / std | `16 px` / `20 px` | `text-box: trim-both cap alphabetic` | **`+0.91 px`** / **`+1.06 px`** | **`+0.92 px`** / **`+1.09 px`** | Sits `~1 px` low |
| `.github-pull-stack-trigger` (`[Layers] 12/12`) | `20 / 18 px` | Flex `layers` (`0.00 px`) and `cap` label | **`+0.98 px`** / `0.00 px` | **`+1.00 px`** / `0.00 px` | Label sits `1.00 px` below `layers` icon |
| `.table-live-pill`, `.table-stored-mark` | `24 / 22 px`, `16 / 14 px` | `text-box: trim-both cap alphabetic` | **`+1.04 px`** / — | **`+1.06 px`** / — | Sits `1 px` low |
| `.table-chip`, `.table-ref` | `24 / 22 px`, `16 / 14 px` | Untrimmed `line-height` | `+0.09 px` / — | **`+0.84 px`** / — | Sits low in System font |
| `.icon-btn` (`gear`, `refresh`, `cloud`, `copy`) | `24 / 22 px` | Flex centered | — / `0.00 px` | — / `0.00 px` | Centered; `.folder-up` uses text `↑` (`5.74 px` top vs `4.75 px` bot) |
| `.kbd` (`ENTER`, `T`), `.tree-container-badge` (`VT`) | `20 / 18 px`, `18 / 18 px` | Flex, untrimmed `1.5` | `+0.02 px` / — (`capErr = -0.95 px`) | `+0.78 px` / — (`capErr = -0.23 px`) | All-caps glyph sits high in Clean (`4.15 px` top vs `6.03 px` bot) |

### 4. Critical CSS Engine Constraint: `text-box` Is a No-Op on Flex Containers

Live Chrome verification (`btn-if-ex` vs `btn-ib-ex` vs `btn-if-span-ex`) confirmed a
specification rule that directly shapes our CSS architecture:

> **`text-box-trim` (`Inherited: no`) trims only block containers.** Applying
> `text-box: trim-both ex alphabetic` directly on a `display: flex` or
> `display: inline-flex` element has **zero effect** on either anonymous bare text runs
> or child `<span>` flex items.

Chrome measurements on a `24 px` bordered control (`12 px` bold, `line-height: 1.5`):

| Construction | Clean text rect (`top` / `bot`) | System text rect (`top` / `bot`) | Resulting `exErr` |
| --- | --- | --- | --- |
| `display: inline-flex; text-box: trim-both ex alphabetic` (bare text) | `3.00` / `4.00 px` (identical to untrimmed!) | `4.00` / `5.00 px` (identical to untrimmed!) | `+0.09 px` (Clean) / **`+0.84 px`** (System) |
| `display: inline-block; align-content: center; text-box: trim-both ex alphabetic` | `2.97` / `4.03 px` | `3.22` / `5.78 px` | **`-0.01 px` (Clean) / `0.00 px` (System)** |
| `display: inline-flex; align-items: center` with child `<span>` carrying `text-box: trim-both ex alphabetic` | `2.97` / `4.03 px` | `3.22` / `5.78 px` | **`-0.01 px` (Clean) / `0.00 px` (System)** |

Because a flex item (`<span>`) establishes a block formatting context (block container)
by CSS Flexbox rules, putting `text-box: trim-both ex alphabetic` on the text flex item
trims its height to exact `1ex` (`5.95 px` Clean / `6.45 px` System at `12 px` bold),
and the parent’s `align-items: center` places `exMid` at `0.00 px` on the exact same
axis as sibling SVG flex items.

### 5. `ex alphabetic` vs `cap alphabetic` Edge-Case Analysis

There are currently 16 `text-box: trim-both cap alphabetic` declarations across core and
plugin stylesheets (`styles.css`, `github/styles.css`, `diff/styles.css`,
`table/styles.css`, `folder/pulse.css`, `folder/activity.css`). Measured ink clearance
(`top` = rendered glyph top to inner top border; `bot` = rendered glyph bottom to inner
bottom border) across both font sets:

| Box and Label | Mode | Clean (`exErr` / `top` / `bot`) | System (`exErr` / `top` / `bot`) | Observation |
| --- | --- | --- | --- | --- |
| `16 px` (`b=1`) `"bug"` | `cap` | `+1.04` / `2.40` / **`0.37 px`** | `+1.06` / `2.40` / **`0.55 px`** | Descender nearly touches bottom border |
| `16 px` (`b=1`) `"bug"` | **`ex`** | **`0.00`** / **`1.36`** / **`1.41 px`** | **`0.00`** / **`1.34`** / **`1.61 px`** | Symmetric clearance; descender safe |
| `16 px` (`b=1`) `"fix/buggy_pipe"` | `cap` | `+1.04` / `2.26` / **`0.37 px`** | `+1.06` / `2.28` / **`0.55 px`** | Cramped bottom |
| `16 px` (`b=1`) `"fix/buggy_pipe"` | **`ex`** | **`0.00`** / **`1.22`** / **`1.41 px`** | **`0.00`** / **`1.22`** / **`1.61 px`** | Balanced top and bottom |
| `16 px` (`b=1`) `"LIVE"` (ALL CAPS) | `cap` | `+1.04` / `3.07` / `3.05 px` | `+1.06` / `2.76` / `2.78 px` | Dead center for all-caps rectangle |
| `16 px` (`b=1`) `"LIVE"` (ALL CAPS) | `ex` | `0.00` / **`2.03`** / **`4.09 px`** | `0.00` / **`1.70`** / **`3.84 px`** | Visually high (`2.06–2.14 px` skew) |
| `16 px` (`b=0`, `11.05 px`) `"fix/buggy_pipe"` | `cap` | `+0.91` / `3.65` / `2.03 px` | `+0.92` / `3.29` / `2.02 px` | Heavy bottom |
| `16 px` (`b=0`, `11.05 px`) `"fix/buggy_pipe"` | **`ex`** | **`0.00`** / **`2.74`** / **`2.94 px`** | **`0.00`** / **`2.37`** / **`2.94 px`** | Balanced |
| `20 px` (`b=1`) `"Open"` | `cap` | `+0.97` / `4.98` / `2.84 px` | `+1.00` / `4.55` / `2.64 px` | Sits low (`2.14 px` skew) |
| `20 px` (`b=1`) `"Open"` | **`ex`** | **`-0.01`** / **`4.00`** / **`3.82 px`** | **`0.00`** / **`3.55`** / **`3.64 px`** | Balanced (`0.18 / 0.09 px` skew) |
| `20 px` (`b=1`) `"Checks failing"` | `cap` | `+0.97` / `4.27` / `2.52 px` | `+1.00` / `3.88` / `2.51 px` | Sits low; splits from `14 px` icon |
| `20 px` (`b=1`) `"Checks failing"` | **`ex`** | **`-0.01`** / **`3.29`** / **`3.50 px`** | **`0.00`** / **`2.88`** / **`3.51 px`** | Balanced; shares exact `0.00 px` axis with icon |
| `20 px` (`b=1`) `"MERGED"` (ALL CAPS) | `cap` | `+0.97` / `4.98` / `4.91 px` | `+1.00` / `4.55` / `4.56 px` | Dead center for all-caps rectangle |
| `20 px` (`b=1`) `"MERGED"` (ALL CAPS) | `ex` | `-0.01` / **`4.00`** / **`5.89 px`** | `0.00` / **`3.55`** / **`5.56 px`** | `1.89–2.01 px` top-vs-bottom skew |
| `24 px` (`b=1`) `"Refresh"` / `"bug"` | `cap` | `+1.04` / `6.26–6.40` / `4.36–6.90 px` | `+1.06` / `6.34–6.39` / `4.55–6.67 px` | Low |
| `24 px` (`b=1`) `"Open"` / `"bug"` | **`ex`** | **`-0.01`** / **`5.36–5.89`** / **`5.41–5.63 px`** | **`0.00`** / **`5.34–5.51`** / **`5.61–5.73 px`** | Dead symmetric |

**Findings for ALL CAPS and fallback engines:**

- In production markup, status badges (`Open`, `Draft`, `Merged`, `Closed`, `Running`,
  `Live`, `Done`, `Failed`, `Checks failing`, `Required`, `Archived`, `Shallow`) are
  **Title Case or lowercase**, not ALL CAPS. Only components that enforce uppercase by
  contract—`.tab-btn` (`text-transform: var(--label-text-transform)`), `.kbd`
  (`text-transform: var(--kbd-text-transform)`), and `.tree-container-badge` (`VT`, `M`,
  `A`, `D`)—render exclusively capital glyphs with no lowercase x-height body or
  descenders.
- For **mixed-case and lowercase text**, `text-box: trim-both ex alphabetic` eliminates
  the `~1 px` low bias, rescues descender clearance in `16 px` bordered chips, and
  unifies text with flex-centered icons (`0.00 px` offset).
- For **explicitly uppercase-only controls** (`.tab-btn`, `.kbd`,
  `.tree-container-badge`), `text-box: trim-both cap alphabetic` centers the actual
  capital rectangle (`0.00 px` ink error) instead of pushing capitals `~1 px` high (see
  Open Question 1).
- **Fallback without `text-box` support:** browsers that do not parse `text-box` ignore
  the declaration and fall back to symmetric `line-height` centering (on `inline-block`
  controls, `line-height` equals inner box height; on `inline-flex` controls,
  `align-items: center` centers the line box).
  Measured fallback drift is `+0.09 px` (Clean) and `+0.78–+0.84 px` (System) with zero
  clipping or overflow.
  Where `overflow: hidden` requires block padding to keep descenders inside the trim box
  (`.git-ref-label`), gate that padding inside
  `@supports (text-box: trim-both ex alphabetic)`.

### 6. SVG `getBBox()` Optical Centering Audit

Every SVG across `static/icons.js`, `static/plugin-sdk-views.js`,
`static/source-kind-glyphs.json`, `shell_glyphs.py`, `static/styles.css` data URIs, and
all built-in plugin JS files checked by `tests/test_icon_catalog.py` was rendered in
Chrome and measured via `svg.getBBox()`. Most catalog entries are already vertically
centered (`dy = 0.00`), including `toggle` (`chevron-right`
`<path d="m9 18 6-6-6-6"/>`), which remains at exact **`inkMidErr = 0.00 px`** under
`rotate(0deg)`, `rotate(90deg)`, and `rotate(-90deg)`, and `CLOUD_SVG` (`dy = 0.00` both
online without slash and offline with slash).

Nine SVGs have vertical `getBBox()` offset (`|dy| > 0.05` viewBox units)—plus
`tests/test_icon_catalog.py:_svg_markup_for_entry` currently matches a JSDoc comment for
`milestone` (`github-list-chrome.js`) and extracts `messageSquare`’s `<svg>`, which must
be fixed alongside tightening the centering bound:

| Icon ID | Defined In | Current `viewBox` | Chrome `getBBox()` (`x, y, w × h`) | `dy` (vb) | `dy` at `14 / 16 / 24 px` | Centered `viewBox` |
| --- | --- | --- | --- | --- | --- | --- |
| `folder` | `static/icons.js` | `0 0 24 24` | `(2, 3, 20 × 17)` | `-0.50` | `-0.29 / -0.33 / -0.50 px` | `0 -0.5 24 24` |
| `folderDot` | `static/source-kind-glyphs.json` | `0 0 24 24` | `(2, 3, 20 × 17)` | `-0.50` | `-0.29 / -0.33 / -0.50 px` | `0 -0.5 24 24` |
| `folderGit2` | `static/source-kind-glyphs.json` | `0 0 24 24` | `(2, 3, 20 × 19)` | `+0.50` | `+0.29 / +0.33 / +0.50 px` | `0 0.5 24 24` |
| `github` | `static/plugin-sdk-views.js` | `-1.5 -1.5 19 19` | `(0, 0, 16 × 15.5)` | `-0.25` | `-0.18 / -0.21 / -0.32 px` | `-1.5 -1.75 19 19` |
| `star` | `static/plugin-sdk-views.js` | `0 0 24 24` | `(2, 2, 20 × 19.07)` | `-0.46` | `-0.27 / -0.31 / -0.46 px` | `0 -0.46 24 24` |
| `serif` | `static/icons.js` | `0 0 24 24` | `(5, 5, 14 × 15)` | `+0.50` | `+0.29 / +0.33 / +0.50 px` | `0 0.5 24 24` |
| `checkCheck` | `builtin_plugins/github/pull-readiness.js` | `0 0 24 24` | `(2, 6, 20 × 11.5)` | `-0.25` | `-0.15 / -0.17 / -0.25 px` | `0 -0.25 24 24` |
| `messageSquare` | `builtin_plugins/github/github-list-chrome.js` | `0 0 24 24` | `(2, 3, 20 × 19)` | `+0.50` | `+0.29 / +0.33 / +0.50 px` | `0 0.5 24 24` |
| `.chip-group[data-select]:not([data-check="off"]) > .chip::before` | `static/styles.css` (CSS mask) | `0 0 24 24` | `(4, 6, 16 × 11)` | `-0.50` | `-0.21 px` at `10 px` | `0 -0.5 24 24` |

Shifting `viewBox` min-y by `dy` preserves every upstream Lucide and Primer Octicons
path byte-for-byte while guaranteeing `inkCy == vbCy` everywhere the icon renders—at
`12 px`, `14 px`, `16 px`, `24 px`, or `1em`—with zero per-site CSS offsets.
(Minor horizontal `dx` exists on `listOrdered` `+0.20`, `listX` `-0.25`, and `milestone`
`+0.50`—all within `0.3 px` at `14 px` and intentionally left on their upstream grids
unless horizontal centering is also desired.)

### 7. Outside-Buttons Inline and Text-Adjacent Icon Audit

Measured icon visual-ink center minus adjacent text `exMid` (`svgInkMid - exMid`):

| Surface | Current Offset Rule | Clean `ink - ex` | System `ink - ex` | Root Cause |
| --- | --- | --- | --- | --- |
| `.view-header-standing-icon` (`star`, `gitFork`, `scale`) | Flex with `translate: 0 -1px` | `-0.99 to -1.26 px` | `-0.99 to -2.82 px` | Blanket `-1 px` lift; untrimmed label (`scale` `<a>` drops `1.82 px` in System) |
| `.tree-section-heading .category-icon` (flex) | `align-self: center` with `translate: 0 -1px` | `-1.09 px` | `-1.84 px` | Blanket `-1 px` lift; untrimmed heading label |
| `.category-icon` (block heading) | `vertical-align: --badge-icon-vertical-align` | `-0.57 px` | `-0.61 px` | Targets `(cap + ex)/4` midpoint instead of `0.5ex` |
| `.tree-item-icon.file-identity-icon` | Flex with `translate: 0 calc(-1px + -0.5px)` | **`-1.34 px`** | **`-2.09 px`** | **Double lift (`-1.5 px`)**; splits `1.50 px` above sibling `.tree-toggle` chevron (`+0.16 / -0.59 px`) |
| `.link-destination-icon` (chrome sans) | `vertical-align: -0.12em` with cap-targeting `translate` | `-1.23 to -1.41 px` | `-1.26 to -1.45 px` | Explicitly targets `capMid` (`ink - cap = -0.01 px`), sitting `~1.3 px` above `exMid` |
| `.link-destination-icon` (KPress `15 px` prose) | Same cap-targeting formula | `-1.67 px` | `-1.76 px` | Targets `capMid` (`-0.17 px`), sitting `~1.7 px` above `exMid` |
| `.repo-pulse-inline-icon` | Flex with `translate: 0 -1px` | `-1.10 px` | **`-2.82 px`** | Blanket `-1 px` lift and untrimmed text |
| `.link-card-mark` | Flex `height: 1lh` with `translate: 0 -1px` | `-1.10 px` | **`-2.82 px`** | Blanket `-1 px` lift and `1lh` box mismatch in SF Pro |
| `.github-pull-card-head` (`.actor-avatar` vs `.actor-name`) | Avatar `0.00 px`; `.actor-name` `cap alphabetic` | `-1.14 px` | `-1.16 px` | `cap` trim pushes `.actor-name` `exMid` `+1.14 px` below avatar center |
| `.diff-file-bar` (`.diff-file-chevron` vs `.diff-file-path`) | Chevron `-0.52 px`; path `cap alphabetic` | `-1.16 px` | `-1.18 px` | `cap` trim pushes path `exMid` below chevron |
| `.app-header` (`.header-root-kind` vs `.header-path-text`) | `translate: ±icon-glyph/48` per kind | `-0.03 px` | `-0.76 px` | Per-kind CSS hack; `.header-path-text` untrimmed in System |
| `.github-pull-state-icon`, `.github-issue-state-icon`, `.github-pull-readiness-icon`, `.github-pull-stack-icon` | `translate: 0 -1px` (except `.github-pull-wide-*` and `.github-pull-stack-trigger` `none`) | `-1.0 to -2.5 px` | `-1.0 to -3.7 px` | Blanket `-1 px` lift fighting flex/baseline geometry |

## Design

### Approach

Eliminate per-site vertical pixel nudges entirely and make optical alignment hold **by
construction** from four orthogonal layers:

1. **Artwork owns its own center:** every SVG’s `viewBox` centers its drawn `getBBox()`
   so `inkMid == domMid` (`0.00 px`) at any size or 90° rotation.
2. **Inline context aligns on `exMid` via `vertical-align: middle`:** by CSS Inline
   Layout Level 3, `vertical-align: middle` places a replaced or `inline-flex` box’s
   vertical midpoint at `parent baseline - 0.5ex` (`exMid`). No magic pixel math or
   font-specific metric table is required—Chrome and WebKit compute `0.5ex` from the
   active font (`Source Sans 3`, `SF Pro`, `PT Serif`, or any user fallback).
   Chrome verification confirmed `svgInkMid - exMid = -0.01 px` in both `clean` and
   `system` fonts.
3. **Box-centered controls trim text to `ex alphabetic` on block containers:** a shared
   token `--text-box-trim: trim-both ex alphabetic` applies to every block-container
   control (`display: inline-block; align-content: center;`) and every text child flex
   item (`<span>` inside `display: inline-flex; align-items: center;`). Because flex
   containers do not trim bare text, any `inline-flex` control containing text either
   wraps its text in a child element or uses
   `display: inline-block; align-content: center` with `vertical-align: middle` icons.
   Every sibling SVG flex item sits at `domMid = 0`, every trimmed text item sits at
   `exMid = 0`, so `icon inkMid == text exMid == container innerMid` (`0.00 px`).
4. **Multiline headings anchor leading icons to line 1 and trailing buttons to the last
   line on `exMid`:** flex `align-items: first baseline` with a zero-width strut and
   `vertical-align: middle` anchors leading icons to line 1’s `exMid`, while title-sized
   inline flow with `vertical-align: middle` anchors `.view-header-end` to the last
   line’s `exMid`.

### Components

#### 1. Self-Centered SVG Artwork (`viewBox` Normalization)

- Update the `viewBox` origin on the nine off-center SVGs listed in Background §6:
  - `static/icons.js`: `folder` (`0 -0.5 24 24`) and `serif` (`0 0.5 24 24`).
  - `static/source-kind-glyphs.json` and `src/metabrowser/source_kind_marks.py`: add an
    optional `viewBox` property per entry (`folderDot`: `0 -0.5 24 24`, `folderGit2`:
    `0 0.5 24 24`, `folderCloud`: `0 0 24 24`) and emit it in `source_kind_svg()` so
    first-paint server markup and copied `.view-header-icon` markup are both centered.
    Retire the `.header-root-kind[data-root-kind="folder"] > svg` and
    `[data-root-kind="git"] > svg` translate rules in `static/styles.css`.
  - `static/plugin-sdk-views.js`: `destinationGlyphs.github` (`-1.5 -1.75 19 19`) and
    `pulseGlyphs.star` (`0 -0.46 24 24`).
  - `builtin_plugins/github/pull-readiness.js`: `checkCheck` (`0 -0.25 24 24`).
  - `builtin_plugins/github/github-list-chrome.js`: `messageSquare` (`0 0.5 24 24`).
  - `static/styles.css`: chip check CSS mask (`viewBox='0 -0.5 24 24'`).
- Fix `tests/test_icon_catalog.py:_svg_markup_for_entry` so it requires an `<svg`
  literal on the assignment (preventing the JSDoc `milestone: string | null,` match) and
  refresh `milestone`’s recorded `ink_bounds` in `icon-catalog.yaml`.
- Update `src/metabrowser/data/icons/icon-catalog.yaml` with the normalized `view_box`
  values and regenerate `docs/design-system-icons.md` tables via
  `devtools/render_icon_catalog.py`.
- Tighten `test_drawn_svg_ink_bounds_match_catalog_and_stay_centered` in
  `tests/test_icon_catalog.py` from `abs(ink_center_y - vb_center_y) <= 1.5` to
  `<= 0.15` viewBox units so no future off-center SVG can enter the catalog.

#### 2. View on GitHub Button Ink and Header Vertical Alignment

- **Ink (`static/styles.css`):**
  - Change `.counterpart-open` resting color from `color: var(--muted)` to
    `color: var(--text)` (hover and focus keep `color: var(--text)` plus the shared chip
    `--hover-bg` fill and `--focus-ring-color` focus ring).
    Document this as an explicit design-system exception in `docs/design-system.md`
    ([View on GitHub](../../../design-system.md#view-on-github)) because the GitHub mark
    is a primary external-navigation landmark anchored directly beside the page title.
  - Keep `.counterpart-more` at `color: var(--muted)` at rest (rising to `var(--text)`
    on hover, focus, or `[aria-expanded="true"]`) so the primary mark leads and the
    trailing menu chevron stays quiet like every other disclosure chevron (Open Question
    2).
  - Remove `.counterpart-mark` from the `:is(...) > svg` `--text-icon-offset-y`
    translate selector in `static/styles.css` (which is retired altogether in Phase 2).
- **View header (`.view-header` in `static/styles.css`):**
  - Set
    `font-size: var(--page-title-font-size); line-height: var(--page-title-line-height);`
    on `.view-header-title-group` (and `.git-commit-title-row`). `.view-header-line`
    already declares `font-size: var(--body-font-size);`, and `.view-header-end` sets
    `font-size: var(--ui-small-font-size); line-height: normal;`.
  - Change `.view-header-end` from `vertical-align: bottom` to `vertical-align: middle`.
  - Change `.view-header-heading` from `align-items: flex-start` to
    `align-items: first baseline`.
  - Update `.view-header-icon.file-identity-icon` to
    `display: inline-block; width: 1em; height: auto;` with a zero-width inline strut
    (`::before { content: "\200b"; }`) and
    `> svg { display: inline-block; width: 1em; height: 1em; vertical-align: middle; }`.
  - **Chrome-verified geometry** (tested in `clean` and `system` on `root-git`,
    `root-folder`, and `wrapped`):
    - Single-line heading height stays exact `30.00 px` (zero line-box expansion).
    - `iconInkMid - firstExMid = +0.12 px` (Clean) / `+0.16 px` (System).
    - `btnMid - lastExMid = +0.12 px` (Clean) / `+0.16 px` (System).
    - **`btnMid - iconInkMid = 0.00 px`** in both Clean and System.
    - **`markInkMid - btnMid = 0.00 px`** and **`chevInkMid - btnMid = 0.00 px`**.
    - **`lineBaseline - titleBaseline = 0.00 px`** (metadata line stays locked to title
      baseline).
    - On wrapping titles, `.view-header-icon` stays anchored to line 1’s `exMid`
      (`+0.13 px`) while `.view-header-end` follows the last line’s `exMid`.
- **Page headers (`.github-pull-title-row` and `issue-page.js`):**
  - Fix `builtin_plugins/github/issue-page.js` (both cold and ready header paths around
    lines 1509 and 1640) to wrap `[heading, counterpartCorner]` inside
    `<div class="github-pull-title-row">`, matching `pull-page.js` and `stack-page.js`.
  - Replace the geometric midpoint `margin-block-end` formula on
    `.github-pull-title-row > .view-header-end` (`builtin_plugins/github/styles.css`)
    with `align-items: last baseline` on `.github-pull-title-row` plus a title-font
    strut or `vertical-align: middle` inside an inline-wrapped title row (or
    `margin-block-end` derived from the font’s `0.5ex` via `align-self: last baseline` /
    inline flow), and give `.github-pull-title > .github-pull-state-icon` and
    `.github-issue-state-icon` the same first-baseline `::before` strut and
    `vertical-align: middle` SVG construction as `.view-header-icon` so PR, stack, and
    issue headers match file and folder headers in both Clean and System fonts.

#### 3. Shared Optical Control-Alignment Tokens and Primitives

Introduce two explicit optical trim tokens in `src/metabrowser/static/styles.css`:

```css
/* Optical vertical centering of text inside controls and beside icons:
   mixed-case and lowercase labels center on the lowercase x-height band
   (the crossbar of lowercase "e"); explicitly uppercase-only chrome
   (tabs, keycaps, uppercase change/container badges) centers on cap height. */
--text-box-trim: trim-both ex alphabetic;
--text-box-trim-caps: trim-both cap alphabetic;
```

Apply one consistent rule by container kind across core (`styles.css`) and all built-in
plugins:

1. **Block-container text controls**
   (`display: inline-block; align-content: center; text-box: var(--text-box-trim);`):
   - `.btn` (set explicit `block-size: var(--ui-row-height)` or symmetric block padding
     so `Refresh` and sibling pills align cleanly; keep `line-height` fallback equal to
     inner box height), `.chip`, `.chip-group > .chip`, `.file-header-badge`,
     `.github-pull-badge`, `.github-pull-label`, `.github-pull-required`,
     `.repo-pulse-topic`, `.folder-activity-feed-pill`, `.table-live-pill`,
     `.table-stored-mark`, `.table-ref`.
   - Any inline icon inside a block-container badge (`.github-pull-badge-glyph`) uses
     `display: inline-block; vertical-align: middle;` (retiring
     `--badge-icon-vertical-align`), putting the icon’s midpoint at `baseline - 0.5ex`,
     which coincides with `innerMid` (`0.00 px`) when the badge trims to
     `ex alphabetic`.
2. **Flex controls with icon and text** (`display: inline-flex; align-items: center;`):
   - Apply `text-box: var(--text-box-trim)` to the **text flex-item child** (never only
     on the flex container, which Chrome ignores):
     - `.chip-menu-trigger > :not(.chip-menu-caret)` (wrap bare label text in a `<span>`
       where not already wrapped)
     - `.menu-item-label`
     - `.parent-nav-btn > :not(.parent-nav-arrow)`
     - `.summary-toggle > :not(.summary-toggle-chevron)`
     - `.git-ref-label` (updating `@supports (text-box: trim-both ex alphabetic)` block
       padding from `(height - 1cap)/2` to `(height - 1ex)/2` so `overflow: hidden`
       never clips descenders)
     - `.github-pull-stack-trigger > .github-pull-stack-position`
     - `.table-chip-label`
     - `.section-disclosure-trigger` and `.fold-expander`: wrap label text in a `<span>`
       or switch to
       `display: inline-block; align-content: center; text-box: var(--text-box-trim);`
       with `display: inline-block; vertical-align: middle;` on the `::before`/`::after`
       chevron mask (check all call sites before picking one).
   - Remove every `translate: 0 var(--text-icon-offset-y)` from icons inside flex
     controls (`.menu-item-icon > svg`, `.counterpart-mark > svg`,
     `.search-palette-icon > svg`, `.github-pull-stack-icon > svg`).
3. **Explicitly uppercase-only controls (`--text-box-trim-caps`):**
   - `.tab-btn`: replace asymmetric `--file-tab-padding-top` /
     `--file-tab-padding-bottom` / `--file-tab-align-adjust` with explicit
     `block-size: var(--section-bar-height); display: inline-block; align-content: center; text-box: var(--text-box-trim-caps);`
     (or, where a tab holds a count pill in an `inline-flex` container, wrap the label
     in a child `<span>` carrying `text-box: var(--text-box-trim-caps)`—never on the
     bare flex container itself) so tabs always hold exact `--section-bar-height` across
     both Clean and System fonts and center their uppercase labels symmetrically above
     the active bottom indicator.
   - `.kbd` and `.tree-container-badge`: use
     `display: inline-block; align-content: center;` with
     `text-box: var(--text-box-trim-caps)` (while keeping `.tree-container-badge`
     participating cleanly in `.tree-item`’s `align-self: baseline` row text rule).
4. **Icon-only controls (`.icon-btn`, `.menu-seg`, `.counterpart-open`,
   `.counterpart-more`):**
   - `display: inline-flex; align-items: center; justify-content: center;` with zero
     `translate` on the `<svg>`. With Layer 1’s centered `viewBox`s, every icon-only
     control centers its drawn ink at exact `0.00 px`.
   - Replace the bare Unicode arrow `↑` inside `.folder-up` (`.parent-nav-arrow`) with a
     centered Lucide `arrow-up` SVG or confirm whether `.parent-nav-arrow` stays text
     (Open Question 3).

#### 4. Outside-Buttons Inline and Text-Adjacent Icon Unification

Retire the ad-hoc offset tokens completely (`--text-icon-offset-y`, `--nav-icon-lift`,
and `--badge-icon-vertical-align`) and migrate every outside-button site onto one of two
standard rules:

- **Inline flow icons (inside running text or block headings):**
  - `.category-icon` (block heading): `vertical-align: middle;` (retires
    `--badge-icon-vertical-align`; Chrome-verified `-0.01 px` from `exMid`).
  - `.link-destination-icon` (`static/styles.css`): retire `--link-icon-baseline-sink`
    and `--text-icon-offset-y` cap-centering formula; use
    `display: inline-flex; align-items: center; vertical-align: middle; line-height: 0;`
    so file and external link marks align on `exMid` in both chrome sans and KPress
    prose (`PT Serif` and sans).
  - `.github-pull-stack-other` (`builtin_plugins/github/styles.css`): replace
    `vertical-align: -0.125em` with `vertical-align: middle`.
  - `.mb-image-fallback::before` (`static/styles.css`): replace `vertical-align: -0.2em`
    with `vertical-align: middle`.
- **Flex-row icons beside text:**
  - `.view-header-standing-icon`, `.repo-pulse-inline-icon`,
    `.tree-section-heading .category-icon`, `.header-root-kind`,
    `.github-pull-state-icon`, `.github-issue-state-icon`,
    `.github-pull-readiness-icon`, `.github-pull-stack-icon`: remove
    `translate: 0 var(--text-icon-offset-y)`. Ensure single-line flex rows trim their
    adjacent text flex item with `text-box: var(--text-box-trim)` (for example
    `.header-path-text`, `.tree-section-label`,
    `.view-header-standing-item > :not(.view-header-standing-icon)`,
    `.github-pull-card-head`, `.github-pull-card-head .actor-identity > .actor-name`,
    `.diff-file-bar` text items) so icon ink center and text `exMid` coincide
    (`0.00 px`) in both Clean and System fonts.
  - `.tree-item` (Files navigation): remove both `--text-icon-offset-y` and
    `--nav-icon-lift` (`-1.50 px` double lift!)
    from `.tree-item-icon > svg` and `.tree-item-icon.file-identity-icon > svg`. Because
    `.tree-item` aligns its text slots (`.tree-item-name`, `.tree-item-age-inline`,
    `.tree-item-size`, `.tree-container-badge`) on `align-self: baseline`, trim
    `.tree-item-name` (or tune its single row baseline position) so the row’s text
    `exMid`, `.tree-toggle` chevron (`0.00 px`), and `.tree-item-icon` (`0.00 px`) all
    sit on one horizontal centerline across both Clean and System fonts—closing the
    current `1.50 px` step between folder chevrons and file icons!
  - `.link-card-mark`: switch `.link-card-name` to `align-items: first baseline` with
    the same `::before` zero-width strut and `vertical-align: middle` SVG pattern as
    `.view-header-icon`, retiring `translate: 0 var(--text-icon-offset-y)`.

#### 5. Atomic Documentation Updates (`docs/design-system.md` and `docs/design-system-icons.md`)

Every section below must be updated in the same commit/PR as the CSS and JS change that
modifies its behavior so the design system never drifts from implementation:

**In `docs/design-system.md`:**

1. **[View Headers](../../../design-system.md#view-headers):** document that
   `.view-header-icon`, the title’s x-height centerline, and `.view-header-end` (View on
   GitHub) share one vertical centerline on single-line titles (with the icon anchored
   to line 1’s `exMid` and the button to the last line’s `exMid` on wrapping titles),
   while `.view-header-line` stays on the title’s baseline.
2. **[Page Headers](../../../design-system.md#page-headers):** document unified
   `.github-pull-title-row` placement across pull requests, stacks, and issues
   (`issue-page.js`), with leading state icons and trailing View on GitHub buttons on
   the title’s x-height centerline.
3. **[View on GitHub](../../../design-system.md#view-on-github):** update the link’s
   resting ink from muted gray (`--muted`) to full primary ink (`--text`) as a
   documented exception for a primary external-navigation landmark, state the chevron’s
   resting ink (`--muted`, rising to `--text` on hover/focus/open), and note that both
   internal glyphs sit centered on the split button’s vertical midpoint.
4. **[Control Families](../../../design-system.md#control-families),
   [Chip Sizes](../../../design-system.md#chip-sizes), and
   [Badges](../../../design-system.md#badges):** replace
   `text-box: trim-both cap alphabetic` with the unified optical vertical-alignment
   contract (`--text-box-trim: trim-both ex alphabetic` on block containers and text
   flex items, `--text-box-trim-caps` for uppercase-only chrome, progressive-enhancement
   fallback for engines without `text-box`, and `vertical-align: middle` for inline
   badge glyphs).
5. **[Link Destination Icons](../../../design-system.md#link-destination-icons):**
   update inline link icon alignment from capital-height centering
   (`--link-icon-baseline-sink` and `--text-icon-offset-y`) to x-height centering via
   `vertical-align: middle`.
6. **[Row Text Shares a Baseline](../../../design-system.md#row-text-shares-a-baseline):**
   replace the sentence stating that the View on GitHub button “sits on the bottom of
   the title’s line” with x-height (`vertical-align: middle`) alignment, and reconcile
   tree-row icon and chevron centering.
7. **[Keyboard Keys](../../../design-system.md#keyboard-keys):** document
   `--text-box-trim-caps` centering on `.kbd` uppercase keycaps.
8. **[Icons and Icon Buttons](../../../design-system.md#icons-and-icon-buttons) /
   [One Glyph Size](../../../design-system.md#one-glyph-size) /
   [Source Kind Marks](../../../design-system.md#source-kind-marks):** remove references
   to `--text-icon-offset-y`, `--nav-icon-lift`, and the `.header-root-kind` per-kind
   CSS translates; document that every SVG centers its own ink inside its `viewBox`
   (held by `tests/test_icon_catalog.py`), eliminating per-site pixel lifts.
9. **[The Tab Bar](../../../design-system.md#the-tab-bar):** document fixed
   `--section-bar-height` height across both font sets and symmetric
   `--text-box-trim-caps` centering on `.tab-btn` (retiring `--file-tab-align-adjust`,
   naming the token rather than restating its pixel value).

**In `docs/design-system-icons.md` (and
`src/metabrowser/data/icons/icon-catalog.yaml`):**

1. **[File Formats](../../../design-system-icons.md#file-formats):** verify prose
   matches the unified slot alignment rule in `docs/design-system.md#one-glyph-size`.
2. **[Source Kinds](../../../design-system-icons.md#source-kinds),
   [The Ordinary Folder](../../../design-system-icons.md#the-ordinary-folder), and
   [Git and GitHub Objects](../../../design-system-icons.md#git-and-github-objects):**
   update `github` ink in `icon-catalog.yaml` (`--text` on View on GitHub; the link’s
   elsewhere) and regenerate the marked tables via `devtools/render_icon_catalog.py`.
3. **[The Check](../../../design-system-icons.md#the-check):** document the tightened
   SVG `getBBox()` vertical-centering invariant enforced by
   `test_drawn_svg_ink_bounds_match_catalog_and_stay_centered` in
   `tests/test_icon_catalog.py` (citing the test rather than restating an unpinned
   numeric threshold).

### API Changes

- **HTTP routes and CLI (`metab`):** none.
- **Internal CSS custom properties (`static/styles.css`):**
  - Added: `--text-box-trim` (`trim-both ex alphabetic`), `--text-box-trim-caps`
    (`trim-both cap alphabetic`).
  - Retired: `--text-icon-offset-y`, `--nav-icon-lift`, `--badge-icon-vertical-align`,
    `--file-tab-align-adjust`, `--link-icon-baseline-sink`.
- **Internal glyph asset schema (`static/source-kind-glyphs.json`):** add per-kind
  `viewBox` field consumed by `source_kind_svg()` in
  `src/metabrowser/source_kind_marks.py` (with `icon-catalog.yaml` updated in the same
  commit).

## Implementation Plan

### Phase 1: Self-Centered SVGs, View on GitHub Ink and Header Alignment, and Issue Header Fix

- [x] Normalize `viewBox` origins on the nine off-center SVGs (`folder`, `folderDot`,
  `folderGit2`, `github`, `star`, `serif`, `checkCheck`, `messageSquare`, and the chip
  check CSS mask in `static/styles.css`), fix `_svg_markup_for_entry`’s JSDoc match on
  `milestone` and refresh `milestone`’s `ink_bounds`, wire per-kind `viewBox` through
  `source-kind-glyphs.json` and `source_kind_marks.py`, retire the
  `.header-root-kind[data-root-kind=...]` CSS translates, update `icon-catalog.yaml`,
  regenerate `docs/design-system-icons.md` tables, and tighten
  `test_drawn_svg_ink_bounds_match_catalog_and_stay_centered` to `<= 0.15` viewBox
  units.
- [x] Raise `.counterpart-open` ink to `var(--text)` (documented exception), confirm
  `.counterpart-more` chevron ink per Open Question 2, and remove `.counterpart-mark`
  from the blanket `-1 px` translate rule so both glyphs sit at `0.00 px` inside
  `.counterpart-group`.
- [x] Align `.view-header-heading`, `.view-header-icon`, `.view-header-title-group`,
  `.view-header-end`, `.git-commit-title-row`, and `.github-pull-title-row` onto the
  title’s x-height centerline (`align-items: first baseline`, zero-width strut, and
  `vertical-align: middle` for leading icons; title font metrics and
  `vertical-align: middle` for `.view-header-end`), and wrap `issue-page.js`’s
  `[heading, counterpartCorner]` in `.github-pull-title-row`.
- [x] Update `tests/test_view_header_chrome.py` and `tests/dom/view-header-chrome.mjs`
  to verify `.counterpart-open` `--text` ink, `|btnMid - lastExMid| <= 0.5 px`,
  `|iconInkMid - firstExMid| <= 0.5 px`, `|btnMid - iconInkMid| <= 0.5 px` on
  single-line headers, and `|markInkMid - btnMid| <= 0.25 px` and
  `|chevInkMid - btnMid| <= 0.25 px` across both themes and font sets.
- [x] Update `docs/design-system.md`
  ([View Headers](../../../design-system.md#view-headers),
  [Page Headers](../../../design-system.md#page-headers),
  [View on GitHub](../../../design-system.md#view-on-github),
  [Row Text Shares a Baseline](../../../design-system.md#row-text-shares-a-baseline),
  [Source Kind Marks](../../../design-system.md#source-kind-marks)) and
  `docs/design-system-icons.md` atomically in the same change.

### Phase 2: Unified `ex`-Centerline Contract Across All Controls, Outside-Button Icons, and Gates

- [x] Define `--text-box-trim` (`trim-both ex alphabetic`) and `--text-box-trim-caps`
  (`trim-both cap alphabetic`) in `static/styles.css` and migrate every control family
  (`.btn`, `.icon-btn`, `.chip`, `.chip-group`, `.chip-menu-trigger`, `.tab-btn`,
  `.menu-seg`, `.menu-item`, `.summary-toggle`, `.section-disclosure-trigger`,
  `.fold-expander`, `.file-header-badge`, `.github-pull-badge`, `.github-pull-label`,
  `.github-pull-required`, `.repo-pulse-topic`, `.folder-activity-feed-pill`,
  `.git-ref`, `.github-pull-stack-trigger`, `.table-live-pill`, `.table-stored-mark`,
  `.table-chip`, `.table-ref`, `.kbd`, `.tree-container-badge`), applying `text-box`
  only to block containers or text flex-item children (never bare flex containers) and
  fixing `.tab-btn` to hold `--section-bar-height` (`30 px`) in both font sets.
- [x] Retire `--text-icon-offset-y`, `--nav-icon-lift`, `--badge-icon-vertical-align`,
  `--file-tab-align-adjust`, and `--link-icon-baseline-sink`, migrating every
  outside-button inline and flex-row icon site (`.view-header-standing-icon`,
  `.category-icon`, `.link-destination-icon`, `.tree-item-icon`,
  `.repo-pulse-inline-icon`, `.link-card-mark`, `.github-pull-state-icon`,
  `.github-issue-state-icon`, `.github-pull-readiness-icon`, `.github-pull-stack-icon`,
  `.github-pull-card-head`, `.diff-file-bar`) onto `vertical-align: middle` or trimmed
  flex centering.
- [x] Add static CSS structural checks in `tests/test_design_vocabulary.py`:
  - Reject any `text-box` declaration whose value is not `var(--text-box-trim)` or
    `var(--text-box-trim-caps)`, and reject `text-box` declared directly on a
    `display: flex` or `display: inline-flex` rule (making the flex no-op bug impossible
    by construction).
  - Reject arbitrary vertical `translate` / `transform: translateY` or non-baseline
    literal `vertical-align` pixel/em nudges on icon selectors across core and plugin
    stylesheets.
  - Evolve `test_badges_center_their_capitals_in_the_box_they_had` to assert the unified
    `--text-box-trim` / `--text-box-trim-caps` tokens.
- [x] Upgrade Chrome geometry tests (`tests/test_badge_alignment_chrome.py`,
  `tests/dom/badge-alignment-chrome.mjs`, `tests/test_text_icons_chrome.py`,
  `tests/dom/text-icons-chrome.mjs`) to measure true `getBBox()` SVG ink centers
  (including rotated `.toggle-chevron`) and non-mutating text `exMid` / `capMid` across
  both themes (`light` / `dark`) and both font sets (`clean` / `system`), asserting
  `|exMid - innerMid| <= 0.35 px` on mixed/lowercase controls,
  `|svgInkMid - innerMid| <= 0.35 px` on all control icons, and
  `|svgInkMid - exMid| <= 0.50 px` on outside-button icon-beside-text rows.
- [x] Update the remaining sections of `docs/design-system.md`
  ([Control Families](../../../design-system.md#control-families),
  [Chip Sizes](../../../design-system.md#chip-sizes),
  [Badges](../../../design-system.md#badges),
  [Link Destination Icons](../../../design-system.md#link-destination-icons),
  [Keyboard Keys](../../../design-system.md#keyboard-keys),
  [Icons and Icon Buttons](../../../design-system.md#icons-and-icon-buttons) /
  [One Glyph Size](../../../design-system.md#one-glyph-size),
  [The Tab Bar](../../../design-system.md#the-tab-bar)) and run `make verify`.

## Testing Strategy

- **Static stylesheet invariants (`tests/test_design_vocabulary.py`):** ban un-tokenized
  `text-box` values, ban `text-box` on flex containers (`display: flex` /
  `inline-flex`), ban ad-hoc vertical `translate` or numeric `vertical-align` nudges on
  icon rules, and verify WCAG contrast for `.counterpart-open` (`var(--text)`) and
  `.counterpart-more` in both themes.
- **SVG artwork centering (`tests/test_icon_catalog.py`):** enforce
  `abs(ink_center_y - vb_center_y) <= 0.15` viewBox units across every drawn SVG in
  `icon-catalog.yaml`, plus SoftSchema contract and generated-table parity.
- **Chrome computed-geometry and `getBBox()` invariants:**
  - `tests/test_view_header_chrome.py`: repo root (`folderGit2`, `folderCloud`,
    `folderDot`), subfolder (`folder`), file (`doc`), wrapping title, commit header, PR
    header, and issue header in both themes and both font sets (`clean` and `system`).
  - `tests/test_badge_alignment_chrome.py`: full matrix of buttons, chips, split
    buttons, tabs, menu items, menu segments, disclosures, badges, ref chips, and
    descender clearance in `16 px` and `20 px` boxes in both themes and both font sets.
  - `tests/test_text_icons_chrome.py`: outside-button inline and flex-row icons
    (`.link-destination-icon`, `.tree-item-icon`, `.category-icon`,
    `.view-header-standing-icon`, `.link-card-mark`, `.header-root-kind`) in chrome sans
    and KPress prose (both serif and sans reading modes).
- **WebKit parity (`make macos-webkit-gate` when on macOS):** spot-check `text-box`
  rounding and `vertical-align: middle` in WKWebView, plus verify `RootMarkTests` in
  `apps/macos` passes with `source-kind-glyphs.json`.
- **Handoff gate:** `make verify` clean on each phase boundary.

## Rollout Plan

Land Phase 1 first so the immediately visible **View on GitHub** ink, header vertical
alignment, issue-page title-row placement, and self-centered SVG `viewBox` fixes ship
with full Chrome header coverage and updated header documentation.
Land Phase 2 next as a single coordinated design-system pass migrating all controls,
outside-button icons, static/Chrome gates, and remaining design-system documentation.
Write a concise user-visible changelog fragment in `changelog.d/` covering the improved
**View on GitHub** button prominence and optical vertical alignment.

## Open Questions

1. **ALL-CAPS labels (`LIVE`, `MERGED`, `VT`, `OVERVIEW`, `ENTER`) under `ex` vs
   `cap`:** `text-box: trim-both ex alphabetic` centers lowercase and mixed-case labels
   to `0.00 px` and rescues `16 px` descender clearance (`0.37 px` → `1.41 px`), but
   lifts purely ALL-CAPS strings `~1.0 px` high (`2.03 px` top vs `4.09 px` bottom in
   `16 px`; `4.00 px` vs `5.89 px` in `20 px`). **Recommended default:** use
   `--text-box-trim` (`trim-both ex alphabetic`) for all natural-case controls and
   badges (including `.file-header-badge` and `.github-pull-badge`, whose real labels
   are Title Case or lowercase), and use `--text-box-trim-caps`
   (`trim-both cap alphabetic`) solely on controls that enforce uppercase by CSS or
   fixed acronym (`.tab-btn`, `.kbd`, `.tree-container-badge`). Confirm whether any
   badge that can display an all-caps label (such as user-authored all-caps GitHub PR
   labels like `DOCS`) should stay on `ex` for uniform row alignment with lowercase
   sibling labels (`bug`).
2. **`.counterpart-more` split-button chevron ink:** `.counterpart-open` moves to
   `var(--text)` (`17.48:1` light / `14.88:1` dark) because the GitHub mark is a primary
   landmark. Should the adjacent `.counterpart-more` dropdown chevron stay `var(--muted)`
   at rest (rising to `var(--text)` on hover/focus/open) or also take `var(--text)` to
   match the mark? **Recommended default:** keep `.counterpart-more` at `var(--muted)` at
   rest so the primary action mark leads visually and the chevron matches every other
   disclosure chevron in the app (`.chip-menu-caret`, `.toggle-chevron`).
3. **Eight off-center SVG `viewBox` adjustments and `.folder-up` arrow glyph:**
   - Confirm updating the `viewBox` vertical origin (preserving upstream paths
     byte-for-byte) on all eight off-center SVGs (`folder`, `folderDot`, `folderGit2`,
     `github`, `star`, `serif`, `checkCheck`, `messageSquare`), which retires the
     `.header-root-kind` per-kind translates and fixes `folder` (`-0.50 px` at `24 px`)
     and `github` (`-0.21 px` at `16 px`) globally.
   - Confirm whether `.folder-up` (`↑` Unicode character, `5.74 px` top vs `4.75 px`
     bottom inside `24 px` `.icon-btn`) should stay Unicode text (trimmed via
     `--text-box-trim-caps`) or switch to a centered Lucide `arrow-up` SVG in Phase 2.
     **Recommended default:** adjust all eight `viewBox` origins in Phase 1; replace
     `.folder-up`’s text `↑` with Lucide `arrow-up` SVG (aligned with the icon-system
     direction to replace ad-hoc Unicode UI controls) or keep it scoped out if you
     prefer leaving `.parent-nav-arrow` untouched.
4. **Files tree row icon and text alignment (`.tree-item`):** removing the current
   `-1.50 px` double lift (`--text-icon-offset-y` and `--nav-icon-lift`) aligns
   `.tree-item-icon` with `.tree-toggle` chevrons (`0.00 px` difference instead of
   `1.50 px`). Confirm keeping `align-self: baseline` across multi-size tree row text
   while centering the baseline group’s `exMid` on the `24 px` row midpoint (verified in
   both Clean and System fonts).

## References

- [Design System](../../../design-system.md)
- [Icon Catalog](../../../design-system-icons.md)
- [Badge, chip, and icon system rigor](../done/plan-2026-12-24-badge-chip-and-icon-system-rigor.md)
- [Browser Shell Architecture](../../architecture/arch-browser-shell.md)
- [Git History Interface Architecture](../../architecture/arch-interface-git-history.md)
- [GitHub Plugin Interface Architecture](../../architecture/arch-plugin-github-interface.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
