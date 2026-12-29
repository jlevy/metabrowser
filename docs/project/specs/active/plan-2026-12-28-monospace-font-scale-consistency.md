# Feature: Monospace Font Face and Scale Consistency

**Date:** 2026-12-28 (last updated 2026-12-28)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** In progress — optical monospace scaling, oversized-block fixes, docs, and
static/Chrome guardrails implemented under `mb-43p3` (tracking epic `mb-2t4w`);
switching `--app-mono` to an embedded `Clean` monospace face is deferred pending
candidate evaluation in the Design Playground.

## Overview

A live headless Chrome audit across every monospace surface in Metabrowser—commits, pull
requests, issues, Markdown documents, rendered diffs, source views, structured data,
tables, logs, tooltips, and app chrome—identified two compounding problems:

1. **Oversized monospace blocks and unscaled inline code on commit pages and across
   chrome surfaces.**
   - On Pull Request Commits (`/pull/<n>/commits` and `/pull/<n>/commits/<sha>`), commit
     bodies render inside `<pre class="github-commit-body-pre">`
     (`src/metabrowser/builtin_plugins/github/pull-commits-view.js` and
     `src/metabrowser/builtin_plugins/github/styles.css`) with no `font-family`, no
     `font-size`, and no `font-size-adjust`. Chrome falls back to raw user-agent
     `monospace` (Menlo) at the inherited `14 px` body size, producing an x-height of
     `7.656 px` beside `6.805 px` `Source Sans 3` prose—an optical x-height ratio of
     **`1.125×`** (+12.5% taller than the prose around it).
   - Five additional surfaces share the exact same **`1.125×`** unadjusted-monospace
     defect in `Clean` mode (`1.039×` in `System` mode): inline `<code>` in chrome
     notices (`src/metabrowser/static/app.js` inventory-cap notice),
     `.event-log-details-open code` (`src/metabrowser/static/styles.css`), dialog/modal
     inline `<code>`, `.event-log-fact-value`, and `.event-log-cell-start`
     (`src/metabrowser/builtin_plugins/event_log/styles.css`).
   - In trusted KPress Markdown documents (`/view/doc.md` and Folder Overview READMEs),
     4-space indented code blocks emit bare `<pre><code>` without `.kpress-code`; the
     enclosing `<pre>` inherits `15 px` user-agent `monospace` (**`1.094×`–`1.136×`**
     optical x-height) with no border, background, or padding and an oversized line box.
     Fallback `.md-body` `<pre>` blocks have the same unstyled `<pre>` wrapper.
   - KPress tooltip code (`.kpress-tooltip code`, `.kpress-tooltip pre`) uses KPress’s
     unadjusted `0.9em` rule, rendering at **`1.012×`** optical x-height in `Clean`
     mode—larger than the tooltip text around it.
   - On `/commit/<sha>`, PRs, issues, and documents, KPress fenced and inert code blocks
     (`.kpress-code`) use a fixed nominal multiplier (`0.82 × 15 px = 12.3 px`) with no
     `font-size-adjust`. Because enclosing prose faces and monospace faces differ widely
     in x-height per em, the same code block swings optically from **`0.852×`**
     (`System` and `Sans`) to **`0.923×`** (`Clean` and `Sans` in Menlo) to **`0.945×`**
     with `Planetaire Mono Text`—optically taller than inline code (`0.920×`).
   - Standalone chrome monospace blocks (`--mono-block-font-size: 12 px` with no
     `font-size-adjust`) similarly swing from **`0.891×`** (`System` Menlo, `0.863×` in
     WebKit SF Mono) to **`0.964×`** (`Clean` Menlo) and would jump to **`0.988×`**
     under unadjusted `Planetaire Mono Text`.

2. **Inconsistent monospace face between `Clean` mode’s vendored typography and the
   platform stack.** Today `--app-mono` forces every monospace surface onto the platform
   stack (`SF Mono` in WebKit, `Menlo` in Chromium on macOS,
   `Consolas`/`Liberation Mono` elsewhere), overriding KPress’s vendored
   `Planetaire Mono Text` even though `Clean` mode uses KPress’s vendored
   `Source Sans 3` and `PT Serif` everywhere else.

This plan defines one unified monospace system across the shell, all built-in plugins,
and embedded KPress views, split cleanly into two decoupled parts (`mb-yw7h` Q5):

- **Phase 1 — Face-independent optical x-height scaling via `font-size-adjust`:** Every
  monospace surface belongs to one of four explicit optical roles—inline code (`0.92×`
  of enclosing `1ex`), prose-embedded code blocks (`0.86×` of enclosing `1ex`),
  standalone chrome monospace blocks (`0.92×` of `--body-font-size` `1ex` at a stable
  `--mono-block-font-size` nominal line box), and short commit IDs (`1.00×` of line sans
  `1ex`). Because `font-size-adjust` normalizes the rendered face’s x-height directly,
  every monospace face (`SF Mono` `0.526`–`0.530`, `Menlo` `0.547`,
  `Planetaire Mono Text` `0.560`, or any candidate chosen later) hits the exact same
  optical scale factor in every font set and reading mode.
  `--app-mono` stays decoupled on platform monospace during Phase 1.
- **Phase 2 (gated on Open Question 5 / `mb-yw7h` Q5) — Embedded `Clean` monospace face
  selection:** Evaluate candidate monospace faces (including `Source Code Pro`,
  `Google Sans Code`, `Commit Mono`, `IBM Plex Mono`, `Geist Mono`, and KPress’s
  vendored `Planetaire Mono Text`) in the Design System Playground (`mb-hnnf`) before
  wiring a `Clean`-mode face split (`--app-mono-clean` vs `--app-mono-system`) while
  guaranteeing zero extra `.woff2` fetches in `System` mode.

## Goals

- Eliminate every oversized monospace block and unscaled inline `<code>` surface across
  commit pages (`/commit/<sha>`, `/pull/<n>/commits`, `/pull/<n>/commits/<sha>`),
  Markdown documents, PRs, issues, tooltips, notices, dialogs, and logs.
- Keep `--app-mono` decoupled during Phase 1 optical scaling so any candidate `Clean`
  monospace face can be evaluated in the Design System Playground (`mb-hnnf`, `mb-yw7h`
  Q5) and later adopted as `--app-mono-clean` (fetching zero `.woff2` bytes in `System`
  mode) without touching a single scaling rule.
- Express inline monospace, prose-embedded monospace blocks, and standalone chrome
  monospace blocks through shared CSS tokens and `font-size-adjust` so optical x-height
  ratios against enclosing non-mono text remain invariant across font sets (`Clean` and
  `System`), reading fonts (`Serif` and `Sans`), themes (`Light` and `Dark`), and
  rendering engines (Chromium and WebKit).
- Preserve existing `--mono-block-font-size` nominal line-box geometry for standalone
  chrome monospace blocks so Diff row virtualization, Source line-number gutters, and
  anchored highlights require no layout-metric rewrite.
- Update every affected section of [Design System](../../../design-system.md) atomically
  with the implementation and lock the invariants with static CSS checks and live
  headless Chrome tests so neither new surfaces nor KPress upgrades can reintroduce
  unscaled monospace.

## Non-Goals

- **Redesigning keycap badges (`.kbd`, `.kbd-badge`).** Chrome keycaps deliberately use
  `--kbd-font-family: var(--font-sans)` at `--kbd-font-size`
  (`src/metabrowser/static/styles.css`), uppercase bold; they belong to the keycap
  chrome role, not the monospace text role.
  Only Markdown prose `<kbd>` and `<samp>` inside `.kpress` belong to inline monospace.
- **Changing the proportional type scale or document measure.** `--body-font-size`,
  `--nav-font-size`, `--ui-small-font-size`, `--document-body-font-size`, and
  `--doc-measure` in `src/metabrowser/static/styles.css` stay unchanged.
- **Adding KPress Markdown rendering to `/pull/<n>/commits` in this change.** Replacing
  the plain commit body in `pull-commits-view.js` with full KPress Markdown rendering is
  tracked separately under commit rendering parity (`mb-vpp6` in
  [Rich rendered comparisons and persistent change cues](plan-2026-12-04-rendered-diff-parity.md));
  this plan immediately fixes `.github-commit-body-pre` typography so it is properly
  tokenized and sized.
- **Modifying upstream KPress stylesheets.** All scaling and framing overrides live
  cleanly in Metabrowser’s host bridge and stylesheets using KPress’s public hooks and
  higher-specificity host rules.

## Background

### Current Monospace Font Face Inventory

Today `src/metabrowser/static/styles.css` defines one global stack:

```css
--app-mono:
  ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
--font-mono: var(--app-mono);
--kpress-host-font-mono: var(--app-mono);
```

Because `--kpress-host-font-mono` overrides KPress’s `--kpress-font-mono`, KPress’s
bundled `Planetaire Mono Text`
(`planetaire-mono-text-latin-{400,700}-{normal,italic}.woff2`, 13–15 KB each, derived
from B612 Mono letterforms with Hack punctuation) is never drawn anywhere in Metabrowser
even though `kpress_adapter.document_stylesheets()` still links its four `@font-face`
CSS files (`~735 B` each) on every KPress render.
Meanwhile, `--app-mono` draws `SF Mono` in WebKit (Safari and the macOS app), `Menlo` in
Chromium on macOS (unless the user manually installed `SF Mono`), `Consolas` on Windows,
and `Liberation Mono` on Linux.

Measured x-height per em (`1ex / 1em`) in HeadlessChrome 159 on macOS (2026-12-28) and
WKWebView on macOS 26.5 (from
[Design Rule Measurements](../../../../explorations/performance-loop/design-rule-measurements.md#short-commit-ids)):

| Face | Role | Measured `ex / em` | Notes |
| --- | --- | --- | --- |
| `Source Sans 3 Variable` (regular) | `Clean` chrome sans and `.chrome-prose` | `0.4861` | Vendored via KPress `style-tokens.css` |
| `PT Serif` (regular) | `Clean` document serif | `0.5000` | Vendored via KPress `style-tokens.css` (`500/1000`) |
| `SF Pro` (`system-ui`, 12–15 px) | `System` chrome sans and `.chrome-prose` | `0.5263` | Platform UI sans on macOS |
| `Georgia` / `ui-serif` (15 px) | `System` document serif | `0.4815` | Platform serif (`7.222 / 15`) |
| `Planetaire Mono Text` | KPress vendored mono (`Clean` target) | `0.5600` | `1120/2000`; 13–15 KB per weight/style `.woff2` |
| `Menlo` | Chromium macOS platform mono | `0.5469` | `1120/2048` |
| `SF Mono` | WebKit macOS platform mono | `0.526`–`0.530` | OS/2 `1077/2048`; measured `0.530` in WKWebView |

Without `font-size-adjust`, switching monospace faces across `SF Mono` (`0.526`),
`Menlo` (`0.547`), and `Planetaire Mono Text` (`0.560`) changes perceived glyph height
by up to `+6.5%`, and pairing them with `Source Sans 3` (`0.486`) versus `SF Pro`
(`0.526`) compounds that drift to `~14%`.

### Complete Chrome-Measured Monospace Audit

Measured on 2026-12-28 against a live `metab serve` instance in
`HeadlessChrome/159.0.0.0` on macOS (`deviceScaleFactor: 1`, `1440×960`) across all four
font-set and reading-font combinations plus dark theme (`clean-serif-dark` produced zero
metric differences from `clean-serif-light`). Every `ex` figure is the rendered height
of `100ex / 100` on the element itself (after `font-size-adjust`). Bolded optical ratios
mark outliers (`>= 1.00×` excluding intentional `1.00×` `.git-commit-sha`, or wide
cross-mode drift).

#### Audit Table: Enclosing Text vs. Monospace Text (Current Production Code)

| Surface | Selector / Source | `monoPx` / `adj` | Clean Serif (`encPx` / `encEx` → `monoEx`, `optEx`) | Clean Sans (`encEx` → `monoEx`, `optEx`) | System Serif (`encEx` → `monoEx`, `optEx`) | System Sans (`encEx` → `monoEx`, `optEx`) | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **PR Commits body** (`/pull/<n>/commits`, `/pull/<n>/commits/<sha>`) | `pre.github-commit-body-pre` (`github/styles.css`) | `14 px` / `none` (UA `monospace`) | `14` / `6.805` → `7.656`, **`1.125×`** | `6.805` → `7.656`, **`1.125×`** | `7.369` → `7.656`, **`1.039×`** | `7.369` → `7.656`, **`1.039×`** | **Oversized bug** (missing font-family, size, adjust) |
| **Commit body KPress fenced and indented block** (`/commit/<sha>`) | `.git-commit-body .kpress-prose pre.kpress-code > code` | `12.3 px` / `none` | `15` / `7.291` → `6.727`, `0.923×` (`0.945×` Planetaire) | `7.291` → `6.727`, `0.923×` | `7.895` → `6.727`, `0.852×` | `7.895` → `6.727`, `0.852×` | **Unadjusted drift** (`0.852×`–`0.945×`; taller than inline in Clean) |
| **Commit body KPress inline `<code>`** (`p`, `h1`, `h2`, `li`, `a`, `th`, `td`, `blockquote`) | `.git-commit-body .kpress-prose code:not(pre *)` | `calc(1ex * 0.92 / 0.5)` / `0.5` | `15` / `7.291` → `6.705`, `0.920×` (`h1` `25.5`→`0.920×`, `td` `14.25`→`0.919×`) | `7.291` → `6.705`, `0.920×` | `7.895` → `7.263`, `0.920×` | `7.895` → `7.263`, `0.920×` | Good (`0.919×`–`0.920×` invariant) |
| **Commit body plain fallback and trailers** (`/commit/<sha>`) | `.git-commit-body-plain`, `.git-commit-trailers` | `15 px` / `none` (sans, not mono) | `15` / `7.291` → `7.291`, `1.000×` (sans) | `7.291` → `7.291` (sans) | `7.895` → `7.895` (sans) | `7.895` → `7.895` (sans) | Prose sans (not mono) |
| **PR / Issue KPress fenced block** (`/pull/<n>`, `/issue/<n>`) | `.github-pull-text.chrome-prose .kpress-prose pre.kpress-code > code` | `12.3 px` / `none` | `15` / `7.291` → `6.727`, `0.923×` (`0.945×` Planetaire) | `7.291` → `6.727`, `0.923×` | `7.895` → `6.727`, `0.852×` | `7.895` → `6.727`, `0.852×` | **Unadjusted drift** |
| **PR / Issue KPress inline `<code>`** (`p`, `h1`, `h2`, `th`, `td`) | `.github-pull-text .kpress-prose code:not(pre *)` | `calc(1ex * 0.92 / 0.5)` / `0.5` | `15` / `7.291` → `6.705`, `0.920×` | `7.291` → `6.705`, `0.920×` | `7.895` → `7.263`, `0.920×` | `7.895` → `7.263`, `0.920×` | Good (`0.919×`–`0.920×`) |
| **Markdown Doc / README fenced block** (`/view/doc.md`, `/view/`) | `.kpress-prose pre.kpress-code > code` | `12.3 px` / `none` | `15` / `7.500` → `6.727`, `0.897×` | `7.291` → `6.727`, `0.923×` | `7.222` → `6.727`, `0.931×` | `7.895` → `6.727`, `0.852×` | **Unadjusted drift** (`0.852×`–`0.931×`) |
| **Markdown Doc / README 4-space indented `<pre>`** (trusted KPress) | `.kpress-prose pre:not(.kpress-code)` (box) and `> code` | `<pre>` `15 px` / `none`; `<code>` `12.3 px` / `none` | `<pre>` `15` / `7.500` → `8.203`, **`1.094×`** (`<code>` `0.897×`) | `<pre>` **`1.125×`** (`<code>` `0.923×`) | `<pre>` **`1.136×`** (`<code>` `0.931×`) | `<pre>` **`1.039×`** (`<code>` `0.852×`) | **Oversized unframed `<pre>`** (missing `.kpress-code`) |
| **Markdown Doc / README inline `<code>`** (`p`, `h1`–`h4`, `li`, `a`, `th`, `td`, `blockquote`, footnotes) | `.kpress-prose code:not(pre *)` | `calc(1ex * 0.92 / 0.5)` / `0.5` | `15` / `7.500` → `6.896`, `0.919×` (all tiers `0.915×`–`0.920×`) | `7.291` → `6.705`, `0.920×` | `7.222` → `6.639`, `0.919×` | `7.895` → `7.263`, `0.920×` | Good (`0.915×`–`0.920×`) |
| **KPress `<kbd>` and `<samp>` in prose** | `.kpress kbd`, `.kpress samp` (`document.css`) | `12.3 px` / `none` | `15` / `7.500` → `6.727`, `0.897×` | `7.291` → `6.727`, `0.923×` | `7.222` → `6.727`, `0.931×` | `7.895` → `6.727`, `0.852×` | **Unadjusted** (does not track heading/parent `1ex`) |
| **KPress tooltip `<code>` and `<pre>`** | `.kpress-tooltip code`, `.kpress-tooltip pre` (`components.css`) | `12.825 px` (`0.9em`) / `none` | `14.25` / `6.930` → `7.011`, **`1.012×`** (`1.036×` Planetaire) | `6.930` → `7.011`, **`1.012×`** | `7.506` → `7.011`, `0.934×` | `7.506` → `7.011`, `0.934×` | **Oversized in Clean** (`> 1.00×` of tooltip prose) |
| **Fallback non-KPress `.md-body` inline `<code>`** | `.md-body:not(.metabrowser-kpress-host) code:not(pre *)` | `calc(1ex * 0.92 / 0.5)` / `0.5` | `14` / `7.000` → `6.437`, `0.920×` | `6.805` → `6.256`, `0.919×` | `6.740` → `6.196`, `0.919×` | `7.369` → `6.776`, `0.919×` | Good (`0.919×`–`0.920×`) |
| **Fallback non-KPress `.md-body` `<pre>` / `<pre><code>`** | `.md-body:not(.metabrowser-kpress-host) pre` / `pre code` | `<pre>` `14 px` / `none`; `<code>` `12 px` / `none` | `<pre>` **`1.094×`**, `<code>` `0.938×` | `<pre>` **`1.125×`**, `<code>` `0.964×` | `<pre>` **`1.136×`**, `<code>` `0.974×` | `<pre>` **`1.039×`**, `<code>` `0.891×` | **Oversized `<pre>` wrapper and unadjusted `<code>`** |
| **Chrome inline `<code>` in notices, Event Details, modals** | `.notice code` (`app.js`), `.event-log-details-open code` (`styles.css`), `.modal-body code` | `14 px` / `none` (UA `monospace` except details) | `14` / `6.805` → `7.656`, **`1.125×`** | `6.805` → `7.656`, **`1.125×`** | `7.369` → `7.656`, **`1.039×`** | `7.369` → `7.656`, **`1.039×`** | **Oversized bug** (outside prose inline-code selector) |
| **Event Log fact values and By-kind table names** | `.event-log-fact-value`, `.event-log-cell-start` (`event_log/styles.css`) | `14 px` / `none` | `14` / `6.805` → `7.656`, **`1.125×`** | `6.805` → `7.656`, **`1.125×`** | `7.369` → `7.656`, **`1.039×`** | `7.369` → `7.656`, **`1.039×`** | **Oversized bug** (forgot `--mono-block-font-size`) |
| **Source view (highlighted, plain, line numbers) and Binary bytes** | `.code-block code`, `.source-line-numbers`, `.binary-bytes .code-block code` | `12 px` / `none` | `14` / `6.805` → `6.563`, `0.964×` (`0.988×` Planetaire) | `6.805` → `6.563`, `0.964×` | `7.369` → `6.563`, `0.891×` | `7.369` → `6.563`, `0.891×` | **Unadjusted** (`0.988×` under Planetaire!) |
| **Diff view code lines and PR review hunks** | `.diff-line`, `.diff-split-side`, `.github-pull-hunk` (`.github-pull-guide-excerpt` renders `.diff-line` rows via `diff/styles.css`) | `12 px` / `none` | `14` / `6.805` → `6.563`, `0.964×` (vs bold bar `6.946`: `0.945×`) | `6.805` → `6.563`, `0.964×` | `7.369` → `6.563`, `0.891×` | `7.369` → `6.563`, `0.891×` | **Unadjusted** |
| **Diff hunk headers and gap fold detail** | `.diff-hunk-header`, `.diff-fold-detail` (`diff/styles.css`) | `12 px` / `none` (sans, not mono) | `14` / `6.946` → `5.833`, `0.840×` (sans) | `0.840×` (sans) | `0.857×` (sans) | `0.857×` (sans) | Chrome sans at `12 px` (intentionally not mono) |
| **Structured Tree and Data Table literals** | `.structured-tree`, `.table-cell.data-literal` (`structured-tree.css`, `styles.css`) | `12 px` / `none` | `14` / `6.805` → `6.563`, `0.964×` | `6.805` → `6.563`, `0.964×` | `7.369` → `6.563`, `0.891×` | `7.369` → `6.563`, `0.891×` | **Unadjusted** |
| **Event Log rows/blocks and Agent Log / Session rows** | `.event-log-name`, `.event-log-attrs`, `.log-event-header`, `.log-event-raw code`, `.agents-event` | `12 px` / `none` | `14` / `6.805` → `6.563`, `0.964×` | `6.805` → `6.563`, `0.964×` | `7.369` → `6.563`, `0.891×` | `7.369` → `6.563`, `0.891×` | **Unadjusted** |
| **Short commit IDs** (commit header, PR timeline, PR Commits, ref selector, Pulse/Activity/Contributors) | `.git-commit-sha` (`styles.css`) | inherit (`12`/`14 px`) / `var(--font-sans-ex-height)` | `14` / `6.805` → `6.803`, `1.000×`; `12` / `5.833` → `5.830`, `0.999×` | `1.000×` | `7.369` → `7.361`, `0.999×` | `0.999×` | Good (intentional `1.000×` parity; works with Planetaire) |
| **Chrome keycaps** (Help dialog, nav shortcut strip, Shift reveal) | `.kbd`, `.kbd-badge` (`styles.css`) | `12 px` / `none` (`--font-sans` uppercase bold) | Help: `13` / `6.450` → `5.953`, `0.923×`; Nav: `12` / `5.833` → `5.953` | Same | Help: `0.923×` | Same | Separate sans keycap role (not mono) |

Commit subjects and pull request titles (`subjectHtml` / `titleHtml` in
`src/metabrowser/static/formatters.js` and `git-panel.js`) escape plain text and do not
emit `<code>` elements, so backticks in titles stay sans prose.

### Root Cause Summary

Every monospace sizing defect traces to three structural gaps in the current stylesheet:

1. **No universal rule for inline `<code>` or bare `<pre>`.** The optical inline-code
   rule in `src/metabrowser/static/styles.css` only matches
   `:is(.kpress-prose, .md-body:not(.metabrowser-kpress-host)) code:not(pre *)`, leaving
   chrome inline `<code>` (notices, Event Log Details, modals) and bare `<pre>` elements
   (`.github-commit-body-pre`, trusted KPress 4-space indented `<pre>`, fallback
   `.md-body pre`) unstyled or unscaled at `1.039×`–`1.136×` optical x-height.
2. **Code blocks use nominal multipliers without `font-size-adjust`.** Both KPress
   (`--kpress-font-size-mono: calc(base * 0.82)`) and Metabrowser chrome blocks
   (`--mono-block-font-size: 12px`) omit `font-size-adjust`. That causes a `~9–14%`
   optical swing across `Source Sans 3`, `PT Serif`, `SF Pro`, `Georgia`, `SF Mono`,
   `Menlo`, and `Planetaire Mono Text`. Switching `Clean` to `Planetaire Mono Text`
   (`0.560 ex/em`) without `font-size-adjust` makes standalone `12 px` blocks read at
   `0.988×` of `14 px` chrome sans and `12.3 px` commit/PR blocks read at `0.945×` of
   `15 px` prose (larger than inline code).
3. **Static typography checks miss bare `<pre>` and unscaled `--font-mono` sites.**
   `tests/test_chrome_typography.py` only inspects explicit
   `font-family: var(--font-mono)` declarations, so
   `<pre class="github-commit-body-pre">` slipped through with browser UA `monospace`,
   and `tests/test_design_vocabulary.py` does not check that every `--font-mono` rule
   specifies an approved optical scale or `font-size-adjust`.

## Design

### System-Wide Monospace Font Face (Phase 2 — Gated on Open Question 5 / `mb-yw7h` Q5)

Phase 1 keeps `--app-mono` decoupled on the existing platform monospace stack while
making every monospace surface face-independent through `font-size-adjust`. Once Open
Question 5 (`mb-yw7h` Q5) selects an embedded `Clean` monospace face after comparison in
the Design System Playground (`mb-hnnf`), Phase 2 splits `--app-mono` into explicit
font-set tokens mirroring `--app-sans-clean` and `--app-sans-system` in
`src/metabrowser/static/styles.css` (shown below using `Planetaire Mono Text` as the
KPress-bundled illustration):

```css
:root {
  --app-mono-system:
    ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  --app-mono-clean: "Planetaire Mono Text", var(--app-mono-system);
  --font-mono: var(--app-mono-clean);
  --kpress-host-font-mono: var(--app-mono-clean);
}

html[data-app-font="system"] {
  --font-mono: var(--app-mono-system);
  --kpress-host-font-mono: var(--app-mono-system);
}
```

#### Loading a `Clean` Monospace Face Without Wasting Bytes in `System` Mode (Phase 2)

- **Shell `<head>` links the four KPress Planetaire stylesheets once.** In
  `src/metabrowser/server.py` (alongside `css/style-tokens.css`) and
  `src/metabrowser/kpress_adapter.py` (`_BROWSER_SHELL_ASSET_PATHS` and prepared-asset
  cache), link KPress’s stamped URLs for:
  - `css/mono-planetaire-400-normal.css` (736 B; `.woff2` 13 KB)
  - `css/mono-planetaire-700-normal.css` (733 B; `.woff2` 14 KB)
  - `css/mono-planetaire-400-italic.css` (735 B; `.woff2` 14 KB)
  - `css/mono-planetaire-700-italic.css` (740 B; `.woff2` 15 KB)
  - Because `plugin-sdk-views.js:_pageLinksStylesheet()` skips any stylesheet URL the
    shell `<head>` already links, KPress documents, commit bodies, PR comments, and
    rendered Markdown diffs reuse the exact same `@font-face` registrations and never
    re-link or re-fetch them.
  - Because Source views, Diff views, Structured Trees, Tables, Event Logs, Agent Logs,
    and `.git-commit-sha` all read `--font-mono`, they immediately draw
    `Planetaire Mono Text` in `Clean` mode even when no KPress document has been opened.
- **Zero `.woff2` fetches in `System` mode, instant in-page switching.** Browsers only
  download a `@font-face` `.woff2` when a rendered glyph actually resolves to that
  family and weight/style.
  In `System` mode (`html[data-app-font="system"]`), `--font-mono` and
  `--kpress-host-font-mono` resolve to `--app-mono-system`, so zero
  `Planetaire Mono Text` `.woff2` requests are made.
  Keeping the four tiny `@font-face` CSS declarations registered mirrors `Source Sans 3`
  and `PT Serif` in `style-tokens.css` and allows switching `System → Clean` from the
  settings menu to repaint immediately without a page reload.
- **Preload policy.** Match `PT Serif`: do **not** emit an eager
  `<link rel="preload" as="font">` for `planetaire-mono-text-latin-400-normal.woff2` in
  `index()`, so folder overviews and prose pages with no monospace avoid an
  unconditional preload request and
  `test_shell_preloads_the_ui_font_only_when_the_font_set_uses_it` in
  `tests/test_browser_recent_ui.py` stays focused on the eager sidebar/chrome UI sans
  face. (See [Open Questions](#open-questions) for the alternative of preloading
  `400-normal.woff2` in `Clean` mode.)

### Unified Optical Monospace Scaling Architecture

Every monospace run in the app uses `font-size-adjust` so its **optical x-height**
(`monoEx / enclosingEx`) is fixed by role—completely independent of whether the
monospace face is `Planetaire Mono Text` (`0.560`), `Menlo` (`0.547`), `SF Mono`
(`0.526`–`0.530`), or `Consolas` (`0.494`).

#### Shared Optical Scale Tokens (`src/metabrowser/static/styles.css`)

```css
:root {
  /* Normalization aspect ratio shared by relative inline and prose-block rules.
     Cancels out of rendered x-height: used_ex = (1ex * scale / ratio) * ratio = 1ex * scale. */
  --mono-x-height-ratio: 0.5;

  /* 1. Inline monospace: 0.92x enclosing text's x-height (every heading, paragraph,
        list item, link, table cell, footnote, tooltip, notice, and dialog). */
  --inline-code-scale: 0.92;
  --inline-code-font-size: calc(1em * var(--inline-code-scale));

  /* 2. Prose-embedded monospace blocks (<pre> in Markdown, commits, PRs, issues,
        tooltips, fallback .md-body): 0.86x enclosing prose's x-height, one quiet
        step below inline code, and optically equal to standalone chrome blocks
        when commit prose (15 px) sits above a diff (14 px chrome). */
  --code-block-scale: 0.86;
  --code-block-font-size: calc(1em * var(--code-block-scale));

  /* 3. Standalone chrome monospace blocks (Source, Diff, Binary, Structured Tree,
        Data Table literals, Event Log, Agent Log, PR review hunks): keep nominal
        12 px (--ui-small-font-size) for row virtualization and 18 px line rhythm,
        and optically adjust x-height to 0.92x of 14 px --body-font-size sans. */
  --mono-block-font-size: var(--ui-small-font-size);
  --mono-block-scale: 0.92;
  /* Precomputed fallback literals per font set if an engine lacks calc() inside
     font-size-adjust (verified in HeadlessChrome 159; verify in WKWebView too):
     Clean: 0.486 * 0.92 * 14 / 12 = 0.52164; System: 0.526 * 0.92 * 14 / 12 = 0.56457.
     Pin the 14 / 12 ratio in tests/test_design_vocabulary.py against --body-font-size
     and --mono-block-font-size so a base-size change cannot silently drift it. */
  --mono-block-font-size-adjust: calc(
    var(--font-sans-ex-height) * var(--mono-block-scale) * (14 / 12)
  );
}

@supports (font-size-adjust: 0.5) {
  :root {
    --inline-code-font-size: calc(
      1ex * var(--inline-code-scale) / var(--mono-x-height-ratio)
    );
    --code-block-font-size: calc(
      1ex * var(--code-block-scale) / var(--mono-x-height-ratio)
    );
  }
}
```

#### Why Prose Blocks Use Enclosing `1ex` (`0.86×`) Instead of Pinning to Chrome `--mono-block-font-size`

Two options were evaluated with Chrome 159 measurements:

| Option | Clean Serif (15 px PT Serif, `ex = 7.500 px`) | Clean Sans / Commits (15 px Source Sans 3, `ex = 7.291 px`) | System Serif (15 px Georgia, `ex = 7.222 px`) | System Sans / Commits (15 px SF Pro, `ex = 7.895 px`) | Diff / Source below Commit (14 px chrome) |
| --- | --- | --- | --- | --- | --- |
| **Option A (Recommended): `--code-block-scale: 0.86` of enclosing `1ex`** | `6.45 px` (**`0.860×`**) | `6.27 px` (**`0.860×`**) | `6.21 px` (**`0.860×`**) | `6.79 px` (**`0.860×`**) | Clean `6.26 px` (`0.920×` of 14 px); System `6.77 px` (`0.920×` of 14 px) |
| **Option B: Pin prose `<pre>` to chrome `--mono-block-font-size` and `--mono-block-font-size-adjust`** | `6.26 px` (`0.835×`) | `6.26 px` (`0.859×`) | `6.77 px` (**`0.937×`—larger than `0.920×` inline code!**) | `6.77 px` (`0.858×`) | Same (`6.26 px` / `6.77 px`) |

Option A is strictly better on two counts:

1. **No inversion in `System` with `Serif`.** Under Option B, pinning prose code blocks
   to the chrome sans x-height makes code blocks in `Georgia` documents (`ex = 6.77 px`,
   `0.937×`) optically **taller** than inline code (`6.64 px`, `0.920×`) in the same
   paragraph. Option A keeps block code strictly and uniformly `0.860×` below inline code
   (`0.920×`) in every font set, reading font, table cell, blockquote, and footnote.
2. **Seamless commit-to-diff visual continuity.** Because `0.86 × 15 = 12.90` and
   `0.92 × 14 = 12.88`, a code block inside a `15 px` commit body (`6.266 px` Clean,
   `6.787 px` System) and the `14 px`-chrome diff lines directly beneath it (`6.255 px`
   Clean, `6.770 px` System) match within **`0.017 px`**—visually
   indistinguishable—while each maintains its exact optical ratio to its own enclosing
   text.

#### Chrome-Verified Post-Fix Metrics (HeadlessChrome 159)

Every proposed formula below was injected and measured directly in
`HeadlessChrome/159.0.0.0` on 2026-12-28 for both `Planetaire Mono Text` (`Clean`) and
`Menlo` (`System`):

| Role | Font Set and Reading Font | Mono Face Drawn | Nominal `font-size` | Computed `font-size-adjust` | Enclosing `ex` (px) | Mono `ex` (px) | Optical `monoEx / encEx` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Inline `<code>` (15 px prose) | `Clean`, `Sans` / `.chrome-prose` | `Planetaire Mono Text` | `13.416 px` | `0.5` | `7.291` | `6.703` | **`0.919×`** |
| Inline `<code>` (15 px prose) | `Clean`, `Serif` | `Planetaire Mono Text` | `13.800 px` | `0.5` | `7.500` | `6.896` | **`0.919×`** |
| Inline `<code>` (15 px prose) | `System`, `Sans` / `.chrome-prose` | `Menlo` | `14.528 px` | `0.5` | `7.895` | `7.263` | **`0.920×`** |
| Inline `<code>` (15 px prose) | `System`, `Serif` | `Menlo` | `13.288 px` | `0.5` | `7.222` | `6.639` | **`0.919×`** |
| Prose `<pre>` block (15 px prose) | `Clean`, `Sans` / `.chrome-prose` | `Planetaire Mono Text` | `12.541 px` | `0.5` | `7.291` | `6.266` | **`0.859×`** |
| Prose `<pre>` block (15 px prose) | `Clean`, `Serif` | `Planetaire Mono Text` | `12.900 px` | `0.5` | `7.500` | `6.445` | **`0.859×`** |
| Prose `<pre>` block (15 px prose) | `System`, `Sans` / `.chrome-prose` | `Menlo` | `13.580 px` | `0.5` | `7.895` | `6.787` | **`0.860×`** |
| Prose `<pre>` block (15 px prose) | `System`, `Serif` | `Menlo` | `12.421 px` | `0.5` | `7.222` | `6.207` | **`0.860×`** |
| Standalone chrome block (14 px chrome) | `Clean` | `Planetaire Mono Text` | `12.000 px` | `0.52164` | `6.805` | `6.255` | **`0.919×`** |
| Standalone chrome block (14 px chrome) | `System` | `Menlo` | `12.000 px` | `0.56457` | `7.369` | `6.770` | **`0.919×`** |
| Short commit ID `.git-commit-sha` (14 px) | `Clean` | `Planetaire Mono Text` | `14.000 px` | `0.486` | `6.805` | `6.804` | **`1.000×`** |
| Short commit ID `.git-commit-sha` (14 px) | `System` | `Menlo` | `14.000 px` | `0.526` | `7.369` | `7.361` | **`0.999×`** |

#### Exact CSS Rules by Role (Preventing Compounding and Cascade Drift)

1. **Universal Inline Monospace (`src/metabrowser/static/styles.css`):**
   - Replace the prose-only selector with one universal rule that covers KPress prose,
     KPress tooltips, fallback `.md-body`, notices, Event Log Details, dialogs, and any
     future chrome `<code>`:
     ```css
     code:not(pre *):not(.git-commit-sha),
     .kpress :is(kbd, samp):not(pre *),
     .kpress-tooltip :is(code, kbd, samp):not(pre *) {
       font-family: var(--font-mono);
       font-size: var(--inline-code-font-size);
       font-size-adjust: var(--mono-x-height-ratio, none);
     }
     ```
   - Specificity check: `code:not(pre *):not(.git-commit-sha)` is `(0,1,2)` (`*`
     contributes `0`), strictly outranking KPress’s `.kpress code` `(0,1,1)`,
     `.kpress-table code` `(0,1,1)`, and `.kpress-tooltip code` `(0,1,1)` even when
     `document.css` and `components.css` load dynamically after `styles.css`.
   - Keep prose inline-code box padding (`padding-block: 0.15em 0.05em`) scoped to
     `:is(.kpress-prose, .md-body:not(.metabrowser-kpress-host)) code:not(pre *)`.
   - Remove the redundant `font-family: var(--font-mono)` declaration on
     `.event-log-details-open code` (leaving only `color: var(--text)`), since the
     universal rule now owns its face, size, and `font-size-adjust`.
   - `.git-commit-sha` is excluded via `:not(.git-commit-sha)` so
     `<code class="git-commit-sha">` in Pulse, Activity, and Contributors keeps its
     `1.000×` x-height parity rule.

2. **Prose-Embedded Monospace Blocks (`src/metabrowser/static/styles.css`):**
   - Apply `--code-block-font-size` on `<pre>` (whose parent is the enclosing prose, so
     `1ex` reads the enclosing prose’s x-height), and explicitly reset `pre code` to
     `inherit` so `1ex` **never compounds** and KPress’s `.kpress code` `(0,1,1)` cannot
     override `pre > code`:
     ```css
     :is(.kpress-prose, .md-body:not(.metabrowser-kpress-host)) pre:not(.code-block),
     :root .kpress-tooltip pre {
       font-family: var(--font-mono);
       font-size: var(--code-block-font-size);
       font-size-adjust: var(--mono-x-height-ratio, none);
     }
     :is(.kpress-prose, .md-body:not(.metabrowser-kpress-host)) pre:not(.code-block) code,
     :root .kpress-tooltip pre code {
       font-family: inherit;
       font-size: inherit;
       font-size-adjust: inherit;
     }
     ```
   - Specificity check: `:is(.kpress-prose, .md-body:not(.metabrowser-kpress-host))`
     takes its highest-specificity argument `(0,2,0)`, so the prose block selectors are
     `(0,3,1)` on `pre` and `(0,3,2)` on `pre code`, and `:root .kpress-tooltip pre` /
     `:root .kpress-tooltip pre code` are `(0,2,1)` / `(0,2,2)`—every selector strictly
     beats KPress’s dynamically loaded `.kpress-code` `(0,1,0)`, `.kpress code`
     `(0,1,1)`, `.kpress-table pre`/`code` `(0,1,1)`, and `.kpress-tooltip pre`/`code`
     `(0,1,1)` regardless of load order.
   - Excluding `:not(.code-block)` prevents collisions with `.kpress-frontmatter`
     embedded `<pre class="code-block source-excerpt">`, which belongs to standalone
     chrome blocks.
   - **Trusted KPress 4-space indented `<pre>` framing:** Add a companion rule for
     `.kpress-prose pre:not(.kpress-code):not(.code-block)` giving it KPress’s
     `.kpress-code` surface tokens (`background: var(--kpress-doc-surface-bg)`,
     `border: 1px solid var(--kpress-code-border)`,
     `border-radius: var(--kpress-code-radius)`, `line-height: 1.5`, `overflow-x: auto`,
     `padding: 0.45rem 0.5rem`), so 4-space indented blocks in trusted Markdown
     documents and READMEs match fenced code blocks and inert-rendered commit bodies.
   - In `.md-body:not(.metabrowser-kpress-host) pre code`, drop the separate
     `font-size: var(--mono-block-font-size)` override so fallback Markdown `<pre>` and
     `pre code` share the exact same prose-block scale.

3. **Standalone Chrome Monospace Blocks (Core and Built-In Plugins):**
   - Add `font-size-adjust: var(--mono-block-font-size-adjust)` alongside every
     `font-family: var(--font-mono); font-size: var(--mono-block-font-size)` block rule:
     - `src/metabrowser/static/styles.css`: `.code-block code`, `.source-line-numbers`,
       `.data-literal` (and set `font-size: var(--mono-block-font-size)` on
       `.code-block` itself only if needed; check the `code.no-highlight` `1lh`
       preservation rule in `styles.css`—leaving `<pre.code-block>`’s inherited body
       size unchanged preserves the documented unhighlighted line height).
     - `src/metabrowser/static/structured-tree.css`: `.structured-tree` (children
       inherit both `font-size` and `font-size-adjust`).
     - `src/metabrowser/builtin_plugins/diff/styles.css`:
       `.metabrowser-diff-host .diff-line` and
       `.metabrowser-diff-host .diff-split-side`. Leave `.diff-hunk-header` and
       `.diff-fold-detail` unadjusted because they render in `--font-sans`.
       (`.github-pull-guide-excerpt` in `guided-review.js` renders inside
       `.diff-file-body` with `.diff-line` rows, so it inherits the `.diff-line` rule
       automatically without a separate GitHub plugin selector.)
     - `src/metabrowser/builtin_plugins/github/styles.css`: `.github-pull-hunk`.
     - `src/metabrowser/builtin_plugins/event_log/styles.css`: `.event-log-name`,
       `.event-log-attrs`, **plus fix the two `1.125×` outliers**—give
       `.event-log-cell-start`
       `font-size: var(--mono-block-font-size); font-size-adjust: var(--mono-block-font-size-adjust)`
       (matching `.event-log-name` and `.data-literal`), and give
       `.event-log-fact-value`
       `font-size: var(--inline-code-font-size); font-size-adjust: var(--mono-x-height-ratio)`
       (or `--mono-block-font-size` with `--mono-block-font-size-adjust`, which produces
       the exact same `0.920×` optical x-height against `14 px` `<dt>` labels!).
     - `src/metabrowser/builtin_plugins/agents/agent-log.css`: `.log-event-header`,
       `.log-event-raw code`.
     - `src/metabrowser/builtin_plugins/agents/agents-views.css`: `.agents-event`.
   - **WebKit compatibility guard for `calc()` in `font-size-adjust`:** Verify
     `font-size-adjust: calc(...)` in the macOS app’s `WKWebView` (via
     `apps/macos/webkit-gate`). If WebKit rejects `calc()` in `font-size-adjust`, define
     two per-font-set numeric tokens (`--app-sans-clean-mono-block-adjust: 0.522` and
     `--app-sans-system-mono-block-adjust: 0.565`, repointed in
     `html[data-app-font="system"]` alongside `--font-sans-ex-height`) and pin them in
     `tests/test_short_commit.py` / `tests/test_design_vocabulary.py`.

4. **Commit Page `.github-commit-body-pre` Fix
   (`src/metabrowser/builtin_plugins/github/styles.css`):**
   - Today `<pre class="github-commit-body-pre">` on `/pull/<n>/commits` and
     `/pull/<n>/commits/<sha>` is an unstyled browser-UA `<pre>` at `14 px` Menlo
     (**`1.125×`** optical x-height).
   - Recommended fix: align it with `/commit/<sha>`’s `.git-commit-body-plain` and
     [Design System](../../../design-system.md#faces-chrome-is-sans-content-is-mono)
     (which classifies commit-message prose as sans, not monospace) by styling
     `.github-commit-body-pre` in
     `font-family: var(--prose-sans-font); font-size: var(--body-font-size); line-height: 1.5`
     (or, if the user prefers preformatted monospace on the PR Commits tab to mirror
     github.com’s raw commit box, set
     `font-family: var(--font-mono); font-size: var(--mono-block-font-size); font-size-adjust: var(--mono-block-font-size-adjust); line-height: 1.5`,
     reducing optical x-height from `1.125×` to `0.920×`). See
     [Open Questions](#open-questions).

### Atomic Documentation Updates (`docs/design-system.md`)

Every section below in [Design System](../../../design-system.md) must be updated in the
same commit as the CSS and shell changes so the written design system never drifts from
code:

1. **`### Faces: Chrome Is Sans, Content Is Mono`**
   (`docs/design-system.md#faces-chrome-is-sans-content-is-mono`):
   - Replace the single-stack `--app-mono` description with the two-set monospace model:
     `--app-mono-clean` (`Planetaire Mono Text`, vendored by KPress and linked in the
     shell `<head>`, with platform fallback) in `Clean` mode, and `--app-mono-system`
     (`SF Mono` in WebKit, `Menlo` in Chromium on macOS, `Consolas`/`Liberation Mono`
     elsewhere) in `System` mode.
   - Document that `--font-mono` and `--kpress-host-font-mono` both read the active
     set’s stack, that `System` mode fetches zero `Planetaire Mono Text` `.woff2` bytes
     while keeping `@font-face` declarations registered for instant in-page font-set
     switches, and that `font-size-adjust` keeps rendered optical x-height identical
     across `Planetaire Mono Text` and platform monospace faces.
2. **`### Type Scale`** (`docs/design-system.md#type-scale` — name tokens and tests
   without restating unpinned numeric values, per `AGENTS.md` “Values live in code”):
   - Update the type-scale role table:
     - **Inline code (`--inline-code-font-size`):** expand “Where” to include all inline
       code across rendered Markdown prose (headings, links, paragraphs, lists, tables,
       footnotes), KPress tooltips, fallback `.md-body`, KPress `<kbd>`/`<samp>`, and
       app chrome prose (notices, Event Log Details, dialogs), scaled by
       `--inline-code-scale` against enclosing `1ex`.
     - **Prose code blocks (`--code-block-font-size`):** add a table row for `<pre>` /
       `<pre><code>` blocks inside Markdown documents, READMEs, commit bodies, pull
       requests, issues, rendered diffs, tooltips, and fallback `.md-body`, scaled by
       `--code-block-scale` against enclosing `1ex`.
     - **Monospace blocks (`--mono-block-font-size`):** clarify that standalone chrome
       monospace blocks (Source, Diff code lines, review hunks, Structured Tree, Data
       Table `.data-literal`, Event Log, Agent Log, Binary bytes) keep
       `--mono-block-font-size` nominal sizing and apply `--mono-block-font-size-adjust`
       (derived from `--mono-block-scale` and `--font-sans-ex-height`), while sans diff
       chrome (`.diff-hunk-header`, `.diff-fold-detail`) takes `--mono-block-font-size`
       without monospace adjustment.
     - **Keycaps and their hint strips (`--kbd-font-size`):** keep explicitly distinct
       as a sans chrome role, separate from Markdown inline `<kbd>`.
   - Update the prose paragraphs below the table:
     - Replace the claim that KPress alone owns code-block sizes via
       `--kpress-host-font-size-base` with the exact host-bridge contract: KPress owns
       the proportional prose/secondary ramp from `--kpress-host-font-size-base`, while
       Metabrowser owns optical monospace scaling (`--inline-code-scale` and
       `--code-block-scale` via `font-size-adjust`) so prose inline code, prose code
       blocks, and chrome code blocks agree optically across every font set and reading
       font.
     - Document the commit-body and PR-commits code-block rules and name the updated
       Chrome and static invariant tests (`tests/test_prose_faces_chrome.py`,
       `tests/test_type_scale_chrome.py`, `tests/test_design_vocabulary.py`,
       `tests/test_chrome_typography.py`).
3. **`### Text Roles`** (`docs/design-system.md#text-roles`):
   - Note that inline code anywhere in chrome or prose uses the universal inline-code
     treatment and that commit-message prose stays sans while code inside a commit body
     uses the monospace role.
4. **`### KPress Base-Size Boundary`**
   (`docs/design-system.md#kpress-base-size-boundary`):
   - Note that KPress’s proportional sizes still derive solely from
     `--kpress-host-font-size-base`, while monospace inline and block elements derive
     optically from their enclosing element’s `1ex` via `font-size-adjust`, remaining
     unaffected by browser root-size preferences.
5. **`### Data Tables`** (`docs/design-system.md#data-tables`):
   - Update the `.data-literal` row to note that it inherits the shared
     `--mono-block-font-size` and `--mono-block-font-size-adjust` optical scale.
6. **Measurement record (`explorations/performance-loop/design-rule-measurements.md`):**
   - Append a dated `## Monospace Scale` section recording the before/after
     HeadlessChrome 159 (and macOS WKWebView) x-height measurements across
     `Clean`/`System` and `Serif`/`Sans`.

### Components

| Component | File(s) | Responsibility |
| --- | --- | --- |
| Shell `<head>` and KPress asset preparation *(Phase 2, gated on Q5)* | `src/metabrowser/server.py`, `src/metabrowser/kpress_adapter.py` | If Q5 selects an embedded `Clean` mono face, link and prepare its stylesheets once in `<head>` and verify deduplication in `src/metabrowser/static/plugin-sdk-views.js` |
| Core typography tokens and universal inline/prose-block rules | `src/metabrowser/static/styles.css` | Define `--mono-x-height-ratio`, `--code-block-scale`, `--code-block-font-size`, `--mono-block-scale`, `--mono-block-font-size-adjust`; generalize inline `<code>` and prose `<pre>` rules (including `:root .kpress-tooltip pre`); frame bare 4-space indented `.kpress-prose pre:not(.kpress-code)`; adjust `.code-block code`, `.source-line-numbers`, `.data-literal` (split `--app-mono-clean` / `--app-mono-system` in Phase 2 once Q5 settles) |
| Structured Tree stylesheet | `src/metabrowser/static/structured-tree.css` | Add `font-size-adjust: var(--mono-block-font-size-adjust)` on `.structured-tree` |
| Diff plugin stylesheet | `src/metabrowser/builtin_plugins/diff/styles.css` | Add `font-size-adjust: var(--mono-block-font-size-adjust)` on `.diff-line` and `.diff-split-side` (also covering `.github-pull-guide-excerpt` diff lines; not sans `.diff-hunk-header`) |
| GitHub plugin stylesheet | `src/metabrowser/builtin_plugins/github/styles.css` | Fix `.github-commit-body-pre`; add `font-size-adjust: var(--mono-block-font-size-adjust)` on `.github-pull-hunk` |
| Event Log plugin stylesheet | `src/metabrowser/builtin_plugins/event_log/styles.css` | Fix oversized `.event-log-fact-value` and `.event-log-cell-start`; add `font-size-adjust` to `.event-log-name` and `.event-log-attrs` |
| Agents plugin stylesheets | `src/metabrowser/builtin_plugins/agents/agent-log.css`, `src/metabrowser/builtin_plugins/agents/agents-views.css` | Add `font-size-adjust: var(--mono-block-font-size-adjust)` on `.log-event-header`, `.log-event-raw code`, and `.agents-event` |
| Design system documentation | `docs/design-system.md`, `explorations/performance-loop/design-rule-measurements.md` | Atomic update of every typography/type-scale/KPress-boundary section and measurement ledger |
| Static and browser tests | `tests/test_design_vocabulary.py`, `tests/test_chrome_typography.py`, `tests/test_prose_faces_chrome.py`, `tests/dom/prose-faces-chrome.mjs`, `tests/test_type_scale_chrome.py`, `tests/dom/type-scale-chrome.mjs`, `tests/test_browser_recent_ui.py` | Pin tokens, disallow unadjusted `--font-mono` and unstyled `<pre>`, verify rendered font faces and optical x-height ratios in Chrome |

### API Changes

None. No HTTP routes, CLI flags, `window.metabrowser` SDK methods, or
`PLUGIN_SDK_VERSION` contracts change.
All stylesheet and `<head>` updates ship inside one coordinated commit.

## Implementation Plan

### Phase 1 (`mb-43p3`): Unified Optical Scale Tokens, Surface Fixes, Docs, and Guardrails

> **Scope note:** Switching `--app-mono` to an embedded `Clean` monospace face (such as
> `Planetaire Mono Text` or another neutral candidate) is deferred to Phase 2 while
> monospace candidates are evaluated in the Design System Playground (`mb-hnnf`,
> `mb-yw7h` Q5). `--app-mono` remains the platform monospace stack for now so the chosen
> face drops cleanly into `--app-mono-clean` in a single follow-up commit; because all
> four optical roles use `font-size-adjust`, optical x-height ratios are already
> face-independent. The existing `@supports (font-size-adjust: 0.5)` token
> `--inline-code-x-height-ratio` is reused for Roles 1 and 2, and `calc()` inside
> `--mono-block-font-size-adjust` was verified in both HeadlessChrome and macOS 26.5
> `WKWebView`.

- [x] **Core monospace scale tokens (`src/metabrowser/static/styles.css`):** Define
  `--code-block-scale`, `--code-block-font-size`, `--mono-block-scale`, and
  `--mono-block-font-size-adjust` alongside `--inline-code-scale`,
  `--inline-code-font-size`, and `--inline-code-x-height-ratio`.
- [x] **Universal inline code and prose code block rules
  (`src/metabrowser/static/styles.css`):** Generalize inline
  `code:not(pre *):not(.git-commit-sha)`, `.kpress :is(kbd:not(.kbd), samp):not(pre *)`,
  and `:root .kpress-tooltip :is(code, kbd:not(.kbd), samp):not(pre *)` to
  `--inline-code-font-size` and
  `font-size-adjust: var(--inline-code-x-height-ratio, none)`; add non-compounding prose
  `<pre:not(.code-block)>` and `pre:not(.code-block) code` rules (including
  `:root .kpress-tooltip pre`) at `--code-block-font-size`; frame bare 4-space indented
  `.kpress-prose pre:not(.kpress-code):not(.code-block)` blocks; remove the ad-hoc
  `.event-log-details-open code` font-family override and `.md-body pre code` separate
  size override.
- [x] **Standalone chrome block and plugin fixes:** Apply
  `font-size-adjust: var(--mono-block-font-size-adjust)` across `.code-block code`,
  `.source-line-numbers`, `.data-literal`, `.structured-tree`, `.diff-line`,
  `.diff-split-side`, `.github-pull-hunk`, `.event-log-name`, `.event-log-attrs`,
  `.log-event-header`, `.log-event-raw pre`, `.log-event-raw code`, and `.agents-event`;
  fix oversized `.github-commit-body-pre` (styled as sans prose),
  `.event-log-fact-value`, and `.event-log-cell-start`; reset `font-size-adjust: none`
  on sans children nested in monospace containers (`.file-header-badge`, `.tok-meta`,
  `.event-log-name[data-prose="true"]`, `.table-stored-mark`).
- [x] **Verify `calc()` in `font-size-adjust` in macOS `WKWebView`:** Verified on macOS
  26.5 `WKWebView` (`CSS.supports("font-size-adjust", "calc(...)") === true`, computed
  `0.52164`, rendered `ex = 6.2595 px`).
- [x] **Atomic documentation updates:** Update every affected section in
  `docs/design-system.md` (naming tokens and tests rather than restating unpinned
  values) and record the before/after measurements in
  `explorations/performance-loop/design-rule-measurements.md`.
- [x] **Static CSS and live Chrome tests:** Update and expand
  `tests/test_design_vocabulary.py`, `tests/test_chrome_typography.py`,
  `tests/test_prose_faces_chrome.py` / `tests/dom/prose-faces-chrome.mjs`, and
  `tests/test_type_scale_chrome.py` / `tests/dom/type-scale-chrome.mjs`; add
  `changelog.d/mb-43p3.md`.

### Phase 2 (Gated on Open Question 5 / `mb-yw7h` Q5): Embedded `Clean` Monospace Font Face

- [ ] **Choose and wire embedded `Clean` mono face (`--app-mono-clean` /
  `--app-mono-system`):** Once candidate evaluation in the Design System Playground
  (`mb-hnnf`) completes, split `--app-mono` into `--app-mono-clean` and
  `--app-mono-system`, link the chosen font stylesheets once in `server.py` /
  `kpress_adapter.py`, and verify zero `.woff2` fetches in `System` mode.

## Testing Strategy

### Static CSS Invariants (Browserless, Fast)

1. **`tests/test_design_vocabulary.py`:**
   - Add `--code-block-font-size` to `_TYPE_SCALE_TOKENS`.
   - Pin the `14 / 12` factor in `--mono-block-font-size-adjust` against
     `--body-font-size` and `--mono-block-font-size` so changing either base size cannot
     silently drift the ratio.
   - Add `test_every_monospace_rule_declares_an_optical_scale`: scan every host and
     built-in plugin stylesheet for every rule declaring `font-family: var(--font-mono)`
     (excluding `.compression-badge`) and assert it either sets an approved optical
     `font-size-adjust` token (`var(--mono-x-height-ratio)`,
     `var(--mono-block-font-size-adjust)`, or `var(--font-sans-ex-height)`) or is on a
     named child-inheriting allowlist (`pre code { font-size-adjust: inherit }`). This
     makes future unadjusted `1.125×` rules like `.event-log-fact-value` impossible to
     commit.
   - Add `test_no_unstyled_pre_class_omits_typography`: scan all browser JS/HTML sources
     for `<pre` / `createElement("pre")` / `h("pre"` and verify every emitted `<pre>`
     carries a styled class or wrapper owned by one of the three block roles
     (`.code-block`, `.kpress-code`, `.github-pull-hunk`, `.event-log-attrs`,
     `scrollablePre` in `builtin_plugins/event_log/event-log-views.js`,
     `.github-commit-body-pre`, `.log-event-raw > pre` in
     `builtin_plugins/agents/agent-log.js`, or prose `<pre>` inside
     `.kpress-prose`/`.md-body`) whose stylesheet rule explicitly declares `font-family`
     and `font-size`. This prevents another raw UA-`monospace` `<pre>` like
     `.github-commit-body-pre` from ever slipping past `test_chrome_typography.py`.
2. **`tests/test_chrome_typography.py`:**
   - Update `MONO_ALLOWED_SELECTORS` for the universal inline-code rule and prose
     `<pre>` rule, and remove the retired `.event-log-details-open code` one-off.
3. **`tests/test_short_commit.py` and `tests/test_browser_recent_ui.py`:**
   - Assert every `_FONT_SETS` entry defines both `--font-sans` /
     `--font-sans-ex-height` and `--font-mono` / `--kpress-host-font-mono`.
   - Assert shell `<head>` links the four `mono-planetaire-*.css` sheets before
     `styles.css` and keeps eager `<link rel="preload" as="font">` aligned with the
     chosen preload policy.

### Live Headless Chrome Invariants

1. **Extend `tests/dom/prose-faces-chrome.mjs` (`tests/test_prose_faces_chrome.py`):**
   - Add fenced and 4-space indented `<pre><code>` blocks to `doc.md`, `README.md`, and
     the commit body fixture in `_repository()`.
   - Replace the `pre > code` check against `--kpress-font-size-mono` with optical
     x-height assertions against `xHeight(enclosing) * codeBlockScale` (`±0.05 px`) for
     fenced blocks, 4-space indented blocks (including verifying `<pre>` itself matches
     `pre > code` with zero compounding), fallback `.md-body pre`, and `.kpress-tooltip`
     code/pre—across all four `(serif|sans) × (clean|system)` passes.
   - Assert via CDP `CSS.getPlatformFontsForNode` that every monospace probe draws
     **`Planetaire Mono Text`** in `Clean` mode and platform mono (never
     `Planetaire Mono Text`) in `System` mode.
   - Assert via CDP `Network` events that a full `System`-mode pass fetches **zero**
     `planetaire-mono-text-*.woff2` requests.
2. **Extend `tests/dom/type-scale-chrome.mjs` (`tests/test_type_scale_chrome.py`):**
   - Measure rendered `100ex / 100` optical ratios for standalone chrome monospace
     blocks (Diff `.diff-line`/`.diff-split-side`, Source `.code-block code`,
     `.github-pull-hunk`, `.github-commit-body-pre`, `.event-log-name`,
     `.event-log-fact-value`, `.event-log-cell-start`, `.notice code`,
     `.event-log-details-open code`), asserting nominal `12 px` where required and
     optical x-height within `±1.5%` of each role’s target scale (`0.92×`
     inline/chrome-block, `0.86×` prose-block, `1.00×` `.git-commit-sha`).
   - Confirm `.diff-hunk-header` stays sans at `12 px` without monospace adjustment and
     `.kbd` keycaps stay sans.
3. **macOS `WKWebView` Spot Check (`apps/macos/webkit-gate`):**
   - Confirm `font-size-adjust` renders `Planetaire Mono Text` (`Clean`) and `SF Mono`
     (`System`) at identical optical x-heights (`±1%`) for inline code, prose `<pre>`,
     standalone `12 px` chrome blocks, and `.git-commit-sha`.

## Rollout Plan

- Ship as a single self-contained PR (no feature flag, no storage migration, no
  `PLUGIN_SDK_VERSION` bump) with a user-visible fragment in `changelog.d/`.
- Validate with `make verify` (including formatting, Biome, TypeScript check-JS,
  `test_docs_discipline.py`, `devtools/public_hygiene.py`, and all Chrome tests) plus a
  `WKWebView` spot check on macOS before merge.

## Open Questions

1. **`.github-commit-body-pre` on `/pull/<n>/commits` and `/pull/<n>/commits/<sha>`:
   sans prose or optically scaled monospace?**
   - *Recommended default:* Style `.github-commit-body-pre` in **sans prose**
     (`var(--prose-sans-font)` at `var(--body-font-size)`, `white-space: pre-wrap`,
     `line-height: 1.5`), matching `.git-commit-body-plain` on `/commit/<sha>` and the
     design-system rule that commit-message prose is sans (until `mb-vpp6` upgrades it
     to KPress rendered Markdown).
   - *Alternative:* Keep it monospaced (mirroring github.com’s raw commit message box)
     at `var(--mono-block-font-size)` and `var(--mono-block-font-size-adjust)` (`0.920×`
     optical x-height instead of today’s `1.125×`).

2. **Prose code-block scale factor (`--code-block-scale: 0.86`) and chrome block scale
   factor (`--mono-block-scale: 0.92`):**
   - *Recommended default:* `--inline-code-scale: 0.92`, `--code-block-scale: 0.86` (on
     `15 px` prose), and `--mono-block-scale: 0.92` (on `14 px` chrome, keeping nominal
     `12 px` row geometry).
     Under these values, a commit body’s code block (`6.27 px` ex in Clean, `6.79 px` in
     System) and the diff directly below it (`6.26 px` Clean, `6.77 px` System) match
     within `0.02 px` while keeping prose blocks quietly smaller than inline code
     (`0.92×`).
   - *Alternative:* Use one identical scale (`0.88×` or `0.90×`) for both prose blocks
     and chrome blocks (note: `0.88×` on `14 px` Clean chrome puts Source/Diff views at
     an effective `10.69 px` `Planetaire Mono Text`, which may read slightly small for
     full-pane code reading).

3. **Should `Clean` mode eagerly `<link rel="preload">`
   `planetaire-mono-text-latin-400-normal.woff2` (13 KB)?**
   - *Recommended default:* **No eager preload** on `index()`, matching `PT Serif`:
     linking the four `@font-face` CSS files in `<head>` lets the browser fetch the 13
     KB same-origin immutable `.woff2` lazily on the first monospace glyph in `< 1 ms`
     over localhost, with zero extra startup fetches on folder/prose views.
   - *Alternative:* Preload `400-normal.woff2` when `interfaceFont != "system"` (and
     update `test_shell_preloads_the_ui_font_only_when_the_font_set_uses_it`) to
     eliminate even a single-frame font swap on direct `/view/file.py` or
     `/commit/<sha>` landings over high-latency remote tunnels.

4. **Inline `<code>` padding and subtle background in chrome notices and Event Log
   Details:**
   - *Recommended default:* Keep chrome inline `<code>` unboxed (no border/fill, only
     `--font-mono`, `--inline-code-font-size`, and `font-size-adjust`) so commands
     inside notices and `.event-log-details-open` blend calmly into chrome sentences;
     keep the tinted `1 px` border box scoped to `.kpress-prose` and `.md-body`.
   - *Alternative:* Give chrome inline `<code>` the same subtle `--code-bg` tint and
     `0.15em 0.25em` padding as Markdown inline code.

5. **Embedded `Clean` monospace font face (`mb-yw7h` Q5):**
   - *Recommended default (tentative):* Keep `--app-mono` decoupled on the platform
     monospace stack during Phase 1 (`mb-43p3`) while comparing candidate faces
     (`Source Code Pro`, `Google Sans Code`, `Commit Mono`, `IBM Plex Mono`,
     `Geist Mono`, and KPress’s vendored `Planetaire Mono Text`) side by side in the
     Design System Playground (`mb-hnnf`).
   - *Alternative:* Pin KPress’s vendored `Planetaire Mono Text` immediately as
     `--app-mono-clean` in `Clean` mode while keeping `--app-mono-system` on platform
     mono with zero `.woff2` fetches in `System` mode.

## References

- [Design System: Typography and Type Scale](../../../design-system.md#typography)
- [Design System: KPress Base-Size Boundary](../../../design-system.md#kpress-base-size-boundary)
- [Design Rule Measurements: Short Commit IDs and Type by Role](../../../../explorations/performance-loop/design-rule-measurements.md#short-commit-ids)
- [Rich rendered comparisons and persistent change cues (`mb-vpp6`)](plan-2026-12-04-rendered-diff-parity.md)
- Core stylesheets and views: `src/metabrowser/static/styles.css`,
  `src/metabrowser/static/structured-tree.css`, `src/metabrowser/static/git-panel.js`,
  `src/metabrowser/static/inert-html.js`, `src/metabrowser/static/plugin-sdk-views.js`,
  `src/metabrowser/server.py`, `src/metabrowser/kpress_adapter.py`
- Built-in plugin stylesheets: `src/metabrowser/builtin_plugins/github/styles.css`,
  `src/metabrowser/builtin_plugins/diff/styles.css`,
  `src/metabrowser/builtin_plugins/event_log/styles.css`,
  `src/metabrowser/builtin_plugins/agents/agent-log.css`,
  `src/metabrowser/builtin_plugins/agents/agents-views.css`
- Typography and type-scale tests: `tests/test_prose_faces_chrome.py`,
  `tests/dom/prose-faces-chrome.mjs`, `tests/test_type_scale_chrome.py`,
  `tests/dom/type-scale-chrome.mjs`, `tests/test_short_commit.py`,
  `tests/test_design_vocabulary.py`, `tests/test_chrome_typography.py`,
  `tests/test_browser_recent_ui.py`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
