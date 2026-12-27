---
type: is
id: is-01mapqpyjn1xp81c4wkverxnzc
title: "Handoff: online/offline graceful handling design review, strictly additive plan spec, fault-injection harness, and Phases 0-4"
kind: task
status: closed
priority: 1
version: 9
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1232
    at: 2026-12-25T13:57:19.348Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/stacks/1245
    title: "GitHub Stack #1245"
    at: 2026-12-26T10:40:06.286Z
labels:
  - handoff
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
review: null
created_at: 2026-12-25T13:54:40.340Z
updated_at: 2026-12-27T12:45:08.666Z
closed_at: 2026-12-27T12:45:08.666Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
# Handoff: Online Performance & Offline Graceful Handling (Review, Plan Spec, Fault-Injection Harness, and Strictly Additive Implementation Stack)

## Mission for Next Agent

1. **Critically review the engineering design review** at `docs/project/reviews/review-2026-12-25-offline-online-graceful-handling.md` (audited across 5 parallel subsystem reviewers at `9be96cd39` and reconciled across 158 intervening commits to `a7c9323e7`). Do not accept recommendations uncritically: verify every assumption against current `main`, challenge tradeoffs, and check for newly landed changes.
2. **Author a formal plan spec** (`tbd shortcut new-plan-spec` -> `docs/project/specs/active/plan-YYYY-MM-DD-online-offline-graceful-handling.md`, tracked by `mb-vn8q`) that decomposes the work into **strictly additive, robustness-improving phases** suitable for a formal GitHub PR stack (`tbd shortcut stacked-prs`). Every layer must leave Metabrowser measurably more robust on its own, pass `make verify`, and preserve existing parity/golden/security invariants.
3. **Build the tight, clean, fast online/offline & fault-injection simulation harness FIRST** (`mb-m01n`, Phase 0A) so you and future agents can directly simulate offline, low-bandwidth, blackholed TCP, GitHub 5xx, rate limits, transient blips, Plane A tunnel drops, and macOS sleep/wake clock jumps in seconds—with zero external proxy daemons, zero root firewall rules, and zero production overhead—and use it for red-to-green TDD across Phases 0B/0C through 4.

## User Principles to Hold Throughout

- **Online:** Aggressively fetch and prefetch within rate-limit headroom so everything is current, transitions are as instant as possible, and browsing is highly performant.
- **Offline / Degraded:** Handle low bandwidth, full interruptions, API flakiness (5xx, connection resets), captive portals, and laptop sleep/wake gracefully; offer maximum functionality offline **including cloud mirror mode** because data is saved locally; never wedge controls, destroy cached state, or spam dead subprocesses; recover promptly on reconnect.
- **Observability:** Use the navigation Refresh button (`#nav-refresh`) to show clear **green / yellow / offline** health status with structured hover details so the user always knows what is happening.
- **Testable & Additive:** Strictly additive stacking that strictly improves robustness at every step, backed by tight, clean instrumentation for simulating failure modes directly.

## Git, PR, and Bead State

- **Branch:** `offline_online_graceful_handling` (branched from `main` at `a7c9323e70172a95ffc17c890d3b2b04b518f096`, pushed to `origin` at `4f5a1a53dc58f70ae39d3d9e78864201c243eeff`, unstacked standalone review PR)
- **PR:** #1232 https://github.com/jlevy/metabrowser/pull/1232 (5-step `guided-review` verified `ready`; CI passed: `CI/plan`, `CI/lint`, and `CI/ci-ok` green at `4f5a1a53d`)
- **Review document:** `docs/project/reviews/review-2026-12-25-offline-online-graceful-handling.md` (indexed in `docs/project/README.md`)
- **Effort Epic:** `mb-wh0i` (`in_progress`, labels: `Improvement`, `linear`)
- **Phased Child Beads (under `mb-wh0i`, dependency-ordered):**
  - `mb-vn8q` (P1, task): Review design review & author strictly additive plan spec
  - `mb-m01n` (P1, feature, depends on `mb-vn8q`): Phase 0A — Lightweight three-chokepoint fault-injection & online/offline simulation harness (`A8`)
  - `mb-wlpw` (P0, bug, depends on `mb-m01n`): Phase 0B/0C — Fix verified Blocker/High offline & transient-failure bugs (`R1`–`R6`, `R8`, `R12`–`R17`, `R19`–`R20`, `R33`–`R35`)
  - `mb-xond` (P1, feature, depends on `mb-wlpw`): Phase 1 — Shared `ConnectivityCoordinator`, pre-connect bounds, sleep/wake recovery, SSE heartbeat watchdog, tiered deadlines, projection offline gating, `--offline` mode (`A1`, `A3`, `A5`, `R7`, `R10`, `R18`, `R21`, `R24`–`R25`, `R29`, `R32`)
  - `mb-5d1n` (P1, feature, depends on `mb-xond`): Phase 2 — Unified `GET /api/health` endpoint & Refresh button green/yellow/offline indicator with structured hover details (`A6`, `R9`)
  - `mb-5qt7` (P2, feature, depends on `mb-xond`): Phase 3 — Resource-split `gh_budget` (`core` vs. `graphql`), lane-scheduled `NetworkSlots`, HTTP caching, complete online-to-offline warming & local avatar proxy (`A2`, `A4`, `R11`, `R23`, `R26`–`R28`)
  - `mb-twfd` (P2, feature, depends on `mb-xond`): Phase 4 — Native macOS app `NWPathMonitor`/wake/mirror-session restore, `WebPane` offline UX, O(1) cache lookup, CLI non-blocking PR serve & offline `--doctor` (`A7`, `R22`, `R30`–`R31`)

## Core Mental Model & Architectural Pillars (A1–A8)

**Two-Plane Connectivity Model:**
- **Plane A (Browser <-> `metab`):** Loopback `127.0.0.1` OR `metab --remote` SSH tunnel (which also tunnels to `127.0.0.1`, so `navigator.onLine` NEVER tells you Plane A state!). Detected via HTTP transport failures/timeouts + SSE `/api/events` heartbeat watchdog.
- **Plane B (`metab` <-> Git origin & GitHub API, plus browser <-> `avatars.githubusercontent.com`):** Detected via `network_cause` + TCP/DNS/control-host probe (`captive.apple.com` on macOS), `gh_budget`, `gh` auth, macOS `NWPathMonitor`, and `navigator.onLine === false` as an immediate browser hint.
- **Invariant:** When Plane A is up and Plane B is down, every local read, diff, FTS5 search, KPress render, `/api/updates` composition, and local warmer (`createComparisonWarmer`, `warmGuide`, `warmReveal`) MUST continue at full speed.

**Eight Architectural Pillars:**
- **A1 (`ConnectivityCoordinator` + two-plane client model):** Single per-process coordinator built on generalized `network_cause.probe(host, port)` (honoring `ALL_PROXY` for Git). Tracks `online | degraded | offline | manual_offline`, wall-clock + sleep-wake drift timers (`time.time()` + drift > 30 s), half-open single-canary probing while offline (zero doomed `git`/`gh` spawns), immediate global wake on reconnect with ±15% jitter across all 14 server subsystems, `POST /api/source/connectivity` reachability hint route, and `--offline` / `METABROWSER_OFFLINE=1`.
- **A2 (Resource-split adaptive GitHub budget, lane scheduling & transient retries):** Split `gh_budget.py` rolling ceilings between REST `core` (5,000/hr) and `graphql` (5,000/hr); scale speculative budget by observed remaining headroom; replace start-counted `RECORDS_PER_HOUR`/`FILES_PER_HOUR` with non-304 point cost; schedule primary `NetworkSlots` by `gh_lanes.current_lane()` (`visible > attended > prefetch > background`) and separate slow Git transfers from interactive API slots; add 1–2 jittered retries in `gh.py` for idempotent `502`/`503`/`504` & `connection_reset`.
- **A3 (Pre-connect bounds & lock-free waits on Git origin transport):** Gate `git fetch`, `git remote prune`, and `pull_refs.fetch_into_store` with pre-connect reachability so blackholed hosts fail in <=3 s instead of ~300 s libcurl connect timeout; stop running `git remote prune` on non-transaction errors; run `ls-remote` before overlay `sweep_dangling_refs`/`own_boundary`; release `StoreTurn`/`NetworkSlots` during cross-process reservation/lock waits.
- **A4 (Complete online-to-offline warming, HTTP caching & push invalidation):** Include `PullStatus`/`PullChecks` on top prefetched PRs; split `POST pull-timeline` into cache-only `GET` + coordinator job + prefetch; prefetch visible stack member records & `labels.json`; add bounded same-origin `/api/plugin/github/avatar` proxy (closing the sole `test_github_drawn_from_disk.py:GAPS` entry); fix `no-store` vs. `immutable`/`etag_headers` on pinned Git revisions (`git/content_routes.py`), `/api/kpress/render`, and GitHub `GET` routes; unify client keeps (`stack-page.js`, `view=types`, `pull-size`, `pull-markdown`, `guide-reads.js`) and replace 200ms/250ms/1s polling with SSE push.
- **A5 (Non-destructive browser shell, projections & half-open SSE recovery):** Stale-while-revalidate `rereadFiles()` & cached fallback in `selectFile()`; non-destructive `failTree()`; evict rejected loads in `plugin-sdk.js` `_pluginLoads`/`_pluginStyleLoads`; named SSE `heartbeat` event + silence watchdog + `online`/wake reconnect; tiered `withRequestDeadline`; centralized offline/visibility/deadline/latch-reset in the 9 shared Pulse/Activity projections (`plugin-sdk-views.js:6090-9520`) and standalone `pulls-page.js`.
- **A6 (Unified Refresh button Green/Yellow/Offline indicator + structured hover details):** Memory-only ETag-validated `GET /api/health` (plus SSE `health.update` and consumer-agnostic `RepositoryProvider.health_summary` hook) + `createHealthMonitor` in `shell-tools` (0 bytes added to eager startup bundle). 6px corner pip on `#nav-refresh` with non-color shape redundancy (green solid circle, yellow warning shape, hollow ring for Plane B offline with local cache, hollow slashed ring for Plane A server unreachable), verified dark/light OKLCH contrast, structured `.tip-name`/`.tip-detail` hover via `MetabrowserTooltip.show` (holding still while visible), explicit connectivity probe on offline click, parity registry row + browserless session + goldens.
- **A7 (macOS app & CLI continuity):** `NWPathMonitor` (`satisfied`/`unsatisfied`/`isExpensive`/`isConstrained` Low Data Mode) + `NSWorkspace.didWakeNotification` pushing `POST /api/source/connectivity` and auto-retrying `.network` failures; persist cached mirror windows in `session.json`; decouple cached mirrors from cold clones on `repositoryLaunchGate`; O(1) `RepositoryCache` lookup; non-blocking CLI serve for uncached PR URLs; offline-safe `metab --doctor`; native offline error overlay + Reload button in `WebPane.swift`.
- **A8 (Three-layer lightweight fault-injection & simulation harness):**
  - *Layer 1 (Python `FaultInjector`, ~150 LOC, zero external daemons, zero prod overhead):* Hooks the 3 existing network chokepoints (`git/process.py` under `ACQUISITION_POLICY`, `builtin_plugins/github/gh.py`, `network_cause.py:probe`) to script `online`, `offline` (`control.reachable=False`), `github_down(502|503)` (`control.reachable=True`), accelerated `blackhole(0.15s)`, `flaky(n)`, `rate_limited(resource, reset_in_s)`, `slow_bandwidth(delay_ms)`, `sleep_wake(jump_s)`, and dynamic mid-session transitions against real local bare Git fixtures + ASGI/loopback `metab`. Asserts subprocess spawn counts (0 wasted spawns while breaker open), slot wait bounds, `/api/health` transitions, and cache durability.
  - *Layer 2 (Browserless JS runner `tests/dom/connectivity-scenario.js`, <1 s):* Fake-clock runner over real production `refresh-plan.js`, `source-freshness.js`, `pull-page.js`, `pulls-panel.js`, `pulls-page.js`, `stack-page.js`, `pull-files-tree.js`, `pull-stacks.js`, and Pulse projections asserting Plane A/B invariants.
  - *Layer 3 (1 focused headless Chrome E2E module, 5–10 s):* Pairs CDP `Network.emulateNetworkConditions` (Plane A / `navigator.onLine`) with server `FaultInjector` (Plane B) to verify SSE watchdog, Refresh pip geometry/OKLCH contrast in both themes, hover tooltip stability, and end-to-end offline cloud-mirror browsing.

## Complete Verified Findings Catalog (R1–R35, Reconciled at `a7c9323e7`)

### Blocker
- **R1** (`static/app.js:1102-1109`): `failTree` overwrites `#tree-content`, wiping `#tab-files`, `#tab-pulls`, and `#tab-git`. Fix: target `#tab-files` and keep mounted rows on refresh failure.
- **R2** (`github/stack-page.js:453-491, 592-600, 1100-1122, 1184-1396`): `createStackController` lacks `online()` gating; `askAnswered` loops non-202 member failures infinitely without transitioning to `failed`/Retry; `pollDelay` hammers `GET stack` at 1 s on error; offline pending stack renders completely blank body.

### High
- **R3** (`github/gh.py:1346-1384`, `gh_lists.py:258`): Even after `307b54f75` coalescing, `_fetch_account()` double-spawns `gh auth status` on `network_error` and swallows `network_error` (returning `account.login` before populating `_VERIFIED_ACCOUNTS`), launching 1–4 doomed `gh` calls (~75–78 s blackhole wedge).
- **R4** (`cache/update.py:303-339`): `_fetch_atomically` unconditionally runs `git remote prune` (no `REMOTE_PROBE_TIMEOUT_S`, ~300 s curl connect hang) on every `GitCommandError` including `network_unreachable`, 5xx, 429, TLS, auth.
- **R5** (`cache/update.py:686-696`, `cache/pull_refs.py:287-293`): Overlay `sweep_dangling_refs` and `own_boundary` mutate refs / detach `shallow` symlink *before* `ls-remote` confirms origin reachability.
- **R6** (`source_routes.py:1267-1348`, `apps/macos/.../SourceLink.swift:79-151`): `api_source_link` + `SourceLink.swift` report failed offline link refresh as `404` ("has no branch, tag, commit, or file that this link names") instead of `502 selection_fetch_failed`.
- **R7** (`mirror_refresh.py:824-827, 1561-1684`, `checkout_store.py:604-615`): `time.monotonic()` / `loop.time()` freeze across macOS sleep, keeping failure holds & 1-hour `CheckoutStore` backoff active hours after waking on working Wi-Fi.
- **R8** (`mirror_refresh.py:1813-1839`): `StoreSession._follow` observes another process's failed refresh but never sets `_fetch_ended`/`_fetch_failed`, causing cross-process 5 s retry storms offline.
- **R9** (`mirror_refresh.py:1574-1590`, `cache/served_mirror.py:249-269`, `github/served_pull.py:878-895`, `github/pull_list_probe.py:322-331`): Failed branch, PR, and list probes discard `NetworkCause` and stay private, hiding outages for 60–90 s.
- **R10** (`checkout_store.py:552-575`, `cache/pull_refs.py:217-236`): `CheckoutStore._acquire_job` holds non-preemptible `StoreTurn` across `wait_for_source_reservation` (up to 33 min); `pull_refs._take_fetch_lock` holds `StoreTurn` + `NetworkSlots` across 60 s lock waits.
- **R11** (`github/pull_files_refresh.py:345-380, 489-490`): `_from_github()` spawns `active_account()` (TTL 0) on every progressive page under a `NetworkSlot` (21 spawns for 20 pages).
- **R12** (`github/pull_prefetch.py:497-507, 627-636, 806-905, 990-1042`): Offline `fetch_pull_heads` failure falls through to doomed GitHub REST instead of computing local lists from cached commits; `_STOPS` misses new `"failed:github_unavailable"` (5xx does not halt queue); `_after` drops local `_free` items; `Lane` has no cross-ask network backoff.
- **R13** (`github/pulls-panel.js:2081-2090, 3414-3416, 4619-4630, 6963-7026`, `row-lines.js:383-398`): `onOffline()` stops local `warmComparisons` while leaving `scheduleNext()`, `rowLines`, `stackLines`, `rowReadiness` active; stopping prefetch watch fails to call `listedFiles([], true)`, stranding `.tally-pending` rows pulsing.
- **R14** (`github/pull-page.js:2072-2204, 3040-3044, 3158-3180, 4210-4219, 9283-9330, 10407-10478`): Five upstream triggers ignore `online()`; `describePull` hides offline note when `state === "current"`, lets `"Refreshing…"` beat `"Offline"`, leaves comparison/failedRead refresh buttons enabled offline; `pollsFast()` loops at 1 s on error; `onConnectivityChange` fails to reset 8 transient latches on `online`.
- **R15** (`github/pull-files-tree.js:978-993, 1155-1174`, `github/pull-stacks.js:730-805`): Zero `online()` gating; 1 s tight polling loop on initial read failure.
- **R16** (`static/app.js:6547-6572, 6776, 7568-7580`, `navigation.js:1237-1255`): `rereadFiles()` clears `fileCache`/`subtreeCache` before fetching (also wiping mounted Pulse/Activity/Contributors views on `/api/file` error); `selectFile()` wipes preview on `ServerUnreachableError` instead of serving cached copy.
- **R17** (`static/plugin-sdk.js:173, 255-409`): `_loadPlugin` never deletes rejected promises from `_pluginLoads`, and `_loadPluginElement` resolves `undefined` on error/timeout while `_pluginStyleLoads` caches the broken load permanently.
- **R18** (`github/pull-page.js:400, 4000-4012, 10790-10808`, `guide-reads.js:184-213`, `diff/index.js:144-152`, `source-freshness.js:979-981, 1572-1581`, `source-ref-selector.js:2686-2693`, `plugin-sdk-views.js:1205-1210`, `file-watches.js:136-143, 445`): Un-timeouted fetches can permanently wedge Markdown queue (`MARKDOWN_CONCURRENCY=2`), Guided Review, Rendered Diffs, Pin Switching, explicit-source status follow-up (missing `options.signal`), and File Watches (no retry scheduled after transient error).
- **R19** (`static/source-freshness.js:940-949, 1026-1029, 1154-1165`): `refreshNow()` silently no-ops when `status === null`; `acceptOffer()` omits `checkout` in `describe()`, silently no-oping on checkout folders.
- **R20** (`events_route.py:1187-1214`, `static/app.js:4597-4648`): `/api/index/progress` `304` guarded by `not progress.active` (defeating scan bucketing) AND client passes `{ cache: "no-store" }` with no `If-None-Match`.
- **R21** (`mirror_refresh.py:2129-2156`, `cache/acquire.py:1224-1235`, `github/provider.py:214-255`): Automatic `request_commit_fetch(retry=False)` ignores `_fetch_held`; cold GitHub open pays double timeout (40–61 s) when `check_first_clone` steps aside on `network_error`.
- **R22** (`cli/git_pin_cli.py:211-227`, `apps/macos/.../AppDelegate.swift:41, 780-784`, `LaunchGate.swift`): CLI serve blocks before binding Uvicorn on uncached PR URLs; macOS `repositoryLaunchGate` blocks cached offline mirrors behind stalled 34-min cold clones.
- **R23** (`github/pull_timeline.py:230-239, 345-355`, `sidekick.py:686-726`): `POST pull-timeline` blocks HTTP handler outside `NetworkSlots`, ignores persisted rate holds, has no backoff/`retry_after_s`, drops page 1 on page 2 error.
- **R24** (`static/app.js:8650-8840`, `events_route.py:854-876`): SSE `: heartbeat` comments are invisible to JS `EventSource` (half-open sockets after sleep or SSH tunnel drop go undetected); no `online`/visibility wake; no UI disconnect signal.
- **R32** (`static/plugin-sdk-views.js:6090-9520`, `folder/{pulse,activity,contributors}-view.js`, `repo-pulse-panel.js`): All 9 shared Pulse/Activity/Releases/Contributors projections lack `online`/`offline` gating, `visibilitychange` pause, `withRequestDeadline`, `provideHealth`/tooltip registration, and reset of sticky `autoRefreshAttempted` latches on reconnect.
- **R33** (`github/pulls-page.js:470-526, 971, 1003`): Standalone `/pulls` attaches zero `online`/`offline`/`visibilitychange`/`pagehide`/`pageshow` listeners, registers Refresh under `"pulls"` instead of `"page"` (treated as hidden when Files/Commits is in front), and registers no tooltip.
- **R34** (`github/repo_metadata.py:902-918`, `activity.py:1646-1697, 1889-1951, 3353-3359, 3492-3496, 3966-3972`, `releases.py:1215-1273`, `contributors.py:255-256, 1271-1277, 1398-1409`, `updates/routes.py:412, 521-536, 585`): 180–300 s offline failure holds with no `reconnect`; offline `activity` spawns 4 `gh` processes; targeted contributor clicks bypass backoff/floor; Pulse rate holds don't bridge across sibling surfaces after restart and `retry=True` bypasses unknown-reset holds; cold failed `github-activity` disables `/api/updates` memoization on every poll; `PullRequestsUpdateSource` ignores catalog failure/stale stamps; `?sync=1` is unread.

### Medium & Low
- **R25** (`mirror_refresh.py:1561-1684`, `pull_stacks.py`, `pull_labels.py`, `pull_status_scan.py`): Un-backed-off 60s/300s mirror retries, 300s stack/label lockouts without reconnect, `pull_status_scan` clearing `scan.pending` before job succeeds.
- **R26** (`cache/update.py:553-577`, `source_routes.py:648-733`, `mirror_refresh.py:2530-2566`): Repeated offline failures rewrite `state.yml`, busting `GIT_ANSWERS` memo; startup `lifespan_refresh` is non-quiet (`quiet=False`).
- **R27** (`git/content_routes.py:1132, 1404, 2520, 2562`, `server.py:4845`, `github/sidekick.py`): `no-store` on immutable pinned Git revision routes and ETag-carrying GitHub GETs; missing ETags on `/api/kpress/render`, `pull-markdown`, `pull-rendered-diff`, `pull-image`, `guided-review`, `pull-size`.
- **R28** (`pull-page.js`, `diff/index.js`, `stack-page.js`, `pulls-panel.js`, `app.js:3748-3784`): `view=types` double fetch + failed `docsFor` latch; `documentRendered` view-preference mismatch + abort on file-1 error; `stack-page.js` missing `documentComparisons`/Docs/`prefetchMarkdown`; late `pull-size`; scroll resetting `warmPaused`; `startHoverPrefetch` missing ETag.
- **R29** (`github/gh_budget.py:182-266, 424-433`, `pull_cores.py:404, 673`, `sidekick.py:1280, 1344`): `_OBSERVED`/`_held_until` mutated without `_SPENT_LOCK`; unshared persisted rate holds; untagged `stacks-refresh`/`labels-refresh` lanes; visible `pull-cores-prepare` failing `"busy"` when background holds both primary slots.
- **R30** (`cli/doctor.py:42`, `gh_status.py:319`, `DoctorReport.swift:387`, `WebPane.swift`, `FolderSession.swift:335-350`, `RepositoryCache.swift:26-99`, `app.js:4641, 7462`, `refresh-plan.js`, `source-ref-selector.js:1468`, `catalog-feed.js`): Offline `--doctor` network call + amber Check Setup warning; blank `WebPane` popover with no Reload; swallowed `.unknown` link failures; 10-process linear `RepositoryCache.lookUp`; `/api/stream` mislabeling server errors as `"Run ended"`; `refreshIndexProgress` permanently stopping on non-timeout errors; silent 240ms `#nav-refresh` no-op offline; hidden-tab `catalog-feed` retries.
- **R35** (`github/sidekick.py:840-849`, `pull_catalog.py:1607-1700`): Pre-v6 offline catalog `?q=` search skips `upgrade_catalog()` and silently returns empty, swallowing schema/SQLite errors.
- **R31** (Low): Generic `"network_error"` collapse in `pull_refs.py`/`checkout_store.py`; `network_cause.probe()` `ALL_PROXY`/executor-thread/`attempts[0]` edge cases; `_missing` companion misclassification; `file://` tilde origin mismatch; warm `CheckoutStore` 5-min startup delay; remote images/avatars/print offline polish; Guided Review 6 s hold & retry copy; `index()` `Cache-Control: no-cache`; `gh_stack_available()` caching; `status_unavailable` structured detail; `warmGuide` flight join; `observed_object_failures` TTL; `loadLinkCards`/`loadStateGlyphs` permanent `"failed"` latches.

## Non-Obvious Repo Constraints & Gotchas

1. **Startup-script budget (`devtools/check_startup_scripts.py`):** Currently 20/25 requests, **222,343 / 225,791 bytes (3,448 bytes under budget at `a7c9323e7`)**. Put `createHealthMonitor` and two-plane connectivity logic in `shell-tools`, NOT eager startup scripts.
2. **Refresh outcome parity gate (`tests/test_refresh_outcome_parity.py`):** Exact set equality is enforced between Python `REFRESH_FAILURE_OUTCOMES` (`pull_record.py:842-873`, 24 codes) and JS `window.metabrowser.REFRESH_OUTCOME_POLICIES` (`static/plugin-sdk-views.js:5847+`), and local outcome sets in JS are banned. Any new connectivity outcome must update both in the same commit.
3. **Design-system & message lint gates:** `tests/test_design_vocabulary.py` forbids `color: var(--status-success|warning|error)` (use `--status-*-text` for text, `--status-success-dot`/`--status-warning`/`--status-error` for graphic fills; check dark-theme OKLCH contrast >= 3:1 against `--sidebar-bg`); `devtools/check_tooltips.py` enforces `.tip-name`/`.tip-detail` only; `tests/test_reader_messages.py` bans internal terms (`SSE`, `cache`, `HTTP 5xx`, `sha`, `Error:`, `Failed to`) and >2 sentences; `tests/test_browser_copy.py` enforces Refresh/Retry/Reload-page vocabulary.
4. **Race-bug structural review rule (`AGENTS.md`, landed in `d38d7acc5`):** After fixing any concurrency, ordering, or timing race (e.g., `gh_budget` locking, `StoreTurn` / `NetworkSlots` ordering, cross-process `_follow`), audit sibling callers and close the class rather than stopping at a point guard.
5. **Always pass `uv --config-file uv.toml run --frozen ...`** (bare `uv run` can rewrite `uv.lock`). Copy `node_modules` via `cp -cR` in fresh worktrees and use `make -o install ...` if avoiding repeated `npm ci`.

## Open Design Decisions & Measurements for the Plan Spec (`mb-vn8q`)

- **Decisions to settle in the spec:** (1) Always-visible 6 px green pip on `#nav-refresh` vs. quiet-when-green chrome; (2) explicit `--offline` / Work Offline semantics and UI entry point; (3) dedicated `GET /api/health` + SSE `health.update` vs. enriching `/api/source/status`; (4) bounded local `/api/plugin/github/avatar` disk proxy vs. client-only `personGlyph()` fallback; (5) exact stack boundaries (recommended: 5–6 strictly additive PRs starting with Phase 0A harness).
- **Measurements before bounding constants:** (1) 25-member GraphQL core batches & 2-concurrent GitHub prefetch against a real large repo (`tests/test_github_browsing_benchmark.py`); (2) `network_cause.probe()` latency over corporate HTTP proxies and macOS wake transitions; (3) OKLCH dark-theme contrast of status pips against `--sidebar-bg` in Chrome and `WKWebView`; (4) golden/contract impact in `tests/test_macos_app_pins.py` and `devtools/check_parity.py`.

## Notes

Picked up and implemented end-to-end in GitHub Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244). All 7 PRs CI-green (ci-ok) with verified guided reviews; left open until stack merges.
