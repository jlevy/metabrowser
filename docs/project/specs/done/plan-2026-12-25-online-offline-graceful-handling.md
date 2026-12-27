# Feature: Online Performance and Offline Graceful Handling

**Date:** 2026-12-25 (last updated 2026-12-27)

**Author:** Engineering plan (LLM-assisted)

**Status:** Done (epic `mb-wh0i` closed).
All seven pull requests merged onto `main` (`0da69c9df`) on 2026-12-27: design review
(#1232, `8ef5839bc`;
[Engineering Design Review](../../reviews/review-2026-12-25-offline-online-graceful-handling.md)),
Layer 1 plan and fault-injection harness (#1238, `a0ef159ac`; `mb-vn8q`, `mb-m01n`),
Layer 2 Blocker and High offline fixes (#1240, `182a17ea0`; `mb-wlpw`), Layer 3
`ConnectivityCoordinator` and SSE watchdog (#1241, `d87cd3bc8`; `mb-xond`), Layer 4
`GET /api/health`, Cloud Status MenuMeters popover, and Two-Tier Error UX (#1242,
`b5bc67a48`; `mb-5d1n`, `mb-1ytj`), Layer 5 online performance, budget split, and
`pull-timeline` split (#1243, `45559d506`; `mb-5qt7`), and Layer 6 macOS
`NWPathMonitor`, mirror session restore, and CLI offline continuity (#1244, `0da69c9df`;
`mb-twfd`). Post-merge hardening and UI follow-ups also landed on `main`:
`api_source_link` refresh/observe race and `FaultInjector`/`DualClock` float64 fixes
(#1264, `a22b33c2d`; `mb-qvsx`, `mb-7o1l`), Cloud Status provider-agnostic taxonomy,
fixed-height additive bricks, square fixed-width status badges, and layout-stable
popover tabs (#1262, `215d2631d`; `mb-8ip0`, `mb-6mh1`, `mb-f2u9`, `mb-rzjb`, `mb-561h`,
`mb-8ywo`, `mb-p210`), and weight-invariant `em` meter strip widths plus `stopEpoch`
stale-poll cancellation after `monitor.stop()` (#1260, `7013e163e`). Two post-merge P3
follow-up bugs (`mb-gum4` and `mb-6hxi`) and two deferred measurement questions
(`MAX_CATALOG_MEMBERS` and avatar caching) remain tracked independently.

## Overview

Metabrowser’s storage layer already reads cached mirrors, bare Git objects, and WAL/FTS5
pull-request catalogs locally, yet real online/offline transitions still fail in three
ways: fourteen server subsystems and nine browser projections independently spawn doomed
upstream work and hold incompatible sleep-frozen timers; online prefetching is throttled
by shared REST/GraphQL ceilings, unscheduled slots, and missing HTTP validators; and the
header lacked a unified connectivity status and activity monitor, scattering ad-hoc
inline `Details` panels and noisy GitHub banners across healthy local views.

This plan critically refines the
[engineering design review](../../reviews/review-2026-12-25-offline-online-graceful-handling.md)
after a four-subsystem code verification pass and structures the work into a strictly
additive, six-layer GitHub pull-request stack (`oo-01` through `oo-06`, stacked above
the design review branch).
Every layer stands alone, passes `make verify` (plus `make macos-test` on Swift-touching
layers), and leaves Metabrowser measurably more robust without speculative compatibility
shims.

## Goals

- **Fast, systematic fault simulation first:** Build a tight, zero-production-overhead
  three-chokepoint Python `FaultInjector` + `DualClock` and a browserless two-plane JS
  scenario runner so agents can script `online`, `offline`, `github_down`, `blackhole`,
  `flaky`, `rate_limited`, `slow_bandwidth`, and `sleep_wake` transitions in sub-second
  runs and drive every subsequent layer red-to-green.
- **Two-plane connectivity separation:** Separate Plane A (browser ↔ `metab`, over
  loopback or `metab --remote` SSH tunnel) from Plane B (`metab` ↔ Git origin and GitHub
  API). While Plane A is up and Plane B is down, every local read, diff, FTS5 search,
  rendered view, `/api/updates` composition, and local warmer runs at full speed.
- **Zero doomed subprocess storms and immediate recovery:** Coordinate upstream
  reachability through one app-scoped `ConnectivityCoordinator` with wall-clock +
  sleep-wake drift timers, pre-connect reachability gates, lock-free cross-process
  waits, strict five-tier lock ordering, and explicit `--offline` /
  `METABROWSER_OFFLINE` mode.
- **Unified Cloud Status observability and calm inline errors:** Expose memory-only
  ETag-validated `GET /api/health` and live `GET /api/event-log/view/*` endpoints, and
  render a dedicated **Cloud Status** control (`#nav-network-btn`, beside
  `#nav-refresh`) with Lucide `cloud` and `cloud-off` icons, non-color status shapes, a
  MenuMeters-style real-time activity meter, and a scrollable popover
  (`#network-status-panel`) embedding a live JSONL event-log minibrowser.
  Pair it with a Two-Tier Error UX Grammar so ambient GitHub and upstream failures stay
  out of healthy local and cached content views.
- **Aggressive online performance and complete offline warming:** Split `gh_budget`
  `core` vs. `graphql` ceilings, refund zero-point/`304` prefetch runs, schedule primary
  `NetworkSlots` by `gh_lanes` priority with separate Git vs.
  API capacity, add trust-profile-safe ETags, split `pull-timeline` cleanly into
  cache-only `GET` + coordinator `POST`, and keep native macOS mirror sessions
  continuous across sleep, network switches, and app restarts.

## Non-Goals

- External proxy daemons, Docker harnesses, or OS firewall manipulation for tests.
- Rewriting wire `avatar_url` values to a local avatar proxy in this stack (deferred to
  a dedicated follow-up after shipping offline `personGlyph()` fallback, because the
  proxy introduces a fourth outbound HTTP client, SSRF/content-sniffing surface, and a
  46-file wire migration).
- Tuning `MAX_CATALOG_MEMBERS` upward without a dedicated large-repository benchmark
  (deferred to its own measured performance-loop change).
- Dynamic headroom-adaptive multipliers in `gh_budget.py` (unsafe across concurrent
  Metabrowser servers sharing one GitHub account; splitting `core` and `graphql`
  ceilings already doubles capacity safely).

## Critical Review Adjustments (Design Review Refinements)

Critically verifying every recommendation in the
[design review](../../reviews/review-2026-12-25-offline-online-graceful-handling.md)
against live code, lock hierarchies, security invariants, and CI gates surfaced seven
settled design decisions (`D1`–`D7`) that supersede the initial review notes:

### D1: Exact Three-Chokepoint Seams (`A8`)

- **Python seams (`tests/fault_injector.py`):** Patch `git.process._run_git` filtered
  strictly to `NETWORK_VERBS` (not all `ACQUISITION_POLICY`, which also runs local
  `cat-file`, `for-each-ref`, `update-ref`, and `init --bare`),
  `builtin_plugins.github.gh._run_in` passing local `["--version"]` and
  `["stack", "--version"]` straight through, and `network_cause._probe` while clearing
  `PROBE_ENV` set by `tests/conftest.py`. Guard all injector state with a single
  `threading.Lock()` (safe across AnyIO portal threads, worker threads, and pytest main
  thread) and pair with a `DualClock` (wall vs.
  monotonic) plus non-loopback socket refusal.
- **Browserless seam (`tests/dom/connectivity-scenario.js`):** Load unmodified
  production JS modules via `vm` / ESM `import()` under a deterministic fake clock and
  two-plane request recorder so `devtools/check_parity.py` V8 coverage credits every
  named owner directly.

### D2: App-Scoped `ConnectivityCoordinator` and Pull-Based `recovery_epoch` (`A1`)

- Own `ConnectivityCoordinator` on `app.state` via `lifespan_connectivity(app)` entered
  before `lifespan_refresh(app)`, bound to subprocess and CLI call stacks through a
  `ContextVar` (never a leaking process global across tests).
- Use a Tier 5 leaf `threading.Lock` for frozen `HostConnectivity` snapshots and a
  separate event-loop-only dict for coalescing `await network_cause.probe()`; never hold
  the lock across `await` or I/O. When `probe()` returns `None` (e.g., `PROBE_ENV="0"`
  in ordinary tests), still transition state from the reported `NetworkCause`.
- Replace the 14-subsystem wake callback list with a monotonic `recovery_epoch` and
  `recovered_at` wall timestamp checked on demand inside `refresh_wanted()` /
  `page_ask()`, keeping minimal transition hooks strictly for SSE `health.update`,
  `CheckoutStore._settled`, and `StoreSession` idle wake.
  This keeps core consumer-agnostic and avoids thundering herds on wake.
- **Explicit `--offline` semantics:** Auto-detected `offline` allows an explicit reader
  Refresh (`retry=True`) to probe once; explicit `manual_offline` (`--offline` /
  `METABROWSER_OFFLINE`) guarantees zero outbound network until explicitly turned off
  via `POST /api/source/connectivity`, adopts already-cached `CheckoutStore` stores
  read-only (unlike `METABROWSER_ORIGIN_STORE=0`), and fails fast with `CLIError` on
  `metab fetch --offline` and `metab remote --offline`.

### D3: Strict Five-Tier Lock Hierarchy and Non-Preemptible Acquisition (`A3`)

Every lock across `mirror_refresh.py`, `checkout_store.py`, `cache/`, and
`builtin_plugins/github/` obeys the strict partial order:

1. `MirrorSession._pin_lock` / `CheckoutRevisions._switching` (`asyncio.Lock`)
2. `StoreTurn`
3. `NetworkSlots` / `pulse_slot`
4. OS / SQLite locks (`store_fetch_lock`, `source_acquisition_lock`, SQLite
   transactions)
5. Leaf thread locks (`ConnectivityCoordinator._lock`, `gh_budget._SPENT_LOCK`,
   memoization locks)

- Keep `CheckoutStore._acquire_job` non-preemptible (`acquisition=True`) so
  `StoreTurn.read_during_acquisition()` stays intact and in-flight overlay downloads are
  not restarted from scratch.
- Move `wait_for_source_reservation` outside `StoreTurn` in **both**
  `CheckoutStore._acquire_job` (`checkout_store.py`) and the sibling callers
  `checkout._attach_store` / `attach_store_for_lists`
  (`builtin_plugins/github/checkout.py`), re-checking cache state after acquiring the
  turn.
- In `cache/pull_refs.py`, split `_take_fetch_lock` into lock-free
  `wait_for_fetch_lock_idle` + non-blocking `try_claim_fetch_lock` inside a
  slot-acquiring loop so `NetworkSlots` is never held while waiting on a busy
  cross-process flock and lock order Tier 3 → Tier 4 is never inverted.

### D4: Health Telemetry on Cloud Mirrors, Cloud Status Control, and Two-Tier Error UX (`A6`)

- Cloud mirrors and pinned Git revisions do not open `/api/events` (which requires the
  `watcher` capability).
  Therefore `createHealthMonitor` and `mountNetworkStatusControl` in strict-TS
  `src/metabrowser/static/health-status.js` (loaded in `shell-tools` right before
  `refresh-plan.js`, costing zero eager startup-script bytes) poll memory-only
  ETag-validated `GET /api/health` on visible mirrors and checkouts (`LIVE_POLL_MS`,
  `IDLE_POLL_MS`, and `FOLDER_POLL_MS` in `static/health-status.js`), observe Plane A
  HTTP transport outcomes directly, and consume SSE `health.update` frames whenever
  `/api/events` is active.
- Render `#nav-network-btn` beside `#nav-refresh` (and before `#settings-control`) with
  the sculpted 3-puff `CLOUD_SVG` glyph (`src/metabrowser/shell_glyphs.py`), encoding
  all five connectivity states by both color and shape/fill/stroke/slash using
  WCAG-verified OKLCH status tokens (`--status-success-text`, `--status-warning-text`,
  `--status-error-text`, and `--muted`) with `forced-colors: active` mapping, and a
  MenuMeters-style activity meter (`HEADER_BAR_COUNT` micro-bars in `#nav-network-btn`
  and `POPOVER_BAR_COUNT` wide bars in `#network-status-panel`,
  `static/health-status.js`) backed by the memory-only `ActivityMeter` rolling ring
  buffer (`ACTIVITY_WINDOW_S`, `ACTIVITY_BUCKET_S`, and `ACTIVITY_RATE_WINDOW_S` in
  `src/metabrowser/event_log.py`).
- Clicking `#nav-network-btn` opens the body-portaled, dismissible, scrollable
  `#network-status-panel` popover with the **Work offline** toggle
  (`POST /api/source/connectivity`), per-subsystem health rows (including early
  `mb.objects.registerHealthProvider` registrations queued before `shell-tools` mounts),
  an embedded live JSONL event-log minibrowser lazily mounted via `mountLiveMinibrowser`
  (`src/metabrowser/builtin_plugins/event_log/index.js`) over
  `GET /api/event-log/view/{timeline,errors,kinds,slowest}` (with `filter_network`,
  `filter_traffic` / `traffic=`, and `ALWAYS_NETWORK_KINDS` filtering in
  `src/metabrowser/event_log_views.py`, shared `classify_traffic` /
  `is_network_subprocess` / `is_network_job` classification in
  `src/metabrowser/event_log.py`, and the published record schema
  `src/metabrowser/data/event-log-format/event-log-record-v1.schema.yaml`), a GitHub API
  summary tab (`GET /api/plugin/github/gh-requests`), and an **Open full logs** overlay.
  Keep every `.tip-detail` line within `MAX_SENTENCES` (`tests/test_reader_messages.py`)
  and build the hover tooltip strictly on `mouseenter` via `MetabrowserTooltip.show`
  (pointer-only, never mutating while visible, never opening on `focus`), while
  preserving `#nav-refresh`’s own GitHub CLI receipt tooltip and queuing early
  `objects.registerRefreshPart` calls made before `shell-tools` mounts.
- **Two-Tier Error UX Grammar (`mb-1ytj`):** Retire the five fragmented inline `Details`
  and late-wait DOM injections (`mountOperationalStatus` in
  `static/plugin-sdk-views.js`, `pull-page.js` header and late-summary waits,
  `stack-page.js` notices, and `source-freshness.js` footer and late-wait disclosures)
  so transport causes, late waits, and structured logs live in `#network-status-panel`.
  Use `mb.renderInlineNotice` (or a surface’s shared notice painter) with at most one
  primary action only for Tier 2 states—no saved content to show, corrupt or
  incompatible saved data (`Reset saved data`), or required setup—and suppress Tier 1
  ambient GitHub degradation banners over healthy local Git or cached views in folder
  Overview, Pulse, Activity, Contributors, Pulls, and pull request views by reporting
  subsystem status through `mb.objects.registerHealthProvider`.

### D5: Trust-Profile-Safe HTTP Caching and `pull-timeline` Split (`A4`)

- **Never** emit `immutable_headers` on unversioned `/raw?path=<wire>`
  (`git_revision_raw`). Use `etag_headers(build_scoped_etag(...))` with `wildcard=False`
  across `git_revision_raw`, `git_revision_file`, `git_revision_tree`,
  `git_revision_rollup`, and `git_revision_kpress_render`, folding `store_tag`,
  object/commit OID, query parameters, and `"pinned:inert"`.
- On filesystem `/api/kpress/render`, apply ETags strictly to `GET` (never `POST`),
  folding `active_content` (`--untrusted` isolation) and `sorted(raw_versions.items())`
  so image cache-busting stays exact.
- Preserve `Cache-Control: no-store` + `ETag` on JS-polled GitHub JSON routes (`pull`,
  `pulls`, `stacks`, `labels`, `repo-metadata`, `contributors`, `activity`, `releases`)
  where client code manages `If-None-Match` directly; add `etag_headers` to
  `pull-markdown`, `pull-rendered-diff`, `guided-review`, `pull-size`, and admitted
  `200`/`304` `pull-image` responses.
- Split `pull-timeline` atomically in one commit into cache-only `GET pull-timeline` +
  coordinator-managed `POST pull-timeline-refresh` supporting incremental `retryable`
  partial prefixes, updating `manifest.toml`, `pull-page.js`, parity registry, route
  table, and goldens together.

### D6: Safe GitHub Budget Split and Fast-Fail Retries (`A2`)

- Split `gh_budget.py` self-ceilings (`_SPENT`, `_SPECULATIVE_SPENT`, and prefetch
  reserves) by `resource` (`"core"` vs.
  `"graphql"`, defaulting `resource="core"` for caller clarity) while protecting
  `_OBSERVED`, `_held_until`, and `_account` under `_SPENT_LOCK` and persisting one
  shared source-level rate-limit hold.
- Keep `pull_prefetch.py` count-based wire schema intact and call existing `_refund()`
  when a job finishes with zero GitHub points spent (`304` or offline skip).
- Limit transient `gh` retries to at most one jittered fast-fail retry on
  `connection_reset` or fast `5xx` (only when the initial failure completed well below
  the GraphQL gateway-timeout threshold and `ConnectivityCoordinator` is not offline),
  preventing 33 s slot stalls on slow GraphQL 502s.

### D7: macOS App Contract Coupling, `session.json` Compatibility, and Cache Lookup (`A7`)

- Keep `SavedPage.root: String` in `session.json` so dev and release macOS builds share
  the file cleanly; validate repository roots through `PresentPlan.repositoryURL` and
  gate restored mirror starts asynchronously against `RepositoryCache` so evicted caches
  never trigger unasked cold clones.
- Decouple cached mirrors from cold clones via a disjoint
  `LaunchLane.cloningRepositories` port range in `SessionRoot.swift` (zero CLI contract
  change).
- Add repeatable `?url=` filtering on `GET /api/cache/sources` for O(1) lookup (1 batch
  `metab api` spawn, or loopback query strictly against a running *local folder* server,
  never a mirror server which returns `409` on `/api/cache/*`).
- Put pure `NetworkSnapshot` / `ConnectivityStateMachine` / `ConnectivityClient` /
  `WebPaneError` logic in `ShellCore` (`swift test` unit-tested) and isolate AppKit +
  `@Sendable` `NWPathMonitor` / `NSWorkspace.didWakeNotification` in `Metabrowser`.
- Every commit changing a Swift-consumed route, flag, or JSON value updates
  `apps/macos/metab-contract.toml`, `tests/golden/app-contract.txt` (or `values_in`),
  `AppContractTests.swift`, and adds a `- **App contract:**` changelog fragment.

## Design

### Components

| Layer / Branch | Primary Files | Beads |
| --- | --- | --- |
| **Layer 1 (`oo-01-plan-and-harness`)** | `docs/project/specs/done/plan-2026-12-25-online-offline-graceful-handling.md`, `docs/project/README.md`, `tests/fault_injector.py`, `tests/test_fault_injector.py`, `tests/dom/connectivity-scenario.js`, `tests/test_connectivity_scenario.py` | `mb-vn8q`, `mb-m01n` |
| **Layer 2 (`oo-02-blocker-high-fixes`)** | `builtin_plugins/github/{gh.py,pull_prefetch.py,pull_catalog.py,pull_list_route.py,sidekick.py,activity.py,stack-page.js,pulls-panel.js,row-lines.js,pull-page.js,pull-files-tree.js,pull-stacks.js,pulls-page.js}`, `cache/{update.py,pull_refs.py,served_mirror.py}`, `mirror_refresh.py`, `source_routes.py`, `events_route.py`, `updates/{registry.py,composer.py,routes.py}`, `static/{app.js,navigation.js,plugin-sdk.js,plugin-sdk-views.js,source-freshness.js,refresh-plan.js}`, `apps/macos/Sources/{ShellCore/Folders/SourceLink.swift,Metabrowser/FolderSession.swift,Metabrowser/AppDelegate.swift}`, `apps/macos/metab-contract.toml`, goldens & changelog fragments | `mb-wlpw` |
| **Layer 3 (`oo-03-connectivity-and-sse`)** | `src/metabrowser/connectivity.py`, `network_cause.py`, `mirror_refresh.py`, `checkout_store.py`, `cache/{acquire.py,pull_refs.py}`, `source_routes.py`, `server.py`, `events_route.py`, `cli/{core/options.py,commands/*,git_pin_cli.py,doctor.py}`, `builtin_plugins/github/{checkout.py,gh.py,gh_budget.py,gh_status.py,provider.py,pull_stacks.py,pull_labels.py,pull_status_scan.py,repo_metadata.py,activity.py,releases.py,contributors.py,pull-page.js,guide-reads.js}`, `builtin_plugins/diff/index.js`, `static/{app.js,source-freshness.js,source-ref-selector.js,file-watches.js,catalog-feed.js,plugin-sdk-views.js}` | `mb-xond` |
| **Layer 4 (`oo-04-health-and-cloud-popover`)** | `src/metabrowser/health_routes.py`, `event_log.py`, `event_log_route.py`, `event_log_views.py`, `data/event-log-format/event-log-record-v1.schema.yaml`, `shell_glyphs.py`, `server.py`, `events_route.py`, `mirror_refresh.py`, `checkout_store.py`, `cache/{providers.py,served_mirror.py}`, `builtin_plugins/event_log/{index.js,event-log-views.js}`, `builtin_plugins/folder/{github-notice.js,repo-pulse-panel.js,pulse-model.js,pulse-view.js,activity-model.js,activity-view.js,contributors-model.js,contributors-view.js}`, `builtin_plugins/github/{provider.py,served_pull.py,pull_list_probe.py,pulls-panel.js,pull-page.js,stack-page.js}`, `static/{health-status.js,refresh-plan.js,source-freshness.js,app.js,styles.css,plugin-sdk-views.js}`, `docs/project/architecture/{arch-parity-registry.md,arch-views-models-routes.md}`, `docs/{metabrowser-system-design.md,design-system.md,design-system-messages.md,dev-realtime-debugging.md}`, `tests/dom/health-status-session.js`, `tests/test_health_and_activity_meter.py`, `tests/test_connectivity_chrome.py`, goldens, `changelog.d/mb-5d1n.md` | `mb-5d1n`, `mb-1ytj` |
| **Layer 5 (`oo-05-online-perf-caching-warming`)** | `builtin_plugins/github/{gh_budget.py,gh_lanes.py,pull_prefetch.py,pull_files_refresh.py,pull_cores.py,pull_timeline.py,pull_snapshot.py,sidekick.py,manifest.toml,pull-page.js,stack-page.js,pulls-panel.js}`, `mirror_refresh.py`, `cache/update.py`, `source_routes.py`, `git/content_routes.py`, `server.py`, `static/{app.js,plugin-sdk-views.js,inert-html.js}`, `builtin_plugins/{diff/index.js,markdown/print-ready.js}`, architecture docs & goldens | `mb-5qt7` |
| **Layer 6 (`oo-06-macos-and-cli-continuity`)** | `cache/{projection.py,routes.py}`, `cli/git_pin_cli.py`, `apps/macos/Sources/ShellCore/{Supervision/ConnectivityBridge.swift,Supervision/SessionRoot.swift,Folders/RepositoryCache.swift,Setup/DoctorReport.swift,Session/SavedSession.swift,Session/RestoreRun.swift,Web/WebPaneError.swift}`, `apps/macos/Sources/Metabrowser/{SystemReachability.swift,AppDelegate.swift,FolderWindows.swift,WebPane.swift,CheckSetupPane.swift}`, `apps/macos/metab-contract.toml`, Swift & Python tests, goldens, changelog fragments | `mb-twfd` |

### API Changes

- `POST /api/source/connectivity` (Layer 3): Accepts reachability hints (`hint`,
  `constrained`, `manual_offline`, `reason`) on all server modes; updates
  `ConnectivityCoordinator` and triggers a single canary probe on `online`. Registered
  in `arch-parity-registry.md` with a golden.
- `GET /api/health` and `GET /api/event-log/view/{timeline,slowest,kinds,errors}` (Layer
  4): Memory-only, ETag-validated health and rolling `ActivityMeter` summary (`level`,
  `mode`, `connectivity`, `subsystems`, `activity`, `event_log`) backed by
  `RepositoryProvider.health_summary` and `CheckoutStore` state, `health.update` SSE
  `health.update` SSE frames when `/api/events` is active, and live server event-log
  views (with `filter=network` and `traffic=` scoping via `classify_traffic` /
  `filter_network` / `filter_traffic` / `ALWAYS_NETWORK_KINDS`) conforming to
  `src/metabrowser/data/event-log-format/event-log-record-v1.schema.yaml`. Registered in
  `arch-parity-registry.md` with goldens.
- `GET /api/plugin/github/pull-timeline` +
  `POST /api/plugin/github/pull-timeline-refresh` (Layer 5): Replaces blocking
  `POST pull-timeline` with cache-only `GET` + coordinator job `POST`, updated
  atomically across manifest, routes, JS, parity registry, and goldens.
- `GET /api/cache/sources?url=...` (Layer 6): Adds repeatable bounded `url` filter for
  O(1) repository cache checks; updates `apps/macos/metab-contract.toml` and
  `app-contract.txt`.
- `POST /api/source/link` (Layer 2): Returns `502` with `code: "selection_fetch_failed"`
  and `outcome` when a link fetch failed since a pending miss instead of `404`; updated
  together with `SourceLink.swift` and `apps/macos/metab-contract.toml`.

## Implementation Plan

### Phase 1 (Layer 1): Plan Spec and Three-Layer Simulation Harness (`mb-vn8q`, `mb-m01n`)

- [x] Author and index this plan spec; link all `mb-wh0i` beads via `--spec`.
- [x] Implement `tests/fault_injector.py` (`FaultInjector`, `DualClock`, non-loopback
  socket guard) patching `git.process._run_git`, `gh._run_in`, and
  `network_cause._probe`, with self-tests covering all fault modes and dynamic
  transitions.
- [x] Implement `tests/dom/connectivity-scenario.js` +
  `tests/test_connectivity_scenario.py` with deterministic fake clock and two-plane
  Plane A / Plane B recorder running unmodified production JS modules.

### Phase 2 (Layer 2): Blocker and High Offline/Transient Bug Fixes (`mb-wlpw`)

- [x] Fix server defects `R3` (stop offline `gh_account()` double-spawn/swallow), `R4`
  (skip `git remote prune` on classified `https://` transport/HTTP errors + probe
  timeout), `R5` (run non-mutating lender check then `ls-remote` before
  `_overlay_preparation`/`own_boundary` in both `update.py` and `pull_refs.py`), `R8`
  (`StoreSession._follow` failure hold), `R12` (`pull_prefetch` `_STOPS` + preserve
  local `_free` items + honest cached-commit fallback), `R20` (`/api/index/progress`
  `304`), `R34` (`UpdateSourceResult.memoizable`), and `R35` (read-only pre-v6 fallback
  in `catalog_search` + `catalog_heads` + writable upgrade wrapper).
- [x] Fix `R6` + `R31` tilde origin mismatch atomically across `served_mirror.py`,
  `mirror_refresh.py`, `source_routes.py`, `SourceLink.swift`, `FolderSession.swift`,
  `AppDelegate.swift`, `metab-contract.toml`, `cli-api-source-link.txt`, and changelog
  fragments.
- [x] Fix browser defects `R1` (`failTree` targeting `#tab-files` non-destructively),
  `R2` (`stack-page.js` offline gating, ask retry cap, error backoff, non-blank offline
  notice), `R13` (preserve local `warmComparisons` offline + clear `row-lines.js`
  `.tally-pending`), `R14` (`pull-page.js` offline gating, error backoff, 8 reconnect
  latches), `R15` (`pull-files-tree.js` + `pull-stacks.js` offline gating and error
  backoff), `R16` (non-destructive `rereadFiles`/`selectFile`), `R17` (evict rejected
  `_pluginLoads`/`_pluginStyleLoads`), `R19` (`source-freshness.js` `refreshNow` +
  `acceptOffer`), and `R33` (standalone `/pulls` lifecycle + `"page"` Refresh part +
  pre-mount registration queue).

### Phase 3 (Layer 3): `ConnectivityCoordinator`, Lock-Free Waits, SSE Watchdog, and Centralized Projections (`mb-xond`)

- [x] Implement app-scoped `ConnectivityCoordinator`
  (`src/metabrowser/connectivity.py`), generalized `network_cause.probe` with
  `ALL_PROXY`, wall-clock + sleep-wake drift detection (`R7`), `recovery_epoch`,
  `POST /api/source/connectivity`, and `--offline` / `METABROWSER_OFFLINE` across CLI,
  `acquire_source`, `CheckoutStore`, `MirrorSession`, `GithubProvider`, and
  `metab doctor`.
- [x] Enforce pre-connect reachability gates, move `wait_for_source_reservation` outside
  `StoreTurn` in both `checkout_store.py` and `builtin_plugins/github/checkout.py`,
  implement lock-free `wait_for_fetch_lock_idle` + non-blocking `try_claim_fetch_lock`
  in `pull_refs.py` (`R10`), fix `request_commit_fetch` / `check_first_clone` (`R21`),
  fix `gh_budget` `_SPENT_LOCK` + shared persisted rate hold (`R29`), add bounded
  fast-fail `gh` retry, and integrate Pulse/stack/label/scan holds (`R25`, `R34`).
- [x] Add named SSE `heartbeat` event + client silence watchdog + `online`/visibility
  wake (`R24`), tiered `withRequestDeadline` across all 7 un-timeouted client paths
  (`R18`), and centralized `createProjectionPoller` + `fetchWithDeadline` + reconnect
  latch reset inside `createObjectStore` / `registerPulseProjections` (`R32`).

### Phase 4 (Layer 4): Unified `GET /api/health`, Cloud Status Popover, and Two-Tier Error UX (`mb-5d1n`, `mb-1ytj`)

- [x] Implement memory-only ETag-validated `GET /api/health`, in-memory `ActivityMeter`
  rolling ring buffer, `event-log-record-v1.schema.yaml` schema,
  `GET /api/event-log/view/{timeline,slowest,kinds,errors}` live views,
  `RepositoryProvider.health_summary`, `CheckoutStore` pre-adoption visibility, `R9`
  probe failure telemetry, and SSE `health.update` frames (when watcher active), with
  parity rows and tryscript goldens (`cli-api-health.tryscript.md`).
- [x] Implement strict-TS `src/metabrowser/static/health-status.js` in `shell-tools`
  (zero eager startup bytes), `mb.objects.registerHealthProvider`, `#nav-network-btn`
  with the sculpted 3-puff `CLOUD_SVG` encoding all five states by color and
  shape/fill/stroke/slash with WCAG-verified `--status-*-text` and `--muted` tokens plus
  `forced-colors` rules, MenuMeters activity meter (`HEADER_BAR_COUNT` and
  `POPOVER_BAR_COUNT`), body-portaled scrollable `#network-status-panel` popover
  embedding `mountLiveMinibrowser` and GitHub API telemetry, `shell.health-status`
  parity row and golden, and headless Chrome E2E verification
  (`tests/test_connectivity_chrome.py`).
- [x] Apply the Two-Tier Error UX Grammar (`mb-1ytj`): retire the five fragmented inline
  `Details` and late-wait DOM injections across `plugin-sdk-views.js`, `pull-page.js`,
  `stack-page.js`, and `source-freshness.js`; adopt `mb.renderInlineNotice` for Tier 2
  empty, unfetched, and recovery states; suppress noisy inline GitHub banners over
  healthy local Git and cached views in folder Overview, Pulse, Activity, Contributors,
  Pulls, and pull request surfaces while registering their health providers via
  `mb.objects.registerHealthProvider`; and update system, design-system, debugging docs,
  and `changelog.d/mb-5d1n.md`.

### Phase 5 (Layer 5): Online Aggressiveness, Budget Split, Caching, and Complete Warming (`mb-5qt7`)

- [x] Split `gh_budget.py` `core` vs.
  `graphql` rolling ceilings and prefetch reserves, use `_refund()` on zero-point/`304`
  prefetch runs, schedule primary `NetworkSlots` by `gh_lanes` priority with separate
  Git transfer vs. API capacity (updating `pull_cores.busy`), remove per-page
  `active_account()` in `pull_files_refresh.py` (`R11`), and stop redundant `state.yml`
  rewrites on repeated offline errors + make startup `lifespan_refresh` quiet (`R26`).
- [x] Add trust-profile-safe ETags to `git_revision_*`, `GET /api/kpress/render`,
  `pull-markdown`, `pull-rendered-diff`, `guided-review`, `pull-size`, and admitted
  `pull-image` (`R27`); split `pull-timeline` atomically into `GET pull-timeline` +
  `POST pull-timeline-refresh` (`R23`); warm `PullStatus`/`PullChecks`, timelines, stack
  member records, and `labels.json`; unify client keeps (`R28`); and add offline
  `personGlyph()`, inert image, and print fallbacks (`R31`).

### Phase 6 (Layer 6): Native macOS App and CLI Offline Continuity (`mb-twfd`)

- [x] Add repeatable `?url=` filter on `GET /api/cache/sources`, O(1) `RepositoryCache`
  lookup (local loopback fast-path + single batch `metab api`), `ShellCore`
  `ConnectivityBridge` + `Metabrowser` `SystemReachability` (`@Sendable` `NWPathMonitor`
  + `NSWorkspace.didWakeNotification`), neutral `.info` offline `DoctorReport` +
    `CheckSetupPane`, and non-blocking CLI serve for uncached PR URLs on cached mirrors
    (`R22`, `R30`).
- [x] Persist ready cached mirror windows in `session.json` (`SavedPage.root: String` +
  async cache gate preventing cold clones), decouple cached mirrors from cold clones via
  `LaunchLane.cloningRepositories`, and add `WebPaneError` + offline error overlay +
  Reload button + `didFail` to `WebPane.swift` (`A7`, `R22`, `R30`).

## Testing Strategy

- **Layer 1 Python `FaultInjector` (`tests/fault_injector.py`):** Exercises real ASGI
  `metab` servers + local bare Git mirrors through every fault mode and dynamic
  mid-session transition in milliseconds, asserting zero wasted spawns while circuit
  breakers are open, bounded lock waits, honest health transitions, and atomic disk
  durability.
- **Layer 2 Browserless Two-Plane Runner (`tests/dom/connectivity-scenario.js`):** Runs
  unmodified production JS controllers and projections under fake clocks across Plane A
  and Plane B outages, guarding zero upstream POSTs offline, continuous local warmers,
  no 1 s error loops, non-destructive DOM/cache handling, and latch clearing on
  reconnect.
- **Layer 3 Focused Headless Chrome E2E (`tests/test_connectivity_chrome.py`):** Pairs
  CDP `Network.emulateNetworkConditions` with server `FaultInjector` to verify SSE
  half-open recovery, Cloud Status button and MenuMeters bar geometry and OKLCH contrast
  in light and dark themes, `#network-status-panel` embedded minibrowser tabs and
  dismissal, hover tooltip stability, and offline cloud-mirror navigation.
- **Full repository gates:** `make verify` on every layer, plus
  `METABROWSER_SHELL_TEST_METAB="$PWD/.venv/bin/metab" make macos-test` on
  Swift-touching layers (Layers 2 and 6), verifying `check_app_contract.py`,
  `check_parity.py`, `check_startup_scripts.py`, `test_design_vocabulary.py`,
  `test_reader_messages.py`, and `test_refresh_outcome_parity.py`.

## Rollout Plan

Deliver as a formal six-layer `gh stack` (`oo-01-plan-and-harness` through
`oo-06-macos-and-cli-continuity`, stacked above the design review branch), each PR
carrying its own verified guided review, passing CI green, and updating architecture
docs, parity registry, and changelog fragments in the layer that owns each change.

## Open Questions

- Follow-up measurement beads outside this stack: (1) benchmarking `MAX_CATALOG_MEMBERS`
  from 8 toward 25 on a large repository, and (2) deciding whether to add a bounded
  same-origin SQLite avatar cache once offline `personGlyph()` ships.

## References

- [Engineering Design Review: Online Performance and Offline Graceful Handling](../../reviews/review-2026-12-25-offline-online-graceful-handling.md)
- [Prefetch What Each View Shows First](../active/plan-2026-11-30-prefetch-visible-first.md)
- [Mirror Acquisition and Refresh](../../architecture/arch-mirror-acquisition-and-refresh.md)
- [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md)
- [Live Delivery](../../architecture/arch-live-delivery.md)
- [Browser Shell](../../architecture/arch-browser-shell.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [App Contract](../../architecture/arch-app-contract.md)
- Effort epic: `mb-wh0i`; handoff bead: `mb-j2f7`; phase beads: `mb-vn8q`, `mb-m01n`,
  `mb-wlpw`, `mb-xond`, `mb-5d1n`, `mb-1ytj`, `mb-5qt7`, `mb-twfd`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
