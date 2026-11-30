# fdu Inventory Engine

**Status:** Built and experimental: `InventoryProvider.FDU`, in
`inventory_engine/providers/fdu_inventory.py`, which the `fdu` extra installs and only
an explicit choice selects (`mb-urh5`). It runs fdu’s opened index natively for the
checkpoint, entries, directory pages, and the catalog, and composes the five kinds fdu
has no projection for from one image at one version, kept current from fdu’s change
journal (D12 as amended).
What it does not do yet is the expected-difference list in
`tests/provider_differences.py`, each entry with its bead;
[the default-flip gates](../specs/active/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md#default-flip-gates)
say what it takes to serve by default.

What every provider guarantees is in the
[Inventory Provider Contract](arch-inventory-provider.md); the reference engine is the
[Python Inventory Engine](arch-inventory-engine-python.md).
This document is what the fdu adapter does to meet the contract over fdu’s public
opened-root surface (`fdu.opened`), at the one fdu release `FDU_VERSION` names.
fdu’s own design is [its engine architecture](https://github.com/jlevy/fdu); the
findings named F1 to F28 below are the
[revisited research](../research/research-2026-11-17-fdu-backend-revisited.md#required-fdu-changes)’s.

## What Answers What

Every read is answered at one fdu version: the first native read fixes it, and every
follow-up read passes it as `expected`, so a read never mixes versions.
While fdu discovers or the files change, its version moves between any two native calls,
and a follow-up pinned to the first then fails the read, so a read makes one call
wherever its answers fit one: the first carries `Diagnostics()`, which costs no work and
holds the state’s issues, the root’s `Lookup` when a composed kind or the diagnostics
need it, and every query’s first page
(`test_one_native_call_answers_a_read_that_fits_in_one`).

| Kind | Answered by |
| --- | --- |
| Checkpoint | `Diagnostics()`, which carries the state, in one call |
| `EntryQuery` | `Lookup`, `NATIVE_MAX_PROJECTIONS` to a native read, at one version |
| `DirectoryQuery` | `Tree` and `Continue`; a page larger than fdu’s row bound is a chain of native pages under one work budget |
| `CatalogQuery` | `Flat` of compact rows, chained; a first page that does not end the catalog reads `Aggregate` for the capped count |
| `DiagnosticsQuery` | State and the root’s `Lookup` rollup, whose directory count gains the root |
| `FilteredTreeQuery`, `GroupedTreeQuery`, `RollupQuery`, `NavigationQuery`, `RecentQuery` | Composed: see below |

A catalog’s page and its count visit the same entries from the start, so the catalog is
charged and bounded as one pass, the larger of the two, as the Python provider charges
its one: a first page that ends the catalog counts its own rows, and each projection is
bounded by `max_work` alone (`test_a_catalog_is_charged_as_one_pass`). Every size a
selection filters by is a file’s length (`SizeMetric.APPARENT`), which fdu’s selections
replace with allocated blocks unless told otherwise
(`test_provider_sizes_are_apparent_bytes_not_allocated_blocks`).

`tests/test_inventory_provider_contract.py` holds every row to the contract, and
`tests/provider_differences.py` lists where it does not yet.

## Composed Kinds

fdu has no projection for a filtered or grouped tree, a rollup, navigation tallies, or
Recent. A read of one asks `ImageProjector` (`providers/python_inventory.py`) for the
projection of one image of every retained entry at the read’s version, which is the
Python provider’s own answer for those entries; `tests/test_image_projector.py` holds
the projector to that provider over its own entries, and a patched projector to one that
loaded the same image whole.

- **Bounded.** A query whose `max_work` is below the root’s entry count answers the
  typed limit before any image is read, so an image is never larger than a query allows.
- **One image, moved forward.** The projector holds the one image, and `_HeldImage`
  names the fdu versions its entries were read at.
  A read at a later version patches it (`_patch_image`): fdu’s journal names every entry
  changed since, exactly (`Commit.changes`, complete even where a commit’s dirty paths
  are capped), and each named path and the directories above it is read again at the
  read’s own version, `Lookup` pinned with `expected=`, so what is stored is that
  version’s entry and never a value carried from a change record.
  The projector stores each through the Python store’s own way of storing and removing
  an entry, which keeps the cached aggregates of the subtrees no change is in.
  A patch reads at most `PATCH_MAX_PATHS` paths, and no more than the smallest
  `max_work` of the queries it answers; past that, after a journal reset, and for
  anything it cannot place, the image is built again, and
  `FduInventoryHandle.compositions()` counts why (`image_rebuild_*`).
- **Built without a held version.** Once discovery has ended, `_build_image` reads a
  subtree to a native read, sized from each directory’s rollup, and no read is pinned,
  so a build completes however fast fdu moves.
  An image built across several versions is kept, and the next attempt’s patch, from the
  version the build began at, makes it one version’s. Only a directory with more direct
  children than a native page holds needs fdu to hold a version, for the pages of its
  listing (`WIDE_LISTING_ATTEMPTS`). Before discovery ends an image has no aggregates
  to patch, and it is read in `Flat` pages pinned to the read’s version.
- **Coherent.** An image answers only when every entry in it is of the read’s version,
  and it never moves backward.
  fdu’s own entry, file, and directory counts at the read’s version check every patch
  and every build read in pieces: a patch that disagrees is built again, and a build
  read again whole in pinned `Flat` pages, which is the definition of fdu’s image at a
  version. A read whose version fdu has left starts over, waiting from `RETRY_FIRST_S`
  to `RETRY_MAX_S` until one deadline, `RETRY_BUDGET_S` after the read was asked for,
  and then raises `VersionUnavailableError`, which the host answers as the retryable
  `inventory_version_moved`; a pinned read raises it at once, and is never answered
  from an image that moved on.
  A filtered tree’s continuation is the projector’s retained page at its own version,
  which a patch leaves alone.
  `tests/test_fdu_image_patch.py` holds the held image to the same version read whole
  in pinned `Flat` pages, entry for entry and answer for answer, through a seeded
  randomized run of every kind of change the journal reports, observed and unobserved,
  and holds each fallback and the invariant on its own.
- **Charged.** A read is charged each projection, as the Python provider charges it,
  and once the native work of bringing the image to its version: a build’s reads, or a
  patch’s journal commits and one `Lookup` a path, charged the path’s depth.
  A build fdu moved during is charged to the first read answered from it
  (`test_a_read_is_charged_the_native_work_of_its_image`).
- **Kept apart.** A read waiting to retry waits on the event loop and holds no worker,
  and each attempt takes a pool by what it costs: plain reads and a composed tree’s
  continuation `READ_WORKERS`, a catalog or a chained directory page `CHAIN_WORKERS`, a
  composed kind `COMPOSE_WORKERS`, which is one, so nothing of another composed read
  comes between an attempt’s first native call and its patch.
  So a plain read never waits behind a chained or composed one
  (`test_reads_that_keep_retrying_hold_no_worker_and_leave_plain_reads_free`), and a
  build or a patch checks for `close()` before every native read, so close waits for at
  most one (`test_close_ends_an_image_build_at_its_next_page`,
  `test_close_ends_a_patch_at_its_next_read`).
- **Released.** An image given up for a build is released before the build begins, so
  at most one is in memory; rows are converted as they arrive, and a read that starts
  over keeps no frame of the attempt that ended.
- **Counted.** `FduInventoryHandle.compositions()` counts images built, patched, and
  reused, their native reads, rows, and patched paths, the builds fdu moved during,
  each rebuild’s reason, each composed kind, retries, chained pages, chunked reads, and
  `empty` probes, and the handle logs them at debug level when it closes.

### The Churn Envelope

Churn is this provider’s limit: a composed read completes only while fdu’s version lives
longer than an image takes to build, and every change moves the version.
One appended-to file moves it about once an append: 0.9 times a second at one append a
second, 4.9 at five.
Native reads, entries and listings, stay live under churn; a catalog chained over many
pages, as the host reads one whole, needs the version to hold as long as its pages take.
The composed routes are `/api/index/meta`, `/api/tree?depth=0`, Recent, the rollup, and
a tree grouped by type; `/api/capabilities` reads diagnostics alone and a deeper
`/api/tree` is native, so both answered in every row.
Measured on corpora of 100 files a folder with `.logs/run.jsonl` appended to, CPython
3.13 and the fdu 0.6.0 wheel on a shared four-processor Linux machine (2026-11-30):

| Files | Appends a second | One image built | Composed reads that answered | Composed routes through `metab --api` |
| ---: | ---: | ---: | --- | --- |
| 50,000 | 1 | 1.7 s | 4 of 8, median 3.9 s | 2 of 5 answered, the rest 503; the catalog answered |
| 50,000 | 5 | 1.6 s | none of 6 | every one 503; the catalog too |
| 300,000 | 1 | 11.1 s | none of 6 | every one 503; the catalog too |

The Python provider answered every route in every row.
A 503 is the retryable `inventory_version_moved`, about `RETRY_BUDGET_S` after the
request reached the provider.
Patching the held image forward from fdu’s change journal instead of rebuilding it
(`mb-5f6h`) lifts the limit itself; until then, choose fdu for a root that does not
change many times a second, or one small enough that an image builds well inside the
interval between its changes.

## Entries and `empty`

fdu’s rollup counts files, so a directory holding a file is not empty, and a directory
whose listing fdu could not complete holding none has an unknown `empty`. Whether any
other file-less directory holds a symlink takes a probe: `Tree` pages of its subtree,
`EMPTY_PROBE_ROWS` rows each and at most `EMPTY_PROBE_PAGES`, the probes of one read
bundled `NATIVE_MAX_PROJECTIONS` to a native read; past the page bound `empty` is
unknown rather than guessed.
An image needs no probe, since it holds every entry.
`tests/test_fdu_provider.py` holds each directory’s totals and `empty` to the Python
provider’s, in a listing, through continued pages, and in a composed tree.

## Paging and Continuations

A continuation token names fdu’s continuation record.
The adapter’s ledger checks a resubmitted token against the query it was issued for,
which fdu’s `Continue` cannot, and holds as many entries as fdu keeps records
(`NATIVE_MAX_CONTINUATIONS`). fdu’s tree work budget is soft (D6): a chained tree page
that spends its budget stops with rows and a continuation, and a chained catalog page
answers the typed limit.
A Tree page counts its own directory among the rows fdu returned; the adapter reports
the rows its projections carry.

## Opening, State, and Observation

The registry fdu reads is a classification profile written from the registry Metabrowser
parsed (`classification_profile`, D9): every field fdu classifies by and none of
presentation, so fdu’s strict parser never meets a presentation field and one registry
is one identity whatever its colors say.
`PROFILE_FIELDS` accounts for every registry field; a field added to the registry fails
`tests/test_fdu_provider.py` until it is placed.
fdu classifies every case of the File Rollup corpus as Metabrowser does.
The semantic fingerprint hashes fdu’s three native semantic identities in the contract’s
pair form; the scope fingerprint is the host’s. fdu bounds the `.gitignore` files it
applies, a line’s length and the rules in all, and by default refuses one past either;
the Python provider applies every one whole, so the adapter lifts both
(`CONTROL_BUDGET`, `CONTROL_LINE_LIMIT`), and a file fdu still refuses is an
`invalid_metadata` issue naming it
(`test_fdu_applies_a_gitignore_past_its_own_default_limits`).

An open observes the root when the configuration asks for it and the filesystem allows
native events (D21). An observed open that fails with a filesystem error, such as a
directory below the root that cannot be read, is reopened unobserved, and the handle
then reports D5’s degraded state for life: `ready`, `stale`, and an `observation_gap`
issue naming the cause; refresh still verifies a change.
fdu has no polling observer (F20), so `watch_mode="poll"`, and `auto` on a remote or
unknown filesystem, serve the root unobserved the same way.
An unreadable directory is partial coverage with reason `inaccessible` and a
`permission` issue (D1), which the host reports as discovery ended; its `empty` is
unknown beside its totals, so `/api/tree` shows it neither empty nor childless at any
depth.
While fdu discovers, and after a budget stop, it calls the entries it holds fresh,
since each is verified; the adapter reports `partial`, as the Python provider does, and
counts `entries_observed` as every entry retained.

fdu retains an issue for the root’s life once it meets one.
Among them is an `observation_gap` at each directory it could not watch in time
(`WatchSetupRace`) or whose files it saw before the directory (`UnknownAncestry`), which
it then verifies by reading it, and which stays retained after that and after the
directory is deleted.
Once fdu reports itself watching and fresh with complete coverage, nothing such a gap
names is unverified, so the adapter reports those gaps only until then
(`test_reconciled_observation_gaps_are_history_not_issues`); every other issue stands.

fdu passes through `ready` between discovery and its first reconcile while it observes;
the adapter reports that as `reconciling`. An observer failure leaves fdu `failed` with
complete coverage, which the adapter reports as D5’s `ready` and `stale`. The
diagnostics’ `watch_state` and `watch_mode` come from the same native state as the
read’s phase: running, natively, exactly while fdu reports `watching`; starting before;
off, with no mode, when observation is configured off or a budget stop ended it; and
failed, as a failed Python watcher is, with the mode it ran with: native for an observed
open that fell back to an unobserved one, and none for a root fdu cannot observe at all,
since it has no polling observer.
`watch_reason` is in the Python provider’s words: why native observation was chosen
(`fs=…` or `override`), `watch-failed`, or `polling-unavailable`. fdu’s observer
delivers a file created, modified, renamed, or deleted, a directory made or removed with
what it holds, and a `.gitignore` edit (D3) through its own change stream with no
refresh hint (`test_fdu_observes_live_changes_through_its_own_change_stream` and the
conformance registry’s live cases).

## Changes, Commands, and Close

`changes()` polls fdu’s journal on one thread for `CHANGE_POLL_S` at a time and turns
each poll’s commits into one batch: the dirty paths of the commits that touched data,
every ancestor included (D20), and all-dirty when fdu’s combined impact for the poll is,
which it is past fdu’s own dirty-path bound, or when the paths pass the contract’s. A
batch whose state has issues carries them, read at the poll’s version; when the version
moves before they are read, the poll is taken again from the same cursor, so the batch
covers the later commits too rather than resetting the consumer.
The journal is sized from the configured queue in bytes, `JOURNAL_BYTES_PER_QUEUE_SLOT`
to a slot, with the measurement beside it.
`refresh()` passes fdu `NATIVE_MAX_REFRESH_PATHS` paths, and `prioritize()`
`NATIVE_MAX_PRIORITY_PATHS` at a time, without the depth the contract’s hint carries,
which fdu cannot take (F4). `close()` refuses new reads, joins the read pools and any
in-flight poll, which fdu cannot cancel (F25), and then closes the native index.

A native panic and a poisoned root are `ProviderFailureError` (D14), so the
coordinator’s supervisor recovers the root; cancellation and interpreter exit pass
through.

## Bounds

fdu exports none of its bounds to Python (F24), so the adapter restates each from fdu’s
source at the pinned release, as the `NATIVE_*` constants, and
`tests/test_fdu_provider.py` probes each against the installed wheel: the bound is
accepted and one past it refused.
A release that moves one fails that test rather than a read.
`FduInventoryBackend.open` refuses any fdu release but `FDU_VERSION`, and the same test
holds it to the extra’s pin.

## Measured

On a 20,000-file synthetic corpus (`devtools/bench_engine.py`, medians of four trials,
CPython 3.13 and the fdu 0.6.0 manylinux wheel on a shared four-processor Linux machine,
2026-11-30), against the Python provider back to back.
They were taken with the adapter’s prototype, before its `empty` probes were bundled and
its composed reads given a pool of their own; the paired campaign the default-flip gates
call for retakes them:

| Measure | Python | fdu |
| --- | ---: | ---: |
| Open to settled (ms) | 1,476 | 727 |
| Peak resident memory (MiB) | 64 | 123 |
| Filtered tree, first and repeat (ms) | 47 / 32 | 484 / 35 |
| Rollup, first and repeat (ms) | 56 / 0.6 | 90 / 5.5 |
| Navigation, first and repeat (ms) | 66 / 0.6 | 70 / 0.9 |
| Catalog, repeat (ms) | 51 | 361 |
| Directory page, repeat (ms) | 0.3 | 1.2 |

On the 300,000-file corpus of the churn envelope, settled and after one image was built
and read from, peak resident memory was 623 MiB for fdu and 365 MiB for the Python
provider, and `close()` with a composed read in flight took 0.14 s for fdu and 0.03 s
for Python (the same machine, 2026-11-30); the default-flip gates’ memory row is held to
the paired campaign’s measure.

The digest differential (`tests/test_fdu_digest.py`) finds the two providers’ answers
identical on a copy of this repository, a synthetic corpus, and a corpus of symlinks,
empty folders, and odd names, and different only where `DIGEST_DIFFERENCES` says: ignore
rules outside a repository and above a served subdirectory (D2), a rule such as
`**/gen/**` that git applies to the directory itself and fdu only to what it holds, and
a catalog holding a POSIX backslash (D10).

Two more differences no test pins yet, which the contract allows:

- **Continuations.** A continuation names fdu’s record of its version, which fdu does
  not keep once its version moves, so a continued page after any change answers
  `VersionUnavailableError` and its assembly restarts; the Python provider keeps a
  page’s rows for its continuations across versions.
- **Discovery-time rules.** The conformance cases that hold the rules for reads while
  discovery runs need a discovery gate below the root, which fdu has none of (F18), so
  they are expected differences that fail at the gate’s refusal rather than at a rule; a
  direct probe of reads during fdu’s cold discovery found no violation of them.

## References

- [Inventory Provider Contract](arch-inventory-provider.md): what every provider meets
- [Python Inventory Engine](arch-inventory-engine-python.md): the reference engine
- [Provider plan](../specs/active/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md):
  stages and the default-flip gates
- [Revisited fdu research](../research/research-2026-11-17-fdu-backend-revisited.md):
  decisions D1 to D22 and findings F1 to F28

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
