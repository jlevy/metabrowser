# Layer 4i (mb-5f6h): patch the composed-query image from fdu’s change journal

Base: `663fe42b9` (final 4g head; `BASE.txt`). The work began on `90b3d574e`; the files
the patch touches are byte-identical between the two, so the baseline measurements
stand. Prototype: `prototype.patch` (applies cleanly to the base).
Measured with CPython 3.13 and the fdu 0.6.0 manylinux wheel on a shared four-processor
Linux machine, 2026-11-30, while another agent’s test runs shared it (load average 2 to
4), so only the paired comparisons carry.

## Verdict on gate 4

**Met for composed reads.
Not met for the gate as written, because of the catalog.**

- Composed reads (filtered tree, grouped tree, rollup, navigation, Recent, and the
  `/api/index/meta` bundle) answer under churn at 83 to 101 % of the Python provider’s
  count with zero refusals, at 30k, 50k and 300k files and 1, 5 and 20 appends a second,
  including when the root is already changing before the first image exists.
- `CatalogQuery` is native, a chain of pinned `Flat` pages, and this bead does not touch
  it. At 50k files it answered 8 times in 20 s at 1 append/s (median 1.7 s) and never at
  5 or 20, where Python answered every time.
  `/api/catalog` through `metab --api` still exits with `inventory_version_moved` at 5
  appends/s. Gate 4 says “reads”, so it needs a catalog bead (options under Follow-ups).
- Two smaller shortfalls, both bounded: the first composed read of a 300k root under
  churn is refused once (the build outlasts `RETRY_BUDGET_S`; the asked-again read
  answers), and with four concurrent readers fdu’s median is higher than Python’s (424
  to 478 ms against 148 to 173 ms) because composed reads are serialized and the
  projector lacks Python’s rollup and navigation fast paths; throughput is 83 to 97 %
  and fdu’s p95 is lower (0.77 to 0.83 s against 1.5 to 2.0 s).

## What was settled, with evidence

### 1. What `changes(after)` delivers (`evidence/probe_journal_summary.txt`, `probe_journal_limits.txt`)

- Each commit carries `changes`, the exact entry mutations: one `inserted`, `updated`,
  `removed` or `reclassified` per entry.
  A removed or renamed subtree is one change per entry; a `.gitignore` edit is one
  `reclassified` per entry whose ignored flag flipped (10,000 in one commit, probed).
  fdu’s source states the same contract (`engine_contract.rs`: “Exact retained fact
  mutations in application order”).
- `impact.dirty_paths` is the changed paths plus ancestors, capped at 256 a commit
  (`MAX_DIRTY_PATHS`); past that it is discarded and `all_dirty` set.
  **`changes` stays complete when `all_dirty` is set** (300 and 5,000 files made at
  once: every path present).
  So the patch reads `changes` and `state` transitions, never `dirty_paths`; the
  mutation “patch from dirty_paths” fails the differential.
- State-only commits name paths through transitions (`directory_complete`,
  `directory_incomplete`, `freshness`, `verified`); the first two change
  `children_complete`, which decides `empty`, so transition paths are read again too.
- Commit sequences are dense (one version, one commit).
  A poll blocked on another thread does not delay a `changes(timeout=0)` (150 us).
  A read pinned to a version fdu has left raises `VersionUnavailableError`: fdu holds
  only its tip.
- Change records are not enough to patch from: they carry attributes, not
  classification, rollups or `children_complete`. The entry must be read.
- Reading the dirty entries: `Lookup`, 16 to a native read, pinned with `expected=`, is
  21 to 24 us a path (`evidence/probe_counts_lookup_cost.txt`). `Flat` takes no path
  list (`EntrySelection` is globs, names and extensions), so `Lookup` is the way.

### 2. Can `ImageProjector` take updates?

Yes, by reusing the Python store’s own primitives, `_replace_index_entry` and
`_pop_index_entry`, which already keep the entry map, the file and directory counts, the
children index, and evict cached rollup aggregates for exactly the changed ancestor
chain.
The patch splits each into a `_locked` body so `_ImageStore.patch_image` applies a
whole patch and names the new sequence under one acquisition of the writer lock.

Not reused: `apply_live_entry`, `_store_walker_entry`, `remove`. They recompute
directory totals from children and emit change events.
The image’s directory totals are fdu’s own rollups read at the read’s version;
recomputing them in Python would make a second source for totals that could disagree
with fdu’s native `Lookup` and `Tree` answers in the same read.

### 3. Version accounting

`_HeldImage` holds `since` and `sequence`: every entry in the projector was read at an
fdu version in that range.
The image is one version’s exactly when the two are equal, and only then is it projected
from.

- **Patch** (`_patch_image`): poll the journal from `since`; require the poll’s terminal
  version to be the read’s version V; collect every path named, plus ancestors; read
  each at `expected=V`. An entry the journal does not name is identical at every version
  in the range, and every named one is stored as V’s. Everything that can refuse or
  raise happens before the first mutation, so a patch moves the image whole or not at
  all.
- **Never backward**: an image past V raises `_VersionMovedError`. A pinned read whose
  version is gone therefore still raises `VersionUnavailableError`; it is never answered
  from an image that moved on
  (`test_a_patch_leaves_a_retained_continuation_at_its_own_version`).
- **Continuations** keep their own rows and version in the projector’s page memos; a
  patch does not touch them.
- **Check on every patch**: the projector’s entry, file and directory counts must equal
  fdu’s own at V (`Diagnostics.entries`, the root rollup), which the read already has.
  A mismatch discards the image and builds again.
- **One rule for `empty`**: `_HeldImage.empty` decides a file-less directory’s `empty`
  for a built image and a patched one, from two small sets (symlinks, directories with
  incomplete listings) and a count per ancestor.

### 3b. Found on the way: the first image starved too

Patching alone left a hole: no image can be patched before one exists, and the 4g build
(pinned `Flat` pages) needs one version for 1.1 to 1.7 s at 50k and 11 s at 300k. A root
already changing at 5 appends/s never got its first image (measured: 0 answers, three
refusals per read, `evidence/churn-cold/`).

So `_build_image` now reads in pieces, none pinned: a directory whose rollup fits a
native page is read whole (`Tree`, any depth), a larger one is listed one level and its
children planned the same way, packed to about a page of rows a read.
The pieces span versions; the same patch, from the version the build began at, makes
them one. The invariant above was written for this general case, so there is one
mechanism, not two. The pinned `Flat` read survives only as the oracle `audit_image`
compares against.

### 4. Bounds

| Bound | Value | Set by |
| --- | --- | --- |
| `PATCH_MAX_PATHS` | `NATIVE_MAX_PAGE_ROWS` (4,096) | 86 ms of pinned lookups at the bound; a whole patch is about 50 us a path against 22 us an entry to build, so a patch wins under about 0.4 of the entries (`evidence/probe_patch_cost.txt`) |
| `COMPOSE_WORKERS` | 1 (was 2) | With two, an attempt read its version and then waited behind another’s projection: 23 to 30 of about 170 reads restarted with four readers. With one, 0 (`evidence/churn-v1/` against `evidence/churn/`) |
| `WIDE_LISTING_ATTEMPTS` | 4 | Not measured; a judgment. Only a directory with over 4,096 direct children uses it |
| Memory | one image, held once | The 4g handle kept the entry list beside the projector’s copy. Settled RSS at 50k: 160 MiB against 185 (4g) and 103 (Python). Peak is unchanged or worse: see Risks |
| `max_work` | unchanged | A query below the entry count still answers the typed limit before any image. A patch adds at most `PATCH_MAX_PATHS` lookups whatever `max_work` is |
| Close | one native read | `_ensure_open()` precedes every build read and every 16-lookup chunk |

Not done: the patch’s and the build’s native work is not added to `ReadResult.work` (4g
did not charge image pages either at the base I measured).

### 5. Measurements (`evidence/churn/`, `churn-cold/`, `churn-catalog/`, `churn-v1/`)

One reader cycling the five composed kinds and the root-summary bundle, 20 ms between
reads, 20 s a cell, each cell a fresh process, one trial a cell.

| Files | Appends/s | Python answered | 4g answered / refused | 4i answered / refused | p50 ms Python / 4i | p95 ms Python / 4i | CPU cores Python / 4i |
| ---: | ---: | ---: | --- | --- | --- | --- | --- |
| 30,000 | 1 | 253 | 49 / 0 | 238 / 0 | 38 / 39 | 197 / 212 | 0.72 / 0.73 |
| 30,000 | 5 | 211 | 1 / 4 | 190 / 0 | 71 / 82 | 167 / 196 | 0.75 / 0.78 |
| 30,000 | 20 | 199 | 1 / 5 | 202 / 0 | 81 / 78 | 183 / 181 | 0.76 / 0.77 |
| 50,000 | 1 | 200 | 8 / 1 | 165 / 0 | 52 / 66 | 253 / 292 | 0.78 / 0.82 |
| 50,000 | 5 | 138 | 1 / 4 | 139 / 0 | 121 / 125 | 294 / 271 | 0.83 / 0.81 |
| 50,000 | 20 | 150 | 1 / 4 | 139 / 0 | 119 / 123 | 258 / 307 | 0.81 / 0.83 |
| 50,000, 4 readers | 5 | 190 | 2 / 16 | 158 / 0 | 173 / 478 | 1,512 / 830 | 0.89 / 0.93 |
| 50,000, 4 readers | 20 | 181 | 2 / 16 | 175 / 0 | 148 / 424 | 1,998 / 769 | 0.91 / 0.94 |

The 4g column is from the first campaign (`churn-v1/`), whose Python and patch cells
agree with the second within noise.
In the 4g cells the single answered read is the one that finished before the first
append.

Cold, the root changing before the first composed read (`churn-cold/`):

| Files | Appends/s | Python first read | 4g | 4i first read | 4i steady answered (Python) |
| ---: | ---: | --- | --- | --- | --- |
| 50,000 | 5 | 0.29 s | never, 3 refusals a read | 1.23 s, none refused | 130 (145) |
| 50,000 | 20 | 0.23 s | never | 1.34 s, none refused | 132 (139) |
| 300,000 | 1 | 1.62 s | never | 9.27 s, one refused | 25 (30) |
| 300,000 | 5 | 1.71 s | never | 9.66 s, one refused | 25 (30) |

Through the host, a fresh `metab --api` per route at 50k and 5 appends/s
(`evidence/routes-50k-5hz.txt`): 4g exits 1 with `inventory_version_moved` for
`/api/index/meta`, `/api/tree?depth=0`, `/api/recent`, `/api/rollup` and `/api/catalog`;
4i answers the first four and still fails `/api/catalog`.

fdu coalesces fast appends: 20 appends/s moved its version about 6.5 times a second.

### 6. Correctness

- `FduInventoryHandle.audit_image(queries)` reads the held image’s version whole in
  pinned `Flat` pages and returns both images’ differences and both projections.
- `tests/test_fdu_image_patch.py`: a seeded randomized differential (files made,
  appended, touched, renamed, deleted; folders made, renamed, removed; symlinks;
  `.gitignore` at two levels; kind changes file, folder, symlink; a 300-file burst past
  the dirty-path cap), observed and unobserved, audited after every step for 11 query
  shapes across all five kinds.
  Plus: one append patches exactly 3 paths; past the bound and after a journal reset the
  image is built again; a continuation outlives a patch; an image built while fdu moves
  is patched to one version; a wide folder.
- Soak beyond the test: 720 and 480 patches over 10 seeds, no difference
  (`evidence/soak_differential.json`). Every audit taken after a churn run was
  identical.
- Mutation check (`evidence/mutation_check.txt`): seven deliberate breaks, each failed
  by the differential.
  An eighth (unpinned wide-listing continuation) passes because fdu itself refuses a
  continuation whose version moved; it is not a real mutation.
- Odd names (percent, backslash, non-UTF-8, control characters) patch and audit
  identical (`evidence/probe_odd_names.txt`). Around an unreadable directory, under
  `setpriv`, eight steps audit identical, one by a rebuild (`lookup_unknown`)
  (`evidence/probe_unreadable.txt`).
- `tests/test_image_projector.py` gains the default-lane half: a patched projector
  answers as one that loaded the second image whole.
- Suites: the fdu conformance set, digest differential and the new tests pass (228
  passed, 16 expected failures).
  The fdu-lane product suites: 2,931 passed, 38 failed; the same 38 fail on the
  unmodified base here (`test_checkout_store.py` wants a newer Git than this machine
  has, and one `test_tryscript_blocks.py` case).
  `make verify` and the goldens were not run.

## Failure modes and fallbacks

Every one ends in a rebuild or a restart of the read, never a served image that is not
one version’s. `compositions()` counts each as `image_rebuild_<reason>`.

| Condition | What happens |
| --- | --- |
| Over `PATCH_MAX_PATHS` paths (`too_many_paths`) | Build again |
| Journal no longer reaches `since` (`journal_reset`, `cursor_unknown`) | Build again |
| `Lookup` answers unknown, as under an unreadable directory (`lookup_unknown`) | Build again |
| Path fdu’s journal and entry spell differently, or with no native spelling | Build again |
| Counts disagree with fdu’s after a patch (`count_mismatch`) | Warning logged, build again |
| Discovery not ended (`discovering`) | Build at every version, as 4g did |
| fdu moved during the lookups, or the image is past the read’s version | Read restarts; image unchanged |
| Build spanned versions (`images_across_versions`) | Image kept; read restarts and patches |

## Risks

1. **Everything rests on the journal being exact.** It is fdu’s stated contract and
   every probe agrees, but an fdu bug there would be a wrong image.
   Guards: the count check on each patch, the differential, and `audit_image` for
   diagnosis. Attribute drift with equal counts would not be caught at run time.
2. **Journal retention.** A patch needs the journal to reach back to the held image: 4
   MiB by default, about 3,800 single-file commits, so roughly 10 minutes at fdu’s
   fastest observed rate with no composed read in between.
   After that the next composed read builds once (1.1 s at 50k; one refusal at 300k).
   Not measured end to end.
3. **Peak memory is worse at scale**: 1,008 MiB peak and 666 settled at 300k against
   Python’s 499 and 403, and the 4g cells’ 334 to 449 peak.
   The build holds rows keyed by path beside the converted entries.
   Gate 7 is further away, not closer.
4. **A directory with over 4,096 direct children** still needs fdu to hold a version for
   its listing pages. Tested only with a shrunken page size, not at real width or under
   real churn.
5. **macOS is untested**, including D18’s spelling cases, which is where the
   `path_spelling` fallback would matter.
6. **One trial a cell on a loaded machine.** The direction is unambiguous (0 against
   many refusals); the 83 to 101 % ratios are not tight.
7. **`audit_image` and `ImageAudit` are test and diagnosis surface in `src/`.** About 60
   lines no route calls.
   The alternative was tests reaching into private state.

## Touch points, by function

`providers/python_inventory.py`
- `_replace_index_entry`, `_pop_index_entry`: bodies moved to `_..._locked`.
- `_ImageStore`: `load_image` builds the children index and no longer takes state; new
  `restate`, `patch_image`, `image_snapshot`, `_forget_navigation`.
- `ImageProjector`: holds a sequence, not the image (`load` always loads); new `patch`,
  `restate`, `counts`, `image`.

`providers/fdu_inventory.py`
- New `_HeldImage`, `ImageAudit`, `_adjust`; constants `PATCH_MAX_PATHS`,
  `WIDE_LISTING_ATTEMPTS`; `COMPOSE_WORKERS` 2 to 1.
- `__init__`: `_image` is a `_HeldImage`.
- `_materialize`: rewritten (reuse, patch, build), now takes the entry total, state and
  diagnostics and does the projector load itself.
- New `_patch_image`, `_image_entry`, `_wide_listing`, `_seen_files`, `audit_image`,
  `_audit_image`, `_uses_image`.
- `_build_image`: rewritten to read in pieces.
  **This conflicts with 4g’s close-check changes to the same function**: the pinned
  loop, with those checks, is now `_flat_rows`; the new loop calls `_ensure_open()`
  before every native read.
- `_image_of`: takes `since` and `sequence`, returns the image and its `_HeldImage`.
- `_compose`: passes the new arguments; no separate `load`.
- `_executor_for`: a composed tree’s continuation goes to the read pool.
- `_read_held`: releases the empty image after projecting.
- `read()` and its retry loop: untouched.

Tests and wiring: `tests/test_fdu_image_patch.py` (new, in `FDU_CONFORMANCE` and the
basedpyright exclusion list), `tests/test_image_projector.py` (one test),
`tests/test_fdu_provider.py` (`test_close_ends_an_image_build_at_its_next_page` slows
`Tree` reads instead of `Continue`).

Docs in the patch: `arch-inventory-engine-fdu.md` (Composed Kinds, The Churn Envelope),
the plan’s gate 4, `changelog.d/mb-urh5.md`. Formatted with the pinned flowmark.
Still to do: the engine document’s Measured section memory line, and
`arch-views-models-routes.md` if `audit_image` is ever given a route.

## Follow-ups

- **Catalog under churn** (blocks gate 4). Either answer `CatalogQuery` from the held
  image when the native chain cannot hold a version, which the projector can already do
  but which adds a composed kind where D12 says the list may only shrink; or ask fdu for
  a `Flat` that resumes by key across versions.
  The second also fixes wide directories.
- Give an attempt that just finished a build one more attempt past the deadline, which
  removes the single refusal at 300k. It is a change to `read()`, left alone here.
- Route rollup-only reads through the store’s `_read_rollup_sync`, now that the image
  store has a whole children index: rollup is 12 to 18 ms against Python’s under 1 ms.
- Feed the change poller’s commits into the held image so a long gap needs no journal.
- Charge patch and build work to `ReadResult.work`.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
