# Plan: Simplify the fdu Swap Stack (#682)

**Date:** 2026-11-30

**Status:** Analysis and proposal only.
No branch, pull request, or bead was changed.

**Scope:** The 17 open draft pull requests from #498 to #986 on jlevy/metabrowser, at 4h
`7d8c0b3a8`, measured against their merge base with `main`, `11e0d62e3`. Also the layers
being built above 4h, which have no pull requests yet: 4i, 4j, 4k, 4l, and 4n.

**Method:** Read-only `git` (diff, log, show, archive), `git merge-tree --write-tree`
(writes objects, no refs), and `gh api` GETs.
No Python was run. A `file:line` reference is at 4h unless it names another revision.
Per-layer figures are `git diff --numstat` between consecutive layer heads.
Figures marked *est.* come from counting the functions, constants, and test cases
involved, not from a build.

Inputs: `AGENTS.md`, `docs/development.md` (Compatibility and Legacy Code, Correct by
Construction, Documentation, Pull Requests), the fdu audit (`~/fdu-audit/AUDIT.md`), its
review (`~/fdu-audit-review/REVIEW.md`), and the performance report
(`~/fdu-perf/REPORT.md`).

## Answer

**Why the stack became complex.** The first three causes below, in order of size,
account for about 22k of its 38.1k inserted lines.
The fourth explains why they piled up:

1. **Records and a spike in the tree: about 14k.** The spike under `explorations/` is
   12.8k lines: 5.1k of evidence JSON, a 1.9k-line prototype adapter, 3.4k of harness,
   and 1.6k of research inputs.
   It sits at the bottom, in #498, so every layer above depends on it.
   Its headline conclusion, that fdu “cannot yet answer five of the nine query kinds
   natively”, is the false premise the audit refutes.
2. **Composition: 1.1k direct, and the cause of about 3.5k of coping code.** On
   2026-11-30, 4g amended D12 so that the adapter copies fdu’s whole index into a Python
   image, using pinned 4,096-row pages, and runs the Python engine over the copy for
   five kinds. Under churn those reads fail: at 50k files and 5 appends a second, every
   composed route answered 503. The adapter’s 5 s retry loop, its three worker pools,
   the host’s 503 vocabulary, and the browser’s retry machine (4c) all exist to absorb
   those failures. So does 4i’s incremental image, a further 2.5k lines that have no pull
   request yet.
3. **Policy beyond the decisions: about 3.3k.** 4a grew D14 as decided ("reopens it up
   to a cap … past the cap leaves the root failed") into episodes, healthy windows, an
   episode-per-window cap, a re-probe schedule, and a scaled open bound.
   No provider has failed outside fault injection, and the Python provider never raises
   `ProviderFailureError`. Separately, 4d built a flag, variable, `config.yml`, doctor,
   and app-contract surface for a selection whose only valid value was `python`.
4. **Stack shape: about 9.1k of fixes added as layers.** Review fixes were added as new
   top layers (4a to 4e, 24% of the stack) instead of commits on the pull requests they
   fix. This leaves #519 and #520 knowingly defective, so the whole chain must merge
   together. Native work is also additive: 4l and 4n add 670 lines of native reads while
   keeping every composed path as a fallback.

**What to do.** Re-cut the work into four short tracks off `main`:

- **W:** the Python watcher fix, alone.
- **R:** the records, trimmed.
- **N:** the provider-neutral groundwork, keeping the 8 reviewed pull requests and
  fixing 2 of them in place.
- **F:** a native-first fdu adapter that answers a kind natively or with a typed
  unsupported result, never composed.
  This is D12 as #507 originally decided it.

Close 8 pull requests (#975, #976, #981 to #986), with a tag at each head so nothing is
lost, and open 7 new ones.
No branch with an open pull request is force-pushed.

The end state, with `recent` and symlink-free filtered trees native on fdu 0.6.0, is
about **21k lines**, against 40.6k at the 4n tip.
Coping and speculative code falls from about 7.5k lines to about 1k.

**Decisions the owner needs to make:**

1. Native or typed unsupported for fdu, with no composition.
2. A failed root stays failed until it is replaced or the server restarts.
   Drop the re-probe schedule.
3. Select a provider by flag or variable only.
   Add `config.yml` with the macOS app’s preference (`mb-e9uw`).
4. Cite the spike’s code and evidence by a pinned commit, not in the tree.
5. The browser asks again once, then shows the 503’s sentence.

## 1. The Stack Today

| Layer | PR | +ins / −del | What it is | Verdict |
| --- | --- | ---: | --- | --- |
| Base | #498 | +14,116 / −39 | Research brief (1,086), 2026-11-17 review (144), plan (+138), spike (12.8k) | Keep; trim the spike |
| 1a | #501 | +228 / −45 | Tests select the provider from the environment | Lasting, neutral |
| 1b | #502 | +981 / −191 | `seams.py`, the perturbing test provider, faults | Lasting, neutral |
| 1c | #503 | +1,015 / −39 | Discovery signal, `bench_engine.py`, `inventory_digest.py` | Lasting, neutral |
| 2a | #507 | +176 / −26 | Decisions D1 to D22 | Lasting; its D12 and D14 are the target design |
| 2b | #508 | +999 / −195 | Conformance asserts semantics and bounds | Lasting, neutral |
| 3a | #518 | +504 / −80 | Refresh reads its own writes; reconciling publishes with data | Lasting, neutral |
| 3b | #519 | +571 / −52 | Supervisor replaces a failed handle | Lasting core; has S1, S3, S5, S8, S9 |
| 3c | #520 | +704 / −15 | One retryable outcome for a moved version | Lasting core; has S4, S6; main answers 500 |
| 4a | #975 | +2,939 / −367 | Recovery budget, episodes, re-probes | ~40% correctness, ~60% speculative policy |
| 4b | #976 | +652 / −192 | Typed outcome for every inventory error | Lasting, smaller |
| 4c | #981 | +2,696 / −25 | Browser retry machine | Mostly churn coping |
| 4d | #982 | +2,196 / −340 | Provider selection, with `python` the only value | Speculative until fdu ships |
| 4e | #983 | +647 / −79 | 2026-11-30 review record, document refresh | Records |
| 4f | #984 | +2,519 / −402 | Neutral lane, typed watch vocabulary, catalog assembly | Lasting, neutral |
| 4g | #985 | +7,012 / −192 | fdu adapter, composition, fdu lane | Re-cut native-first |
| 4h | #986 | +1,124 / −70 | Python watcher and unreadable directories | Standalone bug fix plus fdu test rows |
| 4i | none | +2,476 / −223 | Patch the image from fdu’s journal | Drop, as the audit says |
| 4j | none | +426 / −12 | `vendor/fdu` submodule | Keep as F0 |
| 4k | none | +554 / −457 | Audit records, composition stated as a bridge | Records, plus engine document |
| 4l, 4n | none | +1,373, +694 | Native `recent` and native filtered tree | Fold into F3 |

By area, 4h against the merge base: tests +14,167 (76 files), explorations +12,801 (25),
src +6,701 (32), docs +3,156 (22), and other +1,319. The ratio of tests to source code
is highest exactly where the coping code is:

| Concern | Source | Tests | Ratio |
| --- | ---: | ---: | ---: |
| Browser retry | 427 | 2,183 | 5.1× |
| Typed outcomes | 170 | 912 | 5.4× |
| Selection (4d) | ~880 | ~1,070 | 1.2× |

## 2. Root Causes, With Evidence

### RC1. Composition answers five kinds from a copy of the whole index

- **Design.** `providers/fdu_inventory.py:14-26`:
  - Five kinds “fdu has no projection for” are composed.
  - A read of one “materializes every entry of its exact native version as one image
    (`Flat` pages of full rows, each read with `expected=` that version)”.
  - `_build_image` (`:1824-1865`) makes `ceil(entries / 4096)` pinned reads.
    Any moved version ends the image (`_VersionMovedError`).
- **Origin.**
  - D12 as #507 recorded it (`arch-inventory-provider.md:532` at 2a): “a kind fdu cannot
    answer returns a typed unsupported result … fallbacks live in a harness outside
    `src/`”.
  - Commit `c9b6e8f8d` (4g) amended it to composition in `src/`
    (`arch-inventory-provider.md:788`).
  - Commit `b774d6e91` exported `ImageProjector` from the Python provider
    (`python_inventory.py:4608-4827`).
- **It fails under churn by construction.**
  - `arch-inventory-engine-fdu.md:87-113`: at 50,000 files and 1 append a second, 4 of 8
    composed reads answered.
    At 5 appends a second, none did, and every composed route returned 503. At 300,000
    files, none answered even at 1 append a second.
  - “The Python provider answered every route in every row.”
  - The retry constants say no budget fixes it (`fdu_inventory.py:161-171`): “at 15 a
    second none did, since an image takes longer than a version lives, and no budget
    would help.”
- **It drags in coping code:**
  - The retry loop (`:1065-1109`).
  - Three pools, read, chain, and compose (`:172-183`). A plain read waited 5.2 s behind
    retrying catalogs, so the pools were split.
  - The rule that an unpinned first read is not retried, because the adapter already
    spent 5 s on it. This is `tree_page_assembly.py:45-50` and `:166, 294, 360, 382`,
    commit `577c34f23`.
  - 4i’s journal-patched image.
- **It proves nothing about fdu.** A composed answer is the Python engine over fdu’s
  rows, so the fdu lane and the digest differential compare Python with Python for five
  of nine kinds. This is the audit’s “Where Earlier Work Went Wrong”, item 3, and the
  review calls it “the strongest point in the section”.
  The Python provider already is the oracle each native kind must match.
- **Composition persists in the native layers.**
  - At 4n, `COMPOSED_QUERY_TYPES` still lists all five kinds
    (`python_inventory.py:4632-4638` at `28b3b7a44`).
  - Native `recent` and native filtered trees are added beside composition
    (`fdu_inventory.py` 2,290 → 2,965 lines).
  - The composed path is removed only in a planned 4r, which waits on every upstream
    correctness item, U4 included.
    The review shows U4 is the nearest thing to a substantial fdu feature.

### RC2. Coping with composed-read failures

`VersionUnavailableError` exists on `main`. The stack made it frequent:

- **The Python provider almost never raises it.** It retains every multi-page answer at
  its version and serves continuations from that memo (`python_inventory.py:1722-1760`).
  It raises the error only when a memo is evicted (`_PAGE_MEMO_CAPACITY = 64`, `:200`)
  or when a pin misses.
- **fdu raises it whenever a pinned page meets a moved tip.** fdu keeps only the tip.
  That covers every composed read, catalog chains, directory pages past 4,096 rows, the
  `empty` probe (`:1417-1470`), and the issues read (`ISSUE_READ_ATTEMPTS`, `:191`).
- **4b and 4c then grew three responses:**
  - A three-outcome vocabulary (`inventory_moved.py`).
  - A 2,183-line test suite for a browser retry machine (`static/inventory-retry.js`,
    333 lines, loaded on demand through `plugin-sdk.js:1757-1765`).
  - Retry constants that their own comments call “Not measured”
    (`inventory_moved.py:67-76`; `inventory-retry.js:34-51`, 5 attempts and a 30 s
    maximum wait). AGENTS.md asks to measure before bounding.
- **Native single reads cannot raise it.** One `read()` runs under one guard at one
  version (review, Claim 4, `read.rs:33`, `read.rs:41-48`). Only multi-page `directory`
  and `catalog` reads can, until fdu has position-resumable continuations (U9 and D13).
  Two reads stay double on 0.6.0: `empty` for a file-less folder, until U8, and `recent`
  with ignored files, until U1.

**What lasts:** `main`’s current answer to a `VersionUnavailableError` that escapes a
route is a 500 (`server.py:6225-6233` on `main`, with no handler).
A typed 503 for every `InventoryContractError` (`server.py:6266-6306` at 4h) is a real
fix for any provider, and so are S4 and S6 in the review.
The size is what is excessive.

### RC3. Policy beyond what was decided

- **Recovery.**
  - D14 at #507 (`arch-inventory-provider.md:534` at 2a): “closes the failed handle with
    a bounded wait, reopens it up to a cap, publishes a host reset, and past the cap
    leaves the root failed.”
  - 3b implemented it in about 215 lines.
  - Review finding S1 showed that its cap counted only consecutive failed opens: a
    handle that failed 20 ms after each open was reopened 170 times in 5 s
    (`review-2026-11-30-fdu-integration.md:268`).
  - The minimal fix is D14’s own cap, counted per root.
    4a instead added `RECOVERY_HEALTHY_S`, episodes, `RECOVERY_EPISODES_PER_WINDOW`, a
    re-probe schedule of 60, 300, and 900 s, and `RECOVERY_OPEN_TIMEOUT_FACTOR`
    (`coordinator.py:131-169`, `:1399-1420`, `:1522-1583`), with 8 tests of that policy
    (about 300 lines,
    `test_inventory_recovery.py:343, 377, 404, 978, 1014, 1041, 1074, 1156`).
  - Only fdu raises `ProviderFailureError` (`fdu_inventory.py:376, 384, 661, 671, 673`).
    The Python provider never does.
    No failure has been observed outside fault injection, so the policy tunes a failure
    pattern no one has measured.
  - About 40% of 4a fixes real defects and stays: S3 (a reopen with no bound), S5 (a
    panic on the read path), S8, S9, and never starting a command on a failed handle.
- **Selection.**
  - At 4d (`e59f19cf4`), `selection.py:80-87` defines `InventoryProvider` with one
    member, `PYTHON`.
  - The layer adds 2,196 lines for that one value:
    - a flag, a variable, and a `config.yml` setting, with its schema and conformance
      JSON;
    - a doctor check, macOS app tests, and an app-contract golden;
    - 404 lines of golden for `cli-api-provider-python`.
  - The review proposed it as the surface for a later `auto` fallback
    (`review-2026-11-30-fdu-integration.md:280-317`). That is generality for a consumer
    that does not exist yet.

### RC4. Stack shape

- **One chain of 17 pull requests on a records pull request.**
  - #498 cannot merge until the spike question is settled, so #501 to #986 cannot
    either.
  - The independent work is stuck behind it: a user-visible watcher bug (4h), the typed
    503 that replaces a 500, and the neutral lane.
- **Review fixes as layers.**
  - “Their findings are applied by follow-up pull requests 4a to 4e on that stack”
    (`review-2026-11-30-fdu-integration.md:7-10`).
  - #519 and #520 are therefore knowingly defective on their own.
    Fixing in place needs a merge up through every layer above, so each review round
    made the stack taller instead.
- **Additive native work.** 4l and 4n keep composition as the fallback: “each native
  kind is checked against the composed answer it replaces” (audit, Metabrowser Change
  List). The composed answer is the Python engine’s own, so the Python provider gives the
  same check without the scaffold.
- **Sequencing.** The adapter was built before fdu’s contract was settled (audit item
  5). The false premise (audit item 1) then made composition look necessary.

## 3. Module Verdicts

The classes in the Class column:

- **C (composition only):** remove now.
- **N (native removes):** shrinks as fdu reads become single-shot or resumable.
- **L (lasting):** stays, though perhaps smaller.
- **S (speculative):** remove now, and add back with its first consumer.

| Module (layers) | Lines | Why it exists | Class | Action |
| --- | ---: | --- | --- | --- |
| Composition in `fdu_inventory.py` (4g): `_materialize`, `_build_image`, `_image_of`, `_compose` (`:1797-1960`), projector state, compose pool, retry loop and `RETRY_*`, `_VersionMovedError`, `_Attempt` | ~340 *est.* | RC1 | C | Delete; answer a typed unsupported result for kinds not yet native |
| `ImageProjector`, `_ImageStore`, `ProjectorImage`, `COMPOSED_QUERY_TYPES` (`python_inventory.py:4608-4827`, 4g) | 220 | RC1 | C | Delete; add a test that `fdu_inventory.py` does not import `python_inventory.py`, the audit’s construction |
| `tests/test_image_projector.py` (4g) | 390 | RC1 | C | Delete |
| Composition and retry tests in `test_fdu_provider.py` (`:634, 666, 705, 746`) | ~150 | RC1 | C | Delete |
| `tree_page_assembly.py` pinned-first-read rule (4g, `577c34f23`) | 12 | The adapter’s 5 s budget | C | Delete; a native first read cannot move |
| Assembly retries, `_MAX_ASSEMBLY_ATTEMPTS = 3` (`tree_page_assembly.py:50`, on `main`) | on main | Multi-page reads under churn | N | Keep until U9 and D13, then resume by position |
| Catalog page assembly (`tree_page_assembly.py:307-398`, 4f) | 97 | Providers page by their own bound (fdu 4,096) | L | Keep |
| Grouped-tree assembly and filtered-tree page memos (on `main`) | ~300 *est.* | Paging that bounds nothing; D7 open | S | Decide D7 now and delete (N3) |
| `inventory_moved.py` (3c, 4b) | 170 | Typed 503 instead of a 500 | L | Keep, about 110 lines; drop the re-probe plumbing (`reprobe_in_s`) |
| Typed-outcome tests and goldens (`test_inventory_moved.py` 493, `cli-api-inventory-moved.txt` 266, `test_cli_inventory_moved_golden.py` 153) | 912 | Pins the outcomes | L | Keep about 400: one case per outcome, one golden |
| `static/inventory-retry.js` and glue (4c) | 427 | RC2 | N | Replace with about 40 lines in `fetchInventory`: one retry after `Retry-After` of 5 s or less, otherwise the body’s `error` sentence |
| Retry tests (`tests/dom/inventory-retry-session.js` 866, `cli-ui-inventory-retry.tryscript.md` 765, `inventory-retry-chrome.mjs` 216, and two Python wrappers 336) | 2,183 | RC2 | N | Replace with one DOM behavior test of about 100 lines |
| Coordinator supervisor, D14 (3b) | ~215 | A native panic or poisoned root | L | Keep, with the cap counted per root |
| Coordinator recovery policy (4a): episodes, healthy window, re-probe, open-bound factor, outage reporting | ~670 net src, ~1,150 tests | RC3 | S | Keep S3, S5, S8, S9 and the failed handle (~250 src, ~550 tests); drop the rest |
| `events_route.py` (3c to 4h, +419 / −166) | 253 net | Outage progress, watch vocabulary, observer, capabilities | L | Keep about 150 net: failed state visible, no re-probe hint |
| `selection.py` and surface (4d) | ~2,200 | RC3 | S | Re-add in F2 with fdu: flag and variable, availability with install step, one doctor line (~650) |
| `seams.py` (1b) | 92 | Tests hold any provider through the contract | L | Keep |
| `perturbed_provider.py` (1b to 4f) | 723 | The neutral lane’s engine and fault injection | L | Keep; drop filtered and grouped page cutting with D7 |
| `test_perturbed_provider.py` | 665 | Checks the wrapper’s sequence mapping | L | Keep |
| Neutral lane: `neutral_provider.py`, `provider_lane.py`, `make test-neutral`, CI job (4f) | ~400 | Proves the host relies on the contract, not one provider’s habits; found the defects 3a fixes | L | Keep (N2) |
| Typed watch vocabulary, observer conformance (4f) | in 4f | The contract forbade host string comparisons (`mb-mjfu`) | L | Keep (N2) |
| fdu lane, digest differential, `fdu_digest_corpora.py`, CI job (4g) | ~700 | Judges fdu against the Python oracle | L | Keep (F3); with composition gone it judges fdu |
| `provider_differences.py` (4g) | 215 + 108 | A strict list that can only shrink | L | Keep (F3); it lists each typed-unsupported kind with its upstream item |
| fdu adapter native core: entry, directory, catalog, diagnostics, changes, refresh, prioritize, close, ledger, classification profile | ~1,900 | The translation table | L | Keep (F3) |
| Native `recent` and filtered tree (4l, 4n) | +670 src, +830 tests | Native answers on 0.6.0 | L | Fold into F3 |
| `watch_backends.py` (4h) | +331 / −25 | One unreadable directory stops all live updates (Python, on `main`) | L | Ship alone (W) |
| `contract.py` (+151 / −15) | 136 net | Decisions, watch words, conformance | L | Keep; add a typed unsupported result (~30); remove D7 paging fields |

## 4. Deletions: Now, and Once Native Reads Land

### Now, on fdu 0.6.0, with no upstream change

| Delete | Lines | Replaced by |
| --- | ---: | --- |
| Composition, `ImageProjector`, their tests, the adapter retry loop, two of three pools | ~1,100 | A typed unsupported result per kind (~30 source, ~80 tests) |
| 4i, the journal-patched image | 2,476 (never PR’d) | Nothing |
| Browser retry machine and its tests | ~2,600 | One retry and the sentence (~140) |
| Recovery policy beyond D14 | ~1,700 | The cap per root (in #519) |
| Typed-outcome excess | ~570 |  |
| Selection surface beyond flag, variable, and fdu availability | ~1,550 | F2 |
| D7: filtered and grouped paging, grouped assembly, `grouped_tree_admission` | ~450 *est.* (on `main`) | Complete-or-limit reads |
| Spike code, evidence, and research inputs | ~12,000 | A pinned-commit reference |
| Pinned-first-read rule | 12 |  |

Under fdu, these kinds answer the typed unsupported result until upstream lands, each
listed in `provider_differences.py`:

- `navigation`: the extension lists need U4.
- `rollup`: needs U4, U6, U10, and a decision about the node budget.
- `grouped_tree`: type groups need U2; symlinks need U3.
- `filtered_tree` with a filter that admits symlinks, `include_ignored=0` alone among
  them: needs U3.

This is honest where composition was not.
A green fdu lane then says something about fdu.

### Once native reads land, item by item

| fdu change | Deletes in Metabrowser |
| --- | --- |
| U1 (one selection, rows with `portable_path`) | The second pinned read in `recent` with ignored files; native-path remapping in report rows |
| U2, U3 | Typed unsupported for grouped trees and symlink-admitting filters |
| U4, U6, U10, plus a decision on the rollup budget | Typed unsupported for `navigation` and `rollup` |
| U8 (leaf counts in the rollup summary) | The `empty` probe (`_probe_empty`, `EMPTY_PROBE_*`, ~100 lines) and its two-read case |
| U9 and D13 (resumable continuations) | The assembly restart loops become resume-and-reconcile; `inventory_version_moved` then arises only from an explicit pin or a Python memo eviction |
| Every kind native | The typed unsupported result itself, and D12’s “experimental until every kind is native” gate |
| U5, U7, and a fix for the work ceiling | Nothing to delete. These gate any default flip: reads walk under fdu’s index lock (6.8 s at 301k entries) and answer `limit` past 333k to 500k entries (review, Claim 2) |

## 5. What Merges Without fdu, and the Split

Independent of fdu, with evidence:

- **4h’s Python watcher fix.**
  - `git merge-tree` of 4h’s two commits onto `origin/main` applies `watch_backends.py`
    and `tests/test_browser_watch_backends.py` cleanly.
  - `python_inventory.py`, `events_route.py`, and nine stack-only test and document
    files conflict. Of these, only the `permission` issues and the capabilities reason
    are needed; `IssueCode.PERMISSION` is already on `main`.
  - The fix addresses a `main` bug: “One directory the server could not read refused the
    Python provider’s recursive native watch … no change anywhere in the root was
    delivered again” (`a233f1aa7`).
- **The groundwork, #501 to #518.** Neutral code and tests.
  #507’s D12 and D14 are the target design, unchanged.
- **#519 and #520, fixed in place.** Neutral host code that turns failures into typed
  answers. 3c also fixes `main`’s 500.
- **4f’s neutral lane, watch vocabulary, observer conformance, and catalog assembly.**
  Needs only 1a’s environment selection, after its `selection.py` imports are replaced
  by `factory.py`’s.
- **D7.** A deletion of `main` code.
  The review agrees “D7 can be decided alone”.
- **Records:** the trimmed #498, then the 2026-11-30 reviews and audit.

Dependent on fdu: 4d’s selection (its consumer is fdu), the adapter, the lanes, and
`vendor/fdu`.

### The tracks

```
main
 ├─ W   Python watcher (new, from main)                         no dependencies
 ├─ #498 records, trimmed ─┬─ R2 2026-11-30 records (new)        needs #498
 │                         └─ #501 → #502 → #503 → #507 → #508 → #518 → #519′ → #520′
 │                                                                   (kept stack)
 ├─ N3  D7: trees are complete-or-limit (new)                   after #520′
 ├─ N2  neutral lane, watch words, catalog assembly (new)        after #520′, ideally N3
 └─ F0 vendor/fdu → F2 selection → F3 native-first adapter       after N2 and #520′
        → F4… one layer per upstream fdu change                  (formal stack)
```

A prime (′) marks a kept pull request with commits added in place.
W, R2, and the N track are independent of one another.
A conflict between them is resolved when the later one merges `main`.

## 6. The `explorations/` Spike

**Rules that apply:**

- `explorations/README.md`: “An exploration answers a question once”, and “Nothing here
  runs in CI”.
- The durable-storage rule (`explorations/performance-loop/README.md`, Durable Storage,
  checked by `tests/test_experiment_storage.py` for performance-loop records): evidence
  a record cites is committed beside it.
  Its stated reason is that transient locations are emptied on restart.
- `docs/development.md`, Pull Requests: cite preserved code “by its commit, never by the
  pull request’s state”, or keep a tag.
- Precedent: the earlier frozen spike, `explorations/fdu-inventory-adapter`, is on
  `main` at 2,403 lines in all.
  This one is 5.3 times that.

**What depends on it:**

- No code or test reads it.
- Two constants cite its README: `RECONCILING_HOLD_S` and `RECOVERY_OPEN_TIMEOUT_S`
  (`coordinator.py:90-96, 120-132`, section Engine Floor).
- Three documents cite it: the research brief (4 links), the plan (2), and the
  2026-11-17 review (1).
- `pyproject.toml` excludes it from type checking.

**Decision: reference, and keep the record.** In #498, add one commit that:

1. Keeps `README.md` (788 lines; the measurements the two constants cite) and adds a
   dated addendum, about 30 lines.
   The addendum says that the five-kinds conclusion was refuted on 2026-11-30, that
   `ReportProjection` answers them, and where the records are, once R2 lands.
2. Deletes `adapter.py`, the harness scripts, `research-inputs/`, and `evidence/` (about
   12,000 lines). The README’s Reproduce section names the commit that holds them.
   Today that is #498’s head, `85af074b3`; tag it
   `record/fdu-provider-spike-2026-11-17`.
3. Drops the spike from the pyright exclude in `pyproject.toml`, and updates its row in
   `explorations/README.md`.

A pushed tag is not a transient location, so the durable-storage rule’s reason does not
apply. The prototype adapter is the composition design in miniature: shipping it in the
tree invites reuse of the wrong design.
If the maintainer wants the evidence in the tree regardless, keep `evidence/` (5,065
lines of JSON, unreviewed) and still drop the code.

## 7. The End State

### Contract, for a provider whose reads are single-shot at one version

- **`read(ReadRequest{queries, at_version?})` →
  `ReadResult{version, state, projections}`.**
  - One provider read at one version.
    For fdu, all projections go in one `read()`, up to `MAX_READ_PROJECTIONS`.
  - `at_version` is an optimistic check that raises `VersionUnavailableError`. It is not
    a lease.
- **Single-shot kinds:** `entry`, `filtered_tree`, `grouped_tree`, `rollup`,
  `navigation`, `recent`, and `diagnostics`.
  - Each is complete-or-limit (`QueryLimitProjection`), or typed unsupported while the
    provider is experimental.
    They never page (D7).
  - They cannot observe two versions, so they never raise `VersionUnavailableError`.
- **Paged kinds:** `directory` and `catalog` carry a page and a continuation.
  - Until U9, a continuation is pinned to its version.
  - After U9, it resumes by position and reports the version it read, and the host
    re-reads what the journal names dirty (D13).
- **Other operations:** `changes(after)`, `refresh`, `prioritize`, and `close`, as
  today.
- **Errors:**
  - `VersionUnavailableError`: an explicit pin, or a paged continuation.
  - `ProviderFailureError`: a native panic or a poisoned root.
  - `QueryWorkLimitError` and `InventoryClosedError`.

### Host recovery and retry surface

- **Assembly.** Directory and catalog reads use at most 3 attempts on a moved version
  (`main` today), and resume after U9. Nothing else retries in the host.

- **Answers.** One handler maps `InventoryContractError` to a 503 with
  `{error, code, retry_after_s}`:

| Code | Retry hint |
| --- | --- |
| `inventory_version_moved` | 1 s |
| `inventory_provider_failed` | 1 s |
| `inventory_unavailable` | none |
| `inventory_unsupported` | none |

`QueryWorkLimitError` keeps `inventory_query_limit`. SSE sends `fs.resync_required` with
the code, as 3c does.

- **Recovery, D14 as decided.**
  1. Detach the handle when its failure is reported.
  2. Bound the drain and the close, `RECOVERY_DRAIN_TIMEOUT_S` and
     `RECOVERY_CLOSE_TIMEOUT_S`.
  3. Reopen at most `len(RECOVERY_ATTEMPT_DELAYS_S)` times per root, each open bounded
     by `RECOVERY_OPEN_TIMEOUT_S`, publishing a host reset each time.
  4. Then fail the root. The failure is visible in progress and meta with a
     `provider_failure` issue, and carries no retry hint, until the root is replaced or
     the server restarts.

  No call waits on recovery.

- **Browser.** `fetchInventory` asks once more after `Retry-After` when the wait is 5 s
  or less. Otherwise it shows the body’s `error` sentence.

### The adapter

- It is a translation table, as the audit’s Target Architecture describes.
  Each request makes one `read()`.
- It uses one worker pool and holds no retry loop.
- It holds only the native handle, the continuation ledger, and at most a memo of an
  answer keyed by fdu version.
- A test asserts that it does not import the Python provider.

### Line count against today

| Area | 4h today | 4n tip | Plan, fdu 0.6.0 *est.* | Plan, all kinds native *est.* |
| --- | ---: | ---: | ---: | ---: |
| src | 6,701 | 7,554 | ~4,800 | ~5,300 |
| tests | 14,167 | 15,015 | ~10,700 | ~11,400 |
| explorations | 12,801 | 12,801 | ~830 | ~830 |
| docs | 3,156 | 3,904 | ~3,450 | ~3,550 |
| other (devtools, CI, Makefile, changelog, locks) | 1,319 | 1,363 | ~1,450 | ~1,450 |
| **Total inserted** | **38,144** | **40,637** | **~21,200** | **~22,500** |

What the src estimate assumes:

- The adapter is about 2,600 lines in F3 and about 3,000 with every kind native,
  measured from 4n’s 2,965 lines less about 340 lines of composition and retry.
- The coordinator grows by about 680 lines over `main` instead of 1,103.
- Selection is about 200 lines instead of 550.
- `inventory_moved.py` is about 110 lines.
- The browser retry is about 40 lines instead of 427.
- D7 removes about 300 lines of source code from `main`.

The adapter stays the largest single file because nine kinds are honestly translated.
What goes is the machinery around it.

## 8. Restructuring Plan

**Rules for every step:**

- Run `tbd policy show` first.
  The project grants `github-workflows`, `github-editing`, `github-stacked-prs`, and
  `subagents`, and sets `github-merge` to autonomous.
- Never force-push a branch with an open pull request.
  Add commits, merge `main` or the layer below with merge commits, or open a new pull
  request that supersedes.
- Before closing a pull request, push a tag `archive/fdu-swap/<layer>` at its head.
  Then comment “Superseded by #N; head preserved at tag …” and cite the commit, as
  `docs/development.md` requires.
- Create stacks with `tbd shortcut stacked-prs`, and pull requests with
  `tbd shortcut create-or-update-pr-simple`.
- Merge by `main`’s state, as AGENTS.md’s Git section requires.
  Never arm auto-merge.
- Each pull request carries the changelog fragments of the beads it closes, as
  `changelog.d/<bead>.md`, and never edits `CHANGELOG.md`. A superseded pull request’s
  user-visible bullets move into the surviving fragment, and its own fragment is never
  merged.
- Keep Linear current: each bead sits under the fdu-swap epic, each pull request is
  recorded on the epic, and the epic stays `in_progress`.
- `make verify` passes before each handoff.

### Step 0. Freeze and archive (no code)

- Tag the heads of #498 to #986 and of 4i, 4j, 4k, 4l, and 4n.
- Stop work on 4i (drop it) and on 4l and 4n above 4h. Their code moves to F3 unchanged.
- Move the 4h review-blocker fixes to W’s branch.
  If any are already pushed to #986, cherry-pick them.
- Open beads:
  - one for W, reusing `mb-k5o7`’s Python half;
  - one for N3 (D7);
  - one for the #519 and #520 amendments, or reuse `mb-quis` and `mb-e19z`;
  - one for F3’s re-cut, reusing `mb-urh5`.
- Record the five owner decisions on the epic.

### Step 1. W: the Python watcher, alone (new)

- **Branch:** from `main`.
- **Take from 4h:**
  - `watch_backends.py` and its test, which apply cleanly;
  - `tests/mode_denials.py`;
  - the `permission` issues in `python_inventory.py`;
  - the Python cases from `test_python_inventory_provider.py`;
  - the `events.stream: off` reason in `api_capabilities`, written against `main`’s
    watch fields, since `IndexObserver` is 4g’s;
  - `docs/realtime-debugging.md` and `arch-inventory-engine-python.md`.
- **Fragment:** `changelog.d/mb-k5o7.md`, Python bullets only.
- **Size:** about +800 / −60.
- **#986:** close once W merges.
  Its fdu half (the fdu golden rows, the `provider_differences` entry `mb-tp2a`, and the
  `test_fdu_provider.py` cases) moves to F3.

### Step 2. #498: keep, trim, merge

- **Add commit 1:** the spike trim (Section 6), −12k.
- **Add commit 2:** a dated addendum to `research-2026-11-17-fdu-backend-revisited.md`,
  taking the research part of 4k. It corrects the “three of nine” table in prose and
  links nothing that has not landed.
- **Then:** merge `main` in, pass CI, and merge.
- **#501:** retarget it to `main`. Its diff then shows only 1a.

### Step 3. R2 and the kept groundwork

- **R2 (new, off `main`):** records only.
  - `review-2026-11-30-fdu-integration.md`, from 4e.
  - The audit and its review as review records, from 4k.
  - A short section on the performance report’s findings, as a record that cites it by
    its measurements, never by a local path.
  - The audit and its review cite local working directories (`~/...`). Strip those
    paths, which `devtools/public_hygiene.py` rejects.
  - Plan updates, stating the four tracks.
  - No changelog fragment.
- **#501, #502, #503, #507, #508, #518:** keep.
  Merge each in order, bottom up, merging `main` into each first.
  `gh stack merge` lands every layer below its target, so each must qualify.
  #503 carries `mb-yp2j.md`.

### Step 4. #519 and #520: keep, fix in place, merge

**#519:** add a commit implementing D14 as #507 decided it.
It absorbs 4a’s correctness half from `77abd61df` and `df98b817c`:

- a reopen cap counted per root, which fixes S1;
- a bounded open that holds no lock (S3);
- a panic on the read path starts recovery (S5);
- the comment fix (S8);
- `close()` joins abandoned closes (S9);
- no command starts on a failed handle.

Leave out episodes, the healthy window, re-probes, and the open-bound factor.
Size: about +250 source, +550 tests.
Fold `mb-kd8g`’s user-visible bullet into `mb-quis.md`.

**#520:** merge #519 in, then add a commit with:

- one handler for every `InventoryContractError` (4b’s `8e908a8cb`, minus
  `reprobe_in_s`);
- S4 (a read past the drain answers `inventory_provider_failed`);
- S6 (a moved version on the bus resyncs and does not crash the relay);
- a failed root answers `inventory_unavailable` with no hint;
- the browser half, in the same pull request because it is the same internal contract:
  `fetchInventory`’s one retry and `failTree` showing the body’s sentence, with one DOM
  behavior test and the existing golden extended.

Size: about +200 source, +450 tests.
Fold `mb-q08k` and `mb-y95s` into `mb-e19z.md`.

**Merge** #519, then #520.

**Close:**

- #975: superseded by #519’s commit; its policy half is dropped by decision 2.
- #976 and #981: superseded by #520’s commit.

### Step 5. N3, then N2 (new, off `main`)

**N3, D7: filtered and grouped trees are complete-or-limit.** Delete:

- `_FilteredTreePageMemo` (`python_inventory.py:454`);
- `assemble_grouped_tree` and the paging of `assemble_tree_pages` for filtered trees;
- `grouped_tree_admission` (`runtime.py:90`);
- the contract’s continuation fields for those kinds;
- their conformance cases and perturbation.

Update D7 to Decided.
The user-visible effect is none: a filtered tree can no longer answer
`inventory_version_moved`. Size: about −450 / +60. No fragment, or a one-line one if a
reviewer sees a change.

**N2: re-cut #984.** Cherry-pick its four commits (`caef8abed`, `39945f893`,
`97bf3e9a0`, `772306ed0`) onto `main` after N3:

- Replace `selection.py` imports with `factory.py`’s `InventoryProvider` and
  `resolve_inventory_provider` from 1a. `devtools/` and `tests/provider_lane.py` read
  the environment variable through 1a’s path.
- Drop filtered and grouped page cutting from `perturbed_provider.py`.
- Resolve conflicts in 10 files.
  `git merge-tree` of 4f onto 3c lists them: `arch-inventory-provider.md`,
  `events_route.py`, `inventory_moved.py`, `conftest.py`, `cli-api-inventory-moved.txt`,
  `inventory_harness.py`, `perturbed_provider.py`, `test_browser_events_route.py`,
  `test_inventory_provider_contract.py`, and `test_perf_instrumentation.py`.

Fragment: `mb-y52k.md`. Size: about +2,300. Then close #984 and #983 (4e). 4e’s review
record is in R2. Its document edits are redone where the code moves (N2, F3), as “Update
the document in the change that moves the code” asks.

### Step 6. The F stack (new, formal stack off `main` after N2)

**F0: vendor fdu.** 4j’s commit `636a95383`, cherry-picked.
It has no pull request, so it is free to restack.
No behavior change. Size: about +430.

**F2: selection, re-cut from #982.** Contents:

- `InventoryProvider` with `python` and `fdu`;
- the `--inventory-provider` flag and `METABROWSER_INVENTORY_PROVIDER`, with typed
  errors;
- `provider_availability` with its install step;
- one doctor line.

Not included: the `config.yml` setting, schema, and conformance JSON, the unreadable-
config fallback, and the app-contract and macOS test changes.
They return with `mb-e9uw`, the app’s provider preference, together with
`MetabRequirement.minimumRelease`. Fragment: `mb-d58g.md`, trimmed.
Size: about +650. Close #982.

**F3: the native-first adapter, squashing 4g, 4l, and 4n.**

1. Start from 4n’s `fdu_inventory.py`, `test_fdu_native.py`, the fdu lane, the digest
   differential, the fdu extra, the CI job, `check_fdu_types.py`, and the
   `SUPPLY-CHAIN-SECURITY.md` row.
2. Delete composition, `ImageProjector`, the retry loop, and two of the three pools.
   Add a typed unsupported projection for the kinds listed in Section 4, each as a
   strict expected difference naming its upstream item.
3. Add the import-ownership test.
4. Leave D12 as #507 recorded it, now implemented.
5. Include `arch-inventory-engine-fdu.md`, rewritten for native-first, taking 4k’s
   engine-document part.
   State the lock-held walk and the work ceiling as known limits that gate any default
   flip.
6. Bring in 4h’s fdu half.

On a moved version in a follow-up read, `empty` reads as unknown (`None`), and `recent`
with ignored files answers the typed moved outcome.
Fragments: `mb-urh5.md`, `mb-y9z6.md`, and `mb-tyss.md`. Size: about +5,500, which
includes an adapter of about 2,600 lines and about 2,200 lines of tests.
Then close #985.

### Step 7. Upstream-driven layers

- **Shape.** One layer per fdu change.
  Each bumps `vendor/fdu` and makes one kind native, or deletes one workaround.
  Each first checks the kind against the Python provider in the fdu lane, and removes
  its expected-difference entry in the same commit.
- **Order.**
  1. Grouped trees, after U1 to U3.
  2. Navigation, after U4.
  3. Rollup, after U4, U6, U10, and a node-budget decision.
  4. `empty`, after U8.
  5. D13 resumable assembly, after U9.
- **Before any default flip:** U5, U7, and a fix for the work ceiling.
  Take U4, the ceiling, the lock-held walk, and the rollup tree to fdu as open design
  questions first, as the review advises.

### Disposition of every existing pull request

| PR | Layer | Action | Where its content goes |
| --- | --- | --- | --- |
| #498 | Base | Keep, trim | Records stay; spike code and evidence by tag |
| #501 | 1a | Keep |  |
| #502 | 1b | Keep |  |
| #503 | 1c | Keep |  |
| #507 | 2a | Keep | D12 and D14 as recorded are the target |
| #508 | 2b | Keep |  |
| #518 | 3a | Keep |  |
| #519 | 3b | Keep, amend in place | Absorbs 4a’s correctness half |
| #520 | 3c | Keep, amend in place | Absorbs 4b, and 4c’s minimal browser half |
| #975 | 4a | Close (superseded) | #519; policy dropped |
| #976 | 4b | Close (superseded) | #520 |
| #981 | 4c | Close (superseded) | #520 (~40 lines of source code) |
| #982 | 4d | Close (superseded) | F2, trimmed |
| #983 | 4e | Close (split) | R2 records; document edits redone in N2 and F3 |
| #984 | 4f | Close (superseded) | N2, cherry-picked |
| #985 | 4g | Close (superseded) | F3, squashed with 4l and 4n, composition removed |
| #986 | 4h | Close (split) | W (Python), F3 (fdu rows) |
| 4i |  | Drop | Tag only |
| 4j |  | Restack | F0 |
| 4k |  | Split | #498 addendum, R2 records, F3 engine document |
| 4l, 4n |  | Squash | F3 |

The result is 9 kept and 7 new pull requests, in four tracks.
The longest chain is the kept #498 to #520 stack, all reviewed and mergeable bottom up.
The F stack is 3 deep.

## 9. Risks and What Was Not Verified

- **Re-cut cost.** N2’s cherry-pick conflicts in 10 files, and #520’s amendment touches
  the golden that 4b and 4c rewrote.
  Budget about a day each.
- **The alternative.** Land the stack as it is, then delete.
  That costs reviewing about 7.5k lines twice and leaves `main` carrying the policy in
  between. It is not recommended.
- **Typed unsupported makes fdu visibly partial.** Navigation, rollup, type-grouped
  trees, and “hide ignored” trees on symlink-bearing roots answer unsupported under fdu.
  fdu is experimental and off by default, and #507’s D12 chose exactly this.
  The composed answers looked complete and were Python’s own.
- **Recovery without re-probe.** A root whose provider fails 3 times stays failed until
  it is replaced or the server restarts.
  That is D14’s wording.
  If a field failure pattern appears, measure it, then add a schedule.
- **The estimates.** The end-state line counts are estimates from function and test
  inventories. Nothing was built or run.
- **4h’s review blockers.** Their content was not inspected.
  W must carry them.
- **The F3 adapter size.** It assumes 4l and 4n’s native code needs no rework beyond
  removing the composed fallback.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
