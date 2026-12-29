# Plan: Design System Playground

Status: Active (`mb-hnnf`, parent epic `mb-moo3`)

## Goal

Provide a reusable, interactive developer workbench (`devtools/design_playground/`) for
evaluating Metabrowser typography, numeric variable-font weights, optical monospace
scales, scrollbars, and widget states on a single tabbed page rendered with real
production stylesheets, scripts, and repository content.

## Non-Goals

- Do not ship the playground inside `src/metabrowser/` or add routes, startup scripts,
  or Parity Registry entries to the published CLI or macOS app.
- Do not duplicate production CSS, KPress rendering, diff parsing, or file-type palette
  logic inside a mock server.
- Do not issue external network requests on initial load; external webfont stylesheets
  load only when a user selects an on-demand font choice.

## Architecture

### 1. Thin Starlette Host Over `metabrowser.server.app`

`devtools/design_playground/server.py` builds a Starlette ASGI application that mounts
playground-specific routes ahead of Metabrowser’s own `metabrowser.server.app` and
delegates lifespan directly to `server.app`:

- `GET /` renders `devtools/design_playground/assets/index.html` with stamped KPress
  stylesheet URLs from `metabrowser.kpress_adapter.kpress_static_url`,
  `window.METABROWSER_SETTINGS` from `metabrowser.settings.client_settings_dict`, and
  the declarative font/token catalog from `devtools/design_playground/fonts.py`.
- `GET /playground/api/config` returns the repository name, curated documentation paths
  (`docs/design-system.md`, `docs/dev-workflow.md`, `README.md`), recent multi-file Git
  commits for the Large Diffs picker, and the font/weight catalog.
- `Mount("/playground/assets", ...)` serves the playground’s modular frontend files.
- `Mount("/", app=server.app)` delegates `/static/*`, `/kpress-static/*`,
  `/plugin-static/*`, `/api/kpress/render`, `/api/rollup`, `/api/git/log`,
  `/api/source/status`, and `/api/plugin/diff/comparison` unchanged to the real server.

Because every stylesheet, script, icon, renderer, and API response comes straight from
the live checkout, visual or behavioral fixes in `src/metabrowser/` appear in the
playground automatically with zero drift.

### 2. Declarative Font, Weight, and Token Catalog

`devtools/design_playground/fonts.py` defines the curated shortlists and defaults:

- **UI Sans:** Bundled `Clean (Source Sans 3)` and `System Sans`, plus on-demand
  `Inter`, `IBM Plex Sans`, `Public Sans`, `Geist`, and `Plus Jakarta Sans`.
- **Document Serif:** Bundled `Clean (PT Serif)` and `System Serif`, plus on-demand
  `Source Serif 4`, `Newsreader`, `IBM Plex Serif`, `Literata`, and `Charter`.
- **Monospace:** `Platform Mono` (`SF Mono` / `Menlo` / `Consolas`) and bundled
  `Planetaire Mono Text`, plus on-demand `Source Code Pro`, `Google Sans Code`,
  `Commit Mono`, `IBM Plex Mono`, `Geist Mono`, `JetBrains Mono`, and `Fira Code`.
- **Per-Class Numeric Weights (step 10):** UI Normal (`--weight-normal`), UI Medium
  (`--weight-medium`), UI Bold (`--weight-bold`), Prose Body, Prose Headings, Mono Body,
  and Mono Bold.
- **Scale and Chrome Tuners:** Inline code scale, prose code-block scale, monospace
  block size, document body size, `--scrollbar-width`, Theme (`Light | Dark`), Reading
  Font (`Serif | Sans`), Monospace Ligatures (`Off | On`), Selection Check Marks
  (`On | Off`), and Optical Centerline Guides (`Off | On`).
- **Live Optical Metrics and Export:** Offscreen `1ex` / `1em` measurement probe across
  UI Sans, Doc Prose, Inline Code, Code Block, and Mono Block; URL hash persistence;
  `Reset All`; and `Copy CSS Overrides`.

### 3. Modular Browser Assets

Kept in small, single-responsibility files under `devtools/design_playground/assets/`:

- `index.html`: Shell, sticky top bar, collapsible tuning drawer, and four tab panels.
- `playground.css`: Minimal drawer layout and non-intrusive `background-image` optical
  centerline overlay using production design tokens only.
- `tuner.js`: Font loading state machine, numeric weight and token CSS overrides, live
  `1ex`/`1em` probe, URL hash sync, and CSS override export.
- `tabs.js`: Four representative tabs rendered through Metabrowser’s real helpers and
  APIs:
  1. **Repo Overview:** Live `/api/rollup` file-type distribution bar and legend using
     `window.METABROWSER_SETTINGS.DISTRIBUTION_COLORS`, real `viewHeaderHtml` with the
     View on GitHub `.counterpart-open` button, and real `/api/git/log` Commits nav rows
     drawn with `actorIdentityHtml` (`iconOnly: true`) and `refChipHtml`
     (`compactRefLabels`).
  2. **Large Docs:** Real `/api/kpress/render` output for `docs/design-system.md`,
     `docs/dev-workflow.md`, and `README.md` with document switcher and serif/sans
     toggle.
  3. **Large Diffs:** Real `/api/plugin/diff/comparison?revision=<sha>` rendered through
     the production `/plugin-static/diff/diff-view.js` `mountDiffView` module (with live
     commit picker, Split/Unified chooser, Diff summary, and syntax highlighting).
  4. **Widgets & Controls:** Real `window.metabrowser.filterControls` (`groupHtml`
     joined/wrap single- and multi-select, `toggleHtml`, `showCheck: false` opt-out,
     live width-shift indicator), buttons, `.counterpart-open`, badges, standard vs
     compact ref chips, notices, data literals, and overflowing scrollboxes on `--bg`,
     `--sidebar-bg`, and `--code-bg`.

## Implementation Phases

1. **Phase 1 — Host, Catalog, and Live Tuning Shell:** Create
   `devtools/design_playground/{__init__,__main__,fonts,server}.py`,
   `assets/{index.html,playground.css,tuner.js}`, and `make playground`. Verify the
   server starts on loopback and opens cleanly in the default browser.
2. **Phase 2 — Real-Renderer Tabs:** Implement `assets/tabs.js` mounting Repo Overview,
   Large Docs, Large Diffs (`mountDiffView`), and Widgets & Controls over live
   `metabrowser.server.app` endpoints and production JS modules.
3. **Phase 3 — Tests, Documentation, and Quality Gates:** Add
   `tests/test_design_playground.py` exercising the ASGI app via `InProcessClient`, add
   short pointers in `docs/dev-workflow.md` and `docs/design-system.md`, format with
   Flowmark, and pass `make lint-check` and `tests/test_docs_discipline.py`.

## Verification

- `uv --config-file uv.toml run --frozen pytest tests/test_design_playground.py tests/test_docs_discipline.py`
- `make lint-check` (including `ruff`, `basedpyright`, `codespell`, `public_hygiene`,
  and `devtools.check_startup_scripts` confirming 0 startup-script bytes added)
- Live browser walkthrough via `make playground` confirming all four tabs, on-demand
  Google Fonts loading, numeric weight sliders, optical metrics readout, and CSS export.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
