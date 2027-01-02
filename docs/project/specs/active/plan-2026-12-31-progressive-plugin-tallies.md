# Feature: Incremental Tally Progress for CLI-Backed Plugins

**Date:** 2026-12-31 (last updated 2027-01-01)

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
- Preserve strict graceful isolation and effortless navigation: zero eager startup
  bytes, zero extra work when `fdu` is absent or on non-Code views, immediate stream
  cancellation on tab or folder `suspend()` so the browser’s 6-connection HTTP/1.1
  budget is never starved, and instant cache hits when navigating back to visited
  folders.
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
- **Pre-stream vs. mid-stream errors:** Failures discovered before headers flush (bad
  query parameters `400`, missing directory `404`, pinned Git revision `409`,
  unavailable tool `503`) return normal non-2xx HTTP JSON responses.
  Reserve the NDJSON `{"type": "error", ...}` terminal frame strictly for failures that
  occur after HTTP 200 streaming headers have been sent.
- **`TimedGZipMiddleware` exemption:** Starlette’s `GZipResponder`
  (`IdentityResponder.send_with_compression`) exempts only `text/event-stream` and
  buffers small chunks in zlib until EOF with no `Z_SYNC_FLUSH`. Loopback requests skip
  gzip (`delivery.gzip_wanted(scope)`), so local testing hides this bug while remote or
  proxied clients stall until EOF. Override `send_with_compression` on
  `_TimedGZipResponder` (`src/metabrowser/server_timing.py`) to exempt
  `application/x-ndjson` alongside `text/event-stream` without modifying
  `GZipMiddleware.__call__` (preserving
  `tests/test_server_timing.py::test_the_timed_gzip_dispatch_is_still_starlettes`).
- **`metab api` NDJSON support:** `src/metabrowser/cli/api_cli.py` (`_echo_envelope`)
  currently runs `json.loads()` on the entire response body, which fails on multi-line
  NDJSON and double-encodes the stream as a JSON string under `--json`. Add explicit
  `application/x-ndjson` handling in `_echo_envelope`: parse line-by-line JSON frames,
  apply `normalize_payload(frame, ctx)` to every frame so golden normalization works,
  exit non-zero when the terminal frame is `error`, and ensure `InProcessClient`
  (`src/metabrowser/cli/asgi_client.py`) supports `Accept` headers and bounded long
  streams cleanly.

### Relationship to Persistent-Index Cold Progress

Metabrowser uses two complementary cold-progress patterns that share one browser DOM
presentation primitive (`renderIndexProgress` / `createTallyProgress`):

- **Persistent background-index polling (`softschema`, `agents`, directory crawl):** A
  long-lived server index maintains state across requests and returns fast partial JSON
  snapshots (`state: "indexing"`, `phase: "discovering" | "indexing"`, measured counts).
- **Request-scoped terminating NDJSON (`code-analysis`, future keyword search):** A
  single data-hook request streams `progress` (and optional `batch`) frames until its
  terminal `result` or `error` frame.

Unifying presentation means fixing `formatIndexProgressText`
(`src/metabrowser/static/plugin-sdk-views.js`) to omit the trailing space when
`progress.verb === ""` (so `"18 of 50 records"` formats cleanly without a trailing
space) and supporting multi-phase unit/verb transitions (such as discovery → graphing)
within one mounted progress host.

### Measured-Tally UX Contract

All progress rendering routes through `static/plugin-sdk-views.js` so
`tests/test_loading_states.py` and
`tests/test_design_vocabulary.py::test_only_the_sdk_constructs_browser_progress_markup`
hold by construction:

- **Tier 1 (buffered or before first measured fact):** Mount **one** persistent
  `.mb-delayed-loading` outer wrapper at `t = 0` holding the missing shape or neutral
  spinner with an accessible `aria-label` and zero visible prose.
  Fast cached replies settle inside `--loading-state-delay` and paint nothing.
- **Tier 2 (streaming measured tally):** Upgrade only the inner child of that same
  `.mb-delayed-loading` wrapper once `count > 0` or a measured denominator arrives
  (`total > 0`, for example `"0 of 861 commits scanned"` as soon as `rev-list --count`
  resolves at ~76 ms), so CSS never resets `--loading-state-delay`:
  - Known denominator: `480 of 861 commits scanned`, `1,240 of 2,110 files graphed`.
  - Unknown denominator: `~1,240 files graphed` (or exact `1,240 files graphed` when
    `approximate` is false).
  - Optional secondary measured count (`detail` on `MetabrowserIndexProgress`):
    `1,420 files searched · 38 matches`.
  - Multi-phase updates may transition `unit`, `verb`, and `total` cleanly inside the
    same mounted host.
- **State progress once:** Each independent async workload owns one status slot—top
  status for `/report` while empty, Complexity Contours and Hotspots for `/graph`, and
  Code River for `/history`. Same-scope refreshes keep rendered content in place.

### Non-Blocking Incremental Navigation and Cache Tuning

To keep navigating between tabs (**Overview**, **Files**, **Diff**, **Code**) and
folders effortless even when `fdu` is enabled:

- **Immediate socket release on `suspend()`:** `code-analysis-view.js::suspend()` must
  abort `activeAbort` and `activeLangGraphAbort` immediately when leaving a folder or
  tab so inactive retained views never hold HTTP/1.1 sockets open (preventing 6-socket
  origin exhaustion when switching across folders).
  Track `needsHydration` (`!report || !graph || !history`) separately from
  `dirtyWhileSuspended` (actual filesystem mutation) so `resume()` reattaches mid-flight
  or hits the server cache with `fresh: false`.
- **Connection-budget discipline:** Keep at most two concurrent long streams open from
  the **Code** tab (for example, painting `/report` first or staggering secondary
  streams) so at least three to four of the browser’s six HTTP/1.1 slots stay free for
  Overview, Files, Diff, and `/api/health`.
- **Never cache-bust on passive navigation:** Stop `code-analysis-view.js::refresh()`,
  automatic `metabrowser:file-ages-landed` events, and working-tree `onInventoryChange`
  events from sending `fresh: true` to `/history` (working-tree edits do not alter
  `git log HEAD`), and pass `fragment: "code"` on “Where the Code Lives” folder buttons
  so drilling into subfolders keeps the **Code** tab active.
- **Cost-appropriate server caching and subfolder slicing:** Key `history_cache` by
  `(repo_root, head_sha)` with a long TTL (commit history at a given `HEAD` is
  immutable) and slice subfolder `/history` projections (`/src`, `/tests`, `/docs`) in
  memory from the cached repo commit stream rather than re-running `git log` per
  subfolder. Raise `report_cache` and `graph_cache` TTLs and LRU capacity above the
  current `PROJECTION_CACHE_TTL_S` / `PROJECTION_CACHE_MAX_ENTRIES` so returning to
  recently visited folders paints immediately.
  Replace silent timeout fallback to `git_available: False` with an explicit raised cold
  timeout or bounded mainline commit horizon and honest partial/timed-out reporting.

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
     invalidation, and explicit stream-delivery invariants:
     - Separate a coalesced single-slot `latest_progress` mailbox from ordered `batch`
       and terminal delivery (using a condition/event and monotonic sequence rather than
       a drop-oldest `Queue(maxsize=1)`), guaranteeing that terminal `result`/`error`
       frames and `batch` items are never dropped.
     - Support mid-flight join for progress-only shared flights (immediately delivering
       `latest_progress`), while disallowing un-replayed mid-flight join on
       `batch`-emitting ephemeral queries (`cancel_when_orphaned=True`).
     - Define `fresh=True` superseding cleanly: existing subscribers finish on the
       in-flight scan (which loses publish rights once superseded), while the fresh
       caller and new joiners subscribe to the queued successor and wait quietly until
       it starts.
     - Enforce synchronous `finally` subscriber-count decrement on Starlette disconnect
       (`asyncio.CancelledError`) and `BaseException` subprocess-group termination when
       `cancel_when_orphaned=True` hits zero subscribers.
   - `progressive_response(request, runner, *, error_mapper)`: negotiates JSON versus
     NDJSON streaming cleanly and preserves non-2xx HTTP status codes before headers
     flush.
2. **Subprocess streaming (`src/metabrowser/plugin_subprocess.py` and
   `src/metabrowser/git/process.py`):**
   - Reuse `stream_bounded_tool_lines` for line-oriented streams (`fdu --extract=graph`,
     `rg --json`).
   - Add a bounded NUL-delimited token streamer (`stream_bounded_tool_tokens` /
     `stream_git_nul_tokens`, generalizing `git/pulse.py`’s chunked reader and record
     byte cap over `spawn_git_at`) with `try`/`except BaseException` process-group
     cleanup so `git_history.py` streams `git log -z --numstat` commits without
     buffering to EOF while preserving its leading-`\n` first-numstat state machine.
   - Add an optional typed `on_stderr_line` hook (mirroring `git/progress.py`) for
     future structured pipe progress from upstream CLIs without exposing raw stderr.
3. **Browser SDK (`src/metabrowser/static/plugin-sdk-views.js` and `types.d.ts`):**
   - `mb.fetchPluginDataStream(plugin, route, params, opts)`: requests
     `Accept: application/x-ndjson`, parses either `application/json` (cached/fallback)
     or NDJSON lines via `ReadableStream`, coalesces `onProgress` on animation frames,
     forwards `onBatch`, and rejects with the exact
     `Error & {status?: number, payload?: unknown}` contract of `fetchPluginData`
     (`src/metabrowser/static/plugin-sdk.js`).
   - `mb.createTallyProgress(host, opts)`: reusable helper managing one persistent
     `.mb-delayed-loading` wrapper for Tier 1 → Tier 2 in-place upgrades and disposal
     (zero eager shell bytes; registered as an accessible sink in
     `tests/dom/reader-message-literals.mjs` and covered in
     `tests/test_loading_states.py`).
   - Additive optional `detail` count formatting and empty-`verb` space omission in
     `formatIndexProgressText`.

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

- [ ] Override `send_with_compression` on `_TimedGZipResponder`
  (`src/metabrowser/server_timing.py`) to exempt `application/x-ndjson` without altering
  `GZipMiddleware.__call__`, add `src/metabrowser/plugin_progress.py`
  (`ProgressSnapshot`, `ProgressReporter`, `ProgressiveCache` with separate progress
  mailbox and ordered batch/terminal delivery, `fresh=True` superseding semantics, and
  disconnect cleanup, plus `progressive_response`), add NUL-token streaming in
  `plugin_subprocess.py` / `git/process.py`, add line-by-line `application/x-ndjson`
  decoding and normalization in `cli/api_cli.py` + `cli/asgi_client.py`, re-export via
  `plugin_api.py`, and cover gzip streaming (`Accept-Encoding: gzip`), throttling,
  mid-flight join, `fresh=True` superseding, orphan cancellation, and `metab api`
  capture with ASGI unit tests.
- [ ] Add `mb.fetchPluginDataStream`, `mb.createTallyProgress` (single persistent
  `.mb-delayed-loading` wrapper), empty-`verb` space omission, and `detail` formatting
  to `src/metabrowser/static/plugin-sdk-views.js` and `types.d.ts`; register the
  accessible sink in `tests/dom/reader-message-literals.mjs`; add browserless DOM
  session golden and `tests/test_loading_states.py` coverage.

### Phase 2: Code Analysis Streaming Tallies, Non-Blocking Navigation, and Cold-Load Speedup

- [ ] Migrate `git_history.py` to NUL-token streaming with
  `git rev-list --count --first-parent HEAD` denominator discovery,
  `(repo_root, head_sha)` caching with in-memory subfolder slicing, `ProgressiveCache`,
  and `progressive_response` (`N of M commits scanned`), and raise or bound cold
  first-parent history limits with honest partial/timed-out status rather than silently
  returning `git_available: False`.
- [ ] Migrate `fdu_runner.py` to `ProgressiveCache` and `ProgressReporter`
  (`N of M files graphed`), tune `report_cache` and `graph_cache` TTL/LRU bounds, bound
  mixed depth-1 fallback concurrency with `asyncio.Semaphore(4)` to cut cold `/graph`
  latency, wire `progressive_response` on `/graph` and `/report`, and update parity docs
  and API goldens.
- [ ] Wire `code-analysis-view.js`, `code-river-panel.js`, and
  `complexity-contours-panel.js` to `mb.fetchPluginDataStream` and
  `mb.createTallyProgress`: abort in-flight streams in `suspend()` and reattach via
  `needsHydration` (`fresh: false`) in `resume()`, bound concurrent streams to preserve
  HTTP/1.1 slots for Overview/Files/Diff, stop passive `refresh()` / `file-ages-landed`
  / working-tree `onInventoryChange` from cache-busting `/history`, pass
  `fragment: "code"` on “Where the Code Lives” links, keep rendered content in place on
  same-scope refreshes, and pin Tier 1 → Tier 2 transitions in browserless session
  goldens.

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
