# Feature: Incremental Tally Progress for CLI-Backed Plugins

**Date:** 2026-12-31 (last updated 2026-12-31)

**Author:** Drafted with LLM assistance for the maintainer’s review

**Status:** Draft (platform plan; ready for review before implementation)

## Overview

Give slow, subprocess-backed plugins (starting with `code-analysis` using `fdu` and
`git`, and generalizing to future keyword-search, linter, and indexing plugins) the same
calm, numeric-tally incremental progress UX that Metabrowser’s directory crawl already
provides. Instead of stalling on a silent placeholder while a cold scan runs, streaming
data hooks emit throttled measured counts (such as `1,240 of 2,110 files graphed`,
`480 of 861 commits scanned`, or `1,420 files searched · 38 matches`) over an opt-in
terminating NDJSON stream on the same HTTP route, with automatic graceful fallback to
Metabrowser’s delayed shape placeholder when an upstream binary buffers until exit.

## Goals

- Provide one consumer-agnostic server and browser SDK primitive so any plugin running a
  long CLI or indexing job gets incremental measured-tally progress with minimal
  boilerplate.
- Preserve Metabrowser’s loading-state invariants from
  [Design System](../../../design-system.md) and `tests/test_loading_states.py`: zero
  visible loading prose (`"Loading…"`, `"Scanning…"`), SDK-owned markup only, delayed
  quiet period (`--loading-state-delay`) without delay resets, and in-place refresh over
  rendered content.
- Keep zero extra HTTP connections per request, full compatibility with pinned Git
  revisions, and full CLI parity (`metab api` captures terminating NDJSON streams and
  plain JSON requests remain unchanged).
- Eliminate the cold-start waiting blind spots in `code-analysis` (`/history` and
  `/graph`) immediately on `fdu 0.8.1`, while establishing a clean capability-probed
  upgrade path for future upstream `fdu` pipe progress on `/report`.
- Support streaming partial result batches alongside tallies so future full-text keyword
  search (`plan-2026-07-17-scalable-file-search.md`, Phase 3) can render early matches
  while searching.

## Non-Goals

- Modifying Metabrowser’s core directory inventory SSE bus (`/api/events`) to carry
  plugin-private request progress.
- Adding synthetic progress bars, percentage estimates, or unmeasured status text.
- Requiring a breaking upstream `fdu` upgrade before `/graph` and `/history` gain live
  tallies.
- Replacing `metab`’s standard JSON response format for callers that do not request
  streaming.

## Background

Read-only measurements on this checkout (`fdu 0.8.1`, `--cache=off`, 2,110
graph-eligible source files, 207 retained directories, 7,893 total commits, 861
first-parent commits) explain why a cold **Code** tab feels opaque today:

| Route | Cold Wall Time | First Streamable Output | Real Incremental Unit |
| --- | --- | --- | --- |
| `/api/plugin/code-analysis/report` | ~0.8 s | Buffers until exit (`fdu 0.8.1` omits `--progress` on pipes) | None on `fdu 0.8.1` (Tier 1 quiet placeholder; warm runs reuse sidecars) |
| `/api/plugin/code-analysis/graph` | ~5.3 s | ~49 ms inside `fdu --extract=graph --format=jsonl` | Files graphed (`N of 2,110 files graphed` in fallback mode; `~N files graphed` in native mode); 36 sequential depth-1 fallback spawns account for ~3.5 s (66%) of cold wall time |
| `/api/plugin/code-analysis/history` | ~44.7 s | ~296 ms inside `git log --first-parent -z --numstat` | Commits scanned (`N of 861 commits scanned`); `git rev-list --count --first-parent HEAD` yields the exact denominator in ~76 ms |

Today, `code-analysis` buffers all stdout to EOF in `git_history.py` and exposes only a
bare completion future from `ProjectionCache` in
`src/metabrowser/builtin_plugins/code_analysis/cache.py`. The browser sees nothing until
the entire subprocess completes, and `git_history.py`’s cold `--first-parent` walk can
exceed its current timeout on multi-year histories.

## Design

### Transport: Opt-In Terminating NDJSON on the Same Data-Hook Route

Rather than multiplexing plugin work onto `/api/events` (which returns `409` on Git
pins, shares the inventory `_EventBus` queue budget, and cannot be golden-pinned via
`metab api`), adding extra per-view SSE connections (which compete for the browser’s
6-connection HTTP/1.1 origin budget documented in
[Live Delivery](../../architecture/arch-live-delivery.md)), or polling a secondary
`/progress` endpoint (which doubles requests and clutters the Event Log), each
progressive data hook supports an opt-in terminating NDJSON stream on the same route:

- Plain `GET /api/plugin/<plugin>/<route>` returns standard `application/json`
  (unchanged for existing clients and `metab api`).
- Requests carrying `Accept: application/x-ndjson` or `?stream=1` return
  `StreamingResponse(..., media_type="application/x-ndjson")` with
  `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
- Stream frames use one small envelope:
  - `{"type": "progress", "progress": {...}}`
  - `{"type": "batch", "data": ..., "progress": {...}}` (optional partial results, such
    as keyword-search hits)
  - `{"type": "result", "data": ...}` or
    `{"type": "error", "status": <int>, "error": {...}}` (exactly one terminal frame)
- `TimedGZipMiddleware` (`src/metabrowser/server_timing.py`) must exempt
  `application/x-ndjson` (matching Starlette’s `text/event-stream` exemption) so small
  progress frames are never buffered inside zlib until EOF.

### Measured-Tally UX Contract

All progress rendering routes through `static/plugin-sdk-views.js` so
`tests/test_loading_states.py` and
`tests/test_design_vocabulary.py::test_only_the_sdk_constructs_browser_progress_markup`
hold by construction:

- **Tier 1 (buffered or before first record):** Mount the delayed missing shape or
  delayed neutral spinner with an accessible `aria-label` and zero visible prose.
  Fast cached replies settle inside `--loading-state-delay` and paint nothing.
- **Tier 2 (streaming measured tally):** Upgrade the same mounted slot in place via
  `renderIndexProgress` once `count > 0`, preserving `--loading-state-delay` without
  resetting animation timing:
  - Known denominator: `480 of 861 commits scanned`, `1,240 of 2,110 files graphed`.
  - Unknown denominator: `~1,240 files graphed` (or exact `1,240 files graphed` when
    `approximate` is false).
  - Optional secondary measured count (`detail` on `MetabrowserIndexProgress`):
    `1,420 files searched · 38 matches`.
- **State progress once:** Each independent async workload owns one status slot—top
  status for `/report` while empty, Complexity Contours and Hotspots for `/graph`, and
  Code River for `/history`. Same-scope refreshes keep rendered content in place.

### Components

1. **Server progress module (`src/metabrowser/plugin_progress.py`, re-exported via
   `plugin_api.py`):**
   - `ProgressSnapshot`: frozen dataclass mirroring `MetabrowserIndexProgress` (`count`,
     `total`, `unit`, `plural_unit`, `verb`, `approximate`, `show_unit`, `detail`) with
     no free-form visible prose field.
   - `ProgressReporter`: throttled reporter (`set_total`, `report`, `advance`,
     `emit_batch`) that delivers the first count, denominator discovery, batches, and
     terminal frame immediately while coalescing high-rate loops (for example, 50,000
     JSONL lines) to a calm cadence.
   - `ProgressiveCache[T]`: generalizes `code_analysis/cache.py::ProjectionCache` into
     core `plugin_api.py` with bounded TTL LRU, single-flight deduplication, root-change
     invalidation, latest-wins per-subscriber queues (`maxsize=1`), mid-flight join
     (reattaching readers immediately see `latest_progress`), and configurable
     `cancel_when_orphaned` (`False` for shared repo-wide caches such as `fdu`/`git`;
     `True` for ephemeral per-query searches such as `rg` so keystroke aborts kill the
     subprocess group immediately).
   - `progressive_response(request, runner, *, error_mapper)`: negotiates JSON versus
     NDJSON streaming cleanly.
2. **Subprocess streaming (`src/metabrowser/plugin_subprocess.py` and
   `src/metabrowser/git/process.py`):**
   - Reuse `stream_bounded_tool_lines` for line-oriented streams (`fdu --extract=graph`,
     `rg --json`).
   - Add a bounded NUL-delimited token streamer (`stream_bounded_tool_tokens` /
     `stream_git_nul_tokens`, generalizing `git/pulse.py`’s helper) so `git_history.py`
     streams `git log -z --numstat` commits without buffering to EOF.
   - Add an optional typed `on_stderr_line` hook (mirroring `git/progress.py`) for
     future structured pipe progress from upstream CLIs without exposing raw stderr.
3. **Browser SDK (`src/metabrowser/static/plugin-sdk-views.js` and `types.d.ts`):**
   - `mb.fetchPluginDataStream(plugin, route, params, opts)`: requests
     `Accept: application/x-ndjson`, parses either `application/json` (cached/fallback)
     or NDJSON lines via `ReadableStream`, coalesces `onProgress` on animation frames,
     forwards `onBatch`, and rejects with the exact `RequestError` contract of
     `fetchPluginData`.
   - `mb.createTallyProgress(host, opts)`: reusable helper managing Tier 1 → Tier 2
     in-place upgrades and disposal (zero eager shell bytes; registered as an accessible
     sink in `tests/dom/reader-message-literals.mjs`).
   - Additive optional `detail` count formatting in `formatIndexProgressText`.

### Upstream `fdu` Opportunity

`fdu 0.8.1` already streams `--extract=graph --format=jsonl` line by line, so `/graph`
and `/history` gain live tallies immediately with zero upstream changes.
For `/report` (which buffers stdout until completion and omits `--progress` on pipes), a
general upstream `fdu` flag (such as `--progress=jsonl` emitting throttled JSONL
progress records on `stderr` even on non-TTY pipes) would benefit all script and IDE
embedders. Once available, `fdu_status` can capability-probe it and upgrade `/report`
from Tier 1 to Tier 2 automatically.

## Implementation Plan

### Phase 1: Core Progressive Tally Platform

- [ ] Exempt `application/x-ndjson` from buffering in `TimedGZipMiddleware`
  (`src/metabrowser/server_timing.py`), add `src/metabrowser/plugin_progress.py`
  (`ProgressSnapshot`, `ProgressReporter`, `ProgressiveCache`, `progressive_response`)
  and NUL-token streaming in `plugin_subprocess.py` / `git/process.py`, re-export via
  `plugin_api.py`, and cover throttling, mid-flight join, orphan cancellation, and
  `metab api` capture with ASGI unit tests.
- [ ] Add `mb.fetchPluginDataStream`, `mb.createTallyProgress`, and `detail` formatting
  to `src/metabrowser/static/plugin-sdk-views.js` and `types.d.ts`; register the
  accessible sink in `tests/dom/reader-message-literals.mjs`; add browserless DOM
  session golden and `tests/test_loading_states.py` coverage.

### Phase 2: Code Analysis Streaming Tallies and Cold-Load Speedup

- [ ] Migrate `git_history.py` to NUL-token streaming with
  `git rev-list --count --first-parent HEAD` denominator discovery, `ProgressiveCache`,
  and `progressive_response` (`N of M commits scanned`), and tune the cold first-parent
  history timeout/bounds so multi-year repos do not silently fall back.
- [ ] Migrate `fdu_runner.py` to `ProgressiveCache` and `ProgressReporter`
  (`N of M files graphed`), bound mixed depth-1 fallback concurrency with
  `asyncio.Semaphore(4)` to cut cold `/graph` latency, wire `progressive_response` on
  `/graph` and `/report`, and update parity docs and API goldens.
- [ ] Wire `code-analysis-view.js`, `code-river-panel.js`, and
  `complexity-contours-panel.js` to `mb.fetchPluginDataStream` and
  `mb.createTallyProgress`, keeping rendered content in place on same-scope refreshes,
  and pin Tier 1 → Tier 2 transitions in browserless session goldens.

### Phase 3: Upstream `fdu` Pipe Progress and Future Consumers

- [ ] File an upstream `fdu` feature request for pipe-safe structured progress on
  `stderr` (`--progress=jsonl`), then capability-probe it in `code-analysis` to unlock
  live file tallies on `/report`.
- [ ] Adopt `progressive_response` (`batch` + `progress`, `cancel_when_orphaned=True`),
  `mb.fetchPluginDataStream`, and `mb.createTallyProgress` in full-text keyword search
  ([Scalable File Search](plan-2026-07-17-scalable-file-search.md), Phase 3).

## Testing Strategy

- **Server unit and ASGI tests:** Verify `TimedGZipMiddleware` flushes/exempts
  `application/x-ndjson`, `ProgressReporter` throttling, `ProgressiveCache` mid-flight
  join and `cancel_when_orphaned` subprocess-group termination, and `metab api`
  terminating NDJSON transcript capture.
- **Browserless JS sessions and goldens:** Pin `mb.fetchPluginDataStream` (both JSON and
  NDJSON replies, mid-stream error, abort), `mb.createTallyProgress` (Tier 1 → Tier 2
  without remounting the delayed host), and Code Analysis live-tally hydration.
- **Repository gates:** `make verify`, including `tests/test_loading_states.py`,
  `tests/test_design_vocabulary.py`, `devtools/check_parity.py`, and zero eager shell
  startup bytes.

## Rollout Plan

- Phase 1 ships consumer-agnostic primitives with zero user-visible change.
- Phase 2 enables incremental tallies automatically for `code-analysis` whenever `fdu`
  is active; plain JSON API callers remain unaffected.
- Phase 3 upgrades `/report` automatically once an upstream `fdu` release adds pipe-safe
  progress, and supplies the streaming backbone for keyword-search plugins.

## Open Questions

- Should `git_history.py` bound cold `--first-parent --numstat` by commit count or time
  horizon (for example, newest 1,500 mainline commits) alongside streaming tallies so
  huge monorepos finish reliably within a bounded wall-clock budget?
- Should `agents` and `git-pulse` migrate their hand-rolled tally DOM onto
  `mb.createTallyProgress` in a follow-up cleanup once Phase 1 lands?

## References

- [Design System](../../../design-system.md) (Progress and Loading States, Refreshing
  Content)
- [Live Delivery](../../architecture/arch-live-delivery.md) (connection budget and
  disconnect invariants)
- [Plugin System](../../architecture/arch-plugin-system.md) and
  [Plugin SDK Reference](../../../plugin-sdk-reference.md)
- [FDU-Backed Code Analysis Plugin](plan-2026-12-29-fdu-code-analysis-extension.md)
- [External-CLI Plugin Telemetry, Health, and Diagnostics](plan-2026-12-31-external-cli-plugin-platform.md)
- [Scalable File Search](plan-2026-07-17-scalable-file-search.md)
- [jlevy/fdu#516](https://github.com/jlevy/fdu/issues/516)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
