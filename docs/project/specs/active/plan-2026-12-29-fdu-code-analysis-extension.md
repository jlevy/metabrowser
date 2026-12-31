# Feature: FDU-Backed Code Analysis Plugin and Folder Tab Seams

**Date:** 2026-12-29 (last updated 2026-12-30)

**Author:** Drafted with LLM assistance for the maintainer’s review

**Status:** Draft (epic `mb-szim`; MVP scope settled: default `ignored=exclude`,
**Code** tab only for MVP, automated plugin self-disable when `fdu` is absent, shared
CLI-tool and `metab doctor` infrastructure, and thin native macOS Settings and Check
Setup UI)

## Overview

Add a built-in, zero-dependency **Code Analysis** plugin (`code_analysis`) powered by an
external installation of the `fdu` CLI (`>= 0.8.0`), alongside general improvements to
Metabrowser’s plugin framework, shared CLI-tool diagnostics, and thin native macOS UI.

The plugin governs itself through a new declarative plugin availability seam
(`[plugin] availability`):

- **When `fdu >= 0.8.0` is available:** The plugin enables itself automatically.
  Local folders (Git or non-Git) gain a **Code** folder view tab (`id = "code"`,
  `key = "e"`) exposing:
  1. Every structured output `fdu` provides on the command line: source lines of code
     (SLOC), comment lines, and blank lines by language; document words and derived
     pages; directory tree with `type_mix`; language, family, type, and extension
     breakdowns; largest and recent files; age bands; ignored versus non-ignored shares;
     and coverage and error accounting—defaulting to `ignored=exclude` with explicit
     switches to `include` and `only`.
  2. Three interactive Canvas2D visualizations adapted from `vizz`: **Complexity and
     Coupling Terrain**, **Bow-Tie Core-Periphery Dependency Well**, and **Codebase
     Karyotype and Symbol Micro-Locus Browser** (with click-to-line navigation straight
     into Metabrowser’s Source view).
- **When `fdu` is absent or below `0.8.0`:** The plugin disables itself cleanly at
  discovery time. No routes, views, kinds, or static assets are mounted on the server, no
  **Code** tab appears, no discovery error is raised, and `metab doctor` exits `0`. Both
  `metab plugins list` (and macOS **Settings → Plugins**) and `metab doctor` (and macOS
  **Help → Check Setup…**) surface the disabled state, reason, and copyable install or
  upgrade `Remedy` through existing structured JSON contracts and thin native macOS UI.

This track is deliberately decoupled from
[Rebuild the Swappable Inventory Backend on fdu](plan-2026-12-01-swappable-inventory-backend-on-fdu.md):
it touches nothing in `inventory_engine/`, live watching, or the SSE event bus, and adds
no Python wheel dependency on `fdu`.

## Decisions

Settled with the maintainer on 2026-12-29 and 2026-12-30:

1. **Default to `ignored=exclude`.** The **Code** tab excludes gitignored entries by
   default so SLOC totals, breakdowns, and dependency graphs reflect authored code
   without `.venv`, `node_modules`, or build output noise.
   The control bar offers explicit switches to `include` and `only`.
2. **Defer the Folder Overview mini-section past MVP.** Ship a focused **Code** tab
   first without adding a panel to Folder Overview.
   Overview integration (and the cross-plugin `mb.folderOverview` SDK work it needs)
   stays a post-MVP follow-up.
3. **Graceful self-disabling via automated plugin availability checks.** Add a general
   declarative `[plugin] availability = "module:callable"` check to Metabrowser’s plugin
   framework so any plugin requiring an external tool or runtime condition disables
   itself cleanly at discovery time when unmet and enables itself automatically once
   available—without treating an absent optional dependency as a broken installation.
4. **Reuse the `gh` CLI and `metab doctor` dependency infrastructure.** Extract shared
   CLI-tool version checking, install-method detection (`tool_install.py`), TTL
   single-flight status caching, `Remedy` construction, and `metab doctor` reporting
   rather than inventing parallel status plumbing for `fdu`.
5. **Thin native macOS UI revealing what `metab` already reports.** Extend the existing
   `metab plugins list --json` and `metab doctor --json` contracts with additive fields
   so macOS **Settings → Plugins** (`PluginsPane.swift`) and **Check Setup…**
   (`CheckSetupPane.swift`) surface enabled/disabled plugins, reasons, and copyable
   install/upgrade remedies through thin data-driven SwiftUI wrappers with zero
   `fdu`-specific UI logic.

## Goals

- Add a general, reusable `[plugin] availability` check to Metabrowser’s plugin loader
  so plugins can enable or disable themselves cleanly via automated checks across server
  startup, `metab plugins list`/`show`, `metab doctor`, and the macOS app.
- Unify optional CLI dependency probing, `install_method` detection, `Remedy`
  generation, and `metab doctor` reporting across `gh`, `git`, and `fdu` (and any future
  plugin tool), with Finder-launch `PATH` discovery in macOS `ToolPaths`.
- Expose the complete `fdu` (`>= 0.8.0`) CLI analytical surface (`fdu.report/14` metrics
  and `fdu.graph/1` code-structure graphs) in a dedicated **Code** tab on any served
  folder and subfolder without adding third-party Python dependencies to
  `pyproject.toml`.
- Deliver three interactive `vizz`-inspired visualizations built on Metabrowser’s KPress
  and OKLCH design tokens, `MetabrowserSurfaceStore` `suspend()`/`resume()`/`dispose()`
  retention lifecycle, calm tooltip discipline, and direct navigation into files and
  `#Lstart-Lend` Source line ranges.
- Resolve the general folder-tab SDK and runtime shortcomings needed for CLI-backed
  folder tabs: shared OKLCH distribution color lookup, chain-preserving folder view
  placement, generic folder-tab fragment routing, and bounded subprocess helpers in
  `plugin_api.py`.
- Maintain full CLI, app-contract, and functional UI parity (`metab api`, `metab show`,
  `metab plugins`, `metab doctor`, `tests/golden/app-contract.txt`, browserless JS
  state-machine sessions, and golden transcripts with zero `gap` rows).

## Non-Goals

- **Folder Overview mini-section (post-MVP follow-up):** Adding a summary panel to
  Folder Overview and promoting `mb.folderOverview` to a cross-plugin SDK seam wait
  until after the **Code** tab MVP ships and proves its layout and latency.
- Replacing Metabrowser’s core inventory engine (tracked separately in
  [plan-2026-12-01-swappable-inventory-backend-on-fdu.md](plan-2026-12-01-swappable-inventory-backend-on-fdu.md)
  and [jlevy/fdu#516](https://github.com/jlevy/fdu/issues/516)).
- Adding `fdu` as a Python wheel dependency in `pyproject.toml` or shipping a Rust
  extension inside `metabrowser`.
- Running `fdu` against bare Git object stores or pinned Git revisions without a local
  working tree (Git pins omit the tab cleanly, matching filesystem-only `offer` views).
- Putting `fdu`-specific copy, version minimums, or install commands in macOS Swift code
  (the macOS app reads all state, summaries, details, and remedies from `metab`’s JSON
  contracts).
- Reimplementing Git history streamgraphs (owned by Pulse and Activity), directory
  treemaps (owned by Folder Treemap), or an embedded modal file reader (Metabrowser’s
  preview pane is the reader).
- Porting the full 19-plate `vizz` or Mathlib4 visualization suite into core
  Metabrowser; specialized atlases remain external plugins targeting the hardened SDK.
- Writing temporary copies of repository source files to disk during graph extraction.

## Background

Metabrowser’s folder views cover file counts, sizes, extensions, ages, treemaps, and
Git/GitHub activity ([Files Interface](../../architecture/arch-interface-files.md)), but
do not analyze file bodies for SLOC, comment and blank ratios, document word and page
counts, or multi-language AST declarations and dependency edges.

Metabrowser already has mature infrastructure for optional external CLI tools and thin
native macOS diagnostics:

- `src/metabrowser/tool_install.py` (`install_method`, `Remedy`) and
  `src/metabrowser/builtin_plugins/github/gh_status.py` (TTL single-flight status cache,
  minimum-version check, package-manager-aware upgrade remedies, and structured JSON
  status for `metab doctor`).
- `src/metabrowser/cli/doctor.py` (`Check` with `id`, `title`, `state`, `summary`,
  `details`, and `remedy`), which
  `apps/macos/Sources/ShellCore/Setup/DoctorReport.swift` and `CheckSetupPane.swift`
  already render generically for every entry in `checks[]` (including native state
  icons, copyable shell commands, and clickable HTTPS URLs).
- `src/metabrowser/cli/plugins.py` (`metab plugins list --json`), which
  `apps/macos/Sources/ShellCore/Setup/PluginInventory.swift` and `PluginsPane.swift`
  render in **Settings → Plugins**.
- `apps/macos/Sources/ShellCore/Runtime/Runtime.swift` (`ToolPaths`) and
  `RuntimeDiscovery.swift` (`resolveTools`), which discover external executables once
  and prepend their directories to `ChildEnvironment` for Finder-launched servers and
  doctor runs.

The `fdu` CLI (`>= 0.8.0`) provides two versioned machine contracts over any local
directory tree:

- **`fdu.report/14` (`--format=json`):** One-scan code, document, language, family,
  type, extension, age-band, largest, recent, file-level, and directory `type_mix`
  analytics backed by per-unit incremental sidecar caches (`lines`, `code`, `words`) and
  explicit `status.complete` and analyzer `coverage` records.
- **`fdu.graph/1` (`--extract=graph --format=jsonl`):** Streaming directory and file
  nodes, AST declaration entities (`function`, `method`, `class`, `struct`, `trait`,
  `enum`, `constant`, `type_alias`, and Lean declarations, with exact `line_span`), and
  written relationships (`imports`, `inherits`, `implements`) across Python,
  JavaScript/JSX, TypeScript/TSX, Rust, and Lean 4.

## Design

### Approach

Ship `src/metabrowser/builtin_plugins/code_analysis/` with
`python_requires = ["starlette"]` and zero new Python dependencies in `pyproject.toml`.
Implementation proceeds in two formal PR stacks (one per phase):

1. **Phase 1 (Plugin availability framework, shared tool/doctor seams, macOS thin UI,
   and FDU backend — 3 PRs):** Build the general automated plugin availability seam,
   shared external-CLI and subprocess helpers, folder-tab SDK fixes, and thin native
   macOS Plugins/Check Setup wiring; wire `fdu` discovery and self-disable end to end;
   and implement the `fdu.report/14` and streaming `fdu.graph/1` backend with full CLI
   and app-contract parity goldens.
2. **Phase 2 (Code tab, complete FDU tables, and visualizations — 3 PRs):** Build the
   lazy-loaded **Code** tab integrating cleanly with `MetabrowserSurfaceStore`
   (`suspend()`/`resume()`/`dispose()`), all 11 structured `fdu` views, three memoized
   Canvas2D visualizations emulating selected `vizz` plates, Chrome paint verification,
   and documentation.

### Automated Plugin Availability Framework

Extend [Plugin System](../../architecture/arch-plugin-system.md) with a general,
declarative availability seam so plugins with external tool or environment prerequisites
enable and disable themselves cleanly by construction:

1. **Manifest key (`plugin_loader/manifest.py`):**
   - Add optional `availability: str | None = None` (`"module:callable"`) to `[plugin]`.
     Because it is optional and additive, existing `0.10` manifests stay valid without
     breaking `PLUGIN_SDK_VERSION`.
   - Operator-directory (`--plugins-dir`) plugins remain JavaScript-only: declaring
     `availability` on one is ignored with a warning and flagged by `metab doctor`,
     matching `register` and `data_hook`.
2. **Typed outcome (`plugin_loader/availability.py`, re-exported via `plugin_api.py`):**
   - Define frozen `PluginAvailability`:
     - `enabled: bool`: whether the plugin is active.
     - `doctor_state: CheckState`: `"ok"`, `"info"`, or `"warning"` (never `"problem"`
       for an absent optional dependency).
     - `summary: str`: one concise human sentence describing current state.
     - `details: tuple[tuple[str, str], ...]`: ordered display `(name, value)` pairs.
     - `remedy: Remedy | None`: structured fix (`text`, optional `command`, optional
       `url`), reusing `tool_install.Remedy`.
     - `check_id: str | None` and `check_title: str | None`: optional doctor check
       identity so the check appears directly in `metab doctor`’s `checks[]`.
   - Provide `PluginAvailability.to_doctor_check(plugin_name, display_name) -> Check` so
     one check function feeds discovery, `metab plugins`, and `metab doctor`
     identically.
3. **Correct-by-construction discovery (`plugin_loader/discovery.py`):**
   - Keep `DiscoveryResult.plugins` containing **only enabled plugins**. Every server
     caller (`build_plugin_routes`, static asset mounts, `build_classifier`,
     `merge_views`, `table_source`, and `_build_plugin_asset_config_block`) reads
     `result.plugins` and therefore cannot mount views, routes, kinds, or assets of a
     disabled plugin.
   - Add `DiscoveryResult.disabled: list[DisabledPlugin]` (pairing
     `plugin: LoadedPlugin` with `availability: PluginAvailability`) and
     `LoadedPlugin.availability` (for enabled plugins that declared a check, so
     `metab doctor` still emits their `"ok"` row).
   - A disabled plugin adds **nothing** to `result.errors` (no exit-1 failure).
   - If plugin B declares `requires = ["A"]` and `A` is disabled by its availability
     check, `B` is also placed in `result.disabled` with a clear transitive reason
     (`"requires 'A', which is disabled: ..."`) rather than a hard discovery error.
   - If an `availability` callable fails to import or raises an unexpected exception,
     discovery records a discovery error and skips the plugin cleanly, and
     `metab doctor` reports the import/runtime error just as it does for broken
     `data_hook` callables.
4. **CLI surfacing (`cli/plugins.py`, `cli/doctor.py`):**
   - `metab plugins list` includes enabled and disabled plugins in discovery order with
     a `STATUS` column (`enabled` or dimmed `disabled` plus its summary), exiting `0`
     when only availability-disabled plugins are present.
   - `metab plugins list --json` keeps all discovered plugins in `"plugins"` with
     additive fields:
     - `"enabled": true | false`
     - `"availability_summary": str | null`
     - `"remedy": {"text": ..., "command": ..., "url": ...} | null`
   - `metab plugins show <name>` shows a plugin whether enabled or disabled, displaying
     its availability status, details, and remedy.
   - `cli/doctor.py`:
     - Extend `CheckState` to `Literal["ok", "info", "warning", "problem"]` (`"info"` is
       a calm optional-feature notice that never triggers exit `1` or macOS attention
       banners; `DoctorReport.swift` already decodes `"info"` with
       `needsAttention == false`).
     - Update `plugins_check` to report active and disabled plugin counts clearly (for
       example, `"18 active, 1 disabled (optional tool unavailable)"`).
     - Append each availability-bearing plugin’s `Check` (from `result.plugins` and
       `result.disabled`) into `doctor_checks()`, so `metab doctor` and macOS Check
       Setup display it automatically in the standard `checks[]` stream.

### Shared External-CLI Infrastructure (`tool_install.py` and `plugin_api.py`)

Reuse and generalize the `gh` CLI patterns instead of duplicating them:

- **Extend `src/metabrowser/tool_install.py`:**
  - Extend `InstallMethod` to
    `Literal["homebrew", "macports", "apple", "cargo", "uv_tool", "other"]` (detecting
    `/.cargo/bin/` as `"cargo"` and uv tool directories / `uv-receipt.toml` as
    `"uv_tool"`).
  - Add shared `parse_release_tuple(version: str | None) -> tuple[int, int, int] | None`
    and
    `version_below_minimum(version: str | None, minimum: tuple[int, int, int]) -> bool`,
    reused by both `builtin_plugins/github/gh_status.py` and
    `builtin_plugins/code_analysis/fdu_status.py`.
  - Add a shared `CliToolStatusCache` helper implementing the exact TTL + per-key
    single-flight deduplication + `forget()` lifecycle used by `gh_status.py`.
- **Export bounded subprocess helpers (`plugin_api.py`):**
  - Export `run_bounded_tool(...)` and `stream_bounded_tool_lines(...)` wrapping
    `git/process.py`’s existing `spawn_tool`, `complete_process_group`,
    `terminate_git_process`, and `event_log.span("subprocess", ...)` primitives (fixed
    argv, no shell, `stdin=DEVNULL`, `NO_COLOR=1`, timeouts, byte/line caps, and
    process-group cancellation on client disconnect).

### Thin Native macOS Surfacing (`apps/macos/`)

Update the macOS app and `apps/macos/metab-contract.toml` in the same commit as each
contract addition (following
[Compatibility and Legacy Code](../../../../AGENTS.md#compatibility-and-legacy-code)):

1. **Tool discovery (`Runtime.swift`, `RuntimeDiscovery.swift`):**
   - Add optional `public var fdu: String?` to `ToolPaths` (backwards-compatible
     `Codable` default `nil`) and include its parent directory in
     `ToolPaths.directories`.
   - Extend `RuntimeDiscovery.resolveTools` to locate `fdu` across login-shell `PATH`,
     Homebrew bins, `~/.cargo/bin`, and `~/.local/bin` so Finder-launched servers,
     `metab plugins list`, and `metab doctor` resolve `fdu` identically to Terminal.
2. **Settings → Plugins thin UI (`PluginInventory.swift`, `PluginsPane.swift`,
   `metab-contract.toml`):**
   - Declare additive keys `plugins[].enabled`, `plugins[].availability_summary`, and
     `plugins[].remedy.{text,command,url}` in `apps/macos/metab-contract.toml`.
   - Decode optional `enabled: Bool?` (defaulting to `true` for older `metab`),
     `availabilitySummary: String?`, and `remedy: DoctorReport.Remedy?` on
     `PluginInventory.Plugin`.
   - In `PluginsPane.swift`, add thin data-driven SwiftUI rendering on `PluginRow`: when
     `plugin.isEnabled == false`, dim the title, show a calm native `Disabled` badge,
     render `availabilitySummary` in secondary text, and render `remedy` using the same
     copy-command button / `ExternalLink` pattern `CheckSetupPane.swift` already uses.
     Update `PluginsView.count` to note disabled count (for example,
     `"19 plugins (1 disabled)"`). Zero `fdu`-specific strings or logic live in Swift.
3. **Help → Check Setup… (`DoctorReport.swift`, `CheckSetupPane.swift`,
   `metab-contract.toml`):**
   - Declare `"info"` in `values."checks[].state"` in `apps/macos/metab-contract.toml`.
   - Because `DoctorReport.swift` already decodes `"info"` into `.info`
     (`needsAttention == false`) and `CheckSetupPane.swift` already renders every
     `checks[]` row with its state icon, `details[]`, and copyable `remedy` button/link,
     the `fdu` check appears natively in Check Setup with **zero `fdu`-specific Swift UI
     changes**.

### Folder-Tab SDK Seams

Three general browser/server fixes keep `code_analysis` strictly inside public SDK
boundaries:

1. **Shared OKLCH distribution color lookup (`static/plugin-sdk-views.js`,
   `builtin_plugins/folder/category-palette.js`):** Expose read-only
   `mb.fileTypes.distributionColor(key)` on `window.metabrowser` (loaded with view
   helpers, zero eager bytes) so `folder`, `code_analysis`, and external plugins share
   identical light and dark OKLCH language and family swatches without reading
   `window.METABROWSER_SETTINGS` directly.
2. **Chain-preserving folder view placement (`server.py`):** Update
   `_place_folder_views()` to resolve `before` constraints topologically so contiguous
   chains (`pulse` → `activity` → `contributors` → `treemap`) stay intact when a plugin
   sorting alphabetically before `folder` (`code_analysis`) also declares
   `before = "treemap"`.
3. **Generic folder-tab fragment routing (`static/plugin-sdk-views.js`):** Extend
   `preferredView(target)` so `#<viewId>` (and `#<viewId>?...`) selects any offered
   folder view on both root and subfolders rather than only hardcoded Git views.

### Components

```text
src/metabrowser/
├── tool_install.py                      # extended InstallMethod (cargo, uv_tool), semver + TTL cache helpers
├── plugin_api.py                        # PluginAvailability, run_bounded_tool, stream_bounded_tool_lines
├── plugin_loader/
│   ├── availability.py                  # PluginAvailability, DisabledPlugin, evaluate_availability()
│   ├── manifest.py                      # optional [plugin] availability = "module:callable"
│   └── discovery.py                     # enabled result.plugins vs result.disabled + transitive requires
├── cli/
│   ├── doctor.py                        # "info" CheckState + automatic plugin availability checks
│   └── plugins.py                       # STATUS column, additive JSON fields, availability import check
└── builtin_plugins/code_analysis/
    ├── manifest.toml                    # availability = "...:plugin_availability", [[view]] id="code" key="e"
    ├── fdu_status.py                    # FDU_MINIMUM (0.8.0), capability probe, Remedy, PluginAvailability
    ├── offer.py                         # offers_code_analysis(Path) -> bool (working-tree guard)
    ├── fdu_runner.py                    # fdu.report/14 and fdu.graph/1 invocation + 0.8.1 subtree batching
    ├── graph_model.py                   # streaming JSONL ingestion, edge resolver, Tarjan SCC, blast radius
    ├── cache.py                         # plugin_cache_directory("code_analysis")/fdu + bounded LRU
    ├── routes.py                        # Starlette data hooks (status, report, graph) + int64 normalization
    ├── index.js                         # lightweight entry: registers "code" view with lazy dynamic import
    ├── code-analysis-model.js           # pure state, sort, filter, table, and KPI model (browserless)
    ├── code-analysis-view.js            # tab shell, controls, FDU tables, suspend/resume/dispose lifecycle
    ├── plate-host.js                    # 2-stage Canvas2D host, DPR, ResizeObserver, suspend/resume, tooltips
    ├── terrain-layout.js                # Complexity and Coupling Terrain layout, contours, hit-test
    ├── bowtie-layout.js                 # Bow-Tie Core-Periphery layout, SCC ring, BFS trace, hit-test
    ├── karyotype-layout.js              # Karyotype chromosome tracks and L1->Ln micro-locus strip, hit-test
    └── styles.css                       # OKLCH token-based layout and component styles
```

### FDU CLI Contract and Graph Extraction Strategy

- **Availability and version floor (`fdu_status.py`):** Define `FDU_MINIMUM = (0, 8, 0)`
  (first release shipping `fdu.report/14` per-row metrics and `fdu.graph/1`) and
  `FDU_STATUS_TTL_S` beside their definitions.
  `fdu` states mirror `gh_status.py`:
  - `ok` (`enabled=True`, `doctor_state="ok"`): `fdu >= 0.8.0` found on `PATH`.
  - `fdu_missing` (`enabled=False`, `doctor_state="info"`): `fdu` not on `PATH`;
    `Remedy` gives the install command (`uv tool install --no-build fdu` / release
    page).
  - `fdu_too_old` (`enabled=False`, `doctor_state="warning"`): `fdu < 0.8.0`; `Remedy`
    uses `install_method(path)` (`brew upgrade fdu`, `cargo install --locked fdu`,
    `uv tool upgrade fdu`, or install page).
  - `fdu_failed` (`enabled=False`, `doctor_state="warning"`): `fdu --version` timed out
    or failed.
  - Also probes once per binary whether `fdu --extract=graph` accepts
    `--ignored=exclude`.

- **Metrics invocation (`fdu.report/14`):** Run:

  ```shell
  fdu <TARGET_DIR> \
    --view=summary,tree,code,documents,languages,families,types,extensions,ages,largest,recent \
    --analyze=metrics --type-mix=6 --depth=<N> --limit=<N> \
    --ignored=<exclude|include|only> --size=<allocated|apparent> \
    --time=<changed|modified> --words-per-page=250 \
    --cache=auto --cache-dir=<PLUGIN_CACHE>/fdu \
    --allow-partial --format=json --quiet
  ```

  Defaulting `--ignored=exclude` matches Decision 1. Including `tree` satisfies `fdu`’s
  requirement that `--type-mix` pairs with a directory-row view while returning
  recursive directory metrics and type mix in one scan.
  For visualization scatter and karyotype points, request a bounded
  `--view=files --kind=file --analyze=metrics --sort=code_lines --limit=<MAX_VIZ_FILES>`
  slice (with `MAX_VIZ_FILES` calibrated by measurement per
  [Rendering Large Content](../../../arch-large-content-rendering.md)).

- **64-bit integer safety:** `fdu`’s nanosecond timestamps (`*_ns`) and 64-bit
  fingerprints exceed `Number.MAX_SAFE_INTEGER` and lose precision in JavaScript
  `JSON.parse`. `fdu_runner.py` converts timestamps to epoch seconds and RFC 3339
  strings and stringifies fingerprints before emitting HTTP JSON.

- **Graph invocation (`fdu.graph/1`) and `0.8.1` `--ignored` handling:**
  - Verified on `src/metabrowser` (741 files), cold `fdu --extract=graph` runs in ~200
    ms and emits ~48k JSONL records (~23 MB raw text, 33.8k entities, 13.7k relations).
    `routes.py` never forwards raw JSONL to the browser; `graph_model.py` ingests
    records streaming via `stream_bounded_tool_lines` and emits a compact bounded JSON
    summary.
  - In `fdu 0.8.1`, `--extract=graph` refuses `--ignored=exclude` and `--exclude` (exit
    `2`; tracked upstream in [jlevy/fdu#516](https://github.com/jlevy/fdu/issues/516),
    Track B.1). While the probed binary lacks native `--ignored` support on
    `--extract=graph` and `ignored=exclude` is active, `fdu_runner.py` uses the
    non-ignored file set already returned by `fdu.report/14` to partition directories
    holding graph-supported source files into pairwise-disjoint clean subtrees (invoked
    in bounded multi-root batches) plus `--scan-depth=1` calls for mixed directories
    that contain both source files and ignored child directories, discarding any ignored
    direct sibling file during streaming ingestion without copying source files.
  - Once upstream `fdu` ships `--extract=graph --ignored=exclude`, the capability probe
    automatically switches to a single
    `fdu <TARGET_DIR> --extract=graph --ignored=exclude --format=jsonl` call.

- **Edge resolution and graph metrics (`graph_model.py`):** Resolve `imports`,
  `inherits`, and `implements` targets against indexed repository paths for Python
  (dotted and relative modules), JavaScript/TypeScript (relative specifiers and index
  files), Rust (`crate::`, `super::`, `self::`, `mod`), and Lean 4 (dotted namespaces).
  Compute Tarjan strongly connected components (SCCs), topological region assignments
  (Entry Wing, Core Nucleus, Cycle Ring, Bedrock Wing, Detached Halo), per-file fan-in
  and fan-out, bounded transitive upstream blast radius and downstream reachability, and
  bounded per-file symbol arrays (`kind`, `name`, `line_span`) plus fixed-bucket
  symbol-DNA barcode arrays.

### API Changes

Three `[[data_hook]]` routes mounted under `/api/plugin/code_analysis/` whenever the
plugin is enabled (automatically reachable via `metab api` and registered in
[Views, Models, and Routes](../../architecture/arch-views-models-routes.md) and the
[Parity Registry](../../architecture/arch-parity-registry.md)):

| Route | Method | Query Parameters | Response Summary |
| --- | --- | --- | --- |
| `/api/plugin/code_analysis/status` | `GET` | `fresh=0\|1` | Availability state (`ok`, `fdu_missing`, `fdu_too_old`, `fdu_failed`), `fdu_version`, `fdu_minimum`, `graph_supported`, `graph_ignored_flag_supported`, and structured `remedy`. |
| `/api/plugin/code_analysis/report` | `GET` | `path`, `ignored=exclude\|include\|only` (default `exclude`), `size=allocated\|apparent`, `time=changed\|modified`, `depth`, `limit`, `type_mix`, `words_per_page`, `include_files=0\|1` | Normalized `fdu.report/14` projection covering all 11 views (`summary`, `tree` with `type_mix`, `code`, `documents`, `languages`, `families`, `types`, `extensions`, `ages`, `largest`, `recent`), optional bounded `files` slice for visualizations, plus `status`, `coverage`, `ignore_rules`, and `provenance`. |
| `/api/plugin/code_analysis/graph` | `GET` | `path`, `ignored=exclude\|include\|only` (default `exclude`), `lang`, `max_files`, `max_symbols_per_file` | Aggregated `fdu.graph/1` model: bounded `files[]` (SLOC, degrees, blast radius, `scc_id`, region, bounded `symbols[]` with `line_span`, `barcode[]`), internal `edges[]`, top `external_deps[]`, `cycles[]`, `subdirectories[]`, `coverage`, and `complete`. |

Refusals return typed `{error, code, remedy?}` JSON bodies (`400` invalid parameters,
`404` missing directory, `409` non-filesystem Git pin, `503` `fdu_unavailable`,
`fdu_timeout`, or `fdu_output_limit`).

### User Interface Design

#### Code Folder View Tab (`code`)

- Manifest entry: `kind = "folder"`, `id = "code"`, `label = "Code"`, `key = "e"`
  (verified free across `RESERVED_SHELL_KEYS` in `src/metabrowser/keymap.py` and all
  existing folder views), `before = "treemap"`,
  `offer = "metabrowser.builtin_plugins.code_analysis.offer:offers_code_analysis"`.
- Asset tier and surface retention: on-demand dynamic `import()` from `index.js` (zero
  eager startup bytes per
  [Browser Shell](../../architecture/arch-browser-shell.md#asset-loading-tiers)), and
  full `MetabrowserSurfaceStore` `suspend()` / `resume()` / `dispose()` support
  (matching `builtin_plugins/folder/treemap.js`) so tab switching retains DOM state
  while pausing observers and releasing Canvas2D backing stores on detach.
- **Control Bar:** Ignored population (`Exclude` default | `Include` | `Only`), size
  basis (`Allocated` | `Apparent`), time clock (`Changed` | `Modified`), provenance
  indicator, and debounced automatic updates through `mb.onInventoryChange`.
- **Band 1 — KPI Summary Ribbon:** SLOC, comment/blank/physical lines, prose words and
  derived pages, size and ignored share, and graph symbol, internal dependency, and
  cycle totals.
- **Band 2 — Selected `vizz`-Emulated Visualization Stage:** A single active Canvas2D
  stage with a segmented switcher (keeping at most one Canvas2D backing store resident
  and disposing cleanly on unmount or detach):
  1. **Complexity and Coupling Terrain** (emulating `vizz` `scatter_terrain`): Log-log
     scatter of file SLOC versus structural coupling (`in_degree + out_degree`, falling
     back to comment ratio or file age on non-graph folders), overlaid with subtle
     iso-density contours and median quadrant labels.
     Category glyphs use `mb.fileTypes.distributionColor` with identity-preserving hover
     highlight, a calm anchored tooltip, cross-filtering with Band 3 tables, and
     click-to-open via `mb.navigation.open({ path })`.
  2. **Bow-Tie Core-Periphery Dependency Well** (emulating `vizz` `bowtie_loom`):
     Four-region topological layout separating Entry Consumers (`out > 0, in = 0`), Core
     Nucleus and Tarjan SCC Cycle Ring (flagged with semantic warning/error OKLCH
     tokens), Bedrock Foundations (`in > 0, out = 0`), and a Detached Halo for zero-edge
     files. Two-stage memoized Canvas2D painting caches the base graph offscreen so
     hovering any file traces its upstream blast radius and downstream dependencies
     immediately; click opens the file.
     On zero-edge folders, displays a concise factual note naming the five
     graph-supported languages.
  3. **Codebase Karyotype and Symbol Micro-Locus Browser** (emulating `vizz`
     `karyotype_genome`): Horizontal subdirectory chromosome tracks packing file loci
     proportional to square-root SLOC, topped with coupling spark ridges and painted
     with symbol-DNA barcodes.
     Hovering or pinning a file populates a magnified `L1 → Ln` micro-locus strip below
     the tracks; **clicking any symbol block opens that file directly at `#Lstart-Lend`
     in Metabrowser’s Source view**. On non-graph folders, tracks still render file SLOC
     loci in OKLCH file-type colors without symbol barcodes.
- **Band 3 — Structured FDU Breakdown Tables:** Sortable DOM tables with tabular
  numerals and click-to-filter/open covering every `fdu` CLI view: `Code by Language`
  (`code`), `Documents` (`documents`), `Directory Tree and Type-Mix` (`tree` and
  `type_mix`), `Classification` switcher (`languages` | `families` | `types` |
  `extensions`), `Largest and Recent Files` (`largest` | `recent`), `Age Distribution`
  (`ages`), and a collapsible `Coverage and Diagnostics` disclosure (`status`,
  `ignore_rules`, and per-analyzer coverage).

### Security, Bounds, and Caching

- **Containment and path redaction:** Every `path` parameter resolves strictly through
  `plugin_api.resolve_directory()`. Raw host paths in `fdu` JSON (`root`) and `stderr`
  are stripped or relativized before leaving the server.
- **Bounded subprocesses:** Fixed argv (no shell), `stdin=DEVNULL`, `NO_COLOR=1`,
  process-group isolation, explicit timeouts, and stdout/stderr byte and line ceilings
  documented beside their constants in `fdu_runner.py` with measured workloads.
  Client disconnects cancel and reap the process group.
- **Private cache:** `fdu` sidecars live in
  `plugin_cache_directory("code_analysis") / "fdu"` (`0700`), falling back to
  `--cache=off` if private cache creation fails.
  Server-side LRU caches of normalized projections use single-flight deduplication and
  invalidate on inventory changes or `fresh=1`.
- **Design and lint discipline:** Pure `oklch()` CSS tokens in `styles.css`
  (`tests/test_design_vocabulary.py`), strict `tsconfig.json` coverage for every new JS
  module, and `make verify` compliance.

## Implementation Plan

Work is organized into **two formal GitHub stacks** (`gh stack`), one per phase, with
implementation beads under epic `mb-szim`:

### Phase 1: Plugin Availability Framework, Shared Tool Diagnostics, macOS Thin UI, and FDU Backend

- [x] **Stage 1.1 — Plugin Availability Framework, Shared External-Tool Helpers,
  Folder-Tab Seams, and macOS Thin UI** (`mb-l97b`, `mb-6kqz`, `mb-ju3i`, `mb-w6kf`):
  - Declarative `[plugin] availability = "module:callable"` in
    `plugin_loader/manifest.py`, `PluginAvailability` / `DisabledPlugin` in
    `plugin_loader/availability.py`, `DiscoveryResult.disabled` + transitive `requires`
    disabling in `plugin_loader/discovery.py`, `STATUS` column + additive JSON fields in
    `cli/plugins.py`, and `"info"` `CheckState` + automatic plugin availability checks
    in `cli/doctor.py` (`mb-l97b`).
  - Extend `tool_install.py` (`cargo`/`uv_tool` detection, shared semver and TTL
    single-flight status cache helpers reused by `gh_status.py`) and export
    `run_bounded_tool` / `stream_bounded_tool_lines` in `plugin_api.py` (`mb-6kqz`).
  - Expose `mb.fileTypes.distributionColor(key)`, fix `_place_folder_views()`
    topological chain ordering in `server.py`, and generalize `#<viewId>` folder-tab
    fragment routing in `preferredView()` (`mb-ju3i`).
  - Atomic macOS contract and thin UI update: `apps/macos/metab-contract.toml`,
    `PluginInventory.swift` (`enabled`, `availability_summary`, `remedy`),
    `PluginsPane.swift` thin disabled-row badge and copyable remedy action, Swift unit
    tests, and `tests/golden/app-contract.txt` (`mb-w6kf`).
- [x] **Stage 1.2 — `fdu` Discovery, `code_analysis` Self-Disable Wiring,
  `metab doctor`, and macOS `ToolPaths`** (`mb-ricc`):
  - Add `builtin_plugins/code_analysis/` (`manifest.toml` declaring `availability`,
    `fdu_status.py` reusing `tool_install` helpers with `FDU_MINIMUM = (0, 8, 0)`,
    capability probe, and package-manager `Remedy`, `offer.py`, `routes.py` `/status`,
    and minimal `index.js` stub).
  - Add `ToolPaths.fdu` and `RuntimeDiscovery.resolveTools` lookup (login shell `PATH`,
    Homebrew, `~/.cargo/bin`, `~/.local/bin`) in `apps/macos`.
  - Add deterministic `tests/fixtures/fdu-status/` stand-ins (mirroring
    `tests/fixtures/github-status/`), update `tests/golden/cli-doctor.tryscript.md` and
    `tests/golden/app-contract.txt`, and verify graceful self-disable when `fdu` is
    absent or below `0.8.0` and automatic enable when `fdu >= 0.8.0` is present.
- [x] **Stage 1.3 — `fdu.report/14` and `fdu.graph/1` Runners, Streaming Graph
  Aggregator, and Parity Goldens** (`mb-0siw`):
  - Implement `fdu_runner.py` (metrics report + `0.8.1` clean-subtree graph batching +
    capability-probed `--ignored=exclude` fast path + 64-bit integer normalization),
    `graph_model.py` (streaming JSONL ingestion, multi-language edge resolution, Tarjan
    SCC, blast radius, bounded symbol barcodes), `cache.py` (`plugin_cache_directory` +
    bounded LRU), and `routes.py` (`/report`, `/graph`, default `ignored=exclude`).
  - Update [Views, Models, and Routes](../../architecture/arch-views-models-routes.md),
    [Parity Registry](../../architecture/arch-parity-registry.md), and
    [Keyboard Shortcuts](../../../reference-keyboard-shortcuts.md), and add `--api` and
    `--show` golden transcripts.

### Phase 2: Code Tab, Complete FDU Tables, and `vizz` Visualizations

- [x] **Stage 2.1 — Code Tab Shell and Complete FDU Breakdown Tables** (`mb-nonl`):
  Implement lazy-loaded `code-analysis-model.js`, `code-analysis-view.js` (with
  `MetabrowserSurfaceStore` `suspend()`/`resume()`/`dispose()`), and OKLCH `styles.css`
  covering controls (defaulting to `ignored=exclude`), live `onInventoryChange` refresh,
  KPI ribbon, all 11 FDU breakdown views, click-to-open navigation, and browserless DOM
  golden.
- [x] **Stage 2.2 — Canvas2D Plate Host, Complexity Terrain, and Bow-Tie Dependency
  Well** (`mb-ikep`): Implement `plate-host.js` (2-stage memoized Canvas2D, DPR,
  `ResizeObserver`, `suspend()`/`resume()`/`dispose()`, reduced motion, calm tooltips),
  `terrain-layout.js`, and `bowtie-layout.js` with cross-filtering, blast-radius
  tracing, SCC cycle callouts, empty-state degradation, and browserless layout/hit-test
  goldens.
- [x] **Stage 2.3 — Codebase Karyotype and Symbol Micro-Locus Browser, Chrome
  Verification, and Docs** (`mb-fx18`, `mb-8iwy`): Implement `karyotype-layout.js` with
  click-to-`#Lstart-Lend` Source navigation (`mb-fx18`), focused paint-exempt Chrome
  verification (light/dark OKLCH parity, DPR canvases, surface retention switch, lazy
  loading, disposal), user guide documentation, CLI and macOS changelog fragments, and
  full `make verify` (`mb-8iwy`).

## Testing Strategy

- **Deterministic CI with and without `fdu`:** Mirror `tests/fixtures/github-status/`
  with `tests/fixtures/fdu-status/` stand-in executables so
  `tests/test_app_contract_golden.py`, `cli-doctor.tryscript.md`,
  `cli-plugins.tryscript.md`, and `--api`/`--show` goldens are 100% deterministic
  regardless of whether the host has `fdu` installed—covering healthy `0.8.1`, missing
  `fdu` (self-disabled), below-minimum `fdu` (warning + upgrade remedy), partial
  coverage, `--extract=graph` `--ignored` refusal fallback, timeout and output-cap
  refusals, and 64-bit integer normalization.
- **macOS Swift tests:** Extend `DoctorReportTests.swift`, `AppContractTests.swift`,
  `RuntimeDiscoveryTests.swift`, and `PluginsPane` / `PluginInventory` tests to verify
  disabled plugin decoding, `ToolPaths.fdu` discovery, and `"info"` doctor rows.
- **Optional live `fdu` integration tests:** Marked pytest cases automatically exercise
  real `fdu` whenever `fdu >= 0.8.0` is on `PATH`, guarding against upstream schema
  drift in `fdu.report/14` and `fdu.graph/1`.
- **Browserless interaction and layout goldens:** Run production
  `code-analysis-model.js`, `terrain-layout.js`, `bowtie-layout.js`, and
  `karyotype-layout.js` in Node, asserting default `ignored=exclude`,
  `suspend()`/`resume()`/`dispose()` lifecycle, table sorting and filtering, bounded
  coordinates, hit-testing, blast-radius traversal, and `#Lstart-Lend` navigation
  targets.
- **Focused Chrome paint verification:** Verify light and dark OKLCH rendering, DPR
  canvas sizing, calm tooltip docking, lazy module loading, surface retention switches,
  and clean resource disposal (documented as a narrow paint-only exemption in the Parity
  Registry).
- **Repository gates:** `make verify` (including `devtools/check_parity.py`,
  `devtools/check_app_contract.py`, `devtools/check_plugin_deps.py`,
  `tests/test_keymap.py`, `tests/test_views_models_routes.py`,
  `tests/test_design_vocabulary.py`, `tests/test_plugin_requirements.py`,
  `tests/test_docs_discipline.py`, Biome, and strict `tsconfig.json`) plus `swift test`
  in `apps/macos`.

## Rollout Plan

- Ship Phase 1 and Phase 2 behind the automatic `[plugin] availability` gate
  (`fdu >= 0.8.0`): users without `fdu` see the plugin listed cleanly as `Disabled` in
  `metab plugins list` and macOS **Settings → Plugins** with an install remedy, calm
  `info` status in `metab doctor` / **Check Setup…**, and zero UI changes while
  browsing; users with `fdu >= 0.8.0` gain the **Code** tab automatically.
- Because Stage 1.1 and Stage 1.2 extend `apps/macos/metab-contract.toml` additively,
  coordinate the CLI minor version bump and macOS release per
  [Choosing a Version](../../../dev-publishing.md#choosing-a-version).
- Once [jlevy/fdu#516](https://github.com/jlevy/fdu/issues/516) Track B.1
  (`--extract=graph --ignored=exclude`) and Track B.2 (`ContentUnit::Structure`
  sidecars) land in an upstream `fdu` release, the capability probe automatically
  activates the single-call graph fast path and warm structure caching with zero user
  migration.

## Post-MVP Follow-Ups

- **Folder Overview mini-section (`mb-1szj`, deferred):** Add a compact
  `code-analysis.summary` panel to Folder Overview once the **Code** tab MVP is
  validated, accompanied by hoisting `mb.folderOverview` into
  `static/plugin-sdk-views.js`, explicit built-in panel `order` constants, live
  `subscribe()`, subfolder-aware `headingAction` URLs, and
  `contributes = ["folder-overview"]`.
- **Fourth visualization candidate (Subsystem Coupling Matrix):** Optional N×N directed
  inter-directory coupling matrix (`coupling_matrix`) reusing the existing `/graph`
  payload.

## References

- [Plugin SDK Reference](../../../plugin-sdk-reference.md) and
  [Plugin System](../../architecture/arch-plugin-system.md)
- [Files Interface](../../architecture/arch-interface-files.md),
  [Views, Models, and Routes](../../architecture/arch-views-models-routes.md), and
  [Parity Registry](../../architecture/arch-parity-registry.md)
- [App Contract](../../architecture/arch-app-contract.md) and
  [macOS App](../../architecture/arch-macos-app.md)
- [Design System](../../../design-system.md) and
  [Rendering Large Content](../../../arch-large-content-rendering.md)
- [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md) (external CLI
  subprocesses, `gh_status.py`, `metab doctor`, and macOS `ToolPaths` precedent)
- [Phase 2 Surface Retention Architecture](../done/plan-2026-12-29-phase2-surface-retention-architecture.md)
  (`MetabrowserSurfaceStore` `suspend()`/`resume()`/`dispose()` contract)
- [Rebuild the Swappable Inventory Backend on fdu](plan-2026-12-01-swappable-inventory-backend-on-fdu.md)
  (decoupled core inventory-swap track)
- [jlevy/fdu#516](https://github.com/jlevy/fdu/issues/516) (upstream `fdu` roadmap,
  including Track B.1 `--extract=graph --ignored=exclude` and Track B.2
  `ContentUnit::Structure` sidecars)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
