# Feature: External-CLI Plugin Telemetry, Health, and Diagnostics Platform

**Date:** 2026-12-31 (last updated 2027-01-01)

**Author:** Drafted with LLM assistance for the maintainer’s review

**Status:** Draft (platform plan; ready for review before implementation)

## Overview

Provide one declarative platform contract so any built-in plugin backed by an external
CLI binary (`fdu` today; keyword-search tools like `rg`, linters, or AST analyzers
tomorrow) automatically plugs into:

1. **MenuMeter and Event Log telemetry** as its own call type and tool tag (`fdu`, `rg`,
   `gh`, `git`), with live in-flight bricks, throughput accounting, `Server-Timing`
   spans, and pluggable human-readable command summaries;
2. **Declarative dependency checks, graceful degradation, `metab doctor`, `/api/health`,
   and `GET /api/tools`** from a single `[[external_tool]]` manifest block instead of
   per-plugin status boilerplate; and
3. **Thin native macOS discovery and setup diagnostics** with generic trusted tool
   directory forwarding so future CLI plugins work in Finder-launched servers and **Help
   → Check Setup…** / **Settings → Plugins** with zero per-plugin Swift code.

## Goals

- Surface external CLI calls (`fdu`, future `rg` keyword search, linters) in the
  MenuMeter header conveyor, popover sparkline, in-flight indicator, and Event Log views
  with a dedicated semantic channel (`Tools`) and per-tool tags (`fdu`, `rg`) and
  filtering (`?tool=fdu`).
- Keep Event Log record schema at `v: 1` (zero breaking log format migration) and
  satisfy every OKLCH gamut, contrast, and hue-separation invariant enforced by
  `tests/test_design_vocabulary.py` and `tests/test_plugin_design_consistency.py`.
- Replace imperative per-plugin status and remedy boilerplate (such as the 444-line
  `code_analysis/fdu_status.py`) with declarative `[[external_tool]]` entries in
  `manifest.toml` backed by one shared `ExternalToolRegistry`.
- Surface runtime external-tool failures cleanly in `/api/health` without falsely
  degrading local folders whose optional plugins are absent, and expose `GET /api/tools`
  for `metab api` parity.
- Remove hardcoded `fdu` paths and UI rows from `apps/macos/` in favor of generic
  trusted user-tool directory forwarding so future CLI plugins need no macOS Swift
  changes.

## Non-Goals

- Allowing plugins to register arbitrary custom MenuMeter bar colors (which breaks the
  bounded OKLCH contrast and hue-separation guarantees of the 14 px header meter).
- Bundling third-party native binaries inside the `metabrowser` wheel or macOS app
  bundle.
- Running live subprocess probes inside `GET /api/health` (which remains strictly
  in-memory).
- Supporting `[[external_tool]]` on JS-only operator-directory (`local:`) plugins
  (matching the existing `data_hook` and `availability` trust boundary).
- Migrating `builtin_plugins/github/gh_status.py` onto `[[external_tool]]`: `gh`
  performs networked authentication and OAuth-scope probing (`gh auth status`), owns the
  top-level `"github"` contract in `apps/macos/metab-contract.toml`, and exposes
  `POST /api/plugin/github/status`; `[[external_tool]]` is strictly local and offline,
  while `gh` can optionally share `register_tool_semantics` and `tool = "gh"`
  (`meter_channel = "api"`) tagging.

## Background

Today, `git` and `gh` have bespoke telemetry and diagnostics plumbing (`git/process.py`,
`github/gh.py`, `event_log.classify_provider`, `event_log_semantics.describe_item`,
`server_timing._git_processes`), whereas `code-analysis`’s `fdu` subprocesses hit four
gaps that every future CLI plugin (such as a `rg`-backed keyword search plugin) would
inherit:

1. **Invisible in MenuMeter:** `plugin_subprocess.py` emits `kind = "subprocess"` spans
   with no `traffic` or `tool` attribute; `event_log._span_category()` drops untagged
   local subprocesses, and `health-status.js` gates the closed header conveyor on
   `["api", "git_sync"]`. Even a multi-second, 23 MB `fdu --extract=graph` run paints
   zero bricks and zero in-flight activity.
2. **No per-tool tag, filter, or semantics:** Event Log rows label plugin CLI calls
   generically as `"local"` / `"subprocess"` with raw argument dumps, and
   `server_timing` tracks only `_git_processes`.
3. **Imperative status boilerplate:** `code_analysis/fdu_status.py` duplicates
   stat-keyed caching, sync/async probes, version comparison, and `Remedy` assembly.
4. **Hardcoded macOS tool wiring:** `apps/macos/Sources/` still names `fdu` explicitly
   in `ToolPaths.fdu` (`Runtime.swift`), `find("fdu", ...)` (`RuntimeDiscovery.swift`),
   and an `fdu` `GridRow` (`CLISetupPane.swift`).

## Design

### Two-Tier Telemetry Model: Bounded Channel + Extensible Tool Tag

Assigning every plugin binary an arbitrary meter color would crowd the cool hue arc and
violate `test_design_vocabulary.py`. Instead, separate the **visual meter channel**
(fixed semantic palette) from the **tool tag** (unbounded, plugin-declared):

1. **Dedicated MenuMeter channel `tool` (label: `Tools`):**
   - Extend `TrafficCategory` to `Literal["api", "git_sync", "tool", "local", "link"]`
     across `event_log.py`, `event_log_views.py`, `health-status.js`, and
     `builtin_plugins/event_log/`.
   - Define `--meter-tool`, `--meter-tool-bg`, and `--meter-tool-text` in
     `static/styles.css` as a chromatic teal-cyan at OKLCH hue `195°` (`>= 45°` from
     `api` at `255°`, `git_sync` at `305°`, and Cloud green at `149.18°` with `45.82°`
     clearance, and `>= 75°` from error red at `27.2°`; `>= 3.0:1` graphic contrast and
     `>= 4.5:1` chip text contrast in Light and Dark themes).
     Keep Light-theme bar chroma strictly inside the sRGB gamut ceiling at hue `195°`
     (max in-gamut chroma is `C = 0.088` at `L = 52%`, so target `L ~ 52–55%`,
     `C <= 0.085` in Light and `L ~ 72–74%`, `C <= 0.115` in Dark).
     Update `test_design_vocabulary.py` to enforce pairwise `>= 45°` hue separation
     across chromatic meter bars (`C >= 0.04`) and `>= 45°` from Cloud green, while
     preserving `--meter-local` as neutral (`C <= 0.02`) at `>= 50°` from Cloud green.
   - Align with the 8-bar / 10 s / 4 m MenuMeter architecture (`ACTIVITY_BUCKET_S`,
     `ACTIVITY_WINDOW_S`, `headerBarCount`, `popoverBarCount`, and `monitor.stop()`
     listener unbinding in `event_log.py` and `static/health-status.js`).
   - Stack bars bottom-to-top as `Git Sync` → `API` → `Tools` → `Errors` → `Local`
     (`reconcileLiveBrickOrder` append order `git_sync → api → tool → error → local`;
     `planActivityBarTicks` tie-break `error → api → gitSync → tool → local`).
   - Include `"tool"` in the closed-popover header conveyor active set
     (`["api", "git_sync", "tool"]`) so heavy local CLI work animates live without
     waking the conveyor for idle loopback HTTP requests.
     In offline mode, `Tools` stays active (not struck through) because local binaries
     continue working offline.
   - **Local-folder live wake-up:** On `mode === "folder"`, `health-status.js` polls
     `/api/health` only every `FOLDER_POLL_MS` (30 s) when idle, so a 1–5 s `fdu` scan
     would finish inside the sleep interval without animating live bricks.
     Wake MenuMeter cleanly whenever a `tool` span stays open past ~250 ms—via a
     throttled `health.update` hint on the existing `/api/events` SSE stream or a
     delayed `MetabrowserNetworkStatus.checkNow()` nudge from
     `fetchPluginDataStream`—adding zero extra HTTP connections and zero work when idle
     or when `fdu` is absent.
   - Each declared tool chooses a vetted `meter_channel` (`"tool"` default; `"api"` for
     remote API CLIs like `gh`; `"git_sync"` for remote VCS), guaranteeing badge/chart
     color parity by construction.

2. **Extensible `tool` tag, `ActivityMeter` breakdown, and pluggable semantics:**
   - Stamp `attrs.tool`, `attrs.plugin`, `attrs.traffic`, and `attrs.provider` on
     `kind = "subprocess"` spans (preserving event-log schema `v: 1`, whose
     `attrs.additionalProperties` is `true`).
   - Meter every span carrying `attrs.tool` or explicit `attrs.traffic`, recording
     `stdout_bytes` as `bytes_in`.
   - Extend `ActivityMeter` bucket tuples additively to 7 elements
     `[api_ok, git_sync_ok, error_count, local_count, bytes_in, bytes_out, tool_ok]`
     (appending `tool_ok` at index 6 so existing 6-tuple fixtures degrade via
     `tuple[6] ?? 0`), shift per-bucket `dict[str, [ok, errors, bytes_in]]` tool maps
     alongside `_buckets` in `_advance_locked` so per-tool counts expire accurately out
     of the 4 m rolling window, extend `in_flight` with `tool` and `by_tool` (capped at
     `ACTIVITY_IN_FLIGHT_NAMES_LIMIT`), and summarize per-tool totals cleanly
     (`"4m: 3 tools (fdu: 3) · 12 local"`). Update `health-status.js` to loop
     `< bucket.length` in `hasRecentBucketActivity` and include `inFlight?.tool` in
     `nextDelayMs()`.
   - Serialize `tool` on `EventRow`, render the tool tag (`fdu`, `rg`, `gh`, `git`) as
     the row badge tinted by `data-traffic`, support `?tool=<id>` filtering in
     `/api/event-log` and Event Log views, and promote `"tool"` subprocesses in
     `_elidable_wrapper_jobs()` when filtering by `traffic=tool` (without auto-including
     `"link"`).
   - Replace the closed `if program == "gh" ... elif program == "git"` dispatch in
     `event_log_semantics.py` with a `register_tool_semantics(tool_id, parser)` registry
     plus a generic POSIX flag/operand fallback, and generalize `server_timing.py` from
     `_git_processes` to per-tool `_tool_processes` (`fdu;dur=...;desc="2 processes"`),
     keeping `git_process_started()` as a thin alias and updating
     `tests/test_server_timing.py`’s metric regex for `[a-z0-9_-]+` tokens.

3. **Unified subprocess API (`plugin_subprocess.py` + `plugin_api.py`):**
   - Expose `run_plugin_cli(tool_id, args, ...)` and
     `stream_plugin_cli_lines(tool_id, args, *, on_line, ...)` over the existing
     process-group, chunk-cap, and disconnect-reap engine.
   - Automatically resolve the registered binary, stamp `tool`/`plugin`/`traffic` span
     attrs, enter `server_timing.phase(tool_id)` and `tool_process_started(tool_id)`,
     redact host paths in logged args and stderr tails, and report runtime failure or
     recovery transitions to `ExternalToolRegistry`.

### Declarative External Tools, Doctor, Health, and macOS Discovery

1. **`[[external_tool]]` in `manifest.toml` (`plugin_loader/manifest.py`):**
   - Declares `id`, `binary`, `display_name`, `required` (`true` self-disables plugin
     when unmet; `false` keeps plugin enabled in degraded mode), `min_version`,
     `version_args`, `version_regex`, `meter_channel`, `missing_state` (`"info"` or
     `"warning"`), `impact`, `unaffected`, `install_url`, `install_command`,
     `upgrade_commands`, and optional Python escape hatches (`capability_probe`,
     `semantics`).
   - Enforce strict manifest validation: `id` matches `^[a-z][a-z0-9_-]{0,31}$`;
     `binary` is a bare executable basename (`^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$`, no
     path separators, resolved strictly via `shutil.which`); `version_args` is a bounded
     list (no shell); `version_regex` is length-bounded or defaults to
     `tool_install.parse_release_tuple`; `meter_channel` is strictly
     `Literal["tool", "api", "git_sync"]`.
   - Allow multiple plugins to reference the same tool `id` when `binary` and
     `meter_channel` agree (probing the binary once and evaluating each plugin’s
     `min_version` floor independently), while rejecting conflicting `binary` or
     `meter_channel` definitions at discovery time.
2. **`ExternalToolRegistry` (`src/metabrowser/external_tools.py`):**
   - Owns one stat-signature cache (`realpath`, `mtime_ns`, `size`) shared across sync
     discovery and async runtime, synthesizes `ToolStatus` and `PluginAvailability` via
     `tool_install.py`, and feeds `metab doctor` and `metab plugins list`/`show`
     automatically.
   - **Startup-latency guard:** `discover_plugins()` runs at server module import time,
     so missing binaries (`shutil.which(binary) is None`) spawn zero subprocesses,
     present binaries run `--version` concurrently with a bounded timeout, and
     `capability_probe` (such as probing `fdu --capabilities` or supported
     `--graph-lang` dialects) runs lazily on first tool use, `metab doctor`, or
     `GET /api/tools`—never during server import.
   - Shrinks `code_analysis/fdu_status.py` to its narrow capability probe (and retires
     `[plugin] availability` if no non-CLI caller remains).
3. **Runtime health and parity route:**
   - `GET /api/health` reads `ExternalToolRegistry.runtime_health_subsystems()` in
     memory only: absent optional tools (`missing_state == "info"`) never degrade a
     local folder, while an *enabled* tool that subsequently disappears or repeatedly
     fails at runtime emits `tool:<id>` degraded health (`depends_on_remote = False`)
     until the next successful call.
   - Update `health-status.js::describeHealth()` to distinguish local degraded
     subsystems (`dependsOnRemote !== true`, including `tool:<id>`) from remote
     subsystems so a degraded local binary on `mode === "folder"` surfaces its own local
     summary rather than the remote copy
     `"Some remote updates are slow or unavailable."`.
   - Add `GET /api/tools` returning cached `ToolStatus` (refreshing only on `?fresh=1`)
     for core (`git`) and all discovered `[[external_tool]]` entries (including disabled
     plugins and remedies), pinned in `arch-views-models-routes.md`,
     `arch-parity-registry.md`, and a deterministic `PATH`-fixture golden transcript.
4. **Zero-boilerplate macOS tool discovery (`apps/macos/`):**
   - Replace hardcoded `ToolPaths.fdu` (`Sources/ShellCore/Runtime/Runtime.swift`),
     `find("fdu", ...)` (`Sources/ShellCore/Runtime/RuntimeDiscovery.swift`), the `fdu`
     row and `RuntimeModel.refreshAdvice` copy
     (`Sources/Metabrowser/CLISetupPane.swift`) with generic trusted user-tool directory
     forwarding in `ChildEnvironment.swift`.
   - Add `ExecutableTrust.directoryRefusal(_ path: String)` in
     `Sources/ShellCore/Setup/ExecutableTrust.swift` (since `ExecutableTrust.refusal()`
     requires regular files and rejects directories) and preserve safe `PATH`
     precedence: keep Homebrew `git`/`gh` directories ahead of `/usr/bin` (avoiding
     `admin` group-write refusal on standard Homebrew prefixes), then system paths
     (`/usr/bin:/bin:/usr/sbin:/sbin`), and **append** generic trusted user-tool
     directories (`~/.local/bin`, `~/.cargo/bin`, `uv tool dir --bin`, and
     `directoryRefusal`-verified login-shell bin directories) **after** system paths so
     no user directory can shadow `git`, `gh`, `ssh`, or system binaries.
   - **Help → Check Setup…** (`Sources/Metabrowser/CheckSetupPane.swift`) and **Settings
     → Plugins** (`Sources/Metabrowser/PluginsPane.swift`) already render every
     `[[external_tool]]` check, status, reason, and copyable **Copy Fix** remedy
     dynamically from `metab doctor --json` and `metab plugins list --json`.

## Implementation Plan

### Phase 1: Declarative `[[external_tool]]` Manifest and `ExternalToolRegistry`

- [ ] Add `ExternalToolSpec` (`[[external_tool]]`) to `plugin_loader/manifest.py`, build
  `src/metabrowser/external_tools.py` (`ExternalToolRegistry` with unified sync/async
  stat-keyed cache, concurrent bounded probing, and `PluginAvailability` synthesis), and
  wire `discovery.py`, `cli/doctor.py`, and `cli/plugins.py`.
- [ ] Migrate `builtin_plugins/code_analysis` from imperative `fdu_status.py` onto
  `[[external_tool]]` + narrow capability probe (retiring unused `[plugin] availability`
  if zero callers remain) and update `cli-doctor` and `cli-plugins` goldens.

### Phase 2: `Tools` MenuMeter Channel, Per-Tool Tags, `run_plugin_cli`, and Semantics

- [ ] Backend telemetry: add `"tool"` to `TrafficCategory`, extend `ActivityMeter`
  (7-element bucket tuple appending `tool_ok` at index 6, per-bucket rolling tool maps,
  `in_flight.tool`, `in_flight.by_tool`), add `tool` field and `?tool=` filter in
  `event_log_views.py` / `event_log_route.py`, add `register_tool_semantics` + `fdu`
  semantics in `event_log_semantics.py`, generalize `server_timing.py` (preserving
  `git_process_started()` alias and `[a-z0-9_-]+` regex in `test_server_timing.py`),
  expose `run_plugin_cli` / `stream_plugin_cli_lines` in `plugin_subprocess.py` +
  `plugin_api.py`, and migrate `code_analysis/fdu_runner.py`.
- [ ] Frontend MenuMeter and Event Log UI: add gamut-verified `--meter-tool*` tokens
  (hue `195°`, Light `C <= 0.085`, Dark `C <= 0.115`) in `styles.css` + updated
  `tests/test_design_vocabulary.py` invariants; wire `Tools` channel, 8-bar header
  conveyor, offline persistence, local-folder live wake-up past `FOLDER_POLL_MS`,
  local-vs-remote `describeHealth()` summary copy, `nextDelayMs()` `inFlight?.tool`, and
  4 m per-tool tooltips in `health-status.js`; render tool-tag badges and `?tool=`
  filter in `builtin_plugins/event_log/`; add browserless DOM session tests and update
  architecture docs and goldens.

### Phase 3: Runtime Tool Health in `/api/health` and `GET /api/tools` Parity Route

- [ ] Feed runtime failure and recovery signals from `run_plugin_cli` into
  `ExternalToolRegistry.runtime_health_subsystems()` → `GET /api/health` (keeping absent
  optional tools `online` and marking tool subsystems `depends_on_remote = False`), and
  add `GET /api/tools` (cached by default, `?fresh=1` on demand) with parity row and
  deterministic `PATH`-fixture `cli-api-tools.tryscript.md` golden.

### Phase 4: Generic macOS Tool-Directory Discovery and Cleanup

- [ ] Add `ExecutableTrust.directoryRefusal(_ path: String)`
  (`Sources/ShellCore/Setup/ExecutableTrust.swift`), replace `ToolPaths.fdu`
  (`Sources/ShellCore/Runtime/Runtime.swift`), hardcoded `find("fdu", ...)`
  (`Sources/ShellCore/Runtime/RuntimeDiscovery.swift`), and the hardcoded `fdu` row and
  `RuntimeModel.refreshAdvice` copy (`Sources/Metabrowser/CLISetupPane.swift`) with
  safe-precedence user-tool directory forwarding in `ChildEnvironment.swift` (appending
  trusted user bin directories after `systemPath` so they cannot shadow
  `git`/`gh`/`ssh`), and update Swift tests (`apps/macos/metab-contract.toml` only if
  wire fields change).

## Testing Strategy

- **Unit and contract tests:** Manifest validation and tool-ID collision rejection,
  `ExternalToolRegistry` cache/remedy/degraded-mode behavior, `ActivityMeter` bucket and
  `by_tool` accounting, `Server-Timing` multi-tool counts, and runtime failure/recovery
  transitions in `/api/health`.
- **Design-system and parity gates:** `tests/test_design_vocabulary.py` (OKLCH gamut,
  contrast, and `>= 45°` / `>= 75°` hue separation for `--meter-tool`),
  `tests/test_plugin_design_consistency.py` (badge/chart parity),
  `devtools/check_parity.py`, `devtools/check_app_contract.py`, and tryscript goldens
  for `cli-doctor`, `cli-plugins`, `cli-api-tools`, and Event Log views.
- **Browser and macOS tests:** Browserless DOM sessions for `health-status.js` and
  `event-log-views.js` plus `swift test` in `apps/macos`.

## Rollout Plan

- Phases 1–3 are internal server/shell/built-in-plugin contracts that ship atomically
  with zero external breaking change (Event Log records stay `v: 1`).
- Phase 4 updates `apps/macos/metab-contract.toml` and `apps/macos/Sources/` together in
  one commit following
  [Choosing a Version](../../../dev-publishing.md#choosing-a-version).

## Open Questions

- Should the MenuMeter legend show the `Tools` chip always, or only when at least one
  enabled plugin declares a `meter_channel = "tool"` binary?
- Should local-folder MenuMeter wake-up use a server-emitted throttled `health.update`
  on `/api/events` (covering every tool caller automatically) or a client-side nudge
  inside `mb.fetchPluginDataStream` (zero SSE traffic)?

## References

- [Structured Event Log Plan](plan-2026-11-19-structured-event-log.md)
- [Plugin System](../../architecture/arch-plugin-system.md) and
  [Plugin SDK Reference](../../../plugin-sdk-reference.md)
- [App Contract](../../architecture/arch-app-contract.md) and
  [macOS App](../../architecture/arch-macos-app.md)
- [Design System](../../../design-system.md)
- [FDU-Backed Code Analysis Plugin](plan-2026-12-29-fdu-code-analysis-extension.md)
- [Incremental Tally Progress for CLI-Backed Plugins](plan-2026-12-31-progressive-plugin-tallies.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
