# fdu Inventory Engine

**Status:** Built and experimental: `InventoryProvider.FDU`, in
`inventory_engine/providers/fdu_inventory.py`, which the `fdu` extra installs and only
an explicit choice selects (`mb-urh5`). It runs fdu’s opened index natively for the
checkpoint, entries, directory pages, the catalog, Recent, and the filtered trees whose
filter drops every symlink, and composes the rest from one image at one version, as the
temporary bridge D12 allows.
Composition’s premise, that fdu has no projection for those kinds, was false: fdu’s
`ReportProjection` answers several of them natively
([Target Architecture](#target-architecture)), and each leaves composition as its native
mapping lands. What it does not do yet is the expected-difference list in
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
| `RecentQuery` | `ReportProjection`’s `recent` view in the read’s first call: [Native Recent](#native-recent) |
| `FilteredTreeQuery` | `ReportProjection`’s `tree` view in the read’s first call where the filter drops every symlink: [Native Filtered Tree](#native-filtered-tree); composed otherwise |
| `GroupedTreeQuery`, `RollupQuery`, `NavigationQuery` | Composed: see below |

A catalog’s page and its count visit the same entries from the start, so the catalog is
charged and bounded as one pass, the larger of the two, as the Python provider charges
its one: a first page that ends the catalog counts its own rows, and each projection is
bounded by `max_work` alone (`test_a_catalog_is_charged_as_one_pass`). Every size a
selection filters by is a file’s length (`SizeMetric.APPARENT`), which fdu’s selections
replace with allocated blocks unless told otherwise
(`test_provider_sizes_are_apparent_bytes_not_allocated_blocks`).

`tests/test_inventory_provider_contract.py` holds every row to the contract, and
`tests/provider_differences.py` lists where it does not yet.

## Native Recent

A Recent read rides in the read’s first native call as one fdu report of the `recent`
view, or two with ignored files included: the newest files with ignored entries
excluded, and the newest of the ignored ones only, which the Python provider ranks after
every other. The rows are the first partition’s and then the second’s, cut at `max_rows`
and returned newest first and then by canonical path; the count is both sections’ totals
under the cap.
Each row’s logical extension is `derive_ext` of its name, which is how the
Python provider derives it.
`_native_recent` holds the details, and `tests/test_fdu_native.py` holds every field to
the Python provider’s while the image projector cannot answer.

**The filter is fdu’s own selection** (`_report_selection`), where a selection states it
exactly, and the read is composed where none does:

- **Window edges.** The recency window and an age band’s near edge are an inclusive
  `since`, and its far edge an exclusive `before`, cut where `InventoryFilter`’s own
  `recency_cutoff_ns`, `band_cutoff_ns`, and `floor_ns` cut, which both providers read.
  fdu’s time grammar takes `@seconds.nanoseconds` (`_instant`), so an edge keeps every
  nanosecond; a `datetime`, which the audit’s mapping passed, floors to the microsecond.
- **Extensions and filenames.** A glob ending with an extension, and longer than it,
  matches exactly the names whose logical extension ends with it, which is what the
  Python provider keeps for an extension the registry matches by suffix
  (`extension_matches_by_suffix`) and for any extension of two components.
  One of one component that the registry matches only whole cannot be stated, since
  `model.v3.qqq` ends with `.qqq` and has `.v3.qqq`; nor can a malformed one, or a
  filename holding `%` or a backslash, whose canonical and portable spellings differ.
  Those, a type group (U2), and an edge past fdu’s 64-bit range are composed.
- **Prefix.** `RecentQuery.prefix` is a raw string prefix of the canonical path, as the
  Python provider tests it.
  It becomes anchored globs over fdu’s portable paths: each whole component before its
  last `/`, then its last component as the beginning of a name, with a prefix ending
  inside an escape spelled every way it can go on, and with a name rule, both in one
  name where the path ends there (`_prefix_patterns`).
  `test_recent_prefix_is_a_raw_string_prefix_of_the_canonical_path` runs every prefix of
  every path in a corpus of escapes and glob syntax.
- **Bounds.** `max_work` is honoured as the Python provider honours it: a root of more
  entries than the bound answers the typed limit.
  fdu’s own report bound is its ceiling, `NATIVE_MAX_PAGE_WORK`, which it charges about
  twice the root’s entries for each report, so past about 500,000 entries it refuses
  where the contract answers; that read is composed at the same version and counted as
  `recent_ceiling_fallbacks` (G1).

**Ignored folders above the rows.** fdu’s report rows do not say which of their
ancestors is ignored, so `gitignored_directories` takes a follow-up read of `Lookup`s,
for an ignored row’s ancestors only, since every descendant of an ignored folder is
ignored in fdu.
That read is not pinned to the report’s version: a writer that waited for
the report’s walk commits the moment it ends, so a pinned read fails whenever the files
change, as it did in every attempt of the adversarial review’s churn run.
When the version has moved, fdu’s journal says whether anything since the report could
have changed a flag: a folder among them made or removed, or a change that reclassified,
invalidated, or touched a `.gitignore` anywhere.
The flags stand when nothing did, and the read starts over when something did
(`_ancestors_unchanged`;
`test_ignored_folders_stand_when_the_version_moves_between_reads`,
`test_ignored_folders_are_read_again_when_a_rule_changes_between_reads`). A report row
naming its ignored ancestors would make the read one call.

**One order differs.** fdu breaks a tie between equal mtimes by its own lossy path text,
the Python provider by canonical path; the two agree except for a name holding a POSIX
backslash or undecodable bytes (F2, D10), so such names tied at the page boundary can
fall either side of it.
The rows returned are put in canonical order either way.

## Native Filtered Tree

A filtered tree whose filter drops every symlink rides in the read’s first native call
as one fdu report of the `tree` view: the files the filter keeps, every pattern anchored
in the query’s folder, to the query’s depth below it, every row, ordered by name.
fdu’s tree view lists no symlink, while a filter that keeps links lists them and counts
them among its leaves, so the dispatch reads `InventoryFilter.rejects_symlinks`, the one
rule the Python provider’s filter also reads (its extension, filename, type family,
recency, and size fields keep files only): a filter that keeps links can never reach the
native path, `include_ignored=False` alone among them, which is the commonest filter and
waits on U3. `test_no_filter_that_keeps_a_symlink_reaches_fdus_tree` holds every
combination of the filter’s fields to the Python provider’s tree, natively exactly where
the rule holds and there is no type group, and composed wherever the Python provider
kept a link. The filter’s other fields map as Recent’s do
([Native Recent](#native-recent)), and a type group, a filter no selection states
exactly, and a continuation are composed.

`_native_filtered` holds the details: the rows are the report’s nodes below the folder
in level order, folders first and then by canonical name; a folder with the totals and
newest mtime of the files it keeps at any depth, which fdu computes over the selection;
a file with its own facts and `derive_ext` of its name, which the browser reads as its
type. The folder’s own node holds the matching totals, and with every link dropped, the
leaves it keeps (`matching_leaves`) are its files.
A kept folder row describes the selection alone in both providers: its age is its newest
kept file’s, and it has no unignored split, where the Python provider’s used to carry
the unfiltered values beside filtered totals, which no consumer read.
The answer is paged as the Python provider pages its own: the rest of a tree larger than
its page is retained, with the same bound, for continuations at its version
(`ImageProjector.first_filtered_page`), until D7 removes paging from both.
`max_work` and fdu’s work ceiling are honoured as Recent honours them
(`filtered_tree_ceiling_fallbacks`).

## Composed Kinds

The adapter composes a grouped tree, a rollup, and navigation tallies
(`COMPOSED_KINDS`), a filtered tree whose filter keeps symlinks or that no report
selection states exactly, and a Recent no selection states exactly: the kinds whose
native mappings have not landed.
Either native kind is composed too where fdu’s work ceiling refuses it.
A read of one materializes every retained entry of its version as one image, `Flat`
pages of full rows, and asks `ImageProjector` (`providers/python_inventory.py`) for the
projection, which is the Python provider’s own answer for those entries;
`tests/test_image_projector.py` holds the projector to that provider over its own
entries.

- **Bounded.** A query whose `max_work` is below the root’s entry count answers the
  typed limit before any image is read, so an image is never larger than a query allows.
- **One image.** The image is kept while its version is fdu’s current one and reused by
  every composed read at it; the old one is released before the next is built, so at
  most one is in memory.
  `_build_image` is the one place an image is made from rows.
- **Coherent.** Every image page is read at the read’s version.
  A moved version restarts an unpinned read, waiting from `RETRY_FIRST_S` to
  `RETRY_MAX_S` until one deadline, `RETRY_BUDGET_S` after the read was asked for, its
  wait for a worker included, and then raises `VersionUnavailableError`, which the host
  answers as the retryable `inventory_version_moved` without trying the same read again;
  a pinned read raises it at once.
  A filtered tree’s continuation is the projector’s retained page at its own version.
- **Kept apart.** A read waiting to retry waits on the event loop and holds no worker,
  and each attempt takes a pool by what it costs: plain reads `READ_WORKERS`, a catalog
  or a chained directory page `CHAIN_WORKERS`, a composed kind `COMPOSE_WORKERS`. So a
  plain read never waits behind a chained or composed one
  (`test_reads_that_keep_retrying_hold_no_worker_and_leave_plain_reads_free`), and an
  image build checks for `close()` at every page, so close waits for at most one page
  (`test_close_ends_an_image_build_at_its_next_page`).
- **Counted.** `FduInventoryHandle.compositions()` counts images built and reused, their
  pages and rows, each composed kind, retries, chained pages, chunked reads, and `empty`
  probes, and the handle logs them at debug level when it closes.
  It counts each native answer of a kind that left composition too (`native_recent`,
  `native_filtered_tree`), with Recent’s follow-up reads and journal checks, each read
  fdu’s work ceiling sent back to composition (`recent_ceiling_fallbacks`,
  `filtered_tree_ceiling_fallbacks`), and each continuation served from a retained page
  (`retained_pages`), so a composed kind’s count falls as its native mapping lands.
  The digest differential records the counts each route moved and fails when a route fdu
  answers itself composes anything (`tests/test_fdu_digest.py`).

### The Churn Envelope

Churn is this provider’s limit: a composed read completes only while fdu’s version lives
longer than an image takes to build, and every change moves the version.
One appended-to file moves it about once an append: 0.9 times a second at one append a
second, 4.9 at five.
Native reads, entries and listings, stay live under churn; a catalog chained over many
pages, as the host reads one whole, needs the version to hold as long as its pages take.
The composed routes in the table below were `/api/index/meta`, `/api/tree?depth=0`,
Recent, the rollup, and a tree grouped by type; `/api/capabilities` reads diagnostics
alone and a deeper `/api/tree` is native, so both answered in every row.
Recent is native now ([Churn and Native Reads](#churn-and-native-reads)). Measured on
corpora of 100 files a folder with `.logs/run.jsonl` appended to, CPython 3.13 and the
fdu 0.6.0 wheel on a shared four-processor Linux machine (2026-11-30):

| Files | Appends a second | One image built | Composed reads that answered | Composed routes through `metab --api` |
| ---: | ---: | ---: | --- | --- |
| 50,000 | 1 | 1.7 s | 4 of 8, median 3.9 s | 2 of 5 answered, the rest 503; the catalog answered |
| 50,000 | 5 | 1.6 s | none of 6 | every one 503; the catalog too |
| 300,000 | 1 | 11.1 s | none of 6 | every one 503; the catalog too |

The Python provider answered every route in every row.
A 503 is the retryable `inventory_version_moved`, about `RETRY_BUDGET_S` after the
request reached the provider.
Each kind that leaves composition for a native mapping leaves this limit behind it;
until the rest do, choose fdu for a root that does not change many times a second, or
one small enough that an image builds well inside the interval between its changes.
Patching the image from the journal instead (`mb-5f6h`, layer 4i) was dropped: it would
have been a second incremental engine beside fdu.

## Target Architecture

The adapter is a translation table, the design the
[report projection audit](../reviews/review-2026-11-30-fdu-report-projection-audit.md)
proposed and [its review](../reviews/review-2026-11-30-fdu-report-projection-review.md)
qualified: each contract query becomes fdu projections bundled into one `read()`, which
fdu answers under one index guard at one version, and the adapter shapes the rows, with
work bounded by the rows it returns.

| Kind | Native mapping | Exact on fdu 0.6.0 for |
| --- | --- | --- |
| Entry | `Lookup` | Everything but a file-less folder’s `empty`, a second read until U8 |
| Directory | `Tree`, `Continue` | Everything; continued pages fail on a moved version until U9 |
| Catalog | `Flat`, `Aggregate` | Everything; chains fail on a moved version until U9 |
| Filtered tree | One `tree` report, the filter as its selection; native since layer 4n for filters that drop every symlink ([Native Filtered Tree](#native-filtered-tree)) | Filters that reject symlinks, without a type group |
| Grouped tree | One `tree` report per group in one read | Nothing in production: age groups keep symlinks (U3), type groups need U2 |
| Recent | A `recent` report with `ignored=exclude`, and one with `ignored=only` for ignored files; native since layer 4l ([Native Recent](#native-recent)) | Every field; ignored rows’ ancestor flags take a follow-up read, and equal mtimes at the page boundary order a name holding a backslash or undecodable bytes by fdu’s spelling |
| Navigation | `summary`, `types`, and windowed `summary` reports, `recent` reversed | Six of eight fields; the extension lists need U4 |
| Rollup | A `tree` report by size, `extensions`, and `types` | Node facts; not the node budget, `dominant_ext`, or logical tallies |
| Diagnostics | `Diagnostics` | Everything |

What the adapter may hold is the native handle, the continuation ledger, and at most a
memo of an answer; never entries, images, aggregates, or the Python engine.
Everything incremental stays where it already is, in fdu: the per-commit rollups and
partitions, classification tallies, recency order, child maps, and journal.
The end state deletes the image, `ImageProjector`’s use here, and the composition
counters, with a test that this module imports nothing from the Python provider.

### Upstream Dependencies

What stands between fdu 0.6.0 and that end state, in the order the work should go: first
what makes any native kind safe to serve outside the experimental lane, then what
completes correctness kind by kind, then what removes the adapter’s workarounds.
U1 to U11 are the audit’s numbers, with the review’s corrections; G1 to G3 are the gaps
the review found that the audit missed.
Sizes are the review’s where it re-sized an item; an item sized only by its cause
unprofiled is marked so.

| Order | Item | Change | Unblocks | Size |
| ---: | --- | --- | --- | --- |
| 1 | G2 | Do not walk the index under the read guard every commit and lookup needs: a selection report holds it for its whole walk ([The Lock Hold](#the-lock-hold)) | Any native kind outside the experimental lane | Open design question |
| 2 | U5 | Serve `types`, families, groups, `recent`, age counts, and `ignored=exclude\|only` from the maintained state fdu already updates per commit and no read uses (`fdu-a0cf`’s remainder; the research’s F9 to F11) | Output-bounded Recent and navigation; shrinks G2 | M |
| 3 | U7 | A selection walk that costs what `ages` costs: select before building each row, and do not rebuild each path | Every filtered report; shrinks G2 | M; the causes are from a callgrind profile, not a prototype |
| 4 | G1 | Charge a report what it reads, or lift `MAX_PAGE_WORK` for reports: today a report is charged two to three times its entries against a 1,000,000 ceiling | Native answers on roots past about 333,000 to 500,000 entries | Open design question |
| 5 | U1 | One selection vocabulary (`Report` takes `EntrySelection`) and one row identity (report rows carry `portable_path` and `NameClassification`) | Exact extension matching; rows that need no name mapping | S |
| 6 | U3 | The tree view lists symlink leaves and counts them in omissions | Filtered trees under `include_ignored=False` alone and grouped trees; changes fdu’s main view, so it needs the owner’s agreement | M |
| 7 | U2 | Select by kind, family, and group ids | Type groups in filtered and grouped trees | S |
| 8 | U4 | Tallies at the registry’s logical and canonical levels; a new maintained structure with unbounded keys that fdu’s plan admits only with measurement | Navigation’s extension lists, rollup tallies, the breakdown, and `dominant_ext`; the nearest thing to a substantial feature | M to L |
| 9 | G3 | A budgeted ranked-children tree (the research’s F12, amended), or a change to the treemap’s expansion policy | The rollup’s node tree without the whole tree crossing the boundary | Open design question |
| 10 | U6 | Subtree scope: `EntrySelection.under`, reading a directory’s own tallies | A rollup or report of a subfolder that costs its output | S to M |
| 11 | U10 | A directory row’s dominant classifier key; required, not optional | `dominant_ext` | S, after U4 |
| 12 | U8 | Leaf counts (`links`, `others`) in `RollUpSummary` | `empty` without the `Tree` probe and its second read | M |
| 13 | U9 | Continuations that resume by position on a moved version, opt in; contradicts fdu’s stated stale-continuation rule | Directory and catalog chains under churn (D13) | M, a design change |
| 14 | U11 | In its general form: share one selection walk among the report projections of one read | One pass for a grouped tree | M |

Three more items, found while preparing the native Recent, belong beside U1: a report
row that names whether each ancestor is ignored would remove Recent’s follow-up read,
which U1’s row shape alone does not; report rows ordered by portable path would make
ties exact for names holding a backslash or undecodable bytes (with F2); and the
selection’s time window already takes nanoseconds through its string grammar
(`Selection.since="@seconds.nanoseconds"`), which the audit’s U1 asked for as new API.

### The Lock Hold

fdu answers a read inside one `RwLock` read guard (`index.rs`), and its note on that
lock assumes reads are field lookups rather than walks.
A report with a selection walks the whole index under that guard, so while it runs no
commit can land, and a writer waiting for the guard holds back every later reader.
The adversarial review measured it with one thread looping the navigation mapping: a
one-file commit, and a `Lookup` from another thread, waited 0.76 to 0.84 s at 51,105
entries and 6.8 s at 301,105, against 0.2 to 0.4 ms with no report reading.
Composition holds the guard once per 4,096-row page instead, so each native kind trades
churn refusals for stalls of the watcher, discovery, and every other read for as long as
its walk lasts.
That is why the default-flip gates require U5 and U7 before a native kind
serves outside the experimental lane.

Native Recent holds it the same way: one thread looping a Recent of 50 rows with ignored
files shown (its two reports in one read), another timing a one-file commit every 20 ms,
and a third a `Lookup` every 5 ms, on the corpora of [Native Costs](#native-costs):

| Entries | Recent read, median | Commit, median and p95 | `Lookup`, median and p95 |
| ---: | ---: | ---: | ---: |
| 50,001, no reader | n/a | 0.15 and 0.19 ms | 0.11 and 0.15 ms |
| 50,001 | 141 ms | 121 and 199 ms | 0.15 and 148 ms |
| 300,001, no reader | n/a | 0.15 and 0.21 ms | 0.11 and 0.14 ms |
| 300,001 | 1,130 ms | 1,095 and 1,427 ms | 0.14 and 1,195 ms |

A commit waits out the walk in progress; a `Lookup` waits only when it arrives behind a
waiting commit, which is how a writer-preferring lock behaves.
A native filtered tree holds it for its one report, the same measure with a tree of
`.py` files to depth 2 looping:

| Entries | Filtered tree read, median | Commit, median and p95 | `Lookup`, median and p95 |
| ---: | ---: | ---: | ---: |
| 50,003, no reader | n/a | 0.16 and 0.22 ms | 0.11 and 0.15 ms |
| 50,003 | 46 ms | 25 and 51 ms | 0.13 and 30 ms |
| 300,002, no reader | n/a | 0.16 and 0.22 ms | 0.11 and 0.15 ms |
| 300,002 | 257 ms | 236 and 313 ms | 0.13 and 256 ms |

### Churn and Native Reads

A native read is one fdu read under one guard, so it cannot see two versions and no
version can move under it; a follow-up read that is not pinned, such as Recent’s ignored
folders, needs only that nothing it reads changed, which fdu’s journal says.
Measured with a writer that really commits, appending to one file and refreshing it by
its root-relative path as fast as fdu allows (the sequence moved 214,533 times in 8 s
with no reader), for 8 s per reader on the 50,001-entry corpus, every read through the
adapter, on a shared four-processor machine at load 11 to 13 (2026-11-30):

| Reader | Answered | Refused | Median | Writer calls a second |
| --- | ---: | ---: | ---: | ---: |
| None | n/a | n/a | n/a | 8,939 |
| Native Recent of 50, ignored files hidden | 64 | 0 | 126 ms | 387 |
| Native Recent of 50, ignored files shown | 40 | 0 | 194 ms | 386 |
| Native Recent of 50 ignored rows, with the folder read and a journal check each time | 45 | 0 | 184 ms | 709 |
| Composed Recent, layer 4g’s path | 0 | 2, each after `RETRY_BUDGET_S` | n/a | 6,468 |

Every native read answered and none retried; the journal check ran 44 times and passed
each time, since an appended file changes no folder’s ignored flag.
The composed read never finished an image (33 retries), and the writer, unblocked
between its pages, ran faster.
The price is the lock hold above: the writer slowed about twentyfold.

The same run for filtered trees, at load 7 to 11, where the writer alone moved the
sequence 351,138 times in 8 s:

| Reader | Answered | Refused | Median | Writer calls a second |
| --- | ---: | ---: | ---: | ---: |
| None | n/a | n/a | n/a | 14,631 |
| Native filtered tree, `.py` to depth 2 | 126 | 0 | 54 ms | 1,471 |
| Native filtered tree, 7 days to depth 2 | 111 | 0 | 69 ms | 961 |
| Composed filtered tree, `.py` to depth 2, layer 4g’s path | 0 | 2, each after `RETRY_BUDGET_S` | n/a | 10,316 |
| Composed filtered tree, ignored files hidden alone, which keeps symlinks | 0 | 2, each after `RETRY_BUDGET_S` | n/a | 10,641 |

The last row is the filter that stays composed until fdu lists symlinks (U3): it still
fails while the files change.

### Native Costs

Per read, medians in ms, through each provider’s handle: the Python provider repeated
and after one file changed (it keeps no Recent memo, so both recompute), native fdu
repeated and after a change, and the composed path layer 4g took, forced, first after a
change (building the image) and repeated at that version.
The corpora are the synthetic 50,000- and 300,000-file benchmark trees with one top
folder of twelve ignored (`.gitignore`: `top11/`), CPython 3.13 and the fdu 0.6.0 wheel,
on a shared four-processor machine at load 8 to 14 (2026-11-30), so read the ratios
rather than the times; every native answer equalled the Python provider’s.

| Query, 50,001 entries | Python | Python, changed | Native | Native, changed | Composed, first | Composed, repeated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recent 50, ignored hidden | 34 | 26 | 139 | 233 | 2,177 | 49 |
| Recent 50, ignored shown | 31 | 35 | 147 | 220 | 2,065 | 49 |
| Recent 50, 24 hours, ignored shown | 48 | 28 | 203 | 134 | 1,831 | 33 |
| Recent 500 under the ignored folder | 11 | 14 | 106 | 131 | 1,533 | 16 |

| Query, 300,001 entries | Python | Python, changed | Native | Native, changed | Composed, first | Composed, repeated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recent 50, ignored hidden | 262 | 245 | 706 | 674 | 12,986 | 329 |
| Recent 50, ignored shown | 558 | 371 | 1,246 | 1,100 | 14,822 | 300 |
| Recent 50, 24 hours, ignored shown | 281 | 283 | 965 | 845 | 13,014 | 313 |
| Recent 500 under the ignored folder | 106 | 125 | 535 | 493 | 11,390 | 177 |

Native Recent costs two to five times the Python provider per read, a walk of the whole
index per report (fdu charged 102,211 rows for one report and 204,421 for two at 50,001
entries), with no memo to reuse at an unchanged version as the composed image is.
Against the composed path it is what a read costs after any change, ten to twenty times
cheaper, and it is the only one of the two that answers while the files change.
U5 serves `recent` from fdu’s maintained recency order instead of a walk.

Filtered trees, the same way, every native answer equal to the Python provider’s:

| Query, 50,003 entries | Python | Python, changed | Native | Native, changed | Composed, first | Composed, repeated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `.py` and `.md` to depth 2 | 222 | 139 | 162 | 141 | 2,502 | 305 |
| 7 days to depth 2 | 72 | 103 | 136 | 135 | 2,124 | 94 |
| At least 1,000 bytes to depth 1 | 52 | 63 | 76 | 92 | 1,902 | 48 |
| `.py`, ignored files hidden, to depth 3 | 188 | 156 | 167 | 129 | 2,005 | 160 |

| Query, 300,002 entries | Python | Python, changed | Native | Native, changed | Composed, first | Composed, repeated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `.py` and `.md` to depth 2 | 927 | 677 | 449 | 465 | 10,202 | 573 |
| 7 days to depth 2 | 259 | 238 | 395 | 385 | 13,477 | 317 |
| At least 1,000 bytes to depth 1 | 205 | 204 | 339 | 364 | 10,167 | 210 |
| `.py`, ignored files hidden, to depth 3 | 661 | 584 | 343 | 366 | 10,058 | 527 |

A native filtered tree costs about what the Python provider’s does: less under an
extension filter, which the Python provider tests per file in Python, and up to one and
a half times more under a recency or size filter, which it tests cheaply; one report,
charged twice the root’s entries (102,215 rows at 50,003). That matches the adversarial
review’s finding that parity per read holds for one filtered tree.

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
