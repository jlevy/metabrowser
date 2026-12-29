# Feature: Configurable Fontsets (`.fontset.yml`), Uniform Local Font Cache, and `metab font` CLI

**Date:** 2026-12-28 (last updated 2026-12-28)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft (`mb-jhr5`, parent epic `mb-moo3`)

## Overview

Replace Metabrowser’s hardcoded two-entry interface font switch (`clean` and `system`)
with a declarative, composable **Fontset** format (`<name>.fontset.yml`, with
`.fontset.json` equally supported), a **local on-demand font cache** under Metabrowser’s
application cache home, **`metab font` CLI subcommands** to pull and manage fontsets,
and a **lossless round-trip workflow in the Design System Playground**.

To keep Metabrowser consistent end to end, **every webfont fontset — including `Clean`
as well as `Noto` (`Noto Sans` + `Noto Serif` + `Google Sans Code` with `ss01`
single-story `g`) and any future curated or custom `.fontset.yml` — uses the exact same
download-once local cache pipeline.** Only `System` (`system.fontset.yml`) is
platform-native and zero-network.

The typography payload (`FontsetSpec`) is isolated as an independent, composable schema
block so future broader **Themes** (`*.theme.yml`, e.g., combining a fontset with color
schemes or chrome settings) can compose on top of it by reference (`fontset: noto`) or
inline embedding without breaking the fontset contract.

## Goals

- **One uniform pipeline for all webfont fontsets (including `Clean`):** Remove
  special-case bundled-font wiring in `src/metabrowser/server.py` and
  `src/metabrowser/static/styles.css`. `Clean`, `Noto`, and any user-pulled
  `<name>.fontset.yml` share one schema, one local cache store, one CSS compiler, and
  one Settings menu.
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
- **Unchanged default experience, effortless three-theme comparison:** Keep `clean`
  (`clean.fontset.yml`) as the default active fontset with Metabrowser’s exact current
  faces, sizes, weights, and KPress defaults so nothing changes visually by default,
  while exposing **Clean**, **System**, and **Noto** directly in the Settings menu so
  switching to `Noto` and comparing it against `Clean` takes one click.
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
- **Playground typography engine:** `devtools/design_playground/` already exercises the
  unified 9-rung Metabrowser + KPress weight vocabulary, H1–H4 heading layer controls,
  and Chrome `opsz 16` optical measurements.

## Design

### Approach

Every font configuration is a **`.fontset.yml`** (or `.fontset.json`) document validated
against one Pydantic + SoftSchema contract (`metabrowser.fonts:Fontset/v1`).

There are only **two** delivery modes:

- **`system`** (`system.fontset.yml`): Platform stacks (`-apple-system`, `ui-serif` /
  `New York` / `Georgia`, `ui-monospace` / `SF Mono` / `Menlo`). Always available
  zero-network and serves as the fallback before any webfont fontset is pulled.
- **`cached`** (`clean.fontset.yml`, `noto.fontset.yml`, and any custom
  `<name>.fontset.yml`): Declares font sources (Google Fonts CSS2 URLs and/or direct CDN
  `.woff2` URLs). Pulling downloads the `.woff2` files once into
  `application_cache() / "fonts/blobs/<sha256>.woff2"` and makes the fontset immediately
  available in the Settings menu — completely offline thereafter.

Because `Clean` (`clean.fontset.yml`) goes through the exact same `cached` path as
`Noto` (`noto.fontset.yml`), Metabrowser maintains **one** font-loading pipeline rather
than a bundled-vs-downloaded split.
Each cached fontset emits scoped `@font-face` family names (e.g., `"MB-clean-sans"`,
`"MB-noto-serif"`) bridged into `--font-sans`, `--font-mono`, and KPress’s
`--kpress-host-font-*` hooks while suppressing duplicate KPress wheel font loading.

### Composable Schema Architecture (`FontsetSpec` → `Fontset/v1` → Future `Theme/v1`)

Split the Pydantic models into two layers so future full themes compose on top cleanly:

1. **`FontsetSpec` (reusable typography payload, `$defs.FontsetSpec` in JSON Schema):**
   - `delivery`: `"system" | "cached"`
   - `roles`: `sans`, `serif`, `mono` — each with `family`, `fallback`,
     `variable_weight`, optional `stretch` (validated percentage such as `"115%"` for
     `wdth`-axis variable fonts), optional `feature_settings` (strictly validated
     OpenType feature tag assignments such as `'"ss01" 1'`, e.g., Google Sans Code’s
     single-story `g` stylistic set), and either `google_css` (+ optional `subsets`,
     default `[latin]`) or direct `faces[]` (`url`, `weight`, `style`, optional
     `unicode_range`, `license`). No manual `sha256` fields.
   - `metrics`: `sans_ex_height`, `sans_char_advance`, `serif_char_advance` (measured at
     `opsz 16`, weight `400` — automatically drives `--font-sans-ex-height` and
     `--doc-char-advance`).
   - `sizes`: UI and document type-scale knobs (`body_px`, `nav_px`, `ui_small_px`,
     `page_title_px`, `doc_body_px`, `mono_block_px`, `inline_code_scale`,
     `code_block_scale`; optional UI tokens default to Metabrowser’s standard ramp so a
     taller or shorter typeface can compensate cleanly).
   - `weights`: Unified 9-rung Metabrowser + KPress numeric weight vocabulary
     (`100–900`): `sans_light` (KPress TOC sub-levels), `sans_regular` (UI and
     `.chrome-prose`), `sans_medium` (chips, ages, TOC level 1, H3/H4 default),
     `sans_bold` (titles, badges, `.git-ref`, counts, `th`), `prose_regular`,
     `prose_headings`, `prose_bold`, `mono_regular`, `mono_bold`.
   - `headings`: Optional per-level KPress document heading layers (`h1`–`h6`, matching
     all six levels in KPress’s `document.css` without altering TOC/section-label
     `--kpress-caps-*` eyebrows): `face` (`"prose" | "sans"`), `size` (ratio to
     `doc_body_px`, defaulting to a smooth step-down `1.68`, `1.38`, `1.18`, `1.08`,
     `1.00`, `1.00`), `weight` (`int | null`, `null` links to its default rung), `style`
     (`"auto" | "normal" | "italic"`, defaulting to an alternating roman/italic pattern
     across H1–H6: roman, italic, roman, italic, roman, italic), `caps`
     (`"normal" | "small-caps" | "all-small-caps" | "uppercase"` — disabled / `normal`
     on all headers by default, customizable per theme), `letter_spacing` (`str | null`,
     defaulting to `"0em"`), and optional `line_height` (`float | null`).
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
label: Noto Fonts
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
  mono_regular: 400
  mono_bold: 650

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

### Three Curated Built-In Font Themes (Unchanged Defaults)

All three curated fontsets live in `src/metabrowser/data/fontsets/builtin/` and are
validated by the exact same `metabrowser.fonts:Fontset/v1` contract:

| ID | Label | Default? | Delivery | Typefaces & Role Tuning |
| --- | --- | --- | --- | --- |
| `clean` | `Clean` | **Yes (unchanged default)** | `cached` | `Source Sans 3` (VF) + `PT Serif` + platform monospace; preserves Metabrowser’s exact current Clean weights (`410 / 400 / 500 / 700`, `400 / 400 / 650`, `400 / 700`), sizes, and KPress defaults so default behavior is unchanged. |
| `system` | `System` | Fallback | `system` | Platform stacks (`-apple-system`, `ui-serif` / `New York` / `Georgia`, `ui-monospace` / `SF Mono` / `Menlo`); zero network, preserves exact current System behavior. |
| `noto` | `Noto` | Menu option | `cached` | `Noto Sans` (VF) + `Noto Serif` (VF) + `Google Sans Code` (VF + true italic, `feature_settings: '"ss01" 1'` single-story `g`); tuned weights (`370 / 400 / 520 / 670`, `400 / 410 / 660`, `400 / 650`) and smooth alternating roman/italic `H1`–`H6` ladder (`caps: normal`). |

Because JSON is a subset of YAML 1.2, any `.fontset.json` with the same keys parses and
validates identically.

### Local Font Cache (`application_cache() / "fonts"`)

Register `FONTS: Final = "fonts"` in `src/metabrowser/cache/paths.py` and add it
alongside `"plugins"` in `src/metabrowser/cache/maintenance_protection.py`.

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
   - **System** is always available in the Settings menu.
   - **Curated built-in fontsets (`clean`, `noto`)** appear in the Settings menu
     immediately; once pulled (via `metab font pull` or a previous session), switching
     is instant and offline.
     If selected before pulling, the browser calls `POST /api/fonts/fontsets/{id}/pull`
     (remaining legible in fallback faces with a quiet retry notice if offline).
   - **Custom `.fontset.yml` / `.fontset.json` files** pulled via
     `metab font pull ./custom.fontset.yml` (or saved from the Playground) appear
     automatically in the Settings menu once cached.

### `metab font` CLI Subcommands

| Command | Behavior |
| --- | --- |
| `metab font list [--json]` | List curated built-in and cached custom fontsets with status (`system`, `cached`, `stale`, `not cached`, `invalid`), `[edited]` indicator when overridden in `fonts/installed/`, editable cache path, disk size, and active face summary. |
| `metab font pull <id-or-path> [--all] [--force] [--reset]` | Download `.woff2` faces into `application_cache() / "fonts/blobs/"`, materialize `fonts/installed/<id>.fontset.yml` (preserving existing edits unless `--reset` is passed), and write `fonts/manifests/<id>.yml`. Accepts a curated ID (`clean`, `noto`), `--all` for all curated fontsets, or a local `.fontset.yml` / `.fontset.json` path. |
| `metab font validate <path>` | Validate a `.fontset.yml` or `.fontset.json` file against `metabrowser.fonts:Fontset/v1` and print field-level diagnostics. |
| `metab font remove <id>` | Remove a fontset’s manifest (and installed custom definition) and sweep unreferenced `.woff2` blobs. |

`metab cache status` also reports `fonts/` disk usage, and `metab cache clean --fonts`
reclaims cached font blobs safely.

### Setup, Installation, and First-Run Provisioning

Making `Clean` and `Noto` downloaded fontsets requires every install and setup flow to
populate `application_cache() / "fonts"` smoothly without blocking offline use:

1. **Standalone CLI install (`docs/guide-installation.md`, `README.md`):**
   - Document `metab font pull --all` right after `uv tool install` in the installation
     quickstart (alongside `metab doctor`).
   - On first `metab serve` launch (when the active fontset’s cache manifest is absent),
     start a single non-blocking background pull for the default curated fontsets
     (`clean`, `noto`) so users who run `uv tool install` or `uvx metabrowser serve .`
     without running `metab font pull` still get cached fonts automatically while frame
     1 paints immediately in `System` fallback.
2. **Diagnostics (`src/metabrowser/cli/doctor.py`):**
   - Add a `fonts` check row to `metab doctor` and `metab doctor --json` reporting
     cached vs missing curated fontsets and total font-cache size, with
     `metab font pull --all` as its exact copyable remedy when offline or uncached.
3. **Native macOS app setup & CLI pairing (`apps/macos/`):**
   - Whenever the macOS app discovers or adopts a `metab` runtime after setup
     (`Settings > Setup` / `RuntimeSelection` / `AppDelegate`), invoke
     `metab font pull --all` asynchronously in the background (idempotent and instant
     once cached; silently skipped without blocking window open if offline).
   - Surface the new `metab doctor --json` `fonts` row in `Help > Check Setup…`
     (`apps/macos/Sources/ShellCore/Setup/DoctorReport.swift` and
     `apps/macos/Sources/Metabrowser/CheckSetupPane.swift`) so macOS users see
     font-cache status and can retry from Setup if the machine was offline during
     initial install.
   - Declare the `metab font pull --all` invocation in
     `docs/project/architecture/arch-app-contract.md` and its golden test so the macOS
     app and CLI contract stay locked together.
4. **Source checkout (`Makefile` and `docs/dev-workflow.md`):**
   - Provide a `make fonts-pull` target (and invoke it on a best-effort,
     offline-tolerant basis or document it in `make install`) so development checkouts
     have curated fontsets ready in `application_cache() / "fonts"`.

### Runtime CSS Compilation and Shell Integration

1. **Deterministic CSS compiler (`src/metabrowser/fonts/css.py`):** Compiles any
   validated `Fontset` + its local `fonts/manifests/<id>.yml` into
   `/api/fonts/fontsets/<id>.css?v=<etag>`:
   - `@font-face` rules pointing strictly to same-origin
     `/api/fonts/blobs/<sha256>.woff2` using scoped family names (`"MB-<id>-sans"`,
     `"MB-<id>-serif"`, `"MB-<id>-mono"`) plus a `font-display: optional` sidebar alias
     (`"MB-<id>-sidebar-sans"`) pointing to the same local sans blob.
   - `html[data-app-font="<id>"]` setting `--font-sans`, `--font-sans-ex-height`,
     `--prose-sans-font`, `--app-mono`, `--font-mono`, `--kpress-host-font-*`,
     `--doc-char-advance` / `--sans-char-advance`, per-role OpenType
     `font-feature-settings` (composed cleanly with `mono_ligatures`, e.g.,
     `'"ss01" 1'`) and optional `font-stretch`, UI and document sizes
     (`--body-font-size`, `--nav-font-size`, `--ui-small-font-size`,
     `--document-body-font-size`, `--mono-block-font-size`, `--inline-code-scale`,
     `--code-block-scale`), weights (`--weight-normal`, `--weight-medium`,
     `--weight-bold`), and `--tabular-numerals`.
   - `html[data-app-font="<id>"] .kpress` bridging
     `--kpress-font-weight-sans-light/regular/medium/bold` and
     `--_kpress-font-weight-prose` (keeping `.chrome-prose .kpress` isolated to UI Sans
     weights and sizes), plus full H1–H6 heading layer rules (`face`, `size`, `weight`,
     `style`, `caps`, `letter_spacing` — keeping inline `code` inside styled headings
     upright and literal-case, and leaving TOC/eyebrow `--kpress-caps-*` untouched).
2. **Unify `Clean` and fix sidebar anti-FOUT (`src/metabrowser/static/styles.css` and
   `src/metabrowser/server.py`):**
   - Replace `html:not([data-app-font="system"]) .tree-pane`
     (`"Metabrowser Sidebar Sans"`) in `styles.css` and the inline
     `new FontFace("Metabrowser Sidebar Sans", ...)` preload script in `server.py` with
     the per-fontset `"MB-<id>-sidebar-sans"` `font-display: optional` alias emitted by
     every cached fontset so `Clean`, `Noto`, and custom fontsets behave identically
     with zero sidebar flash.
   - Keep `:root` in `styles.css` on platform fallback stacks and metrics so an uncached
     first paint stays proportioned, and include
     `<link rel="stylesheet" id="app-fontset-css" href="/api/fonts/fontsets/<id>.css?v=<etag>">`
     in `<head>` whenever the active fontset is cached (swapped live by `app.js` when
     switching `#app-font-select` in the Settings menu).
3. **Eliminate duplicate KPress wheel fonts (`src/metabrowser/kpress_adapter.py`):**
   Pass `font_mode="host"` to KPress (the documented host-font seam in
   `kpress_adapter.py`) so the active cached fontset is the sole font provider through
   `--kpress-host-font-*` with zero duplicate bundled `@font-face` rules.
4. **Native macOS app seam (`apps/macos/` and
   `src/metabrowser/static/shell-keymap.js`):** Keep `<select id="app-font-select">`,
   `html[data-app-font="<id>"]`, and the `metabrowser.interfaceFont` cookie contract
   intact so `shell-keymap.js` and `WKWebView` work seamlessly across all fontsets
   (`Clean`, `System`, `Noto`, custom); SwiftUI chrome keeps its existing
   `usesSystemFont` (`font === "system"`) seam until an optional CoreText follow-up.

### End-to-End Migration Map (Legacy → Fontset System)

Every hardcoded font surface in the repository migrates cleanly to the fontset system:

| Surface / File | Current Hardcoded Coupling | Migrated Fontset Behavior |
| --- | --- | --- |
| `src/metabrowser/server.py` | `_FONT_SETS`, `_DEFAULT_FONT_SET`, `_THEME_BOOTSTRAP_SCRIPT`, inline `Metabrowser Sidebar Sans` preload | Remove `_FONT_SETS`; render `#app-font-select` options, bootstrap allowed IDs (defaulting to `"clean"`), and `<link id="app-fontset-css">` dynamically from `fontset_registry()`. Add `/api/fonts/*` routes and first-run non-blocking background pull. |
| `src/metabrowser/static/styles.css` | Hardcoded `Clean` font stacks on `:root`, `html[data-app-font="system"]` block, `html:not([data-app-font="system"]) .tree-pane` | Keep `:root` on safe system fallback stacks + base ramp; remove hardcoded `Clean` font declarations and `Metabrowser Sidebar Sans` sidebar override so compiled `/api/fonts/fontsets/<id>.css` owns every fontset uniformly. |
| `src/metabrowser/static/app.js` | Sets `data-app-font` and cookie only | Keep `#app-font-select` and cookie; on font change (or stale fontset), swap `<link id="app-fontset-css">` to the target fontset’s `?v=<etag>` CSS, triggering `POST /api/fonts/fontsets/{id}/pull` with quiet offline notice if uncached/stale. |
| `src/metabrowser/kpress_adapter.py` | `font_mode="custom"` (ships KPress’s own `PT Serif` / `Source Sans 3` `@font-face` files) | Switch to `font_mode="host"` so the active fontset’s compiled CSS supplies all KPress faces, weights, and `H1`–`H6` heading rules uniformly. |
| `src/metabrowser/cache/paths.py` & `maintenance_protection.py` | Knows `plugins`, `sources`, `repos`, `staging` | Register `FONTS = "fonts"` beside `plugins` under `f04`. |
| `src/metabrowser/cli/{app,doctor,cache_cli}.py` & `cli/fonts.py` | No `metab font` command; no `fonts` doctor or cache row | Add `metab font {list,pull,validate,remove}`, `fonts` row in `metab doctor [--json]`, and `fonts/` reporting + `--fonts` clean in `metab cache`. |
| `apps/macos/` & `docs/project/architecture/arch-app-contract.md` | No font provisioning on runtime adoption | Trigger async `metab font pull --all` on runtime adoption; render `fonts` doctor row in `Help > Check Setup…`; lock contract in `arch-app-contract.md`. |
| `tests/test_short_commit.py`, `test_browser_recent_ui.py`, `test_design_vocabulary.py`, `test_prose_faces_chrome.py`, `tests/dom/text-icons-chrome.mjs` | Inspect `server._FONT_SETS`, `html[data-app-font="system"]`, `Metabrowser Sidebar Sans`, and only `["clean", "system"]` | Assert against `fontset_registry()`, compiled `/api/fonts/fontsets/<id>.css`, and all three curated fontsets (`clean`, `system`, `noto`). |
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
  (`src/metabrowser/data/fontsets/builtin/{system,clean,noto}.fontset.yml`) with cached
  custom fontsets.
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
(`docs/project/architecture/arch-views-models-routes.md`), and `metab --api` golden
transcripts:

| Route | Method | Description |
| --- | --- | --- |
| `/api/fonts/fontsets` | `GET` | List all curated and cached custom fontsets with status (`system`, `cached`, `not_cached`), cached byte size, and validated `Fontset` payload. |
| `/api/fonts/fontsets/{id}/pull` | `POST` | Pull `.woff2` blobs for fontset `{id}` into `application_cache() / "fonts/blobs/"` (idempotent). Returns `{id, status, downloadedBytes, cssUrl}`. |
| `/api/fonts/fontsets/{id}.css` | `GET` | Compiled `@font-face` + Metabrowser/KPress token CSS for fontset `{id}` (stamped `?v=<etag>`, immutable cache headers). |
| `/api/fonts/blobs/{sha256}.woff2` | `GET` | Serve a verified `.woff2` blob from `fonts/blobs/` (strictly validated 64-hex against known manifests, `font/woff2`, `X-Content-Type-Options: nosniff`, immutable cache headers). |

### Playground Round-Trip Workflow

1. **Load any existing fontset from the Preset menu:** The Preset menu is driven by
   `fontset_registry()`, listing every curated built-in (`Clean`, `System`, `Noto`) and
   every user-pulled custom fontset.
   Selecting a preset loads **every** field into the Playground — faces, sizes, all 9
   weights, H1–H6 headings (face, size ratio, weight, italic, caps, tracking), optical
   scales, numerals, and ligatures — and records it as the active base fontset.
2. **Edit live with dirty-state tracking (`modified` badge and Revert):** Adjusting any
   typeface, weight slider, size/scale slider, H1–H6 heading layer, or feature toggle
   updates all 7 live tabs immediately, displays a `modified` badge beside the Preset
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

- **D1 — First-run behavior for `Clean` before first pull:** *Tentative:* Keep `clean`
  as the preferred default (non-blocking background pull on first `metab serve` start,
  or explicit `metab font pull clean`), painting cleanly in `System` fallback until
  cached — one uniform path with zero bundled-font special cases.
- **D2 — Menu visibility of uncached curated fontsets:** *Tentative:* Show curated
  built-ins (`Clean`, `System`, `Noto`) in the Settings dropdown immediately (triggering
  on-demand pull on first click if not yet cached), while custom `.fontset.yml` files
  appear in the menu once pulled via `metab font pull <file>` or Playground
  `Save & Pull Preset`.
- **D3 — Default subset filter for `google_css`:** *Tentative:* Default to `[latin]`,
  overridable per role via `subsets: [latin, latin-ext, ...]`.
- **D4 — Native macOS SwiftUI chrome:** *Tentative:* `WKWebView` renders every cached
  fontset immediately via `/api/fonts/*`; native SwiftUI chrome stays on its existing
  `usesSystemFont` seam until an optional CoreText follow-up.

## Implementation Plan

### Phase 1: Composable `.fontset.yml` Schema, Downloader, Cache, and `metab font` CLI

- [ ] Add `src/metabrowser/fonts/{__init__,schema,downloader,cache,registry,css}.py`
  with composable `FontsetSpec` and SoftSchema `metabrowser.fonts:Fontset/v1` contract
  supporting both `.fontset.yml` and `.fontset.json`.
- [ ] Compile and commit `src/metabrowser/data/fontsets/schemas/fontset-v1.schema.json`
  plus schema drift and conformance corpus tests.
- [ ] Author curated built-in fontsets
  `src/metabrowser/data/fontsets/builtin/{system,clean,noto}.fontset.yml` (with measured
  `opsz 16` metrics and tuned sizes, weights, and headings).
- [ ] Register `FONTS = "fonts"` in `src/metabrowser/cache/paths.py` and
  `src/metabrowser/cache/maintenance_protection.py`; implement Google Fonts CSS2 +
  direct `.woff2` downloading, host allowlist, `wOF2` + byte-cap checks, single-flight
  locks, content-addressed `fonts/blobs/<sha256>.woff2` staging, editable
  `fonts/installed/<id>.fontset.yml` materialization + precedence, `sources_digest`
  staleness detection, `(mtime_ns, size)` reload cache + `?v=<etag>` hashing, safe
  invalid-YAML fallback, and unreferenced-blob sweep.
- [ ] Add `src/metabrowser/cli/fonts.py` (`metab font list|pull|validate|remove` with
  `--all`, `--force`, `--reset`), add the `fonts` diagnostic row to
  `src/metabrowser/cli/doctor.py`, and integrate `fonts/` into
  `metab cache {status,clean}` (`src/metabrowser/cli/cache_cli.py`).

### Phase 2: Server Routes, Uniform Shell Integration, Setup Provisioning, and Parity

- [ ] Register `/api/fonts/fontsets`, `/api/fonts/fontsets/{id}/pull`,
  `/api/fonts/fontsets/{id}.css`, and `/api/fonts/blobs/{sha256}.woff2` in
  `src/metabrowser/server.py`.
- [ ] Replace `_FONT_SETS` with `fontset_registry()`, wire dynamic Settings dropdown,
  pre-paint `<link>`, non-blocking first-run background pull for uncached curated
  fontsets, and pull-on-select with offline fallback notice in
  `src/metabrowser/server.py` and `src/metabrowser/static/app.js`.
- [ ] Wire background `metab font pull --all` on runtime adoption in the native macOS
  app (`apps/macos/`), display the `fonts` doctor row in `Help > Check Setup…`, record
  the command in `docs/project/architecture/arch-app-contract.md`, and update
  `docs/guide-installation.md`, `README.md`, and `Makefile`.
- [ ] Replace `html:not([data-app-font="system"]) .tree-pane` in
  `src/metabrowser/static/styles.css` and inline `Metabrowser Sidebar Sans` in
  `src/metabrowser/server.py` with per-fontset `"MB-<id>-sidebar-sans"` aliases, and
  switch `src/metabrowser/kpress_adapter.py` to `font_mode="host"`.
- [ ] Update Parity Registry, route map, golden transcripts,
  `tests/test_short_commit.py`, `tests/test_browser_recent_ui.py`,
  `tests/test_design_vocabulary.py`, `tests/dom/text-icons-chrome.mjs`, and Chrome tests
  (`tests/test_prose_faces_chrome.py`) across `clean`, `system`, and `noto` (confirming
  `clean` remains the unchanged default).

### Phase 3: Design System Playground `.fontset.yml` Round-Trip and Docs

- [ ] Drive the Playground Preset menu from `fontset_registry()` (loading every field:
  faces, sizes, all 9 weights, H1–H6 headings, scales, and features, with a live
  `modified` badge and one-click `Revert` back to the loaded base).
- [ ] Add `Copy .fontset.yml` / `Copy JSON` (auto-deriving `<base>-custom` when
  modified), `Import`, and `Save & Pull Preset` (`POST /playground/api/fontsets`) to
  `devtools/design_playground/`.
- [ ] Update `docs/design-system.md` and `docs/dev-workflow.md` to document
  `.fontset.yml`, `FontsetSpec` composition, `metab font`, and the unified Metabrowser +
  KPress weight vocabulary.

## Testing Strategy

- **Schema and composition gates:** SoftSchema drift check (`compile_model(Fontset)`
  matches `fontset-v1.schema.json`), `$defs.FontsetSpec` composition test (verifying a
  mock `Theme` model embeds `FontsetSpec` cleanly), YAML and JSON parse-equivalence
  tests, and negative conformance corpus (rejects undeclared fields, invalid slugs,
  non-allowlisted hosts, out-of-range weights/sizes).
- **Downloader, cache, and live-reload tests (loopback mock HTTP server):** Direct
  `.woff2` pull, Google Fonts CSS2 parsing + subset filtering (`/* latin */`), offline
  second-load hit (mock server stopped), non-`wOF2` rejection, byte-cap enforcement,
  off-allowlist redirect rejection, concurrent single-flight deduplication, live-edit of
  weights/headings in `fonts/installed/<id>.fontset.yml` producing a new `?v=<etag>` and
  recompiled CSS on reload with zero network calls, live-edit of a font URL detecting
  `sources_digest` staleness and re-pulling into `fonts/blobs/` with orphan sweep,
  invalid-YAML graceful fallback without crashing requests, `metab font pull --reset`,
  and `metab font remove` unreferenced-blob sweep.
- **CLI and route parity:** Golden transcripts for `metab font list`,
  `metab font validate`, and `metab --api /api/fonts/fontsets`;
  `devtools/check_parity.py` green.
- **Setup, doctor, and macOS contract tests:** Verify `metab doctor --json` reports
  cached vs missing curated fontsets, `metab serve` triggers a non-blocking background
  pull once when cache is empty (and skips when cached), and the macOS app-contract
  golden covers `metab font pull --all`.
- **Real Chrome verification:** Render `system`, cached `clean`, and cached `noto` in
  headless Chrome confirming zero external network requests, sidebar anti-FOUT font
  application, optical `1ex` monospace invariance, KPress two-weight TOC rendering, and
  zero startup-script budget regressions (`devtools.check_startup_scripts`).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
