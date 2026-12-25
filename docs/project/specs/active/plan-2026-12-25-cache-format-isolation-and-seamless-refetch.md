# Plan: Cache Format Isolation and Seamless Refetch

**Date:** 2026-12-25

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft for review.
Spec bead `mb-3wyd`, implementation bead `mb-9oao`, epic `mb-x0ay`; the loading audit
`mb-bpx2` takes its contract from the [State Table](#state-table).
[Phase 1](#phase-1-format-keyed-paths) is implemented, and the later phases are not.
The choices under [Tentative Decisions](#tentative-decisions) each carry a
recommendation, which the plan follows until the owner reviews them.
Supersedes the settled decision “Catalog filename layout” and the matching non-goal of
[Status Messages, Error Surfacing, and Compatibility Rigor](../done/plan-2026-12-23-status-errors-and-compatibility-rigor.md),
and narrows its decision on the doctor’s exit status to a build’s own store.

## Overview

Several builds of Metabrowser share one cache directory: development builds in separate
worktrees, the installed `metab`, and the macOS app.
The GitHub provider keeps one SQLite catalog for each source at a fixed path, so the
build with the newest catalog format wins it.
Every older build then answers `newer_cache` on repository metadata, contributors, the
pull request list, records, and changed files.
The only way out is **Reset saved data**, which deletes the newer build’s data, so the
builds take turns destroying each other’s cache.

This plan gives each provider format its own directory inside the source.
A build reads and writes only the directory named by its own **format id**, so it never
meets another format’s file where it works.
Data another build wrote is not an error: the build fills its own directory, from an
older sibling on disk when one is usable and from GitHub otherwise, without a notice.
Idle directories are collected only when a kernel lock proves no process of that format
is running.

Three properties are claimed and tested:

- **No dead end:** Another version’s provider data never produces a notice or a refusal.
- **No rebuild war:** Two builds cannot destroy each other’s catalog in turn, by
  construction of the paths and by a persisted bound, not by timing.
- **No collateral loss:** Reset, replacement, and collection touch only data whose owner
  is the acting build or is provably not running.

## Goals

- A build never answers `newer_cache` or `unknown_cache` because of provider data
  another version wrote, and never shows loading for work that is not in flight.
- No build writes, upgrades, replaces, or deletes a provider file another format owns,
  including the files of released versions.
- The first open after an upgrade costs no GitHub request for the pull request list when
  an older catalog is on disk, and works offline.
- Disk use is bounded: idle formats are collected automatically and safely, and
  `metab cache` shows and removes them on request.
- Every new persisted state has a `metab` equivalent and a golden transcript, as
  [CLI and Functional UI Parity](../../../../AGENTS.md) requires.
- The change lands with the open issues stack in either merge order with small, loud
  conflicts.

## Non-Goals

- Changing the cache layout format.
  `layout.yml` stays `f04`: a bump would lock released builds out of the whole cache,
  Git stores included.
- Making the Git stores, source records, or configuration disposable.
  A newer `layout.yml` and a newer `config.yml` stay fail-closed.
- Rescuing builds that predate this plan.
  Released versions and unrebased development builds keep contesting
  `sources/<slug>/pulls/` among themselves.
- Sharing fetches or rate-limit holds across formats.
- Carrying data from a newer format back to an older one.
- Changing the store-side banks under `repos/<store-key>/`; see T10.

## Background

### The Observed Failure

A development build from the issues stack upgraded a shared catalog in place to schema
9, and a build that reads up to schema 8 then refused it on every GitHub surface.
The older build was correct to refuse: `pull_catalog.py` never replaces a file a newer
version wrote, because two builds that each rebuild the other’s format would do so
forever.
The refusal is surfaced honestly since the status plan landed, but it is still a
dead end, and its only remedy destroys the newer build’s data.

### How the Catalog Classifies What It Finds

`pull_catalog.py` reads the catalog’s versions before it judges anything else and raises
one of three errors:

- `NewerCatalogError`: a version past this release’s. The file is left as it is and the
  refresh ends `newer_cache`.
- `UnknownCatalogError`: the versions cannot all be read.
  The file is left as it is and the refresh ends `unknown_cache`.
- `CatalogUnusableError`: the versions were read and none is newer, but the release
  cannot use the file.
  This alone lets a writer replace the catalog with an empty one.

A catalog of a version `_UPGRADES` names, with exactly that version’s schema, is
upgraded in place by the first writer.
Admission is exact: the set of `sqlite_schema` rows must equal the expected set for the
version, and the checkpoint must fit the `CatalogState` model.

### What Was Measured

These probes ran at commit `4619be85` on Linux with Python 3.13 and SQLite 3.55.0. They
were throwaway scripts and are not kept: each observation becomes a test under
[Testing Strategy](#testing-strategy), which is where it is maintained.

- **A schema number is not an identity:** A catalog at the current `user_version` with
  one extra index was replaced on the first write, and its 40 rows were lost.
  Two builds that claim one number with different shapes replace each other today, with
  no notice.
- **Sharing one path fails; separate paths work:** A schema-8 process and a simulated
  schema-9 process each made 12 writes, with a blob each, to one source.
  On today’s path the older process published 2 writes and refused 10 with
  `NewerCatalogError`, and the other process replaced the catalog once.
  With only the three helpers in `cache/paths.py` returning a per-format directory, both
  published all 12 with no error and no replacement, and each directory held exactly its
  own 12 rows and 12 blobs.
  The simulated build had no upgrade step from 8, so it replaced the file; the real
  stack upgrades it in place, and the older build refuses either way.
- **An older catalog can be copied and upgraded without touching it:**
  `LOCAL_SQLITE_POOL.export_snapshot` left a source at rest byte-identical.
  While another live process held the source open with frames in its WAL, the catalog
  file, the WAL, and the directory’s entries were unchanged.
  A schema-7 file upgraded to schema 8 on a private copy.
  So did a schema-5 catalog written by the `v0.18.0` code, with every row and full-text
  row intact.
- **Released code tolerates a sibling directory:** Against a cache that also held
  `sources/<slug>/provider/<id>/` and `locks/providers/<id>.lock`, the `v0.18.0` code
  listed the cache, previewed a clean, passed its doctor check, and answered
  `/api/cache/sources` with the source `ok` and no unrecognized entries.
  Its reads and writes used `pulls/`. Its `clear_pulls` emptied `pulls/` and left the
  sibling directory and the lock file byte-identical.
- **A shared `flock` proves liveness:** Two processes holding a shared lock refused an
  exclusive one; killing one holder kept it refused; with every holder gone it was
  granted.
- **A content fingerprint is stable, and cheap once the catalog module is loaded:** The
  fingerprint of the catalog’s DDL, version constants, and model schemas was identical
  across runs with different `PYTHONHASHSEED`; it cost under 25 ms.
  Importing the eleven payload modules that `pull_catalog.py` does not import cost 211
  to 686 ms.

Released versions were also read at their tags.
`v0.16.0`, `v0.17.0`, and `v0.18.0` write layout `f04`, measure a source directory as a
whole, create `locks/providers/` in the home skeleton, and remove every entry of
`pulls/` on reset. `v0.15.0` writes layout `f03` and refuses an `f04` cache as a newer
layout.

### The Issues Stack

Pull requests 1200 to 1220 add issues to the GitHub plugin and are owned elsewhere.
The stack sets `CATALOG_SCHEMA` to 9 with an upgrade step from 8, and raises
`CATALOG_PROJECTION` and `PULL_RECORD_PROJECTION` in layers that do not change the
schema number. It adds version constants in three new modules (`issue_catalog.py`,
`issue_record.py`, and `pull_commits.py`) and callers of the path helpers there.
It does not touch `cache/paths.py`, `cache/local_sqlite.py`, `storage_lease.py`,
`cache/locks.py`, `cache/compatibility.py`, the cache commands, or the catalog’s path,
initialize, replace, refusal, and write-transaction functions.
It regenerates transcripts this plan also changes.
[Landing with the Issues Stack](#landing-with-the-issues-stack) uses that.

## Inventory of Persisted Cache Formats

Each row was established from code at commit `4619be85`. “Disposable” means refetchable
or recomputable; the cost column of that judgment is in the notes below the table.

| Store | Where | Holds | Disposable | Version check | Older, newer, and unreadable | Locks |
| --- | --- | --- | --- | --- | --- | --- |
| Cache layout | `layout.yml` | The layout format of the whole cache | No | `LAYOUT_FORMAT` against `FORMAT_HISTORY` in `cache/layout.py` | Older: migrated. Newer: `FutureLayoutFormatError`, the whole cache is refused and kept. Unknown: `LayoutError` | `locks/home.lock`; the cache-use lease |
| Source and store records | `sources/<slug>/*.yml`, `repos/<store-key>/*.yml` | Which repository a source is, its Git store, fetch state | No | The layout format and each record’s contract id | A record that does not parse is reported as a problem; a reader never rewrites it | `locks/sources/`, `locks/stores/` |
| Git stores | `repos/<store-key>/repository.git` (`checkout_store.py`, `github/checkout.py`) | The bare clone and fetched pull request heads | No | Git’s own formats; a newer layout surfaces as `newer_cache` | Left to Git | Store and fetch locks; the cache-use lease is inherited by Git children |
| Pull catalog | `sources/<slug>/pulls/catalog.sqlite3` and WAL sidecars (`pull_catalog.py`) | List rows and full-text index, checkpoint, statuses, operational rows, repository metadata (`repo_metadata.py`), contributors, blob pointers | Yes | `user_version` in the file header before opening, the exact `sqlite_schema` set, the checkpoint’s `schema_version` and `projection_version`, the strict `CatalogState` model | Older: upgraded in place by the first writer. Newer: kept, `newer_cache`. Versions unreadable: kept, `unknown_cache`. Other shape, bad checkpoint, damaged, empty: replaced with an empty catalog | SQLite WAL locks; the `.maintenance.lock` directory lock for initialize, replace, clear, and vacuum |
| Provider blobs | `sources/<slug>/pulls/blobs/` (`cache/provider_blobs.py`) | Records (`pull_record.py`), changed-file lists, cores, timelines, the stacks and labels snapshots (`repository_snapshot.py`), release notes | Yes | Pointer rows in the catalog; each payload’s version constants, such as `PULL_RECORD_SCHEMA` and `PULL_RECORD_PROJECTION`, and its strict model | A payload of another schema or outside its model is a miss, fetched again and overwritten. A record of an older projection is shown and refreshed when stale | None to stage a blob; the pointer commits in the catalog’s write transaction |
| Comparison manifests | `repos/<store-key>/github-pull-manifests/` (`pull_manifest.py`) | Changed-file manifests computed from the local store | Yes, from local Git | The record’s `schema_version` and identity, which includes the diff schema | Any mismatch is a miss; the recomputed manifest replaces the file at the same path | Whole-file atomic writes; no cross-process lock |
| Change sizes | `repos/<store-key>/change-sizes/` (`git/change_size.py`) | Per-commit size measures | Yes, from local Git | The `MEASURE` digest in the file | Another measure is a miss; the file is rewritten | Whole-file atomic writes |
| SoftSchema index | `plugins/softschema/<digest>.sqlite` | Collection tables | Yes | The file name hashes the format, the library version, and the roots | Another format has another name; a load failure rebuilds | In-process |
| PDF previews | `plugins/pdf/` | Rendered pages | Yes | The key holds the content and the renderer | A miss | Atomic writes |
| Agent summaries | `plugins/agents/` | Session summaries | Yes | `ENTRY_FORMAT` | Another format is a miss | Atomic replace |
| Configuration | `config.yml`, `recent-targets.yml` in the configuration directory | Settings and recent targets | No | `CONFIG_FORMAT`; the recent-targets format | Newer: refused and kept. Never replaced | An exclusive `flock` for recent targets |
| Event log | The state directory (`event_log.py`) | Diagnostics | Not a cache | A version on each line | Lines of another version are counted and skipped | Append only |

Notes on the inventory:

- The catalog and its blobs are the only fail-closed disposable store.
  Everything a user or a Git clone cannot cheaply recreate is already versioned through
  `layout.yml` or the configuration formats, and stays as it is.
- The catalog and its blobs are one unit.
  Blob garbage collection is driven by one catalog’s pointer rows, so a blob directory
  shared by two catalogs would let either delete the other’s blobs.
- The SoftSchema index already does what this plan proposes: its file name carries its
  format, so “schema changes never need migrations”, in the words of
  [Storage, Caching, Schemas, and Data Flow](../../architecture/arch-storage-and-data-flow.md).
  That document states the same rule for content-addressed entries: a format change uses
  a new key or misses cleanly.
- The two store-side banks replace a file at one path on a mismatch.
  Two builds with different manifest or measure versions recompute each other’s entries
  in turn. That costs local Git work only, never a request or a notice; T10 covers it.
- `ProviderBlobStore.sweep_orphans` has no production caller at this commit, so a blob
  orphaned by a crash stays until Reset.
  This plan does not change that; it is recorded here as a finding.
- The pulse index (`git/pulse.py`) has a schema version but lives in memory only.

## Design

### Decision

**Each provider format gets its own directory in the source, named by a format id the
running build derives from its own persisted shapes.**

- A build’s provider store is `sources/<slug>/provider/<format-id>/`. It holds what
  `pulls/` holds today, under the same file names, plus one record, `format.json`.
- `sources/<slug>/pulls/` becomes the **legacy store**. It belongs to released versions.
  A build with this plan never writes, upgrades, or deletes it, and reads it only to
  seed its own store.
- The three helpers in `cache/paths.py` keep their names and signatures and return the
  build’s own store, so every caller, present and future, lands there without a change.
- A store is **born** once: seeded from the best older catalog on disk, or empty.
- A process holds a shared kernel lock on its format’s lease file for as long as it uses
  the cache. A store is collected only by a process that holds that lock exclusively.

### Options Considered

| Option | Verdict | Why |
| --- | --- | --- |
| One file, tolerant readers | Rejected | Released versions already admit an exact schema and cannot be taught otherwise. A reader that accepts unknown future shapes is a speculative compatibility layer with no nameable consumer |
| File or directory named by the schema integer alone | Rejected | Two builds with one number and different shapes share a path and replace each other, as measured. The stack changes projections without changing the number |
| A committed format constant in the name | Rejected | A working tree with an edited schema and a stale constant shares a path with a different shape, which is the failure the plan removes |
| One directory per build or per commit | Rejected | Every build would refetch or reseed, and directories would grow without bound for no isolation benefit |
| One `METABROWSER_CACHE_DIR` per build | Rejected | It duplicates the Git stores, which are large and not disposable, and needs the user to arrange it |
| A `layout.yml` bump | Rejected | Released builds would refuse the whole cache |
| Replace a newer catalog automatically | Rejected | It is the rebuild war |
| Format directories inside `pulls/` | Rejected | Released versions remove every entry of `pulls/` on reset |
| A new top-level cache area | Rejected | Released maintenance drops to audit only, refusing every cleanup, when the cache has an unrecognized top-level area; it measures a source directory as a whole |
| New helper names beside the old ones | Rejected | A caller left on the old name would write to the legacy store without failing. The stack adds such callers |
| A read that falls back to another format’s store | Rejected | The path a write lands on would depend on what happens to be on disk |
| **Format-keyed directory beside `pulls/`, content-derived id** | **Chosen** | Disjoint by construction, tolerated by released versions, and no call site changes |

### File Naming

```text
<cache>/
  locks/
    providers/
      <format-id>.lock            format lease, empty, never unlinked while the cache is in use
  sources/<slug>/
    source.yml  state.yml  store-alias.yml
    pulls/                        legacy store, owned by released versions
    provider/
      .trash/                     collected stores on their way out
      <format-id>/                one provider store
        format.json               birth record and damage count
        catalog.sqlite3           with -wal and -shm while open
        blobs/<2 hex>/<sha256>.json
        blobs/.tmp/  blobs/.trash/
        .maintenance.lock/
```

- `provider` is spelled once, as `PROVIDER_STORES` in `cache/paths.py`.
- `<format-id>` is `github-c<CATALOG_SCHEMA>-<hex>`, where `<hex>` is a fixed-length
  prefix of the format fingerprint.
  It satisfies the entry-name grammar of `cache/locks.py`, and core treats it as opaque.
- `locks/providers/` already exists in every `f04` cache, and released maintenance does
  not scan `locks/`.
- An entry of `provider/` that is neither `.trash/` nor named by a format id is ignored
  by seeding and collection, listed as unrecognized by `metab cache list`, and removed
  only with its source.

### The Format ID

The id answers one question: may two builds share a store?
It is the SHA-256 of a canonical JSON document, computed once per process by
`format_id()` in a new module, `builtin_plugins/github/provider_format.py`.

Its inputs are:

- the catalog’s DDL (`_SCHEMA`, which embeds the blob pointer table);
- `CATALOG_SCHEMA`, `CHECKPOINT_SCHEMA`, and `CATALOG_PROJECTION`;
- the JSON schemas of the models the catalog validates on read (`CatalogState`,
  `PullListRow`, `PullStatus`), with annotation keywords removed so that a documentation
  edit does not move the id;
- every payload version constant of the provider store, which at this commit are
  `PULL_RECORD_SCHEMA`, `PULL_RECORD_PROJECTION`, `PULL_FILES_SCHEMA`,
  `REPO_METADATA_SCHEMA_VERSION`, `REPO_RELEASES_SCHEMA_VERSION`, and
  `REPO_ACTIVITY_SCHEMA_VERSION`;
- the version each payload model declares on itself in a `Literal` field, such as
  `CachedCore.schema_version`, which `PAYLOAD_VERSIONS` in `provider_format.py` holds as
  copies that the gate compares with the models’ source;
- `PROVIDER_STORE_PROTOCOL`, a number for the coordination rules of this plan.

Rules that keep it sound:

- **Computed, not committed:** A working tree with an edited schema gets its own store
  with no step for its author to forget.
- **No new import:** Every process that spells a provider path already loads
  `pull_catalog.py`: the server and `metab api` for their routes, and `metab doctor` and
  `metab cache` through `_check_pull_catalog` in `cache/compatibility.py`.
  `pull_catalog.py` imports the modules that define the first three payload constants.
  The other three are defined in modules that import the catalog, so they move to
  `provider_format.py`, which imports nothing from the plugin at module level.
  Reading them where they are would make the two commands import the payload modules,
  which is the cost measured above.
- **Declared versions cannot be left out:** A gate fails when a version constant of the
  plugin, or a model’s own version field, is not an input, and names it.
  The one exemption is the manifest bank’s record, which is kept beside a repository
  store and not in the provider store.
- **The protocol number moves with the rules:** A change to the lease, birth, or
  collection rules bumps `PROVIDER_STORE_PROTOCOL` in the same commit, so builds that
  coordinate differently never share a store.
- **A collision is refused:** `format.json` holds the whole fingerprint.
  A store whose record disagrees with the running build is not shared; it reads as
  `unknown_cache`.
- **Dependencies can move it:** The model schemas come from Pydantic, so two installs of
  one commit with different Pydantic versions can get different ids.
  That errs on the safe side: they stop sharing a store, and the later one seeds from
  the earlier. Only stability across hash seeds was measured.

Core reaches the id through one function, `provider_store_format()` in
`cache/providers.py`, which imports the plugin lazily, as the other provider questions
there do.

### Invariants

1. **One spelling:** Every provider path comes from `cache/paths.py`. No other module
   and no test spells `pulls` or `provider` as a path.
2. **Disjoint writes:** A build creates, writes, upgrades, replaces, and clears files
   only inside the store of its own format id.
3. **Legacy is frozen:** No build with this plan creates, replaces, upgrades, or deletes
   anything under `sources/<slug>/pulls/`, except removal of a whole source or an
   explicit legacy cleanup, both under the exclusive cache-use lease.
4. **One store, one shape:** Every catalog in a store has the `user_version` and schema
   of that store’s format id.
   Anything else there is damage or tampering, and fails closed.
5. **No replacement of a well-formed database:** A build replaces its own catalog only
   when SQLite cannot read it as a database, and at most `MAX_DAMAGE_REPLACEMENTS` times
   between explicit resets.
6. **Born once:** A store with a catalog, or with a birth recorded in its `format.json`,
   is born. Seeding happens only at birth.
   Reset leaves a store born and empty, so a reset store fills from GitHub.
7. **Seeding only reads its source:** The source’s catalog file and write-ahead log are
   byte-identical afterward, and no entry of its directory is created or removed, unless
   another process did so.
   SQLite may move a reader mark in a `-shm` index that a live process already has open;
   that file holds no data.
8. **Lease before access:** A process holds the shared lease of a format before it opens
   or creates anything in a store of that format: its own from its first provider access
   until it releases the cache-use lease, a seed source’s for the length of the copy.
9. **Collection needs proof:** A store is removed automatically only by a process
   holding its format’s lease exclusively, past the retention age, and never from a
   `GET`. The legacy store, a format with no lease file, and the collector’s own format
   are never collected automatically.
10. **Other versions’ data is not an error:** No surface reports a legacy store or a
    sibling store as a problem.

### Why a Rebuild War Cannot Happen

A rebuild war needs two builds that each destroy, at one path, what the other wrote.

- **Different format ids:** The builds never write the same path (invariant 2), and
  neither deletes the other’s store while its owner runs (invariant 9).
- **The same format id:** The builds agree on the DDL and on every catalog model, so a
  database either publishes is well formed for the other.
  Neither replaces a well-formed database (invariant 5).
- **A disagreement the id cannot see**, such as two SQLite libraries that judge one file
  differently. The damage count lives in `format.json`, which a replacement does not
  touch, so the number of automatic replacements of one store is bounded by a constant
  until someone resets it.
  After that the store fails closed with `unknown_cache`.

A time window or an in-memory counter would not give this: short CLI processes reset an
in-memory counter, and a slow war is still a war.

Rows and blobs have a weaker guarantee.
A payload a build cannot parse is a miss, and the build overwrites it.
Two builds with one id and an undeclared difference in a payload model can therefore
refetch each other’s payloads while both show them.
That costs requests, bounded by each process’s rate governor, and never a notice or a
catalog. A declared version removes it, because the id changes.
T1 offers a stricter choice.

### Birth and Seeding

`ensure_born(home, slug, *, write)` in a new module,
`builtin_plugins/github/provider_seed.py`, brings a store to birth:

1. If the store is born, return.
2. List the candidates: the legacy catalog and each sibling store’s catalog.
   Read each header and keep those whose `user_version` this build uses or can upgrade.
3. On a read with no candidate, return.
   Nothing has been written.
4. Take the format lease as a writer and the store’s `.maintenance.lock`, which creates
   the store’s directory.
   If the store was born meanwhile, return.
5. Write `format.json` with the whole fingerprint and no birth, unless it is there.
6. Take the best candidate: the greatest `user_version`, then the most recently written.
   Hold its format lease shared, if it has a lease file, and copy its catalog with
   `export_snapshot` into a private file inside the store.
   Discard the copy if the candidate’s catalog or write-ahead log was replaced while it
   was made.
7. Run this build’s own `_upgrade` and `_state` on the copy.
   The copy is admissible exactly when they accept it: no other compatibility logic
   exists. A candidate that fails is skipped, up to a small fixed number of attempts.
8. Delete the blob pointer rows, and reset any other row that names a blob, so the copy
   reads as a catalog whose payloads were never fetched.
   T3 replaces this step with a carry-over.
9. Publish the copy with a no-replace rename.
10. Record the birth in `format.json`: the creating version, and what the store was
    seeded from or that it was born empty.
    A store born empty gets its catalog from the first write, as today.

Properties of this protocol:

- **One direction:** `_upgrade` only moves forward, and `_state` refuses a checkpoint of
  a newer projection, so data never flows from a newer format to an older one.
- **At most once:** A store is seeded at most once in its life: Reset records an empty
  birth, and so does a seed that fails.
  A store that was collected and later returns is a new store, and is born again.
- **Never fatal:** A seed that fails for any reason (a full disk, a busy legacy writer,
  an unreadable candidate) is logged and recorded in `format.json` as an empty birth.
  It never raises to a reader.
- **Where it runs:** `_initialize_path` calls it before the first write of any kind.
  `upgrade_catalog` calls it when the store has no catalog, which covers the two places
  that prepare a cache locally today: the list read and the list refresh job.
- **What a crash leaves:** Before the rename nothing is published: the next attempt
  removes the abandoned copy and starts over.
  After the rename the catalog is present, so the store is born, and the next writer
  records the birth as unknown.
- **Why the copy is checked:** The legacy store has no lease, so a released version can
  reset it during the copy.
  SQLite pairs a database with whatever write-ahead log is at its path, so a copy that
  spans a replacement could mix two databases.
  Comparing the inodes of both files before and after the copy rules that out.

### Format Leases and Garbage Collection

**The lease:** `locks/providers/<format-id>.lock` is an empty file.
A process takes a shared `flock` on it at its first provider access and keeps it until
it releases its cache-use lease on that cache root.
The kernel releases a `flock` when its holder dies, however it dies, and
`cache/probe.py` already verifies `flock` in the cache’s `locks/` directory.
One lease covers every source: a live process of a format protects all of that format’s
stores in the cache.

**Acquisition:** `require_format_lease(home, slug, *, write)` runs first in the few
functions every provider access passes through: the catalog’s pool wrappers,
`_initialize_path`, and `catalog_blob_store` in `pull_catalog.py`, and `clear_pulls`. A
blob is opened only through the blob store or after a pointer row was read from the
catalog, so one of them has run before any provider file is opened.

- Once the lease is held, the call is a dictionary lookup.
- A write takes the lease, creating the lease file if it is missing.
  It does so only for a published source, as `ensure_pulls_directory` requires today, so
  a cache with no layout record gains no entry under `locks/`.
- A read takes the lease only when the store’s directory and the lease file both exist,
  and creates neither.
  Otherwise it answers absent and opens nothing.
- The descriptor is close-on-exec, is attached to the root’s use lease in
  `storage_lease.py`, and closes with it, after the pool has closed its connections.
- A process that cannot take the lease, because a collector holds it past a short
  bounded wait or the file cannot be opened, treats its store as absent and unwritable,
  and tries again on its next provider access.
  It never proceeds without the lease.
- A holder touches its lease file when it takes the lease, and again on a later provider
  access once the stamp is older than `PROVIDER_LEASE_TOUCH_S`. The file’s age is
  therefore the time since a process of that format last used the cache, to within that
  interval. This touch is the one write a read can cause outside a seed.

A test holds the construction to its claim.
A Python audit hook on the `open` and `sqlite3.connect` events fails any GitHub test in
which a process opens a file under a provider store without holding that format’s lease.
A probe confirmed that the catalog’s reads, writes, and blob staging raise those events.

**Automatic collection:** `collect_idle_formats` runs from the write path, at most once
per process and source, on a worker bound to the cache-use scope.
It never runs from a `GET`. It first removes whatever an earlier collection left in
`provider/.trash/`. Then, for each sibling store of the source, it:

1. skips the collector’s own format, the legacy store, names that are not format ids,
   and formats with no lease file;
2. skips a format whose lease file was touched within `PROVIDER_FORMAT_RETENTION_S`;
3. tries a non-blocking exclusive `flock` on the format’s lease and skips the format if
   that fails;
4. renames the store into `provider/.trash/` under a unique name, and releases the lock;
5. removes the renamed directory.

The exclusive lock excludes every process of that format, every seeder reading it, and
every other collector, so the store’s own maintenance lock is not needed.
The rename takes the whole store out of reach in one step, so no process ever finds a
catalog without its write-ahead log, or pointer rows without their blobs.
A collector that dies after the rename leaves a directory in `.trash/`, which no path
helper spells and the next collection removes.

**What collection cannot prove, it does not do:** Released versions hold no format
lease, so the legacy store is never collected automatically.
Lease files are removed only under the exclusive cache-use lease, so the inode a live
process holds is the one a collector locks.
Stores of a source no build writes any longer are left to the whole-source selectors
`metab cache clean` already has.

**If the construction is ever wrong:** A store removed under a live process reads to
that process as a store another process reset: the pool already detects a replaced or
missing database by its inode and admits it again, and the data is fetched again.
The lease is what makes that event not happen; this is what bounds it if it does.

### Reset Saved Data and `metab` Cache Commands

- **Reset saved data** and `POST cache-clear` act on the running build’s store for the
  served source, and nothing else.
  `clear_pulls` needs one change: it leaves the store born and empty.
  It keeps `format.json` and rewrites it with an empty birth and the damage count
  cleared, and writes it when the store was not born, so nothing is seeded afterward.
  The response keeps its shape.
- In the browser the reset is one control for the page: `createSavedDataReset` in
  `static/plugin-sdk-views.js`, which a surface reaches as
  `window.metabrowser.savedGitHubData`. Every surface that offers Reset presses it,
  presses made together send one `POST`, and every surface that shows saved GitHub data
  reads again when the clear answers.
  One press therefore clears this build’s store for all of them, and no phase gives a
  view a reset of its own.
- The page stops waiting for a clear at `SAVED_DATA_CLEAR_TIMEOUT_MS` in that file,
  which is set past the wait `clear_pulls` can spend on the maintenance `DirLock` (the
  default `timeout_s` in `cache/local_sqlite.py`). The lease that
  [Phase 2](#phase-2-format-lease) takes first in `clear_pulls` adds a wait in front of
  that one. The two together have to end before the page’s deadline, or the page says a
  reset failed that the server then performs.
- **`metab cache clean --source <slug> --apply`** still removes the whole source: every
  provider store, the legacy store, and the records.
  It runs under the exclusive cache-use lease, as today, so nothing is running.
- **`metab cache list`** shows each source’s provider formats: the id, whether it is
  this build’s, its size, when its format was last used, whether a process holds its
  lease, and how it was born.
  The legacy store is one of the rows.
- **`metab cache clean --provider-formats <which>`** is new.
  It selects provider stores without their source: `other` for every keyed store except
  this build’s, `legacy` for `pulls/`, or `all` for both.
  It previews by default and applies under the exclusive cache-use lease.
  This build’s own store is cleared by Reset, not here.
- **`metab doctor`** checks this build’s store only.
  Another format’s store is not a finding.
  When the legacy store has been idle past the retention age it adds a note with the
  cleanup command.
- The remedy the compatibility registry prints for the catalog stops recommending
  `metab cache clean --source`, which would now destroy other versions’ data.
  It names Reset and the `cache-clear` command instead.

### Unknown and Corrupt Files

- **This build’s catalog is damaged** where SQLite reports it after the versions were
  read, or is empty or not a database: it is replaced, counted, logged, and refetched.
- **This build’s store cannot be verified**: the versions cannot be read, the shape or
  the checkpoint disagrees with the id, `format.json` is unreadable or names another
  fingerprint, or the damage count is spent.
  The store is kept and reads `unknown_cache` with Reset, which now costs only this
  build’s data.
- **A version number in this build’s store other than its own** can only be damage or
  tampering. Until Phase 7 removes them, today’s paths still answer it: an older catalog
  is upgraded in place and a newer one reads `newer_cache`, where Reset now clears only
  this build’s store.
- **Another format’s store, whatever it holds**, is not opened except as a seed source,
  where a failed validation only skips it.
- **A lease file that is not a private regular file** is refused like a damaged
  `use.lock`; the provider store is unavailable until it is repaired.

In a store only one format writes, damage where the versions are kept can no longer hide
a newer version, so Phase 7 moves it into the first group.

### Network Cost, Rate Limits, and Offline Behavior

- **First open after an upgrade, with an admissible older catalog:** no request for the
  list, statuses, or operational rows.
  Payloads kept as blobs are fetched as pages ask for them until T3 lands.
- **First open with no admissible catalog** (a downgrade, or a format from another line
  of development): one full list fetch, at one GraphQL point for each page of
  `PAGE_SIZE` rows, under the same speculative budget as any first visit.
- **Steady state:** The budget in `gh_budget.py` is per process and read from GitHub’s
  headers, so isolation changes nothing for one process.
  Builds of different formats no longer share fetched rows, so the account’s traffic
  grows with the number of formats in use at once, not with the number of processes.
  Builds of one format still share one store.
- **Rate-limit holds** are kept by the process that was refused and in the refresh stamp
  its catalog stores. Neither crosses formats, so each format learns of a hold with one
  refused request of its own.
- **Offline:** A born store reads as today.
  An unborn store with an admissible older catalog seeds locally and shows the list.
  An unborn store with nothing to seed from shows an absent list and the refresh’s own
  failure, with Retry.
  Nothing is deleted in any of these.

### What Readers of the CLI and API See

- No envelope changes shape.
  A store another version wrote is indistinguishable, to a reader of `metab api`, from a
  repository first visited.
- No provider data another version wrote produces `newer_cache`. The outcome stays in
  the closed vocabulary because the layout-level refusal in `github/checkout.py` and
  `checkout_store.py` still produces it.
- `unknown_cache` and `cache_unwritable` keep their meaning and their notices.
- `GET /api/cache/source/{slug}` and `metab cache list --json` gain the list of provider
  formats. The paged `/api/cache/sources` route is unchanged, because its cost is
  measured beside it in `cache/projection.py`.
- Births, seeds, damage replacements, and collections write an event to the event log,
  so `Details` can show them.

### Released Versions

Released versions keep today’s file names, and nothing in this plan asks them to change.

- `v0.16.0` to `v0.18.0` use `sources/<slug>/pulls/` in an `f04` cache.
  A build with this plan never writes there, so no new build can strand a released one.
- A released catalog seeds the new build’s store on first use.
  Upgrading costs no list refetch, and downgrading finds the released catalog exactly as
  the released version left it.
- A released version’s reset empties `pulls/` only.
  Its cache commands count a keyed store inside its source and remove it only with the
  source, under the exclusive lease that every running build blocks.
- A legacy catalog that an unrebased development build already upgraded in place stays
  `newer_cache` for the released version until one reset there.
  After that, no build with this plan upgrades it again.
- Releases before `v0.16.0` cannot open an `f04` cache and are unaffected.
- The macOS app runs an installed `metab` that it finds or the user chooses, so its
  provider format is that CLI’s.

### Backward Compatibility Requirements

Following `tbd guidelines backward-compatibility-rules` and
[Compatibility and Legacy Code](../../../dev-workflow.md#compatibility-and-legacy-code):

- **Internal code:** DO NOT MAINTAIN. The helpers change meaning in one commit, and the
  in-place upgrade of a live file is deleted once the stack has merged.
- **Library APIs:** N/A.
- **Server APIs:** DO NOT MAINTAIN. `/api/*` ships with its only consumers.
  The added field on `GET /api/cache/source/{slug}` gets a changelog fragment.
- **Plugin and extension APIs:** N/A. `PLUGIN_SDK_VERSION` is untouched.
- **File formats, legacy store:** MIGRATE, read only.
  The consumer is every catalog a released `metab` from `v0.16.0` to `v0.18.0` wrote
  under `sources/<slug>/pulls/`, which those versions cannot update alongside this
  change. The existing `_UPGRADES` chain is the migration, applied to a copy.
  Tests: seeding from each version `_UPGRADES` names, and from a catalog the `v0.18.0`
  code wrote. Removal: when no supported release writes `pulls/`, delete legacy seeding
  and the upgrade steps below the first keyed release’s schema.
- **File formats, keyed stores:** VERSION + FAIL FAST inside a store, by the format id
  and the fingerprint in `format.json`. MIGRATE between stores at birth, for stores a
  released keyed version wrote.
  Seeding between development builds follows from the same code and is not what
  justifies it.
- **File formats, `format.json` read by another version:** `metab cache list` reads
  another format’s record for display only and shows it as unreadable when it does not
  parse. The consumer is the mixed-version cache this plan creates.
- **Persisted client state:** N/A.
- **Database schemas:** covered by the two file-format entries; within one store the
  schema is exact.

## State Table

The conditions are those of the provider store of the running build, for one source.

| Condition | Pages | `metab api` GET | Refresh | Reset and `cache-clear` | `metab cache list` and `metab doctor` |
| --- | --- | --- | --- | --- | --- |
| **C1** The store is born and valid | Draw from disk and refresh as today | `current` or `stale` | `succeeded`, or its own failure | Clears this store; the next fill comes from GitHub | The format is listed as this build’s; doctor is `ok` |
| **C2** Not born; an admissible older catalog exists | The Pulls tab and page draw the carried list from disk, then refresh as C1. Other pages behave as C3 until the store is born, then draw from it | The list route seeds once and answers `current` or `stale`. Other routes answer `absent` and write nothing | The first write seeds, then publishes | Leaves the store born and empty: nothing is seeded, and the next fill comes from GitHub | Both formats are listed; after birth this one names its seed source; doctor is `ok` |
| **C3** Not born; only newer, unknown, or no other data | Loading while the first refresh runs, then data. No cache notice and no Reset button | `absent` with `not_cached` and no last refresh. Nothing is written; other stores are untouched | Fetches from GitHub, creates the store, publishes | Leaves the store born and empty | Other formats are listed with their sizes; doctor is `ok` |
| **C4** This store’s catalog is damaged, within the bound | `absent`, then refreshed as C3; no notice | `absent` | Replaces the catalog once, counts and logs it, then fetches | Clears the store and the count | Doctor is `ok`: nothing refuses a write, and the next write repairs the store |
| **C5** This store cannot be verified | The `unknown_cache` notice with **Reset saved data**; automatic refresh pauses, as today | The envelope carries `unknown_cache` in its last refresh | Refuses before asking GitHub; `unknown_cache` | Clears this store only and ends the condition | Doctor reports a problem and names Reset |
| **C6** The cache is not writable | This store’s data if it exists, else absent with the `cache_unwritable` notice | Data, or `absent` | `cache_unwritable`; no seed is attempted | `409` with `cache_unwritable`, as today | The list still reads; doctor reports that the directory is not writable |
| **C7** `layout.yml` names a newer layout | Unchanged: the whole cache is refused | Unchanged | Unchanged; `newer_cache` from the layout | Unchanged | Unchanged |
| **C8** Offline, or GitHub refuses | C1: data with the refresh’s own notice. C2: the carried list. C3: absent with the failure’s notice and Retry | As the store’s condition | `network_error`, `rate_limited`, or the cause GitHub gave | As the store’s condition | Unchanged |

Three rules read across the table, for the audit in `mb-bpx2`:

- A page shows loading only while a refresh it started, or one the envelope reports as
  `refreshing`, is in flight.
  When that refresh ends in failure, the page shows that failure’s notice.
- A cache notice appears only in C5, C6, and C7. No notice mentions another version’s
  data.
- Every page family reads the same envelopes.
  The Pulls tab and page read the list; the pull request page reads the record, changed
  files, and timeline; Overview, Pulse, Activity, and Contributors read repository
  metadata, contributors, and activity.
  None of them has a state of its own for another version’s data.

## Landing with the Issues Stack

The plan changes files the stack does not, and reaches the stack’s functions through
lines it leaves alone.

- **No call-site changes:** The helpers keep their names, so the stack’s new callers in
  `issue_catalog.py`, `issue_record.py`, and `pull_commits.py` land in the keyed store
  with no edit. The stack’s one direct call to the pool, a vacuum in `issue_catalog.py`,
  follows catalog reads in the same process, and the lease test holds it to that.
- **Hooks sit in untouched code:** Birth is called from `_initialize_path` and from the
  `FileNotFoundError` branch of `upgrade_catalog`, whose callers the stack rewrites
  around but does not rename.
  The damage rule lives in `_replacing_damage`, which the three write paths share
  (`catalog_write_tx`, `publish_page`, and `write_pull_statuses`), in `catalog_refusal`,
  and in the two pool wrappers, with a new error subclass, and leaves `_state` alone.
- **The constants the stack changes stay where they are:** `CATALOG_SCHEMA`,
  `CATALOG_PROJECTION`, and `PULL_RECORD_PROJECTION` are read from the modules that
  define them, so the stack’s new values need no edit here.
  The three constants this plan moves sit in lines the stack does not change.

**If this plan merges first:** The stack rebases onto it.
Schema 9 gets its own store and seeds from schema 8 through the stack’s own
`_UPGRADES[8]`. What breaks does so loudly and is fixed mechanically:

- the gate names the version constants the stack adds in its three new modules, which
  move into `provider_format.py`;
- the transcripts both changes regenerate, `cli-doctor` and `cli-github-pulls-failures`
  among them, are regenerated and not merged by hand, as is the one that shows the
  format id;
- any test in the stack that spells `pulls/catalog.sqlite3` fails the path-spelling
  check.

**If the stack merges first:** This plan lands at schema 9. A legacy catalog already at
9 with the exact schema is an admissible seed of the same version.
The plan’s commit moves the stack’s constants with the other three and updates the tests
the stack added.

**In both orders**, builds without this plan keep contesting `pulls/`, and a build with
it is no longer affected by them.
Removing the dead in-place upgrade paths waits until the stack has merged, because the
stack edits `_state`, `_UPGRADES`, and `_EXPECTED_SCHEMAS`. The architecture documents
and the index of plans, which the stack also edits, are updated in the phase that
changes the behavior they describe.

## Implementation Plan

Phases 1 to 3 form one stack and reach a release together.
Phase 1 alone removes the dead end, at the cost of one refetch for each format and
source.

### Phase 1: Format-Keyed Paths

- [x] Add `builtin_plugins/github/provider_format.py` with `PROVIDER_STORE_PROTOCOL`,
  `format_inputs()`, `format_fingerprint()`, and a cached `format_id()`. Move
  `REPO_METADATA_SCHEMA_VERSION`, `REPO_RELEASES_SCHEMA_VERSION`, and
  `REPO_ACTIVITY_SCHEMA_VERSION` into it, hold the versions that payload models declare
  on themselves in `PAYLOAD_VERSIONS`, and add the gate that names a version constant or
  a model’s version field of the plugin that is not an input.
- [x] Add `provider_store_format()` to `cache/providers.py`, validating the id with
  `is_entry_name`.
- [x] In `cache/paths.py`, add `PROVIDER_STORES`, `source_provider_stores(slug)`,
  `legacy_pulls_directory(slug)`, and `legacy_pulls_catalog(slug)`, and make
  `source_pulls_directory(slug)` return the build’s own store.
- [x] In `pull_catalog.py`, add `CatalogDamagedError`, raise it where SQLite reports
  damage, an empty file, or no database, replace only on it in the three write paths
  (`catalog_write_tx`, `publish_page`, and `write_pull_statuses`, through
  `_replacing_damage`), and report any other unusable catalog as `unknown` in
  `catalog_refusal`.
- [x] In `cache/compatibility.py`, derive the `pull_catalog` entry’s path from the
  helper and replace its remedy; update the label and remedy in
  `cli/doctor.py::_incompatible_cache_sources`.
- [x] Spell every provider path in `tests/` through the helpers, and add the
  path-spelling check.
- [x] Add the two-process isolation test and the format id tests.
- [x] Update the transcripts that pin a newer legacy catalog as `newer_cache`
  (`tests/golden/cli-doctor.tryscript.md`, `tests/golden/cli-github-pulls-failures.txt`,
  and the tests beside them) to pin an untouched legacy file and a refetch.
  The refetch beside another version’s store is pinned in a transcript of its own,
  `tests/golden/cli-github-pulls-other-stores.txt`, because the failures transcript is
  near the line budget of `devtools/check_goldens.py`.
- [x] Write the changelog fragment, and update the layout tree and the catalog admission
  text in the storage, GitHub plugin, and repository cache documents under References.

### Phase 2: Format Lease

- [ ] Add `provider_format_lease(format_id)` to `cache/paths.py` and
  `open_provider_format_lease` to `cache/locks.py`, beside `open_cache_use_lease` and
  with its verification.
- [ ] Add `attach_companion_lease(home, descriptor)` to `storage_lease.py`: the
  descriptor closes with the root’s use lease after the scope-close callbacks, and in
  the fork handler.
- [ ] Add `require_format_lease(home, slug, *, write)` and `PROVIDER_LEASE_TOUCH_S` to
  `provider_format.py`, and call it first in `_database`, `_write_tx`,
  `_finish_upgrade`, `_initialize_path`, `_replace_path`,
  `vacuum_catalog_after_backfill`, `catalog_blob_store`, and `clear_pulls`.
- [ ] Bound the lease wait in `clear_pulls` so that it and the maintenance lock’s wait
  end before the page’s deadline for a clear (`SAVED_DATA_CLEAR_TIMEOUT_MS` in
  `static/plugin-sdk-views.js`), with a check that fails when they do not.
- [ ] Add the lease-before-access audit hook to the GitHub test modules.
- [ ] Bump `PROVIDER_STORE_PROTOCOL`.

### Phase 3: Birth and Seeding

- [ ] Add `builtin_plugins/github/provider_seed.py` with the `format.json` model,
  `ensure_born(home, slug, *, write)`, candidate selection, the inode check around the
  copy, and the damage count with `MAX_DAMAGE_REPLACEMENTS`.
- [ ] Add `publish_if_absent(home, relative_path, staged)` to the pool in
  `cache/local_sqlite.py`, publishing a staged file with a no-replace rename under the
  maintenance lock.
- [ ] Call `ensure_born` from `_initialize_path` and from the `FileNotFoundError` branch
  of `upgrade_catalog`.
- [ ] Make `clear_pulls` leave the store born and empty.
- [ ] List the rows outside `blob_meta` that name a blob, and reset them at seeding.
- [ ] Measure seed time against catalog size on the largest real catalog available, and
  record the result beside any bound it justifies.
- [ ] Bump `PROVIDER_STORE_PROTOCOL`.

### Phase 4: Inventory and Explicit Cleanup

- [ ] Add the provider formats to `GET /api/cache/source/{slug}` (`cache/wire.py`,
  `cache/projection.py`) and to `cli/cache_maintenance.py::_source`.
- [ ] Add `--provider-formats` to `metab cache clean` (`cli/commands/cache_cmd.py`,
  `cli/cache_cli.py`).
- [ ] Add the idle legacy note to `metab doctor`.
- [ ] Add the parity row and transcripts, with the format id unscrubbed in one of them.

### Phase 5: Automatic Collection

- [ ] Add `builtin_plugins/github/provider_collect.py` with `collect_idle_formats` and
  `PROVIDER_FORMAT_RETENTION_S`, called from the write path once per process and source,
  with the rename into `provider/.trash/` and the sweep of what is left there.
- [ ] Hold the seed source’s lease during a seed.

### Phase 6: Blob Carry-Over

- [ ] Measure the copy rate through the private-file helpers on a real blob directory.
- [ ] At seeding, save the pruned pointer rows to a sidecar in the store; on the write
  path, copy each blob from the seed source, verify its digest, stage it, and insert its
  pointer only if none exists; bound each run by bytes and resume across runs.

### Phase 7: Cleanup After the Stack Merges

- [ ] Delete what a store with one shape cannot reach: `allow_previous` on the live
  file, `_sweep_legacy_pulls_json`, the in-place branch of `upgrade_catalog`, and the
  newer-version refusal of the live file.
- [ ] Make damage where the versions are kept replaceable in this build’s store.
- [ ] Rewrite the schema-bump policy in
  [Storage, Caching, Schemas, and Data Flow](../../architecture/arch-storage-and-data-flow.md):
  a bump needs an `_UPGRADES` step so seeding can carry rows forward, and costs a copy
  for each source rather than a risk to other builds.

## Testing Strategy

Each test states an invariant, and none restates a path or a constant from the source.

- **Two processes of different schema versions share a directory:** Modeled on
  `test_multiprocess_wal_contention_has_zero_lock_errors`: one process runs the build as
  it is, the other raises `CATALOG_SCHEMA` before it first computes its id, and both
  write rows and blobs to one source at once.
  Neither sees an error, neither logs a replacement, each store holds exactly its
  writer’s rows, and a legacy catalog of a third version is byte-identical afterward.
  A variant gives both processes one schema number and different DDL.
- **The format id:** It changes when the DDL, any version constant, a constraint of a
  catalog model, or the protocol number changes; it does not change for a docstring; it
  is equal across processes and hash seeds.
  The gate fails for a provider version constant that is not an input.
- **One spelling:** A scan of `src/` and `tests/` finds no provider path outside
  `cache/paths.py`.
- **Legacy is frozen:** After a list read, a refresh, a reset, and a collection, a
  legacy store of each kind (older, current, newer, unreadable) is byte-identical.
- **Damage:** A truncated catalog is replaced and counted; past the bound the store
  reads `unknown_cache`; a reset restores it.
  A well-formed catalog of another shape is never replaced.
- **Seeding:** From each version `_UPGRADES` names; from a catalog written by the
  `v0.18.0` code, kept as a fixture; from a sibling held open by a live process.
  A newer, unknown, or differently shaped candidate is skipped.
  A copy made across a replacement of its source is discarded.
  Two processes born at once seed once.
  A store reset before or after its birth does not seed.
  A failed seed leaves an empty born store and no stray file.
- **Reads write only at birth:** A list read in C3 leaves the cache byte-identical.
  A list read in C2 changes only this build’s store and its lease file.
  A read in C1 changes at most the stamp of its lease file.
- **Leases:** No provider file is opened without the format’s lease, across the GitHub
  test modules. A store whose format a subprocess holds is not collected; after the
  subprocess is killed and the retention age has passed, with the clock injected, it is.
  A collector stopped after the rename leaves nothing a build can open, and the next
  collection removes the rest.
  The legacy store, a format with no lease file, and the collector’s own format are
  never collected. No `GET` collects.
- **Surfaces:** Transcripts for the list route in C2 and C3, the refresh outcomes,
  `cache-clear` beside a sibling store, `metab cache list`, and `metab doctor` with
  another format present and with this store unverifiable.
  The browserless Pulls panel session shows no notice in C3.
- **Released versions:** Before each release that changes the format id, run the latest
  published `metab` against a cache the candidate wrote, and the reverse, as
  [Choosing a Version](../../../dev-publishing.md#choosing-a-version) already requires
  for the app.

## Rollout Plan

1. Land Phases 1 to 3 as one stack.
   From then on a build with the plan cannot be stranded, and cannot strand another.
2. Rebase the open development builds that share the cache.
   Until each is rebased it keeps using `pulls/`.
3. Land Phases 4 and 5, and confirm the retention values against the owner’s cache.
4. Decide T3, then cut the first release with keyed stores.
   Its changelog says what an upgrade carries over and that the legacy data remains
   until cleaned.
5. Land Phase 7 after the issues stack has merged.

## Tentative Decisions

Each states what the plan takes until it is reviewed, then the alternative.

- **T1, what the id covers:** The plan takes the catalog’s DDL, constants, and models,
  every declared payload version, and the protocol number.
  The stricter choice adds a committed digest of every payload model, checked by a test,
  which closes the row-level churn described above for committed builds.
  It costs a recomputed line in every pull request that touches a payload model, and a
  conflict at each layer of a stack that does.
- **T2, where the id is recorded:** The plan computes it at run time and shows it
  unscrubbed in one transcript, so a change of format is visible in review and
  regenerated mechanically.
  The alternatives are a committed constant or no record.
- **T3, blobs at seeding:** The plan seeds the catalog alone in Phase 3, and lands the
  measured carry-over of Phase 6 before the first release with keyed stores, so that
  upgrading from `v0.18.0` keeps cached records offline.
  The alternative is to release without it and say so.
- **T4, retention:** The plan uses an age alone, as a named constant beside the
  collector; 30 days is proposed, to be confirmed by measuring the owner’s cache.
  A cap on idle formats for each source would bound disk use more tightly, but builds
  that are run in turn would evict each other, and the oldest would refetch each time.
  The lease stamp is refreshed about daily from any provider access.
  Stamping from writes alone would keep every read free of writes, and would let a build
  that only reads for a month lose its store when it stops.
- **T5, the legacy store:** The plan removes it only on request, with a doctor note once
  it is idle. An automatic removal would need a moment with no process on the cache at
  all, and taking the exclusive cache-use lease to find one would make a concurrent
  start fail.
- **T6, the cache commands:** The plan adds the field on the single-source route and in
  `metab cache list --json`, and `--provider-formats` with `other`, `legacy`, and `all`.
  The names are open.
- **T7, the damage bound:** The plan ships it, cleared only by Reset; three replacements
  are proposed. Without it the same-format case rests on two SQLite libraries agreeing,
  which is likely but not a construction.
- **T8, read-only caches:** A cache that cannot be written is readable only by builds
  whose format already has a store in it.
  Reading an older store in place would be a tolerant reader with no known consumer.
- **T9, seeding on reads:** The plan seeds only where a cache is prepared locally today,
  so no other `GET` creates a store.
  Seeding on any catalog read would show carried data on every page at first open, at
  the cost of a write, and possibly a long one, inside arbitrary reads.
- **T10, the store-side banks:** The plan leaves them, and proposes a bead to put the
  manifest schema and the measure digest in their file names, which removes their mutual
  recomputation by the same construction.

## References

- [Status Messages, Error Surfacing, and Compatibility Rigor](../done/plan-2026-12-23-status-errors-and-compatibility-rigor.md):
  the decision this plan supersedes, and the notices it keeps.
- [Storage, Caching, Schemas, and Data Flow](../../architecture/arch-storage-and-data-flow.md):
  the storage tiers, the schema-bump policy, and the historical row on `pulls/`.
- [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md): the catalog’s
  admission,
  [Clearing the Cache](../../architecture/arch-plugin-github.md#clearing-the-cache), and
  what is drawn from disk.
- [Repository Cache](../../architecture/arch-repository-cache.md): the layout, the
  locks, and the cache-use lease.
- [Parity Registry](../../architecture/arch-parity-registry.md): where the new route
  field and its transcripts are registered.
- [Development Workflow](../../../dev-workflow.md#compatibility-and-legacy-code): the
  repository’s rules on compatibility layers.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
