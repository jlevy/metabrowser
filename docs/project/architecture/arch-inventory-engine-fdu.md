# fdu Inventory Engine

**Status:** Built and experimental: `InventoryProvider.FDU`, in
`inventory_engine/providers/fdu_inventory.py`, which the `fdu` extra installs and only
an explicit choice selects (`mb-urh5`). It runs fdu’s opened index natively for the
checkpoint, entries, directory pages, and the catalog, and composes the five kinds fdu
has no projection for from one image at one version (D12 as amended).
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

| Kind | Answered by |
| --- | --- |
| Checkpoint | `state()`, and `Diagnostics()` at the same version only when issues exist |
| `EntryQuery` | `Lookup`, `NATIVE_MAX_PROJECTIONS` to a native read, at one version |
| `DirectoryQuery` | `Tree` and `Continue`; a page larger than fdu’s row bound is a chain of native pages under one work budget |
| `CatalogQuery` | `Flat` of compact rows chained with `Aggregate` for the capped count |
| `DiagnosticsQuery` | State and the root’s `Lookup` rollup, whose directory count gains the root |
| `FilteredTreeQuery`, `GroupedTreeQuery`, `RollupQuery`, `NavigationQuery`, `RecentQuery` | Composed: see below |

`tests/test_inventory_provider_contract.py` holds every row to the contract, and
`tests/provider_differences.py` lists where it does not yet.

## Composed Kinds

fdu has no projection for a filtered or grouped tree, a rollup, navigation tallies, or
Recent. A read of one materializes every retained entry of its version as one image,
`Flat` pages of full rows, and asks `ImageProjector` (`providers/python_inventory.py`)
for the projection, which is the Python provider’s own answer for those entries;
`tests/test_image_projector.py` holds the projector to that provider over its own
entries.

- **Bounded.** A query whose `max_work` is below the root’s entry count answers the
  typed limit before any image is read, so an image is never larger than a query allows.
- **One image.** The image is kept while its version is fdu’s current one and reused by
  every composed read at it; the old one is released before the next is built, so at
  most one is in memory.
- **Coherent.** Every image page is read at the read’s version.
  A moved version restarts an unpinned read, waiting from `RETRY_FIRST_S` to
  `RETRY_MAX_S`, and past `RETRY_BUDGET_S` raises `VersionUnavailableError`, which the
  host answers as the retryable `inventory_version_moved`; a pinned read raises it at
  once. A filtered tree’s continuation is the projector’s retained page at its own
  version.
- **Kept apart.** Composed reads run on a pool of their own (`COMPOSE_WORKERS`), so one
  spending its retry budget never holds a native read, and `close()` ends a read still
  retrying at its next attempt.
- **Counted.** `FduInventoryHandle.compositions()` counts images built and reused, their
  pages and rows, each composed kind, retries, chained pages, chunked reads, and `empty`
  probes, and the handle logs them at debug level when it closes.

Under churn this is the provider’s limit: a version that lives shorter than an image
takes to build fails every composed read past the budget, while native reads stay live.
The constant’s comment has the measurement; patching the image from the change journal
instead of rebuilding it is planned.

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
pair form; the scope fingerprint is the host’s.

An open observes the root when the configuration asks for it and the filesystem allows
native events (D21). An observed open that fails with a filesystem error, such as a
directory below the root that cannot be read, is reopened unobserved, and the handle
then reports D5’s degraded state for life: `ready`, `stale`, and an `observation_gap`
issue naming the cause; refresh still verifies a change.
fdu has no polling observer (F20), so `watch_mode="poll"`, and `auto` on a remote or
unknown filesystem, serve the root unobserved the same way.
An unreadable directory is partial coverage with reason `inaccessible` and a
`permission` issue (D1), which the host reports as discovery ended.

fdu passes through `ready` between discovery and its first reconcile while it observes;
the adapter reports that as `reconciling`. An observer failure leaves fdu `failed` with
complete coverage, which the adapter reports as D5’s `ready` and `stale`. The
diagnostics’ `watch_state` and `watch_mode` come from the same native state as the
read’s phase: running, natively, exactly while fdu reports `watching`; starting before;
off, with no mode, when observation is configured off or a budget stop ended it; and
failed, with no mode, for a root served unobserved although observation was asked for.
`watch_reason` carries the adapter’s own word for which.
fdu’s observer delivers a file created, modified, renamed, or deleted, a directory made
or removed with what it holds, and a `.gitignore` edit (D3) through its own change
stream with no refresh hint
(`test_fdu_observes_live_changes_through_its_own_change_stream` and the conformance
registry’s live cases).

## Changes, Commands, and Close

`changes()` polls fdu’s journal on one thread for `CHANGE_POLL_S` at a time and turns
each poll’s commits into one batch: the dirty paths of the commits that touched data,
every ancestor included (D20), and all-dirty past the contract’s path bound.
A batch whose state has issues carries them, read at the poll’s version; when the
version moves before they are read, the poll is taken again from the same cursor, so the
batch covers the later commits too rather than resetting the consumer.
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

The digest differential (`tests/test_fdu_digest.py`) finds the two providers’ answers
identical on a copy of this repository, a synthetic corpus, and a corpus of symlinks,
empty folders, and odd names, and different only where `DIGEST_DIFFERENCES` says: ignore
rules outside a repository and above a served subdirectory (D2), and a catalog holding a
POSIX backslash (D10).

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
