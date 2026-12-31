# Feature: Metabrowser at metabrowser.dev

**Date:** 2026-12-30 (revised 2026-12-31)

**Author:** Maintainer and agents

**Status:** In progress (website epic `mb-nh92`, redesign `mb-l9ln`, local film pipeline
`mb-pkop`, media staging `mb-33bi`, domain cutover `mb-j5id`)

## Overview

`metabrowser.dev` is a static browser for Metabrowser’s own documents: the homepage
introduces the product with live interactive excerpts and direct install paths, and
`/docs/` serves the repository Quick Start and installed `metab docs` manuals inside a
two-pane document browser built from Metabrowser’s own design system.

Every visual token, typeface, control, and document layout comes from the same source
the app ships. Reusable formatting structures—the document-browser shell, command bar,
hairline card grid, showcase frame, and KPress bridges—live in Metabrowser’s shared
stylesheets so future in-app surfaces (welcome pages, overviews, plugin guides) can
reuse them directly.

## Goals

- **Design-system fidelity:** Use the **Public** fontset (`Public Sans` with `Arimo`
  tabular numerals, `Gelasio`, and `Google Sans Code`) and Metabrowser’s OKLCH light and
  dark tokens everywhere, with zero ad-hoc hex colors or unbridged KPress accents.
- **Public Sans first, Gelasio for craft:** Set the homepage’s headline, chrome,
  controls, feature grid, and copy in crisp Public Sans; reserve Gelasio italic for
  subtle editorial accents and callouts, and offer a **Sans / Serif** reading-font
  toggle on rendered manuals.
- **A real document browser for `/docs/`:** Present `README.md` (Quick Start, What It’s
  Built For, Built-In Views, Scale), `docs/README.md`, and every `metab docs` topic in a
  two-pane static shell—persistent collapsible left manual rail + KPress reading pane
  with borderless blue docked TOC—requiring zero backend.
- **Curated, distinct feature excerpts:** Showcase 7 visually distinct product surfaces
  with repeatable, hygiene-checked captures and no brittle hardcoded wall-clock
  timestamps.
- **Clean static delivery:** Content-addressed immutable `/assets/*`, revalidating HTML,
  works offline from a clean checkout with stills and upgrades cleanly to looping MP4s
  when `WEBSITE_MEDIA` is staged.

## Non-Goals

Keep editing all manuals in the repository (`README.md`, `docs/*.md`,
`src/metabrowser/cli/help_topics.py`). The site needs no separate documentation tree,
backend server, user accounts, or hosted Metabrowser session.

## Design

### Visual Language and Typography

- **Fontset:** Self-hosted `Public` fontset compiled via
  `metabrowser.fonts.compile_fontset_css("public", ...)` with verified `.woff2` blobs in
  `website/fonts/`. KPress renders with `mono_font="system"` so KPress never loads
  unused bundled monospace sheets.
- **Homepage typography (`/`):** Dominant **Public Sans** (`--font-sans`) across chrome,
  controls, cards, and body copy; **Gelasio** (`--kpress-host-font-serif`) for the hero
  headline and major section headings, plus Metabrowser’s calibrated `Google Sans Code`
  inline code (`code:not(pre *):not(.git-commit-sha)`).
- **Manuals typography (`/docs/`):** Reads in Metabrowser’s KPress document engine with
  a persisted **Sans | Serif** toggle (`kpress.proseFont`, defaulting to `sans` or the
  reader’s stored preference) and upright `h2`s in sans mode
  (`html[data-kpress-prose-font="sans"] .kpress-prose h2`).
- **Tokens and geometry:** Square frames, cards, code bars, and callouts
  (`--radius-chrome: 0`, `--radius-document: 0`); pill buttons (`.btn`) and chips
  (`.chip`) matching Metabrowser’s exact token scale; single blue accent (`--link`,
  `--highlight-bg`, `--highlight-bar`) bridged directly onto KPress’s
  `--kpress-doc-accent`, `--kpress-doc-surface-selected`, and
  `--kpress-doc-surface-hover` so TOC items, active manual rows, and focus rings match
  the app in both light and dark themes.

### Homepage (`/`)

1. **Identical Top Bar Across Homepage and Docs (`.mb-site-header`):**
   - Full-bleed bar at one fixed height (`44px`), hairline bottom rule
     (`1px solid var(--border)`), and identical horizontal positions so switching
     between `Overview` and `Docs` never shifts the header.
   - Left: App icon + **METABROWSER** small-caps Public Sans wordmark aligned to the
     icon baseline.
   - Right: Minimal `.tab-bar` (`Overview`, `Docs`, `GitHub`) beside Metabrowser’s real
     **Settings gear** (`#settings-btn` → `#settings-menu` popover with Theme and, on
     `/docs/`, Reading font `.menu-chooser` controls).
2. **Compact Above-the-Fold Hero:**
   - Gelasio serif headline
     (`Browse millions of files and thousands of PRs effortlessly.`) paired with a
     concise Public Sans subtitle.
   - One compact, unified **Get Started** band (`.mb-start-grid`) placing both start
     paths side by side on desktop (stacked on narrow screens) so the showcase begins
     above the fold:
     - **macOS App (Recommended):** High-contrast primary **Download for Mac** button
       pointing to the verified disk image from `README.md` Quick Start, concise
       requirement line (`macOS 26+ · Apple silicon · Signed & notarized`), and
       progressive disclosure of the drag-to-Applications first-run guide.
     - **Browse your current folder (Any Platform):** Direct `Install uv` link beside
       the eyebrow, paired with the reusable `.mb-command-bar`
       (`uvx metabrowser@latest serve .` + Copy button) and a link down to the dedicated
       **Examples to try** subsection (`CPython`, `Mathlib`).
3. **Interactive Feature Showcase (`.mb-showcase`):**
   - Clean framed stage (`1600×1094` aspect ratio, `1px solid var(--border)`, subtle
     elevation) with a top feature tab bar switching 7 visually distinct product views:
     1. **Overview** — Repository overview metrics, commit sparkline, file mix, and
        embedded treemap.
     2. **Treemap** — Directory treemap comparing file count and bytes with hover
        details.
     3. **Pull requests** — Offline 1,000+ PR list opening into Guided Review and Split
        Diffs.
     4. **Commits** — Multi-branch Git commit graph with instant syntax-highlighted
        Split Diffs.
     5. **Documents** — Real Markdown engineering document with wide tables, KaTeX
        equations, Mermaid diagrams, and borderless docked TOC.
     6. **Quick Search** — `T` file jump and `#` pull-request jump over live views.
     7. **Grouping** — Files grouped by age (`Recent` / live freshness) and by file type
        (evolving to live **Agents & Recent** once synthetic session captures land).
   - Quiet playback contract: starts from a crisp WebP still with zero network video
     transfer offscreen; loads only the selected clip muted and inline when visible;
     respects `prefers-reduced-motion` and `Save-Data`; provides keyboard tab
     navigation, Play/Pause, full-resolution **Screenshot**, and **Full walkthrough**
     modal.
4. **Structured Reusable Content Sections Below the Showcase:**
   - **Features** rendered as a clean 2-column hairline `.mb-card-grid` in Public Sans
     (short bold title, 1–2 concise sentences, direct manual links)—replacing dense
     prose paragraphs.
   - **Extensible by Design (Plugins)** and **Browse the Manuals** summary band using
     the same hairline card primitive, linking straight into `/docs/`.

### Two-Pane Document Browser (`/docs/`)

`/docs/index.html`, `/docs/quick-start.html`, and every `/docs/<topic>.html` share one
static Metabrowser document-browser shell (`.mb-doc-shell`):

- **Top bar:** Same `.mb-site-header` with `Docs` active, plus a compact **Sans |
  Serif** reading-font switcher and mobile **Manuals** drawer button.
- **Left manual rail (`.mb-doc-sidebar`):** Styled directly after Metabrowser’s
  `.tree-pane` (`--sidebar-bg`, `260px` desktop width, `1px solid var(--border)`
  divider, `--nav-font-size` Public Sans).
  Lists manuals grouped cleanly into *Start Here*, *Agent Workflows*, *Features &
  Formats*, *Product & System Design*, and *Plugins*. The current document uses
  Metabrowser’s exact active-row treatment (`--highlight-bg` +
  `2px solid var(--highlight-bar)` left border).
  Collapses to a slide-over drawer below `960px`.
- **Right reading pane (`.mb-doc-pane` / `.kpress-page-main.kpress-viewport`):** Owns
  the KPress scroll context so `toc.js` scrollspy and `@container kpress-doc` work
  identically to Metabrowser’s `.preview-pane`. Long manuals dock the borderless blue
  `CONTENTS` rail on the right at `>= 70rem` and collapse cleanly to KPress’s toggle
  drawer below `70rem`.

## Reusable App & Website Architecture

- **Single source of design tokens & KPress bridges:**
  [styles.css](../../../../src/metabrowser/static/styles.css) owns all OKLCH light/dark
  tokens, typography tokens, `.btn`, `.tab-bar`, `.chip`, KPress palette/accent/radius/
  TOC bridges, `html[data-prose-font="sans"]` / `html[data-kpress-prose-font="sans"]`,
  and reusable content primitives (`.mb-command-bar`, `.mb-card-grid`, `.mb-card`,
  `.mb-serif-accent`, `.mb-doc-shell`, `.mb-doc-sidebar`).
- **Same KPress options everywhere:**
  [kpress_adapter.py](../../../../src/metabrowser/kpress_adapter.py) provides
  `document_options()` (including `font_mode="host"`) shared by the live app’s
  `render_kpress_view` and the static builder’s `render_page`.
- **Link & asset integrity:** [website/manuals.py](../../../../website/manuals.py)
  extracts Quick Start release data (`dmg`, `macos`, `uvx` command) from `README.md`,
  verifies agreement with `docs/guide-installation.md`, maps every local manual link to
  `/docs/<name>.html`, routes repo-only links to GitHub, and restricts copied images to
  an explicit allowlist.
- **Content-addressed static delivery:**
  [website/build.py](../../../../website/build.py) stages builds atomically in a
  temporary directory, hashes every file in `assets/` (resolving child font URLs before
  parent stylesheets), materializes KPress assets under one content stamp, and passes
  [website/render.yaml](../../../../website/render.yaml) cache rules (`no-cache` for
  HTML, `immutable` for `/assets/*`).

## Video & Feature Excerpt Organization

Keep two cleanly separated tiers so marketing tours and website loops never fight each
other:

1. **Tier 1 — Full Studio Demos (`explorations/gui-demo/scenarios/*.vidtk.md`):** Framed
   macOS tours (`quick-macos-frame`, `files-macos-frame`, `pulse-macos-frame`,
   `pulls-macos-frame`) with title cards, callouts, and keycaps for the repository
   README, releases, and announcements.
   Published to the `demos` GitHub release via `make release-demo`
   (`docs/demos/metabrowser-demo.json`).
2. **Tier 2 — Website Feature Excerpts (`website/film.py` +
   `explorations/gui-demo/website/capture.mjs`):** Unframed `1600×1094` silent loops +
   posters for the 7 homepage tabs plus the assembled `walkthrough.mp4`.
   - Resolve cuts from vidtk takes via **step-anchored lookups** in `track.jsonl` rather
     than brittle hardcoded wall-clock seconds.
   - Run browser captures with isolated `HOME` directories and automated preflight /
     hygiene checks so local paths, stale copy, or breathing states never leak.
   - Publish the approved movie set to the `demos` release
     (`docs/demos/website-media.json`) and verify sizes and SHA-256 digests before
     staging `WEBSITE_MEDIA` on Render (`mb-33bi`).

## Implementation Plan

- [x] Establish offline KPress builder, Public fontset snapshot, manual mapping, and
  Render blueprint (`#1365`).
- [ ] Redesign homepage and `/docs/` from first principles with Public Sans typography,
  Gelasio accents, shared app CSS & KPress bridges, and two-pane doc browser (`mb-l9ln`,
  stacked on `#1365`).
- [ ] Clean up and organize the 7 feature excerpts, step-anchored `film.py`, hardened
  `capture.mjs`, and refreshed posters (`mb-pkop`).
- [ ] Publish the refreshed hero and approved website movie set to the `demos` release
  and verify a Render preview (`mb-33bi`).
- [ ] Connect `metabrowser.dev` DNS and verify HTTPS, caching, and deep links
  (`mb-j5id`).

## Verification

- Offline tests (`tests/test_website.py`, `tests/test_website_manuals.py`,
  `tests/test_design_vocabulary.py`, `tests/test_chrome_typography.py`,
  `tests/test_prose_faces_chrome.py`) prove repeatable builds, link/anchor integrity,
  font integrity, OKLCH token discipline, and Quick Start agreement.
- Chrome verification (`explorations/gui-demo/website/check.mjs`) checks light and dark
  themes, real loaded Public Sans / Gelasio / Google Sans Code faces, blue TOC active
  tokens, control parity against the live app stylesheet, Sans/Serif docs toggling,
  two-pane sidebar navigation, and zero horizontal overflow on 375 px viewports.
- Full `make verify` passes before handoff and CI runs green on every stacked layer.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
