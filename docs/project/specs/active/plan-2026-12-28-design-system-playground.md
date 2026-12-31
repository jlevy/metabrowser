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

### 2. Declarative Font, Profile, Weight, and Token Catalog

`devtools/design_playground/fonts.py` and `devtools/design_playground/profiles.py`
define the curated shortlists, measured optical/numeral/glyph-geometry profiles, and
defaults (enforced 1:1 by `tests/test_design_playground.py`):

- **UI Sans, Document Serif, and Monospace shortlists:** Bundled `Source Sans 3`,
  `PT Serif`, and `Planetaire Mono Text`, platform system stacks, and curated on-demand
  Google Fonts and Fontsource families — including every primary and numeral-override
  donor face shipped in `src/metabrowser/data/fontsets/builtin/*.fontset.yml` (such as
  `Public Sans`, `Atkinson Hyperlegible Next`, `Hanken Grotesk`, `Noto Sans`,
  `IBM Plex Sans`, `Arimo`, `Radio Canada`, `Gelasio`, `Charis SIL`, `Noto Serif`,
  `IBM Plex Serif`, `Google Sans Code`, and `IBM Plex Mono`).
- **Curated `unicode-range` numeral overrides:** Sans options with wide or slashed
  tabular numerals attach `overrides[]` (for example `Public Sans` with `Arimo 105.1%`
  and `Atkinson Hyperlegible Next` with `Radio Canada 96.8%`, scoped strictly to
  `U+0030-0039` so commas and periods preserve host kerning and dot shape; see
  [Optical Fontset Calibration](../../../design-system.md#optical-fontset-calibration)).
  Active overrides render live across all tabs and Font Matrix specimens, surface in the
  Tuner role status line and Font Matrix badges, and round-trip into saved
  `.fontset.yml` files.
- **Per-Class Numeric Weights (step 10) and Heading Layers:** Unified 9-rung weights
  (`sansLight`, `uiNormal`, `uiMedium`, `uiBold`, `proseBody`, `proseHeading`,
  `proseBold`, `monoBody`, and optically balanced `monoBold`), full `H1`–`H6` heading
  controls, heading inline-code weight tracking, and `.fontset.yml` registry round-trip
  (`Save & Pull`, `Import`, `Copy .fontset.yml`, and `Remove` / `Reset Override`).
- **Scale and Chrome Tuners:** Prose line height, all-caps label scale
  (`--label-caps-scale`), per-role `size-adjust`, inline code scale, prose code-block
  scale, monospace block size, document body size, `--scrollbar-width`, Theme
  (`Light | Dark`), Reading Font (`Serif | Sans`), Monospace Ligatures (`Off | On`),
  Selection Check Marks (`On | Off`), and Optical Centerline Guides (`Off | On`).
- **Live Optical Metrics, Font Matrix, and Specimens:** Offscreen `1ex` / `1em` probe,
  wrapped inline-code border clearance readout, `A`/`s` and `0–9` tabular alignment
  strips, heading and bold inline-code specimens, Font Matrix similarity and pairing
  harmony explorer (`assets/matrix.js`), URL hash persistence, and CSS or `.fontset.yml`
  export.

**Maintaining catalog parity:** Whenever a new primary or override typeface is added to
a built-in fontset, add its `FontOption` to `devtools/design_playground/fonts.py` and
its measured `FontProfile` to `devtools/design_playground/profiles.py`.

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
