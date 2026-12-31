# Feature: Configurable Fontsets (`.fontset.yml`), Uniform Local Font Cache, and `metab font` CLI

**Date:** 2026-12-28 (last updated 2026-12-29)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Active (`mb-jhr5`, parent epic `mb-moo3`)

## Overview

Replace Metabrowser’s hardcoded two-entry interface font switch (`clean` and `system`)
with a declarative, composable **Fontset** format (`<name>.fontset.yml`, with
`.fontset.json` equally supported), a **local on-demand font cache** under Metabrowser’s
application cache home, **`metab font` CLI subcommands** to pull and manage fontsets,
and a **lossless round-trip workflow in the Design System Playground**.

To keep Metabrowser consistent end to end, **every webfont fontset — including `KPress`
(formerly `Clean`, Metabrowser’s default), `Hyperlegible` (`Atkinson Hyperlegible Next`
with a `Noto Sans` `U+0030-0039` numeral override + `Gelasio` + `Google Sans Code`
`ss01` single-story `g`), `Noto` (`Noto Sans` + `Noto Serif` + `Google Sans Code` with
`ss01` single-story `g`), `Public` (`Public Sans` with a `Noto Sans` `U+0030-0039`
numeral override + `Gelasio` + `Google Sans Code` default two-story `g`), `Hanken`
(`Hanken Grotesk` + `Charis SIL` + `Google Sans Code` default two-story `g`), `Plex`
(`IBM Plex Sans` + `IBM Plex Serif` + `IBM Plex Mono`, complete self-consistent
superfamily), and any future curated or custom `.fontset.yml` — uses the exact same
download-once local cache pipeline.** Only `System` (`system.fontset.yml`) is
platform-native and zero-network.
In every curated fontset using `Google Sans Code`, monospace `g` story count matches the
paired sans face (`ss01` single-story `g` for 1-story `g` sans, native two-story `g` for
2-story `g` sans).

The typography payload (`FontsetSpec`) is isolated as an independent, composable schema
block so future broader **Themes** (`*.theme.yml`, e.g., combining a fontset with color
schemes or chrome settings) can compose on top of it by reference (`fontset: noto`) or
inline embedding without breaking the fontset contract.

## Goals

- **One uniform pipeline for all webfont fontsets (including `KPress`):** Remove
  special-case bundled-font wiring in `src/metabrowser/server.py` and
  `src/metabrowser/static/styles.css`. `KPress`, `Hyperlegible`, `Noto`, `Public`,
  `Hanken`, `Plex`, and any user-pulled `<name>.fontset.yml` share one schema, one local
  cache store, one CSS compiler, and one Settings `Fontset` chooser.
- **Human-friendly YAML primary format, JSON equally valid:** Author and edit fontsets
  as clean `.fontset.yml` files backed by one SoftSchema + Pydantic contract compiled to
  Draft 2020-12 JSON Schema (`metabrowser.fonts:Fontset/v1`), so `.fontset.json`
  validates and works identically everywhere.
- **Composable for future broader themes:** Separate the pure typography payload
  (`FontsetSpec`) from top-level document metadata so a future `Theme/v1` schema can
  compose `fontset` alongside `colors` and other settings cleanly.
- **Zero-ceremony authoring with automatic content-addressed storage:** Authors list
  Google Fonts CSS2 URLs or direct CDN `.woff2` URLs in `.fontset.yml` with **no manual
  SHA-256 hashes or lock files**. Internally, `metab font pull` hashes each downloaded
  `.woff2` automatically into content-addressed blobs under
  `application_cache() / "fonts/blobs/<sha256>.woff2"` for deduplication and immutable
  same-origin HTTP caching.
- **Per-fontset variable-font tuning:** Express UI and KPress font sizes, the unified
  9-rung Metabrowser + KPress numeric weight vocabulary (including KPress’s two-weight
  Table of Contents), full KPress H1–H6 document heading formatting (face, size ratio,
  weight, italic, small caps / uppercase, letter-spacing), optical monospace scales,
  numerals, and ligatures per fontset.
- **Automatic provisioning during setup and install (standalone CLI and native macOS
  app):** Ensure installing or setting up `metab` — whether standalone via
  `uv tool install` / `make install` or alongside the native macOS app — automatically
  downloads the curated fontsets into the shared local cache, reports cache status in
  `metab doctor` / `Help > Check Setup…`, and degrades cleanly offline.
- **Unchanged default experience, effortless fontset comparison:** Keep `kpress`
  (`kpress.fontset.yml`, labeled `KPress`) as the default active fontset with
  Metabrowser’s exact current faces, sizes, weights, and KPress defaults so nothing
  changes visually by default, while exposing **KPress**, **Hyperlegible**, **Noto**,
  **Public**, **Hanken**, **Plex**, and **System** (in that order) under a clearly
  labeled **Fontset** chooser in the Settings menu, with a compact three-line muted
  summary of the selected fontset’s Sans, Serif, and Mono families and customizations
  right below it.
- **Live-editable cache files with automatic reload and re-cache:** Materialize editable
  `.fontset.yml` files in `application_cache() / "fonts/installed/<id>.fontset.yml"`.
  Editing weights, sizes, headings, or OpenType features in a cached file takes effect
  immediately on browser reload (new CSS `?v=<etag>`, zero network, no server restart),
  and editing a font URL automatically detects the stale manifest and re-pulls the new
  `.woff2` blobs into `fonts/blobs/`.
- **Playground ↔ `.fontset.yml` round-trip:** Select any built-in or cached fontset in
  the Design System Playground, tune variable weights, headings, and sizes live, copy
  `.fontset.yml` (or JSON), import an existing file, or save and pull a new preset
  directly into the menu.

## Non-Goals

- Implementing full color-scheme or layout themes now (this spec defines the composable
  `FontsetSpec` boundary so broader themes can layer on top later).
- Runtime external CDN hotlinking (`fonts.googleapis.com` / `cdn.jsdelivr.net`) from the
  production browser shell — the browser only loads fonts from Metabrowser’s same-origin
  `/api/fonts/*` endpoints.
- Arbitrary raw CSS injection inside `.fontset.yml` (structured tokens and validated
  enums only).
- Destructive cache format migration (`f05` is unnecessary; `fonts/` lives beside
  `plugins/` under `f04`).

## Background

### Current Coupling

Adding or tuning a font set today touches six places:

1. `_FONT_SETS` and `_THEME_BOOTSTRAP_SCRIPT` in `src/metabrowser/server.py` (hardcoded
   to `clean` and `system`).
2. `:root` and `html[data-app-font="system"]` token blocks in
   `src/metabrowser/static/styles.css`.
3. Sidebar anti-FOUT rule `html:not([data-app-font="system"]) .tree-pane` in
   `src/metabrowser/static/styles.css`, which hardcodes `"Metabrowser Sidebar Sans"` (an
   alias of `Source Sans 3`) for every non-`system` value and would silently override
   `Noto` or any other fontset in the navigation column.
4. KPress’s `style-tokens.css`, which declares its own bundled `@font-face` rules for
   `Source Sans 3 Variable` and `PT Serif`.
5. `tests/test_short_commit.py`, `tests/test_browser_recent_ui.py`, and
   `tests/test_prose_faces_chrome.py`, which enforce that every font set declares its
   measured `--font-sans-ex-height` and preserves optical monospace scaling.
6. Native macOS app bridge
   (`apps/macos/Sources/ShellCore/Web/NavigationHistoryRequests.swift` and
   `apps/macos/Sources/Metabrowser/FolderPage.swift`), which currently collapses
   `data-app-font` into `usesSystemFont: Bool`.

### Existing Primitives We Reuse

- **SoftSchema + Pydantic (`softschema` in `pyproject.toml`):**
  `src/metabrowser/cache/contracts.py` compiles Pydantic `BaseModel`s via
  `softschema.compile_model` into deterministic Draft 2020-12 JSON Schema files packaged
  under `src/metabrowser/data/`, validates YAML and JSON via
  `softschema.validate_values` and `parse_yaml_text`, and checks schema drift in CI.
- **Application cache home (`f04`):** `src/metabrowser/home.py` provides
  `application_cache()` (`$METABROWSER_CACHE_DIR`, `$XDG_CACHE_HOME/metabrowser`, or
  `~/.cache/metabrowser`), `ensure_private_directory`, and `write_private_file_atomic`.
  `src/metabrowser/cache/maintenance_protection.py` already recognizes peer cache areas
  (`"plugins"`) beside `sources`, `repos`, and `staging`.
- **Playground typography engine:** `devtools/design_playground/` provides the live
  Starlette workbench over Metabrowser’s production routes and renderers; Phase 3
  expands it with the full 9-rung weight vocabulary, H1–H6 heading layer controls,
  measured `opsz 16` font profiles/harmony matrix, and `fontset_registry()` round-trip.

## Design

### Approach

Every font configuration is a **`.fontset.yml`** (or `.fontset.json`) document validated
against one Pydantic + SoftSchema contract (`metabrowser.fonts:Fontset/v1`).

There are only **two** delivery modes:

- **`system`** (`system.fontset.yml`): Platform stacks (`-apple-system`, `ui-serif` /
  `New York` / `Georgia`, `ui-monospace` / `SF Mono` / `Menlo`). Always available
  zero-network and serves as the fallback before any webfont fontset is pulled.
- **`cached`** (`kpress.fontset.yml`, `public.fontset.yml`, `hanken.fontset.yml`,
  `hyperlegible.fontset.yml`, `noto.fontset.yml`, `plex.fontset.yml`, and any custom
  `<name>.fontset.yml`): Declares font sources (Google Fonts CSS2 URLs and/or direct CDN
  `.woff2` URLs). Pulling downloads the `.woff2` files once into
  `application_cache() / "fonts/blobs/<sha256>.woff2"` and makes the fontset immediately
  available in the Settings `Fontset` chooser — completely offline thereafter.

Because `KPress` (`kpress.fontset.yml`) goes through the exact same `cached` path as
`Public`, `Hanken`, `Hyperlegible`, `Noto`, and `Plex`, Metabrowser maintains **one**
font-loading pipeline rather than a bundled-vs-downloaded split.
Each cached fontset emits `@font-face` family names preserving the real typeface name
with a clean provenance suffix (e.g., `"Source Sans 3 (mb cache)"`,
`"Google Sans Code (mb cache)"`, `"Atkinson Hyperlegible Next (mb cache)"`, and
`"(mb cache, sidebar)"` / `"(mb cache, <role> override)"` for sidebar and glyph-override
aliases) bridged into `--font-sans`, `--font-mono`, and KPress’s `--kpress-host-font-*`
hooks, preventing collisions with KPress’s bundled faces or local Font Book installs.

### Composable Schema Architecture (`FontsetSpec` → `Fontset/v1` → Future `Theme/v1`)

Split the Pydantic models into two layers so future full themes compose on top cleanly:

1. **`FontsetSpec` (reusable typography payload, `$defs.FontsetSpec` in JSON Schema):**
   - `delivery`: `"system" | "cached"`
   - `roles`: `sans`, `serif`, `mono` — each with `family`, `fallback`,
     `variable_weight`, optional `size_adjust` (validated percentage such as `"103.4%"`
     emitted directly onto `@font-face` to optically balance uppercase `A` and lowercase
     `s` heights across serif and monospace against the fixed sans anchor), optional
     `stretch` (validated percentage such as `"115%"` for `wdth`-axis variable fonts),
     optional `feature_settings` (strictly validated OpenType feature tag assignments
     such as `'"ss01" 1'`, e.g., Google Sans Code’s single-story `g` stylistic set,
     baked directly into `@font-face` so every surface inherits it by construction),
     either `google_css` (+ optional `subsets`, default `[latin]`) or direct `faces[]`
     (`url`, `weight`, `style`, optional `unicode_range`, `license`), and optional
     `overrides[]` (`FontGlyphOverrideSpec`: `family`, `unicode_range`, optional
     `size_adjust`, `stretch`, `feature_settings`, and `google_css` or `faces[]` —
     enabling clean `unicode-range` + `size-adjust` donor substitution such as replacing
     Atkinson Hyperlegible Next’s reverse-slashed `0` with optically matched `Noto Sans`
     `U+0030-0039` at `93.6%` without binary font forking).
     No manual `sha256` fields.
   - `metrics`: `sans_ex_height`, `sans_char_advance`, `serif_char_advance` (measured at
     `opsz 16`, weight `400` — automatically drives `--font-sans-ex-height` and
     `--doc-char-advance`).
   - `sizes`: UI and document type-scale knobs (`body_px`, `nav_px`, `ui_small_px`,
     `label_caps_scale`, `page_title_px`, `doc_body_px`, `prose_line_height`,
     `mono_block_px`, `inline_code_scale`, `code_block_scale`; `label_caps_scale`
     defaults to `1.0` and drives `--label-caps-scale` so `--label-font-size` normalizes
     all-caps weighted labels — nav tabs, section bars, table headers, and KPress
     eyebrow titles — to uniform visual cap height across sans faces;
     `prose_line_height` defaults to `1.5` and binds `--kpress-line-height-normal`
     across `.kpress` and prose surfaces so taller x-height faces and wrapped inline
     `<code>` boxes keep clean vertical clearance).
   - `weights`: Unified 9-rung Metabrowser + KPress numeric weight vocabulary
     (`100–900`): `sans_light` (KPress TOC sub-levels), `sans_regular` (UI and
     `.chrome-prose`), `sans_medium` (chips, ages, TOC level 1, H3/H4 default),
     `sans_bold` (titles, badges, `.git-ref`, counts, `th`), `prose_regular`,
     `prose_headings`, `prose_bold`, `mono_regular`, `mono_bold`. Non-baseline curated
     fontsets calibrate regular weights against the fixed sans anchor’s stem width (and
     ink density for variable serifs) after `size_adjust` scaling, then apply uniform
     emboldening stem ratios (`0.90×` light, `1.00×` regular, `1.22×` medium, `1.58×`
     bold) across variable roles while snapping static-weight faces cleanly.
   - `headings`: Optional per-level KPress document heading layers (`h1`–`h6`, matching
     all six levels in KPress’s `document.css` without altering TOC/section-label
     `--kpress-caps-*` eyebrows): `face` (`"prose" | "sans"`), `size` (ratio to
     `doc_body_px`, defaulting to a smooth step-down `1.68`, `1.38`, `1.18`, `1.08`,
     `1.00`, `1.00`), `weight` (`int | null`, `null` links to its default rung), `style`
     (`"auto" | "normal" | "italic"` — where `"auto"` renders italic in serif prose mode
     when `face: prose` and upright under `data-prose-font="sans"`, `face: sans`, or
     `.chrome-prose`, defaulting to an alternating roman/italic pattern across H1–H6),
     `caps` (`"normal" | "small-caps" | "all-small-caps" | "uppercase"` — disabled /
     `normal` on all headers by default, customizable per theme), `letter_spacing`
     (`str | null`, defaulting to `"0em"`), and optional `line_height` (`float | null`).
   - `features`: `numerals` (`"tabular" | "proportional"`), `mono_ligatures` (`bool`).
2. **`Fontset` document (`metabrowser.fonts:Fontset/v1`):**
   - Standalone `.fontset.yml` / `.fontset.json` adding `softschema`, `id`
     (`^[a-z0-9][a-z0-9-]{0,31}$`), `label`, `description`, and all `FontsetSpec`
     fields.
3. **Future `Theme` composition (`metabrowser.themes:Theme/v1`, deferred):**
   - A future `*.theme.yml` composes `fontset: <id> | FontsetSpec` alongside future
     `colors: <id> | ColorSchemeSpec` and `chrome: ChromeSpec`, reusing `FontsetSpec`
     verbatim without migrating any `.fontset.yml` file.

#### Illustrative Example: `noto.fontset.yml`

```yaml
softschema:
  contract: metabrowser.fonts:Fontset/v1

id: noto
label: Noto
description: Noto Sans, Noto Serif, and Google Sans Code (ss01 single-story g, variable fonts cached locally).
delivery: cached

roles:
  sans:
    family: Noto Sans
    fallback: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif
    variable_weight: true
    google_css: "https://fonts.googleapis.com/css2?family=Noto+Sans:ital,wght@0,200..900;1,300..800&display=swap"
    subsets: [latin]
  serif:
    family: Noto Serif
    fallback: ui-serif, "New York", Georgia, "Times New Roman", serif
    variable_weight: true
    google_css: "https://fonts.googleapis.com/css2?family=Noto+Serif:ital,wght@0,300..800;1,300..700&display=swap"
    subsets: [latin]
  mono:
    family: Google Sans Code
    fallback: ui-monospace, "SF Mono", Menlo, Monaco, Consolas, monospace
    variable_weight: true
    # Google Fonts CSS2 preserves OpenType stylistic set ss01 (single-story 'g' in both
    # upright and true italic); Fontsource subsets strip ss01.
    feature_settings: '"ss01" 1'
    google_css: "https://fonts.googleapis.com/css2?family=Google+Sans+Code:ital,wght@0,300..800;1,300..800&display=swap"
    subsets: [latin]

metrics:
  sans_ex_height: 0.536
  sans_char_advance: 0.487
  serif_char_advance: 0.500

sizes:
  body_px: 14
  nav_px: 13
  ui_small_px: 12
  doc_body_px: 15
  prose_line_height: 1.60
  mono_block_px: 12
  inline_code_scale: 0.92
  code_block_scale: 0.86

weights:
  sans_light: 370
  sans_regular: 400
  sans_medium: 520
  sans_bold: 670
  prose_regular: 400
  prose_headings: 410
  prose_bold: 660
  mono_regular: 430
  mono_bold: 660

headings:
  h1: { face: prose, size: 1.68, weight: null, style: normal, caps: normal, letter_spacing: "0em" }
  h2: { face: prose, size: 1.38, weight: null, style: auto, caps: normal, letter_spacing: "0em" }
  h3: { face: sans, size: 1.18, weight: null, style: normal, caps: normal, letter_spacing: "0em" }
  h4: { face: sans, size: 1.08, weight: null, style: italic, caps: normal, letter_spacing: "0em" }
  h5: { face: prose, size: 1.00, weight: null, style: normal, caps: normal, letter_spacing: "0em" }
  h6: { face: prose, size: 1.00, weight: null, style: italic, caps: normal, letter_spacing: "0em" }

features:
  numerals: tabular
  mono_ligatures: false
```

### Seven Curated Built-In Font Themes (Unchanged Default, Ordered Menu)

All seven curated fontsets live in `src/metabrowser/data/fontsets/builtin/`, appear in
the `Fontset` chooser in the order below (`KPress`, `Hyperlegible`, `Noto`, `Public`,
`Hanken`, `Plex`, `System`), and are validated by the exact same
`metabrowser.fonts:Fontset/v1` contract:

| ID | Label | Default? | Delivery | Typefaces & Role Tuning |
| --- | --- | --- | --- | --- |
| `kpress` | `KPress` | **Yes (unchanged default)** | `cached` | `Source Sans 3` (VF) + `PT Serif` + platform monospace; preserves Metabrowser’s exact KPress default weights (`410 / 400 / 500 / 700`, `400 / 400 / 650`, `400 / 700`), sizes, and heading rules so default behavior is unchanged. |
| `hyperlegible` | `Hyperlegible` | Menu option | `cached` | `Atkinson Hyperlegible Next` (VF, with `Noto Sans` `U+0030-0039` `size-adjust: 93.6%` numeral override replacing its reverse-slashed `0` while keeping uniform `tnum` digits and narrow punctuation) + `Gelasio` (VF) + `Google Sans Code` (VF + true italic, `ss01` single-story `g`); tuned weights and alternating roman/italic `H1`–`H6` ladder. |
| `noto` | `Noto` | Menu option | `cached` | `Noto Sans` (VF) + `Noto Serif` (VF) + `Google Sans Code` (VF + true italic, `feature_settings: '"ss01" 1'` single-story `g`); tuned weights (`370 / 400 / 520 / 670`, `400 / 410 / 660`, `400 / 650`) and smooth alternating roman/italic `H1`–`H6` ladder (`caps: normal`). |
| `public` | `Public` | Menu option | `cached` | `Public Sans` (VF, with `Noto Sans` `U+0030-0039` `size-adjust: 101.3%` numeral override tightening its oversized `0.700em` tabular digits from `3.80em` to `3.20em` with an unslashed `0` and `0.000` bold shift) + `Gelasio` (VF, `8.3°` italic slant matching `Public Sans`’s `8.1°` within `Δ0.2°` and keeping distinct serifs from `Noto`) + `Google Sans Code` (VF + true italic, native two-story `g` matching `Public Sans`); tuned weights and alternating roman/italic `H1`–`H6` ladder. |
| `hanken` | `Hanken` | Menu option | `cached` | `Hanken Grotesk` (VF, native clean `3.04em` tabular digits with `0.000` bold shift) + `Charis SIL` (400 / 700, Transitional Charter geometry matching `Hanken Grotesk`’s `0.464` set width and `0.707` x/cap ratio) + `Google Sans Code` (VF + true italic, native two-story `g` matching `Hanken Grotesk`); tuned weights and alternating roman/italic `H1`–`H6` ladder. |
| `plex` | `Plex` | Menu option | `cached` | `IBM Plex Sans` (VF `200..700`, native `3.27em` tabular digits with `0.000` bold shift) + `IBM Plex Serif` (`400 / 500 / 600 / 700` + true italic) + `IBM Plex Mono` (`400 / 500 / 600 / 700` + true italic); complete self-consistent IBM Plex superfamily sharing identical `0.516` x-height, `0.698` cap-height, and `2a/2g` anatomy across all three roles. |
| `system` | `System` | Fallback | `system` | Platform stacks (`-apple-system`, `ui-serif` / `New York` / `Georgia`, `ui-monospace` / `SF Mono` / `Menlo`); zero network, preserves exact System behavior. |

Because JSON is a subset of YAML 1.2, any `.fontset.json` with the same keys parses and
validates identically.

### Local Font Cache (`application_cache() / "fonts"`)

Register `FONTS: Final = "fonts"` in `src/metabrowser/cache/paths.py`, add it alongside
`"plugins"` in `src/metabrowser/cache/maintenance_protection.py`, and include it in
`_AREAS` / `_TOP_LEVEL` in `src/metabrowser/cli/cache_maintenance.py` (with `--fonts`
exposed via `src/metabrowser/cli/commands/cache_cmd.py`). Keep `fonts/cache.py`
independent of `metabrowser.cache.*` imports so plain local browsing never loads
repository-cache modules (`tests/test_cache_layout.py` and
`docs/project/architecture/arch-storage-and-data-flow.md`), and fail open to packaged
built-in defaults without creating or mutating an uninitialized or unverifiable
`METABROWSER_CACHE_DIR`.

**Zero hash ceremony in `.fontset.yml`, automatic content-addressed blobs on disk:**
authors never write or maintain hashes in `.fontset.yml`. When `metab font pull`
downloads a `.woff2`, it computes the digest internally, stores the file under
`fonts/blobs/<sha256>.woff2`, materializes an editable copy of the definition at
`fonts/installed/<id>.fontset.yml`, and records the resolved blob mapping and source
digest in `fonts/manifests/<id>.yml`:

```text
<application_cache()>/
  fonts/
    blobs/
      <64-hex-sha256>.woff2       # immutable, content-addressed, deduplicated, owner-only (0600)
    installed/
      <id>.fontset.yml            # editable fontset YAML (overrides packaged builtin/<id>.fontset.yml)
    manifests/
      <id>.yml                    # resolved blobs (role, weight, style, unicode_range, sha256) + sources_digest
```

Benefits of automatic internal content-addressed blobs with hash-free `.fontset.yml`:

- **Zero authoring ceremony:** `.fontset.yml` files list only URLs and typography
  settings — no manual `sha256` fields or lock commands.
- **Deduplication and immutable HTTP caching:** Multiple fontsets or tuned weight
  presets sharing a typeface store one `.woff2` blob on disk and serve from immutable
  `/api/fonts/blobs/<sha256>.woff2` URLs.
- **Clean removal and reset:** `metab font remove <id>` deletes
  `fonts/manifests/<id>.yml` and `fonts/installed/<id>.fontset.yml` and sweeps any blob
  in `fonts/blobs/` no longer referenced by a remaining manifest;
  `metab font pull <id> --reset` restores a curated built-in’s editable file in
  `fonts/installed/` back to its stock packaged definition.
- **Practical transport and format safety:** HTTPS-only fetches, allowlisted public font
  origins (`fonts.googleapis.com`, `fonts.gstatic.com`, `cdn.jsdelivr.net`, plus
  loopback in tests), off-allowlist redirect rejection, `wOF2` magic-byte check,
  per-file byte limit (`MAX_FONT_FILE_BYTES`), atomic staging (`staging/` → rename),
  owner-only permissions, and same-origin serving (`font/woff2`,
  `X-Content-Type-Options: nosniff`).

#### Live-Editable Cache Files and Reload Semantics

Editing any cached `.fontset.yml` in `application_cache() / "fonts/installed/"` (for
example, tuning `weights.sans_medium` or `weights.prose_headings` in
`~/.cache/metabrowser/fonts/installed/noto.fontset.yml`) requires **no server restart**:

1. **Precedence and materialization:** `registry.py` always resolves
   `fonts/installed/<id>.fontset.yml` (or `.fontset.json`) ahead of packaged
   `builtin/<id>.fontset.yml`. Pulling a curated fontset writes its editable YAML into
   `fonts/installed/<id>.fontset.yml` if absent (preserving existing user edits on
   re-pull unless `--reset` is passed).
2. **Instant recompile on reload for token/weight/size/heading edits:** On every shell
   page load and `/api/fonts/*` request, `registry.py` checks `(mtime_ns, size)` on
   `fonts/installed/` (re-parsing only when a file changed) and computes the CSS
   cache-buster `?v=<etag>` from the SHA-256 of `(definition_bytes, manifest_bytes)`.
   Changing any weight, size, heading layer, `feature_settings`, `stretch`, or feature
   toggle produces a new `?v=<etag>` immediately — reloading the browser fetches the
   recompiled `/api/fonts/fontsets/<id>.css?v=<new-etag>` in `<1 ms` against the
   existing local `.woff2` blobs with zero network traffic.
3. **Automatic re-pull on reload for source URL edits:** Each manifest records
   `sources_digest` (the normalized hash of all role `google_css`, `subsets`, and
   `faces[].url` entries).
   If an edited `fonts/installed/<id>.fontset.yml` changes any font URL or subset,
   `registry.py` marks the fontset `stale`; reloading the page (or running
   `metab font pull <id>`) triggers a single-flight re-pull of only the changed `.woff2`
   files into `fonts/blobs/<sha256>.woff2`, atomically updates
   `fonts/manifests/<id>.yml`, sweeps unreferenced blobs, and serves the updated faces.
4. **Safe fallback on edit typos:** If an edited YAML file fails schema validation, the
   server never crashes: it logs a structured warning, exposes the field-level error in
   `GET /api/fonts/fontsets` and `metab font validate`, and falls back to the last valid
   compiled CSS (or `System`) until the file is fixed and reloaded.

#### Reliable Download From Google Fonts and CDNs

1. **Google Fonts CSS2 (`google_css`):** Fetches the stylesheet with a modern Chromium
   `User-Agent` (so Google Fonts returns variable `.woff2` rather than legacy `.ttf`),
   parses `@font-face` blocks filtered by `subsets` (default `[latin]`), downloads each
   `fonts.gstatic.com/*.woff2` file with bounded retries, verifies `wOF2` magic + byte
   limit, writes atomically into `fonts/blobs/<sha256>.woff2`, and commits
   `fonts/manifests/<id>.yml`.
2. **Direct CDN `.woff2` (`faces`):** Downloads each listed `.woff2` URL directly with
   the same host allowlist, `wOF2` check, byte cap, and atomic blob + manifest commit.
3. **Single-flight locking:** Concurrent pulls for the same fontset coalesce behind a
   per-fontset cache lock (`src/metabrowser/cache/locks.py`).
4. **Menu availability and offline behavior:**
   - **System** is always available in the Settings `Fontset` chooser.
   - **Curated built-in fontsets (`kpress`, `public`, `hanken`, `hyperlegible`, `noto`,
     `plex`)** appear in the Settings `Fontset` chooser immediately in that menu order
     (followed by `system`); once pulled (via `metab font pull` or a previous session),
     switching is instant and offline.
     If selected before pulling, the browser calls `POST /api/fonts/fontsets/{id}/pull`
     (remaining legible in fallback faces with a quiet retry notice if offline).
   - **Custom `.fontset.yml` / `.fontset.json` files** pulled via
     `metab font pull ./custom.fontset.yml` (or saved from the Playground) appear
     automatically in the Settings menu once cached.

### `metab font` CLI Subcommands

| Command | Behavior |
| --- | --- |
| `metab font list [--json]` | List curated built-in and cached custom fontsets with status (`system`, `cached`, `stale`, `not cached`, `invalid`), `[edited]` indicator when overridden in `fonts/installed/`, editable cache path, disk size, and active face summary. |
| `metab font pull <id-or-path> [--all] [--force] [--reset]` | Download `.woff2` faces into `application_cache() / "fonts/blobs/"`, materialize `fonts/installed/<id>.fontset.yml` (preserving existing edits unless `--reset` is passed), and write `fonts/manifests/<id>.yml`. Accepts a curated ID (`kpress`, `public`, `hanken`, `hyperlegible`, `noto`, `plex`), `--all` for all curated fontsets, or a local `.fontset.yml` / `.fontset.json` path. |
| `metab font validate <path>` | Validate a `.fontset.yml` or `.fontset.json` file against `metabrowser.fonts:Fontset/v1` and print field-level diagnostics. |
| `metab font remove <id>` | Remove a fontset’s manifest (and installed custom definition) and sweep unreferenced `.woff2` blobs. |

`metab cache list` also reports `fonts/` disk usage, and `metab cache clean --fonts`
reclaims cached font blobs safely.

### Setup, Installation, and First-Run Provisioning

Making `KPress`, `Public`, `Hanken`, `Hyperlegible`, `Noto`, and `Plex` downloaded
fontsets requires every install and setup flow to populate
`application_cache() / "fonts"` smoothly without blocking offline use or issuing
surprise network requests when `--offline` / `METABROWSER_OFFLINE=1` is set:

1. **Standalone CLI install (`docs/guide-installation.md`, `docs/reference-cli.md`):**
   - Document `metab font pull --all` right after `uv tool install` in the installation
     quickstart (alongside `metab doctor`).
   - Do **not** auto-pull from the network on plain `metab serve` startup so local
     browsing preserves strict cache isolation and offline predictability: uncached
     `KPress` stays visually identical offline via KPress’s bundled same-origin
     `Source Sans 3` + `PT Serif` fallback, and selecting an uncached curated fontset
     from the Settings `Fontset` chooser pulls it on demand (refused cleanly under
     `--offline` / `METABROWSER_OFFLINE=1`).
2. **Diagnostics (`src/metabrowser/cli/doctor.py`):**
   - Add a `fonts` check row to `metab doctor` and `metab doctor --json` reporting
     cached vs uncached curated fontsets and total font-cache size (`ok` when cleanly
     uncached offline so offline setup stays green; `warning` on invalid YAML, stale
     URLs, uncached custom fontsets, or unresolvable cache root), with
     `metab font pull --all` as the copyable remedy.
3. **Native macOS app setup & CLI pairing (`apps/macos/`):**
   - Whenever the macOS app adopts a `metab` runtime (including steady-state launches
     with a verified saved runtime and after in-place upgrades), invoke
     `metab font pull --all` asynchronously in the background via
     `apps/macos/Sources/ShellCore/Setup/FontWarmup.swift` (idempotent and instant once
     cached, cancelled cleanly on app quit, and silently skipped offline).
   - Surface the new `metab doctor --json` `fonts` row in `Help > Check Setup…`
     (`apps/macos/Sources/ShellCore/Setup/DoctorReport.swift` and
     `apps/macos/Sources/Metabrowser/CheckSetupPane.swift`) so macOS users see
     font-cache status.
   - Declare the `metab font pull --all` invocation in `apps/macos/metab-contract.toml`
     (checked by `devtools/check_app_contract.py` and `tests/golden/app-contract.txt`)
     so the macOS app and CLI contract stay locked together.
4. **Source checkout (`Makefile` and `docs/dev-workflow.md`):**
   - Provide a `make fonts-pull` target (`metab font pull --all`) so development
     checkouts can warm curated fontsets in one command.

### Runtime CSS Compilation and Shell Integration

1. **Deterministic CSS compiler (`src/metabrowser/fonts/css.py`):** Compiles any
   validated `Fontset` + its local `fonts/manifests/<id>.yml` into
   `/api/fonts/fontsets/<id>.css?v=<etag>`:
   - `@font-face` rules pointing strictly to same-origin
     `/api/fonts/blobs/<sha256>.woff2` using original typeface names with a clean cache
     provenance suffix (`"<Family> (mb cache)"`, e.g., `"Source Sans 3 (mb cache)"`,
     `"Google Sans Code (mb cache)"`, disambiguated with role if two roles share a
     family), `font-feature-settings` baked directly into `@font-face`, prepended
     `unicode-range` + `size-adjust` override aliases
     (`"<Family> (mb cache, <role> override)"`), and `font-display: optional` sidebar
     aliases (`"<Family> (mb cache, sidebar)"`) pointing to the same local sans blobs.
   - `html[data-app-font="<id>"]` setting `--font-sans`, `--font-sans-ex-height`,
     `--prose-sans-font`, `--app-mono`, `--font-mono`, `--kpress-host-font-*`,
     `--doc-char-advance` / `--sans-char-advance`, per-role OpenType
     `font-feature-settings` (composed cleanly with `mono_ligatures`, e.g.,
     `'"ss01" 1'`) and optional `font-stretch`, UI and document sizes
     (`--body-font-size`, `--nav-font-size`, `--ui-small-font-size`,
     `--page-title-font-size` when `sizes.page_title_px` is set,
     `--document-body-font-size`, `--mono-block-font-size`, `--inline-code-scale`,
     `--code-block-scale`), weights (`--weight-normal`, `--weight-medium`,
     `--weight-bold`, `--mb-sans-light-weight`, `--mb-prose-body-weight`,
     `--mb-prose-heading-weight`, `--mb-prose-bold-weight`, `--mb-mono-body-weight`,
     `--mb-mono-bold-weight`), and `--tabular-numerals`.
   - `html[data-app-font="<id>"][data-prose-font="sans"]` overriding
     `--kpress-host-font-prose` and `--doc-char-advance` to the active sans face so
     Reading Font = Sans always wins regardless of stylesheet order, and
     `html[data-app-font="<id>"] .kpress` bridging
     `--kpress-font-weight-sans-light/regular/medium/bold`,
     `--_kpress-font-weight-prose`, prose bold (`--mb-prose-bold-weight`), prose
     headings (`--mb-prose-heading-weight`), and optional H1–H6 heading layer rules
     (keeping `.chrome-prose .kpress` isolated to UI Sans weights/style, keeping inline
     `code` inside styled headings upright and literal-case, and honoring `style: auto`
     under `[data-prose-font="sans"]`).
2. **Unify `KPress`, preserve zero-CLS sidebar loading, and admit untrusted CSP
   (`src/metabrowser/static/styles.css`, `src/metabrowser/server.py`,
   `src/metabrowser/capabilities.py`):**
   - Emit per-fontset `"<Family> (mb cache, sidebar)"` (`font-display: optional`,
     falling straight back to `var(--app-sans-system)`) in `compile_fontset_css()` for
     every cached fontset (plus any `sans` glyph overrides), while keeping KPress’s
     `css/style-tokens.css` linked (for non-font KPress layout tokens and offline KPress
     fallback) and keeping the optional-display `"Metabrowser Sidebar Sans"` `FontFace`
     alias registered in `<head>` for uncached offline `KPress` so late font arrival
     produces zero sidebar layout shift.
   - Render `#app-font-select` inside
     `<label class="menu-row" for="app-font-select">Fontset ...` so the chooser clearly
     reads as a whole-fontset picker, followed immediately by a muted three-line summary
     (`#app-font-details`) naming the active Sans, Serif, and Mono families and
     summarizing role customizations (glyph overrides, OpenType features, stretch, or
     edited weights); link
     `<link rel="stylesheet" id="app-fontset-css" href="/api/fonts/fontsets/<id>.css?v=<etag>">`
     in `<head>` after `styles.css` and swap its `href` in place from on-demand
     `src/metabrowser/static/fontset-switch.js` (loaded via `shell-tools` and
     `settings-menu`, sending `Content-Type: application/json` on `POST .../pull` to
     satisfy `_HostValidationMiddleware`).
   - Admit `{origin}/api/fonts/fontsets/` in `capabilities.untrusted_shell_csp`
     `style-src` so compiled fontset CSS loads cleanly on untrusted pages, GitHub
     mirrors, and PDF previews without widening `style-src` to `'self'`.
3. **KPress host-font hooks (`src/metabrowser/kpress_adapter.py`):** KPress already
   honors `--kpress-host-font-*` and `--kpress-host-font-size-base` through CSS custom
   properties; cached fontsets bind those host tokens directly to `/api/fonts/blobs/*`
   while uncached offline `KPress` seamlessly falls back to KPress’s bundled same-origin
   `Source Sans 3` + `PT Serif` faces without requiring a `kpress_adapter.py` mode
   break.
4. **Native macOS app seam (`apps/macos/` and
   `src/metabrowser/static/shell-keymap.js`):** Keep `<select id="app-font-select">`,
   `html[data-app-font="<id>"]`, and the `metabrowser.interfaceFont` cookie contract
   intact (`"kpress"` / `"system"` on the native bridge) so `shell-keymap.js` and
   `WKWebView` work seamlessly across all fontsets (`KPress`, `Hyperlegible`, `Noto`,
   `System`, custom); SwiftUI chrome keeps its existing `usesSystemFont`
   (`font === "system"`) seam until an optional CoreText follow-up.

### End-to-End Migration Map (Legacy → Fontset System)

Every hardcoded font surface in the repository migrates cleanly to the fontset system:

| Surface / File | Current Hardcoded Coupling | Migrated Fontset Behavior |
| --- | --- | --- |
| `src/metabrowser/server.py` & `capabilities.py` | `_FONT_SETS`, `_DEFAULT_FONT_SET`, `_THEME_BOOTSTRAP_SCRIPT`, untrusted `style-src` without `/api/fonts/fontsets/` | Remove `_FONT_SETS`; render labeled `Fontset` `#app-font-select` options, bootstrap allowed IDs (defaulting to `"kpress"`), and `<link id="app-fontset-css">` dynamically from `shell_font_bootstrap()`. Mount `*FONT_ROUTES`, keep offline KPress `Metabrowser Sidebar Sans` alias, and admit `{origin}/api/fonts/fontsets/` in `untrusted_shell_csp`. |
| `src/metabrowser/static/styles.css` | Hardcoded `html:not([data-app-font="system"]) .tree-pane` sidebar override | Remove hardcoded sidebar override so compiled `/api/fonts/fontsets/<id>.css` owns per-fontset tokens and optional-display sidebar stacks uniformly while `:root` preserves safe offline fallback tokens. |
| `src/metabrowser/static/fontset-switch.js` & `app.js` | `app.js` sets `data-app-font` and cookie eagerly | Move switcher into strict-typed on-demand `fontset-switch.js` (loaded via `shell-tools` / `settings-menu`); swap `<link id="app-fontset-css">` `href` in place and `POST /api/fonts/fontsets/{id}/pull` (`Content-Type: application/json`) when uncached or stale. |
| `src/metabrowser/cache/paths.py`, `maintenance_protection.py`, `cli/cache_maintenance.py`, `cli/commands/cache_cmd.py` | Knows `plugins`, `sources`, `repos`, `staging` | Register `FONTS = "fonts"` in `paths.py`, `maintenance_protection.py`, and `cache_maintenance.py` `_AREAS`/`_TOP_LEVEL`; expose `--fonts` in `cache_cmd.py` and keep `fonts/cache.py` free of `metabrowser.cache.*` imports (`arch-storage-and-data-flow.md`, `tests/test_cache_layout.py`). |
| `src/metabrowser/cli/{app,doctor,cache_cli,fonts}.py` & `cli/commands/font_cmd.py` | No `metab font` command; no `fonts` doctor or cache row | Lazily register `metab font {list,show,pull,validate,remove}` via `font_cmd.py`, add `fonts` row in `metab doctor [--json]`, and add `fonts/` reporting + `--fonts` clean in `metab cache {list,clean}`. |
| `apps/macos/` & `apps/macos/metab-contract.toml` | No font provisioning on runtime adoption | Trigger async `metab font pull --all` via `FontWarmup.swift` on runtime adoption / verified saved-runtime launch (cancelled on quit); render `fonts` doctor row in `Help > Check Setup…`; lock contract in `apps/macos/metab-contract.toml`. |
| `tests/test_short_commit.py`, `test_browser_recent_ui.py`, `test_design_vocabulary.py`, `test_prose_faces_chrome.py`, `tests/dom/text-icons-chrome.mjs` | Inspect `server._FONT_SETS`, `html[data-app-font="system"]`, `Metabrowser Sidebar Sans`, and only `["clean", "system"]` | Assert against `fontset_registry()`, compiled `/api/fonts/fontsets/<id>.css`, and all four curated fontsets (`kpress`, `hyperlegible`, `noto`, `system`). |
| `devtools/design_playground/` | Hardcoded `PRESETS` list | Read curated + installed `.fontset.yml` files from `fontset_registry()`, edit live with `modified` + `↺` Revert, and round-trip via `Copy .fontset.yml`, `Import`, and `Save & Pull Preset`. |

### Components

- `src/metabrowser/fonts/schema.py` — Pydantic `FontsetSpec` (composable) + `Fontset`
  (`metabrowser.fonts:Fontset/v1`) + SoftSchema `compile_model` and YAML/JSON loader.
- `src/metabrowser/fonts/downloader.py` — HTTPS allowlisted fetcher for Google Fonts
  CSS2 (Chromium UA + subset filter) and direct CDN `.woff2` files (`wOF2` check + byte
  cap + retries).
- `src/metabrowser/fonts/cache.py` — Content-addressed blob store
  (`fonts/blobs/<sha256>.woff2`) + per-fontset manifests (`fonts/manifests/<id>.yml`),
  single-flight locks, atomic staging, `pull()`, `remove()` + unreferenced-blob sweep,
  `status()`.
- `src/metabrowser/fonts/registry.py` — Merges curated built-ins
  (`src/metabrowser/data/fontsets/builtin/{kpress,hyperlegible,noto,public,hanken,plex,system}.fontset.yml`)
  with cached custom fontsets.
- `src/metabrowser/fonts/css.py` — Deterministic `@font-face` + Metabrowser/KPress token
  CSS compiler.
- `src/metabrowser/cli/fonts.py` — `metab font {list,pull,validate,remove}` subcommands.
- `src/metabrowser/server.py` and `src/metabrowser/static/app.js` — `/api/fonts/*`
  routes, dynamic Settings menu, pre-paint `<link>`, and pull-on-select.
- `devtools/design_playground/` — Loads `.fontset.yml` presets, exports
  `Copy .fontset.yml` / `Copy JSON`, imports YAML/JSON, and saves+pulls presets directly
  into the cache.

### API Changes

All routes receive Parity Registry rows
(`docs/project/architecture/arch-parity-registry.md`), route map entries
(`docs/project/architecture/arch-views-models-routes.md`), and `metab api` golden
transcripts:

| Route | Method | Description |
| --- | --- | --- |
| `/api/fonts/fontsets` | `GET` | List all curated and cached custom fontsets with status (`system`, `cached`, `stale`, `not_cached`, `invalid`), optional validation `errors`, cached byte size, and validated `Fontset` metadata. |
| `/api/fonts/fontsets/{id}/pull` | `POST` | Pull `.woff2` blobs for fontset `{id}` into `application_cache() / "fonts/blobs/"` (idempotent; requires `Content-Type: application/json`, returns `503` when `--offline` / `METABROWSER_OFFLINE=1`). Returns `{pulled, fontset}`. |
| `/api/fonts/fontsets/{id}.css` | `GET` | Compiled `@font-face` + Metabrowser/KPress token CSS for fontset `{id}` (stamped `?v=<etag>`, `ETag` / `304 Not Modified` via `http_caching`). |
| `/api/fonts/blobs/{sha256}.woff2` | `GET` | Serve a verified `.woff2` blob from `fonts/blobs/` (strictly validated 64-hex against known manifests, `font/woff2`, `X-Content-Type-Options: nosniff`, immutable cache headers). |

### Playground Round-Trip Workflow

1. **Load any existing fontset from the Fontset menu:** The `Fontset` menu is driven by
   `fontset_registry()`, listing every curated built-in (`KPress`, `Hyperlegible`,
   `Noto`, `Public`, `Hanken`, `System`) and every user-pulled custom fontset, followed
   by quick exploration pairings.
   Selecting a preset loads **every** field into the Playground — faces, sizes, all 9
   weights, H1–H6 headings (face, size ratio, weight, italic, caps, tracking), optical
   scales, numerals, and ligatures — and records it as the active base fontset.
2. **Edit live with dirty-state tracking (`modified` badge and Revert):** Adjusting any
   typeface, weight slider, size/scale slider, H1–H6 heading layer, or feature toggle
   updates all live tabs immediately, displays a `modified` badge beside the Preset
   selector, and offers a one-click `Revert` (`↺`) button back to the loaded base
   values.
3. **`Copy .fontset.yml` (and `Copy JSON`) for the modified version:** Serializes the
   live Playground state into a clean, schema-valid `.fontset.yml` (including Google
   Fonts CSS2 / Fontsource URLs and Chrome `opsz 16` metrics, with zero manual `sha256`
   fields). When modified from a loaded preset (e.g., `noto`), it automatically proposes
   a derived slug and label (`id: noto-custom`, `label: "Noto Custom"`) so saving and
   running `metab font pull ./noto-custom.fontset.yml` never overwrites the base
   fontset; when pristine, it emits the base preset’s exact `id` and `label`.
4. **`Import` and `Save & Pull Preset`:** Paste or load any `.fontset.yml` or
   `.fontset.json` to inspect or tweak it in the Playground, or click
   `Save & Pull Preset` (`POST /playground/api/fontsets`) to validate the live state,
   write the `.fontset.yml`, run `cache.pull()` into
   `application_cache() / "fonts/blobs/"`, and make the modified preset immediately
   selectable in both the Playground and `metab serve`.

## Open Decisions (Tentative Answers)

- **D1 — First-run behavior for `KPress` before first pull:** *Resolved:* Keep `kpress`
  as the default with KPress’s bundled same-origin `Source Sans 3` + `PT Serif` as its
  zero-CLS offline fallback (no surprise outbound pull during `metab serve`); users
  provision the local blob cache via `metab font pull --all`, `make fonts-pull`, macOS
  background `FontWarmup`, or selecting an uncached fontset in Settings.
- **D2 — Menu visibility of uncached curated fontsets:** *Resolved:* Show curated
  built-ins (`KPress`, `Hyperlegible`, `Noto`, `Public`, `Hanken`, `System`) in the
  Settings `Fontset` dropdown immediately (triggering on-demand pull on first click if
  not yet cached), while custom `.fontset.yml` files appear in the menu once pulled via
  `metab font pull <file>` or Playground `Save to App…`.
- **D3 — Default subset filter for `google_css`:** *Tentative:* Default to `[latin]`,
  overridable per role via `subsets: [latin, latin-ext, ...]`.
- **D4 — Native macOS SwiftUI chrome:** *Tentative:* `WKWebView` renders every cached
  fontset immediately via `/api/fonts/*`; native SwiftUI chrome stays on its existing
  `usesSystemFont` seam until an optional CoreText follow-up.

## Implementation Plan

### Phase 1: Composable `.fontset.yml` Schema, Downloader, Cache, and `metab font` CLI

- [x] Add `src/metabrowser/fonts/{__init__,schema,downloader,cache,registry,css}.py`
  with composable `FontsetSpec` and SoftSchema `metabrowser.fonts:Fontset/v1` contract
  supporting both `.fontset.yml` and `.fontset.json`.
- [x] Compile and commit `src/metabrowser/data/fontsets/schemas/fontset-v1.schema.yaml`
  plus schema drift and conformance corpus tests.
- [x] Author curated built-in fontsets
  `src/metabrowser/data/fontsets/builtin/{kpress,hyperlegible,noto,public,hanken,system}.fontset.yml`
  (with measured `opsz 16` metrics, role glyph/numeral `overrides`, and tuned sizes,
  weights, and headings).
- [x] Register `FONTS = "fonts"` in `src/metabrowser/cache/paths.py`,
  `src/metabrowser/cache/maintenance_protection.py`, and
  `src/metabrowser/cli/cache_maintenance.py`; implement Google Fonts CSS2 + direct
  `.woff2` downloading, host allowlist, `wOF2` + byte-cap checks, single-flight locks,
  content-addressed `fonts/blobs/<sha256>.woff2` staging, editable
  `fonts/installed/<id>.fontset.yml` materialization + precedence, `sources_digest`
  staleness detection, reload cache + `?v=<etag>` hashing, safe invalid-YAML fallback,
  and unreferenced-blob sweep.
- [x] Add `src/metabrowser/cli/fonts.py` and `src/metabrowser/cli/commands/font_cmd.py`
  (`metab font list|show|pull|validate|remove` with `--all`, `--force`, `--reset`), add
  the `fonts` diagnostic row to `src/metabrowser/cli/doctor.py`, and integrate `fonts/`
  into `metab cache {list,clean}` (`src/metabrowser/cli/cache_cli.py`,
  `src/metabrowser/cli/commands/cache_cmd.py`).

### Phase 2: Server Routes, Uniform Shell Integration, Setup Provisioning, and Parity

- [x] Register `/api/fonts/fontsets`, `/api/fonts/fontsets/{id}/pull`,
  `/api/fonts/fontsets/{id}.css`, and `/api/fonts/blobs/{sha256}.woff2` in
  `src/metabrowser/fonts/routes.py` and `src/metabrowser/server.py`, and admit
  `{origin}/api/fonts/fontsets/` in `capabilities.untrusted_shell_csp` `style-src`.
- [x] Replace `_FONT_SETS` with `shell_font_bootstrap()`, wire dynamic Settings
  dropdown, `<link id="app-fontset-css">`, and on-demand pull-on-select in
  `src/metabrowser/server.py` and `src/metabrowser/static/fontset-switch.js`.
- [x] Wire background `metab font pull --all` on runtime adoption / verified launch in
  the native macOS app (`apps/macos/Sources/ShellCore/Setup/FontWarmup.swift`,
  `AppDelegate.swift`), display the `fonts` doctor row in `Help > Check Setup…`, record
  `font-pull-all` in `apps/macos/metab-contract.toml`, and update
  `docs/guide-installation.md`, `docs/reference-cli.md`, `docs/design-system.md`, and
  `Makefile`.
- [x] Emit per-fontset `"<Family> (mb cache, sidebar)"` optional-display aliases in
  `css.py` while keeping the offline KPress `"Metabrowser Sidebar Sans"` alias in
  `server.py` for zero-CLS first paint.
- [x] Update Parity Registry, route map, golden transcripts,
  `tests/test_short_commit.py`, `tests/test_browser_recent_ui.py`, and Chrome tests
  (`tests/test_fonts_chrome.py`, `tests/test_prose_faces_chrome.py`,
  `tests/test_files_totals_stable_chrome.py`, `tests/test_pdf_preview_chrome.py`,
  `tests/test_markdown_diagrams_chrome.py`) across `kpress`, `hyperlegible`, `noto`,
  `public`, `hanken`, and `system` (confirming `kpress` remains the unchanged default).

### Phase 3: Design System Playground `.fontset.yml` Round-Trip and Docs

- [x] Drive the Playground `Fontset` menu from `fontset_registry()` (loading every
  field: faces, overrides, sizes, all 9 weights, H1–H6 headings, scales, and features,
  with a live `modified` badge and one-click `Revert` back to the loaded base).
- [x] Add server-validated `Copy .fontset.yml`, `Import YAML…`, `Save to App…`
  (`POST /playground/api/fontsets/{id}`), and `Remove` / `Reset Override`
  (`DELETE /playground/api/fontsets/{id}`) to `devtools/design_playground/`.
- [x] Update `docs/design-system.md` and `docs/reference-cli.md` to document
  `.fontset.yml`, `FontsetSpec` composition, `(mb cache)` `@font-face` naming,
  `metab font`, and the curated `KPress`, `Hyperlegible`, `Noto`, `Public`, `Hanken`,
  `System` fontsets.

## Testing Strategy

- **Schema and composition gates:** SoftSchema drift check (`compile_model(Fontset)`
  matches `fontset-v1.schema.yaml`), `$defs.FontsetSpec` composition test (verifying a
  mock `Theme` model embeds `FontsetSpec` cleanly), YAML and JSON parse-equivalence
  tests, and negative conformance corpus (rejects undeclared fields, invalid slugs,
  non-allowlisted hosts, out-of-range weights/sizes).
- **Downloader, cache, and live-reload tests (loopback mock HTTP server):** Direct
  `.woff2` pull, Google Fonts CSS2 parsing + subset filtering (`/* latin */`), offline
  second-load hit (mock server stopped), `--offline` / `METABROWSER_OFFLINE=1` refusal,
  non-`wOF2` rejection, byte-cap enforcement, off-allowlist redirect rejection,
  concurrent single-flight deduplication, live-edit of weights/headings in
  `fonts/installed/<id>.fontset.yml` producing a new `?v=<etag>` and recompiled CSS on
  reload with zero network calls, live-edit of a font URL detecting `sources_digest`
  staleness and re-pulling into `fonts/blobs/` with orphan sweep, invalid-YAML graceful
  fallback without crashing requests, `metab font pull --reset`, and `metab font remove`
  unreferenced-blob sweep.
- **CLI and route parity:** Golden transcripts for `metab font list`,
  `metab font validate`, and `metab api /api/fonts/fontsets`; `devtools/check_parity.py`
  green.
- **Setup, doctor, and macOS contract tests:** Verify `metab doctor --json` reports
  cached vs uncached curated fontsets, plain local browsing never initializes or mutates
  `application_cache()` (`tests/test_cache_layout.py`), and the macOS app-contract
  golden covers `metab font pull --all`.
- **Real Chrome verification:** Render `kpress`, `hyperlegible`, `noto`, `public`,
  `hanken`, and `system` in headless Chrome (trusted and `--untrusted` CSP profiles)
  confirming zero external network requests, zero CSP violations, sidebar anti-FOUT
  zero-CLS font loading, optical `1ex` monospace invariance, KPress two-weight TOC
  rendering, and zero startup-script budget regressions
  (`devtools.check_startup_scripts`).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
