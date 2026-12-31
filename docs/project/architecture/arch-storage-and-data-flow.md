# Storage, Caching, Schemas, and Data Flow

**Status:** Implemented.
This document maps every persistent, cached, and volatile store Metabrowser owns—its
directory root, file format, database schema, entity relationships, end-to-end data
flows, concurrency rules, and rebuildability contract—and distinguishes first-principles
design invariants from historical or evolutionary boundaries.

Subsystem details stay in their owning documents:
[Caching and Prefetching Architecture](../../arch-caching.md) synthesizes all five
caching tiers, prefetching schemes, and invalidation rules across browser and server;
[SQLite Architecture](arch-sqlite.md) defines the taxonomy of external read-only SQLite
readers and internal `LOCAL_SQLITE_POOL` WAL caches, separate-database rules, schema
admission, `DirLock` recovery, and network-filesystem safety;
[Repository Stores and Cache Layout](arch-repository-stores.md) covers layout
migrations, store keys, SoftSchema records, and the lock hierarchy;
[Mirror Acquisition and Refresh](arch-mirror-acquisition-and-refresh.md) covers cloning
and remote fetches; [GitHub Plugin Architecture](arch-plugin-github.md) covers `gh`
budgeting, lanes, operational status, and pull-request refresh jobs;
[Recent Targets](arch-recent-targets.md) covers Open Recent; and [Git](arch-git.md)
covers the Git process boundary and change sizes.

## Storage Taxonomy and Non-Overlap

Metabrowser separates state by **authority, durability, and rebuildability** across four
filesystem roots plus two volatile tiers (process RAM and browser host-only cookies).
`application_cache`, `configuration_directory`, and `state_directory` in
`src/metabrowser/home.py` resolve the three XDG roots (see
[Storage locations](../../reference-cli.md#storage-locations)), and
`validate_storage_separation` refuses overlapping cache and configuration paths—through
symlinked ancestors included—so deleting the cache can never erase user configuration.

```mermaid
flowchart LR
    subgraph ConfigRoot["1. Configuration Root (User-Owned)"]
        CFG["~/.config/metabrowser/\n(METABROWSER_CONFIG_DIR)"]
        CFG_YML["config.yml\n(operator settings)"]
        REC_YML["recent-targets.yml\n(Open Recent)"]
        CFG --> CFG_YML
        CFG --> REC_YML
    end

    subgraph StateRoot["2. State Root (Diagnostic Logs)"]
        ST["~/.local/state/metabrowser/\n(METABROWSER_STATE_DIR)"]
        EVL["events/*.jsonl\n(structured span event logs)"]
        ST --> EVL
    end

    subgraph CacheRoot["3. Application Cache Root (Disposable, f04)"]
        CA["~/.cache/metabrowser/\n(METABROWSER_CACHE_DIR)"]
        LAY["layout.yml, CACHEDIR.TAG, locks/"]
        SRC["sources/&lt;slug&gt;/\n(repo identity and GitHub WAL/blobs)"]
        REP["repos/&lt;store-key&gt;/\n(bare Git store and diff/size banks)"]
        PLG["plugins/&lt;name&gt;/\n(softschema, agents, pdf caches)"]
        CA --> LAY
        CA --> SRC
        CA --> REP
        CA --> PLG
    end

    subgraph Volatile["4. Ephemeral and Volatile Tiers"]
        TMP["$TMPDIR private copy\n(read-only dirty WAL fallback)"]
        RAM["Server Process RAM\n(warm SQLite overlay, PulseIndexService,\nFileAgesService, route_memo, gh_budget)"]
        COOKIE["Browser Host-Only Cookies\n(UI preferences across localhost ports)"]
    end
```

### Authority and Rebuildability Matrix

| Storage Tier | Location | User-Authored | Rebuildable | Rebuild Source | Touched on Plain Local Folder |
| --- | --- | --- | --- | --- | --- |
| Operator configuration | `~/.config/metabrowser/config.yml` | Yes | No | User edits or `metab --settings` | Read-only through bounded `config_file.py`; never creates or repairs |
| Recent targets | `~/.config/metabrowser/recent-targets.yml` | Yes (history) | No (clearing resets menu) | Recorded on interactive opens | One atomic write on interactive opens (`serve_records`) |
| Structured event log | `~/.local/state/metabrowser/events/` | No | Disposable | Runtime spans | When event logging is enabled |
| Repository cache records and mirrors | `~/.cache/metabrowser/{sources,repos}/` | No | Yes | Git remote (`origin`) | Never (`test_local_browsing_in_process_never_calls_the_application_cache`) |
| GitHub SQLite WAL catalog | `sources/<slug>/provider/<format-id>/catalog.sqlite3` | No | Yes (network) | GitHub GraphQL and REST via `gh` | Never (GitHub checkouts and mirrors only) |
| GitHub Tier 2 blobs | `sources/<slug>/provider/<format-id>/blobs/<h[:2]>/<h>.json` | No | Yes (network) | GitHub REST and GraphQL via `gh` | Never |
| Store diff and change-size banks | `repos/<store-key>/{change-sizes,github-pull-manifests}/` | No | Yes (local Git) | Local bare `repository.git` | Never (mirrors and attached stores only) |
| Plugin-private caches | `plugins/{softschema,agents,pdf}/` | No | Yes (local files) | Served local files on disk | Only when that plugin opens a matching path |
| Server RAM caches | Process heap | No | Yes (instant) | Local Git and SQLite | Yes, bounded per process |
| Browser preferences | Host-only HTTP cookies | Preferences | Defaults | User controls | Yes, shared across local ports |

Browsing an ordinary local folder never resolves, initializes, or imports the cache
contracts: the server loads only `cache/routes.py` at startup, and
`tests/test_user_settings.py` alongside
`test_local_browsing_in_process_never_calls_the_application_cache` hold that boundary.

## Physical On-Disk Layout and File Formats

Every path inside the cache root is spelled through `src/metabrowser/cache/paths.py`,
and every owner-only directory (`PRIVATE_DIRECTORY_MODE`) and file (`PRIVATE_FILE_MODE`)
is created and verified through `src/metabrowser/home.py` so no other local principal
can read or redirect private repository content (see
[Owner-Only Storage](arch-repository-stores.md#owner-only-storage) and
[Threat Model](arch-threat-model.md)).

```text
~/.config/metabrowser/
├── config.yml                                   SoftSchema permissive YAML
├── recent-targets.yml                           PyYAML BaseLoader (FORMAT in recent_targets.py: mf01)
└── recent-targets.lock                          BSD flock for concurrent writers

~/.local/state/metabrowser/
└── events/                                      EVENTS_DIRECTORY in event_log.py
    └── events-<UTC start>-p<pid>-<segment>.jsonl  O_APPEND NDJSON spans, rolled and pruned

~/.cache/metabrowser/                            (layout format f04)
├── CACHEDIR.TAG                                 Backup-exclusion marker
├── layout.yml                                   SoftSchema enforced YAML (CacheLayout/v1)
├── locks/                                       Stable lock files (never renamed)
│   ├── use.lock                                 Shared/exclusive cache-use lease (flock, CACHE_USE_LOCK_PATH)
│   ├── home.lock                                Rank 1: layout migration and global enum
│   ├── sources/<slug>.lock                      Rank 2: source-alias lock
│   ├── sources/<digest>.acquire.lock            Side lock: cold-miss acquisition
│   ├── stores/<store-key>.lock                  Rank 3: repository-store lock
│   ├── stores/<store-key>.fetch.lock            Side lock: inherited by git fetch children
│   ├── staging/<entry>.lock                     Side lock: staging liveness
│   └── providers/                               Provider locks
├── staging/<entry>/                             In-flight clones before atomic publish
├── sources/<slug>/                              One per normalized repository address
│   ├── source.yml                               SoftSchema enforced YAML (RepositorySource/v2)
│   ├── state.yml                                SoftSchema enforced YAML (RepositorySourceState/v1)
│   ├── store-alias.yml                          SoftSchema enforced YAML (RepositoryStoreAlias/v1)
│   ├── provider/<format-id>/                    This version's GitHub provider store (one per provider format)
│   │   ├── catalog.sqlite3                      SQLite WAL database (CATALOG_SCHEMA)
│   │   ├── catalog.sqlite3-wal                  WAL write-ahead journal (when active)
│   │   ├── catalog.sqlite3-shm                  WAL shared-memory index (when active)
│   │   ├── .maintenance.lock/owner.json         Atomic mkdir DirLock (VACUUM, clear, replace, birth)
│   │   ├── format.json                          The record that Reset emptied the store (StoreBirth)
│   │   └── blobs/                               Model 3 content-addressed Tier 2 store
│   │       ├── .tmp/<uuid>.tmp                  Step 1 lock-free staging
│   │       ├── .trash/                          Grace-period orphan sweep staging
│   │       └── <h[0:2]>/<sha256>.json           Sharded immutable private JSON blobs
│   └── pulls/                                   The same data as versions before provider stores keep it (only read)
├── repos/<store-key>/                           One per Git object database
│   ├── repository.git/                          Worktree-free bare Git store (gc.auto=0)
│   │   ├── refs/remotes/origin/*                Origin branches
│   │   ├── refs/tags/*                          Origin tags
│   │   ├── refs/pull/<n>/head                   Fetched pull-request heads
│   │   └── objects/info/alternates              Present only on overlay stores
│   ├── store.yml                                SoftSchema enforced YAML (RepositoryStore/v1)
│   ├── state.yml                                SoftSchema enforced YAML (RepositoryStoreState/v1)
│   ├── change-sizes/<oid[0:2]>.json             Sharded JSON bank of measured commit sizes
│   ├── github-pull-manifests/
│   │   ├── pull-<n>.json                        Prepared File Diff Format PR manifests
│   │   └── stack-<n>.json                       Prepared File Diff Format stack manifests
│   └── github-pull-manifest-<slot>.epoch        Direct-mapped corruption-invalidation epochs
└── plugins/                                     Plugin-private caches (never enumerated by core)
    ├── softschema/<sha256>.sqlite               Single-row WAL SQLite collection cache
    ├── agents/<agent>-<homehash>/<key>.json     Content-keyed atomic JSON session summaries
    └── pdf/previews/<key>.png                   Content-keyed LRU first-page PNG previews
```

### File Formats and Bounds

| Format | Files | Validation and Bounds | Rationale |
| --- | --- | --- | --- |
| SoftSchema enforced YAML | `layout.yml`, `source.yml`, `store.yml`, `store-alias.yml`, `state.yml` | Draft 2020-12 schemas and Pydantic models (`cache/contracts.py`, bounded by `MAX_RECORD_BYTES` in `cache/atomic.py`, checked by `devtools/check_artifact_contracts.py`) | Small structural records stay human-readable while refusing drift; caller selects the contract by path so cached data cannot pick its own schema. |
| SoftSchema permissive YAML | `config.yml` | Portable-YAML fast reader in `config_file.py` bounded by `CONFIG_MAX_BYTES`, falling back to SoftSchema | User-editable, preserves comments and unknown future keys, and keeps folder opens independent of the cache package. |
| Plain PyYAML (`BaseLoader`) | `recent-targets.yml` | String-only validation in `recent_targets.py` | Avoids importing SoftSchema or the cache package during local folder startup while keeping the file readable. |
| SQLite WAL | `catalog.sqlite3`, `plugins/softschema/<hash>.sqlite` | Opened exclusively through `LOCAL_SQLITE_POOL` (`cache/local_sqlite.py`); `catalog.sqlite3` adds exact `sqlite_schema` admission pinned by `tests/test_github_pull_list.py` | Sub-millisecond indexed range, author, branch, and FTS5 queries across large pull-request histories, multi-process concurrency without `flock`, and zero-side-effect read-only `GET`. |
| Content-addressed sharded JSON | `provider/<format-id>/blobs/<h[:2]>/<h>.json` | Model 3 `ProviderBlobStore` (`cache/provider_blobs.py`) with SHA-256 verification and Pydantic decoding on read | Keeps large detail payloads (`pull_record`, `pull_files`, `pull_checks`, `pull_core`, `pull_timeline`, `repo_stacks`, `repo_labels`, `repo_releases`, and `release-notes`) out of SQLite B-tree pages so hot list and search queries stay compact in page cache. |
| Direct atomic JSON and PNG | `change-sizes/`, `github-pull-manifests/`, `agents/`, `pdf/previews/` | Self-validating key and byte bounds (`MAX_BANK_FILE_BYTES` in `git/change_size.py`, `MAX_ENTRY_BYTES` in `builtin_plugins/agents/store.py`, `AREA_MAX_BYTES` and `AREA_MAX_ENTRIES` in `builtin_plugins/pdf/preview_store.py`) | Independent derived caches keyed by immutable content or commit hashes; an unreadable or older-format file is simply a cache miss. |
| Append-only NDJSON | `events/events-*.jsonl` | Schema version in `event_log.py`, bounded by `MAX_FILE_BYTES`, `MAX_TOTAL_BYTES`, and `MAX_LINE_BYTES` | Low-overhead `O_APPEND` writes across concurrent servers with shared rolling directory bounds. |

## Entity Relationships and SQLite Schemas

`sources/` and `repos/` are deliberately separate trees: a **source** represents a
normalized repository address and its provider metadata, whereas a **repo** represents
Metabrowser’s own bare Git object database.
A GitHub repository opened as a local checkout creates a `sources/<slug>/` entry (with a
provider store’s `catalog.sqlite3` and `blobs/`) without needing a `repos/<store-key>/`
mirror until a comparison requests one.

```mermaid
erDiagram
    SOURCE_DIR ||--o| STORE_ALIAS : "store-alias.yml (optional for checkouts)"
    STORE_ALIAS }o--|| REPO_STORE : "references store_key"
    REPO_STORE ||--|| BARE_GIT : "repository.git/"
    REPO_STORE ||--o{ CHANGE_SIZE_BANK : "change-sizes/&lt;xx&gt;.json"
    REPO_STORE ||--o{ PULL_MANIFEST : "github-pull-manifests/{pull,stack}-&lt;n&gt;.json"

    SOURCE_DIR ||--o{ CATALOG_DB : "provider/&lt;format-id&gt;/catalog.sqlite3 (WAL)"
    CATALOG_DB ||--o| CHECKPOINT : "at most 1 row (id=1)"
    CATALOG_DB ||--o{ PULLS : "number PK"
    PULLS ||--|| PULLS_FTS : "external-content FTS5 (rowid=number)"
    CATALOG_DB ||--o{ PULL_STATUS : "number PK (decoupled)"
    CATALOG_DB ||--o{ PULL_OPS : "(kind, number) PK"
    CATALOG_DB ||--o{ REPO_OPS : "key PK"
    CATALOG_DB ||--o{ REPO_METADATA : "reader PK"
    CATALOG_DB ||--o{ COMMIT_ATTRIBUTIONS : "(reader, oid) PK"
    CATALOG_DB ||--o{ CONTRIBUTOR_PROFILES : "(reader, login) PK"
    CATALOG_DB ||--o{ BLOB_META : "(kind, entity_key) PK"
    BLOB_META }o--|| BLOB_FILE : "blob_sha256 -> blobs/&lt;h[:2]&gt;/&lt;h&gt;.json"
```

### Provider Stores

A source holds one provider store for each **provider format**, at
`sources/<slug>/provider/<format-id>/` (`source_pulls_directory` in `cache/paths.py`).
The format id names every shape a build persists for a repository: the catalog’s tables,
the versions it declares, the version of every payload kept beside it, and a digest of
the shape of every model the store keeps (`format_inputs` in
`src/metabrowser/builtin_plugins/github/provider_format.py`). Two builds share a store
exactly when they agree on all of it.

- **A build opens its own store only.** What another version keeps for the repository is
  in another directory, so it is never refused as a newer release’s, upgraded, or
  replaced, and it is no finding of `metab doctor` or `metab cache list`.
  `tests/test_github_provider_store.py` runs two builds of different formats on one
  repository at once and compares every other store by inode, modification time, and
  bytes; `cli-github-pulls-other-stores.txt` shows the same through `metab api`.
- **Every input of the id is a literal this repository spells.** Nothing a dependency
  renders is hashed, so an upgrade of Pydantic cannot move a build to another store.
  The tables and versions are read from the running code, so a working tree with an
  edited schema gets a store of its own.
  The shape of the models is one committed line, `PROVIDER_SHAPES`, which
  `tests/test_github_provider_shapes.py` holds to the models as they are: a changed
  field, type, constraint, default, or validator of any model the store keeps fails it
  with the line to paste, and `tests/golden/github-provider-shapes.txt` shows a review
  what changed.
- **A new store is born from the one before it.** The first read or write of a store
  that has never held anything copies the best catalog another version keeps for the
  repository, with the write-ahead log or journal its owner left beside it, brings the
  private copy to this build’s schema, and copies the payloads observed most recently
  beside it (`ensure_born` in
  `src/metabrowser/builtin_plugins/github/provider_seed.py`). The rows are there with or
  without a network, at the age they were fetched, and the other version’s files are
  only read. A query of a field that version did not read is answered as not known until
  the list has been read again ([The Catalog](arch-plugin-github.md#the-catalog)). A
  carry never runs on the event loop or from a check of the cache.
  `tests/test_github_provider_seed.py` holds it to that, and
  `cli-github-pulls-carried.txt` shows a first read offline through `metab api`.
- **Until a store can be born, reads answer from the one before it.** In a cache this
  process cannot write, on a disk with no room for the copy, and while another process
  holds the store’s lock, a read answers from the best earlier catalog where it stands,
  as the version before did, and writes nothing (`stand_in` in `provider_seed.py`). Only
  the catalog stands in: a page that reads a payload reads as not cached until the store
  is born. A refresh in that time ends `cache_unwritable` before it asks GitHub for a
  page of the list. `cli-github-pulls-read-where-kept.txt` shows a cache that refuses
  writes through `metab api`.
- **A catalog in use is not an empty one.** A catalog that could not be read in the time
  a read waits, because its owner was writing it or another thread of the process was at
  it, says nothing of what it holds.
  The lists of pull requests and of issues say so and are read again, and start no first
  read of a list the cache may hold (`CatalogBusyError` in `catalog_wait.py`;
  `cli-github-pulls-in-use.txt`). Most jobs that an ask started without having read it
  decide again on what it holds before they ask GitHub (`decide_again` there).
  A refresh that waited for such a use, or for a close of the catalog’s connections,
  ends `cache_unwritable` with advice to retry, and names no command that clears the
  cache. Only what ends by itself counts as a use: a store that a write has to recover
  first reads as empty, so that a refresh is due, whose write recovers it.
- **A store is born once.** `POST cache-clear` empties the build’s own store and nothing
  beside it, and records in the store’s `format.json` that it did, so nothing is carried
  into the store afterward.
  A list fetched before the latest Reset any store of the source records is carried into
  no store, so what a reader cleared stays cleared in a later version too.
  A Reset does not cross to a store that is already born: each version clears its own.
- **`sources/<slug>/pulls/` belongs to the versions before provider stores**, which keep
  the same data there for every version at once.
  This version never creates, writes, or removes anything in it
  (`legacy_pulls_directory`), and reads it only to carry what it holds; it goes when the
  whole source is removed, as another format’s store does.
- **One spelling.** `PROVIDER_STORES` in `cache/paths.py` is the only place the
  directory is named, and `tests/test_provider_store_paths.py` fails a module or a test
  that spells a provider path itself.
- **Every version is an input.** `tests/test_github_provider_format.py` reads each
  module of the plugin and fails, naming it, for a version constant or a model’s version
  field that the id does not cover.

A lease for each format, an inventory of the formats a source holds, collecting the
stores no installed version uses, and carrying the payloads a birth leaves behind are
planned in
[cache format isolation and seamless refetch](../specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md),
which also lists
[what an upgrade still loses](../specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md#what-an-upgrade-still-loses).
Until stores are collected, each format that opened a source keeps its own there.

### GitHub Provider Database (`catalog.sqlite3`)

The exact DDL tuples live in `_SCHEMA` (and `_EXPECTED_SCHEMAS`, versioned by
`CATALOG_SCHEMA` as `PRAGMA user_version`) in
`src/metabrowser/builtin_plugins/github/pull_catalog.py` and `BLOB_META_SCHEMA` in
`src/metabrowser/cache/provider_blobs.py`, pinned by `tests/test_github_pull_list.py`:

| Table | Primary Key | Secondary Indexes | Moves `checkpoint.revision` | Role |
| --- | --- | --- | --- | --- |
| `checkpoint` | `id=1` | None | Owns revision | `CatalogState` JSON: source, `repository_id`, `reader`, `epoch`, `revision`, per-filter totals, cursors, coverage, backfill completion flags, and the projection its pages are read under. |
| `pulls` | `number` | `pulls_updated_number`, `pulls_state_updated_number`, `pulls_head_repo_number`, `pulls_author_number` | Yes (atomic with `checkpoint`) | One row per pull request: indexed scalar columns (`state`, `updated_at`, `title`, `author`, `head_repository`, `head_ref`, `draft`, `merged_at`) and summary JSON `body`. Serves list windows, `ref_pulls` branch lookups, and per-author queries. |
| `pulls_fts` | `rowid = pulls.number` | External-content FTS5 (`title`, `author`, `head_ref`, `unicode61`) | Maintained inside `_commit` (zero triggers) | Fast Quick Search while remaining compatible with `SQLITE_DBCONFIG_DEFENSIVE` and `PRAGMA trusted_schema = OFF`. |
| `pull_status` | `number` | None | No (decoupled) | Newest operational merge-readiness observation per pull request (`head`, `observed_at`, `PullStatus` JSON), decoupled so finishing CI checks never churn list generations or Conversation views. |
| `pull_ops` | `(kind, number)` | None | No | Consolidated per-PR small operational rows (`record_refresh`, `record_timing`, `files_refresh`, `status_refresh`, `check_probes`, `pull_snapshots`, `stack_snapshots`). |
| `repo_ops` | `key` | None | No | Consolidated per-repository small operational and snapshot rows (`cores_refresh`, `list_refresh:<filter>`, `catalog_timing`, `catalog_vacuum`, `statuses_scan`, `contributors_refresh*`, `repo_activity:<reader>`, `repo_releases:<reader>`, and future non-relational per-repo snapshots). |
| `blob_meta` | `(kind, entity_key)` | `blob_meta_sha(blob_sha256)` | No | Pointer and CAS index into `blobs/<h[:2]>/<h>.json` (`revision`, `blob_sha256`, `byte_size`, `reader`, `observed_at`, `meta_json`). The secondary index supports constant-time reference counting before post-commit blob deletion. |
| `repo_metadata` | `reader` | None | No | Per-reader repository standing snapshot (stars, forks, watchers, visibility, license, topics, open issue and PR counts, default-branch CI, recent releases). |
| `commit_attributions` | `(reader, oid)` | `commit_attributions_reader_login(reader, login NOCASE)` | No | Immutable commit-OID-to-GitHub-login mappings storing SHA-256 `email_hash` rather than raw personal emails, and the short-lived `absent` answer for a commit GitHub does not have. |
| `contributor_profiles` | `(reader, login NOCASE)` | None | No | TTL-cached GitHub contributor profiles and negative-cache tombstones. |

### Tier 2 `ProviderBlobStore` Kinds

`ProviderBlobStore` (`cache/provider_blobs.py`) stores larger JSON payloads outside
SQLite, indexed by `(kind, entity_key)` in `blob_meta`:

| Blob Kind (`blob_meta.kind`) | `entity_key` | Contents | Owning Module |
| --- | --- | --- | --- |
| `pull_record` | `<pr_number>` | Full PR description, issue comments, reviews, and review comments | `pull_record.py` |
| `pull_files` | `<pr_number>` | Changed-file manifest and line stats | `pull_list.py` |
| `pull_checks` | `<pr_number>` | Detailed check runs and commit statuses, committed atomically against `pull_status` | `pull_status_store.py` |
| `pull_core` | `<pr_number>` | Lightweight PR core preview | `pull_core_cache.py` |
| `pull_timeline` | `<pr_number>` | Conversation timeline events | `pull_timeline.py` |
| `repo_stacks` | `stacks` | Detected pull-request stack graph | `pull_stacks.py` |
| `repo_labels` | `labels` | Repository label catalog and colors | `pull_labels.py` |
| `repo_releases` | `<reader>` | Paginated GitHub release pages and per-page conditional ETags (`REPO_RELEASES_BLOB_KIND`) | `releases.py` |
| `release-notes` | `<reader>:release-<safe_id>` | Oversized release notes spilled from `repo_metadata` and `releases` (`RELEASE_NOTES_BLOB_KIND`), owner-tracked in `meta_json` | `repo_metadata.py`, `releases.py` |

### SoftSchema Collection Database

`builtin_plugins/softschema/indexer.py` owns Metabrowser’s only other SQLite database,
`plugins/softschema/<sha256>.sqlite`, opened through `LOCAL_SQLITE_POOL` with one table
(`snapshot(id INTEGER PRIMARY KEY, contents TEXT, generation TEXT)` holding a single row
bounded by `_SNAPSHOT_VALUE_MAX_BYTES`). Because `_FORMAT`, `version("softschema")`,
`served_root`, and `root` are hashed into the filename, schema changes never need
migrations: a new format or library version starts a fresh file and rescans local files
on disk. See
[SQLite Architecture](arch-sqlite.md#8-format-isolation-and-softschema-parity-status)
for why this database stays separate from `catalog.sqlite3` and for its planned
`LOCAL_SQLITE_POOL` operational parity work.

## End-to-End Data Flows

### Cache-First Offline `GET` and Async `POST` Refresh

Every GitHub-backed route enforces a hard split
(`tests/test_github_drawn_from_disk.py`): `GET` reads only memory and disk caches with
zero filesystem side effects and never invokes `gh`, while same-origin `POST` starts or
joins a single-flight background job behind `RefreshCoordinator`, `gh_budget.py`, and
`gh_lanes.py`. The one write a `GET` makes is the birth of its build’s provider store:
the first read of a store that has never held anything carries what another version kept
into it, once, on a worker thread ([Provider Stores](#provider-stores)).

```mermaid
sequenceDiagram
    participant UI as Browser (mb.objects projection)
    participant API as Starlette Server
    participant RAM as Warm RAM Overlay
    participant DB as catalog.sqlite3 (WAL)
    participant BLOB as blobs/<h[:2]>/<h>.json
    participant JOB as RefreshCoordinator and gh_budget
    participant GH as GitHub API (gh subprocess)

    UI->>API: GET /api/plugin/github/... (If-None-Match)
    API->>RAM: Check (home_dev, home_ino, slug, cache_use_epoch, epoch, rev, query_tag)
    alt Warm RAM hit and ETag matches
        API-->>UI: 304 Not Modified
    else Offline cache read (4-case RO WAL matrix)
        API->>DB: Read row or blob_meta (zero -wal/-shm creation)
        opt Tier 2 blob referenced
            API->>BLOB: Read 0600 file and verify SHA-256
        end
        API-->>UI: 200 JSON (cached state, freshness, scoped ETag)
    end

    opt Cold, stale, or manual Refresh
        UI->>API: POST /api/plugin/github/...-refresh (same-origin)
        API->>JOB: Start or join single-flight job
        API-->>UI: 202 Accepted
        JOB->>GH: gh api (If-None-Match) / gh api graphql (budgeted lane)
        alt 304 Not Modified
            GH-->>JOB: 304 (0 rate-limit points)
            JOB->>DB: BEGIN IMMEDIATE -> update stamp only (revision unchanged)
        else 200 New Data
            GH-->>JOB: JSON response
            opt Tier 2 blob write (Model 3 Step 1, lock-free)
                JOB->>BLOB: Write .tmp -> fsync -> no-replace rename (+ ABA utimensat)
            end
            JOB->>DB: Step 2: BEGIN IMMEDIATE -> CAS check + upsert tables/blob_meta -> COMMIT
            opt Replaced blob unreferenced (Step 3, best-effort)
                JOB->>BLOB: Unlink unreferenced old sha256
            end
        end
        UI->>API: Re-GET after refresh -> patch DOM in place (preserving scroll and img nodes)
    end
```

### Local Git Analytics (In-Memory, Zero Disk Cache on Local Folders)

Local Git analytics (`/api/git/pulse`, `/api/git/contributors`, `/api/git/contributor`,
and file ages) stay strictly in server RAM keyed by
`(location.identity, ref_state, scope)` so opening a local Git checkout never writes to
`~/.cache/metabrowser`:

```mermaid
flowchart TD
    REQ["HTTP GET /api/git/pulse or /api/git/contributors"] --> PIN["Resolve Location and ref_state"]
    PIN --> MEMO["In-memory git/route_memo.py\nkeyed by (location.identity, ref_state, params)"]
    MEMO -- hit --> ETAG["http_caching.build_scoped_etag -> 304 or 200 JSON"]
    MEMO -- miss --> SVC["PulseIndexService (single-flight background)\nfast-forward old_tip..new_tip splicing"]
    SVC --> GIT["git/process.py (_STORE_READ_COMMANDS,\nGIT_DISABLE_MAILMAP_ARGS)"]
    GIT --> MEMO
```

### Mirror Acquisition and Visibility Commit

When opening a repository from a remote URL, acquisition stages into `staging/<entry>/`
without holding any hierarchy lock during network I/O (`require_no_hierarchy_locks`),
then holds `source_alias_lock` followed by `repository_store_lock` across the no-replace
publish into `repos/<store-key>/` and the write of `sources/<slug>/store-alias.yml` (the
single visibility commit, verified by `tests/test_cache_publish.py`). Subsequent fetches
hold `locks/stores/<store-key>.fetch.lock`, whose descriptor is inherited by `git fetch`
children; `gc.auto=0` keeps previously observed commits readable under the shared
`locks/use.lock` lease.

## Concurrency and Locking Architecture

Multiple `metab` servers (for example, multiple macOS app windows or CLI tabs) share one
`~/.cache/metabrowser` concurrently.
Metabrowser separates locking into **two disjoint layers** so core Git store acquisition
never contends with SQLite provider reads or writes
(`tests/test_repository_cache_contract_fixtures.py`, `tests/test_cache_atomic.py`):

```mermaid
flowchart TB
    subgraph CoreLocks["Layer 1: Core Git Stores and Layout (Kernel BSD flock)"]
        direction LR
        R1["Rank 1: home.lock\n(layout migration)"] --> R2["Rank 2: source_alias_lock\n(attach store to source)"] --> R3["Rank 3: repository_store_lock\n(store metadata)"]
        SL["Non-blocking side locks:\nacquire.lock, staging.lock, fetch.lock"]
        UL["Cache-use lease: locks/use.lock\n(shared while serving, exclusive during cleanup)"]
    end

    subgraph SqlitePool["Layer 2: Local SQLite WAL and Model 3 Blobs (Zero flock)"]
        direction TB
        POOL["LocalSqlitePool:\nat most 1 writer and 1 reader per DB per process"]
        WR["Writes: isolation_level=None, BEGIN IMMEDIATE,\nBUSY_TIMEOUT_MS, bounded jittered SQLITE_BUSY retry"]
        RD["GET 4-Case Zero-Side-Effect Matrix:\n1. Pooled read conn | 2. ?mode=ro&immutable=1 (quiescent)\n3. ?mode=ro (live WAL) | 4. 0700 $TMPDIR copy (unwritable dirty WAL)"]
        PRIV["FD-Free Privacy Verification:\nPrivateDirectory.verify_entry (fstatat and macOS link ACL)\nnever calls open()/close() while SQLite holds POSIX locks"]
        DL["DirLock (.maintenance.lock/owner.json):\natomic mkdir + heartbeat ONLY for VACUUM, clear_pulls, replace"]
    end
```

Key concurrency invariants from first principles:

- **BSD `flock` over POSIX `fcntl` for core locks:** Closing any descriptor to an inode
  drops every `fcntl` lock the process holds on that inode; BSD `flock` binds to the
  open file description instead.
  `cache/probe.py` empirically verifies these lock and no-replace rename semantics on
  `locks/` once per process and fails closed on filesystems that break them.
- **No `flock` around SQLite WAL and FD-free privacy checks:** SQLite’s WAL `-shm` file
  uses POSIX `fcntl` locks internally, so opening and closing the database file for a
  permission check while pooled connections are active would silently drop SQLite’s own
  locks. `LocalSqlitePool` pairs at-most-one pooled writer and reader per process with
  FD-free `PrivateDirectory.verify_entry`, explicit `BEGIN IMMEDIATE` transactions, and
  `DirLock` strictly for coarse maintenance (`VACUUM`, catalog replacement,
  `clear_pulls`, and passive checkpoints on SQLite builds below
  `AUTOCHECKPOINT_MIN_LIBRARY`, which avoid the older concurrent WAL-reset race).
  A database the process keeps no pooled connection to is looked at before each read of
  it, and a second thread’s look would drop the locks of the first one’s read, so those
  reads take turns within the process (`_Turn` in `cache/local_sqlite.py`), as do a copy
  of its files and a snapshot.
  A writer’s first open waits for all of them, those in line for a turn included.
  The wait for a turn is bounded, by `COLD_READ_TURN_WAIT_S` or by the time the caller
  gives, and a look that gives up says the database is in use, which is not that it
  holds nothing. A close of the pooled connections has its place in the same order.
  A database has one slot in the pool (`_DatabaseSlot`) until that slot’s connections
  are closed: the close waits for the uses in progress, a use that arrives meanwhile
  waits for the close, and nothing of the process looks at the files in between.
  Each of these waits ends too, at `SLOT_WAIT_S` or at the caller’s time, and says what
  was not done: a close that gave up (`PoolCloseTimeoutError`) has closed nothing, and a
  use that gave up (`WriteTurnError`, `ReadTurnError`) was not begun.
  A write given a time keeps to it behind another thread’s write as well; one given none
  waits for that write as long as it takes, as for a `VACUUM`. A thread that is using a
  database may read it inside its own write, and nothing else: a write, a close, or a
  read inside a read would wait for that thread itself or drop its locks, and is refused
  at once (`NestedUseError`).
- **A database goes with its own log only:** SQLite finds a write-ahead log by the
  database’s name and applies whatever log is there, another database’s included.
  So a database’s name goes before its log, in a clear and where a database is published
  in place of another (`_publish_in_place`), and once the name has gone no new
  connection can make a log there.
  An earlier log is removed from a name just before a database is published at it, and
  the publication replaces nothing that has come there meanwhile.
  One that finds another program’s file there has published nothing and says so
  (`NameTakenError`), and its caller writes nothing in that file.
  SQLite looks for the log only at a connection’s first use, so every connection the
  pool opens by name, unless it is `immutable` and looks for none, is first used inside
  `_first_use` (`cache/local_sqlite.py`), which looks at the name before and after.
  Where another process has put another database there in the meantime, a read or a
  write starts over; where there is none any more, it says so.
- **Free-threaded Python safety:** Pooled connections disable CPython’s per-connection
  statement cache via `_CACHED_STATEMENTS` in `cache/local_sqlite.py` so cross-thread
  closing cannot defer statement finalization and leave zombie descriptors or
  uncheckpointed WAL files on Python `3.14t`.
- **Warm RAM overlay and post-backfill `VACUUM`:** Hot catalog reads (`catalog_window`,
  `catalog_heads`, `catalog_search`) check a bounded per-process `(epoch, revision)` RAM
  overlay (`_WARM_OVERLAY_MAX_ENTRIES`, `_WARM_OVERLAY_MAX_ROWS` in `pull_catalog.py`),
  and a descending backfill that has no page left to read runs a one-shot `VACUUM` under
  `DirLock` on a catalog of `POST_BACKFILL_VACUUM_MIN_ROWS` rows or more.

## Immutability Tiers and Schema Evolution

| Tier | Immutability Class | Examples | Invalidator | Schema Evolution Contract |
| --- | --- | --- | --- | --- |
| Tier A | Inherently immutable | Git objects and commits, `commit_attributions(oid)`, content-addressed `blobs/<sha256>.json`, content-keyed inert Markdown renders, PDF previews, `change-sizes` entries | Content hash or commit OID | Never refetched once stored; a format change uses a new key or misses cleanly without migration. |
| Tier B | Ref-derived or file-derived | `PulseIndexService`, `FileAgesService`, `pull_manifest`, `softschema` collection snapshot | `(location.identity, ref_state)` or file `(path, size, mtime_ns)` | Recomputed incrementally (fast-forward `old_tip..new_tip`) or on a filename-hashed `_FORMAT` bump (`builtin_plugins/softschema/indexer.py`). |
| Tier C | Mutable remote snapshots | `pulls`, `issues`, `pull_status`, `repo_metadata`, `contributor_profiles`, `repo_stacks`, `repo_labels`, `PullRecord` | `If-None-Match` ETag, content-derived `revision`, TTL, and `reader` | Each provider format has a store of its own ([Provider Stores](#provider-stores)), so builds with different shapes never open one catalog, and a new format’s store is carried from the one before it; Tier 2 blobs carry their own schema version and refetch on mismatch. |
| Tier D | Ephemeral operational state | `pull_ops`, `issue_ops`, `repo_ops`, `gh_budget` rate holds, `RefreshCoordinator` tasks | Monotonic `observed_at` and `reader` | Decoupled from `checkpoint.revision` so probes and failures never churn list ETags or scroll state. |

### Schema-Change Policy for the Provider Store

A provider store is a **disposable network cache** (rebuilt from GitHub via `gh`, not
from local disk files), so its versioning exists to protect users’ rate-limit budgets
and to keep different Metabrowser builds from thrashing one cache—not to protect
irreplaceable user data.
Accordingly:

- **A changed shape is a new format:** Any change to an input of the format id (a table,
  an index, a version constant, a payload’s version, or the shape of a model the store
  keeps) gives the build another store ([Provider Stores](#provider-stores)). The stores
  other versions keep stay as they are, so an upgrade cannot strand the version before
  it and a downgrade finds its data where it left it.
- **A new format costs one copy of each repository’s catalog:** The first read carries
  the earlier store’s catalog and its most recent payloads, so nothing the catalog holds
  is fetched again. The bounds of a carry, and the measurements that set them, are beside
  the constants in `provider_seed.py`.
- **A new `CATALOG_SCHEMA` needs its `_UPGRADES` step:** A carry brings an earlier
  catalog forward with the same `_UPGRADES` chain that upgrades one in place, on its
  private copy. A schema with no step from the one before it carries nothing, and its
  store begins empty. A changed model needs none: a carry validates every list row and
  status against this build’s models and passes over a catalog that holds one they
  refuse.
- **Upgrades and refusals inside a store:** `_UPGRADES` still brings a catalog of a
  released `CATALOG_SCHEMA` to the current one in a single transaction, and a newer
  version still fails closed (`NewerCatalogError`). Both now answer only a version
  number found in the build’s own store, which no build of its format writes there.
- **Avoid superfluous bumps:** Per-repository JSON snapshots that do not require SQL
  indexes or relational joins belong in `repo_ops` (paired with `ProviderBlobStore` when
  oversized) rather than minting a new SQLite table and `CATALOG_SCHEMA` version.
  Reserve `CATALOG_SCHEMA` bumps strictly for genuinely relational or indexed tables and
  columns (such as `pulls_fts`, `commit_attributions`, or `issues` / `issues_fts`
  tables), and avoid adding intermediate migrations for unreleased schema revisions
  between releases.

## First-Principles Choices vs. Historical Boundaries

This section records which parts of the storage design reflect explicit invariants and
which reflect incremental history, so contributors do not copy historical patterns as
though they were rules.

### First-Principles Invariants

- **Three non-overlapping XDG roots (`home.py`):** Clearing caches cannot delete user
  configuration or Open Recent history.
- **Separate `sources/` and `repos/` trees:** Checkouts cache GitHub metadata under
  `sources/<slug>/` without requiring a bare mirror under `repos/<store-key>/`, while
  distinct URL spellings and SHA-1 vs.
  SHA-256 stores stay decoupled.
- **Hybrid WAL SQLite and Model 3 `ProviderBlobStore`:** Keeps indexed rows hot and tiny
  in SQLite while large detail payloads stay lock-free on disk.
- **One provider store for each provider format (`provider_format.py`):** Builds that
  disagree on any persisted shape never open the same file, so none refuses, upgrades,
  or replaces what another saved.
- **Host-only browser cookies instead of `localStorage` (`static/app.js`):** Each
  `metab` instance binds an ephemeral localhost port; `localStorage` silos by port,
  whereas host-only cookies carry UI preferences cleanly across every local port.
- **Zero cache initialization on plain local folders:** Keeps `metab .` fast and free of
  cache or provider imports.

### Historical and Evolutionary Boundaries

| Area | Current State | Why It Exists | Guidance for Future Work |
| --- | --- | --- | --- |
| `sources/<slug>/pulls/` directory | Holds the GitHub provider data of every version before provider stores (`catalog.sqlite3` and `blobs/`), all versions in one directory. This version keeps its data in `provider/<format-id>/` and never writes `pulls/`. | Historical: the GitHub plugin once cached only pull requests there, and one directory for every version let a newer build’s catalog stop an older build (`newer_cache`). | Never write there, and never spell its path outside `legacy_pulls_directory`; it is read only to carry what it holds into a new store, and stays another version’s until the source is removed. |
| `repo_metadata` table vs. `repo_ops` KV | `repo_metadata` (`CATALOG_SCHEMA = 7`) has its own SQLite table (`reader PK`) even though `repo_ops` (`CATALOG_SCHEMA = 5`) already stores generic per-repo JSON rows. | Evolutionary: added as a dedicated table before adopting `repo_ops` as the default for single-row per-repo snapshots; intermediate unreleased bumps (`v6`–`v8`) accumulated across feature stacks after `v0.18.0` (`CATALOG_SCHEMA = 5`). | Put new non-relational per-repo snapshots in `repo_ops` and `ProviderBlobStore` instead of adding tables; consolidate unreleased intermediate bumps before cutting a release where practical. |
| Store-side JSON banks (`github-pull-manifests/`, `change-sizes/`) | Stored as direct atomic JSON files (plus `.epoch` files) under `repos/<store-key>/` rather than in `ProviderBlobStore`. | Partly principled, partly historical: keeping them under `repos/<store-key>/` is principled because diff manifests and commit sizes belong to the Git object database (and intentionally survive `POST /api/plugin/github/cache-clear`); using bespoke JSON files rather than `ProviderBlobStore` predates `ProviderBlobStore`. | Keep as-is unless profiling or cleanup justifies unifying them; document clearly that `cache-clear` empties the build’s provider store while leaving Git-derived store banks intact. |
| Single-row SoftSchema SQLite database | `plugins/softschema/<sha256>.sqlite` uses a WAL SQLite database for one row (`WHERE id = 1`). | Pragmatic reuse: running SoftSchema through `LOCAL_SQLITE_POOL` reuses the hardened privacy, WAL, and teardown machinery without maintaining a second large-file atomic store. | Keep as-is; format changes remain zero-migration via filename hashing. |
| Three YAML reading paths (`config_file.py`, `recent_targets.py`, `cache/contracts.py`) | Core cache records use SoftSchema; `recent-targets.yml` uses PyYAML `BaseLoader`; `config.yml` uses a portable-YAML fast path with SoftSchema fallback. | Principled startup optimization: plain-folder opens cannot import SoftSchema or the cache package, and `/api/cache/layout` stays fast within `CONFIG_MAX_BYTES`. | Reuse one of these three readers; do not introduce a fourth YAML parser. |

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
