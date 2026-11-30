# Review: fdu Integration Retrospective, 2026-11-30

**Date:** 2026-11-30

**Status:** This is a dated record of the effort to make fdu Metabrowser’s inventory
engine as of 2026-11-30. It covers stack #682 on jlevy/metabrowser (the 17 draft pull
requests from #498 to #986, plus the unpublished layers 4i to 4n) and stack #221 on
jlevy/fdu (#218 to #220). The work it recommends is planned in
[fdu Integration Groundwork](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md),
which rebuilds the effort from `main`. No branch, pull request, or bead was changed to
write this record.

## Scope and Method

**Revisions.** Metabrowser `main` was at `32575b573`, and the stack’s merge base with it
is `11e0d62e3`. The stack heads were 4h `7d8c0b3a8` and 4n `28b3b7a44`. fdu was at
`v0.6.0` (`4450be7`); `main` at `9d6dba3` has the same `crates/` sources.
The fdu heads were #218 `5cb5e96b`, #219 `240138da`, and #220 `1b14e5f1`.

**Sources.** This record consolidates the analyses below.
Where two of them disagree, the later adversarial review wins.

- The restructuring analysis
  ([`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md)).
- The audit of how Metabrowser uses fdu
  ([`fdu-audit/AUDIT.md`](evidence/fdu-integration-2026-11-30/fdu-audit/AUDIT.md)).
- An independent review of that audit
  ([`fdu-audit-review/REVIEW.md`](evidence/fdu-integration-2026-11-30/fdu-audit-review/REVIEW.md)),
  which wins on the work ceiling, lock-held walks, the rollup budget, symlinks, costs,
  and churn.
- The memory and cost report
  ([`fdu-perf/REPORT.md`](evidence/fdu-integration-2026-11-30/fdu-perf/REPORT.md)).
- The status of the paused native layers
  ([`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md)),
  which corrects five claims of the audit and the review.
- The per-pull-request reviews and the end-to-end check:
  - the reviews of #498 to #520:
    [`reviews/498.md`](evidence/fdu-integration-2026-11-30/reviews/498.md),
    [`reviews/501.md`](evidence/fdu-integration-2026-11-30/reviews/501.md),
    [`reviews/502.md`](evidence/fdu-integration-2026-11-30/reviews/502.md),
    [`reviews/503.md`](evidence/fdu-integration-2026-11-30/reviews/503.md),
    [`reviews/507.md`](evidence/fdu-integration-2026-11-30/reviews/507.md),
    [`reviews/508.md`](evidence/fdu-integration-2026-11-30/reviews/508.md),
    [`reviews/518.md`](evidence/fdu-integration-2026-11-30/reviews/518.md),
    [`reviews/519.md`](evidence/fdu-integration-2026-11-30/reviews/519.md), and
    [`reviews/520.md`](evidence/fdu-integration-2026-11-30/reviews/520.md);
  - [`reviews/fable-swap-safety.md`](evidence/fdu-integration-2026-11-30/reviews/fable-swap-safety.md)
    and
    [`reviews/fable-fdu-coverage.md`](evidence/fdu-integration-2026-11-30/reviews/fable-fdu-coverage.md);
  - the standalone reviews of #986
    ([`reviews/review-4h-standalone.md`](evidence/fdu-integration-2026-11-30/reviews/review-4h-standalone.md))
    and of fdu stack #221
    ([`reviews/review-fdu-221-standalone.md`](evidence/fdu-integration-2026-11-30/reviews/review-fdu-221-standalone.md));
  - [`reviews/fdu-221-author-summary.md`](evidence/fdu-integration-2026-11-30/reviews/fdu-221-author-summary.md);
  - [`fable-d/REVIEW.md`](evidence/fdu-integration-2026-11-30/fable-d/REVIEW.md) and
    [`e2e/FINDINGS.md`](evidence/fdu-integration-2026-11-30/e2e/FINDINGS.md).
- The 4g design decisions
  ([`fdu-design/PLAN.md`](evidence/fdu-integration-2026-11-30/fdu-design/PLAN.md)).
- The dropped 4i design
  ([`4i-design/DESIGN.md`](evidence/fdu-integration-2026-11-30/4i-design/DESIGN.md),
  [`4i-design/final/STATUS.md`](evidence/fdu-integration-2026-11-30/4i-design/final/STATUS.md)).

The text files this record cites are committed under
`docs/project/reviews/evidence/fdu-integration-2026-11-30/`, with the names they had in
the analysis workspace, local paths stripped, and the repository’s Markdown formatting
and footer. Each evidence path below is relative to that directory.
The performance prototype’s patch is kept there too
([`fdu-perf/prototypes/fdu-v0.6.0-perf-prototype.patch`](evidence/fdu-integration-2026-11-30/fdu-perf/prototypes/fdu-v0.6.0-perf-prototype.patch)),
because Phase 2 ports from it.
Corpora, wheels, screenshots, and probe scripts stay out of the repository; each report
says what its probes measured.

**Checks run for this record.** Read-only `git` and `gh` were used against both
repositories. One new probe was run (see the `**/gen/**` row under
[Exact Semantics](#exact-semantics)): `git status --ignored=matching` and the Python
provider’s `HierarchicalGitIgnore`, from `main`, were run over the same repository.

## Summary

**What was attempted.** The goal was to replace the Python inventory engine with fdu’s
opened-root engine behind the sealed provider contract.
The work became one chain of 17 draft pull requests and five unpublished layers.
At 4h it inserted 38,144 lines against its merge base, and at the 4n tip it inserted
40,637
([`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md),
Section 1). It built:

- a provider-neutral host;
- a conformance registry and two test lanes;
- an experimental, default-off fdu provider.

It also produced three fdu fixes, which an embedder found while integrating.

**What was learned.** fdu’s model fits.
One `read()` answers every projection under one guard at one version, rollups and
partitions are maintained per commit, and the journal records exact mutations.
The adapter’s composition design rested on a false premise.
The 2026-11-17 research concluded that fdu natively answers three of the nine query
kinds, but `ReportProjection` answers most of the other five from one coherent read
([`fdu-audit/AUDIT.md`](evidence/fdu-integration-2026-11-30/fdu-audit/AUDIT.md),
Verdict). Composition copied the whole index into Python.
It failed under churn by construction, and it drove about 7.5k lines of coping and
speculative code. The real gaps are smaller, and different:

- exact semantics;
- tip-only retention against paged reads;
- report walks that hold fdu’s index lock;
- a work ceiling that refuses large roots;
- per-row and binding cost;
- duplicated memory;
- watcher edge cases in both engines.

**Recommendation.** Rebuild from `main`, with four phases, each one stack of at most
eight pull requests:

1. A Metabrowser groundwork stack.
   Each layer is safe to merge with fdu disabled, and each fixes or simplifies something
   on `main`.
2. fdu core improvements: per-row cost, the work-ceiling accounting, memory, and the
   read guard.
3. fdu semantics and observation.
4. Deferred: a native-first adapter.
   It answers each kind natively or with a typed unsupported result, and it never
   composes.

Close the 17 drafts, with a tag at each head.
Of the 25 pull requests and branches reviewed below, 7 go into groundwork, 8 come later,
4 are reworked, 2 are skipped, and 4 are superseded.

## Key Insights

### fdu’s Model Is Right, and Its Streaming Half Maps Cleanly

- **One read, one version.** `opened::read::read` answers every projection inside one
  `RwLock` read guard at one `index.clock()`. `VersionUnavailableError` arises only from
  `expected=` (review, Claim 4; `read.rs:33`, `read.rs:41-48`). An unpinned single read
  cannot observe two versions.
- **The lifecycle and the change stream fit the contract:**
  - `open`, progressive discovery, `state()`, `refresh`, `prioritize`, and `close`;
  - a clocked journal of exact mutations.
    Its `changes` stay complete even when `impact.dirty_paths` overflows to `all_dirty`
    ([`4i-design/DESIGN.md`](evidence/fdu-integration-2026-11-30/4i-design/DESIGN.md),
    Section 1).
- **Four kinds are native with no remapping.** `entry` (`Lookup`), `directory` (`Tree`,
  `Continue`), `catalog` (`Flat` plus `Aggregate`), and `diagnostics` map directly.
  The order is the same by construction (audit, Per-Kind Mapping).
- **Discovery is fdu’s clear win.** Open to settled took 1.4 to 1.6 s against Python’s
  2.2 to 2.4 s at 50k files, and 3.3 to 6.4 s against 12.7 to 13.2 s at 300k
  ([`fdu-perf/REPORT.md`](evidence/fdu-integration-2026-11-30/fdu-perf/REPORT.md), Other
  Gaps).

### The Composition Premise Was False, and It Produced Compensating Machinery

- **The premise.**
  - The research table equated “no dedicated projection variant” with “no native answer”
    (audit, Where Earlier Work Went Wrong, item 1).
  - The review notes that the research named `Report` for Recent and judged by
    output-bounded cost, so the overstatement is narrower than the audit says.
    The research did get filtered and grouped trees wrong, and it never tested the
    report for correctness (review, Claim 6).

- **What `ReportProjection` answers on 0.6.0.** Each answer below equals the Python
  provider’s:
  - Recent: 24 of 27 cases.
    The other three came from the probe’s prefix mapping and a hard-coded work bound,
    and 4l fixes both.
  - Filtered trees whose filter drops every symlink.
    The review’s probe differed only by symlinks, type groups, extension edge cases,
    paging, the work ceiling, and folder fields no consumer reads.
    4n’s 128-combination test in `tests/test_fdu_native.py` at `28b3b7a44` matches the
    Python provider on every combination it answers natively.
  - Age-grouped trees without symlinks.
  - Six of the eight navigation fields.
  - Every rollup node fact.

  Sources: review, Claim 1;
  [`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md),
  4l and 4n.

- **The design.** D12 was amended on 2026-11-30 (`c9b6e8f8d`) to compose five kinds in
  `src/` from a whole-index `Flat` image.
  The new `ImageProjector` (`b774d6e91`) runs the Python engine over that copy
  ([`fdu-design/PLAN.md`](evidence/fdu-integration-2026-11-30/fdu-design/PLAN.md),
  decision 1).

- **It failed under churn by construction.** An image takes longer to build than a
  version lives.
  - 4g’s own measurements: at 50k files and 1 append a second, 4 of 8 composed reads
    answered. At 5 a second none did, and neither did any at 300k files and 1 a second
    (4g description; `arch-inventory-engine-fdu.md` at 4h).
  - The same test with a writer that really commits: native reads answered every time
    with 0 refusals, and composed reads answered none
    ([`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md),
    Churn).
  - The audit’s own churn experiment was void, because its native writer committed
    nothing (review, Claim 4).

- **The coping code it drove:**
  - the adapter’s retry loop and three worker pools;
  - the rule that an unpinned first read is not retried (`577c34f23`);
  - a three-outcome 503 vocabulary;
  - the browser retry machine (#981);
  - the journal-patched image of 4i, 2,476 lines;
  - the adapter’s mirror, which costs 372 MiB at 300k (performance report, C1).

- **It proved nothing about fdu.** A composed answer is the Python engine’s own code, so
  for five of the nine kinds the fdu lane and the digest differential compared Python
  with Python. The review calls this “the strongest point in the section” (audit, item
  3).

### The Real Gaps

#### Exact Semantics

| Gap | Evidence | Fix |
| --- | --- | --- |
| fdu’s tree view lists no symlink. A filter with only `include_ignored=0`, the commonest, keeps links | Review, Claim 1 (`tree_filter.py:36`) | fdu U3; meanwhile `InventoryFilter.rejects_symlinks` routes such a filter away from fdu |
| Extension level: fdu tallies raw, Metabrowser logical. 14 of 46 logical rows differ on one corpus | Review, Claim 1 | fdu U4, a design question |
| Type groups have no selection (18 of 18 unmappable) | Review, Claim 1 | fdu U2 |
| The rollup’s node budget has no native source short of the whole tree (1.0 to 1.4 s at 51k, 13 s at 301k) | Review, Claims 1 and 2 | A design question (G3), and D22 stays open |
| The treemap colours by `dominant_ext` | Review, Claim 5 (`treemap-layout.js:244,257,953`) | fdu U10, which is required |
| The Python provider marks `gen` ignored for `**/gen/**`; git ignores only its contents, so `!**/gen/keep` re-includes | Probe for this record: git lists `gen/keep` as untracked and `gen/a.txt` as ignored; `HierarchicalGitIgnore` marks `gen`, `gen/keep`, and `src/gen/keep` ignored. The cause is `ignore_filter.py:128-157` (it checks `gen/`), and the oracle at `tests/test_gitignore_hierarchical.py:137` queries `dir/`, which `git check-ignore` also matches against `gen/**`. fdu agrees with git ([`reviews/fdu-221-author-summary.md`](evidence/fdu-integration-2026-11-30/reviews/fdu-221-author-summary.md), item 4) | A Python provider fix; 4g listed it as fdu’s difference, with the reason reversed (`44c8d21e3`) |
| Outside a Git repository, Python applies no `.gitignore` and fdu applies every one below the root | [`e2e/FINDINGS.md`](evidence/fdu-integration-2026-11-30/e2e/FINDINGS.md), B5 | Decide D2 |
| The budget edge: fdu stops only when a file is refused; #508 pins Python’s `>=` as the neutral rule | [`reviews/508.md`](evidence/fdu-integration-2026-11-30/reviews/508.md), A4; [`reviews/fable-fdu-coverage.md`](evidence/fdu-integration-2026-11-30/reviews/fable-fdu-coverage.md) | Decide `mb-8lc3`; conformance accepts either until then |

Three gaps that the audit or the review named are closed on 0.6.0
([`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md),
Where AUDIT.md or REVIEW.md Was Wrong):

- Instants are exact through the `@seconds.nanoseconds` string grammar.
- Extension globs are exact except for one-component extensions the registry matches
  whole.
- `RecentQuery.prefix`, a raw string prefix, is expressible with anchored globs.

#### Tip-Only Retention Against Paged Reads

- **The two engines differ.** The Python provider keeps every multi-page answer at its
  version (`_PAGE_MEMO_CAPACITY`, `python_inventory.py:1722-1760` at 4h). fdu keeps only
  its tip.
- **Only paged kinds can fail.** The single-shot kinds cannot move.
  `directory` and `catalog` continuations are pinned until fdu U9 and D13 make them
  resumable by position.
- **Two reads stay double on 0.6.0:**
  - `empty` for a file-less folder, until U8.
  - Recent with ignored rows, for their ancestors.
    U1 does not remove that read; an unpinned follow-up checked against the journal
    answered 45 of 45 under churn
    ([`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md),
    corrections 2 and 3).
- **Keep fdu’s tip-only retention.** Retained versions were needed only to let a
  multi-read image finish (audit, Churn and Pinned Versions).

#### Report Walks Hold fdu’s Index Lock

- **The cause.** A report walks the index inside the read guard (`index.rs:1546-1549`).
  fdu’s own note assumes reads are “field lookups rather than queries that walk”
  (`index.rs:29-30`).
- **The measured stalls:**
  - With navigation looping, a one-file commit waited 764 ms at 51k and 6.8 s at 301k
    (review, Claim 2).
  - Behind Recent, a commit waited 121 ms at 50k and 1.1 s at 300k. With no reader, a
    commit takes 0.15 ms.
    The writer slowed 10 to 23 times
    ([`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md),
    Lock Hold).
- **The consequence.** Going native trades churn refusals for stalls of the watcher, of
  discovery, and of every other read.
  For that reason the review classes U5 and U7 as correctness-of-service items, not
  tuning (review, Claim 2), and the owner ranks the read guard as the top core issue.

#### The Work Ceiling Refuses Large Roots

- **The ceiling.** `MAX_PAGE_WORK` (`engine_contract.rs:773`) caps `max_work`.
- **The charge.** A report is charged a full pass per view on top of its walks
  (`read.rs:370-401`), about 2.04 times the root’s entries per report
  ([`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md),
  correction 6).
- **The effect.** Native reports answer `limit` on roots the Python provider answers:
  from about 333k entries for three-pass shapes, and already at 301k for the rollup
  shape (review, Claim 2).
- **It is an accounting defect.** A predicted refusal reports `rows_visited` equal to
  `max_work`, with no row examined (`read.rs:298-303`; standalone review of #221, Work
  Ceiling).

#### Per-Row Cost

- **Rows before selection.** fdu builds each candidate’s whole row (10.6 allocations)
  before testing the selection.
  Selecting first made `Aggregate` 15 to 20 times faster in a prototype, and cut its
  allocations from 548,461 to 10 (performance report, A1).

- **Selected walks.** A selected `Report` walk costs 6,400 to 19,300 instructions per
  entry, against 120 for `ages` (performance report, A7).

- **The cost of a native read against Python’s:**
  - Recent costs 2 to 5 times Python’s.
  - A filtered tree costs about the same: faster under extension filters, and up to 1.5
    times slower under recency or size filters.
  - A grouped tree costs 2.5 to 5 times.
  - Navigation after a change costs 2.5 to 4 times.
  - A rollup costs 10 to 30 times.

  Sources: review, Claim 3;
  [`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md),
  Measured Costs.

#### Binding Cost

A repeated catalog of 50,000 rows took 897 ms through fdu against 91 ms through Python
(performance report, Repeated Catalog).
fdu’s traversal is 7% of that:

- 49% is fdu-py validating again the dicts its binding just built;
- 16% is PyO3 building them.

A columnar accessor returned identical records in 122 ms (performance report, A8).

#### Memory Duplication

- **fdu’s opened index.** It costs 733 heap bytes per entry, 220.8 MB at 301k. Names are
  kept three times and paths twice, which is 486 of those bytes (performance report,
  Memory Evidence).
- **An index nobody reads.** `recent_files` is 17% of the heap.
  fdu maintains it on every commit, and no projection reads it (A3).
- **The adapter’s mirror.** It added 372 MiB at 300k (C1).
- **The estimate.** The memory items A4 to A6 together reach about 350 bytes per entry.

#### Watcher Edge Cases in Both Engines

**The Python provider on `main`:**

- **One unreadable directory stops all live updates,** and `/api/capabilities` still
  says `polling`
  ([`e2e/FINDINGS.md`](evidence/fdu-integration-2026-11-30/e2e/FINDINGS.md), B3).
- **A directory replaced by a file stops the watcher.** `_refresh_path` catches only
  `FileNotFoundError` (`python_inventory.py:2844-2845` on `main`;
  [`fable-d/REVIEW.md`](evidence/fdu-integration-2026-11-30/fable-d/REVIEW.md), Outside
  Both Layers).
- **4h’s fix has a blocker.** Its planning walk is unbounded, follows links out of the
  root, and runs before the server starts.
  In one probe it made 2,000,586 listings in 150 s through `/`
  ([`reviews/review-4h-standalone.md`](evidence/fdu-integration-2026-11-30/reviews/review-4h-standalone.md)).

**fdu 0.6.0:**

- An observed open fails on any unreadable directory.
  #219 fixes this on Linux for scopes that follow no link.
- A refused watch names the root and drops the errno.
  #218 fixes this.
- An `observation_gap` outlives its relist
  ([`e2e/FINDINGS.md`](evidence/fdu-integration-2026-11-30/e2e/FINDINGS.md), B1). #220
  fixes this.
- After a `chmod`, nothing relists the directory on macOS.

**Both engines:**

- notify drops add-watch errors for later directories, so a moved-in tree with an
  unreadable directory loses siblings silently (`mb-vw0s`).
- A link to a directory shares its inode’s one watch (`mb-oeiz`).

### Why the Stack Grew

The causes, from
[`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md)
(Answer, and Root Causes RC1 to RC4):

| Cause | Lines | What happened |
| --- | ---: | --- |
| Records and a spike in the tree | about 14k | The spike, 12.8k lines, sits at the base, in #498. Its five-kinds conclusion is the false premise |
| Composition | 1.1k direct, about 3.5k of coping, and 2.5k in 4i | The coping code listed above |
| Policy beyond the decisions | about 3.3k | 4a grew D14 into episodes, a healthy window, and a re-probe schedule for a failure no one has observed outside fault injection. 4d added 2,196 lines to select a provider whose only valid value was `python` |
| Review fixes added as new layers | about 9.1k | 4a to 4e are 24% of the stack. #519 and #520 stayed knowingly defective, so the whole chain had to merge together |

Two more measures show the shape of the problem:

- **Test-to-source ratios peak where the coping code is:** 5.1 times for the browser
  retry, and 5.4 times for the typed outcomes.
- **The process compounded it:**
  - The chain was an informal `--base` chain, not a formal stack, a High finding in the
    reviews of #501 to #520.
  - On 2026-11-21, Review C on #520 asked to hold the stack for a separate design
    review.
  - The adapter was built before fdu’s contract settled, against fdu’s own order (audit,
    item 5).

## Key Design Improvements

### Target Architecture

```
ReadRequest(queries) ──► one fdu read(projections…, expected=pin?)
   entry        Lookup                                  single-shot
   filtered     Report(tree, selection)                 single-shot   0.6.0; U1, U2, U3 for the rest
   grouped      Report(tree, selection) × groups        single-shot   U1, U2, U3
   recent       Report(recent, selection) + Lookups     single-shot   0.6.0; U1, U2 for the rest
   navigation   Report(summary, extensions, types)      single-shot   U4
   rollup       Report(tree, extensions, types, under)  single-shot   U4, U6, U10, G3
   diagnostics  Diagnostics                             single-shot   0.6.0
   directory    Tree / Continue                         paged         resumable after U9
   catalog      Flat + Aggregate                        paged         resumable after U9
```

The last column names the fdu item a kind waits on.
“The rest” means:

- filters that keep symlinks (U3);
- type groups (U2);
- one-component extensions the registry matches only whole, such as `.qqq` (U1).

Until its item lands, a kind answers a typed unsupported result.

- **A translation-only adapter.** Each request is one `read()`. The adapter holds only
  the native handle, the continuation ledger, and at most an answer memo keyed by fdu
  version. It has one worker pool and no retry loop.
  A test asserts that `fdu_inventory.py` does not import `python_inventory.py` (audit,
  Target Architecture).
- **No mirror and no composition.** A kind fdu cannot answer exactly returns a typed
  unsupported result. That result is listed as a strict expected difference naming its
  upstream item.
- **Single-shot kinds at one version.** They are complete-or-limit, they never page, and
  they never raise `VersionUnavailableError`.
- **Paged kinds are resumable.** `directory` and `catalog` keep the host’s bounded
  assembly attempts until U9. After it, they resume by position and reconcile through
  the journal (D13).

### Contract Simplifications

| Decision | As settled | Evidence |
| --- | --- | --- |
| D7 | Decided: a filtered or grouped tree is one complete-or-limit read and does not page. Delete `_FilteredTreePageMemo`, grouped continuations, and `grouped_tree_admission` | The host assembles every page anyway, so paging bounds nothing (audit, Semantics That Should Change); “D7 can be decided alone” (review, Claim 7) |
| D12, corrected | As #507 recorded it (`arch-inventory-provider.md:532` at 2a): native or typed unsupported in `src/`, against a shrink-only list. Its “no goldens” clause becomes “a pin golden only where the provider is installed” | [`reviews/docs-audit.md`](evidence/fdu-integration-2026-11-30/reviews/docs-audit.md), item 2; 4d’s installed-provider rule |
| D14, as decided | `arch-inventory-provider.md:534` at 2a: a reopen cap counted per root, then the root fails until it is replaced or the server restarts. No episodes, healthy window, or re-probe schedule | [`reviews/519.md`](evidence/fdu-integration-2026-11-30/reviews/519.md), A1 (the cap reset per run); [`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md), RC3 |

Smaller simplifications, each provider-neutral:

- **One rule for symlinks.** `InventoryFilter.rejects_symlinks` is the single rule both
  providers read. It replaces the inline copy at `python_inventory.py:2669` on `main`.
- **One place for the time window.** Its edges (`recency_cutoff_ns`, `band_cutoff_ns`,
  and `floor_ns`) and the suffix rule (`extension_matches_by_suffix`) live in the
  contract (`13d12fbdf`).
- **A kept folder row describes the selection only.** Its age is that of its newest kept
  file, and it has no unignored split (`28b3b7a44`). `tree.py` reads neither field, so
  the wire is unchanged.
- **Dead fields go:** `InventoryFilter.type_families` and `valid_until_ns` (audit,
  Semantics That Should Change).
- **The watch vocabulary is typed** (`WatchMode`, `WatchState`; `caef8abed`), so the
  host compares no provider strings (`mb-mjfu`).
- **One handler maps `InventoryContractError` to a typed 503.** On `main` a moved
  version that escapes a route answers 500, because `server.py:6229-6232` registers only
  `QueryWorkLimitError` and `UnsupportedSourceCapabilityError`.

### Host Retry and Recovery Surface

- **Assembly.** Only multi-page assembly retries in the host, through
  `_MAX_ASSEMBLY_ATTEMPTS` in `tree_page_assembly.py`, which is on `main`. Nothing else
  retries.

- **Recovery.** It follows D14 as decided.
  It keeps 4a’s correctness half:
  - a bounded open that holds no lock (S3);
  - a panic on the read path starts recovery (S5);
  - `close()` joins abandoned closes (S9);
  - no command starts on a failed handle.

  It drops the rest
  ([`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md),
  Step 4).

- **Browser.** It asks once more after a short `Retry-After`, then shows the 503’s
  sentence, in about 40 lines instead of #981’s 2,696.

### General fdu Improvements

Every item below is a strict improvement for any fdu caller.
Each item’s order and state is in the
[plan](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md).

| Group | Items |
| --- | --- |
| Correctness | #218: registry schema 5, and a refused watch names its path and keeps the OS error |
| Per-row and read cost | A1 select before materializing; A2 classification with no per-row allocation; A7 selected `Report` walks (U7) |
| Accounting | Charge the walk as performed, report the rows examined, and report 0 for a predicted refusal |
| Binding | A8, an additive columnar accessor |
| Memory | A6 arena fit; A5 slot diet; A4 shared strings; A3 with U5, serve the maintained indexes or stop maintaining them |
| Concurrency | The read guard: reports stop holding the index lock for a whole walk |
| Semantics | U1 one selection vocabulary and one row identity; U2 select by classification; U3 symlinks in the tree view; U8 leaf counts |
| Observation | #219 watch around an unreadable directory; #220 retire a reconciled gap; A9 bounded journal polls; U9 resumable continuations |
| Needs maintainer design | U4 and U10 classifier-key tallies; the budgeted rollup tree (G3); `fdu-eru0`, the listed-directories watch |

## Pull Requests and Branches

The verdicts are:

- **Groundwork:** include in the groundwork stack.
- **Later:** include later.
- **Rework:** rebuild it from scratch with its sound parts.
- **Skip:** a noisy or overly complex workaround.
- **Superseded:** its parts move into other layers.

The plan’s layer numbers are given as *n.m*. The line counts are the layer’s own
`git diff --numstat`.

| Pull request or branch | Layer | What it does | Verdict | Reason and evidence |
| --- | --- | --- | --- | --- |
| #498 | Base | Research brief, plan, 2026-11-17 review, and the spike (+14,116) | Rework | Keep the records and the spike’s README with a dated correction. Cite the spike’s 12k lines of code and evidence by a tag at `85af074b3`. Goes into 1.1 ([`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md), Section 6) |
| #501 | 1a | Tests select the provider from the environment; `resolve_inventory_provider()` (+228) | Groundwork | Python-only, no product change ([`reviews/501.md`](evidence/fdu-integration-2026-11-30/reviews/501.md)). Goes into 1.2 with its A2 fix and a typed unknown-name error |
| #502 | 1b | `seams.py`, the perturbing test provider, and faults (+981) | Groundwork | No operational change; production passes no seams ([`reviews/502.md`](evidence/fdu-integration-2026-11-30/reviews/502.md)). Goes into 1.2 |
| #503 | 1c | Discovery record, `bench_engine.py`, `inventory_digest.py` (+1,015) | Later | Its consumer is the provider comparison. Fix A2 to A7 and add `b5851accb`. Goes into 4.1 ([`reviews/503.md`](evidence/fdu-integration-2026-11-30/reviews/503.md)) |
| #507 | 2a | Decisions D1 to D22 (+176) | Groundwork | D12 and D14 as recorded are the target. Add D7 as decided, and fix A2 to A4. Goes into 1.1 ([`reviews/507.md`](evidence/fdu-integration-2026-11-30/reviews/507.md)) |
| #508 | 2b | Conformance asserts semantics and bounds (+999) | Groundwork | Tests only. Fix A2 to A4, and leave the budget edge open. Goes into 1.4 ([`reviews/508.md`](evidence/fdu-integration-2026-11-30/reviews/508.md)) |
| #518 | 3a | Refresh reads its own writes; reconciling publishes with its data (+504) | Later | Inert for Python except for two edge regressions (A2, A3). D8’s hold cites a measurement the spike never recorded (A4). Goes into 4.2 ([`reviews/518.md`](evidence/fdu-integration-2026-11-30/reviews/518.md)) |
| #519 | 3b | Supervisor replaces a failed handle (+571) | Rework | Only fdu raises the failures it handles. The cap reset per run (A1), and the failed state was invisible (B1). D14 as decided goes into 4.4 ([`reviews/519.md`](evidence/fdu-integration-2026-11-30/reviews/519.md)) |
| #520 | 3c | One retryable outcome for a moved version or a provider failure (+704) | Groundwork | Its moved-version half (`af6e25555`) fixes `main`’s 500 and goes into 1.5. The provider-failure half (`c8ca72982`) goes into 4.4 ([`reviews/520.md`](evidence/fdu-integration-2026-11-30/reviews/520.md)) |
| #975 | 4a | Recovery budget, episodes, re-probes (+2,939) | Superseded | About 40% correctness (into 4.4) and 60% unmeasured policy (skipped) ([`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md), RC3) |
| #976 | 4b | One typed outcome for every inventory error (+652) | Superseded | The single handler, `/api/file`, and the relay resync go into 1.5, without `reprobe_in_s`. The failed-root code goes into 4.4 |
| #981 | 4c | Browser retry machine (+2,696) | Skip | Churn coping, with 2,183 lines of tests and unmeasured constants ([`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md), RC2). Replaced by 4.7 |
| #982 | 4d | Selection by flag, variable, and `config.yml`, with `python` the only value (+2,196) | Rework | A surface for a consumer that did not exist. Its typed unknown-name error goes into 1.2; the flag, variable, and availability go into 4.5; `config.yml` waits for `mb-e9uw` |
| #983 | 4e | 2026-11-30 review record and document refresh (+647) | Superseded | The record goes into 1.1. The document edits are redone in the layer that moves the code |
| #984 | 4f | Neutral lane, typed watch words, observer conformance, catalog assembly (+2,519) | Later | Provider-neutral, but its lane needs 3a. The typed watch words (`caef8abed`) go into 1.6; the lane goes into 4.3 ([`fable-d/REVIEW.md`](evidence/fdu-integration-2026-11-30/fable-d/REVIEW.md): “4f merge”) |
| #985 | 4g | Experimental fdu adapter with composition, the fdu lane, and the extra (+7,012) | Rework | Composition is skipped. The native core, lane, digest differential, extra, and CI job go native-first into 4.6 (audit; [`fable-d/REVIEW.md`](evidence/fdu-integration-2026-11-30/fable-d/REVIEW.md), B1 and S1 to S10) |
| #986 | 4h | Python watcher around unreadable directories, kind swaps, honest stream status (+1,124) | Groundwork | Race tolerance and the announced refusal go into 1.7, and the stream status into 1.6. The planning walk waits for its blocker fix ([`reviews/review-4h-standalone.md`](evidence/fdu-integration-2026-11-30/reviews/review-4h-standalone.md)). Its fdu rows go into 4.6 |
| 4i (`fd47844cb`) | none | Patch the composed image from fdu’s journal (+2,476) | Skip | It optimizes a scaffold being deleted. Its journal findings inform U9 (audit, Interim Decision) |
| 4j (`636a95383`) | none | `vendor/fdu` submodule (+426) | Later | Inert, but its `FDU_VERSION` tie needs the fdu extra. Goes into 4.5. Landing it earlier without that tie is safe |
| 4k (`bb09804fc`) | none | Audit records; D7 decided; composition stated as a bridge (+542) | Superseded | The records and D7 go into 1.1. The bridge wording is replaced by D12 as recorded. The engine document goes into 4.6 |
| 4l (`13d12fbdf`) | none | Native Recent (+1,373) | Later | Correct on 0.6.0 and churn-proof. Its contract helpers go into 1.3, and the rest into 4.6 without its ceiling fallback to composition ([`native-layers-status.md`](evidence/fdu-integration-2026-11-30/native-layers-status.md)) |
| 4n (`28b3b7a44`) | none | Native filtered tree where the filter drops symlinks (+694) | Later | `rejects_symlinks` and the selection-only folder rows go into 1.3. The rest goes into 4.6, without paging through `ImageProjector` |
| jlevy/fdu#218 | fdu 1 | Registry schema 5; a refused watch names its path and keeps errno | Groundwork | Release-ready with `12e239f6` and `5cb5e96b` ([`reviews/review-fdu-221-standalone.md`](evidence/fdu-integration-2026-11-30/reviews/review-fdu-221-standalone.md)). Goes into 2.1 |
| jlevy/fdu#219 | fdu 2 | Watch around a directory the backend cannot register | Later | Reworked after two blockers, and the reviewer’s probes pass. It changes observation behaviour, so it follows the core layers, after a second standalone review. Goes into 3.4 |
| jlevy/fdu#220 | fdu 3 | Retire a reconciled `observation_gap` | Later | Sound; it depends on #219 ([`reviews/review-fdu-221-standalone.md`](evidence/fdu-integration-2026-11-30/reviews/review-fdu-221-standalone.md)). Goes into 3.5 |

**Verdict counts:**

| Repository | Groundwork | Later | Rework | Skip | Superseded |
| --- | ---: | ---: | ---: | ---: | ---: |
| Metabrowser (22) | 6 | 6 | 4 | 2 | 4 |
| fdu (3) | 1 | 2 | 0 | 0 | 0 |

The upcoming fdu layers have no pull requests yet: A1, A2, the ceiling accounting, A8,
A7, the memory items, the read guard, U1 to U3, U8, A9, and U9. The plan orders them.

## What Is Skipped and Why

- **Composition and `ImageProjector`.** This covers `_materialize`, `_build_image`,
  `_image_of`, `_compose`, `ImageProjector`, `_ImageStore`, `COMPOSED_QUERY_TYPES`, and
  `tests/test_image_projector.py`, about 1,100 lines.
  Composition fails under churn by construction, holds the mirror, and makes the fdu
  lane compare Python with Python
  ([`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md),
  RC1).

- **The adapter’s retry loop, `RETRY_*`, and two of its three pools.** They exist only
  to absorb composed-read failures.
  Before the pools were split, a plain read waited about 5 s behind retrying catalogs
  ([`fable-d/REVIEW.md`](evidence/fdu-integration-2026-11-30/fable-d/REVIEW.md), S2;
  [`stack-simplify/PLAN.md`](evidence/fdu-integration-2026-11-30/stack-simplify/PLAN.md),
  RC1).

- **The pinned-first-read rule** (`577c34f23`). It compensated for the adapter’s retry
  budget, and a native first read cannot move.

- **The ceiling fallback to composition** in 4l and 4n (`recent_ceiling_fallbacks`). A
  refused report answers the typed limit and is listed as an expected difference until
  the accounting fix lands.

- **The browser retry machine’s excess:** `static/inventory-retry.js`, its glue, and
  2,183 lines of tests.
  One retry and the server’s sentence replace them.

- **Recovery policy beyond D14:**
  - episodes and `RECOVERY_EPISODE_WINDOW_S`;
  - `RECOVERY_HEALTHY_S` and the re-probe schedule (`RECOVERY_REPROBE_DELAYS_S`);
  - `RECOVERY_OPEN_TIMEOUT_FACTOR`, and the `reprobe_in_s` plumbing.

  These tune a failure pattern no one has measured, and only fdu raises
  `ProviderFailureError`.

- **The selection surface beyond need:**
  - the `config.yml` setting, its schema, and its conformance JSON;
  - the unreadable-config fallback;
  - `provider_requested` and `provider_source`, which the digest then had to strip;
  - the app-contract changes.

  These return with `mb-e9uw`, the macOS app’s preference.

- **Typed-outcome excess.** Keep one test case per outcome and one golden, about 400 of
  the 912 test lines.

- **4i, the journal-patched image.** It is a second incremental engine beside fdu, built
  for a self-inflicted problem.

- **The spike’s code and evidence in the tree.** That is 12k lines that no code or test
  reads. The prototype adapter is the composition design in miniature.

- **D8’s reconciling hold, until it is measured.** It is inert for Python, and its
  constant cites a measurement the spike never recorded
  ([`reviews/518.md`](evidence/fdu-integration-2026-11-30/reviews/518.md), A4).

- **4h’s planning walk as written.** It is unbounded, follows links, and blocks startup.
  It returns only bounded, inside the root, and falling back to the announced failure.

- **4k’s “bridge” wording for D12.** D12 as #507 recorded it is the design.

## References

- [fdu Integration Groundwork](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md):
  the plan this record supports.
- [Inventory Provider Refactor and fdu Adoption](../specs/active/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md):
  the plan whose Phase 2 this effort implemented.
- [Inventory Provider Contract](../architecture/arch-inventory-provider.md) and
  [Python Inventory Engine](../architecture/arch-inventory-engine-python.md).
- [jlevy/fdu#215](https://github.com/jlevy/fdu/issues/215), Metabrowser’s integration
  proposal to fdu.
- Pull requests:
  - [jlevy/fdu#218](https://github.com/jlevy/fdu/pull/218),
    [#219](https://github.com/jlevy/fdu/pull/219), and
    [#220](https://github.com/jlevy/fdu/pull/220);
  - jlevy/metabrowser #498 to #520, and #975 to #986.
- The branches are `claude/cool-edison-avg57h` and `claude/cool-edison-avg57h-<layer>`,
  at the heads in the table above.
- The workspace evidence is listed under [Scope and Method](#scope-and-method).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
