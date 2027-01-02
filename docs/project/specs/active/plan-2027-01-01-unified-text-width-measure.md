# Plan: Unified Single-Preference Text Width and Boxed-Prose Measure Parity

Status: Active (4-layer stack: `stack/typo-1-measure-parity`, `stack/typo-2-default-98`,
`stack/typo-3-tally-spacing`, `stack/typo-4-activity-bars`)

## Problem Statement

Metabrowser exposes one reading-width setting, **Max text width** (`--doc-max-chars`),
intended to govern wrapped prose across both standalone Markdown documents and boxed
chrome prose (pull request descriptions, comments, reviews, issues, guided review notes,
and commit messages).

Live headless Chrome measurements at `Max text width = 95` under the `Public` fontset
revealed that boxed pull request prose wrapped noticeably narrower than the target
character count:

- Plain unindented PR paragraphs wrapped at `88.4` to `88.7` characters per line instead
  of approaching `95`.
- Blockquotes inside PR cards wrapped at `77.2` characters per line.

Three independent CSS defects caused the shortfall:

1. **Stale outer-box padding subtraction (`-10 px` on every boxed-prose card):**
   `.page-reading-column, .pull-request-placeholder` in
   `src/metabrowser/static/styles.css` and five layout/centering rules in
   `src/metabrowser/builtin_plugins/github/styles.css` added
   `2 * var(--pane-header-padding-x)` (`24 px`), left over from before
   `--boxed-prose-padding-inline` was raised from `12 px` to `16 px`. Every `.page-card`
   consumes `2 * 16 px` padding plus `2 * 1 px` border (`34 px` under
   `box-sizing: border-box`), stealing `10 px` from the inner prose measure.
2. **`.chrome-prose` sans advance mismatch:** `.chrome-prose` sets prose in
   `--prose-sans-font`, while `.page-reading-column` sized itself strictly from
   `--doc-measure` (computed with `--doc-char-advance`, the serif advance).
   Under the `KPress` fontset, `Source Sans 3` (`0.430` configured, `0.4224` empirical)
   was narrower than `PT Serif` (`0.459` configured, `0.4507` empirical), masking the
   `-10 px` subtraction.
   Under `Public` (`Public Sans` `0.477` vs.
   `Gelasio` `0.474`, empirical `0.4699` vs.
   `0.4632 em/char`) and `Hyperlegible` (`Atkinson Hyperlegible Next` `0.454` vs.
   `Charis SIL` `0.447`), the sans face is wider than the serif face, flipping the sign
   and compounding the squeeze.
3. **Wasted blockquote trailing margin and deep list indent inside compact cards:**
   KPress sets `.kpress blockquote { margin-inline: 1rem 4rem; }`, leaving `64 px`
   (roughly 9 characters) empty on the trailing edge of a `16 px`-padded PR card, and
   sets `margin-left: 1.8rem` (`28.8 px`) per list nesting level.

## Goals

- Keep **one** user preference (`Max text width` / `--doc-max-chars`) with zero new
  settings controls.
- Ensure every boxed-prose surface (`.page-reading-column`, PR/Issue headers, tab bar,
  body, companion-rail grid track, and `--reading-unit` centering) accounts for exact
  `.page-card` frame thickness (`border + inline padding`) by construction.
- Guarantee boxed `.chrome-prose` paragraphs always receive at least as much inner width
  as standalone Markdown documents across all fontsets (`public`, `kpress`,
  `hyperlegible`, `hanken`, `noto`, `plex`, `system`) while fitting full `N` sans
  characters on wide-sans fontsets.
- Reclaim wasted trailing blockquote margin and tighten list indentation inside compact
  `.chrome-prose` cards without changing standalone Markdown documents.
- Calibrate `DOC_MAX_CHARS_DEFAULT` from `102` to `98` so `Public` matches `~94` average
  and `~98` max wrapped characters across both documents and pull requests, with wide
  document cards keeping KPress’s prior `~782 px` silhouette.

## Architecture (2-Layer Stack)

### Layer 1: Core CSS Measure Parity and Boxed-Prose Chrome (`stack/typo-1-measure-parity`)

1. **Frame-thickness and measure tokens (`src/metabrowser/static/styles.css`):**
   - Declare `--page-card-border-width: 1px;` on `:root` and consume it in `.page-card`
     so border thickness cannot drift from reading-column math.
   - Declare
     `--boxed-prose-frame-inline: calc(var(--boxed-prose-padding-inline) + var(--page-card-border-width));`
     (`17 px` per side, `34 px` total).
   - Declare
     `--chrome-prose-measure: calc(var(--document-body-font-size) * var(--doc-max-chars) * var(--sans-char-advance));`
     and
     `--reading-column-measure: max(var(--doc-measure), var(--chrome-prose-measure));`
     on `:root`. Because fontset rules override `--doc-char-advance` and
     `--sans-char-advance` on `html[data-app-font="..."]`, both derived lengths resolve
     on `<html>` for the active fontset and reading mode:
     - Wide-sans fontsets (`Public`, `Hyperlegible`): `--reading-column-measure` takes
       `--chrome-prose-measure`, giving `.chrome-prose` cards full `N` sans characters.
     - Narrow-sans fontsets (`KPress`, `Plex`, `Noto`, `Hanken`, `System`):
       `--reading-column-measure` stays at `--doc-measure`, never shrinking narrower
       than standalone documents.
2. **Reading-column and GitHub detail alignment:**
   - Replace `var(--doc-measure)` with `var(--reading-column-measure)` and
     `var(--pane-header-padding-x)` with `var(--boxed-prose-frame-inline)` in
     `.page-reading-column, .pull-request-placeholder`
     (`src/metabrowser/static/styles.css`) and all five width/centering rules in
     `src/metabrowser/builtin_plugins/github/styles.css` (`--reading-unit` narrow/wide,
     wide `.github-pull-header`, wide `.page-reading-column:has(> .tab-bar)`, and wide
     `.github-detail-layout` column 1).
   - Keep header, tab bar, card edges, and companion-rail tracks aligned to the subpixel
     with zero horizontal overflow at `72rem` even under wide `--doc-max-chars`.
3. **Compact `.chrome-prose` blockquotes and lists
   (`src/metabrowser/static/styles.css`):**
   - `.chrome-prose .kpress-prose blockquote { margin-inline: 0.75rem 1rem; }` reclaims
     `48 px` (roughly 7 characters) of trailing whitespace inside PR, issue, and commit
     cards while leaving standalone Markdown documents untouched (`1rem 4rem`).
   - `.chrome-prose .kpress-prose :is(ul, ol) { margin-left: 1.4rem; }` reclaims
     `6.4 px` per nesting level while preserving bullet clearance and two-digit ordered
     list alignment.

### Layer 2: Default Calibration to 98 (`stack/typo-2-default-98`)

1. Set `DOC_MAX_CHARS_DEFAULT = 98` in `src/metabrowser/settings.py` with the measured
   rationale recorded beside the constant.
2. Update the [Reading Width](../../../design-system.md#reading-width) section of
   `docs/design-system.md` to document `--boxed-prose-frame-inline`,
   `--chrome-prose-measure`, `--reading-column-measure`, the `.chrome-prose` blockquote
   and list inset, and the `98`-character calibration.
3. Update pinned contract tests (`tests/test_kpress_print_contract.py`,
   `tests/dom/document-width-session.js`,
   `tests/golden/cli-ui-document-width.tryscript.md`, and any doc/website checks
   referencing `102`), rebuild `website/dist`, and verify
   `explorations/gui-demo/website/check.mjs`.

## Testing Strategy

- **Design-vocabulary invariants (`tests/test_design_vocabulary.py`):** Verify
  `--chrome-prose-measure`, `--reading-column-measure`, `--page-card-border-width`, and
  `--boxed-prose-frame-inline` declarations and consumption across `.page-card`,
  `.page-reading-column`, and `builtin_plugins/github/styles.css`.
- **Live headless Chrome verification (`tests/test_github_pull_text_chrome.py`,
  `tests/test_companion_rail_chrome.py`, `tests/test_reading_column_chrome.py`,
  `tests/test_github_pull_header_chrome.py`):**
  - Assert that at `--doc-max-chars: 98`, a PR `<p>` inside
    `.github-pull-text .kpress-prose` and a commit `<p>` inside
    `.git-commit-body .kpress-prose` measure `>=` a standalone Markdown `<p>` across
    `public`, `kpress`, and `hyperlegible` fontsets, matching `--reading-column-measure`
    without `-10 px` frame loss.
  - Assert `.chrome-prose .kpress-prose blockquote` resolves
    `margin-inline-start: 0.75rem` and `margin-inline-end: 1rem` (while standalone
    documents keep `1rem 4rem`), and `.chrome-prose .kpress-prose :is(ul, ol)` resolves
    `margin-left: 1.4rem`.
  - Assert zero horizontal overflow at `72rem` with the wide companion rail and exact
    header, tab-bar, card, and rail track alignment.
- **Website and golden checks (Layer 2):** Rebuild `website/dist` at `98`, run
  `node explorations/gui-demo/website/check.mjs`, run `tests/test_website.py`,
  `tests/test_kpress_print_contract.py`, `tests/test_user_guide_values.py`,
  `tests/test_docs_discipline.py`, and
  `tests/golden/cli-ui-document-width.tryscript.md`.

## Rollout Plan

1. Land Layer 1 (`stack/typo-1-measure-parity`) with full lint, formatting, unit, and
   Chrome verification.
2. Land Layer 2 (`stack/typo-2-default-98`) stacked cleanly on Layer 1 with rebuilt
   static site assets and updated default pins.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
