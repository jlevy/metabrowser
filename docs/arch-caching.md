# Caching and Prefetching Architecture

**Status:** Built and in use: five-tier caching spanning browser surface retention
(`MetabrowserSurfaceStore`) and view-level JavaScript keeps, single-authority scoped
HTTP validators (`http_caching.py` and `ENCODED_ASSETS`), macOS `WKWebView` sticky
loopback ports (`StickyPortStore`), bounded server process RAM caches (including
revision-scoped `/api/counterpart` caching) with `register_root_callback` cleanup and
disconnection-safe single-flight (`asyncio.shield` and `asyncio.wait`), format-isolated
SQLite WAL (`LOCAL_SQLITE_POOL`) and Model 3 `ProviderBlobStore` disk caches, bare Git
repository stores, unified top-down tiered warm-up (`warmup-scheduler.js`, `T0`–`T5`)
with `pauseForNavigation()` preemption, tiered concurrent GitHub prefetch with
points-based caps (`pull_prefetch.py`), and hover, `pointerdown`, and idle prefetching.
Delivery history is recorded in
[Instant Navigation and Smooth Large-Page Scrolling](project/specs/done/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md);
retiring remaining GitHub polling loops over `/api/events` remains an open follow-up.

Metabrowser serves plain local folders, local Git checkouts, and remote GitHub mirrors
from one Python server to both a browser tab and the native macOS `WKWebView` shell.
Fast post-load transitions and offline reading depend on five coordinated caching tiers
and a prefetch discipline that prepares likely destinations without corrupting trust
boundaries, leaking memory across roots, or writing cache files during plain folder
browsing. This document maps every tier, prefetch trigger, concurrency contract,
invalidation path, and cache invariant across the system, linking to each subsystem’s
deeper reference rather than duplicating schemas or protocols.

## Architecture Overview and Document Map

```mermaid
flowchart TD
    USER["Reader Action (click, key, pointerdown, hover)"] --> T1
    IDLE["Post-Paint Idle and Warm-Up (whenIdle, warmup-scheduler.js)"] -.-> T1
    SSE["Push Invalidation (/api/events: fs.change, catalog.change, file.changed)"] -.-> T1

    subgraph T1["Tier 1: Browser Retained DOM, View Keeps, and Client JS Caches"]
        SURF["MetabrowserSurfaceStore (Tier 1 connected-hidden, Tier 2 detached)"]
        KEEPS["view-composition.js, fileCache, git-panel.js keeps,\nGitHub keeps, rendered-keep.js, mb.objects"]
    end

    T1 -->|"If-None-Match / conditional GET"| T2

    subgraph T2["Tier 2: HTTP Wire and Browser Disk Cache"]
        ETAG["http_caching.build_scoped_etag (BUILD_TAG + root/store scope)"]
        WIRE["ENCODED_ASSETS, pre-.gz 304, Git-pin 304,\ndual-profile /raw, WKWebView disk cache"]
    end

    T2 -->|"Cache miss or revalidation"| T3

    subgraph T3["Tier 3: Server Process RAM Caches"]
        RAM["KPress renders, rollup/catalog bodies, _NODES_PARSE_CACHE,\nMtimeCache, tree sentinels, Git memos, Pulse/Ages,\nComparisonCache (stores and folders), GitHub RAM overlays"]
    end

    T3 -->|"Provider and plugin disk reads"| T4
    T3 -->|"Git object reads"| T5

    subgraph T4["Tier 4: Persistent Local Disk Caches (METABROWSER_CACHE_DIR)"]
        DISK["Format-isolated provider/<format-id>/catalog.sqlite3 (WAL),\nModel 3 ProviderBlobStore, change-sizes/, github-pull-manifests/,\nplugin-private caches"]
    end

    subgraph T5["Tier 5: Bare Git Repository Stores and Mirrors"]
        STORE["repos/<store-key>/repository.git (full or overlay),\nflock LockOrder, StoreTurn, budgeted refresh lanes, batch cat-file"]
    end
```

Each subsystem document owns the detailed format, schema, or protocol for its layer:

| Document | Caching and Prefetching Scope |
| --- | --- |
| [Performance Engineering and Testing Architecture](arch-performance.md) | End-to-end performance principles, measurement harnesses, `click-audit.mjs` (`MISSED_PREFETCH`), and structural CI gates |
| [Storage, Caching, Schemas, and Data Flow](project/architecture/arch-storage-and-data-flow.md) | XDG root separation, SQLite WAL schemas, provider format isolation, Model 3 `ProviderBlobStore`, and rebuildability |
| [SQLite Architecture](project/architecture/arch-sqlite.md) | External read-only SQLite readers vs. `LOCAL_SQLITE_POOL` WAL caches, separate-database rules, schema admission, `DirLock` recovery, and network-filesystem safety |
| [Repository Stores and Cache Layout](project/architecture/arch-repository-stores.md) | `f04` cache layout, store keys and slugs, SoftSchema records, BSD `flock` hierarchy, `DirLock`, atomic writes, and sweeps |
| [Mirror Acquisition and Refresh](project/architecture/arch-mirror-acquisition-and-refresh.md) | Bare full and overlay store acquisition, `objects/info/alternates`, `StoreTurn`, and background mirror refresh |
| [Server and Content](project/architecture/arch-server-and-content.md) | Request middleware, `http_caching.py` validators, `ENCODED_ASSETS`, loopback compression bypass, and dual-profile `/raw` rules |
| [Browser Shell](project/architecture/arch-browser-shell.md) | Shell stores, `navigation.js` claims, staged handoff, `MetabrowserSurfaceStore`, asset loading tiers, and `metabrowser.whenIdle` |
| [Live Delivery](project/architecture/arch-live-delivery.md) | `/api/events` SSE bus, `fs.change` and `catalog.change` deltas, multiplexed file watches, and `fs.resync_required` recovery |
| [Diff Pipeline](project/architecture/arch-diff-pipeline.md) | Manifest-first hydration, `ComparisonCache`, `pull_manifest.py` bank, `rendered-keep.js`, and Commits panel keeps |
| [GitHub Plugin Architecture](project/architecture/arch-plugin-github.md) | `gh_budget.py`, `gh_lanes.py`, operational status decoupling, `pull_prefetch.py`, and `createComparisonKeep` |
| [Git Reading and History](project/architecture/arch-git.md) | `ref_state`, `GIT_ANSWERS`, history spool sessions, `FileAgesService`, `PulseIndexService`, and `change-sizes/` |
| [Object Data Model, Store, and Views](project/architecture/arch-object-model.md) | `mb.objects` typed object store, monotonic facet lanes, ref-counted projections, scope invalidation, and revalidation timers |

## Target-Type Applicability Matrix

Not every opened target uses every tier.
In particular, browsing a plain local folder actively uses Tiers 1 through 3 while
**never** resolving, importing, or initializing core `METABROWSER_CACHE_DIR` stores—a
hard boundary pinned by
`tests/test_cache_layout.py::test_local_browsing_in_process_never_calls_the_application_cache`
and `tests/test_user_settings.py`.

| Tier or Mechanism | Plain Non-Repository Folder | Local Git Checkout (Plain or GitHub Remote) | Remote GitHub URL or Mirror |
| --- | --- | --- | --- |
| **Tier 1: Browser retained DOM and JS caches** | Active: `MetabrowserSurfaceStore`, `view-composition.js`, `fileCache`, `subtreeCache`, `known-file-catalog`, Markdown `renderCaches`, `mb.objects` | Active: all plain-folder caches plus `git-panel.js` keeps; GitHub remote adds `documentComparisons`, `documentPullSizes`, `guideReads`, `sharedRenderedTextCache`, `documentRendered`, `counterpartPages` | Active: full Tier 1 stack for Files (pinned revision), Commits, Pull Requests, Stacks, and Issues |
| **Tier 2: HTTP wire and browser disk cache** | Active: `build_scoped_etag`, `ENCODED_ASSETS`, pre-`.gz` `304`, dual-profile `/raw`, loopback uncompressed delivery | Active: adds Git route `304`s and checkout revision `304`s; local-folder comparison ETags fold `_folder_comparison_token` with `Cache-Control: private, no-cache` (supporting `304`) instead of a shared `store_tag` or `immutable` | Active: adds store-scoped comparison ETags (`store_tag`) and Git-pin `304` short-circuits |
| **Tier 3: Server process RAM caches** | Active: KPress render caches, `_ROLLUP_BODY_CACHE`, `_CATALOG_BODY_CACHE`, `_NODES_PARSE_CACHE`, `MtimeCache`, `tree.py` sentinels | Active: adds `ref_state`, `GIT_ANSWERS`, `COMMIT_*_ANSWERS`, `PulseIndexService`, `FileAgesService`, local-folder `ComparisonCache`, and (for GitHub remotes) GitHub RAM overlays and memos | Active: full Tier 3 stack with store-scoped `ComparisonCache` and GitHub RAM overlays and memos |
| **Tier 4: Persistent disk caches (`METABROWSER_CACHE_DIR`)** | **Never initialized by core.** Only plugin-private caches (`plugins/{softschema,agents,pdf}/`) are touched when that plugin opens a matching file | Core `sources/<slug>/provider/<format-id>/` (SQLite WAL + `ProviderBlobStore`) created only for GitHub-backed checkouts; local Git analytics stay RAM-only | Active: `sources/<slug>/provider/<format-id>/` (SQLite WAL + `ProviderBlobStore`) and `repos/<store-key>/{change-sizes,github-pull-manifests}/` |
| **Tier 5: Bare Git repository stores** | Never used | Never used for normal checkout browsing; an attached store under `repos/<store-key>/` is acquired only when pull-request comparisons request one | Always used: `repos/<store-key>/repository.git` (full or `--checkout` overlay) under `locks/use.lock` |
| **Live invalidation** | `/api/events` SSE (`fs.change`, `catalog.change`, `file.changed`) | `/api/events` SSE plus `HEAD_WATCH_PATH` and `ref_state` stat stamps | Pinned commits are immutable; refresh jobs move mirror refs and emit `metabrowser:pin-changed` on pin switch |

## The Five Caching Tiers

Every constant below is defined once in its owning source module beside the measurement
that set it; prose names the constant and module rather than duplicating unpinned limits
([Values live in code](../AGENTS.md#documentation-and-public-hygiene)).

### Tier 1: Browser Retained DOM, View Keeps, and Client JS Caches

Tier 1 avoids both network round trips and repeated DOM parsing, layout, and script
initialization inside an open tab.
All retained hosts and stores bind to the active navigation generation or document scope
so stale asynchronous work can never take the pane
([Browser Shell](project/architecture/arch-browser-shell.md#stores)).

| Cache or Store | Module | Key and Scope | Bounds Constants | Cleanup and Invalidation |
| --- | --- | --- | --- | --- |
| `MetabrowserSurfaceStore` | `static/surface-store.js` | Surface key (file path, folder, `git:<scope>:<fullSha>`, PR, Stack, Issue, list) plus source/trust/theme/font validator | `DEFAULT_BUDGETS`, `PREFER_DETACHED_KINDS`, `RETAINABLE_FILE_KINDS` | Two-tier parking (connected-hidden `content-visibility: hidden` and detached `host.remove()`), unconditional `refreshEntryWeightFull` and bounded `trim()` on suspend, `markFilesDirty`, `handleCacheCleared`, `metabrowser:pin-changed`, trust change, `goHome()` |
| View-tab retention (`installedViews`) | `static/view-composition.js` | Per `.preview-surface-host` `(kind, view)` tab panels behind `.view-tab-panel-hidden` | Mounted lazily on first tab click; disposed with host | `createLifecycle().begin()` cancels uncommitted stages and runs single-use disposers plus `releaseShortcutsWithin` on host eviction |
| PR and Stack sibling sub-tab slots | `builtin_plugins/github/pull-page.js`, `stack-page.js` | Per-PR sub-tab slots (with independent `docs` and `files` diff handles) and per-Stack sub-tab slots | Owned by composite surface host under `DEFAULT_BUDGETS` | Reversible `suspend()` and `resume()`, bounded `trim()` releasing inactive diff sub-tabs before host eviction, terminal `dispose()` |
| `fileCache`, `fileETags`, `fileNeedsRevalidate` | `static/app.js` | Canonical path (skips active/appending files) | `CACHE_MAX`, `ETAG_REVALIDATE_MAX` | SSE `fs.change` marks `fileNeedsRevalidate` for conditional `If-None-Match` (`304` reconfirms payload); `metabrowser.debug.clearFileCache` and root/pin changes clear |
| `subtreeCache` | `static/app.js` | `subtreeCacheKey(path, group)` | Bounded by expanded and prefetched tree scope (`SUBTREE_PREFETCH_MAX_PER_SWEEP`) | Invalidated per affected folder on `fs.change`, `fs.resync_required`, filter changes, and revision age arrival |
| `known-file-catalog` and `catalog-feed` | `static/known-file-catalog.js`, `static/catalog-feed.js` | Canonical POSIX-relative path in UTF-16 code-unit order | Unignored file universe, sliced updates | `GET /api/catalog` ETag bulk load folded with `catalog.change` deltas; cleared and refetched on `fs.resync_required` |
| Markdown `renderCaches` | `builtin_plugins/markdown/rendered.js` | `WeakMap` per SDK instance, keyed by path, envelope ETag, trust mode, and source pin; coalesced via `InFlightRender` | `MAX_RENDER_CACHE_ENTRIES`, `MAX_RENDER_CACHE_BYTES` | Generation bump and per-path invalidation on file edits, Refresh, pin change, and trust/image-blocking change |
| Commits panel keeps (`detailCache`, `bodyCache`, `comparisonCache`, `comparisonInFlight`) | `static/git-panel.js` | Full commit SHA (and comparison params for `comparisonCache` and `SharedComparisonFlight`) | `GIT_DETAIL_CACHE_SIZE`, `GIT_COMPARISON_CACHE_BYTES` (`settings.py`, quarter cap per entry) | Cleared on Refresh, panel teardown, pin change, and stale history walks; generation counter drops pre-clear flights |
| GitHub document keeps (`documentComparisons`, `documentPullSizes`) | `builtin_plugins/github/comparison-prefetch.js` | Immutable `comparisonKey` (commit-pair route plus optional `#group=`) and pull-size route | `KEPT_COMPARISON_CHARS`, `KEPT_COMPARISON_ENTRY_CHARS`, `KEPT_PULL_SIZES_MAX` | Document-scoped LRU with ref-counted `pending` map; keyed by immutable routes and evicted by char/entry bounds (does not subscribe to `mb.savedGitHubData`) |
| Guided Review `guideReads` | `builtin_plugins/github/guide-reads.js` | Immutable guide step asks, revision, and head SHA | `GUIDE_KEPT_CHARS` | Document-scoped LRU evicted by char bounds (does not subscribe to `mb.savedGitHubData`) |
| `sharedRenderedTextCache` | `builtin_plugins/github/conversation-view.js` | `(source, kind, number, part, text)` with FNV-1a key and exact text match across description and part pools | Internal two-pool char bounds in `createRenderedTextCache` | Exact-text key prevents stale HTML; evicted by LRU char bounds (does not subscribe to `mb.savedGitHubData`) |
| Rendered diff keep (`documentRendered`) | `builtin_plugins/diff/rendered-keep.js` | Immutable `renderedKey(plugin, hook, params)` (commit and content params) | `KEPT_RENDERED_CHARS`, `KEPT_RENDERED_ENTRY_CHARS` | Document-scoped LRU keeping only ready answers (`isReadyAnswer`); never caches refusals; evicted by char bounds (does not subscribe to `mb.savedGitHubData`) |
| `counterpartPages` | `static/plugin-sdk-views.js` | `(page, view)` with revision-scoped freshness (`currentCounterpartRevision()`) | `COUNTERPART_PAGES_MAX` | LRU eviction; `invalidateCounterpartCache()` invalidates on `metabrowser:pin-changed` and `metabrowser:file-cache-cleared` while keeping last known links for stale-while-revalidate |
| `mb.objects` (`MetabrowserObjectStore`) | `static/plugin-sdk-views.js` | `canonicalObjectKey(ref)` (`(type, id)` + parent), monotonic `facetRevisions`, collections, ref-counted projections | Bounded idle projection LRU; `REVALIDATION_RETRY_MS`, `REVALIDATION_RETRY_MAX_MS` | Automatic `invalidateScope("revision")` on `metabrowser:pin-changed`; `restartProjections` on `mb.savedGitHubData` reset ([Object Data Model](project/architecture/arch-object-model.md#browser-object-store-mbobjects)) |

### Tier 2: HTTP Wire and Browser Disk Cache

Tier 2 eliminates redundant response bodies over loopback and remote tunnels while
ensuring an upgraded build or switched root can never replay a stale rendering
([Server and Content](project/architecture/arch-server-and-content.md#validators-and-caching)).

- **Single validator authority:** `http_caching.build_scoped_etag` (`http_caching.py`)
  is the only ETag producer in the codebase, enforced by
  `tests/test_http_caching.py::test_no_module_builds_its_own_validator`. Every tag folds
  in `BUILD_TAG` and the served root or store scope (`store_tag`).
- **`no-cache` vs `immutable`:** Mutable or revalidated envelopes send `etag_headers`
  (`Cache-Control: no-cache`), making the validator authoritative on every read.
  Content-addressed and stamped application assets send `immutable_headers`
  (`IMMUTABLE_CACHE_CONTROL`) or `stamped_asset_cache_control(current=True)` only when
  the request’s stamp matches the running build’s bytes (`asset_stamps.py`).
- **In-memory encoded static assets and loopback bypass:** `ENCODED_ASSETS`
  (`encoded_assets.py`, bounded by `MAX_ENCODED_ASSET_BYTES`) reads and encodes stamped
  static assets once per process.
  `delivery.py` skips gzip encoding on local loopback connections without proxy headers
  while keeping gzip active on remote and tunneled sessions (`metab --remote`).
- **Short-circuit `304` paths:** `_api_file_impl` (`server.py`) validates
  `If-None-Match` before decompressing `.gz` artifacts, and Git revision content routes
  (`git/content_routes.py`) short-circuit matching validators to `304 Not Modified`
  without streaming blobs from `git cat-file`.
- **Dual-profile `/raw` caching:** `_raw_identity` (`server.py`) folds the file’s
  identity, representation, trust profile, sandbox policy, and `BUILD_TAG` into its
  ETag, refusing wildcard `*` and bare `If-Modified-Since` matches so a trusted copy
  never replays under an untrusted profile.
  Only versioned query-form raster images (`_PROFILE_INDEPENDENT_MEDIA_TYPES` with
  matching `_raw_version` `v`) receive `immutable`; SVG, HTML, path-form `/raw/{path}`,
  stale or unversioned requests, and errors always send `Cache-Control: no-cache`
  ([Raw Responses](project/architecture/arch-server-and-content.md#raw-responses)).
- **`WKWebView` disk cache and sticky ports:** Ephemeral `localhost:<port>` assignments
  isolate browser HTTP disk cache and `localStorage` entries per port across macOS app
  relaunches. `StickyPortStore` (`apps/macos`) persists deterministic, disjoint per-root
  loopback ports so stamped assets, `localStorage`, and `304`-validated responses
  survive app restarts.

### Tier 3: Server Process RAM Caches

Tier 3 shields the server from repeated parsing, Markdown rendering, Git subprocesses,
and SQLite queries across tabs, reloads, and `metab --api` clients.
Every root-dependent process cache registers a cleanup hook with
`paths_safe.register_root_callback` so switching roots never leaks memory or cross-root
entries.

| Cache | Module | Key | Bounds Constants | Invalidation and Root Cleanup |
| --- | --- | --- | --- | --- |
| `_KPRESS_RENDER_CACHE` and `_KPRESS_POST_RENDER_CACHE` | `server.py` | Scoped render identity (path or POST source digest, trust profile, image policy, `BUILD_TAG`) | `_KPRESS_RENDER_CACHE_MAX_ENTRIES`, `_KPRESS_RENDER_CACHE_MAX_BYTES`, `_KPRESS_RENDER_CACHE_MAX_ENTRY_BYTES`, `_KPRESS_POST_RENDER_CACHE_MAX_*` | Scoped ETag (`304`); `register_root_callback` |
| `_ROLLUP_BODY_CACHE` and `_ROLLUP_IN_FLIGHT` | `server.py` | Scoped rollup ETag (root, engine version, path, depth, bounds, encoding) | `ROLLUP_BODY_CACHE_ENTRIES`, `ROLLUP_BODY_CACHE_BYTES` (`settings.py`) | Keys are root-scoped ETags (`build_scoped_etag`) so old-root entries miss and age out via FIFO/byte eviction (not registered on `register_root_callback`; `reset_response_caches_for_tests()` resets for tests) |
| `_CATALOG_BODY_CACHE`, `_CATALOG_ETAG_BY_CHECKPOINT`, `_CATALOG_REVISION` | `events_route.py` | Inventory checkpoint and catalog ETag | Single active catalog body per latest checkpoint | Constant-work checkpoint lookup answers `304` or retained body; replaced on catalog content change |
| `_NODES_PARSE_CACHE` | `builtin_plugins/structured/nodes_route.py` | `structured_ref_scope(ref)` plus content fingerprint and projection kind | `_NODES_PARSE_CACHE_MAX_ENTRIES`, `_NODES_PARSE_CACHE_MAX_BYTES`, `_NODES_PARSE_CACHE_MAX_ENTRY_BYTES` | File fingerprint mismatch; `register_root_callback(_NODES_PARSE_CACHE.clear)` |
| `MtimeCache` (`_PARSE_CACHE`, `_AGENT_CHARTS_CACHE`) | `mtime_cache.py`, `projections.py` | Absolute path verified against `(name, size, st_mtime_ns)` via `strif.file_mtime_hash` on every read | `_PARSE_CACHE_MAX`, `_AGENT_CHARTS_CACHE_MAX` | `InventoryRuntime` change listener calls `projections.invalidate_path(path)` (which delegates to `_PARSE_CACHE.delete(path)` and `_AGENT_CHARTS_CACHE.delete(path)`); `register_root_callback(invalidate_all_projection_caches)` |
| Tree sentinel and ignore caches | `tree.py` | Directory path and depth; served root for `_IGNORE_CACHE` | `_SENTINEL_CACHE_MAXSIZE`, `_SENTINEL_CACHE_TTL`, `_IGNORE_CACHE` TTL | TTL expiry; `register_root_callback` |
| Git ref state and route memos (`ref_state`, `GIT_ANSWERS`, `COMMIT_DETAIL_ANSWERS`, `COMMIT_MARKDOWN_ANSWERS`) | `git/ref_state.py`, `git/route_memo.py`, `git/routes.py`, `git/repo.py` | `(location.identity, ref_state, params)` for mutable refs/pulse; full commit OID for commit detail/Markdown | `MAX_REF_ENTRIES`, `GitAnswerMemo` bounds, `GIT_REPO_INFO_TTL_S`, `GIT_REPO_INFO_MAX_AGE_S` | `ref_state` stat stamp moves immediately on ref or `HEAD` change; `register_root_callback` clears every memo |
| `PulseIndexService` and `FileAgesService` | `git/pulse.py`, `git/file_ages_service.py` | `(location.identity, scope)` with fast-forward `old_tip..new_tip` splicing; full commit OID for ages | `PULSE_MAX_CONCURRENT_READS`, `PULSE_MAX_COMMITS`, `GIT_AGES_CACHE_REVISIONS`, `GIT_AGES_MAX_CONCURRENT_READS` (`settings.py`) | Fast-forward or cold rebuild on ref move; `register_root_callback(clear_pulse_cache)` and lifespan teardown |
| `ComparisonCache` (`_COMPARISONS`) and `_TRACKED_GITATTRIBUTES_CACHE` | `builtin_plugins/diff/comparison_cache.py`, `builtin_plugins/diff/sidekick.py` | Store target (`store_tag`) or local folder (`_folder_comparison_token` hashing verified Git config, tracked `.gitattributes`, `info/attributes`, grafts, shallow boundary, bounded replace refs) plus commit IDs and request shape | `MAX_CACHED_MANIFESTS`, `MAX_CACHED_BODY_BYTES`, `MAX_CACHED_BODY_ENTRY_BYTES`, `_MAX_TRACKED_GITATTRIBUTES_REPOS` | Stores validate on `store_tag`; folders fail closed when config or replace refs cannot be proven complete; `register_root_callback(_clear_folder_caches)` clears folder entries |
| GitHub RAM overlays and memos (`_WARM_OVERLAY`, `_ACTIVITY_MEMO`, `_CATALOG_PROBE_CACHE`, `_RELEASES_MEMO`, `_RELEASES_PROBE_CACHE`, `pull_rendered_diff_cache`) | `builtin_plugins/github/pull_catalog.py`, `activity.py`, `releases.py`, `pull_rendered_diff.py` | `(home_dev, home_ino, slug, cache_use_epoch, epoch, revision, query)` or immutable commit/content pair | `_WARM_OVERLAY_MAX_ENTRIES`, `_WARM_OVERLAY_MAX_ROWS`, `_ACTIVITY_MEMO_MAX_ENTRIES`, `_CATALOG_PROBE_CACHE_MAX_ENTRIES`, `_MAX_KEPT_BYTES` | `_WARM_OVERLAY` clears on SQLite commit, `cache-clear`, `register_scope_close_callback`, and `os.register_at_fork`; `_ACTIVITY_MEMO`, `_CATALOG_PROBE_CACHE`, `_RELEASES_MEMO`, and `_RELEASES_PROBE_CACHE` clear via `register_root_callback` and `cache-clear`; `pull_rendered_diff_cache` is an `app.state` `LoadingCache` keyed by immutable commit and content identity |
| `_COUNTERPART_CACHE` and `_COUNTERPART_INFLIGHT` | `counterpart.py` | `(root_id, head_oid, origin_refs_stamp, page, view, tree)` | `COUNTERPART_CACHE_ENTRIES` (`settings.py`) | Invalidates automatically when `HEAD` or origin refs move, skips caching live working-tree answers, and clears via `register_root_callback(clear_counterpart_cache)` |
| `_uncompressed_size_cached` | `gz_io.py` | `(codec_suffix, path_str, st_dev, st_ino, mtime_ns, ctime_ns, disk_size)` | `_COMPRESSED_SIZE_CACHE_ENTRIES` | Invalidates on any stat identity change; clears via `register_root_callback(clear_uncompressed_size_cache)` and `_clear_browser_caches()` |

### Tier 4: Persistent Local Disk Caches

Tier 4 holds disposable, rebuildable state under `METABROWSER_CACHE_DIR`
(`~/.cache/metabrowser`, separated from user configuration by
`validate_storage_separation` in `home.py`). See
[Storage, Caching, Schemas, and Data Flow](project/architecture/arch-storage-and-data-flow.md#storage-taxonomy-and-non-overlap)
for the complete directory tree, DDL tables, and schema evolution rules, and
[SQLite Architecture](project/architecture/arch-sqlite.md#mandatory-local_sqlite_pool-contract)
for the `LOCAL_SQLITE_POOL` WAL contract, schema admission, `DirLock` recovery, and
network-filesystem rules:

- **Format-isolated SQLite WAL catalogs
  (`sources/<slug>/provider/<format-id>/catalog.sqlite3`):** Every build opens only the
  store matching its `builtin_plugins/github/provider_format.py` format ID through
  `LOCAL_SQLITE_POOL` (`cache/local_sqlite.py`), so concurrent releases never refuse or
  clobber one another’s catalogs, and a new format’s first read seeds from the best
  earlier store (`builtin_plugins/github/provider_seed.py`).
- **Model 3 sharded `ProviderBlobStore`
  (`provider/<format-id>/blobs/<h[:2]>/<h>.json`):** Large GitHub payloads
  (`pull_record`, `pull_files`, `pull_checks`, `pull_core`, `pull_commits`,
  `pull_timeline`, `issue_record`, `issue_timeline`, `repo_stacks`, `repo_labels`,
  `repo_releases`, and `release-notes`) live outside SQLite B-tree pages as
  SHA-256-verified owner-only JSON files published write-ahead before `blob_meta`
  pointers commit (`cache/provider_blobs.py`).
- **Store-derived banks (`repos/<store-key>/{change-sizes,github-pull-manifests}/`):**
  Immutable commit-pair change sizes (`git/change_size.py`, `MAX_BANK_FILE_BYTES`) and
  prepared pull-request comparison manifests (`builtin_plugins/github/pull_manifest.py`,
  with direct-mapped corruption epochs) survive GitHub `cache-clear` because they derive
  from the Git object database rather than GitHub API snapshots.
- **Plugin-private caches (`plugins/{softschema,agents,pdf}/`):** Content- or
  format-keyed local caches (`plugins/softschema/<sha256>.sqlite` via
  `LOCAL_SQLITE_POOL`, `agents/` JSON summaries, and `pdf/previews/<key>.png` bounded by
  `AREA_MAX_BYTES` and `AREA_MAX_ENTRIES` in `builtin_plugins/pdf/preview_store.py`)
  that core never enumerates.
- **Atomic writes and rebuildability:** Every record and provider file publishes via
  `write_private_file_atomic` (`home.py`) with `O_NOFOLLOW` owner-only permissions; any
  unreadable or outdated cache entry degrades cleanly to a miss and rebuilds from its
  origin or local source.

### Tier 5: Bare Git Repository Stores and Mirrors

Tier 5 persists Git object databases across sessions under
`repos/<store-key>/repository.git` so remote repositories and pull-request comparisons
serve offline without checked-out working trees.
See
[Repository Stores and Cache Layout](project/architecture/arch-repository-stores.md#repository-stores)
and
[Mirror Acquisition and Refresh](project/architecture/arch-mirror-acquisition-and-refresh.md#acquisition)
for full state machines and lock tables:

- **Full and overlay bare stores:** Created with `gc.auto=0` and
  `maintenance.auto=false` so observed commits remain readable under the shared
  `locks/use.lock` lease.
  An overlay store borrows objects from an explicit `--checkout` via
  `objects/info/alternates` without ever reading the lender’s Git configuration.
- **Kernel `flock` hierarchy:** Core store mutations follow ascending `LockOrder`
  (`home.lock` → `source_alias_lock` → `repository_store_lock`) with non-blocking side
  locks (`locks/sources/<digest>.acquire.lock`, `locks/staging/<entry>.lock` via
  `staging_entry_lock`, and `locks/stores/<store-key>.fetch.lock`) and
  `require_no_hierarchy_locks` before any network or long-running Git call.
- **Budgeted refresh lanes and store turns:** `mirror_refresh.NetworkSlots` prioritizes
  interactive and visible asks ahead of attended, prefetch, and background lanes while
  isolating Git transfers (`MAX_CONCURRENT_GIT_TRANSFERS`) from API calls
  (`MAX_CONCURRENT_REFRESHES`), paired with `StoreTurn` serialization per store and
  `gh_budget.py` per-resource rate-limit floors and hourly ceilings.
- **Pooled batch object readers:** `git/tree_source.py` reuses long-lived
  `git cat-file --batch` readers per store up to `MAX_BATCH_READERS_PER_STORE`, avoiding
  per-file Git spawns on pinned revisions and diff side reads.

## Top-Down and On-Demand Prefetching Schemes

Prefetching operates in two complementary directions: **top-down warm-up** prepares the
high-probability next surfaces after first paint settles, and **on-demand intent
prefetch** responds immediately when the reader’s pointer or focus singles out a row.

### Complete Prefetch and Push Trigger Map

| Layer | Status | Trigger | What It Warms or Pushes | Owning Modules and Bounds |
| --- | --- | --- | --- | --- |
| **T0: Active First Paint** | Built | Page load through `metabrowser:first-view-settled` | Active route envelope, inline first tree rows, deferred `shell-tools`, parallel `<script async=false>` `asset-loader.js` bundle loading, and parallelized `loadKpressAssets()` | `server.py`, `static/app.js`, `static/asset-loader.js`, `static/plugin-sdk-views.js` |
| **T1: Shell Chrome and Main-Nav Lists** | Built | Post-paint `metabrowser.whenIdle` after first paint settles | Mustache and Highlight.js bundles (`PREFETCH_IDLE_TIMEOUT_MS`), Commits metadata, hidden `#tab-git` sidebar, diff assets, visible tree subtrees (`SUBTREE_PREFETCH_*`), and unified `T1` warm-up of Pulls, Stacks, Issues, `mb.objects.prefetchList()`, `settings-menu`, `inert-html`, `repository-links`, `source-ref-selector` refs, and `quickFileCatalogFeed` on `/pull/*` | `static/warmup-scheduler.js`, `static/plugin-sdk.js`, `static/app.js`, `static/git-panel.js` |
| **T2: Visible Root and Sibling View Tabs** | Built | Idle after `T1`, gated on page visibility | Top and adjacent commits in `git-panel.js`; PR list and stack neighbors via `createComparisonWarmer` and `pull_prefetch.py`; exact-key Folder `Treemap`, `Pulse`, `Activity`, and `Contributors` warm-up, visible root files, Structured `Tree` (`/parsed`), top visible PRs/Stacks/Issues, and `/api/counterpart` | `static/warmup-scheduler.js`, `static/git-panel.js`, `builtin_plugins/github/comparison-prefetch.js`, `pull_prefetch.py` |
| **T3: Active Page Sub-Tabs** | Built | Page mount and post-paint idle on an active PR or Stack | Initial Changes comparison (`documentComparisons`), diff modules, first-screen rendered Markdown/structured diffs (`documentRendered`), Guided Review module plus step 1 (`guideReads`), `pull-commits`, un-gated cached `pull-timeline`, collapsed nested `whenIdle` hops, and `{ inHand }` `holdDiff` on Stacks | `builtin_plugins/github/pull-page.js`, `stack-page.js`, `comparison-prefetch.js`, `guide-reads.js`, `builtin_plugins/diff/index.js` |
| **T4: On-Demand Pointer Intent** | Built | Hover past intent delay, `focus`, and immediate `pointerdown` before `click` release | Tree row hover (`FILE_PREFETCH_HOVER_DELAY_MS` in `static/app.js`) warms `/api/file` and Markdown render cache; commit row hover (`GIT_HOVER_DEBOUNCE_MS` in `settings.py`) and `pointerdown` warm commit detail, body Markdown, and comparison; Pulls/Stacks/Issues hover and `pointerdown` warm comparisons and records; clicking joins any in-flight request | `static/app.js`, `static/git-panel.js`, `builtin_plugins/markdown/rendered.js`, `builtin_plugins/github/comparison-prefetch.js` |
| **T5: Push Invalidation** | Built for filesystem and watches; GitHub push follow-up open | Server-side change observed on `/api/events` | Built: `fs.change`, `catalog.change`, `file.changed`, `capability.update`, `fs.resync_required`. Open follow-up: GitHub refresh push notifications over `/api/events` to retire remaining timer-based polling loops | `events_route.py`, `file_watches.py`, `static/app.js`, `static/file-watches.js`, `static/catalog-feed.js` |

On the server side, GitHub background prefetch
(`builtin_plugins/github/pull_prefetch.py`) populates Tier 4 records and manifests under
`gh_budget.speculative` using tiered queues with bounded concurrent reads and hourly
caps counted against actual GitHub API points charged (where conditional `304` answers
spend zero points), so speculative work never starves visible pages.

### How Top-Down Warm-Up and User Intent Compose Safely

Warm-up must never slow down a real click, starve the browser’s per-origin connection
pool, or fire a duplicate request for a surface the reader just selected:

1. **Immediate preemption (`pauseForNavigation()`):** Any user navigation or
   `pointerdown` preempts lower-tier warm-up work immediately via
   `static/warmup-scheduler.js`, keeping the active route and `T4` pointer intent at the
   front of the queue.
2. **Visibility gating:** Warm-up loops and file watches pause while
   `document.visibilityState !== "visible"`, so hidden tabs consume neither browser
   sockets nor server CPU.
3. **Single-slot idle yielding:** All background browser work schedules through
   `metabrowser.whenIdle` (`static/plugin-sdk.js`, enforced by
   `tests/test_idle_work_js.py`), honoring `IDLE_INPUT_QUIET_MS` in `WKWebView` and
   yielding between items so interaction frames stay responsive.
4. **Ref-counted single-flight click-join:** When a reader clicks a destination whose
   hover or top-down warm-up is already in flight, the click joins the existing promise
   instead of opening a duplicate fetch, and cancelling the warm-up never aborts a
   flight that a real click has joined.

## Concurrency, Thread Safety, and Single-Flight Contracts

### Server Concurrency Model

- **Event-loop ownership and worker offload:** Request-path RAM maps
  (`_ROLLUP_BODY_CACHE`, `_ROLLUP_IN_FLIGHT`, `_CATALOG_BODY_CACHE`, `_COMPARISONS`,
  `_KPRESS_RENDER_CACHE`, `_NODES_PARSE_CACHE`) are mutated on the Starlette asyncio
  event loop without blocking calls inside critical sections.
  Heavy filesystem stat walks, hashing, and bounded parsing offload through
  `asyncio.to_thread`, while untrusted Markdown renders
  (`diff/markdown_projection_worker.py`) and browsed SQLite queries
  (`sqlite_readers.py`) run in isolated subprocesses with hard deadlines.
- **Explicit thread locks for shared worker caches:** Caches accessed from worker
  threads carry dedicated locks: `threading.RLock` in `MtimeCache` (`mtime_cache.py`),
  and `threading.Lock` protecting `_ACTIVITY_MEMO`, `_CATALOG_PROBE_CACHE`
  (`builtin_plugins/github/activity.py`), `_RELEASES_MEMO`, `_RELEASES_PROBE_CACHE`
  (`builtin_plugins/github/releases.py`), and `_WARM_OVERLAY`
  (`builtin_plugins/github/pull_catalog.py`).
- **Disconnection-safe single-flight:** Expensive aggregate builds never let one
  disconnecting client cancel work for other callers:
  - `_ROLLUP_IN_FLIGHT` (`server.py`) runs the rollup build in its own `asyncio.Task`
    awaited through `asyncio.shield`
    (`tests/test_rollup_route.py::test_disconnecting_client_does_not_cancel_shared_build`).
  - `ComparisonCache.manifest` (`builtin_plugins/diff/comparison_cache.py`) awaits the
    shared manifest task via `asyncio.wait((shared,))` with a `_finished` done callback
    that retrieves any exception once, avoiding Python 3.14 `asyncio.shield`
    cancelled-waiter exception-logger noise while still shielding the shared build.
- **Disjoint persistent locking and fork safety:** Core Git store writes serialize under
  kernel BSD `flock` (`cache/locks.py`, always inside `run_lock_section` worker threads,
  never blocking an event loop), while local SQLite WAL databases use zero `flock`
  through `LOCAL_SQLITE_POOL` (`_Turn`, `_DatabaseSlot`, explicit `BEGIN IMMEDIATE`,
  FD-free `PrivateDirectory.verify_entry`, and atomic-`mkdir` `DirLock` strictly for
  coarse maintenance such as `VACUUM` and `clear_pulls`). Both `LOCAL_SQLITE_POOL` and
  `_WARM_OVERLAY` register `os.register_at_fork(after_in_child=...)` handlers so forked
  children never inherit parent SQLite descriptors or stale overlays
  ([Concurrency and Locking Architecture](project/architecture/arch-storage-and-data-flow.md#concurrency-and-locking-architecture)).

### Client Concurrency Model

- **Single-flight keeps (ref-counted abortable vs shared-promise):**
  `SharedComparisonFlight` (`waiters` in `static/git-panel.js`), `InFlightRender` /
  `joinInFlightRender` (`consumers` in `builtin_plugins/markdown/rendered.js`), and
  `createComparisonKeep` (`askers` in `builtin_plugins/github/comparison-prefetch.js`)
  count active consumers and invoke `AbortController.abort()` only when the last
  consumer detaches. By contrast, `createRenderedKeep`
  (`builtin_plugins/diff/rendered-keep.js`) keeps a shared `Promise` in `pending` where
  each waiter’s `AbortSignal` rejects only that waiter’s wrapper without aborting the
  underlying `load()`.
- **Zero-gap synchronous cache handoff:** A settling flight writes its payload into the
  kept map synchronously before deleting its key from the in-flight map (or keeps its
  settled promise in `pending` until deferred JSON sizing finishes, as
  `createComparisonKeep` does), so a click landing on the same tick never observes a
  simultaneous miss in both maps.
- **Claim and generation guards:** Every preview commit checks its `navigation.js` claim
  (`claimPreview`), and every client cache carries a monotonic `generation` counter
  incremented on clear or pin switch so an in-flight response started before an
  invalidation can never repopulate the cache afterward.

## Unified Invalidation Matrix

| Invalidation Event | Tier 1 (Browser DOM and JS) | Tier 2 (HTTP Wire) | Tier 3 (Server RAM) | Tiers 4–5 (Disk and Stores) |
| --- | --- | --- | --- | --- |
| **Filesystem edit (`fs.change`, `catalog.change`, `file.changed`)** | `markFilesDirty` splits `revalidateFile` vs `rerenderRequired`; `fileNeedsRevalidate` marks paths; `subtreeCache` and `known-file-catalog` patch affected entries; Markdown `renderCaches` drops edited path | Next read sends `If-None-Match`; unchanged bytes return `304`, changed bytes return `200` with new ETag | `InventoryRuntime` calls `projections.invalidate_path(path)` (deleting from `_PARSE_CACHE` and `_AGENT_CHARTS_CACHE`); engine version advances so rollup/catalog ETags move; `nodes_route` and KPress miss on new fingerprint | Unaffected (plain folders touch no core cache; plugin-private caches miss on new content fingerprint) |
| **SSE overflow or gap (`fs.resync_required`)** | Clears `known-file-catalog`, keeps `fileStore` baseline, drops connection file watches, reconnects for `fs.snapshot`, refetches `/api/catalog` | `/api/catalog` reconnect sends `If-None-Match` (`304` when catalog unchanged) | Bus detaches slow queue cleanly; no server cache reset needed | Unaffected |
| **Git `HEAD` or ref move** | `HEAD_WATCH_PATH` notifies ref selector; history session `409 history_stale` clears `git-panel.js` comparison and detail caches; `counterpartPages` revalidates on revision change | New `ref_state` yields new ETag on `/api/git/*` | `ref_state` stat stamp invalidates `GIT_ANSWERS` and history scopes immediately; `PulseIndexService` splices `old_tip..new_tip` or rebuilds cold | Store refs update under `fetch.lock`; immutable commit OIDs and `change-sizes/` stay valid |
| **Source-pin switch (`metabrowser:pin-changed`)** | `MetabrowserSurfaceStore` evicts mismatched pinned surfaces; `mb.objects` calls `invalidateScope("revision")`; file, Markdown, and Git panel keeps clear | `SourcePinGuard` rejects stale-pin `/api` calls with `409 pin_changed`; new pin yields new scoped ETags | Revision-scoped caches miss naturally on new commit OID | Bare store serves any commit already fetched |
| **Trust-mode or remote-image toggle** | Full page reload under updated `METABROWSER_SETTINGS`; `MetabrowserSurfaceStore` validator compares trust profile | `_raw_identity` and KPress ETags fold in trust profile and sandbox policy; non-raster `/raw` is always `no-cache` | KPress render caches key by trust profile and image-blocking flag | Unaffected |
| **Theme or font epoch change** | Retained surfaces store `themeEpoch` and `fontEpoch`; `resume(ctx)` reconciles changed epochs in place | Unaffected (CSS and font tokens resolve client-side) | Unaffected | Unaffected |
| **Manual Refresh or Reset saved GitHub data (`mb.savedGitHubData`)** | `refresh-plan.js` refreshes active surfaces first; `createSavedDataReset` (`static/plugin-sdk-views.js`) posts `POST /api/plugin/github/cache-clear`, calls `store.restartProjections(SAVED_GITHUB_PROJECTIONS)`, and notifies subscribers (`app.js` evicts inactive `pulls`, `issues`, and `folder` surfaces and marks active ones dirty; `pull-page.js`, `stack-page.js`, `pulls-panel.js`, `issue-page.js`, `issues-panel.js`, and folder GitHub panels reset local state and re-read); immutable document keeps (`documentComparisons`, `documentPullSizes`, `guideReads`, `sharedRenderedTextCache`, `documentRendered`) do not subscribe and age out by LRU bounds | Fresh conditional reads revalidate against updated server state | `POST /api/plugin/github/cache-clear` runs `_clear_process_caches` (`builtin_plugins/github/pull_record.py`), clearing source-scoped GitHub process memos (`_WARM_OVERLAY`, `_ACTIVITY_MEMO`, `_CATALOG_PROBE_CACHE`, `_RELEASES_MEMO`, `_RELEASES_PROBE_CACHE`, and companion store memos) | `cache-clear` empties only the build’s own `provider/<format-id>/` store and records `format.json`; `repos/<store-key>/` Git stores and diff/size banks stay intact |
| **Served root swap (`paths_safe.register_root_callback`)** | Separate server process per root (or test root swap) | Every ETag scopes to the served root | Fires every registered `register_root_callback`, clearing KPress, structured, projection, tree, Git, local-folder diff, and GitHub memos | Unaffected (disk entries are keyed by source slug or store key) |

## Cache Best Practices and Non-Negotiable Invariants

1. **Key alignment between prefetch and read (`prefetch === read`):** Every prefetch and
   its user-click read must construct the exact same cache key—matching canonical path,
   query parameters, envelope ETag, trust mode, and source pin.
   Any drift surfaces as `MISSED_PREFETCH` in
   `explorations/performance-loop/click-audit.mjs` or duplicate subject-matching
   requests in `transitions.mjs`.
2. **Zero-gap synchronous handoff:** Write a completed result into the cache map
   synchronously before deleting its entry from the in-flight map (or retain the settled
   promise in `pending` until deferred sizing completes) so a click arriving on the
   handoff boundary never triggers a duplicate fetch.
3. **Ref-counted client single-flight and shielded server single-flight:** A cancelled
   prefetch or disconnecting HTTP tab must decrement only its own wait, never aborting
   shared work while another consumer awaits the same key (`SharedComparisonFlight`,
   `InFlightRender`, `createComparisonKeep`, `asyncio.shield`, and `asyncio.wait`).
4. **Never cache transient refusals or permanent negative answers without a clear
   path:** `ComparisonCache`, `createComparisonKeep`, and `createRenderedKeep` never
   keep refusals so retries and background fetches can succeed; bounded negative memos
   (such as `commit_not_found`, `render_deadline`, or `commit_attributions` `absent`
   rows) must carry explicit TTLs or Refresh/fetch invalidation.
5. **Single HTTP validator authority:** Build every ETag exclusively through
   `http_caching.build_scoped_etag`, folding in `BUILD_TAG` and the root or store scope
   (`tests/test_http_caching.py::test_no_module_builds_its_own_validator`). Never serve
   an `immutable` header on a response whose headers or body can change across trust
   profiles or edits.
6. **Zero side effects on `GET` and zero cache initialization on plain folders:**
   GitHub-backed `GET` routes read only memory and disk caches without running `gh`
   (`tests/test_github_drawn_from_disk.py`, outside one-time provider-store birth), and
   browsing a plain local folder never resolves or initializes `METABROWSER_CACHE_DIR`
   (`tests/test_cache_layout.py::test_local_browsing_in_process_never_calls_the_application_cache`).
7. **Respect concurrency, WAL, and fork boundaries:** Keep blocking work off the asyncio
   event loop, never hold `flock` across network I/O or around SQLite WAL, protect
   worker-thread RAM maps with explicit locks, use FD-free
   `PrivateDirectory.verify_entry` beside live SQLite connections, and clear inherited
   pools in `os.register_at_fork(after_in_child=...)`.
8. **Unconditional weight re-measurement and throw-safe `trim()` on surface suspend:**
   `MetabrowserSurfaceStore` calls `refreshEntryWeightFull` on every `suspendEntry()`
   and invokes bounded, throw-safe `trim()` before evicting heavy composite surfaces so
   asynchronous post-mount DOM growth never outruns `DEFAULT_BUDGETS`.
9. **Complete `register_root_callback` cleanup:** Every process-level cache whose
   entries depend on the served root must register its reset function via
   `paths_safe.register_root_callback` so root swaps leave zero leaked memory or
   cross-root entries.
10. **Values live in code:** Define every cache ceiling, budget, and timeout once beside
    the measurement that set it in source code, and cite the constant name and module in
    documentation instead of repeating unpinned numeric values.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
