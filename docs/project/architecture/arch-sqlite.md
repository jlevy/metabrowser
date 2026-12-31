# SQLite Architecture

**Status:** Implemented for external read-only readers (`sqlite_readers.py`,
`sqlite_access.py`, and `builtin_plugins/agents/readers.py`) and for `LOCAL_SQLITE_POOL`
(`src/metabrowser/cache/local_sqlite.py`) backing both `catalog.sqlite3` and
`plugins/softschema/<sha256>.sqlite`. Two follow-up phases remain open under
[Unified SQLite Architecture, NFS Safety, and Cache Parity](../specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md):
OS mount-locality detection, `metab doctor` cache-filesystem reporting, NFS cache
relocation, and `~/.config` `DirLock` (`mb-9jfz`, Phase 1), and SoftSchema SQLite
operational parity with `pull_catalog.py` (`mb-2xxh` and `mb-jv7n`, Phase 2).

Metabrowser uses SQLite in two distinct roles with different trust models, locking
rules, and process boundaries: reading external databases that other applications own,
and maintaining Metabrowser’s own disposable write-ahead-log (WAL) caches.
Every tunable limit, timeout, and version threshold lives beside its definition in code;
this document names the constant and owning module rather than repeating unpinned values
([Values live in code](../../../AGENTS.md#documentation-and-public-hygiene)).

For adjacent storage and caching details, see
[Caching and Prefetching Architecture](../../arch-caching.md),
[Storage, Caching, Schemas, and Data Flow](arch-storage-and-data-flow.md),
[Repository Stores and Cache Layout](arch-repository-stores.md),
[GitHub Plugin Architecture](arch-plugin-github.md), and
[Agents Plugin Architecture](arch-plugin-agents.md).

## SQLite Taxonomy

```mermaid
flowchart TD
    subgraph External["External Read-Only Databases (Never Written by Metabrowser)"]
        USERDB["User-browsed SQLite 3 files\n(magic header; .sqlite/.sqlite3/.db/.db3/.s3db)\nand fSQLite snapshot stores"]
        WORKER["Isolated python -I reader pool\nsqlite_readers.py + sqlite_access.py\n(builtin_plugins/sqlite, fsqlite)"]
        CODEXDB["External ~/.codex stores\n(state_<N>.sqlite, thread_history_<N>.sqlite,\nsqlite/codex.db)"]
        AGENTSRO["In-process read-only opener\nbuiltin_plugins/agents/readers.py\n(open_readonly, PRAGMA query_only = 1)"]
        USERDB --> WORKER
        CODEXDB --> AGENTSRO
    end

    subgraph Internal["Internal Writable WAL Caches (Owned by Metabrowser)"]
        POOL["LOCAL_SQLITE_POOL\nsrc/metabrowser/cache/local_sqlite.py\n(hardened WAL, 4-case RO GET, DirLock)"]
        GHCAT["GitHub provider catalog\nsources/<slug>/provider/<format-id>/catalog.sqlite3\n(+ Model 3 ProviderBlobStore)"]
        SSCACHE["SoftSchema collection cache\nplugins/softschema/<sha256>.sqlite\n(authoritative bodies stay on disk)"]
        POOL --> GHCAT
        POOL --> SSCACHE
    end
```

`tests/test_sqlite_pool_boundary.py` scans every Python module under `src/metabrowser/`
by AST and verifies that every file-backed `sqlite3.connect` (or `sqlite3.Connection`)
call belongs to `src/metabrowser/cache/local_sqlite.py` or an explicit, stale-checked
allowlist entry below.

| Surface | Role | On-Disk Path | Connection Boundary | Key Checks |
| --- | --- | --- | --- | --- |
| User SQLite databases | External read-only | Any file starting with the SQLite 3 magic header (nav-tree extensions `.sqlite`, `.sqlite3`, `.db`, `.db3`, `.s3db` in `builtin_plugins/sqlite/manifest.toml`; working tree or Git blob) | `sqlite_readers.py` and `sqlite_access._connection` (worker module `builtin_plugins/sqlite/reader.py`) | `tests/test_sqlite_access.py`, `tests/test_sqlite_guest_access.py`, `tests/test_sqlite_tables.py` |
| fSQLite snapshot stores | External read-only | User-selected `fsqlite.json` snapshot database | `sqlite_readers.py` and `sqlite_access._connection` (worker module `builtin_plugins/fsqlite/reader.py`) | `tests/test_fsqlite_store.py`, `tests/test_sqlite_pool_boundary.py` |
| Codex agent history stores | External read-only | `~/.codex/{state_<N>.sqlite, thread_history_<N>.sqlite, sqlite/codex.db}` | `builtin_plugins/agents/readers.py::open_readonly` (called by `builtin_plugins/agents/codex.py`) | `tests/test_sqlite_pool_boundary.py` |
| GitHub provider catalog | Internal writable WAL cache | `sources/<slug>/provider/<format-id>/catalog.sqlite3` | `LOCAL_SQLITE_POOL` (`builtin_plugins/github/pull_catalog.py`, `issue_catalog.py`) | `tests/test_local_sqlite_wal.py`, `tests/test_github_pull_list.py`, `tests/test_github_drawn_from_disk.py`, `tests/test_sqlite_pool_boundary.py` |
| SoftSchema collection cache | Internal writable WAL cache | `plugins/softschema/<sha256>.sqlite` | `LOCAL_SQLITE_POOL` (`builtin_plugins/softschema/indexer.py`) | `tests/test_local_sqlite_wal.py`, `tests/test_sqlite_pool_boundary.py` |

### External Read-Only Databases

Metabrowser never writes to, checkpoints, creates sidecars beside, or rolls back a
database owned by another application.
Two read-only paths currently exist in `src/metabrowser/`:

- **Isolated reader subprocesses (`src/metabrowser/sqlite_readers.py` and
  `src/metabrowser/sqlite_access.py`):** Every user-browsed SQLite database
  (`builtin_plugins/sqlite/`, registering `builtin_plugins/sqlite/reader.py`) and every
  fSQLite snapshot store (`builtin_plugins/fsqlite/`, registering
  `builtin_plugins/fsqlite/reader.py`) runs in a bounded pool of fresh `python -I`
  subprocesses (`READER_POOL_SIZE`, `READER_QUEUE_MAX`, `READER_ADDRESS_SPACE_BYTES`,
  `READER_KILL_GRACE_SECONDS`, `SQLITE_REQUEST_DEADLINE_SECONDS` in `sqlite_readers.py`;
  `HEAP_LIMIT_BYTES`, `READ_OPCODE_BUDGET`, `VALUE_MAX_BYTES`, `READER_MINIMUM_LIBRARY`
  in `sqlite_access.py`). Running outside the server process is required because POSIX
  `fcntl` byte-range locks belong to a `(process, inode)` pair: any unrelated
  `open()`/`close()` the server makes for magic sniffing, inventory stats, or hashing
  would drop SQLite’s locks if the connection lived in the server.
  Each request observes the main file and sidecars (`observe`), chooses `immutable`,
  `read_only`, or a bounded `0700` `$TMPDIR` `private_copy` capped at `COPY_MAX_BYTES`
  (`choose`), enforces `apply_settings`, `PRAGMA query_only = ON`, and `_authorizer`
  (plus `deny_reads` when hiding internal tables), and isolates workers by served
  subject. Pinned Git blobs are written once to a private read-only file bounded by
  `BLOB_MAX_BYTES` and `BLOBS_MAX_BYTES` (`sqlite_readers.py`) and read with
  `immutable=1`.
- **In-process read-only Codex history reader
  (`src/metabrowser/builtin_plugins/agents/readers.py::open_readonly`):**
  `builtin_plugins/agents/codex.py` reads Codex’s `~/.codex/state_<N>.sqlite`,
  `thread_history_<N>.sqlite`, and `sqlite/codex.db` in-process on both the background
  `HomeCatalog` worker thread (`codex.discover` and `codex.summarize` in
  `builtin_plugins/agents/catalog.py`) and Starlette HTTP request threadpool threads
  (`HomeCatalog.live()` via `_scope` in `builtin_plugins/agents/routes.py` for
  `state_<N>.sqlite` and `sqlite/codex.db`, plus `records_handler` → `_open_stream` →
  `codex.stream_paths()` for `thread_history_<N>.sqlite`). To avoid creating `-wal` or
  `-shm` sidecars beside an idle Codex store, `open_readonly` opens `?mode=ro` only when
  both `-wal` and `-shm` already exist on disk and uses `?mode=ro&immutable=1`
  otherwise, immediately sets `PRAGMA query_only = 1` with `SQLITE_BUSY_SECONDS`,
  decodes text tolerantly, checks column drift via `check_table`, and caps query work
  with explicit SQL limits (`DISCOVER_LIMIT`, `LIVE_THREAD_LIMIT`, `TITLE_READ_CHARS`,
  `EDGE_LIMIT`, `MAX_ITEMS`, `MAX_ITEM_CHARS`, `MAX_THREAD_CHARS` in `codex.py`).
  Because this reader runs in-process across the background worker and concurrent
  request threads (sharing the server’s POSIX `(process, inode)` lock table when
  `?mode=ro` is active), it is explicitly allowlisted in
  `tests/test_sqlite_pool_boundary.py`.

### Internal Writable WAL Caches

Every SQLite database Metabrowser creates and writes is a **disposable cache** under
`METABROWSER_CACHE_DIR` (`~/.cache/metabrowser`) opened through `LOCAL_SQLITE_POOL`
(`src/metabrowser/cache/local_sqlite.py`):

- **GitHub provider catalog (`sources/<slug>/provider/<format-id>/catalog.sqlite3`):**
  Owned by `builtin_plugins/github/pull_catalog.py` (with `issue_catalog.py` sharing the
  same database). Holds normalized indexed rows (`checkpoint`, `pulls`, `pulls_fts`,
  `pull_status`, `pull_ops`, `repo_ops`, `blob_meta`, `repo_metadata`,
  `commit_attributions`, `contributor_profiles`, `issues`, `issues_fts`, `issue_ops`),
  paired with Model 3 `ProviderBlobStore` (`src/metabrowser/cache/provider_blobs.py`)
  for large detail payloads and one-time cross-version birth seeding
  (`provider_seed.py`). See
  [GitHub Provider Database](arch-storage-and-data-flow.md#github-provider-database-catalogsqlite3)
  for the full table inventory.
- **SoftSchema collection cache (`plugins/softschema/<sha256>.sqlite`):** Owned by
  `builtin_plugins/softschema/indexer.py`, which imports `LOCAL_SQLITE_POOL` lazily
  (`_sqlite_pool()`) so browsing a plain folder without opening a SoftSchema collection
  loads no cache modules.
  Currently stores one serialized JSON snapshot row
  (`snapshot(id, contents, generation)`) bounded by `_SNAPSHOT_VALUE_MAX_BYTES`;
  upgrading it to normalized tables and full `LOCAL_SQLITE_POOL` operational parity is
  tracked in `mb-2xxh` and `mb-jv7n`.

## Separate Database vs. Shared Database Rules

GitHub’s `catalog.sqlite3` and SoftSchema’s `plugins/softschema/<sha256>.sqlite` share
**one pool and rulebook** (`LOCAL_SQLITE_POOL`), while remaining **separate SQLite
files** by design:

- **Scope and plain-folder zero-cache invariant:** SoftSchema collections frequently
  live in plain local folders with no Git repository or GitHub remote.
  Browsing a plain folder must never resolve, create, or touch `sources/` or `repos/`
  (`tests/test_cache_layout.py::test_local_browsing_in_process_never_calls_the_application_cache`).
- **Independent reset and multi-collection roots:** One repository can contain multiple
  SoftSchema collection roots or ignore scopes.
  Resetting GitHub saved data (`POST /api/plugin/github/cache-clear`) must not wipe
  local SoftSchema indexes, and clearing plugin caches must not discard rate-limited
  GitHub provider snapshots.
- **Zero cross-feature writer contention:** SQLite permits one active writer per
  database file. Keeping provider catalogs and collection caches separate ensures
  background SoftSchema indexing never blocks GitHub pull-request, issue, or status
  writes.
- **Different rebuild economics:** GitHub caches rate-limited remote API data with
  cross-version birth seeding (`provider_seed.py`), whereas SoftSchema caches local
  files on disk that rebuild from stat diffs.

### Decision Rules for Future SQLite Caches

Apply three rules before introducing any new SQLite table or database:

1. **Share an existing database** (for example, adding a `repo_ops` key or a relational
   table inside `catalog.sqlite3`, as `issues` and `issues_fts` did) when the data has
   the same entity scope, trust boundary, reset lifecycle, and rebuild economics, or
   requires atomic transactions with existing tables.
2. **Create a separate database under `LOCAL_SQLITE_POOL`** when the data belongs to a
   distinct scope (such as a folder collection rather than a repository source), lives
   in an independent plugin under `plugins/<name>/`, has an independent reset lifecycle,
   or carries a competing background write workload.
3. **Do not add SQLite at all** for bounded single-file tabular parses (`.csv`, `.tsv`,
   `.psv`, `.jsonl`, standalone YAML/JSON) or immutable content-addressed blobs and
   banks (`ProviderBlobStore`, `change-sizes/`, `github-pull-manifests/`, `agents/`
   summaries, `pdf/previews/`), where bounded RAM parses or atomic single files avoid
   database machinery altogether.

## Mandatory `LOCAL_SQLITE_POOL` Contract

Every Metabrowser-owned SQLite database is governed by the eight requirements below.
`LOCAL_SQLITE_POOL` enforces its core pool invariants automatically; caller-supplied
schema-admission, recovery, and maintenance hooks are built in GitHub’s catalog and
tracked for SoftSchema parity in
[Format Isolation and SoftSchema Parity Status](#8-format-isolation-and-softschema-parity-status).

### 1. Boundary Enforcement

No module under `src/metabrowser/` may open a file-backed database with
`sqlite3.connect` or `sqlite3.Connection` outside
`src/metabrowser/cache/local_sqlite.py`. `tests/test_sqlite_pool_boundary.py` enforces
this rule by AST scan and fails on any unapproved file-backed call or stale allowlist
entry. Only three narrow exceptions exist outside `local_sqlite.py`:

- **External read-only readers:** `sqlite_access._connection` (inside
  `sqlite_readers.py` subprocesses) and
  `builtin_plugins/agents/readers.py::open_readonly` (external Codex history stores).
- **Private unpublished seed staging:** `_stage_candidate` and `_prepare_candidate` in
  `builtin_plugins/github/pull_catalog.py`, which open only a private `.staged` copy
  created by `LOCAL_SQLITE_POOL.copy_database(...)` inside
  `LOCAL_SQLITE_POOL.initialize_from(...)` under `DirLock`, fold its journal to
  `PRAGMA journal_mode = DELETE`, upgrade and verify its rows, and close the handle
  before `initialize_from(...)` atomically publishes the file.
- **Literal `":memory:"` template builders:** Calls whose database argument is the
  literal string `":memory:"` (such as `_empty_catalog` in `pull_catalog.py`,
  `_empty_snapshot_db` in `softschema/indexer.py`, and worker `hard_heap_limit` setup in
  `sqlite_access.py`) touch no filesystem path and are permitted anywhere.

### 2. Hardened WAL Profile and Write Discipline

`LocalSqlitePool` (`src/metabrowser/cache/local_sqlite.py`) applies one hardened profile
to every pooled connection before any caller query executes:

- **Shared defensive settings (`sqlite_access.apply_settings`):** Every read and write
  connection installs `SQLITE_LIMIT_LENGTH`, `SQLITE_LIMIT_SQL_LENGTH`,
  `SQLITE_LIMIT_COLUMN`, `SQLITE_LIMIT_EXPR_DEPTH`, `SQLITE_LIMIT_ATTACHED`
  (`ATTACHED_LIMIT`), `SQLITE_LIMIT_COMPOUND_SELECT`,
  `SQLITE_LIMIT_LIKE_PATTERN_LENGTH`, `SQLITE_LIMIT_VDBE_OP`,
  `SQLITE_DBCONFIG_DEFENSIVE = True`, `PRAGMA trusted_schema = OFF`,
  `PRAGMA cell_size_check = ON`, `PRAGMA mmap_size = 0`, and
  `PRAGMA cache_size = -<cache_kib>` (`DEFAULT_CACHE_KIB`).
- **Writable WAL PRAGMAs (`_configure_write_connection`):** Sets `PRAGMA busy_timeout`
  (`BUSY_TIMEOUT_MS`), `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`,
  `PRAGMA foreign_keys = ON`, `PRAGMA temp_store = MEMORY`, and
  `PRAGMA wal_autocheckpoint`. On SQLite libraries at or above
  `AUTOCHECKPOINT_MIN_LIBRARY` (`src/metabrowser/cache/local_sqlite.py`, whose inline
  comment records the upstream concurrent WAL-reset race threshold), autocheckpoint is
  set to `WAL_AUTOCHECKPOINT_PAGES`. On older SQLite libraries, `wal_autocheckpoint` is
  set to `0`, and `_maybe_fallback_checkpoint` runs a `DirLock`-serialized
  `passive_checkpoint(...)` once `-wal` reaches `WAL_FALLBACK_CHECKPOINT_BYTES`.
- **Transaction and retry discipline:** Connections open with `isolation_level = None`
  and `cached_statements = _CACHED_STATEMENTS` (disabling CPython’s per-connection LRU
  statement cache so cross-thread closes on free-threaded Python `3.14t` never defer
  statement finalization).
  Writes run inside explicit `BEGIN IMMEDIATE` transactions (`write_transaction`) with
  bounded jittered retries on `SQLITE_BUSY` / `SQLITE_BUSY_SNAPSHOT`
  (`WRITE_RETRY_MIN_S`, `WRITE_RETRY_MAX_S`, `WRITE_RETRY_BUDGET_S`, sliced by
  `_CANCELABLE_BUSY_SLICE_MS` for async cancellation).
  After each commit, `_execute_immediate_tx` runs a lightweight schema read to advance
  SQLite’s WAL read mark (`aReadMark`) so subsequent read-only `GET`s modify zero bytes
  in `-shm`.
- **Zero `flock` and zero POSIX lock drops:** Core Git store locks (`cache/locks.py`)
  never wrap SQLite WAL operations.
  At most one pooled writer and one pooled reader remain open per
  `(home_dev, home_ino, relative_path)` slot (`_DatabaseSlot`). Cold `0 -> 1` admission
  opens and closes raw inspection descriptors *before* `sqlite3.connect` (serialized by
  per-database `_Turn` and bounded by `COLD_READ_TURN_WAIT_S` and `SLOT_WAIT_S`), while
  hot calls verify owner-only privacy and `(st_dev, st_ino)` via FD-free
  `PrivateDirectory.verify_entry_stat` (`_verify_hot_fd_free`), and `_first_use`
  confirms the database inode before and after a newly opened connection’s first
  statement.

### 3. Exact Schema Admission and Zero SQL Triggers

The pool enforces baseline file-header checks on every cold open, and caller-supplied
admission hooks validate journal format, `user_version`, and exact schema before writing
a byte (built in `pull_catalog.py`; tracked for `softschema/indexer.py` in
[Format Isolation and SoftSchema Parity Status](#8-format-isolation-and-softschema-parity-status)):

- **Pool-enforced 100-byte header check (`_validate_header`) and caller
  `inspect_header`:** Every cold open reads `HEADER_BYTES` (`sqlite_access.py`) before
  calling `sqlite3.connect` and rejects non-SQLite files (`NotSqliteDatabaseError`) and
  zero-byte reads (`EmptyDatabaseError`). When a caller supplies `inspect_header` (such
  as `_inspect_catalog_header` in `pull_catalog.py`), `_validate_header` also checks
  unsupported journal formats (`header[18:20]`) and newer `user_version` numbers
  (`header[60:64]`).
- **Read-only write preflight (`_preflight_admit_read_only`):** When a caller provides
  `admit_write` (such as `_admit_catalog_write` in `pull_catalog.py`), a cold writer
  executes it read-only before opening `?mode=rw` or switching to WAL so a newer or
  unknown database is refused with zero disk mutations.
- **Exact `sqlite_schema` verification:** `pull_catalog.py` checks
  `PRAGMA main.user_version` against `CATALOG_SCHEMA` (and known `_UPGRADES`) and
  compares `SELECT type, name, tbl_name, sql FROM main.sqlite_schema` (excluding only
  `_SQLITE_INTERNAL_SCHEMA` for `sqlite_stat1`) against `_EXPECTED_SCHEMAS`, pinned by
  `tests/test_github_pull_list.py`. Unrecognized objects, views, or unexpected tables
  are refused (`CatalogUnusableError` / `UnknownCatalogError`) rather than executed.
  (`softschema/indexer.py` does not yet pass `inspect_header` or `admit_write`; adding
  them is part of `mb-2xxh` and `mb-jv7n`.)
- **Zero SQL triggers:** Metabrowser-owned databases never define `CREATE TRIGGER`.
  External-content FTS5 tables (`pulls_fts`, `issues_fts`) update explicitly in Python
  inside the same `BEGIN IMMEDIATE` transaction, keeping all SQL deterministic under
  `SQLITE_DBCONFIG_DEFENSIVE` and `PRAGMA trusted_schema = OFF`.

### 4. Zero-Side-Effect `GET` (Four-Case Read-Only Matrix)

`LocalSqlitePool.read_connection` guarantees that offline `GET` routes read any on-disk
WAL state without creating `-wal`/`-shm` files, running checkpoints, or failing on
read-only directories (`tests/test_github_drawn_from_disk.py`,
`tests/test_local_sqlite_wal.py`):

| Case | On-Disk / Process State | How `read_connection` Opens | Side Effects |
| --- | --- | --- | --- |
| **Case 1: Active local pool** | Slot already holds a pooled connection in this process | Reuses pooled `?mode=ro` reader after FD-free `_verify_hot_fd_free` | Zero file opens/closes; zero lock drops |
| **Case 2: Quiescent WAL or rollback** | No pooled connection; rollback mode or `-wal` absent / `<= WAL_HEADER_BYTES` | Waits `_RACY_MTIME_S` if recently modified, then `?mode=ro&immutable=1` with pre/post stat validation | Zero files created; succeeds on `chmod 500` or read-only mounts |
| **Case 3: Live external dirty WAL** | `-wal` has frames and `-shm` holds a live `SHM_DMS_BYTE` lock (`shm_in_use`) | Opens `?mode=ro` directly; falls through to Case 4 on `_READONLY_SQLITE_CODES` / `_READONLY_OS_ERRNOS` | Joins live owner’s `-shm` without writing database frames |
| **Case 4: Unowned or unwritable dirty WAL** | `-wal` has frames with no live `-shm` holder (for example, after a stopped server) or unwritable `-shm` | Copies main file and `-wal` to a private `0700` `$TMPDIR` directory via `sqlite_access._private_copy` (capped at `COPY_MAX_BYTES`, else `OversizedUnrecoveredWalError`). With `in_place=True` on SQLite `>= UNOWNED_LOG_IN_PLACE_MIN_LIBRARY`, tries `?mode=ro&readonly_shm=1` first; with `private_copy=False`, raises `UnownedLogError` | Zero bytes written in cache directory |

A database with an unowned hot rollback journal raises `UnownedLogError` on read so no
`GET` ever rolls back another process’s transaction.

### 5. Maintenance `DirLock`, Atomic Damage Recovery, Checkpointing, and Bounded `VACUUM`

Coarse maintenance never contends with hot WAL reads or writes through `flock`; instead,
it serializes on `DirLock` (`.maintenance.lock/owner.json` created by atomic `os.mkdir`,
configured by `MAINTENANCE_LOCK_NAME`, `DIR_LOCK_TIMEOUT_S`, `DIR_LOCK_STALE_S`,
`DIR_LOCK_HEARTBEAT_S`, and `DIR_LOCK_ORPHAN_GRACE_S` in `cache/local_sqlite.py`):

- **Safe reclaim and release:** Same-host dead holders are reclaimed immediately via
  `ESRCH`, `_pid_start_time`, and `_boot_id` inspection followed by atomic rename-aside;
  stalled or cross-host holders expire after `DIR_LOCK_STALE_S` without a heartbeat.
  Release verifies both pinned directory inode and ownership token before unlinking
  `owner.json` and calling `rmdir`.
- **Atomic initialization and damage replacement:** `ensure_initialized(...)`,
  `initialize_from(...)`, and `replace_database(...)` close pooled handles under
  `DirLock` and publish through `_publish_in_place`: stage the complete database file
  and `fsync`, unlink the old main database *before* removing sidecars
  (`_remove_sidecars`) so no concurrent connection can pair a new database with an
  earlier log, atomically `rename_without_replacing` the staged file into place (raising
  `NameTakenError` if another program created a file at the name), and call
  `sync_directory`. In `pull_catalog.py`, only unreadability or SQLite corruption
  (`CatalogDamagedError`) triggers `replace_database`; well-formed newer or unknown
  catalogs stay intact until cleared.
- **Checkpointing and bounded `VACUUM`:** `passive_checkpoint(...)` runs
  `PRAGMA wal_checkpoint(PASSIVE)` under `DirLock`. `vacuum(...)` runs under `DirLock`,
  re-checks an optional `should_vacuum` predicate (for example
  `POST_BACKFILL_VACUUM_MIN_ROWS` with `CATALOG_VACUUM_OP_KEY` /
  `ISSUE_CATALOG_VACUUM_OP_KEY` in `pull_catalog.py` and `issue_catalog.py`),
  temporarily raises `SQLITE_LIMIT_ATTACHED` to `1` strictly for `VACUUM`, records
  completion via `on_vacuumed`, and finishes with a best-effort
  `PRAGMA wal_checkpoint(TRUNCATE)`. `export_snapshot(...)` produces a self-contained
  single-file export via `VACUUM INTO`.

### 6. Large-Payload Separation

Multi-megabyte payloads do not belong inside SQLite B-tree pages: oversized cells bloat
the page cache, slow indexed scans, and magnify WAL writes.

- **GitHub provider catalog:** SQLite values stay capped at `_CATALOG_VALUE_MAX_BYTES`
  (`pull_catalog.py`), while large JSON documents (`pull_record`, `pull_files`,
  `pull_checks`, `pull_core`, `pull_commits`, `pull_timeline`, `issue_record`,
  `issue_timeline`, `repo_stacks`, `repo_labels`, `repo_releases`, and `release-notes`)
  live in Model 3 `ProviderBlobStore` (`src/metabrowser/cache/provider_blobs.py`) as
  content-addressed, SHA-256-verified owner-only files under
  `blobs/<h[:2]>/<sha256>.json`, published write-ahead before `blob_meta` pointers
  commit
  ([Tier 2 `ProviderBlobStore` Kinds](arch-storage-and-data-flow.md#tier-2-providerblobstore-kinds)).
- **SoftSchema collection cache:** Large raw Markdown bodies remain on the authoritative
  local source files on disk rather than being duplicated as multi-megabyte cells inside
  SQLite (completing this separation from the current single-row
  `_SNAPSHOT_VALUE_MAX_BYTES` snapshot is part of `mb-2xxh` and `mb-jv7n`).

### 7. Process Lifecycle, Fork Safety, and External `-shm` Truncation Guard

- **Worker lease binding:** Synchronous plugin worker threads wrap work in
  `bound_cache_worker` (`src/metabrowser/storage_lease.py`), keeping the parent
  `CacheUseScope` lease alive while the worker accesses `LOCAL_SQLITE_POOL` and
  canceling cleanly on scope teardown.
- **Deterministic teardown:** `LOCAL_SQLITE_POOL` registers `_on_scope_close` with
  `register_scope_close_callback` (`storage_lease.py`), closing pooled connections
  (running `PRAGMA optimize` on clean write close) when a scope or cache lease exits.
  Callers close handles explicitly before deleting directories via `close_database(...)`
  (such as `CollectionIndex.stop()` in `softschema/indexer.py`) or `close_prefix(...)`
  (such as `clear_pulls` in `pull_record.py`). Waits bound at `SLOT_WAIT_S` and raise
  `PoolCloseTimeoutError` rather than hanging behind a stuck use.
- **Fork safety:**
  `os.register_at_fork(after_in_child=LOCAL_SQLITE_POOL._after_fork_in_child)` detaches
  inherited connections into `_DETACHED_CONNECTIONS` without invoking `sqlite3_close()`
  (avoiding parent lock loss and `-shm` corruption) and resets child slots, locks, and
  turns.
- **External `-shm` truncation guard:** SQLite maps `-shm` in regions of
  `_WAL_INDEX_REGION_BYTES` (`cache/local_sqlite.py`). If an external process truncates
  `-shm` below one region, `_verify_hot_fd_free` rejects active calls with
  `_SlotClobberedError`, and `_close_writer_cleanly` / `_close_reader_cleanly` check
  `_shm_is_truncated` before touching SQLite, detaching the connection into
  `_DETACHED_CONNECTIONS` instead of risking `SIGBUS` inside `PRAGMA optimize` or
  `sqlite3_close`.

### 8. Format Isolation and SoftSchema Parity Status

Metabrowser uses two format-isolation mechanisms matched to each store’s ownership:

- **Fail-closed provider stores (`sources/<slug>/provider/<format-id>/` and
  `VERSIONED_STORES`):** GitHub’s catalog lives in a directory named by its derived
  format id (`provider_format.py`, `PROVIDER_STORES` in `cache/paths.py`) and is
  registered in `VERSIONED_STORES` (`src/metabrowser/cache/compatibility.py`, AST-gated
  by `tests/test_versioned_store_compatibility.py`). Concurrent Metabrowser builds never
  overwrite each other’s catalogs, a new format seeds once from the best earlier store
  (`provider_seed.py`), and `metab doctor` / `metab cache list` inspect the active
  build’s store read-only.
- **Plugin-private rebuildable caches (`plugins/<name>/`):**
  `plugins/softschema/<sha256>.sqlite` hashes `_FORMAT`, `version("softschema")`,
  `served_root`, and collection `root` into its filename (`softschema/indexer.py`), so a
  format or library upgrade starts a clean file without migrations.
  It stays outside core `VERSIONED_STORES` (allowlisted in
  `tests/test_versioned_store_compatibility.py`) so core never enumerates plugin-private
  caches.

SoftSchema already opens through `LOCAL_SQLITE_POOL` with lazy pool import,
`bound_cache_worker`, `close_database` on stop, and format-hashed filenames.
The remaining parity items tracked in `mb-2xxh` and `mb-jv7n` (Phase 2 of
[Unified SQLite Architecture, NFS Safety, and Cache Parity](../specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md)
and Phase 4 of
[Standalone Table Platform and SoftSchema Layering Overhaul](../specs/active/plan-2026-12-30-table-and-softschema-overhaul.md))
are:

| Requirement | GitHub `catalog.sqlite3` | SoftSchema `plugins/softschema/<sha256>.sqlite` |
| --- | --- | --- |
| Opened through `LOCAL_SQLITE_POOL` | Built | Built |
| Normalized relational tables (bounded per-cell payloads) | Built (`_CATALOG_VALUE_MAX_BYTES` and `ProviderBlobStore`) | Planned (`mb-2xxh`, `mb-jv7n`): replace single-row `snapshot` capped at `_SNAPSHOT_VALUE_MAX_BYTES`; keep large Markdown bodies on source files on disk |
| `PRAGMA user_version`, 100-byte header, and exact `sqlite_schema` admission (zero triggers) | Built (`_inspect_catalog_header`, `_admit_catalog_write`, `_EXPECTED_SCHEMAS`) | Planned (`mb-2xxh`, `mb-jv7n`) |
| Atomic corruption recovery via `replace_database` under `DirLock` | Built (`_replacing_damage`) | Planned (`mb-2xxh`, `mb-jv7n`): currently catches `sqlite3.Error` and drops to RAM-only |
| `passive_checkpoint` and bounded `VACUUM` hygiene | Built (`vacuum_catalog_after_backfill`, `POST_BACKFILL_VACUUM_MIN_ROWS`) | Planned (`mb-2xxh`, `mb-jv7n`) |

## Network Filesystems (NFS, SMB, 9p, and FUSE)

### Why Live SQLite WAL Is Unsafe on Network Mounts

SQLite WAL coordinates concurrent readers and writers through shared memory (`mmap` with
`MAP_SHARED` on `-shm`) paired with POSIX `fcntl` byte-range locks.
Network filesystems (NFSv3, NFSv4, SMB/CIFS, 9p, and unverified FUSE mounts such as
`sshfs`, `gcsfuse`, `s3fs`, `osxfuse`, and `macfuse`) do not guarantee coherent
cross-host shared memory or lock durability across client or server restarts.
Opening a live writable WAL database on such a mount risks silent WAL frame corruption,
stale reads, or wedged locks even when single-host `flock` checks appear to succeed.

### Browsing Files Located on a Network Mount

Browsing repositories, folders, or user `.sqlite` files stored on NFS or SMB is safe as
long as `METABROWSER_CACHE_DIR` points to a local filesystem:

- Plain local-folder browsing never touches `METABROWSER_CACHE_DIR`.
- User-browsed SQLite 3 files (any file starting with the SQLite 3 magic header, with
  nav-tree extensions `.sqlite`, `.sqlite3`, `.db`, `.db3`, and `.s3db` declared in
  `builtin_plugins/sqlite/manifest.toml`) on a network mount open read-only through
  `sqlite_readers.py` and `sqlite_access.py`: quiescent files use `?mode=ro&immutable=1`
  (zero locks and zero sidecar writes), and dirty unowned WAL files copy into a local
  private `0700` `$TMPDIR` folder bounded by `COPY_MAX_BYTES` before SQLite opens them.
- Metabrowser’s own WAL caches (`catalog.sqlite3` and `plugins/softschema/*.sqlite`)
  stay on the local cache filesystem.

### `$HOME` or `METABROWSER_CACHE_DIR` on a Network Mount

**Current defense (`src/metabrowser/cache/probe.py`):** Before core cache operations use
an application cache root, `probe_application_cache` runs once per process per
`(st_dev, st_ino)` of `locks/` and empirically tests BSD `flock` cross-process
exclusion, lock survival when closing an unrelated descriptor, contention between
separate `open()` descriptions in one process, and no-replace rename semantics
(`rename_without_replacing` and `publish_entry`). Any failed check refuses the cache
home with `PrivateStorageViolation.UNVERIFIABLE` and advises setting
`METABROWSER_CACHE_DIR` to a local filesystem.

Two gaps remain in this probe-only defense:

1. Some NFSv4 mounts pass single-host `flock` probes while still breaking SQLite WAL
   `-shm` semantics, and `plugin_cache_directory()` (`src/metabrowser/plugin_api.py`)
   initializes plugin caches via `open_plugin_cache()`
   (`src/metabrowser/cache/layout.py`), which skips `probe_application_cache()`
   completely (only `open_cache()` runs the probe)—leaving `plugins/softschema/` with
   neither `probe.py` nor OS mount-locality enforcement before calling
   `LOCAL_SQLITE_POOL`.
2. User configuration writers in `~/.config/metabrowser/` depend on `flock` at two
   layers, both of which fail or hang when `$HOME` is on NFS: their outer writer locks
   (`recent_targets.py`’s local `flock` and `user_settings.py`’s
   `cache/locks.py::application_cache_lock`), and the inner directory and
   per-temporary-file `flock` calls inside
   `src/metabrowser/home.py::write_private_file_atomic` (`_temporaries_lock`,
   `_hold_temporary`, and `_remove_if_unlocked`, where `_hold_temporary` and
   `_remove_if_unlocked` catch only `BlockingIOError` rather than unsupported-lock
   errnos).

**Planned enforcement (`mb-9jfz`, Phase 1 of
[Unified SQLite Architecture, NFS Safety, and Cache Parity](../specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md)):**

- **OS mount-locality detector (`src/metabrowser/cache/mount_locality.py`):** Fast,
  read-only filesystem classification via macOS `statfs(2)` (`MNT_LOCAL` and
  `f_fstypename`) and Linux `/proc/self/mountinfo` (last longest matching mount prefix
  with `>=` so over-mounts shadow underlying roots), wired centrally into
  `application_cache()`, `plugin_cache_directory()`, `LOCAL_SQLITE_POOL`, and
  `cache/probe.py`.
- **`metab doctor` `Cache filesystem` check and `metab cache status`:** Reports the
  resolved cache path, mount point, filesystem type, and SQLite WAL safety verdict (in
  text, `--json`, and `--yaml`), printing concrete reconfiguration advice
  (`METABROWSER_CACHE_DIR`, `XDG_CACHE_HOME`, or running in an environment with local
  cache storage) whenever the cache root is not on a local SQLite-WAL-safe drive.
- **Auto-relocation and fail-closed degradation:** When default `~/.cache/metabrowser`
  sits on an unsupported mount and `METABROWSER_CACHE_DIR` is unset, relocate to a
  verified owner-only (`0700`, `O_NOFOLLOW`, matching UID, verified local) directory
  under `$XDG_RUNTIME_DIR/metabrowser-cache` or `/tmp/metabrowser-cache-<uid>` with one
  diagnostic note. When an explicit `METABROWSER_CACHE_DIR` targets an unsupported mount
  (or no local writable directory exists), refuse live SQLite WAL on that mount and
  degrade cleanly (raising `PluginCacheUnavailableError` for plugin caches and avoiding
  WAL writes on NFS) while pointing the operator at `METABROWSER_CACHE_DIR` and
  `metab doctor`.
- **`~/.config/metabrowser/` `DirLock` and lock-free atomic publication:** Replace the
  outer `flock` locks in `recent_targets.py` and `user_settings.py` (which currently
  uses `cache/locks.py::application_cache_lock`) with `DirLock`, and remove the inner
  temporary-file `flock` dependency in
  `src/metabrowser/home.py::write_private_file_atomic` for `DirLock`-serialized config
  roots (either via a `DirLock`-owned atomic file writer modeled on
  `DirLock._write_owner_atomic` in `cache/local_sqlite.py` or a lock-free temporary-file
  mode on `write_private_file_atomic` where the held `DirLock` serializes writers and
  sweeps stale temporaries).
  This keeps `~/.config/metabrowser/` safely in `$HOME` even on NFS while preserving
  kernel `flock` for core bare Git store locks in `src/metabrowser/cache/locks.py`.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
