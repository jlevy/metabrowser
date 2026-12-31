# Plan: Cache Format Isolation and Seamless Refetch

**Date:** 2026-12-25 (last updated 2026-12-30)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Active under epic `mb-x0ay` (implementation bead `mb-9oao`; spec bead
`mb-3wyd` and loading audit `mb-bpx2` closed).
Phases 1 and 2 shipped on `main` in pull request #1236 (`19312d51b`; `mb-al2p` and
`mb-ktdy` closed), and follow-up provider-store and refresh-recovery fixes in formal
stack #1245 (#1251 and #1254–#1257; `ed1b6733b`) merged to `main` on 2026-12-27. Phases
3–7 (`mb-tqjx`, `mb-g4x2`, `mb-f6f6`, and `mb-6f7f`, with Phase 7 unblocked since Issues
pull requests #1200–#1204, #1212–#1216, and #1218–#1220 merged on 2026-12-26) and
tentative decisions T2, T4–T7, and T10 (`mb-kju1`) remain open.
[Phase 1](#phase-1-format-keyed-paths) gives each provider format a store of its own,
and [Phase 2](#phase-2-birth-and-carry) fills a new store from the one before it.
The two landed together, so an upgrade keeps what the earlier version saved.
[What an Upgrade Still Loses](#what-an-upgrade-still-loses) names every case where
someone is worse off than before this plan.
The choices under [Tentative Decisions](#tentative-decisions) each carry a
recommendation, which the plan follows until the owner reviews them; T1, T3, and T9 are
settled by what Phase 2 built.
Supersedes the settled decision “Catalog filename layout” and the matching non-goal of
[Status Messages, Error Surfacing, and Compatibility Rigor](../done/plan-2026-12-23-status-errors-and-compatibility-rigor.md),
and narrows its decision on the doctor’s exit status to a build’s own store.

## Overview

Several builds of Metabrowser share one cache directory: development builds in separate
worktrees, the installed `metab`, and the macOS app.
The GitHub provider used to keep one SQLite catalog per source.
A new version could upgrade the shared file and leave older builds answering
`newer_cache`. Resetting the saved data cost both versions their cached records.

Since CLI 0.19.0 each provider format has its own directory inside the source.
A build reads and writes only the directory named by its own **format id**, so it never
meets another format’s file where it works.
Data another build wrote is not an error: the build fills its own directory, from an
older sibling on disk when one is usable and from GitHub otherwise, without a notice.
Idle directories are to be collected only when a kernel lock proves no process of that
format is running, which is a later phase.

Three properties are claimed and tested:

- **No dead end:** Another version’s provider data never produces a notice or a refusal.
- **No rebuild war:** Two builds cannot destroy each other’s catalog in turn, by
  construction of the paths and not by timing.
  A persisted bound on replacements is added with the lease.
- **No collateral loss:** Reset and replacement touch only data whose owner is the
  acting build, and collection, when it is built, only data whose owner is provably not
  running.

## Goals

- A build never answers `newer_cache` or `unknown_cache` because of provider data
  another version wrote, and never shows loading for work that is not in flight.
- No build writes, upgrades, replaces, or deletes a provider file another format owns,
  including the files of released versions.
- The first open after an upgrade costs no GitHub request for anything the catalog holds
  when an older catalog is on disk, and works offline: the rows are there when a page
  first reads, not after a refresh that may fail.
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
The carry’s own cost was measured afterwards and is kept:
`devtools/bench_provider_seed.py` makes it again, and the results are beside the bounds
in `provider_seed.py`.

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
  row intact. Phase 2 does not copy with `export_snapshot`. It copies pages with SQLite’s
  backup inside the catalog’s own read of the candidate, for four reasons: that read
  checks the header before it opens anything and admits the exact schema before a page
  is copied; it validates a lock-free read against the file before and after, where an
  `immutable` connection that an owner writes across can return anything; it runs none
  of the candidate’s SQL, where `VACUUM INTO` rebuilds through the candidate’s schema;
  and the copy goes into an owner-only file created beforehand, never one SQLite creates
  under the process’s umask.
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
  The model schemas have since left the id, because Pydantic renders them
  ([The Format ID](#the-format-id)). Importing the eleven payload modules that
  `pull_catalog.py` does not import cost 211 to 686 ms.

Released versions were also read at their tags.
`v0.16.0`, `v0.17.0`, and `v0.18.0` write layout `f04`, measure a source directory as a
whole, create `locks/providers/` in the home skeleton, and remove every entry of
`pulls/` on reset. `v0.15.0` writes layout `f03` and refuses an `f04` cache as a newer
layout.

### The Issues Stack

Pull requests #1200–#1204, #1212–#1216, and #1218–#1220 added issues to the GitHub
plugin (merged on `main` on 2026-12-26 after pull request #1236, unblocking Phase 7
dead-path cleanup `mb-6f7f`). The stack sets `CATALOG_SCHEMA` to 9 with an upgrade step
from 8, and raises `CATALOG_PROJECTION` and `PULL_RECORD_PROJECTION` in layers that do
not change the schema number.
It adds version constants in three new modules (`issue_catalog.py`, `issue_record.py`,
and `pull_commits.py`) and callers of the path helpers there.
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
  carry what it holds into its own store.
- The three helpers in `cache/paths.py` keep their names and signatures and return the
  build’s own store, so every caller, present and future, lands there without a change.
- A store is **born** once: carried from the best older store on disk, or empty.
- A process holds a shared kernel lock on its format’s lease file for as long as it uses
  the cache. A store is collected only by a process that holds that lock exclusively.
  Both are later phases.

### Options Considered

| Option | Verdict | Why |
| --- | --- | --- |
| One file, tolerant readers | Rejected | Released versions already admit an exact schema and cannot be taught otherwise. A reader that accepts unknown future shapes is a speculative compatibility layer with no nameable consumer |
| File or directory named by the schema integer alone | Rejected | Two builds with one number and different shapes share a path and replace each other, as measured. The stack changes projections without changing the number |
| A committed format constant in the name | Rejected | A working tree with an edited schema and a stale constant shares a path with a different shape, which is the failure the plan removes |
| One directory per build or per commit | Rejected | Every build would refetch or carry again, and directories would grow without bound for no isolation benefit |
| One `METABROWSER_CACHE_DIR` per build | Rejected | It duplicates the Git stores, which are large and not disposable, and needs the user to arrange it |
| A `layout.yml` bump | Rejected | Released builds would refuse the whole cache |
| Replace a newer catalog automatically | Rejected | It is the rebuild war |
| Format directories inside `pulls/` | Rejected | Released versions remove every entry of `pulls/` on reset |
| A new top-level cache area | Rejected | Released maintenance drops to audit only, refusing every cleanup, when the cache has an unrecognized top-level area; it measures a source directory as a whole |
| New helper names beside the old ones | Rejected | A caller left on the old name would write to the legacy store without failing. The stack adds such callers |
| A read that falls back to another format’s store | Rejected, but for one state | The path a write lands on would depend on what happens to be on disk. While a store cannot be born, a read answers from an earlier store’s catalog, and no write lands there ([When the Store Cannot Be Born](#when-the-store-cannot-be-born)) |
| **Format-keyed directory beside `pulls/`, content-derived id** | **Chosen** | Disjoint by construction, tolerated by released versions, and no call site changes |

### File Naming

```text
<cache>/
  locks/
    providers/
      <format-id>.lock            format lease, empty, never unlinked while the cache is in use (Phase 3)
  sources/<slug>/
    source.yml  state.yml  store-alias.yml
    pulls/                        legacy store, owned by released versions
    provider/
      .trash/                     collected stores on their way out (Phase 5)
      <format-id>/                one provider store
        format.json               the record that a Reset emptied the store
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
  by the carry and by collection, is to be listed as unrecognized by `metab cache list`
  (Phase 4), and is removed only with its source.
- `format.json` is written by Reset alone, and its presence is what counts: to this
  build, whose store is then born, and to the build of every other format, which reads
  it for the time of the latest Reset (`cleared_at` in `provider_seed.py`). A later
  phase that records anything else about a store, its fingerprint or its damage count,
  keeps it in a file of its own, because a build that is already released reads this one
  as a Reset.

### The Format ID

The id answers one question: may two builds share a store?
It is the SHA-256 of a canonical JSON document, computed once per process by
`format_id()` in `builtin_plugins/github/provider_format.py`.

Its inputs (`format_inputs()`) are:

- the catalog’s tables and indexes (`_SCHEMA`, which embeds the blob pointer table);
- `CATALOG_SCHEMA`, `CHECKPOINT_SCHEMA`, and `CATALOG_PROJECTION`;
- every payload version constant of the provider store, such as `PULL_RECORD_SCHEMA` and
  `REPO_ACTIVITY_SCHEMA_VERSION`, and the version each model declares on itself in a
  `Literal` field, such as `CachedCore.schema_version`, which `PAYLOAD_VERSIONS` in
  `provider_format.py` holds as copies that the gate compares with the models’ source;
- `PROVIDER_SHAPES`, a digest of the shape of every model the store keeps: the catalog’s
  checkpoint, row, and status, and every payload and operational record;
- `PROVIDER_STORE_PROTOCOL`, a number for the coordination rules of this plan.

Rules that keep it sound:

- **Every input is a literal this repository spells:** Nothing a dependency renders is
  hashed. An install does not pin Pydantic, so an id that held a model’s JSON Schema, as
  the first form of this plan did, could move on a dependency upgrade and take one
  Metabrowser to another store.
  `tests/test_github_provider_format.py` fails for an input that is not text or a whole
  number, and for a catalog row that is not a constant of the source, and shows that
  another rendering of a model’s schema changes neither the id nor its inputs.
- **Computed from the source, with one pinned line:** The tables and every version are
  read from the running code, so a working tree with an edited schema or a raised
  version gets its own store with no step for its author to forget.
  The shape of the models is the exception.
  Reading it at run time would make the id depend on how Pydantic presents a model, and
  would import every payload module in `metab doctor` and `metab cache`, which is the
  cost measured above.
  So `PROVIDER_SHAPES` is a literal, and `tests/test_github_provider_shapes.py` fails,
  with the line to paste, when it is not the digest of the models as they are.
  A working tree with an edited model and the old line shares a store with the unedited
  build until its author runs that test.
- **A changed model is a changed id:** The shapes test reads each kept model’s fields,
  types, constraints, defaults, strictness, and validators by name, from the model
  itself and not from a schema rendered for it, and refuses by name anything it does not
  know how to read. A model’s digest holds the digests of the models it holds, so a
  change anywhere moves the one pinned line.
  The digest is of structure: a renamed or moved model, a docstring, and the order of
  fields move nothing.
  `tests/golden/github-provider-shapes.txt` shows the same shapes by name, so a review
  reads what changed. Two branches that change a model differently get two ids, where two
  branches that each raised one version number would share a store.
- **Every model is accounted for:** The shapes test lists each model of the plugin as
  kept, with where it is kept, or as not kept, with why, and fails for a model in
  neither list and for an entry that names no model.
- **No new import:** Every process that spells a provider path already loads
  `pull_catalog.py`: the server and `metab api` for their routes, and `metab doctor` and
  `metab cache` through `_check_pull_catalog` in `cache/compatibility.py`.
  `pull_catalog.py` imports the modules that define the first three payload constants.
  The other three are defined in modules that import the catalog, so they moved to
  `provider_format.py`, which imports nothing from the plugin at module level.
- **Declared versions cannot be left out:** A gate fails when a version constant of the
  plugin, or a model’s own version field, is not an input, and names it.
  The one exemption is the manifest bank’s record, which is kept beside a repository
  store and not in the provider store.
  It is a second net under the shapes digest, and the one that covers a record a module
  builds by hand around a model.
- **The protocol number moves with the rules:** A change to the birth, lease, or
  collection rules bumps `PROVIDER_STORE_PROTOCOL` in the same commit, so builds that
  coordinate differently never share a store.
- **A collision is not yet refused:** The directory’s name holds a fixed-length prefix
  of the fingerprint. [Phase 3](#phase-3-format-lease) records the whole fingerprint in
  the store, and a store whose record disagrees with the running build then reads
  `unknown_cache`.

What the shapes digest does not see is stated with it: a validator’s body, which is
named but not read, and a record that a module assembles outside any model.
The first is covered by review of the named validator, the second by its declared
version.

Core reaches the id through one function, `provider_store_format()` in
`cache/providers.py`, which imports the plugin lazily, as the other provider questions
there do.

### Invariants

Invariants 1 to 7, 10, and 11 hold at this commit.
Invariants 8 and 9 are those of the lease and of collection, which are not built.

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
   A carried catalog is brought to exactly that schema before it is published, and is
   refused when it cannot be.
5. **No replacement of a well-formed database:** A build replaces its own catalog only
   when SQLite cannot read it as a database.
   [Phase 3](#phase-3-format-lease) bounds how often, at `MAX_DAMAGE_REPLACEMENTS`
   between explicit resets.
6. **Born once:** A store with a catalog, or with the record of a Reset in its
   `format.json`, is born.
   A store is carried into only at birth.
   Reset leaves a store born and empty, so a reset store fills from GitHub, and a list
   fetched before the latest Reset of any store in the source is carried into none.
7. **Another version’s store is only read:** By a carry, and by a read that answers from
   that store where it stands.
   Its catalog file, write-ahead log, journal, and blobs are byte-identical afterward,
   no entry of its directory is created or removed, no permission there is changed, and
   no lock is taken there, unless another process did so.
   SQLite makes three exceptions, in files that hold no saved data: it may move a reader
   mark in a `-shm` index that a live process already has open, it can leave an empty
   `-wal` and a `-shm` beside a catalog whose owner closed at that moment
   ([The Race with a Closing Owner](#the-race-with-a-closing-owner)), and run as root it
   sets the owner of each `-wal` and `-shm` it opens, which moves their status times.
8. **Lease before access:** A process holds the shared lease of a format before it opens
   or creates anything in a store of that format: its own from its first provider access
   until it releases the cache-use lease, a carried store’s for the length of the copy.
9. **Collection needs proof:** A store is removed automatically only by a process
   holding its format’s lease exclusively, past the retention age, and never from a
   `GET`. The legacy store, a format with no lease file, and the collector’s own format
   are never collected automatically.
10. **Other versions’ data is not an error:** No surface reports a legacy store or a
    sibling store as a problem.
11. **A check writes nothing:** `metab doctor` and the cache commands look at every
    source in the cache, so they read each store as it stands and let none be born.

### Why a Rebuild War Cannot Happen

A rebuild war needs two builds that each destroy, at one path, what the other wrote.

- **Different format ids:** The builds never write the same path (invariant 2), and
  neither deletes the other’s store while its owner runs (invariant 9).
- **The same format id:** The builds agree on the DDL and on the shape of every model
  the store keeps, so a database either publishes is well formed for the other.
  Neither replaces a well-formed database (invariant 5).
- **A disagreement the id cannot see**, such as two SQLite libraries that judge one file
  differently. [Phase 3](#phase-3-format-lease) keeps a damage count in a record that a
  replacement does not touch, so the number of automatic replacements of one store is
  bounded by a constant until someone resets it, after which the store fails closed with
  `unknown_cache`. Until then this case rests on the two libraries agreeing.

A time window or an in-memory counter would not give this: short CLI processes reset an
in-memory counter, and a slow war is still a war.

Rows and blobs have a weaker guarantee.
A payload a build cannot parse is a miss, and the build overwrites it.
Two builds with one id and a difference in a payload model could therefore refetch each
other’s payloads while both show them.
That costs requests, bounded by each process’s rate governor, and never a notice or a
catalog. The shapes digest removes it for committed builds, because a changed model is a
changed id (T1). What is left is a working tree whose author edited a model and has not
yet run the shapes test, and a difference the digest does not read, which
[The Format ID](#the-format-id) names.

### Birth and Carry

A store that has never held anything is **born** from the best store beside it.
`ensure_born` in `builtin_plugins/github/provider_seed.py` decides whether and from
which, and `pull_catalog.py` supplies what a catalog is: which candidate this build can
use (`_look_at_candidate`), how a whole copy of one is made (`_stage_candidate`), and
how the copy is brought to this build’s schema (`_prepare_candidate`).

**Born** is a catalog in the store, or the record of a Reset in its `format.json`.

**Where it runs:**

- **The first read:** Every read of this build’s catalog passes `_read` in
  `pull_catalog.py`. One that finds no catalog lets the store be born and reads again,
  so the first read of any page carries the rows, with or without a network.
  A read with nothing to carry creates nothing.
- **Before any write:** Every write passes `_initialize_path`, which lets the store be
  born before it creates anything (`_bear`), so no write begins an empty store beside a
  catalog it could have carried, and a write that cannot carry creates nothing.
- **Before a refresh asks GitHub:** `refresh_pull_list` takes that step first
  (`bear_store`), so a refresh whose store cannot be born asks for no page of the list,
  which it could not keep.
- **Never on the event loop:** A read on a thread whose event loop is running answers
  from the store as it stands, and a later read off the loop carries.
  A write there that would create the store beside a candidate is refused
  (`BirthOnEventLoopError`). Route handlers read and write through worker threads.
- **Never from a check of the cache:** `metab doctor` and the cache commands ask what
  each source’s catalog refuses (`catalog_refusal` with `carry` false).
  A store this build has not opened refuses nothing and stays unborn.

**The steps:**

1. If the store has a catalog, there is nothing to do.
   If it has the record of a Reset, it is born and empty.
2. List the candidates: the legacy catalog, and the catalogs of the other formats’
   stores in the source.
   Every store’s name is read, and of the other formats’ stores the `SEED_STORES_MAX`
   written most recently are candidates (`candidates`), so the bound on what is opened
   never leaves out the store written last, nor the record of a Reset.
3. Check this build’s side.
   A write creates the store’s directory and requires that it can be written; a read
   asks whether it could be, and creates nothing.
   A store that cannot be written is not carried into, and no candidate is looked at for
   it ([When the Store Cannot Be Born](#when-the-store-cannot-be-born)).
4. Look at each candidate where it stands, as this build reads its own catalog: the
   file’s header refuses a newer version before anything is opened, and `_state` admits
   only a schema this build has or upgrades, with a checkpoint it reads.
   Passed over are a candidate this build cannot use, one larger than
   `SEED_CATALOG_MAX_BYTES` with its write-ahead log, and one whose list was fetched no
   later than the latest Reset any store of the source records (`cleared_at`). A
   candidate that no connection can read where it stands is read from its copy in step
   8: one whose log holds frames with no live owner, which is how a stopped server
   leaves every store it wrote, and one whose writer died inside a transaction and left
   a rollback journal.
5. Rank the rest: a catalog with a list before one with none, then the list fetched most
   recently, then the legacy store, then the catalog file written last.
   Two stores with one fetch time are a store and a copy of it.
6. With nothing to carry, stop.
   Nothing has been written.
7. Create the store’s directory, which a write did in step 3, and take its maintenance
   lock. If a catalog or a Reset record appeared meanwhile, stop.
8. Copy the best candidate into an owner-only file beside the catalog’s path
   (`LocalSqlitePool.copy_database`). A candidate that reads where it stands is copied
   page by page with SQLite’s backup, inside one read of it and after that read admits
   it. One that does not is copied as its files, the catalog and then its log or journal,
   up to the same bound, and the copy counts only if both files were the same after it
   as before; SQLite then recovers the log, or rolls the journal back, in the copy.
   Candidates of that kind are copied to be ranked, the most recently written first,
   until the best so far was fetched after every one left was last written: a list is no
   older than the catalog that holds it.
9. On a connection of its own to the copy, in one transaction: admit it, run this
   build’s `_upgrade`, require exactly this build’s schema, and validate every list row
   and status against this build’s models (`_prepare_carried`).
10. Bring the payloads (`_carry_payloads`), up to `SEED_BLOBS_MAX` of them and
    `SEED_BLOB_BYTES_MAX` together.
    Kinds of payload take turns, each giving the one it observed most recently
    (`_pointers_in_turn`), so what a repository has one of, such as its releases, is
    carried however many pull request payloads were observed after it.
    A payload larger than what is left of the byte bound is passed over, and smaller
    ones after it are still carried.
    Each file is copied into this build’s blob directory and verified against the digest
    its pointer names (`carry_blobs` in `cache/provider_blobs.py`), and every pointer
    whose payload did not arrive is deleted in the same transaction.
11. Commit, flush the file, rename it to the catalog’s path without replacing, and flush
    the directory (`LocalSqlitePool.initialize_from`).

Properties of this protocol:

- **Never back across a version:** `_upgrade` only moves forward, and admission refuses
  a newer `user_version`, checkpoint schema, or projection, so nothing is carried from a
  newer version number to an older one.
  Two formats that share every number, as two branches that each changed a model do,
  carry from each other when every row passes the carrying build’s models.
- **No other compatibility logic:** A candidate is admissible exactly when this build’s
  own admission, upgrade, and models accept it.
- **A candidate is only read:** It is read through the pool’s read connection, which
  validates a lock-free read against the file’s identity, size, and times before and
  after, so a copy that its owner wrote across is discarded and made again.
  No lock is taken in its directory and nothing there is opened for writing, which is
  why this needs no lease: a lease is what collection will need, to know that nobody is
  reading a store it removes.
  SQLite itself writes beside a candidate in three cases, and in none does it touch
  saved data. A read of a log that a live owner has open may move a reader mark in the
  `-shm` index. A read-only connection to a catalog in write-ahead-log mode creates an
  empty `-wal`, and unless it is told not to write the index a `-shm`, beside a catalog
  whose owner removed them at that moment
  ([The Race with a Closing Owner](#the-race-with-a-closing-owner)). And run as root,
  SQLite calls `fchown` on each `-wal` and `-shm` it opens, a connection that only reads
  among them, to give them the catalog’s owner: no byte changes, and their status times
  move. The tests that hold a store to an equal snapshot across such a read skip as root
  for that reason (`require_no_fchown_by_sqlite` in `tests/provider_store_support.py`).
- **One thread at a time reads a candidate:** Closing any descriptor of a file drops
  every POSIX lock the process holds on it, SQLite’s read lock among them, and each cold
  look at a database opens and closes its files.
  Two threads at one candidate could so let its owner checkpoint under a copy being
  made, and that copy would be kept.
  The pool gives every database its process has not written one reader at a time within
  the process, a candidate among them (`_Turn` in `cache/local_sqlite.py`, which records
  the measurements).
- **A judgment passes a candidate over; a moment does not:** A candidate is refused only
  for what it is: newer, not a database, damaged, too large, not this build’s shape, or
  cleared. A refused candidate is remembered for the process by its files’ identity,
  size, and time, and is looked at again when they change.
  A failure that says nothing about what the candidate holds leaves the store unborn
  ([When the Store Cannot Be Born](#when-the-store-cannot-be-born)). The store is
  created empty only by a Reset or when no candidate can be carried.
- **Concurrent first opens carry once:** The copy is made under the store’s maintenance
  lock and renamed without replacing.
  A second process waits its turn, `SEED_READ_WAIT_S` for a read, and finds the catalog.
  Builds of two formats each carry into their own store from the same source, which
  neither changes.
- **What a crash leaves:** Before the rename the store has no catalog and is unborn: the
  next call removes the abandoned copy and carries again.
  Payloads already copied are found under their names and verified again.
  After the rename the catalog is whole.
  Reset writes its record before it removes anything, under the same lock, so a crash in
  the middle of a Reset leaves a born store.
- **Carried data keeps its age:** The checkpoint comes with the catalog, so a carried
  list shows when the earlier version fetched it, reads `stale` when that was long ago,
  and is refreshed from where the earlier version left it, as any stale list is.
  Refresh stamps come too, so a rate limit the earlier version met still holds.
- **Bounded, and measured:** The bounds are the constants named above, in
  `provider_seed.py`, with the measurements that set them beside each.
  `devtools/bench_provider_seed.py` makes the measurements again, beside a store its
  owner closed, one its owner has open, and one left with its log.

### When the Store Cannot Be Born

A carry needs a store this process can write, room for the copy, the store’s lock, and a
candidate that can be read.
While one of them is missing the store stays unborn.
A version before provider stores read its one catalog in place through all of these, so
each is handled to leave a reader with no less of the list than that version showed:

- **This build’s side is checked first:** A write creates the store’s directory and
  requires that it can be written before any candidate is looked at; a read asks whether
  it could be, and creates nothing (`_could_be_written`). A cache that cannot be
  written, and a directory above the stores that is not private, are this build’s
  condition, and are never held against a candidate.
- **A failure belongs to the side that was being read or written:** One met while only
  the candidate was being read is `CandidateBusyError`. One of writing the copy is this
  build’s own, since `LocalSqlitePool.copy_database` says which side failed: no room on
  the disk is `CarryDeferredError`, and a wait for the store’s lock that runs out is
  `DirLockTimeoutError`. A wait for another thread of this process to be done with the
  candidate that runs out is `CarryWaitsError`, which `CandidateBusyError` is a kind of:
  both end with nobody doing anything, and a write waits for that thread as long as for
  the store’s lock.
- **The wait for a candidate is bounded:** An owner that gets on with its write changes
  its files. A candidate that cannot be read on `SEED_ATTEMPTS` tries in a row, and is
  the same files each time, has no owner or one that is stalled: a server frozen inside
  a transaction was given up on so in review, and from outside the two look the same.
  Neither is waited for longer, so the candidate is refused as it stands, with one
  warning, and the next best is carried or the store begins empty.
  It is looked at again only if its files change while the store is still unborn.
  A write makes those tries in its one call.
  A read makes one, and reads leave the store alone for `SEED_RETRY_AFTER_S` between
  them. Without the bound such a candidate kept every write out of this build’s store
  until a Reset. A failure of this build’s side is never counted, so a full disk or a
  cache that cannot be written never gets a good candidate refused.
- **A read answers from the earlier store where it stands:** `stand_in` in
  `provider_seed.py` names the best candidate that can be read now, by the ranking of a
  carry, and `_read` answers from its catalog, through the pool as for any catalog.
  A store left with its log, which is how a stopped server leaves every store it wrote,
  is read in place too: SQLite, told not to write the log’s index, reads the log through
  an index it builds in its own memory (`in_place` of
  `LocalSqlitePool.read_connection`). So the read writes nothing, copies nothing, and
  needs no room, on a full disk as in a cache that cannot be written.
  The one call that is not a read is SQLite’s own `fchown` of the log and its index when
  the process is root ([Birth and Carry](#birth-and-carry)). It admits what a read of
  this build’s own catalog admits, which is narrower than what a carry upgrades, and it
  reads no payload: a page that needs one reads as not cached.
  Nothing is written and nothing is settled, so the store is still unborn and is carried
  into when it can be.
  A candidate this build would not carry does not stand in, and neither does any once
  the store is born, which a Reset makes it.
  No write lands in the earlier store, and a write planned from what it showed cannot
  land in a store born from another catalog, because a list commit compares the epoch
  and revision it read (`_commit`).
- **A refresh stops before it asks GitHub for the list:** `bear_store` raises what the
  first write would have, so the refresh ends `cache_unwritable` with the reason and
  asks for no page of the list.
  The scan of statuses that a refresh starts is not stopped with it, a known limit that
  [What an Upgrade Still Loses](#what-an-upgrade-still-loses) describes.
- **A question about this build’s own catalog reads no other:** `catalog_refusal` and
  `upgrade_catalog` ask about the catalog a write would touch.

### The Race with a Closing Owner

A read-only connection to a database in write-ahead-log mode opens the log and its
`-shm` index, and SQLite creates either beside a database that lacks it.
The pool opens such a connection in two cases, each after it saw both files: when a live
owner holds the log, and, for a read that answers from a store left with its log, with
SQLite told not to write the index.
An owner that closes cleanly between that look and the open removes both files.
SQLite then leaves a new, empty `-wal` in that version’s directory, and in the first
case a new `-shm` beside it.
Neither holds saved data, the next process to open the catalog takes them over, and the
catalog and the blobs are unchanged.

Once the read has begun there is no such moment.
It holds the lock a checkpoint needs, so an owner that arrives, writes, checkpoints, or
closes moves no page of the catalog and removes no file until the read ends
(`tests/test_local_sqlite_wal.py`).

The race is narrow, and a version before provider stores has it too, in its own
directory. Here it remains where a store is read in place: the carry’s look and its copy
of pages, for a store its owner has open, and a read that answers from the store where
it stands, for one its owner has open or left with its log.
The `provider_seed.py` module records what SQLite was seen to create.

### What an Upgrade Still Loses

An upgrade to a build with a new format id keeps what the catalog holds and, of each
kind of payload, those observed most recently.
These are the cases where someone is worse off than with one shared catalog:

- **Payloads past the bounds:** The catalog’s own rows hold the list, each pull
  request’s status, the refresh records, and the repository’s metadata, contributors,
  and activity, and all of them are carried.
  The rest are payloads: a pull request’s record, changed files, timeline, core, and
  checks, and a repository’s labels, stacks, full list of releases, and long release
  notes. `SEED_BLOBS_MAX` payloads are carried, the kinds taking turns, so a store with
  fewer than that loses nothing, and a larger one keeps what the repository has one of
  and, of each pull request kind, the some hundreds observed last.
  A pull request page whose payloads fall past that, or past `SEED_BLOB_BYTES_MAX`, is
  fetched again when it is next opened, and is not shown offline until then.
  So is a payload whose file is missing, damaged, or not private in the earlier store.
- **Payloads while the store cannot be born:** In a cache directory this process cannot
  write, on a disk with no room for the copy, and while another process holds the
  store’s lock, the list an earlier version saved is shown from where that version keeps
  it, and a refresh ends `cache_unwritable`, as it did in that version.
  The pages that read a payload, a pull request’s record and changed files among them,
  read as not cached until the store is born, where that version showed them from its
  own directory. A read falls back to another version’s catalog and never to its blob
  directory ([When the Store Cannot Be Born](#when-the-store-cannot-be-born)). A refresh
  of such a page asks GitHub for the pull request, as it did in that version, and can
  keep none of the answer, so the page goes on reading as not cached where that version
  went on showing what it had saved.
  This is a known limit, accepted in review: the list is what a reader of a cache that
  cannot be written keeps, and the pages come back when the store is born.
- **A catalog that is not carried:** One larger than `SEED_CATALOG_MAX_BYTES` with its
  log, and one holding a row or status that this build’s models refuse.
  The list is fetched from GitHub, as for a repository first visited, and neither stands
  in for a store that cannot be born.
- **A store that reads only from a copy, while this build’s cannot be born:** Two states
  of an earlier store cannot be read where it stands.
  One is a log with no index file beside it: SQLite opens a log only where an index file
  stands beside it, and this build creates none beside another version’s catalog.
  The pool copies such a store for one request, up to `COPY_MAX_BYTES` in
  `sqlite_access.py` and where the temporary folder has room, and otherwise the
  repository reads as one first visited.
  The other is a journal left by a writer that died inside a transaction, which no read
  rolls back, so its list is not shown.
  The version that owns the store recovers either at its next write, where its cache can
  be written, and shows its list from then on.
  This build shows it once its own store can be born, since both are carried.
- **A candidate that cannot be read at all:** A lasting error on its files that is
  neither damage nor a moment’s, such as an I/O error, ends with the candidate passed
  over after the bounded wait and the list fetched from GitHub.
  The version that owns the store meets the same error where it stands.
  A candidate whose owner stays stalled inside a write for longer than that wait is
  passed over the same way.
  A catalog whose writer died inside a transaction is not such a case.
  The releases before `v0.18.0` kept the catalog with a rollback journal, and the copy
  rolls the journal back as that version’s next start would (`_copy_with_journal` in
  `cache/local_sqlite.py`). A journal that names a super-journal is the exception, since
  its rollback reaches outside the copy; no version of the catalog writes one.
- **A first open that arrives at a bad moment:** While another process holds the store
  longer than `SEED_READ_WAIT_S`, while an earlier version is writing its catalog past
  SQLite’s busy timeout, or while the disk has no room for the copy, reads answer from
  the earlier store where it stands, and the carry is made once that has passed.
  The store shown meanwhile is the best that can be read at that moment, which is a
  lesser one while the best is being written.
  Where none can be read because the best is in use, by its owner writing it on every
  try or by another thread, the lists of pull requests and of issues say so and are read
  again, and do not answer as for a repository never fetched (`CatalogBusyError`). One
  its owner holds locked past the busy timeout may stay so for good, so it reads as
  nothing saved, and a refresh is due.
  A refresh in that time ends `cache_unwritable`. Where what it waited for ends by
  itself, the notice says to retry and names no command.
  Otherwise a reader who follows that notice’s advice and resets gets the list from
  GitHub instead.
- **A Reset in another version:** Reset clears the store of the version that runs it.
  One pressed in a released version, which keeps `pulls/`, does not reach a store this
  build has already carried into, and this build’s Reset leaves `pulls/` as it is, so
  each version goes on showing what it saved.
  Only a store not yet born honors a Reset made elsewhere: it carries nothing fetched
  before the latest one a provider store records, and finds `pulls/` empty after a Reset
  there.
- **Time and disk:** The first read after an upgrade takes the measured carry once for
  each repository. The copy stands beside the store it came from until
  [Phase 5](#phase-5-automatic-collection) collects idle stores or the source is
  removed, and a Reset frees only the running build’s store.
- **A downgrade:** A build with an older catalog version does not carry from a newer
  one’s store. It finds its own store as it left it, without what the newer version
  fetched since, which is no worse than the `newer_cache` it met before this plan.
- **A change to how the shapes are read:** A change to the reading in
  `tests/test_github_provider_shapes.py` that moves the digest moves every build’s store
  once, at the cost of one carry for each repository.

**A known limit that loses nothing:** While the store cannot be born, a refresh asks for
no page of the list, but the scan of statuses it starts still asks GitHub for its first
page and can keep none of it.
A version before provider stores asked for that page, and for a page of the list as
well, in a cache that refused writes (`tests/golden/cli-github-pulls-failures.txt`), so
a refresh here asks for less than it did and for one request more than it can use.
The process remembers how the scan ended, which spaces the next one, and
`tests/golden/cli-github-pulls-read-where-kept.txt` shows the request.
Stopping the scan where the list is stopped was accepted in review as not part of this
phase.

**Why the rest of the payloads is not carried here:** A payload costs its file, not its
size, and a store keeps a handful for every pull request a reader opened, so carrying
them all has no bound a first read could keep.
[Phase 6](#phase-6-the-rest-of-the-payloads) carries them afterwards.
It needs what this phase does not have: a record of the pointers left behind, a worker
on the write path that resumes across runs, the lease that keeps the earlier store from
being collected under it, and a disk budget, since it doubles the payload bytes of every
repository. The alternative, a read that falls back to another format’s blob directory,
was rejected under [Options Considered](#options-considered).

### Format Leases and Garbage Collection

This section is the plan of [Phase 3](#phase-3-format-lease) and
[Phase 5](#phase-5-automatic-collection), and none of it is built.
Until it is, every format that ever opened a source keeps its store there, and nothing
removes one but the removal of the whole source.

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
  interval. This touch is the one write a read can cause outside a carry.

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

The exclusive lock excludes every process of that format, every carry reading it, and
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
  `clear_pulls` leaves the store born and empty: under the store’s maintenance lock it
  writes `format.json` with the time of the Reset before it removes anything, and
  removes everything else.
  It writes the record for a store this build never opened too, when another version
  keeps a catalog beside it, so nothing is carried afterward.
  The response keeps its shape, and the record is not counted in `cleared`.
- **What a reader cleared stays cleared in every version:** A list fetched no later than
  the latest Reset any store of the source records is carried into no store, so a
  version installed after a Reset does not bring the cleared rows back from the legacy
  store. The legacy store records no Reset, since a Reset there removed what it held.
- **A Reset does not cross to a store that is already born:** One pressed in a released
  version empties `pulls/` and leaves a store this build has carried into as it is, and
  one pressed in this build leaves `pulls/` as it is.
  Each version shows what it saved until its own Reset.
- In the browser the reset is one control for the page: `createSavedDataReset` in
  `static/plugin-sdk-views.js`, which a surface reaches as
  `window.metabrowser.savedGitHubData`. Every surface that offers Reset presses it,
  presses made together send one `POST`, and every surface that shows saved GitHub data
  reads again when the clear answers.
  One press therefore clears this build’s store for all of them, and no phase gives a
  view a reset of its own.
- The page stops waiting for a clear at `SAVED_DATA_CLEAR_TIMEOUT_MS` in that file,
  which is set past the wait `clear_pulls` can spend on the maintenance `DirLock`
  (`DIR_LOCK_TIMEOUT_S` in `cache/local_sqlite.py`).
  `tests/test_github_saved_data_deadline.py` holds the two together: it watches the lock
  a clear takes and fails when the page’s deadline is not past its wait.
  The lease that [Phase 3](#phase-3-format-lease) takes first in `clear_pulls` adds a
  wait in front of that one, and the same test has to cover both, or the page says a
  reset failed that the server then performs.
- **`metab cache clean --source <slug> --apply`** still removes the whole source: every
  provider store, the legacy store, and the records.
  It runs under the exclusive cache-use lease, as today, so nothing is running.
- **`metab cache list`** is to show each source’s provider formats (Phase 4): the id,
  whether it is this build’s, its size, when its format was last used, whether a process
  holds its lease, and how it was born.
  The legacy store is one of the rows.
- **`metab cache clean --provider-formats <which>`** is new, and Phase 4. It selects
  provider stores without their source: `other` for every keyed store except this
  build’s, `legacy` for `pulls/`, or `all` for both.
  It previews by default and applies under the exclusive cache-use lease.
  This build’s own store is cleared by Reset, not here.
- **`metab doctor`** checks this build’s store only, as it stands, and lets none be
  born. Another format’s store is not a finding.
  When the legacy store has been idle past the retention age it adds a note with the
  cleanup command (Phase 4).
- The remedy the compatibility registry prints for the catalog stops recommending
  `metab cache clean --source`, which would now destroy other versions’ data.
  It names Reset and the `cache-clear` command instead.

### Unknown and Corrupt Files

- **This build’s catalog is damaged** where SQLite reports it after the versions were
  read, or is empty or not a database: it is replaced, logged, and refetched.
  [Phase 3](#phase-3-format-lease) counts the replacements.
- **This build’s store cannot be verified**: the versions cannot be read, or the shape
  or the checkpoint disagrees with the id.
  The store is kept and reads `unknown_cache` with Reset, which now costs only this
  build’s data. Phase 3 adds two causes: a record of the store that names another
  fingerprint, and a damage count that is spent.
- **A Reset record that cannot be read** still says the store was reset, to this build
  and to every other: it counts from the time its file was written.
- **A version number in this build’s store other than its own** can only be damage or
  tampering. Until Phase 7 removes them, today’s paths still answer it: an older catalog
  is upgraded in place and a newer one reads `newer_cache`, where Reset now clears only
  this build’s store.
- **Another format’s store, whatever it holds**, is not opened except to carry from it,
  where a failed validation only passes it over.
- **A lease file that is not a private regular file** is refused like a damaged
  `use.lock`; the provider store is unavailable until it is repaired.

In a store only one format writes, damage where the versions are kept can no longer hide
a newer version, so Phase 7 moves it into the first group.

### Network Cost, Rate Limits, and Offline Behavior

- **First open after an upgrade, with an admissible older catalog:** no request for the
  list, statuses, repository metadata, contributors, or operational rows, nor for the
  payloads carried with them.
  The first refresh asks GitHub only for what changed since the earlier version’s fetch.
  A payload that was not carried is fetched when a page asks for it.
- **First open with no admissible catalog** (a downgrade, or a format from another line
  of development): one full list fetch, at one GraphQL point for each page of
  `PAGE_SIZE` rows, under the same speculative budget as any first visit.
- **Steady state:** The budget in `gh_budget.py` is per process and read from GitHub’s
  headers, so isolation changes nothing for one process.
  Builds of different formats no longer share fetched rows, so the account’s traffic
  grows with the number of formats in use at once, not with the number of processes.
  Builds of one format still share one store.
- **Rate-limit holds** are kept by the process that was refused and in the refresh stamp
  its catalog stores. The stamp is carried with the catalog, so a limit the earlier
  version met holds a new store from its first read.
  After birth neither crosses formats, so each format learns of a later hold with one
  refused request of its own.
- **Offline:** A born store reads as today.
  An unborn store with an admissible older catalog is carried on the first read and
  shows what that catalog held, at the age it was fetched.
  One that cannot be born now shows that catalog’s list from where it stands.
  An unborn store with nothing to carry shows an absent list and the refresh’s own
  failure, with Retry.
  Nothing is deleted in any of these.

### What Readers of the CLI and API See

- No envelope changes shape.
  A store another version wrote that this build cannot use is indistinguishable, to a
  reader of `metab api`, from a repository first visited; one it can use reads as this
  build’s own data, fetched when the earlier version fetched it.
- No provider data another version wrote produces `newer_cache`. The outcome stays in
  the closed vocabulary because the layout-level refusal in `github/checkout.py` and
  `checkout_store.py` still produces it.
- `unknown_cache` and `cache_unwritable` keep their meaning and their notices.
- While a store cannot be born, the list route answers the earlier version’s rows, at
  the age they were fetched, and a route that reads a payload answers `not_cached`
  (`cli-github-pulls-read-where-kept.txt`).
- `GET /api/cache/source/{slug}` and `metab cache list --json` gain the list of provider
  formats in Phase 4. The paged `/api/cache/sources` route is unchanged, because its
  cost is measured beside it in `cache/projection.py`.
- A carry is logged by the server.
  Phase 4 writes births, carries, damage replacements, and collections to the event log,
  so `Details` can show them.

### Released Versions

The GitHub provider’s SQLite schema and the cache directory layout have independent
versions. Released catalogs keep their schema numbers.

| CLI tags | `PRAGMA user_version` | Store |
| --- | --- | --- |
| `v0.12.0` and `v0.13.0` | 1 | Earlier layout |
| `v0.14.0` through `v0.17.0` | 3 | `pulls/` |
| `v0.18.0` | 5 | `pulls/` |
| [`v0.19.0`](https://github.com/jlevy/metabrowser/blob/v0.19.0/src/metabrowser/builtin_plugins/github/pull_catalog.py#L162) | 9 | `provider/<format-id>/` |

A migration from a released schema may use intermediate steps.
For example, the migration from 5 to 9 can build the indexes and tables introduced in 6
through 8 without supporting separate input catalogs from those development builds.
Combine or remove intermediate steps only when every supported released input still
reaches the same result.
Keep 9 as the released identity.
Phase 7 concerns unused paths, including the old in-place upgrade.
`tests/test_github_provider_seed.py` checks a populated 0.19.0 catalog offline,
including the earlier store’s contents after the upgrade.

- `v0.16.0` to `v0.18.0` use `sources/<slug>/pulls/` in an `f04` cache.
  A build with this plan never writes there, so no new build can strand a released one.
- Starting with `v0.19.0`, builds with the same format share a store.
  Even with schema 9, a change in a saved model such as an activity event can give the
  new build a different format ID.
- A compatible released catalog is carried into the new build’s store on first use.
  Upgrading costs no list refetch, and downgrading finds the released catalog exactly as
  the released version left it.
- Up through `v0.18.0` a reset empties `pulls/` only.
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
  Tests: a carry from this build’s schema, from schema 5, and from the first release’s,
  each compared with the same catalog upgraded in place
  (`tests/test_github_provider_seed.py`). Removal: when no supported release writes
  `pulls/`, delete the legacy candidate and the upgrade steps below the first keyed
  release’s schema.
- **File formats, keyed stores:** VERSION + FAIL FAST inside a store, by the format id.
  MIGRATE between stores at birth, for stores a released keyed version wrote.
  A carry between development builds follows from the same code and is not what
  justifies it.
- **File formats, `format.json` read by another version:** Every build reads the other
  stores’ records for the time of the latest Reset, and counts one it cannot read from
  the time its file was written.
  The consumer is the mixed-version cache this plan creates: a build that is already
  released reads the record a later one writes.
- **Persisted client state:** N/A.
- **Database schemas:** covered by the two file-format entries; within one store the
  schema is exact.

## State Table

The conditions are those of the provider store of the running build, for one source.

| Condition | Pages | `metab api` GET | Refresh | Reset and `cache-clear` | `metab cache list` and `metab doctor` |
| --- | --- | --- | --- | --- | --- |
| **C1** The store is born and valid | Draw from disk and refresh as today | `current` or `stale` | `succeeded`, or its own failure | Clears this store; the next fill comes from GitHub | The format is listed as this build’s; doctor is `ok` |
| **C2** Not born; an admissible older catalog exists | Every page draws what was carried, at the age it was fetched, then refreshes as C1. A page whose payload was not carried fetches it | The first read of any provider route carries once and answers `current` or `stale` for what the catalog holds | Carries before it asks GitHub, then publishes | Leaves the store born and empty: nothing is carried afterward, and the next fill comes from GitHub | Doctor is `ok`, and its check leaves the store unborn |
| **C3** Not born; only newer, unknown, or no other data | Loading while the first refresh runs, then data. No cache notice and no Reset button | `absent` with `not_cached` and no last refresh. Nothing is written; other stores are untouched | Fetches from GitHub, creates the store, publishes | Leaves the store born and empty | Other formats are listed with their sizes; doctor is `ok` |
| **C4** This store’s catalog is damaged | `absent`, then refreshed as C3; no notice | `absent` | Replaces the catalog, logs it, then fetches | Clears the store | Doctor is `ok`: nothing refuses a write, and the next write repairs the store |
| **C5** This store cannot be verified | The `unknown_cache` notice with **Reset saved data**; automatic refresh pauses, as today | The envelope carries `unknown_cache` in its last refresh | Refuses before asking GitHub; `unknown_cache` | Clears this store only and ends the condition | Doctor reports a problem and names Reset |
| **C6** The cache is not writable | This store’s data if it exists. Else the list an earlier version kept, read where it stands, with the `cache_unwritable` notice once a refresh has failed; the pages that need a payload are absent | Data. Else that list as `current` or `stale`, and `absent` with `not_cached` for a payload | `cache_unwritable`, as today, and nothing is carried. With no store of this build’s it ends so before any page of the list is asked for | `409` with `cache_unwritable`, as today | The list still reads; doctor reports that the directory is not writable |
| **C7** `layout.yml` names a newer layout | Unchanged: the whole cache is refused | Unchanged | Unchanged; `newer_cache` from the layout | Unchanged | Unchanged |
| **C8** Offline, or GitHub refuses | C1: data with the refresh’s own notice. C2: what was carried, with that notice. C3: absent with the failure’s notice and Retry | As the store’s condition | `network_error`, `rate_limited`, or the cause GitHub gave | As the store’s condition | Unchanged |

C4 has no bound and C5 has no fingerprint or damage count until
[Phase 3](#phase-3-format-lease), and the last column’s list of formats is
[Phase 4](#phase-4-inventory-and-explicit-cleanup).

Four rules read across the table, for the audit in `mb-bpx2`:

- A page shows loading only while a refresh it started, or one the envelope reports as
  `refreshing`, is in flight.
  When that refresh ends in failure, the page shows that failure’s notice.
- A cache notice appears only in C5, C6, and C7. No notice mentions another version’s
  data.
- A hold on automatic refreshes is said only where a page has nothing to show.
  A carried snapshot is something to show, so the first read in C2 under a hold draws it
  quietly: the envelope names the hold exactly as the earlier store’s did where it
  stood, and a page says a hold only for an envelope that is `absent`.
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
  follows catalog reads in the same process, and the lease test of Phase 3 holds it to
  that.
- **Hooks sit in untouched code:** Birth is called from `_initialize_path` and from
  `_read`, the two functions every use of the catalog passes, which the stack’s callers
  reach and the stack does not rename.
  The damage rule lives in `_replacing_damage`, which the three write paths share
  (`catalog_write_tx`, `publish_page`, and `write_pull_statuses`), in `catalog_refusal`,
  and in the two pool wrappers, with a new error subclass, and leaves `_state` alone.
- **The constants the stack changes stay where they are:** `CATALOG_SCHEMA`,
  `CATALOG_PROJECTION`, and `PULL_RECORD_PROJECTION` are read from the modules that
  define them, so the stack’s new values need no edit here.
  The three constants this plan moves sit in lines the stack does not change.

**If this plan merges first:** The stack rebases onto it.
Schema 9 gets its own store, carried from schema 8 through the stack’s own
`_UPGRADES[8]`. What breaks does so loudly and is fixed mechanically:

- the gate names the version constants the stack adds in its three new modules, which
  move into `provider_format.py`;
- the shapes test names each model the stack adds, to be listed as kept or not, and
  gives the one line of `PROVIDER_SHAPES` to paste for the models it changes;
  `tests/golden/github-provider-shapes.txt` is regenerated;
- the transcripts both changes regenerate, `cli-doctor` and `cli-github-pulls-failures`
  among them, are regenerated and not merged by hand;
- any test in the stack that spells `pulls/catalog.sqlite3` fails the path-spelling
  check.

**If the stack merges first:** This plan lands at schema 9. A legacy catalog already at
9 with the exact schema is carried as a catalog of the same version.
The plan’s commit moves the stack’s constants with the other three, lists the stack’s
models in the shapes test, pins the digest again, and updates the tests the stack added.

**In both orders**, builds without this plan keep contesting `pulls/`, and a build with
it is no longer affected by them.
Removing the dead in-place upgrade paths waits until the stack has merged, because the
stack edits `_state`, `_UPGRADES`, and `_EXPECTED_SCHEMAS`. The architecture documents
and the index of plans, which the stack also edits, are updated in the phase that
changes the behavior they describe.

## Implementation Plan

Phases 1 and 2 are implemented and land as one change.
Phase 1 alone removes the dead end, but leaves an upgraded build with nothing saved
until GitHub answers, so it does not land without Phase 2. Phases 3 to 5 bound disk use,
and Phase 6 carries the payloads Phase 2 leaves.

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
- [x] Make the id of inputs this repository spells: drop the models’ JSON Schemas from
  `format_inputs()`, add `PROVIDER_SHAPES`, and add
  `tests/test_github_provider_shapes.py` with its golden,
  `tests/golden/github-provider-shapes.txt`.
- [x] Update the transcripts that pin a newer legacy catalog as `newer_cache`
  (`tests/golden/cli-doctor.tryscript.md`, `tests/golden/cli-github-pulls-failures.txt`,
  and the tests beside them) to pin an untouched legacy file and a refetch.
  The refetch beside another version’s store is pinned in a transcript of its own,
  `tests/golden/cli-github-pulls-other-stores.txt`, because the failures transcript is
  near the line budget of `devtools/check_goldens.py`.
- [x] Write the changelog fragment, and update the layout tree and the catalog admission
  text in the storage, GitHub plugin, and repository cache documents under References.

### Phase 2: Birth and Carry

- [x] Add `builtin_plugins/github/provider_seed.py` with the Reset record
  (`StoreBirth`), `ensure_born`, the candidates and their ranking, `cleared_at`, and the
  bounds with their measurements.
- [x] Add `LocalSqlitePool.initialize_from` to `cache/local_sqlite.py`, which stages a
  database beside its path and renames it without replacing under the maintenance lock,
  and `ReadRaceError`, which says a lock-free read was written across.
- [x] In `pull_catalog.py`, let the store be born from `_read` and from
  `_initialize_path`, and add `_look_at_candidate`, `_stage_candidate`,
  `_prepare_candidate`, `_prepare_carried`, `_carry_payloads`, and `_pointers_in_turn`.
- [x] Add `LocalSqlitePool.copy_database`, which copies a database another owner keeps
  to where the copy stays: its pages inside one read, or its files with the log or the
  journal that no connection reads in place, saying which side a failure belongs to.
- [x] Check this build’s side before any candidate, bound the wait for a candidate whose
  files never change, and answer reads from the earlier store where it stands while the
  store cannot be born (`stand_in`).
- [x] Settle the birth before a refresh asks GitHub (`bear_store`).
- [x] Read a store left with its log where it stands for such a read, with no copy and
  no write (`in_place` of `LocalSqlitePool.read_connection`).
- [x] Add `carry_blobs` to `cache/provider_blobs.py`, which copies and verifies payloads
  from another blob directory that it only reads.
- [x] Make `clear_pulls` record the Reset before it removes anything, and keep the
  record.
- [x] Read the store as it stands in `cache/compatibility.py`, so `metab doctor` and the
  cache commands carry nothing.
- [x] Measure the carry against catalog size and payload count with
  `devtools/bench_provider_seed.py`, and record the results beside the bounds.
- [x] Tie the page’s deadline for a clear to the lock’s wait
  (`tests/test_github_saved_data_deadline.py`).
- [x] Pin the first read after an upgrade through the real route, offline, in
  `tests/golden/cli-github-pulls-carried.txt`, with its parity row.
- [x] Pin the reads and the refresh of a cache that refuses writes, through the real
  routes, in `tests/golden/cli-github-pulls-read-where-kept.txt`, with its parity row.
- [x] Rewrite the schema-bump policy in
  [Storage, Caching, Schemas, and Data Flow](../../architecture/arch-storage-and-data-flow.md):
  a bump needs an `_UPGRADES` step so a carry can bring rows forward, and costs a copy
  for each source rather than a risk to other builds.
- [x] Update the changelog fragment, the storage, GitHub plugin, and repository cache
  documents, and the GitHub reference guide.

### Phase 3: Format Lease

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
- [ ] Hold a carried store’s lease for the length of the copy.
- [ ] Bound the lease wait in `clear_pulls` so that it and the maintenance lock’s wait
  end before the page’s deadline for a clear, and extend
  `tests/test_github_saved_data_deadline.py` to both waits.
- [ ] Record the whole fingerprint and a damage count in a file of the store’s own,
  beside `format.json`, with `MAX_DAMAGE_REPLACEMENTS`; a store whose record names
  another fingerprint, or whose count is spent, reads `unknown_cache`.
- [ ] Add the lease-before-access audit hook to the GitHub test modules.
- [ ] Bump `PROVIDER_STORE_PROTOCOL`.

### Phase 4: Inventory and Explicit Cleanup

- [ ] Add the provider formats to `GET /api/cache/source/{slug}` (`cache/wire.py`,
  `cache/projection.py`) and to `cli/cache_maintenance.py::_source`.
- [ ] Add `--provider-formats` to `metab cache clean` (`cli/commands/cache_cmd.py`,
  `cli/cache_cli.py`).
- [ ] Add the idle legacy note to `metab doctor`.
- [ ] Write births, carries, and damage replacements to the event log.
- [ ] Add the parity row and transcripts, with the format id unscrubbed in one of them.

### Phase 5: Automatic Collection

- [ ] Add `builtin_plugins/github/provider_collect.py` with `collect_idle_formats` and
  `PROVIDER_FORMAT_RETENTION_S`, called from the write path once per process and source,
  with the rename into `provider/.trash/` and the sweep of what is left there.

### Phase 6: The Rest of the Payloads

Phase 2 carries the payloads observed most recently and deletes the other pointers.
This phase brings the rest without a bound on their number.

- [ ] At birth, save the pointers that were not carried to a table or a sidecar of the
  store, with the store they came from, instead of deleting them.
- [ ] On the write path, in a worker bound to the cache-use scope, copy each remaining
  payload with `carry_blobs`, and insert its pointer only if none exists, so a payload
  fetched meanwhile wins.
  Bound each run by bytes and time, and resume across runs.
- [ ] Hold the source store’s lease for each run, and drop the saved pointers of a store
  that was collected or reset.
- [ ] Set a disk budget for carried payloads, measured on a real blob directory, since a
  full carry doubles the payload bytes of every repository until the earlier store is
  collected.

### Phase 7: Cleanup After the Stack Merges

- [ ] Delete what a store with one shape cannot reach: `allow_previous` on the live
  file, `_sweep_legacy_pulls_json`, the in-place branch of `upgrade_catalog`, and the
  newer-version refusal of the live file.
- [ ] Make damage where the versions are kept replaceable in this build’s store.

## Testing Strategy

Each test states an invariant, and none restates a path or a constant from the source.

- **Two processes of different schema versions share a directory:** Modeled on
  `test_multiprocess_wal_contention_has_zero_lock_errors`: one process runs the build as
  it is, the other raises `CATALOG_SCHEMA` before it first computes its id, and both
  write rows and blobs to one source at once.
  Neither sees an error, neither logs a replacement, each store holds exactly its
  writer’s rows, and a legacy catalog of a third version is byte-identical afterward.
  A variant gives both processes one schema number and different DDL.
- **The format id:** It changes when the DDL, any version constant, the shapes digest,
  or the protocol number changes; it is equal across processes and hash seeds; every
  input is text or a whole number this repository spells; and another rendering of a
  model’s JSON Schema changes nothing.
  The gate fails for a provider version constant that is not an input.
- **The shapes:** The pinned digest is the digest of the models as they are.
  A changed field, type, constraint, default, strictness, or validator reads
  differently, and one shape spelled another way reads the same.
  A change to a model changes every model that holds it.
  Anything the reading does not know is refused by name, and every model of the plugin
  is listed as kept or not.
  The reading was made under two Pydantic versions and two Python versions, with one
  result.
- **One spelling:** A scan of `src/` and `tests/` finds no provider path outside
  `cache/paths.py`.
- **Legacy is frozen:** After a list read, a refresh, a carry, and a reset, a legacy
  store of each kind (older, current, newer, unreadable) is byte-identical, and after a
  collection too once Phase 5 builds one.
- **Damage:** A truncated catalog is replaced, and a well-formed catalog of another
  shape is never replaced.
  With Phase 3 a replacement is counted; past the bound the store reads `unknown_cache`,
  and a reset restores it.
- **The carry** (`tests/test_github_provider_seed.py`): The first read shows what an
  earlier version kept, with no network, and the refresh that follows fails as any does
  offline and leaves the rows.
  A carried store answers as the store it came from did when upgraded in place, from
  this build’s schema, schema 5, and the first release’s. The list fetched last is the
  one carried; a newer, damaged, oversized, or differently shaped candidate is passed
  over and never touched.
  An earlier store is carried as its owner left it: closed, open in a live owner, left
  with its log by an owner that was killed, and left in the middle of a write, with the
  bound on one request’s private copy set below the catalog.
  Of more stores than are opened, the one written last is carried and a Reset in any is
  kept. First opens by several processes carry once, and by two builds each into their
  own store. A process killed at each step leaves no catalog or a whole one.
  A Reset before or after the birth is not undone, in this version or a later one.
  A carry that cannot be made now leaves the store unborn, asks GitHub nothing, and
  never gets a good candidate refused; a store that cannot be born shows the earlier
  version’s list where it stands and nothing of its payloads.
  One left with its log is read there with nothing written or copied, whatever its index
  file holds; a log with no index file, and a library older than the one measured, take
  the private copy; and an owner that arrives during such a read moves nothing under it.
  A store that can never be read is given up on after the bounded wait, by a write and
  by reads, and one that keeps changing is not.
  No thread looks at an earlier store while another reads it.
  Nothing is carried on the event loop or by a check of the cache.
  The payloads observed last are carried up to the bounds, no kind taking the place of
  another, each a private file of this build’s own, and the rest read as never fetched.
  Under each hold, each repository snapshot’s first read is the envelope the earlier
  store gave where it stood.
- **Reads write only at birth:** A read with nothing to carry leaves the source
  byte-identical. A read that carries changes only this build’s store.
- **Leases (Phases 3 and 5):** No provider file is opened without the format’s lease,
  across the GitHub test modules.
  A store whose format a subprocess holds is not collected; after the subprocess is
  killed and the retention age has passed, with the clock injected, it is.
  A collector stopped after the rename leaves nothing a build can open, and the next
  collection removes the rest.
  The legacy store, a format with no lease file, and the collector’s own format are
  never collected. No `GET` collects.
- **Surfaces:** Transcripts for the list route in C2 (`cli-github-pulls-carried.txt`),
  in C2 while the cache refuses writes (`cli-github-pulls-read-where-kept.txt`), and in
  C3 (`cli-github-pulls-other-stores.txt`), the refresh outcomes, `cache-clear` beside a
  sibling store, and `metab doctor` with another format present and with this store
  unverifiable. `metab cache list` with its formats is Phase 4. The browserless Pulls
  panel session shows no notice in C3.
- **Released versions:** Before each release that changes the format id, run the latest
  published `metab` against a cache the candidate wrote, and the reverse, as
  [Choosing a Version](../../../dev-publishing.md#choosing-a-version) already requires
  for the app.

## Rollout Plan

1. Phases 1 and 2 shipped in CLI 0.19.0. Each provider format has its own store, seeded
   on first use from compatible earlier data.
2. Land Phases 3 to 5 and confirm retention against the owner’s cache.
   Until then each format keeps its store.
3. Land Phase 6 if missing payloads warrant it.
   Phase 7 can now remove dead paths while preserving
   [released migrations](#released-versions).

## Tentative Decisions

Each states what the plan takes until it is reviewed, then the alternative.

- **T1, what the id covers (settled):** The id takes the catalog’s DDL and constants,
  every declared payload version, the protocol number, and a committed digest of the
  shape of every model the store keeps, checked by a test.
  The digest replaces the catalog models’ JSON Schemas, which Pydantic renders and an
  install does not pin, and closes the row-level churn described above for committed
  builds. It costs a recomputed line in every pull request that touches a kept model, and
  a conflict at each layer of a stack that does.
  What it gives up is said under [The Format ID](#the-format-id): a working tree with an
  edited model and the old line shares a store until its author runs the test.
- **T2, where the id is recorded:** The plan computes it at run time, from the source
  and the one committed line of T1, and Phase 4 is to show it unscrubbed in one
  transcript, so a change of format is visible in review and regenerated mechanically.
  Until then a change of shape is visible in `tests/golden/github-provider-shapes.txt`.
  The alternatives are a committed constant or no record.
- **T3, payloads at birth (settled for the bounded part):** Phase 2 carries, of each
  kind of payload, those observed most recently, within two measured bounds, so that
  upgrading from `v0.18.0` keeps the repository’s releases and the pull requests a
  reader last opened offline.
  The rest is Phase 6, and the choice left is whether to build it or to release without
  it and say so.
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
- **T7, the damage bound:** The plan ships it with Phase 3, cleared only by Reset; three
  replacements are proposed.
  Without it the same-format case rests on two SQLite libraries agreeing, which is
  likely but not a construction.
- **T8, read-only caches (settled in review):** While this build’s store cannot be born,
  a read answers from the catalog of the best earlier store, where it stands, and from
  none of its payloads.
  The plan first left such a cache showing nothing, taking a read of an older store in
  place for a tolerant reader with no known consumer.
  The consumer is the reader whose cache cannot be written or whose disk is full, who
  saw the list in the version before.
  The alternative that remains is to read the earlier store’s payloads in place too.
- **T9, carrying on reads (settled):** Any read of the catalog that finds none carries,
  so every page shows carried data at first open, offline included.
  The rows have to be there when a page first reads: a refresh that fails offline would
  never make the write that carried them.
  The cost is a write inside a read, bounded by `SEED_CATALOG_MAX_BYTES` and measured
  beside it, never on the event loop, and never from a check of the cache.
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
- [Repository Cache](../../architecture/arch-repository-stores.md): the layout, the
  locks, and the cache-use lease.
- [Parity Registry](../../architecture/arch-parity-registry.md): where a store’s birth
  and its transcript are registered, and the route field of Phase 4 is to be.
- [Development Workflow](../../../dev-workflow.md#compatibility-and-legacy-code): the
  repository’s rules on compatibility layers.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
