# Performance Engineering and Testing Architecture

**Status:** Built and in use: startup-script budgets and three asset loading tiers with
parallel `asset-loader.js` bundle loading, progressive inventory and single-flight
server caches (including revision-scoped `/api/counterpart` caching and points-based
tiered GitHub prefetch), scoped ETag and `304` validators, duplicate-transfer,
Commits-waterfall, and scroll-jank fixes, unified preview surface retention
(`MetabrowserSurfaceStore`) for File, Folder, Commits/Diff, and GitHub Pull Request,
Stack, Issue, and list surfaces with reversible `suspend()`/`resume()` hooks, sibling
sub-tab retention, composite-weight `trim()`, and unified top-down warm-up
(`warmup-scheduler.js`, `T0`–`T5`), wider batched diff hydration, single-pass Split
intraline diffs, off-main-thread Highlight.js syntax highlighting (`syntax-worker.js`),
virtualized table row recycling, macOS `WKWebView` ready-time reveal, launch prewarming,
and sticky ports (`StickyPortStore`), and the measurement and audit harnesses (`run.py`,
`transitions.mjs`, `scroll-probe.mjs`, `click-audit.mjs`, `wkprobe.mjs`,
`bench_serving.py`, `bench_navigation.py`, `compare_builds.py`, and `scan_bench.py`).
Delivery history and remaining follow-ups (such as quiet-desktop macOS paired captures
and retiring remaining GitHub polling loops) are recorded in
[Instant Navigation and Smooth Large-Page Scrolling](project/specs/done/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md)
and
[Phase 2 Unified Surface Retention Architecture](project/specs/done/plan-2026-12-29-phase2-surface-retention-architecture.md).

Metabrowser serves arbitrary local directories, Git revisions, and GitHub repositories
over loopback HTTP to both a web browser and the native macOS `WKWebView` shell.
Fast cold startup, sub-frame post-load navigation, and smooth scrolling on large files
and diffs require coordinated bounds across the server, the wire protocol, the browser
shell, and WebKit. This document synthesizes the end-to-end performance architecture and
the testing, measurement, and audit loop that defends it, linking to each subsystem’s
deeper reference rather than duplicating policy text.

## Document Map and Core Principles

| Document | Scope |
| --- | --- |
| [Caching and Prefetching Architecture](arch-caching.md) | Five-tier caching map, top-down and intent-driven prefetching, concurrency contracts, unified invalidation, and cache invariants |
| [Web Performance Framework](arch-web-performance.md) | Navigation-time recorder (`perf.js`), evidence contract, `performance-budgets.toml` policy, and the performance loops |
| [Rendering Large Content](arch-large-content-rendering.md) | Browser cost shapes, the rendering strategy ladder, chunked loading policy, and the limits table |
| [Engine Performance Model](arch-engine-performance-model.md) | Engine-independent per-entry rule for inventory providers |
| [Browser Shell](project/architecture/arch-browser-shell.md) | Shell modules, preview pane claims, staged handoff, surface retention, idle work, and asset loading tiers |
| [Server and Content](project/architecture/arch-server-and-content.md) | Request middleware, loopback delivery policy, scoped ETag validators, and content-trust isolation |
| [Live Delivery](project/architecture/arch-live-delivery.md) | Server-sent event bus, bounded per-connection queues, file watches, and catalog deltas |
| [Storage and Data Flow](project/architecture/arch-storage-and-data-flow.md) | Persistent cache layout, SQLite WAL catalog, sharded blob store, and process RAM caches |
| [macOS App](project/architecture/arch-macos-app.md) | Server launch lanes, `WKWebView` behavior, and the WebKit measurement gate |
| [Real-Time Debugging](dev-realtime-debugging.md) | `Server-Timing`, structured event logs, GitHub request reports, and `/_debug/*` endpoints |
| [Load-Time Explorations](../explorations/performance-loop/README.md) | Measurement runbook, corpus setup, harnesses, durable storage rules, and experiment ledger |

Six engineering principles govern every performance change:

1. **Measure before bounding.** Every limit, timeout, and cache cap is a claim about
   measured cost, recorded beside its constant in code rather than repeated in prose
   ([Values live in code](../AGENTS.md#documentation-and-public-hygiene)).
2. **Fix the mechanism before tuning the number.** A small ceiling usually hides a
   quadratic path, a serial waterfall, or repeated teardown; fix the underlying shape
   first.
3. **Counts before times.** Request counts, DOM node counts, syscall counts, and cache
   hits are stable across hosts and load; confirm count-level wins with paired
   wall-clock timings.
4. **Keep eager startup small.** Anything in `<head>` slows every page on every cold
   load, so non-essential features defer behind the first usable tree and load on
   demand.
5. **Preserve functional, trust, and CLI parity.** Speed never comes from skipping
   staleness validation, weakening content isolation, dropping native text selection or
   find-in-page without a documented replacement, or diverging from `metab --api`.
6. **Guard against tradeoffs.** Every improvement is checked against responsiveness,
   visual stability, memory retention, and correctness gates so one metric never wins by
   degrading another.

## Frontend Performance Architecture

### Startup-Script Budget and Asset Loading Tiers

Every browser script and stylesheet belongs to one of four loading tiers—eager,
prefetched, on demand, or inline page-specific—chosen from measured cost
([Asset Loading Tiers](project/architecture/arch-browser-shell.md#asset-loading-tiers)).
Blocking `<head>` scripts stay bounded by `startup_script_requests` and
`startup_script_transfer_kb` in
[`explorations/performance-loop/performance-budgets.toml`](../explorations/performance-loop/performance-budgets.toml),
while `startup_style_server_ms_max` caps render-blocking stylesheet server work.
`devtools/check_startup_scripts.py` enforces both script ceilings on every
`make lint-check` by rendering a folder shell, gzip-compressing its scripts as the
remote path serves them, and executing the startup scripts browserlessly via
`tests/dom/shell-startup-requests.js` to fail on any unexpected script request before
`DOMContentLoaded`.

On-demand libraries and feature bundles load through
`src/metabrowser/static/asset-loader.js`: `ensureAsset(name)` loads classic script
bundles declared in `METABROWSER_ASSET_BUNDLES` with an in-flight deduplication map, and
`ensureModule(name)` dynamically imports ES module graphs (such as Mermaid, KPress
diagram modules, and `object-list`) so the browser fetches only chunks actually reached.
Background prefetches—such as Mustache and Highlight.js—schedule exclusively through
`metabrowser.whenIdle(callback, {timeout})` in `static/plugin-sdk.js`, bounded by
`PREFETCH_IDLE_TIMEOUT_MS` (`server.py`) and `IDLE_INPUT_QUIET_MS` (`plugin-sdk.js`).
`tests/test_idle_work_js.py` forbids raw `requestIdleCallback` calls so Chrome and
`WKWebView` share one quiet-period discipline.

### Unified Surface Retention

Rebuilding `#preview-pane` on every navigation pays full DOM parsing, style
recalculation, and layout cost even when data is cached.
`src/metabrowser/static/surface-store.js` (`window.MetabrowserSurfaceStore`) eliminates
repeated teardown by managing bounded, claim-verified preview surface hosts across file
switches, main-tab switches, and browser history navigation
([Surface Retention](project/architecture/arch-browser-shell.md#surface-retention)).

- **Frame-0 host invariant:** Every preview—cold or warm, before or after
  `surface-store.js` evaluates—mounts inside a
  `.preview-surface-host[data-surface-state="active"]` child of `#preview-pane`. Cold
  mounts before `shell-tools` finishes record at most one entry in
  `window.__metabrowserPendingSurface`, which `surface-store.js` adopts on load.
  Shell and plugin code query the active surface exclusively through
  `activePreviewRoot(pane)` and `isActivePreviewHost(el)`, never raw `#preview-pane` or
  `document` lookups that could touch suspended hosts.
- **Unified claim ownership:** `MetabrowserSurfaceStore` binds every `stage()`,
  `commit()`, and `resume()` to the active generation token from
  `createPreviewPaneLifecycle` in `static/navigation.js`. At most one `active` host and
  one `staged` host exist at any moment, stale claims dispose safely without taking the
  pane, and every entry’s `dispose()` runs at most once.
- **Two-tier retention and ID isolation:** Leaving a retainable surface saves
  `#preview-pane.scrollTop`, invokes its reversible `suspend()` hook, and parks it in
  either **Tier 1 (connected-hidden)**—using an in-flow `content-visibility: hidden`,
  `inert`, and `aria-hidden="true"` host that collapses to zero block height without a
  `position` flip so layout caches survive—or **Tier 2 (detached)** via `host.remove()`,
  keeping the parsed DOM tree while avoiding live document overhead.
  Kinds in `PREFER_DETACHED_KINDS` (`surface-store.js`) demote directly to Tier 2 so
  vendored KPress heading IDs (`document.getElementById`) and Mermaid SVG `<defs>`
  marker IDs never collide across retained hosts.
  Retention is opt-in: only kinds listed in `RETAINABLE_FILE_KINDS` (or explicitly
  passing `retainable: true`) are kept, while heavy or stateful embedded kinds (`pdf`,
  `html`, active/appending files, and unaudited third-party views) dispose on leave.
  `isRetainedDetached(el)` guards disconnect-pruning observers in `plugin-sdk-views.js`
  so Tier 2 hosts are never stripped while retained.
- **Composite memory budgets, `trim()`, and weight invalidation:** `DEFAULT_BUDGETS` in
  `surface-store.js` bounds connected surfaces, total retained surfaces, aggregate DOM
  nodes, raw payload bytes, decoded image and `<canvas>` backing bytes, and
  single-surface ceilings, evicting unpinned LRU entries ahead of per-main-tab pinned
  surfaces. Before evicting a heavy composite surface (such as a Pull Request or Stack
  holding mounted diff sub-tabs), `surface-store.js` invokes its bounded `trim()` hook
  to release heavy inactive sub-state while keeping the lighter page shell retained.
  On every `suspendEntry()`, the store unconditionally re-measures composite weight
  (`refreshEntryWeightFull`) so asynchronous post-mount DOM growth (such as Highlight.js
  token expansion, diff hydration, or lazy sub-tab mounts) is always accounted for
  before enforcing budgets.
- **Split staleness and invalidation:** Each retained surface carries a source-scoped,
  trust-scoped validator tracking its ETag, `themeEpoch`, `fontEpoch`, and
  `dependentPaths` (embedded Markdown assets and transclusions).
  Live SSE changes and cache clears route through `markFilesDirty` and
  `handleCacheCleared`, separating `revalidateFile` (conditional `/api/file`
  `If-None-Match` where `304` resumes the host in place) from `rerenderRequired`
  (forcing a fresh render pass even on a `/api/file` `304`, such as when an embedded
  image or folder child changed).
  Source-pin switches, trust-mode transitions, and `goHome()` evict mismatched or pinned
  surfaces cleanly.

File, Folder, Commits/Diff, and GitHub Pull Request (sibling sub-tab slots with
independent `docs` and `files` diff handles), Stack (sibling sub-tab slots), Issue, and
Pulls/Issues list surfaces all participate in `MetabrowserSurfaceStore` with reversible
`suspend()`/`resume()` lifecycles, and composite Pull Request and Stack surfaces also
implement bounded `trim()`
([Phase 2 Unified Surface Retention Architecture](project/specs/done/plan-2026-12-29-phase2-surface-retention-architecture.md)).

### View-Tab Retention and Plugin Lifecycle

Within a surface host, `src/metabrowser/static/view-composition.js` loads a kind’s
plugin assets once, manages per-host view state (`installedViews` keyed by
`.preview-surface-host`), and collects cleanup callbacks through
`createLifecycle().begin()`. File-to-file navigation uses staged handoff
(`createFilePreviewStage`) so the outgoing surface stays visible and interactive while
the incoming view mounts in a transparent, `inert` staging box
([Staged Handoff](project/architecture/arch-browser-shell.md#staged-handoff)).
Non-default view tabs mount lazily on first selection and stay mounted behind
`.view-tab-panel-hidden` (`display: none`, `inert`, `aria-hidden="true"`) rather than
rebuilding on tab switches, while `releaseShortcutsWithin` clears plugin keyboard
bindings when a surface is disposed.

The destination determines which view can resume.
When a Markdown line link and a heading need different views, the compositor stages the
destination from the cached file before delivering its fragment.
An unchanged view can reuse the same host, including after a `304`. A table reconciles
its search, sort, filters and record with the address before restoring its scroll
position.

Every retained renderer follows a two-phase lifecycle contract:

- **`suspend()`** pauses active listeners, `IntersectionObserver`s, `ResizeObserver`s,
  timers, animation loops, and HiDPI `<canvas>` backing stores (such as Treemap’s
  `zeroCanvas()`) while preserving DOM structure and view state.
  Shared observers also respect `isHiddenInTree` in `static/plugin-sdk-views.js`, which
  treats suspended surfaces, staged hosts, suspended sub-tabs, and hidden view-tab
  panels as hidden so infinite-scroll sentinels never fire offscreen.
- **`resume(ctx)`** reconnects observers, reconciles any `themeEpoch`, `fontEpoch`,
  viewport width, or `diff.layout` preference changes that occurred while suspended, and
  restores scroll position unless overridden by a `#fragment` or query filter change.
- **`dispose()`** is terminal teardown—called on eviction, non-retainable leave, reset,
  or cancelled stage—releasing every handle and listener once.

### Zero-Delay Prefetch and Warm-Up Strategy

Post-load navigation feels instant when warm-up prepares likely next destinations
without competing against first paint.
[Top-Down and On-Demand Prefetching Schemes](arch-caching.md#top-down-and-on-demand-prefetching-schemes)
maps every trigger (`T0`–`T5`), module, and concurrency rule; from a performance
standpoint, three constraints govern every warm-up path:

- **Post-paint scheduling:** Background warm-up runs only after
  `metabrowser:first-view-settled` through `metabrowser.whenIdle` while the tab is
  visible, and yields immediately on user navigation or `pointerdown`.
- **Single-flight click-join:** Hover (`FILE_PREFETCH_HOVER_DELAY_MS` in
  `static/app.js`, `GIT_HOVER_DEBOUNCE_MS` in `settings.py`), `pointerdown`, and idle
  prefetches coalesce into ref-counted in-flight maps so a real click joins active work
  instead of issuing a duplicate request.
- **Cache-key alignment invariant:** Every prefetch and its click read MUST construct
  the exact same cache key (path, query parameters, ETag, trust mode, and source pin);
  any drift fails immediately as `MISSED_PREFETCH` in `click-audit.mjs` or duplicate
  subject-matching requests in `transitions.mjs`.

Repo-open and page-local warm-up run through `static/warmup-scheduler.js` (`T0`–`T5`)
with `pauseForNavigation()` preemption, revision-scoped `/api/counterpart` server and
client caching (`counterpart.py` and `static/plugin-sdk-views.js`), parallel
`asset-loader.js` bundle loading, and points-based tiered concurrency in
`builtin_plugins/github/pull_prefetch.py` (see
[Caching and Prefetching Architecture](arch-caching.md#top-down-and-on-demand-prefetching-schemes);
retiring remaining GitHub polling loops over `/api/events` remains an open follow-up).

### Large-Page Rendering and Smooth Scrolling

[Rendering Large Content](arch-large-content-rendering.md#the-strategy-ladder) defines
the measured cost model for large files: CSS wrapping a single unbroken run is
quadratic, syntax highlighting is linear in spans and layout cost (bounded by
`SYNTAX_HIGHLIGHT_MAX_BYTES` in `settings.py`), and element count plus memory—not
loopback disk reads—are the real browser ceilings.
Views climb the strategy ladder only as far as measurement demands: natural
`white-space: pre` lines, pre-broken lines, `content-visibility: auto` paired with
`contain-intrinsic-size` (mandatory to avoid scrollbar thrash and broken anchors), and
windowed virtualization where row count exceeds memory bounds (Pulls panel, Git history,
branch/tag chooser, and tables past `WHOLE_TABLE_MAX_ROWS`).

Smooth 60 Hz scrolling enforces four runtime rules:

- **Scroll-handler discipline:** Scroll listeners are passive wherever cancellation is
  unneeded, throttle DOM mutations to one `requestAnimationFrame`, avoid per-tick
  `getBoundingClientRect()` or `getComputedStyle()` layout reads across whole lists, and
  recycle rows or cache scroll containers instead of rebuilding subtrees with
  `innerHTML` or `replaceChildren`.
- **Append-only growth:** Source and binary Load More actions append chunks in bounded
  text nodes (`TEXT_NODE_MAX_LENGTH` in `static/source-append.js`) rather than
  re-rendering previously mounted text.
- **Lazy diff hydration and DOM folds:** Collapsed diff folds never mount hidden rows
  (enforced by the `collapsed_diff_rows_materialized` hard gate in
  `performance-budgets.toml`), and multi-file diffs project and hydrate in bounded
  batches (`LAYOUT_PROJECTION_BATCH_FILES` and `FOLD_MATERIALIZATION_BATCH_ROWS` in
  `builtin_plugins/diff/diff-view.js`).
- **Worker isolation:** Rendered Markdown preprocessing shares one lazily constructed
  Web Worker (`builtin_plugins/markdown/markdown-worker-client.js`), and large Source
  and Diff syntax highlighting shares one lazily constructed classic Highlight.js Web
  Worker (`static/syntax-worker.js`, zero eager startup bytes), keeping heavy parsing
  off the main thread.

Wider per-frame time-budgeted diff hydration, single-pass Split intraline diff markup,
`overflow: clip` on `.diff-file` to preserve sticky file bars, stable Source gutter
sizing, `table-view.js` virtualized row recycling, and `.tree-node` CSS containment all
enforce these rules across Chrome and WebKit (completed in
[Instant Navigation and Smooth Large-Page Scrolling](project/specs/done/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md)).

### Native macOS `WKWebView` Performance

The macOS app hosts the exact same browser shell inside AppKit and `WKWebView`
([macOS App](project/architecture/arch-macos-app.md)). WebKit differs from Chromium in
ways that affect both product code and measurement:

- **Missing browser observers and idle APIs:** `WKWebView` does not provide
  `requestIdleCallback`, `longtask`, `long-animation-frame`, or `layout-shift`.
  `metabrowser.whenIdle` falls back to `metabrowser:first-view-settled` plus an
  `IDLE_INPUT_QUIET_MS` quiet window, and `perf.js` reports `raf_frame_gaps` (intervals
  exceeding `FRAME_GAP_MS` over `FRAME_SAMPLE_WINDOW_MS`) rather than faking zero Long
  Tasks ([Idle Work](project/architecture/arch-browser-shell.md#idle-work)).

- **Layout cost sensitivity:** WebKit lays out multi-megabyte single text nodes several
  times slower than Chrome; splitting appended chunks at `TEXT_NODE_MAX_LENGTH` closes
  most of that gap
  ([WebKit lays out a long text node slowly](arch-large-content-rendering.md#webkit-lays-out-a-long-text-node-slowly)).

- **Isolated launch lanes and background page disposal:** `ServerSupervisor` separates
  local folders, cached repository mirrors, and cold cloning repositories across three
  disjoint `LaunchLane` port walks so a slow cold clone never blocks local opens
  ([A Server per Folder](project/architecture/arch-macos-app.md#a-server-per-folder)).
  `PageDiscardPolicy` caps live background `WebContent` processes.

- **Native measurement gates:** `make macos-webkit-gate` checks WebKit large-content
  layout against Chrome within paired ratios
  ([Measured in WebKit](project/architecture/arch-macos-app.md#measured-in-webkit)),
  `explorations/performance-loop/wkprobe.mjs` measures real `WKWebView` load and cache
  regimes behind a logging HTTP proxy, and `memory_guard.py` (via the `memory-guard`
  skill) profiles macOS memory pressure and process-tree RSS across `metab` and
  `WebContent` processes.

- **Ready-time reveal, launch prewarming, background scheduling, and sticky ports:**
  `FolderPage` holds its opaque `StatusView` cover past `didCommit` until
  `PageReadyRequests` bridges `metabrowser:first-view-settled` (or non-SPA
  `DOMContentLoaded`, bounded by `PageReadyRequests.fallbackTimeout`) while
  `WebContainerView.prepareWebViewForReveal()` keeps `webView.isHidden = false` behind
  the cover so WebKit paints before reveal.
  `WebViewPrewarmer` warms WebKit helper processes at app launch, `WebConfiguration`
  sets `preferences.inactiveSchedulingPolicy = .throttle` for detached background folder
  pages, `StickyPortStore` persists disjoint per-root loopback ports so relaunches keep
  origin-keyed `localStorage` and HTTP disk caches warm, and
  `src/metabrowser/builtin_plugins/pdf/card.js` uses `loading="eager"` behind its
  `whenNear()` IntersectionObserver to avoid WebKit blank-image traps
  ([WebKit Differences](project/architecture/arch-macos-app.md#webkit-differences)).

## Backend Performance Architecture

### Bounded Request Paths, Per-Entry Rule, and Deferred Imports

Server performance rests on keeping every request path bounded and every multiplied path
minimal:

- **Per-entry rule:** Nothing runs once per discovered filesystem entry without a
  measured reason; provider contract conversions happen on bounded query outputs, never
  per walked entry
  ([Engine Performance Model](arch-engine-performance-model.md#the-per-entry-rule)).
- **Hierarchical `.gitignore` without pre-walk:** The inventory walker evaluates
  `.gitignore` rules hierarchically as directories are visited, so root `/api/tree` rows
  arrive immediately rather than waiting on a full-repository ignore scan (verified
  structurally by `tests/test_gitignore_hierarchical.py`).
- **Deferred imports and pre-lifespan warm-up:** Heavy optional modules (KPress, Git
  revision routes, portable config schema machinery, and subcommand modules) stay
  deferred so one-shot `metab` CLI invocations start fast
  ([Deferred Imports](dev-workflow.md#deferred-imports)). `metab serve` warms KPress and
  resolves render-blocking stylesheets once right before Uvicorn starts the inventory
  lifespan, so the first browser landing never pays import latency while competing with
  the initial walk.
- **Loopback compression bypass and encoded-asset memory store:**
  `src/metabrowser/delivery.py` skips gzip compression on loopback connections without
  proxy headers for local servers (eliminating per-request CPU compression latency on
  local folders and the macOS app) while preserving gzip on remote and tunnel paths
  (`metab --remote`). `src/metabrowser/encoded_assets.py` reads and encodes stamped
  static assets once in memory within `MAX_ENCODED_ASSET_BYTES`.

### HTTP Validators and Layered Caching

`src/metabrowser/http_caching.py` (`build_scoped_etag`) is the single authority for HTTP
validators, enforced by
`tests/test_http_caching.py::test_no_module_builds_its_own_validator`, folding
`BUILD_TAG` and the served root or store scope into every ETag.
[Caching and Prefetching Architecture](arch-caching.md#the-five-caching-tiers) owns the
full five-tier cache inventory, bounds constants, and invalidation rules.
On the backend performance path, three properties carry the load:

- **Short-circuit `304` revalidation:** `_api_file_impl` checks `If-None-Match` before
  decompressing `.gz` artifacts, and Git revision content routes short-circuit matching
  validators without streaming objects from `git cat-file`.
- **Bounded root-isolated RAM caches:** Hot Markdown renders, structured node trees, Git
  route and commit memos, store and local-folder comparisons (`ComparisonCache`),
  per-file `MtimeCache` projections, and GitHub catalog overlays serve repeated reads
  from memory and clear on root switch via `register_root_callback`.
- **SQLite WAL and sharded Tier 2 blobs:** GitHub metadata lives in format-isolated
  `catalog.sqlite3` opened exclusively through `LOCAL_SQLITE_POOL`
  (`cache/local_sqlite.py`) for sub-millisecond indexed and FTS5 queries, while large
  payloads stay out of SQLite B-tree pages in Model 3 `ProviderBlobStore` files
  (`cache/provider_blobs.py`)
  ([Storage and Data Flow](project/architecture/arch-storage-and-data-flow.md#storage-taxonomy-and-non-overlap)).

### Single-Flight Coalescing and Stale-While-Revalidate

Concurrent requests for expensive aggregates collapse onto one computation:

- **Shielded single-flight rollups:** `/api/rollup` checks `304`, then bounded
  `_ROLLUP_BODY_CACHE`, then `_ROLLUP_IN_FLIGHT` (`server.py`). The build runs in its
  own `asyncio.Task` awaited through `asyncio.shield`, so a disconnecting tab cancels
  only its own wait while remaining callers receive the shared result and populate the
  body cache.
- **Constant-work catalog checkpoints:** `/api/catalog` performs a cheap checkpoint read
  first, answering `304` or serving its retained body without scanning inventory records
  when the catalog has not changed.
- **Warm snapshot serving and budgeted background lanes:** GitHub list and detail routes
  answer immediately from the local SQLite catalog and blob store while scheduling
  asynchronous refresh jobs across prioritized `gh` lanes with explicit budget
  accounting, keeping interactive browsing decoupled from remote API latency
  ([GitHub Plugin Architecture](project/architecture/arch-plugin-github.md)).

### Push Invalidation and Backpressure

`GET /api/events` carries one scoped Server-Sent Events stream per tab
([Live Delivery](project/architecture/arch-live-delivery.md#the-event-bus)):

- **Bounded per-connection queues:** Each SSE client receives a queue capped at
  `SSE_PER_CONNECTION_QUEUE_SIZE`. When a slow client falls behind during a filesystem
  burst, `_EventBus` drops its backlog, emits `fs.resync_required`, and detaches it so
  server memory stays bounded and the client recovers cleanly with an authoritative
  snapshot.
- **Multiplexed file watches:** Views watching files outside depth-2 tree scope (such as
  SQLite `-wal` sidecars or linked-worktree `HEAD`) register on the existing SSE stream
  via `POST /api/events/watch`, bounded per connection by `FILE_WATCH_MAX_PATHS`, and
  automatically unregister while the tab is hidden
  ([File Watches](project/architecture/arch-live-delivery.md#file-watches)).
- **Event-loop and task observability:** `event_log.py` emits `loop` records whenever an
  asyncio event-loop turn exceeds `OPEN_AFTER_MS`, and running with
  `METABROWSER_DEBUG=1` exposes `/_debug/tasks` and `/_debug/inventory` to separate
  provider CPU work from task queueing or lock contention
  ([Debug Endpoints](dev-realtime-debugging.md#debug-endpoints)).

### Memory, Subprocess, and Untrusted-Work Discipline

Untrusted or unbounded parsing never runs synchronously on the server’s asyncio event
loop:

- **Markdown child worker:** Every untrusted Markdown render executes inside one
  isolated child process (`src/metabrowser/diff/markdown_projection_worker.py`) under
  `INERT_RENDER_DEADLINE_MS` and `_MAX_RENDERS`; a runaway render is killed at its
  deadline and remembered briefly so hostile input cannot wedge the server.
- **Bounded SQLite reader pool:** Browsed SQLite databases execute in dedicated reader
  subprocesses (`src/metabrowser/sqlite_readers.py`) bounded by `READER_POOL_SIZE`,
  `READER_QUEUE_MAX`, `SQLITE_REQUEST_DEADLINE_SECONDS`, and
  `READER_ADDRESS_SPACE_BYTES`, paired with `READ_OPCODE_BUDGET` in
  `src/metabrowser/sqlite_access.py`.
- **Scrubbed Git subprocess boundary:** Every Git invocation runs through
  `src/metabrowser/git/process.py` with bounded timeouts and scrubbed repository-pinning
  environment variables (`_REPO_PINNING_GIT_VARS`).
- **Root-switch cleanup:** Changing the served root fires every callback registered via
  `register_root_callback` (`paths_safe.py`), clearing process-level caches so memory
  and entries never leak across roots.

## Performance Testing, Measurement, and Audit Processes

### Agent Decision Matrix

Choose the cheapest gate that can prove your invariant, then run the live harness that
exercises the real bottleneck you changed:

| What you changed | Fast structural and invariant gate | Live performance harness | What proves no regression |
| --- | --- | --- | --- |
| Eager shell scripts, CSS, `server.py` bundles, or `plugin-sdk.js` | `devtools/check_startup_scripts.py`, `tests/dom/shell-startup-requests.js`, `tests/test_idle_work_js.py` | `explorations/performance-loop/run.py capture --headed` and `compare` | `startup_script_requests`, `startup_script_transfer_kb`, `startup_style_server_ms_max`, and `first_row_ms` within budget |
| Preview navigation, `surface-store.js`, `view-composition.js`, or main/sub-tab switching | `tests/dom/surface-store-session.js`, `tests/dom/file-surface-retention-session.js`, `tests/dom/git-surface-retention-session.js`, `tests/dom/github-surface-retention-session.js`, `tests/dom/diff-suspend-resume-session.js`, `tests/dom/preview-pane-state-session.js`, `tests/dom/view-tab-hold-session.js` | `explorations/performance-loop/transitions.mjs` (`run` and `compare`) and `click-audit.mjs` | Painted-ready latency improves or holds, zero blank/placeholder frames, zero missed-prefetch requests, bounded post-GC heap and DOM nodes |
| Prefetching, hover/idle warm-up, or client/server cache keys | `tests/test_http_caching.py`, `tests/test_loading_states.py`, focused DOM sessions | `click-audit.mjs --suite all` (`--compare`) and `transitions.mjs` | Steps classify `INSTANT`, zero `MISSED_PREFETCH` or `BUSY` steps, zero repeated or post-click requests |
| Scroll handlers, diff hydration, Markdown/Source/Table/Tree rendering | `tests/dom/*-session.js`, large-content invariant tests | `explorations/performance-loop/scroll-probe.mjs` and `run.py capture --scenario git-revisions` | Frame-time p95/max and LoAF counts improve or hold, zero `collapsed_diff_rows_materialized`, smooth hydration |
| Backend routes, ETags, parse/render caches, Git or Diff routes | `tests/test_http_caching.py`, `devtools/check_parity.py`, golden transcripts | `devtools/bench_navigation.py` (`--baseline-metab` ABBA) | Semantic `expect`/`compare` equivalence, verified `304` on revalidation, faster or equal server and HTTP phases |
| Inventory walker, `.gitignore` rules, rollup or catalog delivery | `tests/test_gitignore_hierarchical.py`, `tests/test_rollup_route.py` | `explorations/performance-loop/scan_bench.py`, `devtools/compare_builds.py`, `devtools/bench_serving.py` | Equal entry/syscall counts, lower or equal `first_row` and `index_done`, identical rows and tallies |
| Native macOS shell, `WKWebView` config, or WebKit-sensitive rendering | `make macos-test` | `make macos-webkit-gate`, `explorations/performance-loop/wkprobe.mjs`, `click-audit.mjs --backend macos`, `memory_guard.py` | Paired WebKit/Chrome ratio within gate, zero WebKit blank/reload regressions, bounded RSS across `metab` and `WebContent` |
| Release candidate qualification | `make verify` | Full release comparison (`compare_builds.py`, `run.py`, `transitions.mjs`, `scroll-probe.mjs`, `click-audit.mjs`) | Every hard gate green, paired ratios within tolerance, semantic equivalence, committed `exp-NNN` record |

### Structural and CI Gates

`make verify` runs no wall-clock timing experiments; instead it enforces structural
properties that make whole classes of regressions impossible:

- **Startup-script ceiling:** `devtools/check_startup_scripts.py` and
  `tests/dom/shell-startup-requests.js` verify request count, gzipped byte ceiling, and
  zero premature script fetches before `DOMContentLoaded`.
- **Idle-work discipline:** `tests/test_idle_work_js.py` blocks direct
  `requestIdleCallback` usage outside `metabrowser.whenIdle`.
- **Validator authority:** `tests/test_http_caching.py` enforces single-source ETag
  generation via `build_scoped_etag` and `304` contracts.
- **Hierarchical first-row invariant:** `tests/test_gitignore_hierarchical.py` proves
  root rows land before deep directories are read.
- **Loading-state and retention state machines:** `tests/test_loading_states.py` and the
  browserless Node sessions in `tests/dom/` (including `surface-store-session.js`,
  `file-surface-retention-session.js`, `git-surface-retention-session.js`,
  `github-surface-retention-session.js`, `diff-suspend-resume-session.js`,
  `preview-pane-state-session.js`, and `view-tab-hold-session.js`) execute exact
  production JavaScript against deterministic invariants without browser flake.
  `click-audit.mjs --check` also validates the standalone click-walk scenario offline
  against both Chrome and macOS targets.
- **Parity and evidence hygiene:** `devtools/check_parity.py` enforces route and
  functional UI parity, and `tests/test_experiment_storage.py` enforces durable storage
  and pre-registered protocol hashes on experiment records.

### Cold and Progressive Load Loop

`explorations/performance-loop/run.py` and `capture-browser.js` implement the
[Web Performance Framework](arch-web-performance.md) over the repository-shaped
`project-10` corpus (built under gitignored `.bench/` per
[Building the corpus](../explorations/performance-loop/README.md#building-the-corpus)):

- **Warm-up and filesystem-state fingerprinting:** Every series opens with an unrecorded
  `serve` and `fingerprint` cycle so host vnode caches start in a repeatable state, plus
  `run.py warmup --headed` (or `--warmup-first`) on fresh hosts or Xvfb displays so cold
  Chrome initialization never lands in slot 1. Each `serve` carries a single-use nonce
  and verifies the corpus fingerprint before and after recording.
- **Build attestation:** External release comparisons attest installed wheels byte for
  byte against `--artifact` and `--build-ref` in one alternating environment so
  dependency drift cannot masquerade as a product change.
- **Budget aggregation (`every_run` vs `series_tail`):** Responsiveness freezes,
  correctness counts, and startup-script limits evaluate with
  `aggregation = "every_run"` so a single bad capture fails the build.
  Wall-clock arrival budgets such as `first_row_ms` declare
  `aggregation = "series_tail"` (checked by median, nearest-rank p95, and paired ratio
  against the control in `devtools/web_performance.py`) so an isolated shared-VM
  pre-request stall cannot cause a false failure.
- **Zero-byte out-of-band telemetry:** `devtools/host_telemetry.py` samples Linux cgroup
  v2 CPU stats, PSI pressure deltas, CPU steal ticks, and load averages outside browser
  JS, and `--net-log` captures redacted Chrome NetLog phase timings via
  `netlog-summary.js`.

### Stateful Navigation Transitions

`explorations/performance-loop/transitions.mjs` runs the `transition-navigation/v1`
scenario across Files, Commits, and Pull Requests against a pinned standalone clone
([Transition Navigation Scenario](../explorations/performance-loop/README.md#transition-navigation-scenario)):

- Starts a fresh server per run, warms server caches with one unrecorded pass, then runs
  each journey in a fresh Chrome profile with trusted CDP input.
- Measures **painted-ready** time for the exact destination subject (never a spinner or
  placeholder), counting blank frames, placeholder frames, visible-region changes,
  subject-matching network requests (flagging cache misses on revisits or unjoined
  prefetches), Long Tasks, Long Animation Frames, and controlled post-GC retained JS
  heap and DOM node counts.
- `transitions.mjs summarize` and `transitions.mjs compare` reject invalid runs, enforce
  provenance agreement, and report paired control-versus-candidate distributions.

### Continuous Scroll Jank

`explorations/performance-loop/scroll-probe.mjs` starts an isolated `metab` server,
opens Chrome over CDP, and drives continuous 60 Hz `Input.dispatchMouseEvent`
(`mouseWheel`) scrolling across six canonical surfaces:

1. Large Markdown (`docs/design-system.md`)
2. Large Source (`src/metabrowser/static/app.js`)
3. Structured Tree (`package-lock.json` Tree tab with `packages` expanded)
4. Multi-file Commit Diff (both initial layout and toggled Split/Unified layout)
5. Commits navigation list (`#tree-content`)
6. Files navigation tree (`#tree-content` with key source folders expanded)

For each surface it records frame-time distribution, Long Animation Frames, Long Tasks,
DOM node growth, and (on diffs) unhydrated card counts during active scrolling.

### Systematic Click-Walk Transition Auditing

`explorations/performance-loop/click-audit.mjs` is a standalone, performance-only
`vidtk` walkthrough auditor—strictly separate from `explorations/gui-demo/`, which
produces marketing and documentation videos.
It drives scripted real-user click and keyboard journeys (`click-audit.vidtk.md` and
`click-audit-targets.yaml`) with `--suite auto|local|github|all` and
`--backend chrome|macos`, correlating high-rate screen frames with live request
tracking:

- **Per-step status classification (`classifyStep`):** Every transition is graded by
  severity against the RAIL instant-response threshold (`INSTANT_MAX_MS` in
  `click-audit.mjs`):
  - **`FAILED`:** the step timed out or failed its settle condition (`ok === false`).
  - **`BUSY`:** any visible busy spinner, skeleton, or blank frame (`busy_frames > 0` or
    `blank_frames > 0`).
  - **`MISSED_PREFETCH`:** zero busy/blank frames, but the click still triggered
    post-click or repeated data requests inside `[click, settled]`
    (`requests_after_click > 0` or `repeated_requests > 0`), catching cache-key drift
    and unjoined prefetches.
  - **`SLOW`:** zero busy/blank frames and zero post-click requests, but visual settle
    exceeded `INSTANT_MAX_MS`.
  - **`INSTANT`:** settled cleanly within budget with zero busy frames and zero
    post-click requests.
- **Comparison and inspection:**
  `click-audit.mjs --compare BASELINE.json CANDIDATE.json` compares matched steps across
  duration, busy/blank frames, and post-click requests and reports each step as
  `REGRESSED`, `IMPROVED`, or `UNCHANGED` (prioritizing regressions whenever busy
  frames, blank frames, or post-click requests increase).
  Optional `--render` outputs a reviewable video take when diagnosing a visual glitch.
  See
  [Proposals for upstream `vidtk` transition-performance auditing](project/research/research-2026-12-30-vidtk-transition-performance-proposals.md)
  for proposed upstream `vidtk` additions generalizing this harness across repositories.

### Native macOS `WKWebView` and Memory Profiling

Three tools cover the native macOS shell and host memory footprint:

- **`explorations/performance-loop/wkprobe.mjs`:** Compiles and runs `wkprobe.swift`
  against a logging HTTP proxy (ground truth for WebKit subresource loads, which
  WebKit’s APIs do not expose), serialized by an atomic `mkdir` lock
  (`wkprobe-lock.mjs`). Exercises `cold`, `reload`, `relaunch`, and `hidden-then-show`
  scenarios with `summarize` and `compare` subcommands
  ([WKWebView Probe](../explorations/performance-loop/README.md#wkwebview-probe)).
- **`make macos-webkit-gate`:** Pairs WebKit against Chrome on the same machine over
  large-content Source, Binary, and Treemap workloads
  ([Measured in WebKit](project/architecture/arch-macos-app.md#measured-in-webkit)).
- **`memory_guard.py` (via the `memory-guard` skill):** Checks macOS memory pressure
  before heavy runs, profiles startup and steady-state RSS across the full process tree
  (`metab`, child workers, and `WebContent`), and acts as a safety net when sizing
  retention budgets in `surface-store.js` and `PageDiscardPolicy`.

### Backend and HTTP Benchmarks

Four focused harnesses isolate server, HTTP, and engine cost without browser variance:

- **`devtools/bench_navigation.py`:** Runs ABBA-interleaved baseline and candidate
  servers on an unchanged tree, verifying golden-derived `expect` values, `compare`
  field hashes for semantic equivalence, and `304 Not Modified` revalidation across
  arbitrary `--api-cases` GET workloads
  ([Comparing File Navigation Without a Browser](dev-workflow.md#comparing-file-navigation-without-a-browser)).
- **`devtools/compare_builds.py`:** Interleaves fresh baseline and candidate `metab`
  processes to compare `spawn_to_serving`, `first_row`, `index_done`, and semantic
  tree/tally equivalence.
- **`devtools/bench_serving.py`:** Standing scale benchmark (`make benchmark`) recorded
  in [Scale Benchmark](benchmark-scale.md), reporting cold scans, client-attached scans,
  and settled rollup rows.
- **`explorations/performance-loop/scan_bench.py`:** Engine micro-benchmark for
  per-entry walker iterations and build-against-build syscall/count checks.

Correlate HTTP benchmarks with `Server-Timing` headers and `/api/event-log` (or
`/api/plugin/github/gh-requests` for GitHub lanes) to separate Python handler time,
subprocess duration, event-loop stalls, and transport wait
([Real-Time Debugging](dev-realtime-debugging.md#timing-signals)).

### Measurement Discipline and the Six-Step Performance Loop

Every optimization round follows the six-step loop in
[Load-Time Explorations](../explorations/performance-loop/README.md#the-loop):

```text
1. HYPOTHESIS  State what is slow, why, and which metric moves — before editing code.
2. MEASURE     Run the unchanged control build (n >= 3 cold or interleaved runs).
3. CHANGE      Land the smallest diff that tests that single hypothesis.
4. MEASURE     Run the candidate build back-to-back on the exact same corpus.
5. DECIDE      Apply the accept rule: non-overlapping ranges or paired ratios within
               tolerance, zero hard-gate misses, and zero unexplained tradeoff regressions.
6. RECORD      Commit experiments/exp-NNN-<slug>.md (accepted or rejected) and
               regenerate report.md via `run.py report`.
```

Follow [Measurement Discipline](dev-workflow.md#measurement-discipline) on every claim:
pair sides back to back on an unchanged corpus, inspect counts before wall-clock times,
require equal completed work, judge noise via back-to-back pair ratios rather than
min/max across distant timestamps, check anti-tradeoff metrics (`long_task_max_ms`,
`main_thread_blocked_pct`, `reserved_region_shift_px`, `tree_region_repaints`, and
retained heap), and commit pre-registered protocols (`exp-NNN-protocol.txt`) and
analysis scripts by sha256 before reading results.

### Durable Storage and Evidence Hygiene

Nothing a later step, another session, a benchmark record, or a series lock depends on
may live in `/tmp`, `$TMPDIR`, or an agent scratchpad
([Durable Storage](../explorations/performance-loop/README.md#durable-storage)):

- **Gitignored `.bench/`:** Generated corpora (`project-10`, `perf-review-corpus`), raw
  JSON profiles, backend benchmark outputs, `transitions.mjs`, `wkprobe.mjs`, and
  `click-audit.mjs` run directories.
- **Gitignored `attic/`:** Local campaign drivers, per-round configs containing local
  paths, and transient logs.
- **Committed `explorations/performance-loop/experiments/`:** Plain-text pre-registered
  protocols (`exp-NNN-protocol.txt`), committed analysis scripts, normalized ledger rows
  (`results/runs.jsonl`), and `exp-NNN-<slug>.md` write-ups—never containing absolute
  local paths or private residue.
- **Shared series lock:**
  `$(git rev-parse --path-format=absolute --git-common-dir)/metabrowser-series.lock`,
  shared across worktrees.

`tests/test_experiment_storage.py` enforces these rules on every `make verify`.

### Pre-PR and Pre-Release Performance Checklist for Agents

Before opening a performance-sensitive pull request or qualifying a release:

1. **Structural gates pass:** `make verify` is green, including
   `devtools/check_startup_scripts.py`, `tests/dom/shell-startup-requests.js`,
   `tests/test_idle_work_js.py`, `tests/test_http_caching.py`,
   `devtools/check_parity.py`, and all browserless `tests/dom/` sessions.
2. **Constants carry measurements:** Any new or adjusted budget, cache bound, or timeout
   is defined once in code with its measurement recorded beside it, never duplicated as
   an unpinned number in documentation.
3. **Cache and invalidation coherence verified:** New client or server caches align keys
   between prefetch and click reads, honor ETag/`304` and live SSE invalidation, and
   clear on root switch or source-pin change.
4. **Lifecycle safety verified:** Any retained view or sub-tab implements reversible
   `suspend()`/`resume()` and single-run `dispose()`, respects `activePreviewRoot(pane)`
   and `isHiddenInTree`, and holds bounded DOM and memory under `DEFAULT_BUDGETS`.
5. **Paired evidence recorded:** Run the matching harness from the
   [Agent Decision Matrix](#agent-decision-matrix) back to back against the control
   build, confirm zero hard-gate or anti-tradeoff regressions, and record the paired
   verdict in the PR description (or a committed `exp-NNN` artifact for campaign and
   release rounds).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
