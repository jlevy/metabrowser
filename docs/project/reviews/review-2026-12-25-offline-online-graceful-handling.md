# Review: Engineering Design Review of Online Performance and Offline Graceful Handling

**Date:** 2026-12-25

**Author:** Engineering design review (LLM-assisted)

**Status:** Complete (point-in-time full audit at `a7c9323e7`, reconciled for 48
intervening commits through `8737b79` on `main`). Findings and design recommendations
are open; no production code has been changed yet.

**Reviewed head:** `a7c9323e7` on `main` (initially audited at `9be96cd39` and
delta-reconciled across all 158 intervening commits through `a7c9323e7`, including the
Pulse, Activity, Releases, Contributors, `/api/updates`, standalone `/pulls`, FTS5
catalog search, `REFRESH_OUTCOME_POLICIES` parity gate, and explicit Git sources
changes).

**Reconciliation note (`a7c9323e7` → `8737b79` on `main`):** Forty-eight commits landed
on `main` between the full-audit snapshot (`a7c9323e7`) and this PR’s merge base
(`8737b79`). Downstream implementation layers must cover the newly landed surfaces and
respect these updated baselines and symbols:

- **Newly landed Issues and PR Commits network surfaces (`#1200`–`#1220`):**
  - *Issues backend and updates:* `issue_catalog.py`, `issue_list.py`,
    `issue_list_refresh.py`, `issue_list_route.py`, `issue_record.py`, `issue_route.py`,
    `issue_timeline.py`, `issue_prefetch.py`, `issue_freshness.py`, `issue_markdown.py`,
    `issues.py`, and `IssuesUpdateSource` (`activity.py:4261`).
  - *PR Commits backend:* `pull_commits.py`, `pull_commits_refresh.py`, and
    `pull_commits_route.py`.
  - *Frontend controllers:* `issues-panel.js` (no `online`/`offline` checks),
    `issues-page.js` (no `online`/`offline` checks), `issue-page.js`,
    `pull-commits-view.js` (no `online`/`offline` checks), and `conversation-view.js`
    (no `online`/`offline` checks).
    `#tree-content` (`src/metabrowser/server.py:2953-2958`) now holds **four** tab
    containers (`#tab-files`, `#tab-git`, `#tab-pulls`, and `#tab-issues`).
- **Intervening refactors that changed cited symbols or narrowed sub-issues:**
  - PR `#1239` (`b9ddfc5f0`) removed `autoRefreshAttempted` from
    `src/metabrowser/static/plugin-sdk-views.js` and replaced it with
    `createStandingAsk()` (`plugin-sdk-views.js:6744`), and PR `#1235` (`8b2d7522f`)
    added `armRevalidation()` (`plugin-sdk-views.js:5751`). Offline gating, visibility
    pausing of active pollers, `withRequestDeadline`, reconnect latch clearing, and
    Refresh health reporting remain open (`R32`).
  - PR `#1237` (`05df6ab6b`) replaced shape-based targeted contributor detection with
    explicit `selected: bool` validation (`contributors.py:268-296`), and PR `#1233`
    (`c9d5739ae`) introduced unified `RefreshHold` / `snapshot_verdict()`
    (`repository_snapshot.py:205-235`) and `state="held"` in
    `GithubActivityUpdateSource` (`activity.py:4192-4195`); cold failed stamps still
    emit `state="failed"` and bypass `/api/updates` memoization at
    `updates/routes.py:585` (`R34`).
  - PR `#1236` (`19312d51b`) isolated provider stores per format
    (`sources/<slug>/provider/<format-id>/`, seeded by `provider_seed.py`) and PR
    `#1200` bumped `CATALOG_SCHEMA` to `9`; `catalog_search` still silently returns
    empty on `version < 6` or SQLite/schema errors (`R35`).
- **Updated baselines at `8737b79`:** `devtools/check_startup_scripts.py` reports
  223,600 of 225,791 bytes (**2,191 bytes under budget**, vs.
  3,448 bytes at `a7c9323e7`); `tests/test_github_drawn_from_disk.py:ELEMENTS` has
  **34** entries (up from 23); `REFRESH_FAILURE_OUTCOMES` (`pull_record.py:1213-1215`)
  defines **25** codes (up from 24); `CATALOG_SCHEMA` is **9** (up from 8).

**Scope:** End-to-end audit of Metabrowser’s online fetching and prefetching, offline
and degraded-network resilience, cloud-mirror local usability, connectivity
observability, and systematic failure-simulation testing across five layers:

1. Git mirror, checkout origin store, cache acquisition, refresh coordination, object
   recovery, and `network_cause.py`.
2. GitHub plugin backend (`gh` runner, rate-budget governor, lanes, catalog and FTS5
   search, PR records, operational status, timelines, stacks, labels, prefetching,
   `repo_ops` Pulse/Activity/Releases/Contributors snapshots, `/api/updates`, and disk
   completeness).
3. Browser shell, live delivery (SSE, file watches, catalog feed), Refresh button,
   freshness UI, explicit Git sources, client caching, and error handling.
4. GitHub, Diff, Markdown, and Folder (Pulse, Activity, Contributors, Releases,
   Overview) browser frontends and shared projection store.
5. Server core, HTTP caching, event log, CLI cold and warm open paths, and the native
   macOS app.

## Executive Verdict

**Metabrowser’s storage foundation is genuinely offline-first, but its networking,
budgeting, recovery, observability, and fault-testing layers are not.** Warm mirror
opens read disk with zero network, `GET` routes serve cached JSON, WAL SQLite (now with
read-only FTS5 offline PR search), and bare Git objects atomically, every browser
library and font is vendored locally, and `tests/test_github_drawn_from_disk.py` proves
that 34 pull-request, Pulls-tab, Issues, and stack-page elements (`ELEMENTS` at
`8737b79`, up from 23 at `a7c9323e7`) render from disk with every outbound socket
refused.

Despite that strong storage base, real offline, low-bandwidth, and flaky-API sessions
fail in predictable ways, and online prefetching leaves substantial instant-transition
headroom unused:

1. **No shared connectivity plane or circuit breaker exists.** `network_cause.py`
   already classifies 17 Git and `gh` failure causes and runs a bounded TCP/DNS probe
   with a macOS control-host check (`captive.apple.com`) to separate “machine offline”
   from “GitHub unreachable.”
   Nothing consults it to gate new work.
   Fifteen pre-Issues subsystems (`StoreSession`, `CheckoutStore`, `ServedPull`,
   `ListProbe`, `pull_list_refresh`, `pull_status_scan`, `pull_cores`, `pull_prefetch`,
   `pull_timeline`, `pull_stacks`, `pull_labels`, `repo_metadata`, `activity`,
   `releases`, and `contributors`) plus the newly landed Issues and PR Commits
   refreshers (`issue_list_refresh`, `issue_prefetch`, `issue_timeline`, `issues`, and
   `pull_commits_refresh`) independently spawn doomed `git` and `gh` processes, wedge
   `StoreTurn` and `NetworkSlots` for 30 to 300 seconds, and recover on incompatible 60
   s to 60 min timers (some of which freeze across macOS sleep because they use
   `time.monotonic()`).
2. **The client conflates two distinct connectivity planes.** Local server reachability
   (Plane A: browser to `metab`, over loopback or an SSH tunnel) and upstream
   reachability (Plane B: `metab` to Git origin and GitHub) are collapsed into
   `navigator.onLine`. Going offline stops local comparison warming in `pulls-panel.js`,
   while `stack-page.js`, `pull-stacks.js`, `pull-files-tree.js`, `source-freshness.js`,
   standalone `pulls-page.js`, all 9 shared Pulse/Activity/Releases/Contributors
   projections in `plugin-sdk-views.js`, five paths in `pull-page.js`, and the newly
   landed Issues and PR Commits frontends (`issues-panel.js`, `issues-page.js`,
   `pull-commits-view.js`, and `conversation-view.js`) continue firing upstream refresh
   requests or ignore offline/visibility transitions altogether.
3. **Online aggressiveness is artificially throttled by mis-scoped budgets, unscheduled
   lanes, and missing HTTP caching.** `gh_budget.py` sums GitHub’s two separate
   5,000/hour quotas (REST `core` and GraphQL) into a single `AUTOMATIC_CORE_PER_HOUR`
   and `SPECULATIVE_CORE_PER_HOUR` counter, while `pull_prefetch.py` caps hourly
   prefetch by *starts* rather than real non-`304` cost.
   Although `307b54f75` added a dedicated `pulse_slot()` pool
   (`MAX_CONCURRENT_PULSE_REFRESHES = 2`), primary `NetworkSlots` still does not
   schedule by `gh_lanes` priority.
   Meanwhile, pinned Git revision content routes (`git/content_routes.py`) and several
   GitHub `GET` routes send `Cache-Control: no-store` even for mathematically immutable
   data, and prefetched PR records skip operational checks (`PullChecks`) and timelines
   (`pull-timeline`).
4. **Several concrete bugs break offline and transient-failure UX today.** A failed
   `/api/tree` deletes all four navigation tab containers (`#tree-content` in
   `app.js:1102-1109`; three at `a7c9323e7`, four including `#tab-issues` at `8737b79`);
   `gh_account()`—even after `307b54f75` added online coalescing—still double-spawns
   `gh` offline and swallows `network_error` before populating `_VERIFIED_ACCOUNTS`
   (`gh.py:1346-1384`); `_fetch_atomically` runs a second unbounded `git remote prune`
   on every fetch error (`cache/update.py:303-339`); `pull_prefetch.py` `_STOPS` misses
   the newly introduced `"failed:github_unavailable"` outcome
   (`pull_prefetch.py:497-507`); `stack-page.js` renders a blank body offline and loops
   non-`202` member failures indefinitely; `POST /api/source/link` and
   `SourceLink.swift` report offline fetch failures as `404`; `plugin-sdk.js`
   permanently poisons failed plugin loads; and a cold failed
   `GithubActivityUpdateSource` disables route memoization on every `/api/updates` poll
   offline.
5. **The Refresh button cannot show health status today.** `#nav-refresh`
   (`refresh-plan.js`) tracks only winner-take-all timing strings from two
   `provideTooltip` call sites in `pulls-panel.js` and drops every connectivity,
   failure, rate-limit, setup, SSE, projection, and probe signal.
   Because the eager startup-script gate sits **2,191 bytes under budget** (223,600 of
   225,791 bytes at `8737b79`; 3,448 bytes at `a7c9323e7`), the unified health model
   belongs in `shell-tools` backed by a memory-only, ETag-validated health summary from
   the server.
6. **No lightweight, systematic online/offline simulation harness exists.** While
   `test_github_drawn_from_disk.py` verifies static cold-cache reads with sockets
   blocked, no fast, deterministic fault-injection seam lets an agent simulate dynamic
   transitions (`online → offline → online`, GitHub 5xx, blackholed TCP, rate limits,
   transient blips, Plane A tunnel drops, and sleep/wake clock jumps) across both server
   and browser state machines without slow wall-clock waits.

## Design Principles and the Two-Plane Connectivity Model

The review evaluates the codebase against four operating principles:

- **Aggressive when online:** prefetch and warm what the reader is likely to open next
  within rate-limit headroom, make repeated reads idempotent and cheap (`304` or kept in
  memory), and keep foreground navigation transitions instant.
- **Graceful when offline or degraded:** keep every locally cached view usable—including
  cloud mirrors—through low bandwidth, API flakiness (5xx, connection resets), captive
  portals, full disconnection, and laptop sleep/wake; never wedge interactive controls,
  destroy cached state, or spam dead subprocesses; recover promptly when connectivity
  returns.
- **Transparent to the reader:** turn the navigation Refresh button into a calm, honest
  status indicator (green, yellow, or offline) with structured hover details explaining
  what is current, what is degraded or offline, why, and when it was last synced.
- **Strictly additive and directly testable:** land changes in a strictly additive stack
  where each layer increases robustness on its own, verified by a tight, fast,
  in-process fault-injection and simulation harness that coding agents can run directly.

One architectural distinction resolves most of the current contradictions: **Metabrowser
always operates across two independent connectivity planes.**

| Plane | Path | What Depends on It | How Loss Is Detected |
| --- | --- | --- | --- |
| **Plane A (Local / Server)** | Browser ↔ `metab` (`127.0.0.1` loopback or `metab --remote` SSH tunnel) | Reading files, trees, local Git history, cached mirrors, cached PRs, Pulse/Activity caches, KPress renders, SSE live updates | HTTP fetch transport failures and timeouts; SSE `/api/events` errors and heartbeat watchdog. Never `navigator.onLine` alone (`metab --remote` tunnels to `127.0.0.1`). |
| **Plane B (Upstream)** | `metab` ↔ Git origin and GitHub API (`git`, `gh`) and browser ↔ `avatars.githubusercontent.com` | Mirror refreshes, checkout origin acquisition, PR/catalog/check/stack/timeline/Issues/PR Commits/Pulse/Activity/Releases/Contributors refreshes, uncached PR or issue opens, avatars | `network_cause` transport classification and TCP/DNS plus control-host probe, `gh_budget` holds, `gh` auth status, co-located macOS `NWPathMonitor`, and `navigator.onLine === false` as an advisory browser-local hint only (never authoritative for server Plane B state under `metab --remote` or false-negative adapters). |

**Core invariant:** When Plane A is up and Plane B is down (the standard airplane or
dropped-Wi-Fi cloud-mirror case), *every local read, diff, search, render, and local
prefetch warmer must continue at full speed* while upstream probes and fetches back off
to a single cheap recovery canary.

## Where We Are Now: Current-State Architecture Map

### Git Mirror, Checkout Origin Store, and Cache (`cache/`, `mirror_refresh.py`, `checkout_store.py`)

- **Warm open:** `_find_for_acquisition` in `src/metabrowser/cache/acquire.py` hits a
  published store with zero network calls.
  `lifespan_refresh` in `src/metabrowser/mirror_refresh.py` starts a background refresh
  when the mirror is older than `FRESHNESS_WINDOW_S`, but currently runs it non-quietly
  (`quiet=False`).
- **Cold open:** `acquire_source` calls `check_first_clone` (`GithubProvider` runs
  `gh auth status` then `gh api repos/<o>/<r>`, stepping aside on `network_error`), then
  runs `git ls-remote` (`REMOTE_PROBE_TIMEOUT_S`) and `git fetch`
  (`GIT_ACQUISITION_TIMEOUT_S`, curl low-speed stall bound `HTTP_LOW_SPEED_LIMIT_BYTES`
  for `HTTP_LOW_SPEED_TIME_S`—which does not bound pre-TLS TCP connect hangs).
- **Checkout origin store:** `CheckoutStore.start` (`src/metabrowser/checkout_store.py`)
  runs asynchronously whenever `origin_store_wanted()` is true (the default outside
  tests). Failed acquisitions back off exponentially from `STORE_IDLE_REFRESH_S` to
  `ACQUISITION_RETRY_CAP_S`, and `_NOT_RETRIED_UNASKED` permanently disables automatic
  retries after `timed_out`. While `acquiring` or `absent`,
  `CheckoutRevisions.list_refs` cleanly falls back to the checkout’s own remote-tracking
  refs.
- **Cadence and concurrency:** Visible origin-branch pages probe every `STORE_PROBE_S`
  via `POST /api/source/refresh {"for": "page"}` (waiting up to `STORE_PROBE_WAIT_S` on
  the HTTP handler); non-branch pages (tags, commit IDs, PR heads, working trees) rely
  on `run_idle_refresh` (`STORE_IDLE_REFRESH_S`). `RefreshCoordinator` now runs two FIFO
  `NetworkSlots` pools (`MAX_CONCURRENT_REFRESHES = 2` for mirrors/PRs and
  `MAX_CONCURRENT_PULSE_REFRESHES = 2` for Pulse/Activity/Releases/Contributors) plus
  unslotted probes, `StoreTurn`, and `pull_timeline`’s own lock.
- **Network diagnostics:** `network_cause.probe()` in `src/metabrowser/network_cause.py`
  is called exclusively from `src/metabrowser/builtin_plugins/github/gh.py`. No Git
  acquisition, mirror refresh, or checkout-store path invokes or reads it.

### GitHub Plugin Backend and `/api/updates` (`builtin_plugins/github/`, `updates/`)

- **Disk-backed reads and WAL/FTS5:** Every `GET` route serves local JSON, WAL SQLite
  (`CATALOG_SCHEMA = 9` with FTS5 `pulls_fts`, `issues`, `repo_ops`,
  `ProviderBlobStore`, and per-format provider stores
  `sources/<slug>/provider/<format-id>/` seeded via `provider_seed.py` as of `#1200` and
  `#1236`; schema v8 at `a7c9323e7`), or Git store data atomically.
  `GET /api/plugin/github/pulls?q=...` is 100% read-only offline (verified under
  `chmod 0o500` in `tests/test_github_pull_catalog_fts.py`). Only
  `POST /api/plugin/github/pull-timeline` still runs blocking GraphQL inside an HTTP
  handler under its own `asyncio.Lock` outside `RefreshCoordinator`.
- **Canonical outcome parity gate:** `pull_record.py:1213-1215` defines
  `REFRESH_FAILURE_OUTCOMES` (25 codes at `8737b79`, up from 24 at `a7c9323e7`,
  including `"github_unavailable"` and `"not_github"`), unified via
  `gh_lists.refresh_outcome_for_error()`. `tests/test_refresh_outcome_parity.py`
  enforces exact set equality between Python `REFRESH_FAILURE_OUTCOMES` and JS
  `window.metabrowser.REFRESH_OUTCOME_POLICIES` (`static/plugin-sdk-views.js`) and bans
  local outcome sets in shipped JS.
- **Budgeting and prefetching:** `gh_budget.py` enforces `BACKGROUND_FLOOR`, a combined
  rolling-hour `AUTOMATIC_CORE_PER_HOUR`, and a speculative sub-share
  `SPECULATIVE_CORE_PER_HOUR`. `pull_prefetch.py` processes local Git file lists in
  parallel (`LOCAL_LISTS_AT_ONCE`), then processes GitHub records and file lists
  sequentially one item at a time under start-counted `RECORDS_PER_HOUR`,
  `RECORDS_PER_SCAN`, and `FILES_PER_HOUR` caps, without reading operational status
  (`PullChecks`) or timelines.
- **New Pulse/Activity/Releases/Contributors and `/api/updates` surfaces:**
  `repo_metadata.py`, `activity.py`, `releases.py`, and `contributors.py` write to
  `repo_ops` with `reuse_verified_account()` (`ACCOUNT_VERIFY_TTL_S`), per-page ETags,
  and last-known-good preservation, while `/api/updates` composes strictly offline from
  local Git and WAL SQLite.
  PR `#1233` added unified `RefreshHold` / `snapshot_verdict()`
  (`repository_snapshot.py:205-235`) and `state="held"` in `GithubActivityUpdateSource`,
  and PR `#1237` added explicit `selected: bool` validation in
  `contributors.py:268-296`. However, failure holds are 180–300 s with no `reconnect`
  fast-path, rate holds do not bridge between sibling Pulse surfaces across restarts,
  and cold failed `github-activity` still hits `state="failed"` and disables
  `/api/updates` memoization (`updates/routes.py:585`).
- **Issues and PR Commits surfaces (`#1200`–`#1220`, landed after `a7c9323e7`):**
  `issue_catalog.py`, `issue_list.py`, `issue_list_refresh.py`, `issue_list_route.py`,
  `issue_record.py`, `issue_route.py`, `issue_timeline.py`, `issue_prefetch.py`,
  `issue_freshness.py`, `issue_markdown.py`, `issues.py`, `IssuesUpdateSource`
  (`activity.py:4261`), and `pull_commits.py` / `pull_commits_refresh.py` /
  `pull_commits_route.py` extend the same disk-backed WAL and refresh architecture and
  require identical `ConnectivityCoordinator` gating, rate-hold sharing, and offline
  resilience in downstream Stack #1245 layers.

### Browser Shell and Live Delivery (`static/`, `events_route.py`, `sse.py`, `file_watches.py`)

- **Asset self-sufficiency:** All runtime scripts, stylesheets, WOFF2 fonts,
  Highlight.js grammars, Mermaid chunks, Chart.js, Mustache, and KPress assets are
  vendored and served same-origin (`font-src 'self'`, `connect-src 'self'`). Only
  Markdown remote images and `avatars.githubusercontent.com` touch the public internet.
- **SSE and watches:** `/api/events?scope=root-depth-2` delivers atomic `fs.snapshot`,
  `fs.change`, `catalog.change`, `file.changed`, `capability.update`, and
  `fs.resync_required`, with comment heartbeats (`: heartbeat`) every
  `SSE_HEARTBEAT_INTERVAL_S`. Client reconnect backs off up to `_ES_BACKOFF_CAP_MS`
  after `_ES_MAX_CONSECUTIVE_ERRORS`, with zero UI visibility and no `online`/wake
  trigger.
- **Refresh button, freshness row, and explicit Git sources:** `#nav-refresh`
  (`static/refresh-plan.js`) runs `PARTS` sequentially (visible parts first, then hidden
  parts) and renders a single timing string on hover.
  `#source-freshness` (`static/source-freshness.js`) mounts only on pinned revisions and
  explicit Git sources (`static/source-qualified.js`)—never on working-tree checkouts or
  plain folders.
- **Core shell connectivity awareness:** `src/metabrowser/static/` contains zero
  `window` `online`/`offline` listeners and zero `navigator.onLine` checks.

### GitHub, Diff, Markdown, and Folder Frontends (`builtin_plugins/{github,diff,markdown,folder}/`, `plugin-sdk-views.js`)

- **Keeps and warmers:** Seven separate client-side caches hold comparisons
  (`comparison-prefetch.js`), rendered diffs (`rendered-keep.js`), Guided Review steps
  (`guide-reads.js`), PR Markdown texts and sizes (`pull-page.js`), row/stack change
  lines and readiness (`row-lines.js`, `stack-lines.js`, `row-readiness.js`), and WebKit
  held images (`place-rendered.js`), plus the new `MetabrowserObjectStore` projection
  store (`static/plugin-sdk-views.js:6090-9520`) backing Pulse, Activity, Contributors,
  Releases, Overview repo-pulse, and Commits contributor lookup.
  Compared with
  [the visible-first prefetch plan](../specs/active/plan-2026-11-30-prefetch-visible-first.md),
  Docs comparison reuse, `documentRendered`, and news-only breathing landed, while the
  unified keyed read keep, SSE push invalidation, tiered `pulls-prefetch`, and
  `stack-page.js` parity remain open.
- **Offline gaps:** `pulls-panel.js`, `pull-page.js`, `stack-page.js`, and
  `issue-page.js` listen to `online`/`offline`, but `stack-page.js`, `pull-stacks.js`,
  `pull-files-tree.js`, standalone `pulls-page.js`, all 9 shared projections in
  `plugin-sdk-views.js`, several `pull-page.js` paths, and the newly landed
  `issues-panel.js`, `issues-page.js`, `pull-commits-view.js`, and
  `conversation-view.js` still fire upstream requests offline or hold failure latches
  across reconnect (`createStandingAsk()`—which replaced `autoRefreshAttempted` in
  `#1239`—plus `selectedFetchRequested`, `comparisonAttempted`, `docsFor`, and
  `commitTimeline.settled`).

### CLI, Server HTTP Caching, and Native macOS App (`cli/`, `server.py`, `apps/macos/`)

- **CLI paths:** Warm repo/blob/tree/checkout opens are zero-network.
  Uncached PR URLs in serve mode (`cli/git_pin_cli.py`) block before Uvicorn binds;
  `--doctor` hits GitHub via `gh auth status` despite `cli/doctor.py` stating no check
  opens a network connection; no `--offline` flag exists.
- **HTTP caching:** Stamped static, plugin, and KPress assets are `immutable`.
  Filesystem `/api/file` and `/api/rollup` support ETags, and `activity.py` /
  `releases.py` add in-process memoization with `304`, but pinned Git revision routes
  (`git/content_routes.py`) still send `no-store`, `/api/kpress/render` sends `no-cache`
  with no ETag, GitHub PR `GET` routes pair `no-store` with `ETag`, and
  `/api/index/progress` `304` handling is unreachable.
- **macOS app:** Opens cached mirrors offline cleanly for repo/PR/cached-branch URLs via
  canonical repo sessions and `POST /api/source/link`. Has zero `NWPathMonitor`, zero
  `NSWorkspace.didWakeNotification`, drops mirror windows from `session.json`,
  serializes cached mirrors behind cold clones on `repositoryLaunchGate`, and shows a
  blank popover body on offline View on GitHub failures (`WebPane.swift`).

## Strengths to Preserve

These properties already hold in code and tests and must survive every change below:

- **Zero-network warm opens and atomic disk durability:** Warm `acquire_source` hits,
  `git fetch --prune --atomic`, `state.yml` preservation on failure, atomic JSON writes
  under `source_alias_lock`, WAL SQLite `repo_ops` with read-only FTS5 offline search,
  and resumable per-page commits in `pull_list_refresh.py` and `pull_status_scan.py`.
- **Canonical refresh-outcome parity gate (`tests/test_refresh_outcome_parity.py`):**
  Single source of truth between Python `REFRESH_FAILURE_OUTCOMES` and JS
  `REFRESH_OUTCOME_POLICIES`, preventing outcome drift across the server and UI.
- **Process-group isolation and read-only checkout guarantee:** `ACQUISITION_POLICY`
  with `darwin_group.Guardian`, `GIT_NO_LAZY_FETCH=1` on store reads, and
  `OVERLAY_FETCH_CONFIG` keeping user checkouts untouched.
- **Local-first GitHub file lists, offline `/api/updates` composition, and smart
  probes:** Bulk `fetch_pull_heads` + local `PullFileList` computation
  (`pull_prefetch.py`), strictly offline `/api/updates` composition with local
  `ref-moved` fallback when `github-activity` is stale or failed, `/issues` ETag probes,
  `checks_digest` noise filtering, and `gh_requests.py`.
- **Pure browserless state machines and zero-CDN asset vendoring:** Testable DOM-free
  controllers across `static/` and `builtin_plugins/github/`, sandboxed `about:srcdoc`
  Mermaid rendering (`diagram-frame.js`), and `test_github_drawn_from_disk.py`.
- **Shared `network_cause` vocabulary and control-host probe:** `network_cause.py`
  already maps Go and curl errors into 17 typed causes and distinguishes “GitHub
  unreachable” from “machine offline” without sending credentials.

## Fundamental Architectural and Design Changes

Eight structural changes address the root causes across every layer.
Each is designed to stack strictly additively on top of the previous layer, and point
fixes that do not require these shifts are catalogued in
[Focused Findings](#focused-structural-point-fix-and-bug-findings).

### A1: Unified Two-Plane Connectivity Coordinator and Circuit Breaker

**Problem:** Server subsystems (the 15 pre-Issues refreshers plus the 5 Issues and PR
Commits refreshers) and nine+ browser controllers/projections independently discover
network loss, wait out full subprocess timeouts, and sit in mismatched static holds (60
s to 60 min) that pause during macOS sleep (`time.monotonic()`) and never wake together
when connectivity returns.

**Design:**

1. **Server-side `ConnectivityCoordinator` (`src/metabrowser/connectivity.py`, built on
   `network_cause.py`):**
   - Generalize `network_cause.probe(host=..., port=...)` to support any origin host
     (and honor `ALL_PROXY` for curl/Git parity alongside `HTTPS_PROXY` for `gh`).
   - Maintain per-host state:
     `state: Literal["online", "degraded", "offline", "manual_offline"]`,
     `cause: NetworkCause | None`, `last_probe: ProbeResult | None`, `last_ok_at`,
     `failing_since`, `consecutive_failures`, and `next_probe_at` tracked against a
     **sleep-aware monotonic clock** (`time.clock_gettime(time.CLOCK_MONOTONIC)` on
     macOS/Darwin, which uses `mach_continuous_time()` and advances across sleep without
     NTP jumps; `time.CLOCK_BOOTTIME` on Linux; falling back to clamped wall-clock time
     only where unsupported) plus a **strictly directional** sleep-wake drift detector
     comparing the sleep-aware continuous clock against the uptime clock
     (`(delta_continuous - delta_uptime) > WAKE_DRIFT_S`, e.g., `CLOCK_MONOTONIC` vs.
     `time.monotonic()`/`CLOCK_UPTIME_RAW` on macOS, or `CLOCK_BOOTTIME` vs.
     `CLOCK_MONOTONIC` on Linux; on wall-clock fallback, strictly positive
     `(delta_wall - delta_monotonic) > WAKE_DRIFT_S`, never `abs(...)`, so backward NTP
     or manual clock steps cannot falsely clear failure holds during an active outage).
   - **Circuit-breaker rule:**
     - Any transport success from `git` or `gh` immediately transitions the host to
       `online`, clears negative probes, resets consecutive failures, and fires a
       wake-up callback to `StoreSession`, `CheckoutStore`, `ServedPull`, `ListProbe`,
       `pull_status_scan`, `pull_cores`, `pull_prefetch`, `pull_stacks`, `pull_labels`,
       `repo_metadata`, `activity`, `releases`, `contributors`, and the newly landed
       Issues and PR Commits refreshers (`issue_list_refresh`, `issue_prefetch`,
       `issue_timeline`, `issues`, and `pull_commits_refresh`), with small ±15% jitter
       so multiple open servers do not stampede GitHub after laptop wake.
     - Any `TRANSPORT_CAUSES` failure reports `(host, cause)` and triggers at most one
       coalesced `network_cause.probe()`. If the probe fails (especially with
       `control.reachable == False`), state becomes `offline`; if only one call failed
       or the origin returned 5xx (`server_error`), state becomes `degraded`.
     - While `offline`, **all automatic, idle, probe, and speculative jobs fast-defer**
       without spawning `git` or `gh` or occupying `StoreTurn`/`NetworkSlots`. A single
       lightweight TCP/DNS **half-open canary** probes on bounded backoff while a page
       is visible (e.g., 5 s → 10 s → 20 s → 30 s cap, tuned by measurement).
     - **Explicit reader actions (`retry=True`, Refresh click while automatically
       `offline`)** bypass an automatic outage breaker; if they succeed, they
       immediately heal every subsystem.
       (In `manual_offline`, ordinary Refresh runs local rereads only—see below.)
   - **External reachability hint route (`POST /api/source/connectivity`):**
     - **Browser `online`/`offline` hints are strictly advisory:** they must **never**
       directly transition server Plane B state to `offline` or pause server-side Plane
       B work. On `metab --remote` SSH tunnels (where browser and server run on different
       hosts) or when `navigator.onLine` reports a false negative on VPNs or virtual
       adapters, trusting a client `offline` hint would falsely trip the server’s Plane
       B circuit breaker for all tabs and sessions.
       Instead, browser hints act solely as a coalesced trigger for a bounded
       server-side `network_cause.probe()` (for example, prompting an immediate canary
       probe on `offline → online` or scheduling a server verification probe on
       `online → offline`).
     - **Verified co-located OS hints:** Only a server-side probe or transport failure,
       an explicit user `--offline` / `manual_offline` toggle, or a verified local OS
       `NWPathMonitor` / wake signal from a co-located native macOS app (`apps/macos/`)
       may directly pause server-side Plane B speculative work.
     - **Origin and CSRF checks:** Because this route sits under `/api/*`,
       `_HostValidationMiddleware` (`src/metabrowser/server.py:943-1051`) enforces
       same-origin proof and `Content-Type: application/json` checks for browser
       callers, while co-located native macOS app posts (sending
       `Content-Type: application/json` with no `Origin` or `Sec-Fetch-Site` header,
       matching `curl` and `metab --api`) remain accepted.
   - **Explicit offline mode (`--offline` / `METABROWSER_OFFLINE=1`):** Sets
     `state = "manual_offline"` for metered links, captive portals, or intentional
     air-gapped work, guaranteeing zero upstream network traffic—including on ordinary
     Refresh clicks, which run local Plane A rereads only—until the user explicitly
     disables Work Offline (for example via the network status control) or invokes an
     explicit Force Refresh / Go Online action.
2. **Browser-side two-plane model (`ConnectivityHealth` in `shell-tools`):**
   - Track `planeA` (`ok | reconnecting | unreachable`, driven by SSE `/api/events`
     state, heartbeat watchdog, and HTTP transport failures) separately from `planeB`
     (`online | degraded | offline | manual_offline`, driven by server health, with
     `navigator.onLine === false` treated only as an advisory browser-local hint that
     never overrides a healthy server-reported Plane B on `metab --remote`).
   - Keep **every local-only operation** (local file reads, cached PR reads, local Git
     diffs, `createComparisonWarmer`, `warmGuide`, `warmReveal`, `readRevealAhead`,
     cache-only `pulls-prefetch`, local `/api/updates`, offline FTS5 PR search) running
     whenever `planeA === "ok"`, regardless of `planeB`.

### A2: Resource-Split, Headroom-Adaptive GitHub Budget, Lane Scheduling, and Transient Retries

**Problem:** Online prefetching is artificially choked when thousands of GitHub API
points remain unused, background jobs starve visible user interactions in FIFO
`NetworkSlots`, and single transient 502/503 or connection-reset errors abort entire
multi-page refreshes.

**Design:**

1. **Split `gh_budget.py` rolling ceilings by resource (`core` vs.
   `graphql`):** GitHub grants 5,000 REST `core` points/hour and a separate 5,000
   GraphQL points/hour.
   Track separate rolling ceilings and speculative shares for `core` and `graphql` so a
   100-point GraphQL catalog backfill never blocks REST PR prefetching (and REST
   prefetch reservations never block the GraphQL cores walk).
2. **Make speculative budgets headroom-adaptive and cost-based:**
   - Scale the speculative ceiling smoothly with observed `remaining / limit` (generous
     above 60% remaining, tapering linearly toward `BACKGROUND_FLOOR`, zero below it).
   - Replace start-counted `RECORDS_PER_HOUR` and `FILES_PER_HOUR` in `pull_prefetch.py`
     with actual non-`304` points spent, so conditional `304` revalidations and failed
     attempts never burn prefetch quota.
   - Benchmark raising GraphQL core batches (`MAX_CATALOG_MEMBERS`) from 8 toward 25
     (already observed at `cost = 1` in `gh.py:926`) and raising GitHub metadata
     prefetch concurrency from 1 to 2 while keeping `StoreTurn` single-writer for Git.
3. **Schedule `NetworkSlots` by `gh_lanes` priority and separate slow Git transfers:**
   - Replace the binary `_selected`/`_ordinary` queue in `NetworkSlots`
     (`mirror_refresh.py:985-1046`) with a priority queue ordered by
     `gh_lanes.current_lane()` (`visible > attended > prefetch > background`, with
     anti-starvation promotion), keeping `pulse_slot()` isolated from slow cold clones.
   - Separate Git transport slots (`git fetch` / cold acquisition, which can run for
     tens of seconds) from GitHub API slots (`gh`, typically 0.2–3 s), or cap background
     and acquisition lanes to at most 1 slot so `visible` reads and `pull-cores-prepare`
     never stall or bail out with `"busy"`.
   - Fix `_fetch_account()` (`gh.py:1346-1363`) to propagate `network_error` instead of
     double-spawning and swallowing it, enable short-TTL `reuse_verified_account()`
     across `gh_lists.active_account()` (not only the 4 Pulse modules), and remove
     redundant per-page `active_account()` calls in `pull_files_refresh.py`.
4. **Add bounded transient retry for idempotent reads:**
   - Inside `gh_api` / `gh_graphql` (every call is read-only), retry `502`/`503`/`504`
     and `connection_reset` 1 to 2 times with short jittered backoff (e.g., 0.4 s, 1.2
     s) subject to three strict coordination rules with `ConnectivityCoordinator`,
     `NetworkSlots`, and caller deadlines:
     1. *Stay within the caller’s remaining deadline:* retries must never extend HTTP
        handler waits past `STORE_PROBE_WAIT_S` or a job’s overall timeout budget, and
        must abort before sleeping if the remaining budget cannot cover backoff plus the
        next attempt.
     2. *Re-check the circuit breaker before every retry attempt:* if another worker
        trips `ConnectivityCoordinator` to `offline` or the user enables
        `manual_offline` during backoff, abort remaining retries immediately without
        spawning another `gh` subprocess.
     3. *Report failure to `ConnectivityCoordinator` only once retries exhaust:* a
        single recoverable 502/503 or connection reset must not trip the shared breaker
        prematurely; if a retry succeeds, report success normally, and only record the
        failure once the retry budget is spent.
   - Ensure every GitHub job routes `GhServerError` through
     `gh_lists.refresh_outcome_for_error()` → `"github_unavailable"`, and add
     `"failed:github_unavailable"` to `pull_prefetch.py` `_STOPS`.
   - Add one fast jittered retry (~2 s, bounded by caller deadline and breaker checks)
     on transient `StoreSession` branch probes before entering a failure hold.

### A3: Pre-Connect Bounds and Lock-Free Waits on Git Origin Transport

**Problem:** `HTTP_LOW_SPEED_TIME_S` does not fire before TCP connect and TLS complete,
leaving `git fetch`, `git remote prune`, and `pull_refs.fetch_into_store` exposed to
~300 s libcurl hangs on blackholed networks.
Meanwhile, cross-process waits hold `StoreTurn` and `NetworkSlots` for 60 s to 33 min,
and overlay maintenance mutates local refs/symlinks before checking origin reachability.

**Design:**

1. **Pre-connect reachability gate and bounded connect phase:** Before any `git fetch`,
   `git remote prune`, or `pull_refs.fetch_into_store` against an `https://` origin
   whose host has not succeeded recently (e.g., within `PROBE_INTERVAL_S`), consult
   `ConnectivityCoordinator` (a single 3 s TCP/DNS probe) so dead or blackholed hosts
   fail in ≤3 s instead of 300 s.
2. **Stop unconditional `git remote prune` on fetch errors
   (`cache/update.py:303-339`):** Only run `mirror_prune_args` when
   `classify_remote_failure(exc.stderr_summary)` does not classify the failure as
   transport, auth, HTTP, or rate-limit—i.e., genuine ref transaction/directory-file
   clashes—and pass an explicit bounded timeout.
3. **Check origin reachability before mutating overlay state:** In `update_store`, run
   `ls-remote --symref` *before* `sweep_dangling_refs`. In `pull_refs.fetch_into_store`,
   confirm reachability before `own_boundary` replaces the dynamic `shallow` symlink.
4. **Never hold `StoreTurn` or `NetworkSlots` while waiting on cross-process locks:**
   Await `wait_for_source_reservation` in `CheckoutStore._acquire` *before* taking
   `StoreTurn` (re-checking `_cached` afterward).
   In `pull_refs._take_fetch_lock`, release `NetworkSlots` while backing off on a busy
   external lock (or follow the external refresh).
   Make automatic `CheckoutStore` acquisition and quiet `page_ask` fetches preemptible
   (`background=True`) until a reader explicitly joins them.

### A4: Complete Online-to-Offline Warming, Immutable Caching, and Push Invalidation

**Problem:** Even after browsing online, unvisited PRs and stacks lack key local pieces
offline (checks, timelines, stack member records, labels, avatars), while online
revisits and tab switches re-transfer immutable or already-fetched responses because of
`no-store` headers, missing keeps, and high-frequency polling.

**Design:**

1. **Close offline cloud-mirror completeness gaps while online:**
   - Once GraphQL and REST budgets are split (A2), include `keep_pull_status` (1 GraphQL
     point) on top prefetched PR records so prefetched PRs open with full readiness and
     `PullChecks` both instantly online and completely offline.
   - Refactor `POST /api/plugin/github/pull-timeline` into a cache-only
     `GET /api/plugin/github/pull-timeline` plus a coordinator-managed
     `POST /api/plugin/github/pull-timeline-refresh` (honoring `ConnectivityCoordinator`
     and persisted rate-limit holds, persisting completed pages incrementally), and
     include top prefetched PRs.
   - Prefetch member `PullRecord`s for visible native stacks (not only file lists) so
     `/stack/<n>` opens offline without missing-member blanks.
   - Warm `labels.json` once per repository alongside catalog init rather than waiting
     for a colorless label to paint.
   - Allow `pull_prefetch` to compute local `PullFileList` from already-cached store
     commits when offline (marking `base_from` honestly) instead of falling through to
     doomed GitHub REST calls.
   - **Offline avatars (client fallback first; strict security bounds if proxied):**
     Rendering a deterministic client-side initial monogram or `personGlyph()` when
     offline eliminates broken images and avoids adding a fourth outbound server HTTP
     chokepoint. If a bounded, disk-backed same-origin avatar cache route
     (`/api/plugin/github/avatar`, under cache reclaim) is later added to close the
     final remaining gap in `tests/test_github_drawn_from_disk.py:GAPS`, it must enforce
     all four of the following constraints before implementation:
     1. *Catalog/record URL allowlist (no open proxy or cache-eviction abuse):* accept
        only avatar URLs (keyed by opaque digest) already recorded in the local GitHub
        catalog or PR/issue/contributor records—never arbitrary query-supplied URLs or
        freeform size parameters.
     2. *SSRF prevention:* restrict upstream requests strictly to
        `https://avatars.githubusercontent.com`, disable unvalidated redirects
        (`follow_redirects=False` or per-hop host and public-IP re-validation), and
        enforce explicit connect/read timeouts and per-image byte caps.
     3. *Same-origin XSS prevention:* enforce a strict raster-only MIME and magic-byte
        allowlist (`image/png`, `image/jpeg`, `image/webp`, `image/gif`—explicitly
        banning `image/svg+xml` and HTML) and serve responses with
        `X-Content-Type-Options: nosniff` and
        `Content-Security-Policy: default-src 'none'; sandbox`
        (`raw_sandbox_csp(active_content=False)`).
     4. *Explicit 4th outbound chokepoint:* wire the avatar HTTP fetcher as a declared
        4th chokepoint sharing `gh`/system proxy and TLS settings, tracked under its own
        `avatars.githubusercontent.com` host entry in `ConnectivityCoordinator`, and
        intercepted by `A8`’s `FaultInjector`.
2. **Fix HTTP caching on immutable and ETag-backed routes:**
   - Pinned Git revision content (`git/content_routes.py`) is immutable per
     `(store_tag, commit_oid, blob_oid, build_tag)`, but per
     `src/metabrowser/http_caching.py:186-206` and filesystem `raw_file`
     (`src/metabrowser/server.py:5587-5599`), `git_revision_raw` may emit
     `immutable_headers(etag)` (`private, max-age=31536000, immutable`) **only** when
     the request URL carries a verified `?v=<address_version>` token
     (`http_caching.address_version(...)`) incorporating
     `(store_tag, commit_oid, blob_oid, build_tag)` and the media type is
     profile-independent (raster images), paired with
     `raw_sandbox_csp(active_content=False)` on 200, 304, and range responses.
     Never emit bare `immutable_headers` on unversioned `/api/raw?path=...` URLs:
     unversioned requests, mismatched `?v=` tokens, and non-profile-independent media
     types (such as SVG or HTML) must fall back to `etag_headers(etag)`
     (`Cache-Control: no-cache`). Give `git_revision_file`, `git_revision_tree`,
     `git_revision_rollup`, and `git_revision_kpress_render` build-scoped ETags
     (`etag_headers`).
   - Add a content/mtime-scoped ETag to filesystem `/api/kpress/render`.
   - Switch GitHub plugin `GET` routes (`sidekick.py`) from `Cache-Control: no-store` +
     `ETag` to `etag_headers(etag)` (`Cache-Control: no-cache` + `ETag`), and add
     revision-scoped ETags to `pull-markdown`, `pull-rendered-diff`, `pull-image`,
     `guided-review`, and `pull-size`.
   - Fix `/api/index/progress` so active scans emit `304` and `app.js` revalidates, and
     fix `/api/updates` memoization so a cold failed `github-activity` snapshot does not
     re-run streaming `git log -z` on every poll offline.
3. **Unify client-side keeps and replace tight polling with SSE push:**
   - Promote `createComparisonKeep`’s join-and-LRU pattern to a shared deadline-bounded
     keyed read keep used by `pull-page.js`, `stack-page.js`, `pulls-panel.js`
     (`comparisonRows`), `view=types` (eliminating double fetches), `pull-size`
     (prefetched on record load), `pull-markdown` (unifying `warmGuide` and
     `requestMarkdown`), and `guide-reads.js`.
   - Align `documentRendered` prefetch `view` parameter with the reader’s saved
     `diff.show` and `github.docs.show` preferences.
   - Replace `PREFETCH_WATCH_MS` (250 ms), `GIT_PULSE_POLL_INTERVAL_MS` (200 ms),
     `REPO_METADATA_POLL_INTERVAL_MS` (250 ms), and 1 s job-status polling across GitHub
     and Pulse views with push events on `/api/events` (with slow fallback polling and
     exponential error backoff).

### A5: Non-Destructive Browser Shell, Projections, and Half-Open Socket Recovery

**Problem:** Transient Plane A hiccups (server restart, SSH tunnel drop, laptop wake)
destroy cached files, Pulse/Activity views, and navigation tabs, poison on-demand plugin
loaders forever, and leave SSE streams, projections, and `POST` actions wedged.

**Design:**

1. **Stale-while-revalidate refresh and non-destructive error handling:**
   - Change `rereadFiles()` (`app.js:7568-7580`) from `.clear()` to marking entries in
     `fileNeedsRevalidate` (skipping invalidation on unchanged pinned commits, and
     preventing failed `/api/file` reads from wiping mounted Pulse/Activity/Contributors
     views before `handle.refresh()` runs).
   - Change `selectFile()` (`app.js:6547-6572`, `navigation.js:1237-1255`) to render the
     cached file with a quiet degraded advisory when conditional revalidation fails with
     `ServerUnreachableError`.
   - Fix `failTree()` (`app.js:1102-1109`) to target `#tab-files` only and retain
     mounted rows during a failed refresh.
2. **Recoverable plugin and asset loading:** Evict rejected promises from `_pluginLoads`
   and `_pluginStyleLoads` in `plugin-sdk.js:255-409`, reject `_loadPluginElement` on
   error/timeout, and replace permanent `"failed"` latches in `loadLinkCards` and
   `loadStateGlyphs` with cooldown retries.
3. **Connectivity- and visibility-aware projections and standalone routes:**
   - Wire `online`/`offline`, `visibilitychange`, `withRequestDeadline`, and
     `createStandingAsk().forget()` reset-on-reconnect (PR `#1239` replaced
     `autoRefreshAttempted` with `createStandingAsk()`, and PR `#1235` added
     `armRevalidation()`) into all 9 shared projections in `static/plugin-sdk-views.js`.
   - Attach full `online`/`offline`/`visibilitychange`/`pagehide`/`pageshow` lifecycle
     listeners to `createStandalonePullsSession` (`pulls-page.js:470-526`) and register
     it as `"page"` (with `provideTooltip`) so Refresh treats it as visible.
4. **Tiered client request deadlines and half-open SSE detection:**
   - Apply `withRequestDeadline` to `POST /api/source/pin` (including the ref menu in
     `plugin-sdk-views.js:1205`), `source-freshness.js:1572` qualified status follow-up,
     `POST /api/events/watch`, `GET /api/catalog`, `GET pull-markdown`,
     `guide-reads.js`, `diff/rendered-keep.js`, Pulse projections, and per-part bounds
     in `refresh-plan.js`.
   - Emit a lightweight named SSE `heartbeat` event every `SSE_HEARTBEAT_INTERVAL_S`
     (alongside or replacing `: heartbeat` comments, which `EventSource` hides from JS),
     close and recreate `EventSource` if silent past
     `2 × SSE_HEARTBEAT_INTERVAL_S + 5 s`, and cancel reconnect backoffs immediately on
     `window` `online`, `visibilitychange`, and wall-clock sleep/wake jumps.
   - Reset all transient failure latches in `pull-page.js` and projections and resume
     paused pollers across `source-freshness.js`, `pulls-panel.js`, `pulls-page.js`,
     `stack-page.js`, `pull-stacks.js`, `pull-files-tree.js`, `file-watches.js`,
     `catalog-feed.js`, and the newly landed Issues and PR Commits frontends
     (`issues-panel.js`, `issues-page.js`, `issue-page.js`, `pull-commits-view.js`, and
     `conversation-view.js`) on reconnect.

### A6: Unified Connectivity Health Indicator (Green, Yellow, Offline) and Hover Details

This design fulfills the user’s observability requirement while respecting all
repository gates: the eager startup-script budget (2,191 bytes of headroom at `8737b79`;
3,448 bytes at `a7c9323e7`), OKLCH status contrast rules
(`tests/test_design_vocabulary.py`), `.icon-btn` primitive parity
(`docs/design-system.md`), `tests/test_refresh_outcome_parity.py`,
`tests/test_reader_messages.py`, `devtools/check_tooltips.py`, and
`devtools/check_parity.py`.

#### 1. Server Health Contract (Consumer-Agnostic Core + Provider Hook)

Add a memory-only, ETag-validated `GET /api/health` route (working identically across
plain folders, repository folders, and cloud mirrors—and pushed as `health.update` on
`/api/events` when SSE is active) returning structured in-memory health with zero
subprocesses and zero disk scans:

```json
{
  "level": "online | degraded | offline",
  "mode": "folder | checkout | mirror",
  "connectivity": {
    "state": "online | degraded | offline | manual_offline",
    "cause": "dns_failed | connect_timeout | rate_limited | server_error | null",
    "control_reachable": true,
    "probed_at": "2026-12-25T12:00:00Z",
    "next_retry_at": "2026-12-25T12:00:30Z"
  },
  "subsystems": [
    {
      "id": "mirror | origin_store | github | watcher",
      "level": "online | degraded | offline",
      "summary": "Plain reader sentence (checked by test_reader_messages)",
      "last_ok_at": "2026-12-25T11:58:00Z",
      "refreshing": false,
      "reset_at": null,
      "consecutive_failures": 0
    }
  ]
}
```

- **Core remains consumer-agnostic:** `RepositoryProvider` adds an optional
  `health_summary(context) -> SubsystemHealth | None` hook implemented by
  `GithubProvider` from in-memory `ConnectivityCoordinator`, `gh_budget`,
  `kept_github_status`, `ListProbe._failed`, `ServedPull._probe_failed`, and
  scan/prefetch/Pulse snapshot state.
- **Working-tree checkouts gain visibility:** `GET /api/health` (and
  `/api/source/status`) includes `CheckoutStore` state (`acquiring` / `absent` /
  `ready`, reason, `next_retry_at`) even before a `MirrorSession` is adopted, so offline
  origin acquisition failures are no longer invisible (`UNSERVED_FRESHNESS`).
- **Probe failures surface in seconds:** `StoreSession._probe`, `ServedPull._probe`, and
  `ListProbe._run` record `last_probe_outcome` and `last_probe_cause` into the health
  model so an outage turns the indicator yellow or offline within ~5 s instead of
  waiting 60–90 s.
- **Outcome parity:** Any new outcome code added to Python `REFRESH_FAILURE_OUTCOMES`
  must be added to JS `window.metabrowser.REFRESH_OUTCOME_POLICIES` in the same commit
  (`tests/test_refresh_outcome_parity.py`).

#### 2. Client Aggregation (`createHealthMonitor` in `shell-tools`)

Place the pure state machine (`describeHealth`, `createHealthMonitor`) in `shell-tools`
(inside `static/refresh-plan.js` or a companion `static/health-status.js` in
`on_demand_script_bundles["shell-tools"]`, consuming **0 bytes** of the eager startup
budget).

- Replace timing-only `provideTooltip(tab, fn)` with `provideHealth(partId, fn)` +
  `notifyHealth()` on `MetabrowserRefreshPlan`. Every active surface registers directly:
  - `server` (Plane A: SSE state + fetch reachability),
  - `source` (Plane B mirror or checkout origin store, mounted on working-tree checkouts
    with an origin store as well as pinned revisions),
  - `pulls` (`pulls-panel.js` and standalone `pulls-page.js`),
  - `issues` (`issues-panel.js` and standalone `issues-page.js`),
  - `page` (registered directly by `pull-page.js`, `issue-page.js`,
    `pull-commits-view.js`, `stack-page.js`, and folder `pulse-view.js` /
    `activity-view.js` / `contributors-view.js` / `repo-pulse-panel.js`).
- **Precedence rules for the single indicator state:**

| Indicator State | When Shown | Example Causes |
| --- | --- | --- |
| **Offline** | Plane A is `unreachable` **or** (view depends on Plane B and Plane B is `offline` / `manual_offline`, or `navigator.onLine === false` as a browser-local fallback on direct loopback sessions without overriding a healthy server-reported Plane B on `metab --remote`) | Laptop offline while browsing a cloud mirror; SSH tunnel or local `metab` stopped; explicit Work Offline mode (`manual_offline`) |
| **Yellow (Degraded)** | Not Offline, and any active subsystem is `degraded` | GitHub 5xx (`github_unavailable`), single/intermittent transport error while other sites are reachable, GitHub rate-limit hold or `below_floor`/`self_ceiling`, `gh` signed out / missing scope, mirror or origin fetch failed while cached copy is served, probe failing, SSE reconnecting, file watch refused, inventory truncated, or partial stack/Pulse/Issues failure |
| **Green (Online)** | Plane A `ok` and every active subsystem `online` | Mirror and GitHub fresh (or quiet background refresh running on fresh data); local folder live watcher healthy |

*(Note: on a **plain local folder** with no remote origin, `navigator.onLine === false`
keeps the indicator **Green** as long as Plane A and the local watcher are healthy,
because plain folders have no Plane B dependency.)*

#### 3. Visual Presentation, Accessibility, and Hover/Focus Details

- **Preserve `#nav-refresh`’s verb-only accessible name and `.icon-btn` contract (status
  moves to `#nav-network-btn` in the implementation):**
  `docs/design-system.md:1474, 1491` mandates that *“A label is the verb alone”* (*“a
  circular arrow named Refresh”*), pinned by `tests/dom/refresh-plan-session.js`,
  `tests/dom/key-reveal-session.js`, and `tests/test_pulls_nav.py`. Do **not** mutate
  `#nav-refresh`’s `aria-label` from `"Refresh"` to `"Refresh (online)"`,
  `"Refresh (degraded)"`, or `"Refresh (offline)"`. Keep `aria-label="Refresh"` intact
  on `#nav-refresh` (placing supplemental status in `aria-description` if ever
  co-located). In the implementation, connectivity status, rich status details, and
  explicit Work Offline / Go Online controls move to a dedicated companion
  `#nav-network-btn` `.icon-btn` beside `#nav-refresh` and the Settings gear, keeping
  `#nav-refresh` borderless with no resting fill (`styles.css:2257-2355`) and keeping
  its neutral grey spinner (`docs/design-system.md`, “Progress Spinners Stay Neutral”)
  while a user-triggered refresh runs.
  When rendering the status indicator pip (~6 px) on the companion control (or corner
  anchor), separate it from the icon stroke by a `1.5 px` cutout ring in
  `var(--sidebar-bg)` (`var(--hover-bg)` on hover).
- **Non-color redundancy (WCAG and `forced-colors: active`):** Never communicate state
  by color alone:
  - **Green (Online):** solid filled circle pip (`--status-success-dot`).
  - **Yellow (Degraded):** distinct warning shape (diamond or rounded triangle in
    `--status-warning`, with dark-theme OKLCH override verified to ≥3:1 against
    `--sidebar-bg`).
  - **Offline (Plane B offline or `manual_offline`, local cache active):** hollow ring
    pip (`--muted` stroke over `--sidebar-bg`)—calm, confirming local data is intact.
  - **Offline (Plane A server unreachable):** hollow slashed/crossed pip
    (`--status-error` stroke)—distinct from “browsing local mirror offline.”
  - Keep `#nav-refresh` at `aria-label="Refresh"`, give `#nav-network-btn` its own
    explicit accessible label and full plain-text `aria-description`, and disable any
    pip animation under `prefers-reduced-motion: reduce`.
- **Click behavior reconciled with `A1` (`manual_offline` never probes on Refresh):**
  - Never spin 240 ms and silently no-op (`refresh-plan.js` and `pulls-panel.js`).
  - When Plane B is in **`manual_offline`** (`--offline` / `METABROWSER_OFFLINE=1` /
    Work Offline), clicking `#nav-refresh` runs **local Plane A rereads only** (zero
    network traffic, zero upstream probes), strictly honoring `A1`’s zero-network
    guarantee. Leaving `manual_offline` or forcing an upstream check requires an explicit
    user action—toggling Work Offline off in `#nav-network-btn` (or invoking an explicit
    Force Refresh / Go Online action).
  - When Plane B is automatically **`offline`** (detected outage, not `manual_offline`),
    clicking `#nav-refresh` runs local Plane A rereads plus a single explicit upstream
    connectivity probe: if connectivity returned, it immediately clears holds and
    refreshes everything; if still offline, it updates the status details with the fresh
    check time.
- **Structured hover and focus details (compliant with `devtools/check_tooltips.py`,
  `docs/design-system-messages.md`, and keyboard accessibility):** When rendering rich
  details via `window.MetabrowserTooltip.show(html, button)` instead of single-newline
  `data-tip-text`, build the content on entry without resizing while visible (honoring
  “A Tooltip Holds Still”), bind **full keyboard parity alongside pointer hover**
  (`focusin` as well as `mouseenter` to show; `focusout`, `mouseleave`, and `Escape` to
  dismiss), and use only `.tip-name` and `.tip-detail` in plain reader vocabulary (no
  `SSE`, `cache`, `HTTP 5xx`, `sha`, or route paths):
  - **Cloud mirror, online (green):** `.tip-name`: `Online · Up to date`; `.tip-detail`:
    `Last fetched 2 min ago` (plus active PR/Pulls GitHub CLI receipt line when
    applicable).
  - **Cloud mirror, degraded (yellow):** `.tip-name`: `Degraded · Using saved copy`;
    `.tip-detail`:
    `GitHub rate limit reached; next attempt at 2:05 PM. Last fetched 8 min ago.`
  - **Cloud mirror, offline (detected outage):** `.tip-name`:
    `Offline · Browsing local mirror`; `.tip-detail`:
    `Last fetched 18 min ago. Saved files, history, and pull requests stay readable here. Select Refresh to check again.`
  - **Cloud mirror, Work Offline (`manual_offline`):** `.tip-name`:
    `Offline · Work Offline enabled`; `.tip-detail`:
    `Saved files, history, and pull requests stay readable here. Turn off Work Offline to reconnect.`
  - **Repository folder, origin unreachable (yellow/offline):** `.tip-name`:
    `Offline · Local files active`; `.tip-detail`:
    `Working tree is live. Could not reach origin; last fetched 14 min ago.`
  - **Server unreachable (disconnected):** `.tip-name`:
    `Disconnected · Metabrowser is not reachable`; `.tip-detail`:
    `Start Metabrowser again, and this page reconnects.`
- **Parity coverage:** Register `shell.health-status` as an `interaction` row in
  [the Parity Registry](../architecture/arch-parity-registry.md) backed by a browserless
  session in `tests/dom/` and a tryscript golden, and pin `GET /api/health` through
  `metab --api /api/health`.

### A7: Native macOS App and CLI Offline, Sleep/Wake, and Mirror Session Continuity

**Problem:** The macOS app has no OS network-change or sleep/wake awareness, loses open
cloud-mirror windows on restart, blocks already-cached mirrors behind a slow cold clone,
silently drops or misreports failed link opens, and shows a blank View on GitHub popover
offline. On the CLI, uncached PR URLs block Uvicorn startup and `--doctor` touches the
network.

**Design:**

1. **OS reachability and sleep/wake bridge in `apps/macos/`:**
   - Add a `NetworkMonitor` wrapping `NWPathMonitor` (`satisfied`, `unsatisfied`,
     `isExpensive`, `isConstrained` for Low Data Mode/hotspot) and
     `NSWorkspace.didWakeNotification`.
   - On `unsatisfied → satisfied` or wake: push `POST /api/source/connectivity` to all
     running servers, run `checkHealth()` on visible pages, and auto-retry `.failed`
     repository sessions whose `GitHubFailure.Kind == .network` (with a 2 s debounce,
     keeping `rechecksOnActivation == false` on ordinary focus switches).
   - On `unsatisfied`: push `offline` hint immediately to co-located local servers so
     they pause speculative polling without burning battery or timeouts (never applying
     a local host’s `NWPathMonitor` state to a remote SSH-tunneled server).
   - When `isConstrained` (macOS Low Data Mode), allow servers to dial down speculative
     prefetching while keeping interactive reads fast.
2. **Persist cached mirror windows in `session.json`:** Extend `SavedPage` in
   `SavedSession.swift` to record `.repository(URL)` alongside local paths, validated by
   `PresentPlan.repositoryURL` and restored only when already present in
   `RepositoryCache` (never triggering an unasked cold clone at launch).
   Reopening the app on a plane then brings back open cached cloud mirrors and their
   exact `/pull/<n>` or `/view/...` pages.
3. **Eliminate cached-mirror starvation and slow cache lookups:**
   - Decouple cached repository opens from cold clones waiting on `repositoryLaunchGate`
     (short-term: separate cached-open lane or narrow the gate to port binding only;
     long-term: host mode `--port 0`).
   - Add O(1) lookup (`GET /api/cache/sources?url=...` or querying an already-running
     server over loopback) so `RepositoryCache.lookUp` stops spawning up to 10
     sequential `metab` processes (~0.8 s/page).
4. **Honest offline CLI and app UX:**
   - In CLI serve mode (`cli/git_pin_cli.py`), when a mirror is cached and a PR URL is
     uncached (or offline), bind Uvicorn immediately and let `/pull/<n>` fetch
     asynchronously, matching the macOS app.
   - In `check_first_clone`, fail fast on confirmed transport unreachability instead of
     burning a second 30 s `ls-remote` timeout.
   - Give `WebPane.swift` a native offline error overlay + Reload button + `didFail`
     handler; fix `SourceLink.swift` + `api_source_link` to distinguish fetch failure
     (`502 selection_fetch_failed`) from genuine `404` and surface `.unknown` failures;
     honor `--offline` and local-config fallback in `metab --doctor` and classify
     offline `network_error` with a saved account as neutral info rather than a setup
     warning in `DoctorReport.swift`.

### A8: Systematic, Lightweight Online/Offline and Fault-Injection Test Harness

**Problem:** Testing offline, low-bandwidth, flaky-API, blackholed-TCP, rate-limit,
half-open-SSE, and sleep/wake scenarios by hand or via real network manipulation is
slow, nondeterministic, and unusable by coding agents.
At the same time, an external proxy daemon, container harness, or root firewall rules
would be over-engineered, brittle, and slow in CI.

**Design (Tight, Clean, Three-Layer In-Process Harness — Zero External Daemons):**

Every external network interaction in Metabrowser today flows through **exactly three
narrow chokepoints**:

1. `src/metabrowser/git/process.py` (`spawn_git_process` under `ACQUISITION_POLICY` for
   `ls-remote`, `fetch`, `remote prune`),
2. `src/metabrowser/builtin_plugins/github/gh.py` (`_run_gh` / `gh_api` / `gh_graphql` /
   `gh_active_account`), and
3. `src/metabrowser/network_cause.py` (`probe()`, which already provides `PROBE_ENV`,
   `CONTROL_ENV`, and `remember_probe()`).

*(Note: Using client-side initial-monogram fallback for offline avatars keeps the server
strictly within these three chokepoints.
If the optional `/api/plugin/github/avatar` disk proxy discussed in `A4` is ever
implemented, its outbound HTTP fetcher must be declared as an explicit 4th chokepoint
wired into both `ConnectivityCoordinator` and `FaultInjector` so no outbound socket can
bypass the harness.)*

A small, clean, strictly test-scoped harness builds directly on those three seams:

- **Layer 1 — Python Transport Fault Controller (~150 lines, in-process, milliseconds
  per scenario):**
  - A thin, typed `FaultInjector` fixture (injected into the three chokepoints during
    tests—zero production overhead, no undocumented HTTP backdoor on production servers)
    that scripts deterministic responses and mid-session state transitions against a
    real ASGI/loopback `metab` server and real local bare Git mirror fixtures:
    - `online`: delegates to real local `file://` bare mirror and fake in-process `gh`
      stand-in (reusing the stand-in pattern from
      `tests/test_github_browsing_benchmark.py`).
    - `offline`: immediate `ENETUNREACH` / `dns_failed` on Git acquisition, `gh`, and
      `network_cause.probe()` (`control.reachable = False`).
    - `github_down(status=502|503)`: GitHub fails with 5xx / timeout while
      `control.reachable = True` (proving **Yellow** vs.
      **Offline** separation).
    - `blackhole(timeout_s=0.15)`: simulates pre-TLS TCP stall with accelerated test
      timeouts so a 30–300 s hang test finishes in <0.3 s instead of minutes.
    - `flaky(fail_count=1, cause="connection_reset"|"502")`: fails first `n` calls then
      succeeds (proving transient retry and non-destructive recovery).
    - `rate_limited(resource="core"|"graphql", reset_in_s=...)`: emits real
      `x-ratelimit-*` headers and HTTP 403/429.
    - `slow_bandwidth(delay_ms=...)`: bounded latency injection for low-bandwidth
      concurrency/priority testing.
    - `sleep_wake(jump_s=3600)`: advances the fake sleep-aware monotonic
      (`CLOCK_MONOTONIC` / `CLOCK_BOOTTIME`) or wall clock forward relative to the
      uptime clock (`time.monotonic()` / `CLOCK_UPTIME_RAW`), proving directional macOS
      sleep/wake hold clearing in milliseconds—paired with a negative wall-clock step
      case proving backward NTP adjustments do not clear active holds.
  - Asserts hard invariants on every scenario: subprocess spawn counts (0 wasted `gh` or
    `git` spawns while circuit breaker is open), `StoreTurn` / `NetworkSlots` wait
    bounds, `GET /api/health` state transitions (`online → offline → online`,
    `online → degraded → online`), and cache durability across partial failures.
- **Layer 2 — Browserless JS Two-Plane Scenario Runner
  (`tests/dom/connectivity-scenario.js`, <1 s):**
  - Extends Metabrowser’s existing Node session pattern (`source-freshness-session.js`,
    `refresh-plan-session.js`, `github-pull-page-session.js`,
    `github-pulls-panel-session.js`) with a shared fake-clock script runner that drives
    the real production JS modules through scripted Plane A and Plane B transitions
    (`online → planeB_offline → planeB_degraded → planeA_drop → reconnect → wake`).
  - Asserts invariants directly on production code: zero upstream POSTs while Plane B is
    offline; local warmers (`createComparisonWarmer`, `warmReveal`, cached reads) keep
    running while Plane A is up; zero 1 s tight loops on error; no `#tree-content`
    destruction; all failure latches (`pull-page.js`, projections) clear on reconnect;
    `createHealthMonitor` produces exact green/yellow/offline states and hover copy.
- **Layer 3 — Targeted Headless Chrome E2E Matrix (5–10 s total, 1 focused module):**
  - Drives a real cached cloud mirror and checkout in headless Chrome using Playwright /
    CDP `Network.emulateNetworkConditions` (Plane A / `navigator.onLine` / latency)
    paired with the Layer 1 `FaultInjector` on the loopback server (Plane B).
  - Verifies real browser paint, SSE half-open recovery, Refresh button pip geometry and
    OKLCH contrast in light/dark themes, hover tooltip stability, and full offline
    browsing across Files, Commits, Pulls, PR tabs, Stack, Pulse/Activity, and Search.

## Focused Structural, Point-Fix, and Bug Findings

All 35 findings below (`R1`–`R35`: 2 Blocker, 25 High, 7 Medium, 1 Low) were verified
directly in source at `a7c9323e7` (with inline `8737b79` reconciliation notes where
intervening commits changed line numbers or symbols) and can be tracked as individual
beads.

### Blocker

#### R1 — `failTree` wipes all four navigation tab containers on any `/api/tree` failure

- **Location:** `src/metabrowser/static/app.js:1102-1109` (`loadTree` → `failTree`);
  `src/metabrowser/server.py:2953-2958` (`#tree-content`, at `server.py:2853-2858` in
  `a7c9323e7`)
- **Mechanism:** `failTree` assigns
  `document.getElementById("tree-content").innerHTML = ...`. In `server.py:2953-2958`,
  `#tree-content` is the shared parent of all four tab containers—`#tab-files`,
  `{git_container}` (`#tab-git`), `{pulls_container}` (`#tab-pulls`), and
  `{issues_container}` (`#tab-issues`, landed after `a7c9323e7`; three containers at
  `server.py:2853-2858` in `a7c9323e7`). A single transient `/api/tree` failure during
  Refresh or a tunnel drop permanently deletes all four tab containers until full
  browser reload.
- **Fix:** Write failure UI only into `#tab-files` (matching `failGroupedTree` at
  `app.js:1546-1554`). When `reconcileMountedRoot === true`, keep existing rendered rows
  in place and report the failure through operational status and the Refresh health
  model.

#### R2 — `stack-page.js` ignores offline state, loops non-`202` member failures infinitely, hammers `GET stack` at 1 s on failure, and renders a blank body offline

- **Location:** `src/metabrowser/builtin_plugins/github/stack-page.js:453-491`
  (`askAnswered`, `asksAfterRead`), `592-600` (`pollDelay`), `1100-1122` (`bodyPlan`),
  `1184-1396` (`createStackController`)
- **Mechanism:** `createStackController` never checks `online()`, firing
  `POST pull-refresh` and top-member probes offline.
  `askAnswered` puts any non-`202` (500, 503, 429, network throw) into
  `phase: "waiting"` forever, while `asksAfterRead` only transitions `phase: "accepted"`
  to `"failed"`—so persistently failing refreshes loop `ASK_BACKOFF_MS` indefinitely and
  never show Retry. `pollDelay` returns `FAST_POLL_MS` (1 s) while `envelope === null` or
  any member has `fetching === true`, ignoring `error !== null`. And when `!online()`
  with `envelope.state === "pending"` and `body.drawn === null`, `active` is `false` so
  `bodyPlan` returns empty `notices` and `pending: false`—rendering a completely blank
  pane.
- **Fix:** Inject `isOnline` into `createStackController`; gate `askWhatIsDue()` on
  `online()`; cap non-`429` `waiting` retries before transitioning to `phase: "failed"`
  with Retry; back off `pollDelay()` exponentially when `error !== null`; render an
  explicit offline notice in `bodyPlan` when `body.drawn === null && !online()`.

### High

#### R3 — `gh_account()` still double-spawns `gh` offline and swallows `network_error` before populating `_VERIFIED_ACCOUNTS`

- **Location:** `src/metabrowser/builtin_plugins/github/gh.py:1346-1384`
  (`_fetch_account`), `gh_lists.py:258` (`active_account`)
- **Mechanism:** Commit `307b54f75` added online single-flight coalescing
  (`_ACCOUNT_IN_FLIGHT`) and opt-in `ACCOUNT_VERIFY_TTL_S` (15 s, used only in the four
  Pulse modules; `gh_lists.active_account()` still passes TTL `0.0`). When `gh api user`
  fails with `network_error`, `_fetch_account()` still spawns `gh_active_account()`
  (`gh auth status`, which also hits the network and runs `network_cause.probe()` again)
  and executes `if exc.state == "network_error": return account.login` *before* writing
  `_VERIFIED_ACCOUNTS`—so callers launch 1 to 4 more doomed `gh` calls into the dead
  network (up to ~75–78 s wedging `StoreTurn`/`NetworkSlots`), and offline calls inside
  `reuse_verified_account()` get zero TTL caching.
- **Fix:** Re-raise `exc` on `network_error` in `_fetch_account()`. Keep
  `gh_active_account()` fallback only for `not_logged_in` diagnostics.
  Enable short-TTL coalesced verification across `gh_lists.active_account()` and skip
  redundant account checks before GraphQL queries that already verify
  `viewer { login }`.

#### R4 — `_fetch_atomically` runs an unbounded `git remote prune` on every fetch error

- **Location:** `src/metabrowser/cache/update.py:303-339` (`_fetch_atomically`)
- **Mechanism:** Catching every `GitCommandError`—including `network_unreachable`,
  `connection_interrupted`, `tls_failed`, `server_error`, `rate_limited`,
  `not_found_or_private`, and curl low-speed aborts (`curl 28`)—triggers a second full
  network command (`mirror_prune_args`) with no `REMOTE_PROBE_TIMEOUT_S` (inheriting
  `GIT_ACQUISITION_TIMEOUT_S` and ~300 s curl connect timeout), doubling outage hangs
  while holding `store_fetch_lock`, `StoreTurn`, and `NetworkSlots`.
- **Fix:** Inspect `classify_remote_failure(exc.stderr_summary)` first; immediately
  raise `_FetchFailedError(exc, pruned=False)` for any classified transport, auth,
  rate-limit, or HTTP failure, and bound `mirror_prune_args` with a connect/probe
  timeout.

#### R5 — Overlay `sweep_dangling_refs` and `own_boundary` mutate the store before verifying origin reachability

- **Location:** `src/metabrowser/cache/update.py:686-696` (`update_store`);
  `src/metabrowser/cache/pull_refs.py:287-293` (`fetch_into_store`)
- **Mechanism:** `update_store` runs `sweep_dangling_refs` (deleting dangling refs,
  including `refs/pull/<n>/head`, which `MIRROR_REFSPECS` never re-fetches) *before*
  `ls-remote` checks reachability.
  Similarly, `pull_refs.fetch_into_store` calls `own_boundary`, permanently replacing
  the overlay’s dynamic `shallow` symlink to the checkout with a static copy before
  verifying the origin can be reached.
- **Fix:** Run `ls-remote --symref` before `_overlay_preparation` in `update_store`, and
  gate `own_boundary` on reachability (or restore the symlink on failed fetch).

#### R6 — `POST /api/source/link` and `SourceLink.swift` misreport offline fetch failures as `404` Not Found

- **Location:** `src/metabrowser/source_routes.py:1267-1348` (`api_source_link`);
  `apps/macos/Sources/ShellCore/Folders/SourceLink.swift:79-151` (`SourceLink.open`,
  `LinkAlert.linkNotFound`)
- **Mechanism:** When a link names an unfetched ref or commit while offline,
  `api_source_link` returns `202 selection_pending` and triggers a refresh.
  When that refresh fails offline, `SourceLink.open` checks only `refreshing == false`,
  re-POSTs with `fetch: false`, receives `404`, and alerts the user: “Even after
  fetching, github.com/o/r has no branch, tag, commit, or file that this link names.”
- **Fix:** Track whether a fetch actually completed since the miss (mirroring
  `MirrorSession._missing` returning `502 selection_fetch_failed` at
  `mirror_refresh.py:2424-2437`) and add a `.fetchFailed(outcome:)` case in
  `SourceLink.swift` that reports an honest offline or network error with Retry.

#### R7 — `time.monotonic()` failure holds and exponential backoff freeze across macOS sleep

- **Location:** `src/metabrowser/mirror_refresh.py:824-827, 1561-1684`;
  `src/metabrowser/checkout_store.py:604-615` (`_failed`, `retry_at`)
- **Mechanism:** On macOS, `time.monotonic()` and `loop.time()` (`mach_absolute_time`)
  pause while the machine sleeps.
  A failure hold or 1-hour `CheckoutStore` backoff entered before closing the laptop
  remains active hours later after waking on working Wi-Fi.
- **Fix:** Track retry and backoff deadlines with a sleep-aware monotonic clock
  (`time.clock_gettime(time.CLOCK_MONOTONIC)` on macOS/Darwin, which uses
  `mach_continuous_time()`, and `time.CLOCK_BOOTTIME` on Linux; falling back to clamped
  wall-clock time only where unsupported) and detect wake **strictly directionally** via
  `(delta_continuous - delta_uptime) > WAKE_DRIFT_S` (or strictly positive
  `(delta_wall - delta_monotonic) > WAKE_DRIFT_S` on fallback, never `abs(...)`) so
  laptop wake clears transient holds immediately without letting backward NTP steps
  clear holds during an active outage.

#### R8 — `StoreSession._follow` never sets `_fetch_failed`, causing cross-process offline retry storms

- **Location:** `src/metabrowser/mirror_refresh.py:1813-1839` (`StoreSession._follow`)
- **Mechanism:** When Process B encounters `refreshing_elsewhere`, it clears
  `_fetch_failed` and follows Process A’s refresh.
  When Process A’s refresh fails offline, `_follow` observes the failed outcome in
  `state.yml` but never sets `self._fetch_ended` or `self._fetch_failed`. Five seconds
  later, Process B’s next `page_ask` launches another doomed fetch.
- **Fix:** When `followed_outcome(...)` is not in `_UNHELD_OUTCOMES`, set
  `self._fetch_ended = self._fetch_failed = _monotonic()` (or update
  `ConnectivityCoordinator`).

#### R9 — Silent probe failures hide offline state for 60–90 seconds across both Git and GitHub

- **Location:** `src/metabrowser/mirror_refresh.py:1574-1590` (`StoreSession._probe`);
  `src/metabrowser/cache/served_mirror.py:249-269` (`origin_tip`);
  `src/metabrowser/builtin_plugins/github/served_pull.py:878-895`;
  `src/metabrowser/builtin_plugins/github/pull_list_probe.py:322-331`
- **Mechanism:** Failed branch, PR, and list probes discard `NetworkCause` and store
  failure timestamps only in private in-memory fields while status routes keep reporting
  `"succeeded"` and `"current"` until the freshness window lapses.
- **Fix:** Preserve classified `NetworkCause`, report probe failures to
  `ConnectivityCoordinator`, and surface probe state in `GET /api/health`.

#### R10 — `CheckoutStore` holds `StoreTurn` across 33-minute reservations; `pull_refs` holds `StoreTurn` and `NetworkSlots` across 60 s lock waits

- **Location:** `src/metabrowser/checkout_store.py:552-575` (`_acquire_job`,
  `_acquire`); `src/metabrowser/cache/pull_refs.py:217-236` (`_take_fetch_lock`)
- **Mechanism:** `CheckoutStore._acquire_job` acquires non-preemptible `StoreTurn`
  *before* `await wait_for_source_reservation` (`RESERVATION_WAIT_S`), blocking every PR
  comparison job on that store for up to 33 minutes.
  `pull_refs._take_fetch_lock` sleeps up to `FETCH_LOCK_WAIT_S` while holding both
  `StoreTurn` and a `NetworkSlot`.
- **Fix:** Wait on `wait_for_source_reservation` before taking `StoreTurn` (re-checking
  `_cached` once the turn is acquired), and release `NetworkSlots` while waiting on a
  busy cross-process `store_fetch_lock`.

#### R11 — `pull_files_refresh._from_github()` spawns `active_account()` on every progressive page

- **Location:**
  `src/metabrowser/builtin_plugins/github/pull_files_refresh.py:345-380, 489-490`
- **Mechanism:** Fetching a 20-page file list invokes `active_account()` (without
  `reuse_verified_account()`, under a `NetworkSlot`) 21 times—once per intermediate page
  plus start and end—adding 5–10 s of subprocess overhead and slot contention.
- **Fix:** Verify the account at start and end (or via short-TTL coalesced
  `reuse_verified_account()`), matching `pulls.py`, `pull_labels.py`, and
  `pull_stacks.py`.

#### R12 — `pull_prefetch` falls back to doomed GitHub REST calls offline, refuses local lists from cached commits, and misses `"failed:github_unavailable"` in `_STOPS`

- **Location:** `src/metabrowser/builtin_plugins/github/pull_prefetch.py:497-507`
  (`_STOPS`), `627-636` (`_after`), `806-826` (`_fresh_since`), `875-905`
  (`_fetch_and_prepare`), `990-1042` (`_files`)
- **Mechanism:** (a) Once `store_last_fetch_at` is older than `FRESHNESS_WINDOW_S`,
  `_fresh_since` returns `None`, `_fetch_and_prepare` fails on `fetch_pull_heads`
  offline, and `_work_lane` falls straight through to GitHub REST (`_files` with
  `local=None`) even though the PR’s head and base commits may already sit in the local
  store; (b) `_STOPS` omits `"failed:github_unavailable"` (added in `320082602`), so a
  GitHub 5xx outage fails to halt the prefetch queue; (c) `_after` drops local `_free`
  items on transport stops, and `Lane` holds no cross-ask network backoff.
- **Fix:** Gate prefetch on `ConnectivityCoordinator`; add `"failed:github_unavailable"`
  to `_STOPS`; keep local `_free` items running from already-present store commits when
  upstream fails rather than falling through to GitHub REST.

#### R13 — `pulls-panel.js` conflates local vs. upstream warmers offline and leaves `row-lines.js` placeholders pulsing indefinitely

- **Location:**
  `src/metabrowser/builtin_plugins/github/pulls-panel.js:2081-2090, 3414-3416, 4619-4630, 6963-7026`;
  `src/metabrowser/builtin_plugins/github/row-lines.js:383-398`
- **Mechanism:** `onOffline()` stops `warmComparisons` (a 100% local mirror read), yet
  leaves `scheduleNext()` active (`live()` does not check `online()`), and leaves
  `rowLines`, `stackLines`, and `rowReadiness` firing viewport reads without an offline
  check; stopping the prefetch watch (or a failed `GET pulls-prefetch`) exits without
  calling `deps.listedFiles?.([], true)`, leaving uncached `row-lines.js` rows pulsing
  (`.tally-pending`) up to `ROW_LINE_RETRY_MS` (60 s) or indefinitely until scroll.
- **Fix:** Gate local warmers strictly on Plane A (`localLive()`) and upstream actions
  strictly on Plane B; call `deps.listedFiles?.([], true)` in `stopPrefetchWatch()` and
  on `readPrefetch()` failure; add a bounded expiry timer and offline check to
  `row-lines.js`.

#### R14 — `pull-page.js` leaks upstream requests offline, hides offline status when `current`, spins at 1 s on error, and holds six latches across reconnect

- **Location:** `src/metabrowser/builtin_plugins/github/pull-page.js:2072-2204`
  (`describePull`), `3040-3044`, `3158-3180` (`pollsFast`), `4210-4219`
  (`onConnectivityChange`), `9283-9330` (`askDocs`), `10407-10478`
- **Mechanism:** (a) `fetchForReader`, `comparisonDue`, `idleCandidate`,
  `followTimeline`, and an already-scheduled `forStale` timer fire upstream `POST`s
  offline; (b) `describePull` checks `refreshing`/`revalidating` before `offline`, hides
  `offlineFetchNote` when `state === "current"`, and leaves `canRetryComparison`,
  `canFetchComparison`, and `failedRead` `canRefresh` true while offline; (c)
  `pollsFast()` hammers `GET pull` every 1 s on failed initial reads or error; (d)
  `onConnectivityChange()` on `online` does not reset `staleAskedAt`, `labelsAsked`,
  `selectedFetchRequested`, `readerAsked`, `comparisonAttempted`,
  `idleAttemptedRevision`, `docsFor`, or `commitTimeline.settled`.
- **Fix:** Gate all upstream triggers on Plane B connectivity and cancel pending asks on
  offline; prioritize `offline` in `describePull` regardless of `state`; back off
  `poll()` exponentially on error; clear all transient latches on `online`.

#### R15 — `pull-files-tree.js` and `pull-stacks.js` lack offline gating and spin at 1 s on initial failure

- **Location:**
  `src/metabrowser/builtin_plugins/github/pull-files-tree.js:978-993, 1155-1174`;
  `src/metabrowser/builtin_plugins/github/pull-stacks.js:730-805`
- **Mechanism:** Neither controller checks `online()`, firing `POST pull-files-refresh`
  and `POST stacks-refresh` offline; both poll `GET` at 1 s indefinitely when initial
  reads fail or while `envelope.refreshing` was true when the server dropped.
- **Fix:** Inject `isOnline` to skip upstream `POST`s offline, apply exponential backoff
  on read errors, and resume cleanly on `online`.

#### R16 — `rereadFiles()` destroys `fileCache` and `subtreeCache` before fetching; `selectFile()` hides cached copies on failed revalidation

- **Location:** `src/metabrowser/static/app.js:6547-6572, 6776, 7568-7580`;
  `src/metabrowser/static/navigation.js:1237-1255`
- **Mechanism:** Clicking Refresh clears `fileCache` and `subtreeCache` up front; if the
  request fails, all cached state vanishes (and mounted Pulse/Activity/Contributors
  folder views are destroyed before `handle.refresh()` runs).
  Separately, a `ServerUnreachableError` while revalidating a cached file overwrites the
  preview pane with an error instead of keeping the cached copy.
- **Fix:** Mark `fileCache` entries in `fileNeedsRevalidate` instead of calling
  `.clear()` (skipping invalidation on unchanged pinned commits); serve `cached` with a
  degraded notice when revalidation hits `ServerUnreachableError`.

#### R17 — `_loadPlugin` permanently caches rejected imports, poisoning plugins after a single transient error

- **Location:** `src/metabrowser/static/plugin-sdk.js:173, 255-409`
  (`_loadPluginElement`, `_startPluginAssets`, `_loadPlugin`)
- **Mechanism:** `_pluginLoads` never deletes a rejected promise, and
  `_loadPluginElement` resolves `undefined` on error/timeout while `_pluginStyleLoads`
  retains the broken load forever—permanently disabling Markdown, Diff, Table, SQLite,
  or Pulls in that tab after one brief server hiccup.
- **Fix:** Delete failed entries from `_pluginLoads` and `_pluginStyleLoads` on
  rejection/error/timeout and reject `_loadPluginElement` on failure (matching
  `asset-loader.js:239-243`).

#### R18 — Un-timeouted fetches wedge Markdown rendering, Guided Review, Rendered Diffs, Pin Switching, File Watches, and Qualified Status Follow-Up

- **Location:**
  `src/metabrowser/builtin_plugins/github/pull-page.js:400, 4000-4012, 10790-10808`
  (`warmGuide`, `requestMarkdown`), `guide-reads.js:184-213`,
  `builtin_plugins/diff/index.js:144-152`,
  `src/metabrowser/static/source-freshness.js:979-981, 1572-1581`,
  `source-ref-selector.js:2686-2693`, `plugin-sdk-views.js:1205-1210`,
  `file-watches.js:136-143, 445`
- **Mechanism:** None of these fetches have a deadline.
  Two hung `pull-markdown` calls permanently exhaust `MARKDOWN_CONCURRENCY`, hung shared
  promises stay in `guideReads`/`documentRendered` flight maps forever, hung
  `POST /api/source/pin` permanently locks `switching`/`following`, the new
  qualified-source follow-up `fetch(STATUS_ROUTE)` at `source-freshness.js:1572-1581`
  drops `options.signal`, and a single failed `POST /api/events/watch` leaves
  `.git/HEAD` and live-table watches dead with no retry scheduled.
- **Fix:** Wrap every fetch in `withRequestDeadline` with abort signal propagation,
  clean up flight maps on expiry, and add bounded exponential retry for
  `file-watches.js` while connected and visible.

#### R19 — `source-freshness.js` has two control bugs: `refreshNow` silently no-ops before first status, and `acceptOffer` omits `checkout`

- **Location:**
  `src/metabrowser/static/source-freshness.js:940-949, 1026-1029, 1154-1165`
  (`requestRefresh`, `ask`, `refreshNow`, `acceptOffer`)
- **Mechanism:** If a reader presses Refresh (`1`) before the first `poll()` resolves
  (or after it failed), `status === null` causes `ask()` to return `null` silently.
  In `acceptOffer()`, omitting `checkout` causes `describe()` to evaluate
  `folder === false` on a checkout folder and return `hidden`, silently dropping the
  click.
- **Fix:** In `refreshNow`, trigger/await `poll()` when `status === null` (matching
  `fetchMissing`); pass
  `{ shown, nowMs: deps.now(), error: error ?? followError, checkout }` in
  `acceptOffer()`.

#### R20 — `/api/index/progress` ETag/304 optimization is doubly dead code

- **Location:** `src/metabrowser/events_route.py:1187-1214`;
  `src/metabrowser/static/app.js:4597-4648`
- **Mechanism:** `events_route.py:1207` guards
  `if not progress.active and matches_if_none_match(...)`—blocking `304` during the
  exact active-scan phase the bucketed ETag was written for—and `app.js:4605` passes
  `{ cache: "no-store" }` with no `If-None-Match` header, preventing `304` even after
  the scan finishes.
- **Fix:** Remove `not progress.active` (returning `etag_headers(etag)` on `304` too)
  and send `If-None-Match` (or drop `cache: "no-store"`) in `app.js`.

#### R21 — Automatic `POST /api/source/refresh {"for": "commit"}` ignores `_fetch_held`, and cold GitHub opens burn 40–61 s across double timeouts

- **Location:** `src/metabrowser/mirror_refresh.py:2129-2156` (`request_commit_fetch`);
  `src/metabrowser/cache/acquire.py:1224-1235`;
  `src/metabrowser/builtin_plugins/github/provider.py:214-255` (`check_first_clone`)
- **Mechanism:** `request_commit_fetch(retry=False)` checks `_mirror_stale(now)` without
  `_fetch_held(_monotonic())`, firing fresh doomed fetches on every uncached commit link
  while offline. On a cold open offline, `check_first_clone` waits out `github_status`
  (10 s) and/or `gh api` (15 s), steps aside on `network_error`, and then
  `acquire_into_staging` waits another 30 s on `git ls-remote`.
- **Fix:** Honor `_fetch_held` and `ConnectivityCoordinator` when `retry=False` in
  `request_commit_fetch`; fail fast in `check_first_clone` when `network_cause` confirms
  transport unreachability.

#### R22 — CLI serve mode blocks on network for uncached PR URLs; macOS `repositoryLaunchGate` blocks cached offline mirrors behind stalled cold clones

- **Location:** `src/metabrowser/cli/git_pin_cli.py:211-227`;
  `apps/macos/Sources/Metabrowser/AppDelegate.swift:41, 780-784`;
  `apps/macos/Sources/ShellCore/Supervision/LaunchGate.swift`
- **Mechanism:** `metab <cached-repo>/pull/123` awaits `open_pull_for_cli` before
  binding Uvicorn (stalling 30+ s offline).
  In the macOS app, a single `repositoryLaunchGate` holds the lane across an entire cold
  clone (up to `repositoryStartupLimit`, 34 min), preventing already-cached mirrors from
  launching.
- **Fix:** In CLI serve mode, bind immediately on the cached mirror and let `/pull/<n>`
  load asynchronously; separate cached mirror launches from cold clones in the macOS app
  (or land host mode `--port 0`).

#### R23 — `POST /api/plugin/github/pull-timeline` blocks HTTP workers, ignores persisted rate holds, lacks backoff, and drops partial pages

- **Location:**
  `src/metabrowser/builtin_plugins/github/pull_timeline.py:230-239, 345-355`;
  `src/metabrowser/builtin_plugins/github/sidekick.py:686-726`
- **Mechanism:** Combines read and live GraphQL inside one `POST` handler holding a
  separate `asyncio.Lock` outside `NetworkSlots`, checks only in-memory `gh_budget`
  (ignoring persisted rate-limit holds after restarts), records no failure backoff or
  `retry_after_s`, and discards page 1 if page 2 fails transiently.
- **Fix:** Split into cache-only `GET pull-timeline` + coordinator job
  `POST pull-timeline-refresh` honoring `ConnectivityCoordinator` and persisted holds,
  and persist verified partial prefixes.

#### R24 — Server SSE `/api/events` lacks a JS-visible heartbeat watchdog, `online`/wake recovery, and UI status

- **Location:** `src/metabrowser/static/app.js:8650-8840`;
  `src/metabrowser/events_route.py:854-876`
- **Mechanism:** SSE `: heartbeat` comments are invisible to browser `EventSource`, so a
  half-open TCP socket (laptop sleep/wake or dropped `metab --remote` SSH tunnel) sits
  silently dead until OS TCP keepalive expires; meanwhile, 2 s–60 s backoff timers do
  not wake on `online` or `visibilitychange`, and disconnect state is invisible in UI.
- **Fix:** Emit a named `heartbeat` SSE event, add a client silence watchdog
  (`2 × SSE_HEARTBEAT_INTERVAL_S + 5 s`), wake reconnect immediately on `online` and
  visibility return, and report SSE connection state to the Refresh health model.

#### R32 — Shared Pulse/Activity/Releases/Contributors projection store lacks offline/visibility gating, request deadlines, and reconnect recovery

- **Location:** `src/metabrowser/static/plugin-sdk-views.js` (`armRevalidation()` at
  `:5751`, `createStandingAsk()` at `:6744` with call sites at
  `:7423, 8293, 9256, 9773`); `builtin_plugins/folder/pulse-view.js`,
  `activity-view.js`, `contributors-view.js`, `repo-pulse-panel.js`
- **Mechanism:** PR `#1239` (`b9ddfc5f0`) replaced the earlier `autoRefreshAttempted`
  boolean with `createStandingAsk()` (`plugin-sdk-views.js:6744`), and PR `#1235`
  (`8b2d7522f`) added `armRevalidation()` (`plugin-sdk-views.js:5751`, which defers
  revalidation timers until the page is visible).
  Even after those improvements, none of the 9 shared projections check
  `navigator.onLine` / Plane B connectivity, pause active 200–250 ms polling when
  hidden, wrap `fetch` in `withRequestDeadline`, or call `standingAsk.forget()` on
  `online` reconnect (a failed ask remains answered for its hold until manual Refresh or
  unmount). None of these views register Refresh tooltips or health signals.
- **Fix:** Add centralized Plane B connectivity gating, visibility pause for active
  pollers, request deadlines, `standingAsk.forget()` on reconnect, and `provideHealth`
  registration inside the projection store so all 9 projections inherit graceful
  offline/online behavior once.

#### R33 — Standalone `/pulls` page (`pulls-page.js`) has zero connectivity/visibility listeners and registers Refresh in the wrong visibility bucket

- **Location:**
  `src/metabrowser/builtin_plugins/github/pulls-page.js:470-526, 971, 1003`
  (`createStandalonePullsSession`)
- **Mechanism:** On a direct cold load of `/pulls`, `createStandalonePullsSession`
  attaches no `online`, `offline`, `visibilitychange`, `pagehide`, or `pageshow`
  listeners, so `onOffline`/`onOnline`/`pause`/`resume` never fire.
  It also registers `objects.registerRefreshPart("pulls", ...)` instead of `"page"`, so
  when Files or Commits is the front sidebar tab, `refresh-plan.js` treats `/pulls` as a
  *hidden* part (stopping the spinner early and refreshing `/pulls` after hidden tabs)
  and omits `provideTooltip`.
- **Fix:** Attach the standard connectivity/visibility lifecycle listeners to standalone
  `/pulls`, register its Refresh part under `"page"` (or mark `"pulls"` visible when
  `owner === "pull-request"` on `/pulls`), and register its health/tooltip provider.

#### R34 — New `repo_metadata`, `activity`, `releases`, `contributors`, and `/api/updates` backend surfaces impose 180–300 s failure holds, unbridged rate holds, and offline `/api/updates` memoization bypass

- **Location:** `src/metabrowser/builtin_plugins/github/repo_metadata.py`;
  `repository_snapshot.py:205-235` (`RefreshHold`, `snapshot_verdict`);
  `activity.py:4189-4195, 4261` (`GithubActivityUpdateSource`, `IssuesUpdateSource`);
  `releases.py`; `contributors.py:268-296` (`ContributorsRefreshRequest`);
  `src/metabrowser/updates/routes.py:412, 521-536, 585`
- **Mechanism:**
  - `repo_metadata` (300 s), `activity` (180 s or `X-Poll-Interval`), and `releases`
    (300 s) hold `network_error` failures for 3–5 min with no `reconnect` parameter;
    offline `activity` spawns 4 `gh` processes per attempt (`gh_account` double-spawn +
    parallel `/activity` and `/events`). *(Reconciliation at `8737b79`: PR `#1237`
    replaced shape-based targeted contributor detection with explicit `selected: bool`
    validation at `contributors.py:268-296`, though `selected=True` still bypasses
    `gh_budget` floor/ceiling.)*
  - Rate-limit holds written by Pulse surfaces do not propagate across sibling Pulse
    surfaces after restart (only `list-all.refresh` bridges one way), and `retry=True`
    bypasses unknown-reset `rate_limited` stamps.
  - *(Reconciliation at `8737b79`: PR `#1233` added unified
    `RefreshHold`/`snapshot_verdict()` at `repository_snapshot.py:205-235` and
    `state="held"` in `GithubActivityUpdateSource` at `activity.py:4192-4195`.)*
    However, when `repo_activity` has no cached payload and failed offline,
    `GithubActivityUpdateSource` still returns `state="failed"`
    (`activity.py:4189-4191`), which triggers `updates/routes.py:585` to disable route
    memoization on *every* `/api/updates` request—re-running streaming `git log -z` and
    `git for-each-ref` on every poll offline.
    `PullRequestsUpdateSource` ignores catalog failure stamps and reports `"ready"` when
    stale, `?sync=1` is parsed but unread by any source, and the newly landed
    `IssuesUpdateSource` (`activity.py:4261`) should adopt the same failure-memoization
    and stale-stamp discipline.
- **Fix:** Route all four Pulse refreshers (plus Issues/PR Commits refreshers) through
  `ConnectivityCoordinator` (A1) and a shared persisted rate-limit hold (including
  unknown-reset holds); allow `/api/updates` to memoize stable `network_error` failure
  states keyed on the stamp timestamp; reflect catalog failure/stale stamps in
  `PullRequestsUpdateSource` and `IssuesUpdateSource`; either wire or remove `?sync=1`.

### Medium

#### R25 — `StoreSession` and GitHub snapshots lack unified failure backoff and reconnect clearing

- **Location:** `src/metabrowser/mirror_refresh.py:1561-1684`;
  `src/metabrowser/builtin_plugins/github/pull_stacks.py:58, 168-174`;
  `pull_labels.py:81, 315-343`; `pull_status_scan.py:466-601, 917-918`
- **Mechanism:** `StoreSession` retries offline every 60 s (visible) / 300 s (idle)
  forever without backoff, while non-branch visible pages wait up to 5.5 min and
  `pull_stacks` / `pull_labels` stay locked out for 300 s after a brief outage.
  `pull_status_scan` clears `scan.pending` (`changed`, `base_moved`) *before* starting
  the job, permanently losing triggers if the scan fails offline or on a transient 502.
- **Fix:** Route all transient transport holds through `ConnectivityCoordinator` (A1),
  and clear `scan.pending` only after a successful scan completes.

#### R26 — Repeated offline failures rewrite `state.yml`, busting `GIT_ANSWERS` memo and flashing `"Refresh failed"` on warm opens

- **Location:** `src/metabrowser/cache/update.py:553-577`;
  `src/metabrowser/source_routes.py:648-733`;
  `src/metabrowser/mirror_refresh.py:2530-2566`
- **Mechanism:** Every failed offline refresh rewrites `state.yml` with a new `at`
  timestamp even though zero Git refs changed, invalidating `/api/source/refs` memo
  entries and risking `503 source_refs_moved`. Startup `lifespan_refresh` also runs
  non-quietly (`quiet=False`), flashing `"Refreshing…"` → `"Refresh failed"` on warm
  offline opens.
- **Fix:** Key the Git-ref memo only on Git ref state (stamping live `origin` metadata
  at serve time), avoid rewriting `state.yml` on consecutive identical transport
  failures, and make automatic startup stale refresh `quiet=True`.

#### R27 — Missing HTTP cacheability across pinned Git revisions, KPress renders, and GitHub `GET` routes

- **Location:** `src/metabrowser/git/content_routes.py:1132, 1404, 2520, 2562`;
  `src/metabrowser/server.py:4845`;
  `src/metabrowser/builtin_plugins/github/sidekick.py:58, 245-247, 846, 1029, 1304, 1519`
- **Mechanism:** Immutable pinned Git revision routes (`git_revision_raw`,
  `git_revision_file`, `git_revision_tree`, `git_revision_rollup`) emit `no-store`;
  `/api/kpress/render` emits `no-cache` with no ETag; GitHub PR `GET` routes pair
  `no-store` with `ETag` (preventing browser HTTP cache storage); and `pull-markdown`,
  `pull-rendered-diff`, `pull-image`, `guided-review`, and `pull-size` emit no ETag at
  all.
- **Fix:** Per `src/metabrowser/http_caching.py:186-206` and filesystem `raw_file`
  (`src/metabrowser/server.py:5587-5599`), allow `git_revision_raw` to emit
  `immutable_headers(etag)` **only** when the request carries a verified
  `?v=<address_version>` token incorporating
  `(store_tag, commit_oid, blob_oid, build_tag)` for profile-independent raster types,
  paired with `raw_sandbox_csp(active_content=False)`, and fall back to
  `etag_headers(etag)` for unversioned URLs, mismatched tokens, or
  non-profile-independent types (such as SVG or HTML). Apply `etag_headers` across
  pinned content, KPress render, and GitHub `GET` routes (A4).

#### R28 — Client-side prefetch waste and misses (`view=types`, `stack-page.js`, `pull-size`, `documentRendered` view mismatch, scroll storm, `hoverPrefetch` ETag)

- **Location:**
  `src/metabrowser/builtin_plugins/github/pull-page.js:8433-8456, 8879-8939, 9283-9330`;
  `builtin_plugins/diff/index.js:159-195`; `stack-page.js:2862-2885`;
  `pulls-panel.js:1867-1917, 5000`; `static/app.js:3748-3784`
- **Mechanism:** `view=types` is fetched twice per PR visit (and `docsFor` stays latched
  on failure); `documentRendered` prefetch hardcodes `"concise"`/`"prefer-full"` and
  misses whenever the reader changed `diff.show` or `github.docs.show`, and aborts
  remaining files on one error; `stack-page.js` bypasses `documentComparisons`, Docs
  prefetch, and `prefetchMarkdown`; `pull-size` waits until summary paints; scrolling in
  `pulls-panel.js` unconditionally resets `warmPaused = false` during GitHub outages,
  causing `pull-cores-prepare` storms; and `startHoverPrefetch` in `app.js` omits saving
  `ETag` into `fileETags`.
- **Fix:** Share `view=types` and `stack-page.js` comparisons through
  `documentComparisons`, match prefetched rendered-diff `view` to saved user settings
  with `continue` on single-file failure, start `pullSize` on record load, respect rate
  and outage holds in `prepareVisible()`, and persist `ETag` in `startHoverPrefetch`.

#### R29 — `gh_budget.py` thread-safety race, inconsistent persisted rate holds across restarts, and un-tagged/unscheduled lanes

- **Location:** `src/metabrowser/builtin_plugins/github/gh_budget.py:182-266, 424-433`;
  `served_pull.py:630-638`; `pull_cores.py:404, 673`; `sidekick.py:1280, 1344`
- **Mechanism:** `_OBSERVED` and `_held_until` are mutated without `_SPENT_LOCK` while
  worker threads read them in `admission()`/`observations()`. Rate-limit holds written
  by `ServedPull`, `pull_status_scan`, or Pulse refreshers are not shared across
  restarts. `stacks-refresh` and `labels-refresh` omit `gh_lanes.serving(...)`
  (defaulting to `"visible"`), while visible `pull-cores-prepare` immediately fails
  `"busy"` whenever background scans hold both primary `NetworkSlots`.
- **Fix:** Protect `_OBSERVED`, `_held_until`, and `_account` with `_SPENT_LOCK`;
  persist one source-level rate-limit hold file; tag background snapshot refreshes with
  `gh_lanes.serving("background")`; and schedule `NetworkSlots` by lane priority (A2).

#### R30 — `metab --doctor`, `WebPane.swift`, `FolderSession.swift`, `RepositoryCache.swift`, and live-stream / index-progress error handling degrade poorly offline

- **Location:** `src/metabrowser/cli/doctor.py:42`; `gh_status.py:319`;
  `apps/macos/Sources/ShellCore/Setup/DoctorReport.swift:387`;
  `apps/macos/Sources/Metabrowser/WebPane.swift:81, 318-320, 395-399`;
  `FolderSession.swift:335-350`; `RepositoryCache.swift:26-34, 83-99`;
  `src/metabrowser/static/app.js:4641-4643, 7462-7468`;
  `refresh-plan.js:140-185, 368-390`; `source-ref-selector.js:1264-1277, 1468`;
  `catalog-feed.js:230-355`
- **Mechanism:**
  - `metab --doctor` calls `gh auth status` over the network (10 s hang offline) and
    surfaces offline `network_error` as an amber setup warning in Check Setup.
  - `WebPane.swift` shows a blank 800×520 popover with a middle-truncated error and no
    Reload button offline; `FolderSession.swift` silently swallows `.unknown` link
    outcomes; `RepositoryCache.lookUp` spawns up to 10 sequential `metab` processes
    (~0.8 s/page) to test whether one repo is cached.
  - In `app.js`, `/api/stream` `onerror` with `readyState === 2` mislabels server errors
    as `"Run ended"`, and a non-timeout error in `refreshIndexProgress` stops scan
    progress polling permanently without restarting on SSE `onopen`.
  - Clicking `#nav-refresh` while offline spins 240 ms and silently skips `page`/`pulls`
    or blocks local rereads behind a 30–300 s doomed `source` fetch; `fetchOrigin`
    swallows errors silently; `catalog-feed.js` retries indefinitely in hidden tabs.
- **Fix:** Add offline handling and neutral info status for `doctor`, add an error
  overlay + Reload button to `WebPane`, surface `.unknown` link failures, add O(1) cache
  lookup, fix `/api/stream` and `refreshIndexProgress` reconnect handling, pause hidden
  `catalog-feed` retries, and decouple/bound `#nav-refresh` parts with honest health
  reporting (A6, A7).

#### R35 — Pre-v6 offline catalog FTS5 search silently returns empty and swallows schema/SQLite errors

- **Location:** `src/metabrowser/builtin_plugins/github/sidekick.py` (`pulls_handler`);
  `pull_catalog.py:2077-2156` (`catalog_search`)
- **Mechanism:** *(Reconciliation at `8737b79`: PR `#1236` isolated provider stores per
  format under `sources/<slug>/provider/<format-id>/`, seeded and upgraded on store
  birth via `provider_seed.py`, and PR `#1200` bumped `CATALOG_SCHEMA` to `9`.)* Even
  with per-format store birth, `catalog_search` (`pull_catalog.py:2119, 2154-2156`)
  still silently returns `empty` whenever `version < 6` without triggering an upgrade or
  surfacing degraded status, and swallows `NewerCatalogError`, `UnknownCatalogError`,
  and `sqlite3.Error` into `empty`.
- **Fix:** Trigger read-safe upgrade when writable (matching `read_catalog_window`) or
  surface an honest degraded reason rather than silent empty results on schema mismatch
  or SQLite read errors.

### Low

#### R31 — Cause loss, minor correctness edge cases, and remote-image offline polish

- **Generic `"network_error"` collapse:** `cache/pull_refs.py:385-397` and
  `checkout_store.py:263-270` collapse `tls_failed`, `proxy_auth_required`,
  `rate_limited`, `server_error`, and `timed_out` into `"network_error"`. **Fix:**
  Preserve `RemoteFailureState` and `NetworkCause`.
- **`network_cause.probe()` edge cases (`network_cause.py:428, 553-591, 721-735`):**
  Ignores `ALL_PROXY` (which Git/curl uses), leaves timed-out `getaddrinfo` threads in
  the default executor, and picks `verdict` from `attempts[0]` arbitrarily.
  **Fix:** Support `ALL_PROXY` for Git targets, bound DNS probe concurrency, and rank
  failure verdicts deterministically.
- **Missing-commit companion misclassification (`mirror_refresh.py:2424-2437`):**
  `_missing` checks only `_fetches_ran` (mirror fetches), returning `404` when the
  mirror fetch succeeded but the PR companion fetch failed offline.
  **Fix:** Track waited companion job outcomes alongside `_fetches_ran`.
- **`file://` origin tilde mismatch (`source_routes.py:1179`):** `api_source_link`
  compares `classified.normalized` against tilde-abbreviated `display.origin`, failing
  with `409 other_repository` for `file://` mirrors under `$HOME`. **Fix:** Compare
  against canonical `source.normalized`.
- **Warm `CheckoutStore` startup delay (`checkout_store.py:478-489`):** An adopted warm
  store older than `FRESHNESS_WINDOW_S` waits up to `STORE_IDLE_REFRESH_S` (5 min) on a
  working-tree page. **Fix:** Trigger one quiet refresh on adoption when stale and
  online.
- **Remote images, avatars, and print offline (`plugin-sdk-views.js:1482-1518`,
  `inert-html.js:630-638`, `markdown/print-ready.js:51-73`):** Check `navigator.onLine`
  / `BLOCK_REMOTE_IMAGES` before loading external avatar URLs (render `personGlyph()`
  immediately offline), swap broken inert remote `<img>` nodes to `imageFallback`, and
  skip uncached remote images in `loadImagesForPrint` when offline.
- **Guided Review 6 s hold and retry copy (`guide-reads.js:39, 50`,
  `guided-review.js:385`):** Bound `pull-markdown` well below 6 s and offer an inline
  Retry button on guide load failure rather than “Reopen the tab to try again.”
- **Shell `index()` header (`server.py:2885-2905`), `pull_stacks` subprocess caching
  (`pull_stacks.py:274`), `pull_route` `status_unavailable` detail
  (`pull_route.py:727`), `warmGuide` flight joining (`pull-page.js:400`),
  `observed_object_failures` TTL (`git/object_failures.py:25`), and
  `loadLinkCards`/`loadStateGlyphs` permanent latches (`plugin-sdk-views.js:3434-3481`,
  `link-previews.js:1199-1216`):** Emit explicit `Cache-Control: no-cache` on `index()`,
  cache `gh_stack_available()` per `gh` path, expose structured `status_refresh`
  metadata, share `warmGuide` flights with `requestMarkdown`, refresh missing-OID
  observation TTL on re-render, and replace permanent `"failed"` latches with cooldown
  retries.

## Design Assessment: Options Considered and Tradeoffs

### 1. Explicit `--offline` Mode vs. Pure Auto-Detection

| Option | Pros | Cons |
| --- | --- | --- |
| **Auto-detection only** | Zero configuration; handles sudden drops and recoveries automatically | Cannot avoid initial probe/timeout latency on captive portals or metered hotspots; users have no override when they want guaranteed zero network traffic |
| **Auto-detection + explicit `--offline` / Work Offline toggle (Recommended)** | Instant zero-network startup on airplanes and metered networks (including ordinary Refresh running local rereads only); still fully automatic for ordinary transient outages; clean testing seam | Adds one CLI flag, one env var (`METABROWSER_OFFLINE`), one state (`manual_offline`) in `ConnectivityCoordinator`, and an explicit Work Offline / Go Online control |

### 2. Health Telemetry Endpoint: Enriched `/api/source/status` + SSE vs. Separate `/api/health`

| Option | Pros | Cons |
| --- | --- | --- |
| **Enrich `GET /api/source/status` only** | Reuses existing ETag poll on pinned revisions; zero new route on mirrors | `source-freshness.js` does not mount on plain folders or working-tree checkouts; mixes Git pin fields with folder watcher and GitHub governor health |
| **Dedicated `GET /api/health` + `health.update` on `/api/events` (Recommended)** | Works identically across all three modes (plain folder, repository folder, mirror); memory-only; single parity row and golden; pushes live changes over existing SSE on folders with zero extra polling | Adds one small registered route (and parity row) |

### 3. Connectivity Status Indicator Visual Treatment When Healthy (Green)

| Option | Pros | Cons |
| --- | --- | --- |
| **Dedicated companion `#nav-network-btn` with always-visible green / yellow / offline pip (Recommended)** | Keeps `#nav-refresh`’s verb-only `aria-label="Refresh"` contract (`docs/design-system.md:1474, 1491`) and `.icon-btn` simplicity intact, provides a clean home for Work Offline / Go Online controls and keyboard-accessible status details, and gives continuous confidence that online sync is green and live | Adds one compact icon button beside `#nav-refresh` and the Settings gear; requires careful OKLCH sizing (~6 px pip with background cutout ring) so it stays calm |
| **Neutral at rest, colored only on yellow/offline** | Maximally quiet chrome when nothing is wrong | Fails to give explicit positive “green = synced and online” confirmation without hovering or focusing |

*Recommendation:* Keep `#nav-refresh` strictly at `aria-label="Refresh"` and place the
live connectivity status indicator (with a small 6 px `--status-success-dot` pip and
cutout ring when healthy, distinct shapes for yellow/offline, keyboard-accessible
hover/focus details, and Work Offline control) on the companion `#nav-network-btn`
control. Verify contrast in both themes against `--sidebar-bg` in headless Chrome before
shipping.

### 4. Separate Git and API `NetworkSlots` vs. One Priority Pool

Even with the new `pulse_slot()` pool, keeping a single 2-slot primary pool
(`MAX_CONCURRENT_REFRESHES = 2`) lets two in-flight `git fetch` processes (10–60 s each)
block a 300 ms `visible` `gh` PR read.
Splitting primary slots into **Git transfer slots** and **API slots** (3–4 slots,
priority-ordered by `gh_lanes` with `background`/`prefetch` capped below the total)
guarantees that interactive PR and list reads always have an open lane without raising
Git I/O contention.

### 5. Local Avatar Cache Proxy vs. Client-Only Initial-Monogram Fallback

Client-only fallback (deterministic initial monogram or `personGlyph()` when offline)
avoids disk storage, adds zero SSRF or same-origin XSS surface, eliminates broken images
and blackholed external fetches offline, and keeps Metabrowser’s outbound network
surface strictly at `A8`’s three chokepoints (`git/process.py`, `gh.py`,
`network_cause.py`). Its only tradeoff is losing author portraits offline once the
browser’s HTTP cache evicts images—remaining the sole entry in
`tests/test_github_drawn_from_disk.py:GAPS`.

A same-origin disk proxy (`/api/plugin/github/avatar`) would close that final gap, but
must **not** be implemented without all four security and harness bounds specified in
`A4`: (1) strict allowlisting against avatar URLs already recorded in the local GitHub
catalog/records (no arbitrary query URLs or freeform size parameters, preventing open
proxy and cache-eviction abuse); (2) `https://avatars.githubusercontent.com`-only
fetches with `follow_redirects=False` (or per-hop host/public-IP re-validation) and
explicit connect/read timeouts and byte caps (preventing SSRF); (3) strict raster-only
MIME and magic-byte validation (`image/png`, `image/jpeg`, `image/webp`, `image/gif`,
banning `image/svg+xml` and HTML) with `X-Content-Type-Options: nosniff` and
`raw_sandbox_csp(active_content=False)` (preventing same-origin XSS); and (4) wiring as
an explicit 4th outbound chokepoint sharing proxy/TLS settings and integrated into both
`ConnectivityCoordinator` and `A8`’s `FaultInjector`. Default to the client-side
initial-monogram fallback first and defer the proxy until that 4th chokepoint and its
security contract are implemented and reviewed.

### 6. In-Process Chokepoint Fault Harness vs. External Proxy / OS Firewall Harness

| Option | Pros | Cons |
| --- | --- | --- |
| **External proxy / OS firewall / Docker harness** | Exercises real kernel sockets end-to-end | Slow (real 30–300 s timeouts), brittle across macOS sandboxes and CI runners, over-engineered, hard for coding agents to invoke cleanly |
| **Three-chokepoint in-process `FaultInjector` + Node scenario runner + 1 targeted Chrome CDP module (Recommended)** | Sub-second Python and JS scenario tests, deterministic dynamic transitions (`online → offline → online`, 5xx, blackhole, rate limit, sleep/wake), zero production overhead, zero external daemons, directly runnable by agents in CI and locally | Must keep the three chokepoints (`git/process.py`, `gh.py`, `network_cause.py`) complete—easily guarded by an existing socket-refusal test like `test_github_drawn_from_disk.py` |

## Documentation and Parity Updates Required

Implementing these changes will require updating the following documents and tests in
the same commits (per [AGENTS.md](../../../AGENTS.md)):

- [Mirror Acquisition and Refresh](../architecture/arch-mirror-acquisition-and-refresh.md):
  `ConnectivityCoordinator`, pre-connect bounds, jittered backoff, sleep/wake recovery,
  and `--offline`.
- [GitHub Plugin Architecture](../architecture/arch-plugin-github.md): split
  `core`/`graphql` budgets, headroom-adaptive prefetch caps, lane-scheduled
  `NetworkSlots`, transient `gh` retries, `GET pull-timeline`, avatar cache, Pulse
  `repo_ops` unified rate/offline holds, and `health_summary`.
- [Live Delivery](../architecture/arch-live-delivery.md): named SSE `heartbeat` event,
  client silence watchdog, and `health.update`.
- [Browser Shell](../architecture/arch-browser-shell.md) and
  [Design System](../../design-system.md#refresh-retry-and-reload-page): companion
  `#nav-network-btn` green / yellow / offline pip, non-color shapes, keyboard-accessible
  structured hover/focus details, Work Offline control, intact `#nav-refresh`
  `aria-label="Refresh"`, and non-destructive Refresh semantics (zero network in
  `manual_offline`).
- [Native macOS App Architecture](../architecture/arch-macos-app.md): `NWPathMonitor`,
  `didWakeNotification`, cached mirror restore in `session.json`, `WebPane` offline
  view, and `SourceLink` `.fetchFailed`.
- [Views, Models, and Routes](../architecture/arch-views-models-routes.md) and
  [Parity Registry](../architecture/arch-parity-registry.md): new `GET /api/health` /
  `POST /api/source/connectivity` / `GET pull-timeline` (and optional `GET avatar` if
  the 4th-chokepoint proxy is implemented) routes, `shell.health-status` interaction
  row, browserless sessions in `tests/dom/`, `tests/test_refresh_outcome_parity.py`, and
  tryscript goldens.
- [Prefetch What Each View Shows First](../specs/active/plan-2026-11-30-prefetch-visible-first.md):
  reconcile remaining open items (unified keyed read keep, `stack-page.js` parity,
  tiered prefetch, SSE invalidation) with A2 and A4.

## Strictly Additive Phased Implementation Roadmap

Each phase below is designed to land as an independently mergeable, strictly additive
layer (or formal GitHub PR stack) that leaves the codebase measurably more robust at
every boundary and never requires big-bang rewrites:

### Phase 0 — Lightweight Fault-Injection Test Harness and Blocker/High Bug Fixes

- **Layer 0A (Harness first):** Build the tight three-chokepoint Python `FaultInjector`
  (`git/process.py`, `gh.py`, `network_cause.py`) and browserless JS scenario helper
  (`tests/dom/connectivity-scenario.js`) (`A8`), proving red-to-green reproduction of
  every offline/flaky failure class before fixing them.
- **Layer 0B (Server correctness & non-destructive fixes):** Fix `gh_account()`
  `network_error` swallowing (`R3`), `_fetch_atomically` unconditional prune (`R4`),
  overlay pre-reachability mutation (`R5`), `api_source_link` + `SourceLink.swift` 404
  misclassification (`R6`), `StoreSession._follow` hold omission (`R8`), `pull_prefetch`
  `_STOPS` `"failed:github_unavailable"` and offline local-list fallback (`R12`),
  `/api/index/progress` 304 (`R20`), `/api/updates` cold-failure memoization bypass
  (`R34`), and pre-v6 offline FTS search (`R35`).
- **Layer 0C (Browser & frontend correctness fixes):** Fix `failTree` (`R1`),
  `stack-page.js` offline/loop/blank bugs (`R2`), `rereadFiles`/`selectFile` destructive
  eviction (`R16`), `plugin-sdk.js` loader poisoning (`R17`), `source-freshness.js`
  `refreshNow`/`acceptOffer` (`R19`), `pulls-panel.js` local warmers and `row-lines.js`
  pulsing (`R13`), `pull-page.js` offline display/gating/latches (`R14`),
  `pull-files-tree.js`/`pull-stacks.js` gating (`R15`), standalone `pulls-page.js`
  lifecycle/refresh registration (`R33`), and offline/visibility gating across the newly
  landed Issues and PR Commits frontends (`issues-panel.js`, `issues-page.js`,
  `pull-commits-view.js`, and `conversation-view.js`).

### Phase 1 — Shared Connectivity Coordinator, Pre-Connect Bounds, and Sleep/Wake Recovery

- Build `ConnectivityCoordinator` (`A1`) integrating `network_cause`, `StoreSession`,
  `CheckoutStore`, `gh.py`, `gh_budget.py`, all Pulse/Activity/Releases/Contributors
  refreshers, and the Issues and PR Commits refreshers (`issue_list_refresh`,
  `issue_prefetch`, `issue_timeline`, `issues`, and `pull_commits_refresh`) with
  sleep-aware monotonic timers (`CLOCK_MONOTONIC` on macOS / `CLOCK_BOOTTIME` on Linux),
  strictly directional wake drift detection (`R7`), single-canary recovery, jittered
  exponential backoff (`R25`, `R34`), advisory browser hint handling on
  `POST /api/source/connectivity`, and explicit `--offline` / `METABROWSER_OFFLINE`
  mode.
- Enforce pre-connect reachability gates and release `StoreTurn`/`NetworkSlots` during
  cross-process lock waits (`A3`, `R10`, `R21`).
- Add bounded transient retries in `gh.py` (respecting caller deadlines, checking the
  breaker before each retry, and reporting failure only once retries exhaust), unify
  `GhServerError` → `github_unavailable`, and fix `gh_budget.py` locking + shared
  persisted rate holds (`R29`, `R34`).
- Add named SSE `heartbeat` + client silence watchdog, tiered `withRequestDeadline`
  across client fetch paths (`A5`, `R18`, `R24`), and connectivity/visibility/deadline
  handling plus `standingAsk.forget()` reconnect recovery inside the shared projection
  store (`R32`).

### Phase 2 — Unified Health Endpoint and Connectivity Status Indicator

- Add memory-only, ETag-validated `GET /api/health` (plus `RepositoryProvider` health
  hook, checkout-store pre-adoption status, and probe failure telemetry, `R9`).
- Implement `createHealthMonitor` in `shell-tools` (`A6`) with direct registration from
  `server` (SSE), `source`, `pulls`, `issues`, `pull-page`, `issue-page`,
  `pull-commits-view`, `stack-page`, and Pulse/Activity/Contributors/Overview views;
  keep `#nav-refresh` `aria-label="Refresh"` intact (with zero-network local rereads in
  `manual_offline`) and ship the companion `#nav-network-btn` green / yellow / offline
  pip with non-color shapes, dark-theme OKLCH tokens, keyboard-accessible (`focusin` /
  `focusout` / `Escape`) structured hover/focus details, and Work Offline / Go Online
  controls; add parity row, browserless session, Layer 3 Chrome E2E scenario check, and
  goldens.

### Phase 3 — Aggressive Online Prefetching, Budget Split, and Complete Offline Warming

- Split `gh_budget` into separate `core` and `graphql` rolling ceilings with
  headroom-adaptive speculative budgets and cost-based prefetch accounting (`A2`).
- Schedule primary `NetworkSlots` by `gh_lanes` priority and separate slow Git transfers
  from interactive API slots; eliminate per-page `active_account()` in
  `pull_files_refresh` (`R11`).
- Fix HTTP caching across pinned Git revisions (`?v=<address_version>` and
  `raw_sandbox_csp(active_content=False)` for `immutable_headers` on `git_revision_raw`,
  `etag_headers` fallback otherwise), `/api/kpress/render`, and GitHub `GET` routes
  (`A4`, `R27`); avoid redundant `state.yml` rewrites on repeated offline errors
  (`R26`).
- Warm `PullStatus`/`PullChecks`, `GET pull-timeline` (`R23`), visible stack member
  records, and `labels.json`; use client-side initial-monogram fallback for offline
  avatars (deferring any same-origin avatar proxy until its SSRF/XSS bounds and 4th
  chokepoint are specified and wired, `A4`); unify client keeps (`R28`) and replace
  `200 ms`/`250 ms`/`1 s` polling with SSE push.

### Phase 4 — Native macOS App and CLI Continuity

- Add `NWPathMonitor` (including Low Data Mode `isConstrained`) and
  `NSWorkspace.didWakeNotification` pushing `POST /api/source/connectivity` and
  auto-retrying `.network` failures (`A7`).
- Persist cached mirror windows in `session.json`; decouple cached mirrors from cold
  clones on `repositoryLaunchGate` (`R22`) and add O(1) `RepositoryCache` lookup
  (`R30`).
- Make CLI serve mode non-blocking for uncached PR URLs (`R22`), add offline-safe
  `metab --doctor` (`R30`), and add native offline error view + Reload to `WebPane`
  (`R30`).

## Methodology and Open Measurements

- **Delegation and verification:** Five read-only `research` subagents audited disjoint
  subsystem slices in parallel at `9be96cd39` (`Model: inherit`; per-spawn reasoning
  effort is not separately controllable on this runtime), followed by two read-only
  delta auditors reconciling all 158 intervening commits to `origin/main` (`a7c9323e7`).
  Every Blocker and High finding and the startup-script budget
  (`devtools/check_startup_scripts.py`: 20/25 requests, 223,600/225,791 bytes, 2,191
  bytes under budget at `8737b79`; 222,343/225,791 bytes, 3,448 bytes under budget at
  `a7c9323e7`) were cross-verified directly against source files, and a `8737b79`
  reconciliation pass accounted for all 48 intervening commits (including the Issues and
  PR Commits stacks and PRs `#1233`, `#1235`, `#1236`, `#1237`, and `#1239`).
- **Measurements needed before tuning new constants** (per
  [AGENTS.md](../../../AGENTS.md#browser-and-plugin-boundary), “Measure before
  bounding”):
  1. Benchmark `25`-member GraphQL core batches and 2-concurrent GitHub prefetch against
     a real large repository before raising `MAX_CATALOG_MEMBERS` or prefetch
     concurrency, updating `tests/test_github_browsing_benchmark.py`’s `SPEND_BOUND`
     only from measured runs.
  2. Measure `network_cause.probe()` latency over corporate HTTP proxies and macOS wake
     transitions before fixing canary backoff and `WAKE_DRIFT_S`.
  3. Measure dark-theme OKLCH contrast (≥3:1 non-text graphic contrast) of
     `--status-success-dot`, `--status-warning`, and `--status-error` against
     `--sidebar-bg` in headless Chrome and `WKWebView`.
  4. Verify `tests/test_macos_app_pins.py`, `tests/test_refresh_outcome_parity.py`, and
     existing CLI goldens before modifying `state.yml` failure-write behavior or adding
     `health` fields or outcome codes.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
