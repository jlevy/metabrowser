# Feature: Local SQLite WAL and Hybrid Blob Provider Cache

**Date:** 2026-12-15

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Phases 1–3 completed and merged to `main` (epic `mb-vzw0`, closed): Phase 1
(`mb-8bfc`, pull request [#1126](https://github.com/jlevy/metabrowser/pull/1126),
`5a15ac779`, `CATALOG_SCHEMA = 4`), Phase 2 (`mb-k3sd`, pull request
[#1127](https://github.com/jlevy/metabrowser/pull/1127), `56e7b5fb0`,
`CATALOG_SCHEMA = 5`), and Phase 3 (`mb-jkfb`, pull request
[#1129](https://github.com/jlevy/metabrowser/pull/1129), `5f6b81064`,
`CATALOG_SCHEMA = 6`). Optional orthogonal Phase 4 (cloud-agent NFS `$HOME`
auto-relocation and `~/.config` `DirLock`) remains tracked as follow-up bead `mb-9jfz`.
Grounded in [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12).

## Overview

Metabrowser’s GitHub provider cache stores a disposable SQLite pull-request catalog
(`catalog.sqlite3`) beside per-entity JSON files under `sources/<slug>/pulls/`. As
Metabrowser runs concurrent local servers, CLI commands, and background refresh workers
against one shared cache root, the current storage layer hits six compounding
limitations: rollback-journal (`DELETE`) reader-blocks-writer lock errors, unbounded
deferred file-descriptor accumulation in `sqlite_access.PROCESS_HANDLES`, roughly 40×
filesystem block waste from eleven tiny sidecar JSON families, descending-insert B-tree
bloat, slow `json_extract` full scans in search and branch-head lookups, and a second
unmanaged SQLite store in the `softschema` plugin.

This plan is the prerequisite storage cleanup that hardens Metabrowser’s local SQLite
and provider blob cache before larger data-heavy features land.
Pull-request browsing benefits immediately from contention-free concurrent reads and
writes, faster search and ref-chooser lookups, and a much smaller on-disk cache
footprint. Downstream efforts—in particular
[Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews](../active/plan-2026-12-14-repository-pulse-and-overview.md)
(including phased GitHub Issues) and
[Object Data Model and Views](../active/plan-2026-11-14-object-data-model-and-views.md)—then
build on one shared, contention-free, `flock`-free provider storage foundation instead
of duplicating fragile locks and per-entity sidecars.

## Goals

- Eliminate reader-blocks-writer SQLite lock errors (`"database is locked"`) and all
  application-level `source_alias_lock` contention across GitHub provider reads and
  writes by moving `catalog.sqlite3` to hardened local SQLite WAL with `BEGIN IMMEDIATE`
  and bounded retries.
- Eliminate `sqlite_access.PROCESS_HANDLES` and its unbounded deferred file-descriptor
  accumulation without reintroducing the Unix POSIX `fcntl` close-drops-lock bug
  (`mb-cggp`).
- Preserve Metabrowser’s strict read-only and zero-side-effect `GET` guarantees
  (`tests/golden/cli-cache-readonly-miss.txt` and non-mutating cache reads in
  `tests/test_github_pull_list.py`) across all four WAL on-disk states.
- Enforce a clear three-tier placement boundary: consolidate all eleven tiny (`< 4 KiB`)
  operational sidecar JSON families into SQLite tables decoupled from
  `checkpoint.revision`, and store medium and large payloads (`>= 4` to `16 KiB`) as
  lock-free plain files through a reusable `ProviderBlobStore` under a crash-safe
  Write-Ahead Blob, Pointer-Last contract.
- Replace unindexed `json_extract` and Python UDF scans in `catalog_search` and
  `catalog_heads` with indexed columns, FTS5, a process-local `(epoch, revision)` warm
  RAM overlay, and post-backfill `VACUUM`.
- Bring `builtin_plugins/softschema/indexer.py` onto the same managed local SQLite WAL
  helper so no unmanaged `sqlite3.connect` cache database remains in the package.
- Keep cross-release cache sharing safe without bumping the `f04` `layout.yml` format.
- Provide an orthogonal path for cloud-agent environments whose `$HOME` resides on NFS,
  9p, or FUSE without compromising kernel-inherited `flock` guarantees where core Git
  mirrors genuinely require them.

## Non-Goals

- **Replacing kernel `flock` on core Git-cache locks.** Mirror fetches
  (`store_fetch_lock`), staging liveness (`staging_entry_lock`), the `f04` shared cache
  lease (`use.lock`), and core hierarchy locks in `src/metabrowser/cache/locks.py` rely
  on child-process descriptor inheritance and read-only `LOCK_SH` admission, and remain
  kernel `flock` (see
  [Honest `flock` Boundary](#honest-flock-boundary-what-changes-and-what-must-stay)).
- **Changing guest SQLite viewing.** `src/metabrowser/sqlite_access.py`’s isolated
  reader processes (`read`, `info`, `sqlite_readers.py`) for browsing third-party
  databases remain untouched apart from deleting `PROCESS_HANDLES` once internal cache
  databases no longer need it.
- **Bumping the repository cache layout format (`f04`).** Cross-release compatibility is
  handled by `CATALOG_SCHEMA = 4` inside `catalog.sqlite3`, leaving `layout.yml` and
  bare Git stores under `repos/` unchanged.
- **Adding third-party database or locking dependencies.** All SQLite, FTS5, mount
  inspection, and directory-locking mechanisms use the Python standard library alone.
- **Building Repository Pulse tables or GitHub Issues views in this plan.** This spec
  establishes the shared `cache/local_sqlite.py` engine, `ProviderBlobStore`, and
  `catalog.sqlite3` schema pattern that
  [Repository Pulse](../active/plan-2026-12-14-repository-pulse-and-overview.md)
  extends.

## Background

### Problem Statement and Measured Evidence

Six concrete storage issues are present on `main` across
`src/metabrowser/builtin_plugins/github/pull_catalog.py`,
`src/metabrowser/sqlite_access.py`, the GitHub provider modules under
`src/metabrowser/builtin_plugins/github/`, and
`src/metabrowser/builtin_plugins/softschema/indexer.py`:

1. **Rollback (`DELETE`) mode, short timeout, and `source_alias_lock` contention.**
   `pull_catalog._database` opens `catalog.sqlite3` in rollback-journal (`DELETE`) mode
   with `timeout=0.25`, while writers across ten GitHub modules acquire
   `source_alias_lock` at eighteen call sites (`pull_catalog.py`, `pull_record.py`,
   `pull_status_store.py`, `pull_core_cache.py`, `pull_list.py`, `pull_list_refresh.py`,
   `pull_status_scan.py`, `pull_timeline.py`, `pull_stack_retained.py`, and
   `repository_snapshot.py`). Under rollback mode, concurrent readers hold shared locks
   that block writer commits past the 250 ms timeout.
   `catalog_heads` documents `"database is locked"` failures in 2 of 207 commits at
   100,000 rows (`mb-tjbm`), and `pull_list_refresh._confirm_missing_checkpoint` exists
   solely to acquire `source_alias_lock` and reread the catalog after a best-effort
   `read_catalog` encounters `SQLITE_BUSY` and appears cold.
2. **Per-call raw-FD admission and unbounded deferred FD accumulation.**
   `pull_catalog._admit` opens raw file descriptors on `catalog.sqlite3` and its three
   sidecars (`-journal`, `-wal`, `-shm`) on every read and write to verify owner-only
   permissions and header bytes.
   Because POSIX `fcntl` record locks belong to a `(process, inode)` pair, closing any
   file descriptor on an active database drops every lock held by other threads in the
   same process (`mb-cggp`, pinned in `tests/test_github_pull_catalog_locks.py`).
   `sqlite_access.PROCESS_HANDLES` works around this by deferring closes until active
   connections to `(st_dev, st_ino)` fall to zero.
   As `_ProcessHandles` notes in `src/metabrowser/sqlite_access.py`, continuous
   overlapping requests that never reach zero accumulate deferred descriptors until the
   process descriptor limit is exhausted.
3. **Filesystem block waste from eleven tiny sidecar JSON families.** APFS and ext4
   allocate minimum 4 KiB blocks plus inode metadata per file.
   Across 36 real cached repositories measured in
   [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12), 4,479 `<n>.refresh.json`
   files (~100 B each) consume 17.50 MiB allocated on disk for 0.44 MiB of payload (~40×
   space amplification), and 1,473 `<n>.snapshots.json` files consume 5.75 MiB allocated
   for 0.66 MiB of payload (~9× amplification).
   Eleven distinct `< 4 KiB` operational JSON file families currently live beside
   `catalog.sqlite3` in `src/metabrowser/cache/paths.py`.
4. **Descending-insert B-tree split bloat.** GitHub API backfills fetch pull requests
   newest first (`number DESC`), hitting SQLite’s left-side B-tree split path and
   leaving leaf pages near 50% fill (~1,300 B/row, 2.4× raw JSON, versus ~680 B/row
   after `VACUUM`). A real cached `mathlib4` catalog occupies 59.5 MiB on disk for
   46,307 pull requests ([fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)).
5. **Slow `json_extract` and Python UDF scans.** `catalog_search` runs a Python UDF
   (`title_matches`) over `json_extract(body, '$.title')` across up to
   `_SEARCH_TITLE_ROWS` rows in `pull_catalog.py` (62 to 69 ms noted beside
   `_SEARCH_TITLE_ROWS`, and ~93 ms CPU at 50,000 rows in
   [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)). `catalog_heads` scans
   `json_extract(body, '$.head_repository')` across up to `_HEADS_SCAN_ROWS` rows (102
   ms median at 50,000 rows noted beside `_HEADS_SCAN_ROWS`). Indexed scalar columns and
   FTS5 reduce search at 50,000 rows to 3.4 ms, and an `(epoch, revision)` warm RAM
   overlay serves repeated page reads in 0.003 ms
   ([fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)).
6. **Unmanaged second SQLite database in `softschema/indexer.py`.**
   `CollectionIndex._load` and `CollectionIndex._save` in
   `src/metabrowser/builtin_plugins/softschema/indexer.py` call raw
   `sqlite3.connect(path)` without WAL mode, `busy_timeout`, `BEGIN IMMEDIATE`,
   `sqlite_access.apply_settings`, or `home.py` owner-only privacy verification.

### Why Local SQLite WAL Rather Than Immutable Snapshots

[fsqlite#12](https://github.com/jlevy/fsqlite/pull/12) evaluated immutable full-snapshot
SQLite protocols (`fsqlite` `f1.0`) against local WAL for this exact workload and
eliminated them for multi-server local caches: every commit pays `O(head size)`
full-file copy amplification (~13.5 GiB copied across a 464-page backfill of a 59.5 MiB
catalog, or 93× plain SQLite, and ~310,000× write amplification on a 200 B status
update), FTS5 and in-place DDL are excluded, SQLite’s Session extension is absent from
CPython’s standard-library `sqlite3`, and `SIGKILL` wedges non-expirable publish locks.
Plain local SQLite WAL paired with lock-free plain blob files delivers native FTS5,
triggers, 1 to 5 ms concurrent writes, instant kernel crash recovery, and zero added
dependencies.

## Design

### Three-Tier Data Placement Rules

Every file written by Metabrowser’s cache and provider plugins belongs to one of three
empirical storage tiers from [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12):

| Tier | Format and Helper | Boundary | Metabrowser Examples |
| --- | --- | --- | --- |
| **Tier 0: Flat Atomic JSON or YAML** | `write_private_file_atomic` (`tmp -> fsync -> os.replace`) | Total payload `<= 512 KiB` to `1 MiB` and bounded cardinality (`<= ~1,000` rows), read whole | `config.yml`, `layout.yml`, `source.yml`, `store.yml`, `state.yml`, `store-alias.yml`, `recent-targets.json` |
| **Tier 1: Compact Local SQLite WAL Tables** | `src/metabrowser/cache/local_sqlite.py` | Unbounded catalogs (`> 1,000` rows), multi-filter or range pagination, FTS5 search, atomic multi-row updates, OR **tiny per-entity metadata (`< 2` to `4 KiB`)** | `pulls`, `pulls_fts`, `pull_status`, all 11 tiny operational sidecar families, `blob_meta`; future Pulse tables (`repo_metadata`, append-only `commit_attributions`, `contributor_profiles`, `repo_activity`) and Issues (`issues`, `issues_fts`) |
| **Tier 2: Lock-Free Atomic Plain Blob Files** | `ProviderBlobStore` (`src/metabrowser/cache/provider_blobs.py`) | Payloads `>= 4` to `16 KiB`, heterogeneous or lazy-versioned records, append-only logs | Pull-request records (`<n>.json`), changed-file lists (`<n>.files.json`), head check lists (`<n>.checks.json`), lightweight cores (`<n>.core.json`), Conversation timelines (`<n>.timeline.json`), native stack snapshots (`stacks.json`), label sets (`labels.json`), and future issue records (`issue-<n>.json`) |

#### Consolidating Eleven Tiny Sidecar Families

All eleven tiny (`< 4 KiB`) operational sidecar JSON families move into Tier 1 SQLite
tables (`pull_ops` and `repo_ops`), decoupled from `checkpoint.revision`. Packing 10 to
30 small operational rows per 4 KiB B-tree leaf eliminates the ~40× block amplification
and removes thousands of per-PR filesystem mutations.
Operational writes never touch the `checkpoint` row, so refresh outcomes, timing,
probes, retained snapshots, and status updates never bump `checkpoint.revision`, window
generations, or warm RAM overlays.
The eleven families currently defined in `src/metabrowser/cache/paths.py` are:

| Legacy File Family | Path Helper | Owning Module | Target Operational Table |
| --- | --- | --- | --- |
| `<n>.refresh.json` | `source_pull_refresh` | `pull_record.py` | `pull_ops` (`kind = 'record_refresh'`) |
| `<n>.refresh-timing.json` | `source_pull_timing` | `pull_record.py` | `pull_ops` (`kind = 'record_timing'`) |
| `<n>.files.refresh.json` | `source_pull_files_refresh` | `pull_list.py` | `pull_ops` (`kind = 'files_refresh'`) |
| `<n>.status.refresh.json` | `source_pull_status_refresh` | `pull_status_store.py` | `pull_ops` (`kind = 'status_refresh'`) |
| `<n>.checks.probe.json` | `source_pull_check_probes` | `pull_status_store.py` | `pull_ops` (`kind = 'check_probes'`) |
| `<n>.snapshots.json` | `source_pull_snapshots` | `pull_snapshot_cache.py` | `pull_ops` (`kind = 'pull_snapshots'`) |
| `stack-<n>.snapshots.json` | `source_stack_snapshots` | `pull_stack_retained.py` | `pull_ops` (`kind = 'stack_snapshots'`) |
| `cores.refresh.json` | `source_pull_cores_refresh` | `pull_core_cache.py` | `repo_ops` (`key = 'cores_refresh'`) |
| `list-<filter>.refresh.json` | `source_pull_list_refresh` | `pull_list.py` | `repo_ops` (`key = 'list_refresh:<filter>'`) |
| `catalog.refresh-timing.json` | `source_pull_list_timing` | `pull_catalog.py` | `repo_ops` (`key = 'catalog_timing'`) |
| `statuses.scan.json` | `source_pull_status_scan` | `pull_status_scan.py` | `repo_ops` (`key = 'statuses_scan'`) |

Each `pull_ops` and `repo_ops` row carries a monotonic `version` integer (or content
digest) so routes that previously checked file stamps (`_file_stamp` in
`pull_snapshot.py` and `os.lstat` in `pull_stack_retained.py`) keep fast cache
validation without filesystem `stat` calls on tiny files.

#### Tier 2 Blobs Under Model 3 (Write-Ahead Blob, Pointer-Last)

Payloads `>= 4` to `16 KiB` stay as lock-free plain files on disk.
Benchmarks in [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12) across 410 real
JSON blobs (median 14 KiB, max 289 KiB) show raw plain-file reads are 4.1× to 5.6×
faster than SQLite BLOB columns (0.04 to 0.06 ms versus 0.23 to 0.28 ms), incur 1.04×
versus 1.58× to 2.05× write amplification, allow mixed `v2` and `v3` record schemas to
coexist lazily with zero migration, and prevent overflow pages from evicting hot B-tree
index pages from the OS page cache.

Because plain files and SQLite share no cross-store ACID transaction,
`ProviderBlobStore` commits to **Model 3 (Write-Ahead Blob, Pointer-Last)** from
[fsqlite#12](https://github.com/jlevy/fsqlite/pull/12), layered over Metabrowser’s
upstream-canonical disposable cache semantics:

1. **Write-ahead blob (lock-free, outside any SQLite transaction):** serialize the
   validated Pydantic payload, compute its SHA-256 digest `h`, write and `fsync` to a
   private `0600` temp file under `pulls/blobs/.tmp/<uuid>`, and publish atomically into
   a 256-bucket content-addressed directory `pulls/blobs/<h[0:2]>/<h>.json` via
   no-replace link or atomic rename plus parent-directory `fsync`, unlinking the temp
   file. On `EEXIST` (identical content already present), apply the **ABA dedup guard**:
   update `mtime` with `os.utime` (`utimensat`) and re-`stat` the target so concurrent
   deferred garbage collection cannot unlink a resurrected hash before step 2 commits.
2. **Pointer-last CAS commit (short SQLite `BEGIN IMMEDIATE`):** inside
   `catalog.sqlite3`, re-verify the source identity and all writer
   preconditions—`expected` revision or `metadata_only` comparison retention
   (`write_pull_record`), `previous.revision` and `rate_limit_holds`
   (`repository_snapshot.publish_revision`), or `kept_observation` pairing
   `<n>.checks.json` with `pull_status.listed_at` (`pull_status_store.py`)—then upsert
   the pointer row in
   `blob_meta(kind, entity_key, revision, blob_sha256, byte_size, reader, observed_at, meta_json)`
   and `COMMIT`.
3. **Post-commit cleanup and crash safety:** if the CAS replaced an older `blob_sha256`
   no longer referenced by any `blob_meta` row, unlink it on a best-effort basis after
   `COMMIT`; periodic sweeps remove unreferenced blobs older than a grace period via
   `pulls/blobs/.trash/`. A crash before step 2 leaves at worst a harmless orphan blob;
   a superseded writer can never overwrite the winning writer’s payload; and a committed
   `blob_meta` or `pull_status` row can never point to a missing, partial, or mismatched
   payload. If a pointed blob is missing or fails schema validation on read,
   `ProviderBlobStore` downgrades cleanly to a cache miss.

Routes that currently inspect `os.lstat` on flat Tier 2 files (`pull_route.py`,
`pull_files_route.py`, `pull_stack_change.py`, `pull_stack.py`, `pull_labels.py`)
instead key their in-process memos and ETags on `blob_meta.revision` and `blob_sha256`,
preserving fast unchanged-read behavior while eliminating torn metadata-and-file pairs.

### Honest `flock` Boundary: What Changes and What Must Stay

Eliminating `flock` indiscriminately across all of Metabrowser would break real kernel
invariants in the Git mirror cache.
This design draws an explicit, honest boundary:

- **Eliminated completely:**
  - All eighteen GitHub plugin `source_alias_lock` sites across ten modules
    (`pull_catalog.py`, `pull_record.py`, `pull_status_store.py`, `pull_core_cache.py`,
    `pull_list.py`, `pull_list_refresh.py`, `pull_status_scan.py`, `pull_timeline.py`,
    `pull_stack_retained.py`, and `repository_snapshot.py`). SQLite WAL
    `BEGIN IMMEDIATE` handles multi-process serialization directly, `ProviderBlobStore`
    writes blobs lock-free, and rare maintenance operations (post-backfill `VACUUM`,
    `clear_pulls`, and `< 3.51.3` passive checkpoints) use a short `DirLock` in
    `sources/<slug>/pulls/.maintenance.lock`.
  - `sqlite_access.PROCESS_HANDLES` (replaced by pooled long-lived connections and
    FD-free privacy re-verification).
  - Unmanaged `sqlite3.connect` calls in `builtin_plugins/softschema/indexer.py`.
- **Explicitly kept as kernel `flock`:**
  - Core Git-cache locks in `src/metabrowser/cache/locks.py`: `store_fetch_lock`,
    `staging_entry_lock`, `use.lock` (`f04` shared cache-use lease), and the core
    hierarchy locks (`home.lock`, `source_alias_lock` for `source.yml` and
    `store-alias.yml` publication in `cache/acquire.py` and `cache/layout.py`, and
    `repository_store_lock`).
  - Two kernel properties make `DirLock` an invalid replacement here:
    1. **Subprocess descriptor inheritance across `SIGKILL`.** `git fetch` and
       `git clone` children inherit `store_fetch_lock` and `use.lock` open file
       descriptions (`CacheLock.descriptor` and `storage_lease.inherited_cache_use`), so
       locks stay held while Git writes into `repository.git` even if the parent `metab`
       process receives `SIGKILL`. A `mkdir` lock owned by the parent’s PID would be
       reclaimed as dead while the child `git` process is still mutating the bare store.
    2. **Shared read-only admission on `chmod 500` cache roots.** `use.lock` opens
       `O_RDONLY` and takes `LOCK_SH` so cached mirrors still serve from a read-only
       cache root (`tests/golden/cli-cache-readonly-miss.txt`). A `mkdir`-based
       `DirLock` requires write permission on the parent directory and cannot serve a
       read-only cache hit.
- **Orthogonal cloud-agent NFS `$HOME` fix (Phase 4):**
  - Removing `flock` from SQLite does **not** make live SQLite WAL safe on NFS, SMB, 9p,
    or unverified FUSE mounts, because SQLite WAL itself requires coherent POSIX
    `fcntl()` byte-range locks and coherent cross-process `mmap(MAP_SHARED)` on `-shm`
    ([fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)).
  - Instead, Phase 4 adds a fast (`< 1 ms`), read-only OS mount-locality check:
    - **macOS:** `statfs()` `f_flags & MNT_LOCAL` and `f_fstypename` excluding network
      and FUSE types (`nfs`, `smbfs`, `afpfs`, `webdav`, `osxfuse`, `macfuse`).
    - **Linux:** `/proc/self/mountinfo` selecting the **last** matching mount prefix
      using `len(mount) >= len(best)` (never strict `>`, so over-mounts such as
      `overlay` or `nfs4` shadow underlying `rootfs` or `ext4`), classifying `nfs`,
      `nfs4`, `cifs`, `smb3`, `9p`, `fuse.sshfs`, `fuse.gcsfuse`, `fuse.s3fs`, `autofs`,
      and unverified FUSE types as non-local.
  - When the default `~/.cache/metabrowser` is non-local and the user did not set an
    explicit `METABROWSER_CACHE_DIR`, Metabrowser automatically relocates the disposable
    cache to a verified owner-only (`0700`, `O_NOFOLLOW`, `st_uid == os.getuid()`) local
    directory under `$XDG_RUNTIME_DIR/metabrowser-cache` or
    `/tmp/metabrowser-cache-<uid>` and logs one diagnostic note.
    Both kernel `flock` for Git mirrors and SQLite WAL for provider caches then run at
    full speed on local disk.
  - When no local writable directory exists (or an explicit `METABROWSER_CACHE_DIR`
    points to a non-local mount), provider SQLite caches degrade cleanly to
    process-local `:memory:` indexes paired with lock-free blobs rather than corrupting
    WAL.
  - On `~/.config/metabrowser/` (`src/metabrowser/recent_targets.py` and
    `src/metabrowser/user_settings.py`), which is small Tier 0 user configuration that
    should remain in `$HOME` even on NFS, Phase 4 replaces `flock` with `DirLock`
    (`mkdir` with atomic `owner.json` containing
    `{host, boot_id, pid, pid_start, token, created_at, heartbeat_at}`, instant
    same-host `ESRCH` or `pid_start` dead-PID reclaim via atomic rename-aside,
    cross-host heartbeat expiry, and token-checked release).
    Plain local-folder browsing then works on an NFS `$HOME` with zero `flock` failures.

### Core Technical Mechanisms

#### Hardened Local SQLite WAL Profile (`src/metabrowser/cache/local_sqlite.py`)

A new consumer-agnostic module `src/metabrowser/cache/local_sqlite.py` becomes the
single entry point for every SQLite database Metabrowser owns (`catalog.sqlite3` and
`softschema`’s collection cache).
Every writable connection applies `sqlite_access.apply_settings`
(`SQLITE_DBCONFIG_DEFENSIVE`, `trusted_schema=OFF`, `cell_size_check=ON`, `mmap_size=0`,
and named `SQLITE_LIMIT_*` bounds) plus the hardened WAL profile:

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;
PRAGMA temp_store = MEMORY;
PRAGMA cache_size = -4096;
PRAGMA wal_autocheckpoint = 1000; -- gated on library_version() >= (3, 51, 3)
```

Five concurrency and lifecycle rules are enforced by construction inside
`local_sqlite.py`:

1. **SQLite `>= 3.51.3` autocheckpoint gate.** SQLite `3.51.3` fixed the rare
   `3.7.0`–`3.51.2` WAL-reset race when two processes open and checkpoint concurrently
   ([fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)). Metabrowser’s managed
   Python 3.14 environment ships SQLite `3.53.1`, but `pyproject.toml` supports Python
   `>= 3.12,<4.0`, where system-linked SQLite can be older.
   `local_sqlite.py` checks `sqlite_access.library_version() >= (3, 51, 3)`: on
   `>= 3.51.3`, it sets `PRAGMA wal_autocheckpoint = 1000` (keeping steady-state WAL
   near ~4 MiB); on older libraries, it sets `PRAGMA wal_autocheckpoint = 0` and runs
   `PRAGMA wal_checkpoint(PASSIVE)` under the per-database `DirLock` maintenance lock
   whenever `-wal` grows past the page threshold.
2. **`isolation_level=None` and `BEGIN IMMEDIATE` with jittered retry.** Every write
   helper opens connections with `isolation_level=None`, starts every write transaction
   with explicit `BEGIN IMMEDIATE` (preventing `BEGIN DEFERRED` read-to-write upgrade
   deadlocks that bypass `busy_timeout`), and wraps commits in bounded jittered retries
   on `SQLITE_BUSY` and `SQLITE_BUSY_SNAPSHOT` (5 ms to 100 ms backoff, capped at 5 s).
   No network call, `gh` invocation, or Git subprocess ever runs inside a transaction.
3. **Read connection discipline.** Read helpers apply `PRAGMA query_only = ON`,
   `sqlite_access.bound_work` opcode budgets, and `BEGIN` snapshots closed promptly so
   no idle reader pins the WAL against checkpointing.
4. **Post-backfill `VACUUM` and `PRAGMA optimize`.** Clean pool shutdown runs
   `PRAGMA optimize`. Once a descending-key bulk backfill finishes and row count exceeds
   5,000 (recorded in `repo_ops` so it runs once per backfill epoch), the worker runs a
   one-shot `VACUUM` under the maintenance `DirLock`, reclaiming ~48% of B-tree split
   bloat. Portable single-file copies (including test snapshots) use `VACUUM INTO` rather
   than raw file copies of live WAL files.
5. **Strict schema admission.** Connections continue to verify `PRAGMA user_version` and
   declared versions fail-closed (`NewerCatalogError` and `UnknownCatalogError`), never
   replacing a newer or unreadable database.

#### Connection Lifecycle and Safe Elimination of `PROCESS_HANDLES`

`LocalSqlitePool` maintains at most one long-lived write connection and a bounded read
connection per `(home_dev, home_ino, relative_path)` key within a process:

- **Deterministic teardown:** Pooled connections close on `cache_use_scope` exit (via a
  close-callback hook registered in `src/metabrowser/storage_lease.py`), on
  `clear_pulls`, on `os.register_at_fork(after_in_child=...)`, on observed
  `(st_dev, st_ino)` replacement, and between tests in `tests/conftest.py`.
- **Cold `0 -> 1` admission:** When no connection in this process is open on the target
  database, full `O_NOFOLLOW` open, privacy check, header inspection, and close run
  **before** `sqlite3.connect` is called.
  Zero locks are held in this process during that window, so closing the admission
  descriptor cannot drop any lock.
- **Hot per-call re-verification with zero file opens or closes:** Once a connection is
  open in the pool, every subsequent read or write re-verifies owner-only privacy
  without opening or closing any file descriptor on the database or its sidecars.
  `src/metabrowser/home.py` adds `PrivateDirectory.verify_entry(name)` inside
  `private_directory(home, directory, shared="refuse")`:
  - It calls `os.stat(name, dir_fd=self._fd, follow_symlinks=False)` to verify regular
    file (`stat.S_ISREG`), `st_uid == os.geteuid()`, `(st_mode & 0o077) == 0`,
    `st_nlink == 1`, and matching `(st_dev, st_ino)`.
  - On macOS, it calls
    `home._foreign_grants(None, PrivateStorageLocation.ENTRY, self._path / name)`, which
    already invokes `acl_get_link_np` by path without following symlinks and without
    opening a descriptor.
  - It checks `catalog.sqlite3`, `catalog.sqlite3-wal` (if present), and
    `catalog.sqlite3-shm` (if present) under the single verified directory walk
    (preserving `test_catalog_and_its_journal_files_share_one_directory_verification`).
  - If any entry became shared, symlinked, hard-linked, ACL-granted, or replaced by a
    new inode, the pooled connection is refused (or closed on inode change) without ever
    closing an ad-hoc raw FD while an active lock is held.

Because zero ad-hoc FDs are opened or closed on active SQLite files or `-shm` while any
connection is open, POSIX `fcntl` locks are never dropped, descriptor counts stay `O(1)`
per active repository regardless of request overlap, and `sqlite_access.PROCESS_HANDLES`
is deleted.

#### Four-Case Read-Only and Zero-Side-Effect `GET` WAL Matrix

[fsqlite#12](https://github.com/jlevy/fsqlite/pull/12) focused on writable local caches;
Metabrowser adds two stricter invariants that every `GET` route must satisfy:

1. Serving from a read-only cache root (`chmod 500`,
   `tests/golden/cli-cache-readonly-miss.txt`) must succeed without creating files.
2. Cache-only `GET` requests must leave zero filesystem side effects
   (`_fingerprint(repository.home) == before` in `tests/test_github_pull_list.py`).

Naive `sqlite3.connect("...?mode=ro")` violates both when a WAL database is quiescent or
crashed because SQLite tries to create or rewrite `-shm` beside the database.
`local_sqlite.py` closes this gap with a four-case read-only access matrix (reusing the
observation primitives in `sqlite_access.py`):

| Case | On-Disk State | How `GET` Opens | Side Effects and Read-Only Behavior |
| --- | --- | --- | --- |
| **1. Active local pool** | This process already holds a pooled connection to `(st_dev, st_ino)` | Reuse the pooled read connection after FD-free `PrivateDirectory.verify_entry` | Creates zero files, sees all committed WAL frames; if the pool only exists because a writer or earlier live reader opened it, no new sidecar is created |
| **2. Quiescent WAL** | No `-wal` file, or `-wal` size `<= WAL_HEADER_BYTES` (no frames) | Open `?mode=ro&immutable=1` with pre-read and post-read `stat` and header validation (retrying on concurrent change, skipping racy mtime windows) | Creates zero files, writes zero bytes, succeeds on `chmod 500` and `ST_RDONLY` mounts |
| **3. Live dirty WAL** | `-wal` has frames AND `-shm` exists with a live external holder (`F_GETLK` on `SHM_DMS_BYTE`, probed on `0 -> 1` while zero connections are open in this process) | Open `?mode=ro` directly against the live `-wal` and existing `-shm` (falling through to Case 4 on `SQLITE_READONLY`, `EACCES`, or `EROFS`) | Sees all live WAL frames, creates zero files; works on `chmod 500` directories whose existing files remain owner-readable and writable |
| **4. Crashed or unwritable dirty WAL** | `-wal` has frames and `-shm` is absent or has no live holder (`SHM_DMS_BYTE` unlocked), OR Case 3 failed with read-only permissions | Copy main DB and `-wal` into a private `0700` `$TMPDIR` folder (reusing `sqlite_access._private_copy` and its `COPY_MAX_BYTES` bound), validate unchanged source stats, read from the private copy, and delete it | Leaves the cache directory byte-for-byte untouched on `GET` and on read-only mounts; if main plus `-wal` exceeds `COPY_MAX_BYTES`, degrades cleanly to a cache miss until the next `POST` writer opens RW and recovers `-shm` |

Note on Case 3 and `_fingerprint`: on a writable directory where a live external writer
already created `-shm`, opening `?mode=ro` maps the existing `-shm` without creating
files or modifying `catalog.sqlite3` or `-wal`; if a strict zero-mutation `GET` must not
even update `-shm` access metadata when no local writer is active, Case 2 handles every
checkpointed catalog and Case 4 handles every uncheckpointed orphan WAL.

#### Cross-Release Safety Without a Cache Layout Bump (`CATALOG_SCHEMA = 4`)

No `f04` `layout.yml` bump is required.
Already-released builds (`<= 0.17.0`) enforce this exact order inside
`pull_catalog._admit`:

1. Read the first 100 bytes (`HEADER_BYTES`) of `catalog.sqlite3`.
2. When `header[18:20] != b"\x01\x01"` (which is true for WAL, `b"\x02\x02"`), **first**
   call `_refuse_newer("catalog schema", int.from_bytes(header[60:64]), CATALOG_SCHEMA)`
   where `header[60:64]` is SQLite’s big-endian `PRAGMA user_version`.
3. Only if `user_version <= 3` does the older build raise
   `UnknownCatalogError(..., wal=True)`.

Bumping `CATALOG_SCHEMA` from `3` to `4` therefore guarantees that every already-shipped
Metabrowser release immediately recognizes a WAL catalog as `newer_cache` (“catalog
schema 4, where this release reads up to 3”), makes zero GitHub API calls, and leaves
the database and its `-wal`/`-shm` sidecars completely untouched.

In the forward direction, the first writer in this release upgrades an existing v3 (or
v1) rollback-mode catalog in place:

1. Open RW, verify the exact v1 or v3 schema, run `PRAGMA journal_mode = WAL`, add the
   new indexed columns, FTS5 virtual table and sync triggers, operational tables, and
   `blob_meta`, backfill scalar columns and `pulls_fts` from existing `pulls.body` JSON
   inside one transaction, set `PRAGMA user_version = 4`, and `COMMIT`.
2. Cached pull-request rows, `pull_status` rows, and the checkpoint survive intact with
   zero GitHub refetches.
3. Superseded legacy tiny sidecar JSON files in `sources/<slug>/pulls/` are migrated or
   swept cleanly (and `clear_pulls` continues to remove everything under
   `sources/<slug>/pulls/`).

#### `CATALOG_SCHEMA = 4` Schema, Indexed Lookups, FTS5, and Warm RAM Overlay

`catalog.sqlite3` (`CATALOG_SCHEMA = 4`) keeps `checkpoint`, `pulls`, and `pull_status`
and adds indexed columns, FTS5, operational tables, and the `ProviderBlobStore` index:

```sql
-- Existing structural checkpoint (untouched by operational writes)
CREATE TABLE checkpoint(
    id INTEGER PRIMARY KEY CHECK(id = 1),
    value TEXT NOT NULL
);

-- Pull requests with indexed scalar columns extracted on write
CREATE TABLE pulls(
    number INTEGER PRIMARY KEY,
    state TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    head_repository TEXT NOT NULL DEFAULT '',
    head_ref TEXT NOT NULL DEFAULT '',
    draft INTEGER NOT NULL DEFAULT 0,
    merged_at TEXT,
    body TEXT NOT NULL
);
CREATE INDEX pulls_updated_number ON pulls(updated_at DESC, number DESC);
CREATE INDEX pulls_state_updated_number ON pulls(state, updated_at DESC, number DESC);
CREATE INDEX pulls_head_repo_number ON pulls(head_repository COLLATE NOCASE, number DESC);
CREATE INDEX pulls_author_number ON pulls(author COLLATE NOCASE, number DESC);

-- External-content FTS5 index synced via triggers
CREATE VIRTUAL TABLE pulls_fts USING fts5(
    title,
    author,
    head_ref,
    content='pulls',
    content_rowid='number',
    tokenize='unicode61'
);

-- Existing per-PR operational status (decoupled from checkpoint.revision)
CREATE TABLE pull_status(
    number INTEGER PRIMARY KEY,
    head TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    body TEXT NOT NULL
);

-- Consolidated tiny sidecar operational metadata (decoupled from checkpoint.revision)
CREATE TABLE pull_ops(
    kind TEXT NOT NULL,
    number INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (kind, number)
);
CREATE TABLE repo_ops(
    key TEXT PRIMARY KEY,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    body TEXT NOT NULL
);

-- Model 3 pointer and CAS index for Tier 2 ProviderBlobStore files
CREATE TABLE blob_meta(
    kind TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    revision TEXT NOT NULL,
    blob_sha256 TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    reader TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (kind, entity_key)
);
CREATE INDEX blob_meta_sha ON blob_meta(blob_sha256);
```

Query and caching improvements unlocked directly by this schema:

- **`catalog_heads`:** switches from a full `json_extract` scan across up to
  `_HEADS_SCAN_ROWS` rows (102 ms at 50,000 rows) to an indexed lookup on
  `pulls_head_repo_number`, eliminating the scan bottleneck entirely.
- **`catalog_search`:** keeps the primary-key exact and prefix `#<number>` fast path,
  uses `pulls_fts` for word and prefix queries (sub-5 ms at 50,000 rows instead of 62 to
  93 ms Python UDF scans), and retains a bounded fallback when a query uses non-prefix
  substring punctuation that `unicode61` tokenization does not match.
- **Warm RAM `(epoch, revision)` overlay:** long-lived server processes keep a bounded
  in-memory projection keyed on `(home_identity, slug, epoch, revision)` (and cleared
  when `cache_use_epoch` changes).
  Each `GET` checks the 1-row `checkpoint` table (or SQLite `PRAGMA data_version` on the
  pooled read connection) and serves hot windows and head maps from RAM in microseconds
  while cold CLI commands hit SQLite directly in `< 1 ms` with ~0.1 MiB RAM.
- **Forward headroom for Repository Pulse and Issues:** subsequent schema revisions
  (`CATALOG_SCHEMA = 5+`) add `repo_metadata`, append-only `commit_attributions`,
  `contributor_profiles`, `repo_activity`, `issues`, and `issues_fts` in the same
  per-source `catalog.sqlite3` database under the same `LocalSqlitePool` and
  `ProviderBlobStore`.

#### SoftSchema Indexer Migration

`CollectionIndex._load` and `CollectionIndex._save` in
`src/metabrowser/builtin_plugins/softschema/indexer.py` move off raw `sqlite3.connect`
onto `cache/local_sqlite.py`, gaining WAL mode, `busy_timeout = 5000`,
`BEGIN IMMEDIATE`, `sqlite_access.apply_settings`, owner-only `home.py` verification,
and deterministic cleanup on `_reset` and `cache_use_scope` exit.

## Key Decisions

### SC-1: Single Per-Source `catalog.sqlite3` Versus Separate Databases per Feature

- **Option A (Recommended):** Host pull requests, consolidated operational sidecars,
  `blob_meta`, and future Repository Pulse (`repo_metadata`, `commit_attributions`,
  `contributor_profiles`, `repo_activity`) and Issues (`issues`, `issues_fts`) tables in
  one per-source `sources/<slug>/pulls/catalog.sqlite3` (`CATALOG_SCHEMA = 4+`).
- **Option B:** Keep separate SQLite files per feature (`catalog.sqlite3`,
  `issues.sqlite3`, `pulse.sqlite3`).
- **Trade-offs:** Metabrowser’s connections enforce `SQLITE_LIMIT_ATTACHED = 0`
  (`sqlite_access.ATTACHED_LIMIT`), so separate databases cannot join in SQL. A single
  per-source database supports unified `#N` and FTS5 Quick Search across pull requests
  and issues, direct SQL contributor-to-PR-to-issue joins for Repository Pulse, one
  `LocalSqlitePool` entry per repository, one WAL checkpoint budget, and one teardown
  path in `clear_pulls`. Separate files avoid schema version coordination between
  features at the cost of multiplied connections, `-wal`/`-shm` sidecars, and in-Python
  cross-store joins.
  [Repository Pulse](../active/plan-2026-12-14-repository-pulse-and-overview.md) already
  aligns its draft with Option A, revisiting separate databases only if Option B is
  chosen.

### SC-2: Kernel `flock` Boundary for Core Git-Cache Locks

- **Option A (Recommended):** Remove all eighteen GitHub `source_alias_lock` sites and
  `PROCESS_HANDLES`, keep kernel `flock` strictly for core Git-cache locks
  (`store_fetch_lock`, `staging_entry_lock`, `use.lock`, and core hierarchy locks in
  `cache/locks.py`), and solve cloud-agent NFS `$HOME` environments via automatic
  local-disk cache relocation (Phase 4).
- **Option B:** Replace every `flock` in `cache/locks.py` with `DirLock`.
- **Trade-offs:** Option B breaks two core guarantees by construction: `git fetch` and
  `git clone` subprocesses inherit `flock` descriptors so locks outlive a `SIGKILL`ed
  parent, and `use.lock` relies on read-only `O_RDONLY` `LOCK_SH` admission to serve
  cached mirrors from `chmod 500` cache roots
  (`tests/golden/cli-cache-readonly-miss.txt`). Option A removes `flock` from every
  high-frequency provider and SQLite path while preserving core Git safety and read-only
  cache hits.

### SC-3: Consolidating All Eleven Tiny Sidecar JSON Families Into SQLite

- **Option A (Recommended):** Consolidate all eleven `< 4 KiB` GitHub sidecar JSON
  families into `pull_ops` and `repo_ops` inside `catalog.sqlite3`, decoupled from
  `checkpoint.revision`.
- **Option B:** Leave tiny sidecars as per-PR files on disk and only move
  `catalog.sqlite3` to WAL.
- **Trade-offs:** Option B leaves the measured 40× APFS/ext4 block amplification (17.50
  MiB allocated for 0.44 MiB payload across 36 repos) and leaves `source_alias_lock` or
  per-file CAS boilerplate across ten modules.
  Option A eliminates the inode and block waste, gives transactional pairing between
  operational stamps and `blob_meta` pointers, and keeps `checkpoint.revision`
  untouched.

### SC-4: Sequencing Cloud-Agent NFS `$HOME` Auto-Relocation and `~/.config` `DirLock`

- **Option A (Recommended):** Ship NFS `$HOME` mount detection, automatic local cache
  relocation, `:memory:` degraded fallback, and `~/.config` `DirLock` as an orthogonal
  fourth pull request (Phase 4) after Phases 1 through 3 land.
- **Option B:** Bundle Phase 4 into Phase 1 as a hard prerequisite for Repository Pulse.
- **Trade-offs:** Phases 1 through 3 already eliminate SQLite contention,
  `PROCESS_HANDLES`, sidecar block waste, and slow scans on every local macOS and Linux
  workstation and immediately unblock Repository Pulse.
  Phase 4 touches core cache root resolution (`home.py`, `cache/probe.py`) and user
  configuration locking (`recent_targets.py`, `user_settings.py`), so isolating it in
  its own reviewable pull request keeps blast radius small and avoids delaying Pulse.

## Implementation Plan

Work splits into three focused prerequisite phases (one pull request per phase) plus one
optional orthogonal phase.

### Phase 1: Local SQLite WAL Engine, FD-Free Privacy Check, and `CATALOG_SCHEMA = 4` (Merged: Pull Request [#1126](https://github.com/jlevy/metabrowser/pull/1126), `mb-8bfc`)

- [x] Add `PrivateDirectory.verify_entry(name)` in `src/metabrowser/home.py` using
  `os.stat(name, dir_fd=self._fd, follow_symlinks=False)` and macOS
  `_foreign_grants(None, ...)` (`acl_get_link_np`), verifying privacy and
  `(st_dev, st_ino)` with zero file opens or closes.
- [x] Add `src/metabrowser/cache/local_sqlite.py` implementing `LocalSqlitePool`, the
  hardened WAL PRAGMA profile, the `library_version() >= (3, 51, 3)`
  `wal_autocheckpoint` gate, `isolation_level=None` with `BEGIN IMMEDIATE` and jittered
  `SQLITE_BUSY` retry, the four-case read-only and zero-side-effect `GET` WAL matrix,
  `DirLock` for coarse maintenance (`VACUUM`, `clear_pulls`, and `< 3.51.3` passive
  checkpoints), `PRAGMA optimize` on close, and `VACUUM INTO` snapshot export.
- [x] Wire pool teardown into `cache_use_scope` exit in
  `src/metabrowser/storage_lease.py`, `os.register_at_fork(after_in_child=...)`,
  `clear_pulls`, and `tests/conftest.py`.
- [x] Upgrade `src/metabrowser/builtin_plugins/github/pull_catalog.py` to
  `CATALOG_SCHEMA = 4` in WAL mode with in-place v1/v3-to-v4 migration, remove
  `pull_catalog.py`’s four `source_alias_lock` call sites, remove
  `pull_list_refresh._confirm_missing_checkpoint`, and delete
  `sqlite_access.PROCESS_HANDLES`.
- [x] Migrate `src/metabrowser/builtin_plugins/softschema/indexer.py` onto
  `cache/local_sqlite.py`.
- [x] Update affected catalog tests (`tests/test_github_pull_list.py`,
  `tests/test_github_pulls_panel_session.py`, `tests/test_github_pull_catalog_locks.py`,
  `tests/test_cache_permissions.py`) and add multi-process contention, four-case
  read-only WAL, and symlinked `-wal`/`-shm` tests.

### Phase 2: `ProviderBlobStore` and Consolidation of All Eleven Tiny Sidecar Families (Merged: Pull Request [#1127](https://github.com/jlevy/metabrowser/pull/1127), `mb-k3sd`)

- [x] Add `src/metabrowser/cache/provider_blobs.py` implementing `ProviderBlobStore`
  under Model 3 (Write-Ahead Blob, Pointer-Last) with sharded `blobs/<h[0:2]>/<h>.json`
  files, ABA `utimensat` dedup guard, SQLite `BEGIN IMMEDIATE` CAS in `blob_meta`,
  post-commit unlink, and grace-period orphan sweep.
- [x] Add `pull_ops`, `repo_ops`, and `blob_meta` tables to `catalog.sqlite3`
  (`CATALOG_SCHEMA = 5`, decoupled from `checkpoint.revision`).
- [x] Migrate all eleven tiny sidecar JSON families (`pull_record.py`, `pull_list.py`,
  `pull_status_store.py`, `pull_snapshot_cache.py`, `pull_stack_retained.py`,
  `pull_core_cache.py`, `pull_catalog.py`, `pull_status_scan.py`) into `pull_ops` and
  `repo_ops`, updating `_file_stamp` and `os.lstat` checks in `pull_snapshot.py` and
  `pull_stack_retained.py` to use SQLite row versions.
- [x] Migrate all Tier 2 GitHub blobs (`<n>.json`, `<n>.files.json`, `<n>.checks.json`,
  `<n>.core.json`, `<n>.timeline.json`, `stacks.json`, `labels.json`) and
  `repository_snapshot.publish_revision` onto `ProviderBlobStore`, removing all
  remaining `source_alias_lock` imports under `src/metabrowser/builtin_plugins/github/`.
- [x] Update `clear_pulls` to close pooled connections and clear `pulls/` under the
  per-source maintenance `DirLock`, update
  [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md) and
  [Repository Cache](../../architecture/arch-repository-cache.md), and update affected
  tests (`tests/test_github_drawn_from_disk.py`, `tests/test_github_pulls.py`,
  `tests/test_github_pull_snapshot.py`, `tests/test_github_checkout.py`,
  `tests/test_github_comparison_recovery.py`, `tests/test_cli_github_labels_golden.py`).

### Phase 3: Indexed Columns, FTS5 Search, Warm RAM Overlay, and Post-Backfill `VACUUM` (Merged: Pull Request [#1129](https://github.com/jlevy/metabrowser/pull/1129), `mb-jkfb`)

- [x] Populate indexed scalar columns (`title`, `author`, `head_repository`, `head_ref`,
  `draft`, `merged_at`), indexes (`pulls_head_repo_number`, `pulls_author_number`), and
  external-content `pulls_fts` (`CATALOG_SCHEMA = 6`, maintained explicitly inside
  `_commit`’s `BEGIN IMMEDIATE` transaction for deterministic `trusted_schema = OFF`
  compatibility across SQLite builds, backfilling from `pulls.body` during upgrade).
- [x] Rewrite `catalog_heads` to use `pulls_head_repo_number` and `catalog_search` to
  use `pulls_fts` alongside exact/prefix `#<number>` lookups and a bounded scalar
  `pulls.title` substring fallback.
- [x] Add the bounded process-local `(epoch, revision)` warm RAM overlay keyed by
  `(home_identity, slug, epoch, revision)` and invalidated on checkpoint or
  `cache_use_epoch` change.
- [x] Add one-shot post-backfill `VACUUM` + `PRAGMA wal_checkpoint(TRUNCATE)` under
  maintenance `DirLock` once bulk descending backfill completes above 5,000 rows,
  measure against 50,000-row catalogs (`66.98 MiB` → `39.27 MiB`, `−41.4%`; FTS5 search
  `0.434 ms`–`1.840 ms`; warm overlay `0.293 ms`–`0.337 ms`), and record the
  measurements beside the constants in `pull_catalog.py`.

### Phase 4 (Optional, Orthogonal): Cloud-Agent NFS `$HOME` Auto-Relocation and `~/.config` `DirLock` (`mb-9jfz`)

- [ ] Add read-only OS mount-locality detection (`statfs` `MNT_LOCAL` on macOS;
  `/proc/self/mountinfo` last longest prefix with `>=` on Linux) in
  `src/metabrowser/cache/mount_locality.py` (or `home.py`).
- [ ] Auto-relocate non-local default `~/.cache/metabrowser` (when
  `METABROWSER_CACHE_DIR` is unset) to a verified `0700` local directory under
  `$XDG_RUNTIME_DIR/metabrowser-cache` or `/tmp/metabrowser-cache-<uid>` with one
  diagnostic note, and wire `:memory:` degraded mode for provider SQLite caches when no
  local writable disk exists or an explicit override targets a non-local mount.
- [ ] Replace `flock` in `src/metabrowser/recent_targets.py` and
  `src/metabrowser/user_settings.py` with `DirLock` (reusing `local_sqlite.py`’s
  `DirLock` with `owner.json`, same-host `ESRCH`/`pid_start` instant reclaim, heartbeat
  expiry, and token-checked release), and skip the subprocess `flock` fork in
  `src/metabrowser/cache/probe.py` when mount inspection already proves a root
  non-local.

## Testing Strategy

### Existing Tests Requiring Updates or Verification

- `tests/test_github_pull_list.py`: update the pinned `CATALOG_SCHEMA` shape table, keep
  `_fingerprint(repository.home) == before` strict across all cache-only `GET` tests,
  replace the WAL-is-`unknown_cache` fixture cases with genuine unreadable-version cases
  (such as a renamed `checkpoint` view or non-JSON checkpoint), and add v3-to-v4
  in-place upgrade tests verifying zero lost rows and older-release `header[60:64]`
  `newer_cache` refusal.
- `tests/test_github_pulls_panel_session.py`: replace the `write_ahead_log`
  `unknown_cache` fixture with an unreadable-versions case and replace raw
  `catalog.read_bytes()`/`catalog.write_bytes()` snapshot restoration with WAL-safe
  `VACUUM INTO` / pool-closed restore helpers.
- `tests/test_github_pull_catalog_locks.py`: verify concurrent readers and refused reads
  never drop an active writer’s POSIX lock after `PROCESS_HANDLES` is removed, and
  assert that sustained overlapping requests keep process open-FD count bounded (`O(1)`
  rather than growing with request count).
- `tests/test_github_drawn_from_disk.py`: verify every Pulls, pull-request, and stack
  surface still renders offline from disk with zero network calls across the WAL
  catalog, SQLite operational tables, and `ProviderBlobStore`.
- `tests/golden/cli-cache-readonly-miss.txt`: verify read-only cache root hits keep
  passing through `use.lock` `LOCK_SH` and the four-case read-only WAL path without
  mutating disk.
- `tests/test_cache_permissions.py`: test `PrivateDirectory.verify_entry` on regular
  files, symlinks, shared modes, extra hard links, and macOS extended ACLs
  (`acl_get_link_np`), preserving single ancestor verification per catalog access.
- `tests/test_github_pulls.py`, `tests/test_github_pull_snapshot.py`,
  `tests/test_github_checkout.py`, `tests/test_github_comparison_recovery.py`, and
  `tests/test_cli_github_labels_golden.py`: adapt direct file-path assertions to
  `ProviderBlobStore` and SQLite operational table helpers where tests inspect internal
  storage layout.

### New Tests to Add

- **Multi-process WAL contention stress test:** spawn concurrent writer processes
  committing catalog pages (`publish_page`), operational statuses
  (`write_pull_statuses`), and `ProviderBlobStore` updates while reader processes
  continuously call `catalog_window`, `catalog_search`, and `catalog_heads`; assert zero
  `SQLITE_BUSY` / `"database is locked"` errors and consistent snapshots.
- **Four-case read-only and zero-side-effect `GET` WAL matrix:** dedicated tests for
  Case 1 (active pooled connection), Case 2 (quiescent `immutable=1` plus pre/post
  `stat` change retry), Case 3 (live external `-wal` and `-shm` on a `chmod 500`
  directory via `?mode=ro`), and Case 4 (crashed `-wal` without `-shm` via bounded
  `$TMPDIR` copy, plus oversized `> COPY_MAX_BYTES` degrade-to-miss), asserting
  `_fingerprint(home) == before` on every cache-only `GET`.
- **Symlinked, shared, and ACL-granted `-wal`/`-shm` admission under active writes:**
  inject untrusted `-wal` and `-shm` entries while another thread holds
  `BEGIN IMMEDIATE`, asserting refusal with zero lock drops and zero mutations.
- **`ProviderBlobStore` Model 3 concurrency and crash tests:** prove a superseded CAS
  writer never overwrites the winning writer’s blob, an interrupted step 1 orphan leaves
  committed pointers intact and is swept past the grace period, and the ABA `utimensat`
  dedup guard protects resurrected hashes from concurrent GC.
- **SQLite `< 3.51.3` fallback test:** monkeypatch `sqlite_access.library_version` to
  `(3, 51, 2)` and verify `wal_autocheckpoint = 0` plus passive checkpointing under
  `DirLock`.
- **`softschema/indexer.py` concurrency and privacy test:** concurrent collection
  refreshes and refusal of shared/symlinked cache files.
- **Phase 4 mount-locality and `DirLock` tests:** `/proc/self/mountinfo` fixture tests
  including over-mount `>=` shadowing, macOS `statfs` locality check, `DirLock` instant
  same-host `ESRCH` dead-PID reclaim after `SIGKILL`, token-checked release guard, and
  `:memory:` degraded fallback.

### CLI Parity and Verification Gate

This plan adds no new HTTP routes or CLI flags; all existing `/api/plugin/github/*`
routes, `metab --api` commands, and golden transcripts remain the functional parity
surface ([Parity Registry](../../architecture/arch-parity-registry.md)). Each phase must
pass `make verify` (formatting, lint, type checks, public hygiene, unit/session tests,
goldens, dependency audits, and wheel smoke tests) before merge.

## Rollout Plan

- **Zero-migration upgrade:** `layout.yml` remains at `f04`. Existing `v3` (and `v1`)
  rollback catalogs upgrade in place to `CATALOG_SCHEMA = 4` on the first write, keeping
  cached pull-request rows and checkpoints.
  Already-released Metabrowser versions (`<= 0.17.0`) safely read `header[60:64]`
  (`user_version = 4`), report `newer_cache`, and leave the WAL database untouched.
- **Disposable cleanup:** Legacy tiny sidecar JSON files and flat Tier 2 JSON files
  under `sources/<slug>/pulls/` are swept during migration or by `clear_pulls`.
- **Release notes:** Each phase that changes user-observable behavior (eliminated
  multi-server lock contention, smaller cache disk footprint, faster Quick Search and
  ref-chooser lookups, or automatic local cache placement on NFS `$HOME`) adds one
  fragment to `changelog.d/`.
- **Downstream handoff:** Once Phases 1 through 3 land,
  [Repository Pulse](../active/plan-2026-12-14-repository-pulse-and-overview.md) and
  [Object Data Model and Views](../active/plan-2026-11-14-object-data-model-and-views.md)
  target `cache/local_sqlite.py`, `catalog.sqlite3`, and `ProviderBlobStore` directly.

## Open Questions

- Confirm maintainer approval on Decisions **SC-1** through **SC-4** before Phase 1
  implementation begins.
- **Legacy flat blob reads during Phase 2 transition:** When `blob_meta` has no row for
  a pull request that still has a legacy `<n>.json` on disk from an older release,
  should `ProviderBlobStore` treat it as a clean cache miss (simplest, disposable cache)
  or do a one-time lazy import into `blobs/`? Treating missing `blob_meta` rows as a
  cache miss avoids maintaining any legacy read compatibility layer
  ([AGENTS.md](../../../../AGENTS.md#compatibility-and-legacy-code)).
- **Substring fallback in `catalog_search`:** FTS5 `unicode61` handles word and prefix
  queries (`auth*`) in a few milliseconds but does not match mid-word substrings (such
  as `oken` inside `token`). Should `catalog_search` fall back to a bounded `LIKE` scan
  on the new `pulls.title` column (without `json_extract`) only when FTS5 returns fewer
  than `_SEARCH_RESULT_LIMIT` hits, or switch Quick Search strictly to token-prefix
  matching?
- **Exact orphan-blob GC grace period and post-backfill `VACUUM` threshold:** Proposed
  defaults are a 10-minute grace period before sweeping unreferenced blobs in
  `pulls/blobs/` and a 5,000-row threshold for one-shot post-backfill `VACUUM`, both to
  be measured and documented beside their constants in code.

## References

- [fsqlite#12: Flock-Free Local SQLite and Hybrid Blob Storage Research](https://github.com/jlevy/fsqlite/pull/12)
- [Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews](../active/plan-2026-12-14-repository-pulse-and-overview.md)
- [Object Data Model and Views](../active/plan-2026-11-14-object-data-model-and-views.md)
- [Tabular Data and Live SQLite](plan-2026-11-19-tabular-data-and-live-sqlite.md)
- [Cache Cleanup CLI](plan-2026-12-01-cache-cleanup-cli.md)
- [Repository Cache](../../architecture/arch-repository-cache.md)
- [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md)
- [Recent Targets](../../architecture/arch-recent-targets.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [Development Workflow](../../../dev-workflow.md)
- [SQLite Write-Ahead Logging (WAL)](https://sqlite.org/wal.html)
- [SQLite Over a Network Filesystem](https://sqlite.org/useovernet.html)
- [SQLite Transactions (`BEGIN IMMEDIATE`)](https://sqlite.org/lang_transaction.html)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
