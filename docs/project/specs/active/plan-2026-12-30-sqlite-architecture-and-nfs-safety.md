# Feature: Unified SQLite Architecture, NFS Safety, and Cache Parity

**Date:** 2026-12-30 (last updated 2026-12-31)

**Author:** Joshua Levy (github.com/jlevy) with Antigravity

**Status:** In Progress (Phase 0 complete)

## Overview

Metabrowser uses SQLite in two fundamentally different roles: isolated read-only workers
for browsing external databases, and `LOCAL_SQLITE_POOL` for Metabrowser’s own writable
WAL caches (`catalog.sqlite3` for GitHub repositories and
`plugins/softschema/<sha256>.sqlite` for SoftSchema collections).
While both internal caches already open through `LOCAL_SQLITE_POOL`, their operational
discipline has diverged—`softschema` lacks schema admission, `DirLock` damage recovery,
checkpoint/vacuum hygiene, and normalized rows—and neither cache yet enforces OS-level
mount-locality protection against running SQLite WAL on NFS or other network mounts.

This plan establishes one authoritative SQLite architecture document (Phase 0), enforces
central NFS and network-filesystem safety across `LOCAL_SQLITE_POOL` and `~/.config`
(Phase 1, implementing `mb-9jfz`), and brings SoftSchema’s durable SQLite cache to full
infrastructure parity with `pull_catalog.py` (Phase 2, tracked in `mb-2xxh` and aligned
with `mb-jv7n`).

## Goals

- Publish one authoritative architecture reference
  (`docs/project/architecture/arch-sqlite.md`) defining every SQLite surface, the
  separate-database vs.
  shared-database rules, the mandatory `LOCAL_SQLITE_POOL` contract, and
  network-filesystem safety rules.
- Classify the backing filesystem of the cache directory (`METABROWSER_CACHE_DIR` or
  default `~/.cache/metabrowser`) as SQLite-WAL-safe vs.
  unsupported (NFS, SMB, 9p, unverified FUSE) using fast, read-only OS mount detection,
  and expose that verdict as a first-class **`metab doctor`** check (plus
  `metab cache status`) with concrete reconfiguration advice (`METABROWSER_CACHE_DIR`,
  `XDG_CACHE_HOME`, or running in an environment with local cache storage) whenever the
  cache directory is not on a SQLite-safe drive.
- Prevent SQLite WAL from ever opening live on NFS, SMB, 9p, or unverified FUSE mounts
  by enforcing that same mount-locality classifier at the `LOCAL_SQLITE_POOL` and cache
  boundary (auto-relocating default non-local cache directories when safe local storage
  exists, or degrading cleanly without corrupting WAL and pointing the user at
  `METABROWSER_CACHE_DIR`).
- Make plain local-folder browsing work cleanly on an NFS `$HOME` by replacing `flock`
  on `~/.config/metabrowser/`—both the outer locks (`recent_targets.py` and
  `user_settings.py`’s `cache/locks.py::application_cache_lock`) and the inner
  temporary-file `flock` calls in `home.py::write_private_file_atomic`—with `DirLock`
  and `DirLock`-serialized atomic file publication.
- Hold every Metabrowser-owned SQLite database (`catalog.sqlite3` and
  `plugins/softschema/<hash>.sqlite`) to the exact same strict `LOCAL_SQLITE_POOL`
  discipline: WAL profile, `PRAGMA user_version` + exact `sqlite_schema` admission, zero
  SQL triggers, `DirLock` corruption replacement, checkpoint and `VACUUM` hygiene, and
  bounded per-cell payloads.
- Enforce the `LOCAL_SQLITE_POOL` boundary structurally with tests so no future feature
  introduces ad-hoc `sqlite3.connect` cache databases.

## Non-Goals

- Merging GitHub’s `catalog.sqlite3` and SoftSchema’s collection cache into one shared
  database file (they have distinct scopes, trust/isolation boundaries, writer
  workloads, and reset lifecycles).
- Running live writable SQLite WAL databases directly over NFS or SMB (SQLite WAL
  requires coherent cross-process `mmap(MAP_SHARED)` on `-shm` and POSIX byte-range
  locks that network filesystems do not guarantee).
- Replacing kernel `flock` on core bare Git repository store locks
  (`src/metabrowser/cache/locks.py`: `store_fetch_lock`, `staging_entry_lock`,
  `use.lock`, and hierarchy locks), which require child-process descriptor inheritance
  across `SIGKILL` and read-only `LOCK_SH` admission.
- Adding a separate SQLite cache for single-file tabular formats (`.csv`, `.tsv`,
  `.psv`, `.jsonl`, or standalone YAML/JSON files); those remain bounded RAM parses.

## Background

### Current SQLite Inventory

An audit of `src/metabrowser/` shows all SQLite use falls into two categories:

1. **External read-only SQLite databases** (never written by Metabrowser):
   - User-opened SQLite 3 files (matched by SQLite 3 magic header, with nav-tree
     extensions `.sqlite`, `.sqlite3`, `.db`, `.db3`, and `.s3db` in
     `builtin_plugins/sqlite/manifest.toml`) and fSQLite stores
     (`builtin_plugins/fsqlite/`), read via isolated subprocess workers in
     `src/metabrowser/sqlite_readers.py` and `src/metabrowser/sqlite_access.py`.
   - Codex agent history stores (`builtin_plugins/agents/codex.py` reading
     `state_<N>.sqlite`, `thread_history_<N>.sqlite`, and `sqlite/codex.db` in-process
     on both the background `HomeCatalog` worker thread and Starlette request threadpool
     threads via `builtin_plugins/agents/readers.py::open_readonly` with `?mode=ro` /
     `?mode=ro&immutable=1` and `PRAGMA query_only = 1`).
2. **Metabrowser-owned writable SQLite WAL caches**, both opened through
   `LOCAL_SQLITE_POOL` (`src/metabrowser/cache/local_sqlite.py`):
   - **GitHub provider catalog** (`sources/<slug>/provider/<format-id>/catalog.sqlite3`
     owned by `builtin_plugins/github/pull_catalog.py`): normalized tables for pull
     requests, issues, FTS5 search, operational status, contributors, repo metadata, and
     `blob_meta` pointers into Model 3 `ProviderBlobStore`.
   - **SoftSchema collection cache** (`plugins/softschema/<sha256>.sqlite` owned by
     `builtin_plugins/softschema/indexer.py`): currently stores one serialized JSON
     snapshot in a single cell (`snapshot(id=1, contents TEXT)`), capped at
     `_SNAPSHOT_VALUE_MAX_BYTES`.

### Why Separate Databases Over One Shared Engine

Keeping GitHub’s provider catalog and SoftSchema’s collection cache as **separate SQLite
files** operated by **one shared pool and rulebook** (`LOCAL_SQLITE_POOL`) is the right
structural boundary:

- **Scope and plain-folder isolation:** SoftSchema collections frequently live in plain
  local folders with no Git repository or GitHub source.
  Core invariants (`test_local_browsing_in_process_never_calls_the_application_cache`)
  forbid creating or touching `sources/` or `repos/` during plain folder browsing.
- **Independent reset and multi-collection roots:** One repository can contain multiple
  SoftSchema collection roots or ignore scopes.
  Resetting GitHub cache data should not wipe local SoftSchema indexes, and clearing
  plugin caches should not discard rate-limited GitHub provider snapshots.
- **Zero cross-feature writer contention:** SQLite allows one active writer per database
  file. Separate databases ensure background SoftSchema indexing never blocks GitHub
  pull-request, issue, or CI check writes.
- **Different rebuild economics:** GitHub caches remote rate-limited API data with
  cross-version seeding (`provider_seed.py`); SoftSchema caches local files on disk that
  rebuild cheaply from stat diffs.

### Current Gaps

1. **No single SQLite architecture document:** Rules are scattered across
   `docs/arch-caching.md`, `docs/project/architecture/arch-storage-and-data-flow.md`,
   docstrings in `src/metabrowser/cache/local_sqlite.py`, and the closed plan
   `docs/project/specs/done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md`.
2. **Incomplete NFS protection (`mb-9jfz`):**
   - Browsing files *on* an NFS drive is safe when `METABROWSER_CACHE_DIR` is on local
     disk (and user `.sqlite` files on NFS open read-only via `immutable=1` or a bounded
     local `$TMPDIR` copy).
   - However, when `$HOME` or `METABROWSER_CACHE_DIR` itself lives on NFS,
     `src/metabrowser/cache/probe.py` only probes `flock` and no-replace rename, and
     only `open_cache()` (`src/metabrowser/cache/layout.py`) runs
     `probe_application_cache()`. Some NFSv4 configurations pass single-host `flock`
     checks while still breaking SQLite WAL `-shm` shared memory across hosts or
     reboots, and `plugin_cache_directory()` (`src/metabrowser/plugin_api.py`) calls
     `open_plugin_cache()`, which skips `probe_application_cache()` completely—leaving
     `plugins/softschema/` with neither `probe.py` nor OS mount-locality enforcement
     before calling `LOCAL_SQLITE_POOL`.
   - User config writes in `~/.config/metabrowser/` still rely on `flock` at two layers,
     which fails or hangs on NFS `$HOME` mounts: outer locks in `recent_targets.py`
     (local `flock`) and `user_settings.py` (`cache/locks.py::application_cache_lock`),
     plus the inner directory and per-temporary-file `flock` calls inside
     `src/metabrowser/home.py::write_private_file_atomic` (`_temporaries_lock`,
     `_hold_temporary`, and `_remove_if_unlocked`, where the file locks catch only
     `BlockingIOError` and not unsupported-lock errnos).
3. **SoftSchema `LOCAL_SQLITE_POOL` parity gaps (`mb-2xxh`, `mb-jv7n`):**
   - `softschema/indexer.py` currently skips `PRAGMA user_version` and exact
     `sqlite_schema` admission, catches `sqlite3.Error` by silently disabling disk
     caching instead of replacing damaged databases via
     `LOCAL_SQLITE_POOL.replace_database(...)` under `DirLock`, omits
     `passive_checkpoint` / bounded `VACUUM`, and stores one multi-megabyte JSON blob in
     a single SQLite cell instead of normalized rows.

## Design

### Approach

Apply one strict SQLite discipline across the entire codebase through three layers:

1. **Documentation as contract (Phase 0):** Author
   `docs/project/architecture/arch-sqlite.md` as the single reference for both external
   read-only SQLite workers and internal `LOCAL_SQLITE_POOL` databases, paired with an
   AST/structural test preventing unmanaged `sqlite3.connect` on cache paths.
2. **Central mount-locality enforcement (Phase 1):** Detect network and unverified FUSE
   mounts once at the storage-root boundary (`src/metabrowser/cache/mount_locality.py`),
   so both `catalog.sqlite3` and `plugins/softschema/*.sqlite` inherit identical NFS
   safety automatically without per-plugin workarounds.
3. **Full `LOCAL_SQLITE_POOL` operational parity (Phase 2):** Upgrade SoftSchema’s
   collection cache to normalized tables with exact schema admission, `DirLock`
   replacement on damage, checkpoint/vacuum hygiene, and bounded cell sizes (keeping
   large raw Markdown bodies on the authoritative local source files on disk, mirroring
   GitHub’s Model 3 `ProviderBlobStore` separation).

### Components

- **`docs/project/architecture/arch-sqlite.md` (new):** Living architecture document
  covering:
  - SQLite taxonomy (external read-only `sqlite_readers.py` vs.
    internal `LOCAL_SQLITE_POOL` caches),
  - Separate-DB vs. shared-DB decision rules,
  - Mandatory `LOCAL_SQLITE_POOL` profile (`apply_settings`, WAL, `user_version` + exact
    `sqlite_schema` admission, zero triggers, four-case zero-write `GET` matrix,
    `DirLock` maintenance & `replace_database()`, checkpoint/`VACUUM`, bounded cell
    payloads, lease/fork cleanup),
  - Format isolation (`provider/<format-id>/` + `VersionedStore` for fail-closed
    provider stores vs. format-hashed filenames for plugin-private rebuildable caches),
  - NFS, SMB, 9p, and FUSE safety rules.
- **`src/metabrowser/cache/mount_locality.py` (new):** Fast, read-only OS filesystem and
  mount-locality classifier returning a structured `CacheFilesystemReport` (`path`,
  `mount_point`, `fs_type`, `sqlite_wal_safe`, `classification`, `reason`, `remedy`):
  - **macOS:** `statfs(2)` checking `f_flags & MNT_LOCAL` and classifying `f_fstypename`
    against known local filesystems (`apfs`, `hfs`, `ufs`, `tmpfs`, `devfs`) while
    rejecting network and FUSE types (`nfs`, `smbfs`, `afpfs`, `webdav`, `osxfuse`,
    `macfuse`).
  - **Linux:** `/proc/self/mountinfo` after resolving symlinks (`os.path.realpath`),
    unescaping octal mountinfo sequences (`\040`, `\011`, `\012`, `\134`) in mount
    points, and matching mount prefixes on **path-component boundaries** (so `/mnt/nfs`
    matches `/mnt/nfs` and `/mnt/nfs/...` without shadowing `/mnt/nfs-local`) while
    selecting the last longest match with `len(mount) >= len(best)` (so over-mounts
    shadow underlying roots).
    Accepts known local SQLite-WAL-safe filesystems (`ext2`/`ext3`/`ext4`, `xfs`,
    `btrfs`, `zfs`, `tmpfs`, `overlay` when backed locally, `f2fs`, `bcachefs`) while
    classifying `nfs`, `nfs4`, `cifs`, `smb3`, `9p`, `fuse.sshfs`, `fuse.gcsfuse`,
    `fuse.s3fs`, `autofs`, and unverified FUSE types as unsupported for live SQLite WAL.
  - **Decision policy:** When default `~/.cache/metabrowser` is on an unsupported
    filesystem and `METABROWSER_CACHE_DIR` is unset, relocate to a verified owner-only
    (`0700`, `O_NOFOLLOW`, `st_uid == os.getuid()`, verified SQLite-WAL-safe local)
    directory under `$XDG_RUNTIME_DIR/metabrowser-cache` or
    `/tmp/metabrowser-cache-<uid>` and emit one diagnostic note.
    When an explicit `METABROWSER_CACHE_DIR` targets an unsupported filesystem (or no
    local writable directory exists), refuse live SQLite WAL on that mount:
    `plugin_cache_directory()` raises `PluginCacheUnavailableError` (clean RAM-only
    fallback) and provider caches degrade cleanly without opening WAL on NFS, surfacing
    concrete reconfiguration advice (`METABROWSER_CACHE_DIR`, `XDG_CACHE_HOME`, or
    running in an environment with local disk for the cache).
- **`src/metabrowser/cli/doctor.py` and `src/metabrowser/cli/cache_cli.py`:** Add a
  dedicated **`Cache filesystem`** Doctor check powered by `mount_locality.py` (with
  structured fields in `--json`/`--yaml` output):
  - Reports the resolved cache path, backing mount point, filesystem type, and SQLite
    WAL safety verdict (`ok` on a local SQLite-safe drive; `warn` when default cache was
    auto-relocated off a network mount; `error`/`warn` when an explicit
    `METABROWSER_CACHE_DIR` or un-relocatable cache sits on an unsupported filesystem).
  - Whenever the configured cache directory is not on a SQLite-safe local drive, prints
    explicit reconfiguration instructions: setting `METABROWSER_CACHE_DIR` (or
    `XDG_CACHE_HOME`) to a local filesystem path such as
    `$XDG_RUNTIME_DIR/metabrowser-cache` or `/tmp/metabrowser-cache-$USER`, or running
    in an environment with local cache storage, alongside a one-line explanation of why
    SQLite WAL requires local `-shm` shared memory and POSIX locking.
- **`src/metabrowser/home.py`, `src/metabrowser/cache/local_sqlite.py`,
  `src/metabrowser/cache/probe.py`, `src/metabrowser/plugin_api.py`:** Wire mount
  locality into `application_cache()`, `plugin_cache_directory()`, and
  `LOCAL_SQLITE_POOL` open guards; skip `probe.py`’s subprocess `flock` probe when mount
  inspection already proves a root non-local.
- **`src/metabrowser/recent_targets.py`, `src/metabrowser/user_settings.py`, and
  `src/metabrowser/home.py`:** Replace the outer `flock` locks (`recent_targets.py`’s
  local `flock` and `user_settings.py`’s `cache/locks.py::application_cache_lock`) with
  `DirLock` (reusing `local_sqlite.py`’s `DirLock` with `owner.json`, same-host
  `ESRCH`/`pid_start` instant reclaim, cross-host heartbeat expiry, and token-checked
  release), and remove the inner temporary-file `flock` calls inside
  `home.py::write_private_file_atomic` (`_temporaries_lock`, `_hold_temporary`,
  `_remove_if_unlocked`) for `DirLock`-serialized config roots—either via a
  `DirLock`-owned atomic file writer (modeled on `DirLock._write_owner_atomic` in
  `cache/local_sqlite.py`) or a lock-free temporary-file mode on
  `write_private_file_atomic` where the held `DirLock` serializes writers and cleans
  stale temporaries—so `~/.config/metabrowser/` remains safely in `$HOME` even on NFS.
- **`src/metabrowser/builtin_plugins/softschema/indexer.py`:** Bring
  `plugins/softschema/<hash>.sqlite` to full `LOCAL_SQLITE_POOL` parity (tracked in
  `mb-2xxh` and coordinating directly with `mb-jv7n` in the Table and SoftSchema
  overhaul):
  - Normalized tables (`meta`, `files`, `schemas`, `records`, `problems`, `ref_edges`)
    with atomic generation commits and per-file stat / reverse-schema-digest
    invalidation.
  - `PRAGMA user_version`, 100-byte header check, and exact `sqlite_schema` admission
    (`_EXPECTED_SCHEMAS`, zero triggers).
  - Atomic corruption recovery via `LOCAL_SQLITE_POOL.replace_database(...)` under
    maintenance `DirLock`.
  - `LOCAL_SQLITE_POOL.passive_checkpoint(...)` and bounded `VACUUM` hygiene under
    `DirLock`.
  - Bounded per-cell values keeping large raw Markdown bodies on the authoritative
    source files on disk rather than inside SQLite B-tree pages.
  - Keep `plugins/softschema/` plugin-private and format-hashed rather than adding it to
    core `VERSIONED_STORES` (`src/metabrowser/cache/compatibility.py`), preserving
    core’s non-enumeration of plugin caches.

### API Changes

- No breaking HTTP or CLI API changes.
- `metab doctor` (text, `--json`, and `--yaml`) gains a `Cache filesystem` diagnostic
  reporting the resolved cache directory, mount point, detected filesystem type, SQLite
  WAL safety verdict, and reconfiguration guidance (`METABROWSER_CACHE_DIR`,
  `XDG_CACHE_HOME`, or local-disk environment advice) whenever the cache directory sits
  on an unsupported filesystem.
  `metab cache status` surfaces the same locality summary.

## Implementation Plan

### Phase 0: Authoritative SQLite Architecture Document and Boundary Gate

- [x] Write `docs/project/architecture/arch-sqlite.md` following the repository’s
  architecture document conventions (status first, single subject, values cited from
  code rather than restated unpinned, standard footer), documenting external read-only
  workers, `LOCAL_SQLITE_POOL`, separate-DB vs.
  shared-DB rules, schema admission, `DirLock` recovery, large-payload separation, and
  NFS/network-filesystem rules.
- [x] Link `docs/project/architecture/arch-sqlite.md` from `docs/project/README.md`,
  `docs/arch-caching.md`, `docs/project/architecture/arch-storage-and-data-flow.md`, and
  `docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md`
  (correcting that spec’s Phase 4 note about `VersionedStore` so docs and code agree).
- [x] Add a structural AST test verifying that no module under `src/metabrowser/` opens
  a writable cache database with bare `sqlite3.connect` outside
  `src/metabrowser/cache/local_sqlite.py` (allowlisting only `:memory:` template
  builders and isolated read-only worker modules).

### Phase 1: OS Mount-Locality Detection, NFS Cache Relocation, and `~/.config` `DirLock` (`mb-9jfz`)

- [ ] Implement read-only OS filesystem and mount-locality detection in
  `src/metabrowser/cache/mount_locality.py` (macOS `statfs` `MNT_LOCAL` and
  `f_fstypename` allow/deny classification; Linux `/proc/self/mountinfo` with
  `os.path.realpath`, octal unescaping, path-component boundary prefix matching, and
  last longest match using `>=`) returning a structured `CacheFilesystemReport` with
  full unit coverage for over-mounts, octal-escaped mount paths, prefix-boundary
  collisions, symlinks, and local vs.
  network/FUSE filesystem classifications.
- [ ] Add a first-class **`Cache filesystem`** check to `metab doctor` (text, `--json`,
  `--yaml`) and `metab cache status` using `mount_locality.py`, reporting mount point,
  filesystem type, and SQLite-WAL safety, and printing concrete reconfiguration advice
  (`METABROWSER_CACHE_DIR`, `XDG_CACHE_HOME`, or running in an environment with local
  cache storage) whenever the cache directory is not on a SQLite-safe drive.
- [ ] Wire mount-locality protection centrally at `application_cache()`,
  `plugin_cache_directory()`, `LOCAL_SQLITE_POOL`, and `cache/probe.py`: auto-relocate
  non-local default `~/.cache/metabrowser` to verified `0700` local storage with one
  diagnostic note; refuse live SQLite WAL on explicitly configured non-local
  `METABROWSER_CACHE_DIR` with clean RAM-only / degraded behavior and the same
  actionable reconfiguration advice.
- [ ] Replace the outer `flock` locks in `src/metabrowser/recent_targets.py` and
  `src/metabrowser/user_settings.py` (`cache/locks.py::application_cache_lock`) with
  `DirLock` (reusing `local_sqlite.py`’s `DirLock` with `owner.json`, same-host dead-PID
  reclaim, heartbeat expiry, and token-checked release), remove the inner temporary-file
  `flock` dependency in `src/metabrowser/home.py::write_private_file_atomic` for
  `DirLock`-serialized config roots (via a `DirLock`-owned atomic writer or lock-free
  temporary-file mode that cleans stale temporaries under the held `DirLock`), and add
  concurrency, reclaim, and `flock`-free config-write tests.

### Phase 2: SoftSchema SQLite Cache Parity with `LOCAL_SQLITE_POOL` (`mb-2xxh`, `mb-jv7n`)

- [ ] Implement normalized per-table SoftSchema SQLite storage (`meta`, `files`,
  `schemas`, `records`, `problems`, `ref_edges`) in `softschema/indexer.py` with
  per-file stat diffing, reverse-schema-digest revalidation, atomic generation commits,
  and bounded per-cell payloads (reading oversized Markdown bodies from source files on
  disk rather than duplicating them inside SQLite).
- [ ] Add `PRAGMA user_version`, 100-byte header inspection, and exact `sqlite_schema`
  admission (`_EXPECTED_SCHEMAS`, zero triggers) matching `pull_catalog.py`.
- [ ] Add `LOCAL_SQLITE_POOL.replace_database(...)` corruption recovery under
  maintenance `DirLock`, `LOCAL_SQLITE_POOL.passive_checkpoint(...)`, and bounded
  `VACUUM` hygiene, plus tests verifying corruption recovery, schema refusal,
  plain-folder isolation, and clean RAM-only fallback when cache storage is non-local or
  unwritable.

## Testing Strategy

- **Documentation discipline:** `tests/test_docs_discipline.py` and `make format`
  (`flowmark-rs`) verify every link, anchor, index reachability, and footer on
  `arch-sqlite.md` and updated docs.
- **Structural gate:** AST test verifies `LOCAL_SQLITE_POOL` is the sole writable SQLite
  entry point for Metabrowser-owned caches.
- **Mount-locality and NFS unit tests:** Synthetic `/proc/self/mountinfo` (including
  over-mount `>=` shadowing, octal-escaped mount paths, and path-component boundary
  collisions such as `/mnt/nfs` vs.
  `/mnt/nfs-local`), mocked macOS `statfs` results, symlinked home paths,
  auto-relocation target verification (`0700`, owner check, local check), explicit
  non-local `METABROWSER_CACHE_DIR` refusal with clean RAM fallback for both GitHub and
  SoftSchema, and `DirLock` reclaim/contention plus `flock`-free atomic write tests for
  `recent_targets.py`, `user_settings.py`, and `home.py`.
- **SoftSchema SQLite parity tests:** Corrupt DB replacement under `DirLock`, tampered
  `sqlite_schema` / unexpected trigger refusal, `user_version` mismatch recovery,
  large-collection persistence past the former single-cell limit, single-file edit
  updating one row, schema edit revalidating only bound records, oversized body read
  directly from disk, and plain-folder zero-cache-touch invariant.

## Rollout Plan

- **Phase 0** lands standalone as a small docs + structural-gate PR right away (no
  runtime behavior changes).
- **Phase 1 (`mb-9jfz`)** lands independently and immediately protects both GitHub
  `catalog.sqlite3` and `plugins/softschema/*.sqlite` plus `~/.config/metabrowser/` on
  NFS `$HOME` environments.
- **Phase 2 (`mb-2xxh`, `mb-jv7n`)** lands as part of (or coordinated directly with)
  Phase 4 of the
  [Standalone Table Platform and SoftSchema Layering Overhaul](plan-2026-12-30-table-and-softschema-overhaul.md).

## Open Questions

- When `METABROWSER_CACHE_DIR` is explicitly set to a non-local mount (where automatic
  relocation must not silently override the operator’s path), should GitHub provider
  routes degrade to process-local `:memory:` catalogs automatically (while displaying a
  banner pointing at `METABROWSER_CACHE_DIR` and `metab doctor`) or refuse disk-backed
  caching outright until reconfigured?
- On Linux container `overlay` mounts (whose upperdir is usually local disk, though
  occasionally network-backed), should `overlay` default to SQLite-safe when combined
  with `probe.py` verification, or require an explicit local-upperdir check?

## References

- [SQLite Architecture](../../architecture/arch-sqlite.md)
- [Caching and Prefetching Architecture](../../../arch-caching.md)
- [Storage, Caching, Schemas, and Data Flow](../../architecture/arch-storage-and-data-flow.md)
- [Repository Stores and Cache Layout](../../architecture/arch-repository-stores.md)
- [Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
- [Standalone Table Platform and SoftSchema Layering Overhaul](plan-2026-12-30-table-and-softschema-overhaul.md)
- [Tabular Data Browsing and Live SQLite](../done/plan-2026-11-19-tabular-data-and-live-sqlite.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
