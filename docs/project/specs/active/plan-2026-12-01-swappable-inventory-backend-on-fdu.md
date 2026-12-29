# Feature: Rebuild the Swappable Inventory Backend on fdu

**Date:** 2026-12-01 (last updated 2026-12-27)

**Author:** Drafted with LLM assistance (Claude Opus 5.5) for the maintainer’s review

**Status:** Active under epic `mb-14ro` (parent `mb-8127`; decisions 1–6 settled).
Phase 0 steps 0.1 (`mb-afth`, merged in pull request #1006) and 0.2 (`mb-1q35`, merged
in pull request #1009) are on `main`; step 0.7 (`mb-iyu7`) is in progress, and steps
0.3–0.6 and 0.8 (`mb-r6b0`, `mb-pxgs`, `mb-ta8h`, `mb-bxty`, `mb-gkaf`) remain open.
Step 0.8 (vendoring) waits for fdu’s stack #228 to merge.
Phase 1 (`mb-8ujo`) waits for one fdu release carrying the items named under it, Phase 2
(`mb-9umv`) closes one difference per fdu item as each lands, and Phase 3 (`mb-gnqu`) is
a decision.

This plan supersedes
[Inventory Provider Refactor and fdu Adoption](../archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md)
and
[Pluggable Inventory Engine](../archive/plan-2026-08-23-pluggable-inventory-engine.md)
for everything not yet built.
It also supersedes the groundwork plan drafted on 2026-11-30,
`plan-2026-11-30-fdu-integration-groundwork.md`, which exists only on the unmerged
branch `claude/mb-groundwork-1-records`. The shipped Phase 1 of the 2026-08-23 plans,
the provider contract and the Python reference provider, stays as built.

## Overview

Metabrowser serves one root’s inventory through a sealed provider contract
([Inventory Provider Contract](../../architecture/arch-inventory-provider.md)), and the
Python reference engine is the only provider it ships.
This plan adds fdu as a second provider.
The first attempt built 17 draft pull requests of host and adapter code around gaps in
fdu.

The rebuild follows the maintainer’s order: land the focused fdu changes first, then
build the Metabrowser side step by step on the fixed fdu.
Every place where the old stack worked around fdu now has an fdu item that removes the
need, and the [workaround map](#what-metabrowser-no-longer-builds) names each one.
What remains for Metabrowser is small:

- align its contract with the rules fdu has shown to be better, on the Python provider
  first;
- vendor fdu’s source at the commit it builds against;
- write a provider that only translates, one fdu `read()` per request;
- run the same goldens and conformance cases against both providers.

## Goals

- A second provider behind the existing contract, chosen by the existing
  `METABROWSER_INVENTORY_PROVIDER` variable, with no change to routes, the browser, or
  the macOS app.
- Every query kind is answered by native fdu projections from one coherent read, or by a
  typed unsupported answer that names the fdu item it waits for.
- One answer from both providers.
  Where fdu’s rule is the better design, Metabrowser’s contract and its Python provider
  adopt it: the complete-or-limit filtered tree, type groups that hold files only, fdu’s
  per-read bound and `prioritize` rule, its discovery-budget edge, and decision Q7.
- The same golden transcripts pass under both providers, apart from a shrink-only list
  of expected differences, kept per command.
- A seam small enough that swapping the backend costs one factory entry and one provider
  module.

## Non-Goals

- **No compatibility layers.** Nothing translates between an old and a new form of any
  contract, wire shape, or fdu API. Metabrowser builds against one fdu release at a
  time; the contract changes everywhere in one commit, as
  [AGENTS.md](../../../../AGENTS.md#compatibility-and-legacy-code) requires.
- **No workarounds for fdu gaps.** Metabrowser adds no composition, mirror, image, retry
  loop, merge of two reads, identity re-escaping, hard-coded fdu bound in the provider,
  or recovery policy around fdu.
  A gap gets an fdu item; until it lands, the affected shape answers typed unsupported
  under fdu.
- **No change of default provider.** Python stays the default until the decision in
  [Phase 3](#phase-3-decide-the-default).
- **No selection surface beyond the variable.** A command-line flag, a `config.yml` key,
  and the macOS app’s preference (`mb-e9uw`) wait for a consumer that needs them.
- **No provider-neutrality machinery for its own sake.** The perturbing test provider,
  the neutral lane, and the discovery-signal harness of the old stack are not rebuilt:
  fdu is the second implementation, and the conformance registry runs against it
  directly.
- **No Python-provider defect fixes beyond the one Phase 1 needs.** The typed-503 fix is
  step 0.1, because a failed fdu root needs its answer
  ([A Failed Root](#a-failed-root)). The other fixes prepared on the
  `claude/mb-groundwork-*` branches stand or fall on their own; see
  [Salvage From the Old Stack](#salvage-from-the-old-stack).

## Background

The record of the first attempt is the 2026-11-30 retrospective,
`docs/project/reviews/review-2026-11-30-fdu-integration-retrospective.md`, with its
evidence under `docs/project/reviews/evidence/fdu-integration-2026-11-30/`. Both are on
the unmerged branch `claude/mb-groundwork-1-records`, at
[`c03b53ecf`](https://github.com/jlevy/metabrowser/blob/c03b53ecf1fdd888aa230cde2aa98ca3c6837ea2/docs/project/reviews/review-2026-11-30-fdu-integration-retrospective.md).
Three of its findings shape this plan:

- **fdu’s model fits.** One `read()` answers every projection at one version under one
  guard, and fdu’s `Report` projection answers most of what the adapter composed.
- **Composition failed by construction.** Building an image of the index took longer
  than a version lived under churn, and about 7.5k lines of retry, recovery, and browser
  code grew around it.
- **The real gaps are in fdu, and they are general.** Lock-held report walks, the work
  ceiling’s accounting, per-row and binding cost, two selection vocabularies, symlinks
  missing from the tree, and observation that fails instead of degrading.

fdu then turned those findings into two plans and a gap ledger, all on fdu’s plan pull
request [#223](https://github.com/jlevy/fdu/pull/223) (branch `claude/fdu-library-plan`,
cited here at its head on 2026-12-02, `dab2c3cb`, except where the
[Phase 1 gate](#phase-1-a-native-fdu-provider-opt-in) cites its later head `5fb051c5`
for U4’s split):

- [Query semantics, change following, paging, and observation](https://github.com/jlevy/fdu/blob/dab2c3cb4b3f8f2ff987a2de9c93be52fa42e555/docs/project/specs/active/plan-2026-11-30-fdu-query-semantics-paging-observation.md),
  which holds the recommended order, the decisions Q1 to Q25, and the item states;
- [Core efficiency and concurrency](https://github.com/jlevy/fdu/blob/dab2c3cb4b3f8f2ff987a2de9c93be52fa42e555/docs/project/specs/active/plan-2026-11-30-fdu-core-efficiency-and-concurrency.md);
- [the upstream gap ledger](https://github.com/jlevy/fdu/blob/dab2c3cb4b3f8f2ff987a2de9c93be52fa42e555/docs/project/reviews/review-2026-11-30-embedder-gap-ledger.md),
  gaps G1 to G38, each mapped to a plan item.

Where fdu stood on 2026-12-02, checked against jlevy/fdu and fdu’s
[item states](https://github.com/jlevy/fdu/blob/dab2c3cb4b3f8f2ff987a2de9c93be52fa42e555/docs/project/specs/active/plan-2026-11-30-fdu-query-semantics-paging-observation.md#item-states):

- **Merged into `main`** (`e5f51285`; #243, the only merge since `6f90fac0`, upgrades
  fdu’s tbd integration): #218 (registry schema 5; a refused watch names its path and
  keeps errno), the cost and accounting fixes #222 and #224 to #227, the toolchain and
  sdist fix #236, its follow-ups #238, and faster CI #237.
- **Open in formal stack #228, approved in review and marked ready for review:** #219
  and #220 (observe around an unreadable directory; retire reconciled gaps; the
  watch-limit loss G21), #230 (stated contracts, including that a resumed tree page
  always has a row), #231 (exported bounds, G35), #232 (a cancellable change wait, G7),
  #233 (a refresh that finds nothing commits at most once, G8), #234
  (`OpenedIndexPanicError`, G26), and #235 (recency ranking, G9: an explicit sort is
  strict, and `recent` with no sort ranks gitignored files last and reports
  `ignored_demoted`; report schema `fdu.report/13`).
- **Open in stack #228, a draft under review:** #242, the public-types step (Q3,
  `fdu-o7xt`), layer 7 above #235.
  [Review A](https://github.com/jlevy/fdu/pull/242#issuecomment-7328900401) is addressed
  at `3c100e9b`, and
  [review B](https://github.com/jlevy/fdu/pull/242#issuecomment-7331018714) approves it
  with changes, and its fixes are in progress.
- **In progress, with no pull request:** pinned reports (`fdu-p7q1`, on
  `claude/wip-wt-fdu-lock`, 83 commits behind `main`); U2 (`fdu-ab6j`, committed on a
  branch on the old selection type); the memory items A4 to A6.
- **Not started:** G12, U1, U6, G1, bounded polls (`fdu-bxrr`), G2, G19 and G20, G16,
  U8, U9, U4, G11, U3, and the rest of the items fdu lists as able to follow.
  fdu’s item states name the decision, if any, that settles each one’s design.

## Design

### Approach

- **fdu first, translation last.** Phase 1 starts only when the fdu items it needs are
  in a release. The provider then translates a contract query into fdu projections and an
  fdu answer into contract records, and does nothing else.
- **One request, one read.** Each `ReadRequest` becomes one `OpenedIndex.read()` at one
  version, and every request a route builds fits fdu’s per-read bound (step 0.5).
  Single-shot kinds cannot move, so the provider has no retry loop; paged kinds resume
  by position (U9, fdu decision Q5).
- **Native or typed unsupported.** A shape fdu cannot answer exactly returns a typed
  unsupported answer naming its fdu item, never a composed or approximate one.
  Two other kinds of entry are allowed, and only these two.
  A *known* difference is a shape whose difference the provider cannot detect, so it
  cannot refuse it: the ignore rules above a served subdirectory of a repository (G14).
  An *accepted* difference is one the maintainer decided to keep: the treemap’s
  per-folder colouring (decision 3). Every entry, of each kind, is one line in a
  shrink-only list of expected differences.
  Phase 3 needs every unsupported and every known entry gone.
- **Adopt the better rule.** fdu’s decisions say that the embedder adapts where fdu’s
  rule is better (Q7, Q8) and fdu changes where Metabrowser’s is (Q9). Metabrowser’s
  contract follows those decisions for both providers, so the providers agree by
  construction rather than by translation.
- **Bounds come from fdu.** The provider reads fdu’s exported bounds (#231) and never
  copies one. Where the contract adopts an fdu bound for both providers (step 0.5), it
  keeps its own constant, names fdu’s as the source beside it, and the fdu job holds the
  two equal. A contract bound with no fdu counterpart says so beside it.

### The Provider Seam

The seam is derived from what the routes, the shell page, and the command line consume.
The contract’s
[Consumer Mapping](../../architecture/arch-inventory-provider.md#consumer-mapping) lists
every one of them, with the queries each sends, and is the one table of record: this
plan links it rather than keeping a second copy.
It includes the two consumers that are easy to miss because no browser view is named for
them: `/api/diagnostics/pending-tallies`, which reads an entry and a one-level listing
for each sampled path in one request, and the shell page’s first tree, which inlines the
root’s listing and those of a landing’s folders in one request.
Each step below that changes what a consumer sends updates the mapping in the same
commit.

Every kind in the contract’s closed algebra has a consumer, and every handle operation
is called, so the seam is the existing contract: `InventoryBackend.open` returning an
`InventoryHandle` with `read`, `changes`, `refresh`, `prioritize`, and `close`, and the
nine registered query kinds.
The rebuild narrows it in Phase 0 and adds one outcome in Phase 1:

- **Narrowed in Phase 0:**
  - A filtered or grouped tree is complete or limited, never paged, as fdu also decided
    (its query-semantics plan lists a tree that pages under a filter as a non-goal).
    Their continuation fields, the Python provider’s filtered-page memo, and
    `grouped_tree_admission` go (step 0.3), and `GroupedTreeQuery` goes too if a
    measurement, taken once step 0.4 has added the Symlinks group, shows it saves
    nothing (step 0.5). So do the three contract fields nothing sets or reads (step 0.3
    lists them).
  - A type group holds files only, symlinks have a group of their own, selected by a new
    kind selection, and the contract names a group by its registry id rather than as an
    `(id, values)` preset (step 0.4).
  - A read holds no more than fdu’s per-read bound allows, and each `prioritize` call
    replaces the priority set and carries no more paths than fdu takes (step 0.5).
  - A change of lifecycle phase that the provider can still read reaches `changes()` as
    a batch, so a follower learns from the change feed alone that discovery settled.
    A handle that can no longer read its state raises from `changes()` instead
    ([A Failed Root](#a-failed-root)), and `close()` ends the stream (step 0.7).
- **Added in Phase 1:** one typed unsupported projection, for a shape a provider cannot
  answer exactly. Routes answer it through the existing
  `UnsupportedSourceCapabilityError` handler (`source.py`), so the browser and the
  parity registry gain no new wire vocabulary; Open Question 2 asks whether that reuse
  is right.

Nothing else crosses the seam: no provider options map, no recovery policy, and no
provider name in any route except the diagnostics that already report it.

### fdu Projections per Kind

| Kind | fdu projection, one read | fdu items before it is exact |
| --- | --- | --- |
| `entry` | `Lookup`; for many paths, G1’s new `ReadProjection` variant, whose name fdu has not fixed | G12 (portable identity); G1 for many paths in one read |
| `directory` | `Tree`, `Continue` | G12; U8 (emptiness) and G16 (completeness) for folder rows; U9 to finish under commits |
| `catalog` | `Flat`, `Aggregate` | G12; U1 (one filter); U9 to finish under commits |
| `filtered_tree` | `Report(tree)` | U1, U2, U6, pinned reports; U3’s strict half for the filters that keep symlinks (“Hide ignored” alone, and an age band) |
| `grouped_tree`, if step 0.5 keeps it | `Report(tree)` per group: a type group under U2’s `group_ids`, the Symlinks group under `kinds = [symlink]` | U1, U2, pinned reports; U3’s strict half for the Symlinks group and the age bands |
| `recent` | `Report(recent)` with no sort | G9 (#235), U1, U6 (prefix), pinned reports; G11 for the ignored folders it lists |
| `navigation` | Two `Report`s with the summary, extensions, and types views, one at the logical and one at the canonical extension level, since U4’s level is a field of `Selection`; and one `summary` per preset group (U2) and per recency window | U1, U2, pinned reports; U4 (extension level) |
| `rollup` | `Report` with the tree, extensions, and types views, under a node | U6, U8, G16, pinned reports; U4; the node budget (Q16). No dominant key per node: an accepted difference (decision 3) |
| `diagnostics` | `Diagnostics`, `state()` | None |

Change following uses fdu’s journal: impact polls bounded by the caller (core item 6),
exact changed paths (G2), one read for a dirty batch (G1), and `ChangeCancel` for a
cancelled wait (G7). Observation uses fdu’s own watcher; after G19 and G20 an observer
loss leaves the root readable and stale, which the contract already describes as `ready`
with an `observation_gap` issue.

### A Failed Root

On `main`, a route that meets an inventory error other than a work limit answers 500:
the server registers handlers only for `QueryWorkLimitError` and
`UnsupportedSourceCapabilityError` (the `exception_handlers` of `server.py`’s `app`),
and the contract has no error for a failed provider.
Step 0.1 ports the typed-503 fix from `claude/mb-groundwork-5-typed-503` (`614d4eff2`):
one handler for `InventoryContractError` answers 503 with a stable code,
`inventory_version_moved` with a `Retry-After` header or `inventory_unavailable` without
one; `/api/events` asks the browser to resynchronize with the code as the reason; and
`metab --walk` stops with an error naming it.
It fixes a defect the Python provider has today, and it is the answer Phase 1 needs.

Under fdu, a root whose engine panicked fails closed: the first call raises
`OpenedIndexPanicError` (G26, #234), a subclass of `OpenedIndexError`, and every later
call raises `OpenedIndexError`, fdu’s `state()` included.
The contract’s handle has no `state()` of its own, so a lifecycle phase reaches the host
only inside a read’s result or a change batch, and on such a root the provider can build
neither. It therefore reports no phase: it catches `OpenedIndexError` and raises an
`InventoryContractError` chained from it, from every read and from `changes()`. What the
root then answers is step 0.1’s typed 503:

- every route on it answers 503 `inventory_unavailable` with no retry hint,
  `/api/index/meta` and `/_debug/inventory` included, so nothing ever shows phase
  `failed` for it;
- a live-stream connection whose snapshot read fails receives `fs.resync_required` with
  that code and ends, and step 1.2 has the event bus send the same to every attached
  connection when `changes()` raises an `InventoryContractError`, where step 0.1’s relay
  would restart quietly with its backoff; any other exception from `changes()` keeps
  that log-and-backoff, so a relay bug does not resync every browser on each cycle;
- `metab --walk` stops, naming the code.

It stays failed until the server restarts, unless Open Question 3 decides a reopen.
G26 is not an item of fdu’s must-land list, which places it among the items that can
follow, but the gate’s #242 brings it: #234 sits below #235 in stack #228, and fdu
merges the stack through #242, never #235 alone (its must-land item 3).

### What Metabrowser No Longer Builds

Every workaround the retrospective and the old stack record, with the fdu change that
removes it. States are fdu’s own as of 2026-12-02, at `dab2c3cb`: *merged* into fdu
`main`; *approved*, open in stack #228 with a latest review that approves it; *in
progress*, committed on a branch with no pull request yet; *not started*, followed by
the fdu decision that settles its design where fdu records one; *parked* by decision.

| Workaround in the old stack | fdu fix | State | What Metabrowser does not build |
| --- | --- | --- | --- |
| Five kinds composed from a whole-index `Flat` image: `ImageProjector`, `_build_image`, `COMPOSED_QUERY_TYPES` (#985), and the adapter’s mirror | Native `Report` answers; U1 `fdu-2lvx` (one filter, portable report rows), U2 `fdu-ab6j`, U6 `fdu-uan9` | U1 and U6 not started (Q1); U2 in progress | No image, mirror, or composed kind |
| The journal-patched image (layer 4i, `fd47844cb`) | G1 `fdu-x510`, bounded and impact polls `fdu-bxrr`, G2 `fdu-toux` | G1 and the polls not started; G2 not started (Q4) | No second incremental engine |
| The adapter’s retry loop, its `RETRY_*` constants, and three worker pools | Single-shot reads cannot move; pinned reports `fdu-p7q1`; U9 `fdu-ciw9` for pages | Pinned reports in progress; U9 not started (Q5) | One worker pool, no retry loop |
| The rule that an unpinned first read is not retried (`577c34f23`) | None needed: an unpinned `read()` sees one version | fdu 0.6.0 | Nothing |
| A browser retry machine, `static/inventory-retry.js` (#981), and a three-outcome 503 vocabulary (#976) | U9 (resume by position, Q5) | Not started (Q5) | No retry machine; a route answers the two outcomes of step 0.1, not #976’s vocabulary |
| A supervisor, reopen budget, episodes, healthy window, and re-probe schedule (#519, #975) | G19 and G20 `fdu-61o0` (observation degrades, Q6); G26 #234 `fdu-e0dm` | G19 and G20 not started (Q6); #234 approved | No supervisor; a failed root answers 503 `inventory_unavailable` ([A Failed Root](#a-failed-root)) |
| Catching `BaseException` around a native panic | G26 #234 | Approved | Catches `OpenedIndexError` |
| A reconciling hold and host read-your-writes on refresh (D8, #518) | G8 #233 `fdu-37a3`, and `RefreshReceipt` | Approved | No hold |
| Short-timeout polls, so a cancelled task does not wait out its timeout | G7 #232 `fdu-ete1` | Approved | Uses `ChangeCancel` |
| Rereads split across reads at different versions when a batch exceeds fdu’s projection bound | G1 | Not started | One read per dirty batch |
| An all-dirty reset whenever a removal or `.gitignore` edit touches more paths, with ancestors, than fdu’s dirty-path bound | G2 (Q4) | Not started (Q4) | No snapshot rebuild for a large removal |
| Bounds copied into the adapter | G35 #231 `fdu-bosc` | Approved | Reads `fdu.opened`’s exported bounds |
| Recent as two reports, `ignored=exclude` then `ignored=only`, merged (layer 4l, `13d12fbdf`) | G9 #235 `fdu-lzxo` (Q2) | Approved | One `recent` report with no sort |
| Recent’s `prefix` spelled as anchored globs with every escape continuation (4l) | G10, folded into U6 | Not started (Q1) | No glob translation |
| Window edges spelled as `@seconds.nanoseconds` strings because Python’s `datetime` floors to microseconds (4l) | U1: nanosecond instants in Python | Not started (Q1) | No instant formatting |
| Native report paths escaped again into portable identities | U1: `portable_path` on report rows | Not started (Q1) | No re-escaping |
| A POSIX backslash spelled differently by the two providers | G12 `fdu-q4qg` (Q9): fdu escapes it as Metabrowser’s `canonical_inventory_name` does | Not started (Q9) | No identity translation |
| Ignored folders above Recent rows read in unpinned follow-up lookups checked against the journal (`_ignored_ancestors`, 4l) | G11 `fdu-u5x5` (Q12) | Not started (Q12) | No follow-up read |
| `InventoryFilter.rejects_symlinks` routing filters that keep symlinks away from fdu (layer 4n, `28b3b7a44`) | U3 `fdu-15ie`: its strict half, a selection that names leaf kinds lists them | Not started; its default listing decided separately (Q11) | No routing: the provider names the kinds it lists |
| Type groups composed in the host (none of them mapped), with every symlink in Other | U2: only a file has a classification (Q25); Metabrowser adopts that rule (step 0.4) | U2 in progress | No registry parsing in the host, and no symlink in any type group: symlinks have their own group, on a folder and a Git revision alike |
| Logical extension tallies composed (raw and logical rows differ) | U4 `fdu-dkrn` (Q15): the view level, answered by the walk (Q24) | Not started (Q15) | Nothing |
| A second read to learn that a folder holds no files | U8 `fdu-faqv` | Not started | No emptiness probe |
| Folder totals shown as exact over an unreadable descendant | G16 `fdu-0gyj` | Not started | No withheld totals |
| A rollup that walks the subtree per request, and an open node-budget decision (D22) | U6, the node budget `fdu-g27f` (Q16), U4 | Not started (Q1, Q16, Q15) | No host rollup cache over fdu |
| The treemap’s dominant extension per node | U10 `fdu-v6cq` | Parked (Q18) | No per-folder colouring under fdu: an accepted difference ([decision 3](#decisions)) |
| Report walks that hold the index guard and stall every commit | Pinned reports `fdu-p7q1`; pinned pages `fdu-v19o` | Pinned reports in progress; pinned pages not started | No host throttling of reads |
| A fallback to composition when a report hits the work ceiling (`recent_ceiling_fallbacks`) | #224 (charge what was read); A3 `fdu-6wo3`; the report maximum `fdu-9q1b` (Q10) | #224 merged; A3 not started (Q13); the report maximum not started (Q10) | A refused report answers `QueryLimitProjection` |
| Per-row cost and the binding validating rows it built | #222, #225, #226, #227; the columnar accessor `fdu-g20s` | Merged; the accessor parked (Q18) | No host row cache |
| The memory of the opened index | A4 `fdu-moka`, A5 `fdu-xp09`, A6 `fdu-5d6e`; A3 | A4 to A6 in progress on branches; A3 not started (Q13) | Nothing |
| Rewriting the registry to schema 4 (a 4g shim) | #218 `fdu-qz8h` | Merged | Passes its registry as it is |
| A refused watch that named the root and dropped errno | #218 `fdu-b827` | Merged | Nothing |
| Reopening unobserved after `EACCES` (a 4g shim) | #219 `fdu-idcf`; G20 for kqueue and link-following scopes; `fdu-e5z2` for a directory made readable outside Linux | #219 approved; G20 not started (Q6); `fdu-e5z2` not started | Nothing |
| Hiding reconciled observation gaps (a 4g shim) | #220 `fdu-vcr1` | Approved | Nothing |
| A directory that arrives after the watch limit is silently unwatched (G21) | #220 (`c676f62d`, `fdu-30of`) | Approved | Nothing |
| The discovery budget’s edge: the Python provider stops at `max_files` retained files although none was refused (`mb-8lc3`), and #508 pinned that | fdu’s discovery rule: a stop only when an admissible file is refused after retaining `max_files` (its `resource_budget` issue, `engine_contract.rs`) | Merged | The Python provider adopts fdu’s rule (step 0.6) |
| A query’s work-budget edge | Q8: fdu stays complete until work is refused; #230 states it | Approved | Nothing: the Python provider already answers whole at equality; step 0.6 pins it with one conformance case |
| No `.gitignore` applied outside a repository, where fdu applies every one below the root | Q7: fdu’s rule; #230 states it | Approved | The Python provider adopts fdu’s rule (step 0.6, [decision 4](#decisions)) |
| Rules above a served subdirectory of a repository | G14 `fdu-qxjo` | Not started (Q7) | A known difference until it lands: the provider cannot detect it |
| The sdist failing on current stable Rust, and `no-build-package` to stop the fallback build | #236 | Merged | Nothing new; whether to keep the guard is an open question |
| A provider selection surface: a flag, a `config.yml` key, availability checks (#982) | Not an fdu gap | — | The existing variable only |

### Components

**Metabrowser:**

- `inventory_engine/contract.py`: complete-or-limit filtered trees, the filter’s rules,
  type groups by registry id that hold files only, a kind selection, the per-read and
  `prioritize` bounds and the replacement rule from fdu, the discovery-budget edge and
  the ignore rule outside a repository, the settled phases, a lifecycle change the
  provider can read in the change feed, and, in Phase 1, the typed unsupported
  projection.
- `inventory_engine/providers/python_inventory.py`, and `tree.py` and `walker.py` for
  the ignore rule: the same rules; no filtered-page memo; no symlink in Other.
- `inventory_outcome.py` (step 0.1, #1006, ported from the typed-503 branch) and
  `server.py`’s handler: the typed 503 answers.
- `tree_groups.py`, `file_type_filters.py`, `server.py`’s navigation query,
  `git/tree_source.py`, `git/content_routes.py`, `file_type_match.py`, the diff
  sidekick, and `static/tree-filter-model.js`: the Symlinks group, and presets by
  registry group id.
- `events_route.py` and `events.py`: a pending-tally sample that fits one read, with a
  bounded child count; the phase on `fs.snapshot` and `capability.update`, and the
  stream’s follower (step 0.7); and, in Phase 1, the resync when `changes()` raises an
  `InventoryContractError`.
- `walk.py` and `cli/walk_cli.py`: text-mode `metab --walk` through the coordinator, and
  `--stream` through the provider’s change feed.
- `inventory_engine/providers/fdu_inventory.py` (new): translation only.
  A structural test asserts that it imports nothing from the Python provider.
- `inventory_engine/factory.py`: one `InventoryProvider` entry, imported only inside its
  branch.
- `tests/test_inventory_provider_contract.py`: semantic conformance for every factory.
- `tests/provider_differences.py` (new): the shrink-only expected differences, one entry
  per golden command.
- `pyproject.toml`, `uv.lock`, `uv.toml`, `SUPPLY-CHAIN-SECURITY.md`, and `vendor/fdu`:
  the optional `fdu` extra and its source reference.
- `docs/project/architecture/arch-inventory-engine-fdu.md` (new), as
  [Adding a Provider](../../architecture/arch-inventory-provider.md#adding-a-provider)
  requires, and the contract’s Consumer Mapping, which each step keeps current.

**fdu:** nothing beyond its own plans.
The four items Metabrowser asked fdu to move into its must-land list are there now, by
fdu’s Q24, and [decision 1](#decisions) records the request.

### API Changes

All of these are internal contracts that change everywhere in one commit:

- **Phase 0:**
  - A route that meets an inventory error answers a typed 503, `inventory_version_moved`
    or `inventory_unavailable`, instead of 500 (step 0.1).
  - `FilteredTreeQuery` and `GroupedTreeQuery` lose their continuations, and their
    projections are complete or `QueryLimitProjection` (step 0.3).
  - `InventoryFilter` and `TreeGroupFilter` gain a kind selection; Group by type lists
    symlinks in a Symlinks group of their own, after Other, on a folder, a Git revision,
    and the diff sidekick’s `group=type:symlinks`; and `NavigationQuery.presets` names
    registry groups (step 0.4).
  - `GroupedTreeQuery` may go, by a measurement that counts 0.4’s Symlinks group; a
    `ReadRequest` and a `PriorityRequest` are bounded as fdu bounds them, `prioritize`
    replaces the priority set, and `/api/diagnostics/pending-tallies` reports a bounded
    child count (step 0.5).
  - The discovery-budget edge and the ignore rule outside a repository follow fdu (step
    0.6).
  - Text-mode `metab --walk` reads through the coordinator; `metab --walk --stream`
    prints what the live feed sends from the selected provider until discovery settles;
    `fs.snapshot` reports the lifecycle phase its read saw and `capability.update` the
    phase of the change that sent it; and a change of lifecycle phase that the provider
    can still read is a change batch (step 0.7).

  Each change a user can see gets a changelog fragment.

- **Phase 1:** the typed unsupported projection; `fdu` as a value of
  `METABROWSER_INVENTORY_PROVIDER`; and, with U9, `directory` and `catalog`
  continuations that resume by position for both providers, so the host’s whole-assembly
  restart goes.

No change reaches the macOS app’s contract
([arch-app-contract.md](../../architecture/arch-app-contract.md)).

## Implementation Plan

Each phase is at most eight pull requests.
A step that needs another either stacks on it in one formal stack or starts from `main`
once it merges. Every pull request passes `make verify` and carries the changelog
fragments of the beads it closes.

### Phase 0: Align the Contract, Then Vendor fdu

**Starts now.** Python is the only provider, and steps 0.1 to 0.7 need nothing from fdu:
each is justified by the Python provider alone or by a rule fdu has decided.
Step 0.8 waits for fdu’s stack #228 to merge into fdu `main`. Each step is one pull
request, and a step waits only for the steps it needs:

- 0.2’s conformance registry comes before the steps that add rules to it, 0.3, 0.6, and
  0.7;
- 0.3, 0.4, and 0.5 follow one another, since 0.3 sets the shape 0.4 edits, and 0.5
  counts 0.4’s groups and presets and decides `GroupedTreeQuery` on a load that includes
  0.4’s Symlinks group;
- 0.1 and 0.8 need no other step.

So 0.2 to 0.5 are one formal stack.
0.6 and 0.7 are not layers of it: each is based on `main` and lands after 0.2 merges,
updated from `main` first, so that its conformance case is written in 0.2’s registry.
On top of 0.5 instead, 0.6 would wait for three steps it does not need.
0.1 and 0.8 each start from `main`. Bead `mb-n6ih`’s step beads carry exactly these
dependencies.

- [x] **0.1 An inventory error answers a typed 503** (`mb-afth`, merged in pull request
  #1006). Port `claude/mb-groundwork-5-typed-503` (`614d4eff2`) onto `main`, with its
  changelog fragment, its golden `cli-api-inventory-moved.txt`, and its documentation:
  [A Failed Root](#a-failed-root) says what it answers.
  It adds none of #976’s other outcomes, no re-probe hint, and no browser retry machine.

- [x] **0.2 Conformance asserts semantics** (`mb-1q35`, merged in pull request #1009).
  Python-exact values move to `tests/test_python_inventory_provider.py`; the registry
  asserts meaning and bounds (#508’s idea, rebuilt), and its registration check runs in
  both directions, which registers the age-band case that was never registered (from
  `f3b17e199`). This comes before 0.3, 0.6, and 0.7, so each rule they add or change
  lands once, as a semantic case.
  The goldens’ provider name waits for step 1.5, the first step a second provider can
  fail.

- [ ] **0.3 Filtered and grouped trees are complete or limited, and the contract owns
  the filter’s rules** (`mb-r6b0`). Port `claude/mb-groundwork-3-contract-filters`
  (`d4b11b248`, one commit on an older `main`) without
  `InventoryFilter.rejects_symlinks`, whose place step 0.4’s kind selection takes.
  It brings:
  - **The filter’s rules into the contract,** with no change in behaviour:
    `recency_cutoff_ns`, `band_cutoff_ns`, and `floor_ns` cut the filter’s windows, and
    `window_cutoff_ns` the navigation tally’s; `extension_matches_by_suffix` and
    `bounded_count` replace the Python provider’s private copies;
    `fs_paths.is_logical_extension_component` names the component rule; and a structural
    test holds the provider to them.
  - **Complete or limited trees:** `FilteredTreeQuery.after` and `max_rows`,
    `GroupedTreeQuery.max_rows`, `group_query`’s `after`, the projections’ `next_page`,
    the filtered-page memo, `assemble_grouped_tree`, the filtered half of
    `assemble_tree_pages`, and `InventoryRuntime.grouped_tree_admission` go, and a kept
    folder row describes the selection alone.
    Confirm first that no route returns such a continuation to a client.
  - **The three contract fields nothing sets or reads:**
    `InventoryFilter.type_families`, `NavigationProjection.valid_until_ns`, and
    `RecentProjection.valid_until_ns`, with the contract document’s sentence on
    `valid_until_ns`. No other field qualifies: the others no route reads are the state
    and work facts the contract document defines and the tests assert, the scope flags,
    which the scope fingerprint in the inventory ETags reads, and `count_cap`, whose
    default bounds each count.

  The step ports and deletes, and keeps `GroupedTreeQuery` as a complete-or-limited
  kind. Whether the kind stays at all is decided at the start of step 0.5, once 0.4’s
  Symlinks group exists to be counted.

- [ ] **0.4 Type groups hold files only, symlinks have their own group, and presets are
  registry ids** (`mb-pxgs`). Decisions 2 and 5. A type group holds the files the
  registry classifies into it, and Other the files it does not recognize, never a
  symlink. Group by type ends with a Symlinks group, after Other, holding the symlinks
  the filter keeps, with its own count, so every kept entry lands in exactly one group
  on every surface that groups by type:
  - **The contract.** `InventoryFilter` and `TreeGroupFilter` gain a kind selection that
    mirrors U1’s `kinds`: naming none keeps today’s selection, and naming the symlink
    kind alone keeps only symlinks.
    A `TreeGroupFilter` then selects by type group, age band, or kind (`contract.py`),
    and the Symlinks group selects by kind.
    The Python provider stops placing symlinks in Other (`_group_type_id` and
    `_filter_matches` in `python_inventory.py`).
  - **A folder.** `tree_groups.py` adds the group after Other.
    It is no registry display group, so `FILE_TYPE_GROUP_DISPLAY_ORDER` and the type
    filter’s presets do not gain it.
    The grouped read carries it as one more group, and the comment beside
    `MAX_TREE_GROUPS` counts it.
    The browser looks for a revealed symlink in `type:symlinks` first
    (`likelySectionKey` in `static/tree-filter-model.js`), which changes the `reveal`
    block of `cli-ui-files-group-by.tryscript.md`.
  - **A Git revision.** A symlink blob is a symlink, not a file classified by its name.
    The revision’s blob index keeps each blob’s mode, which `iter_ls_tree_records`
    yields and `_index_blob_records` drops today (`git/tree_source.py`). Group by
    (`groups_for` in `git/content_routes.py`) and `_git_base_matches` then place a
    mode-`120000` blob in Symlinks and in no type group, and the revision’s type tallies
    count files only. `tests/golden/cli-git-pin-groups.txt` changes: `links/to-readme.md`
    leaves Documentation (`group=type:docs`) for Symlinks.
  - **The diff sidekick.** `group=type:symlinks` keeps the changes with a symlink on
    either side, and a symlink side is in no type group: `change_in_type_group`
    (`file_type_match.py`) reads each side’s `entry_type`, and the sidekick
    (`builtin_plugins/diff/sidekick.py`) matches the Symlinks group by kind rather than
    asking the registry.

  `NavigationQuery.presets` becomes a tuple of registry group ids, since
  `FILTER_TYPE_PRESETS` is already built from the registry’s groups
  (`file_type_filters.py`), so no provider reads a preset as `(id, values)`. Under fdu a
  type group is U2’s `group_ids`, the Symlinks group is `kinds = [symlink]` with no
  classification (Q25), and each preset tally is one `summary` under its group.
  A changelog fragment, and the diffs of the two goldens above and of
  `cli-api-tree-groups.tryscript.md` read.

- [ ] **0.5 One read fits fdu’s bound, and `prioritize` replaces** (`mb-ta8h`). The step
  starts by deciding `GroupedTreeQuery`, which comes first because the bound counts its
  groups, and which waits for 0.4 because Group by type’s load includes the Symlinks
  group, which needs 0.4’s kind selection.
  The decision rests on a paired measurement on the tree `build_corpus` makes at the
  larger size in `BENCHMARK_SIZES` (`Makefile`), which its fixed seed makes the same
  every time (`devtools/bench_serving.py`;
  [Scale Benchmark](../../../benchmark-scale.md)). Time Group by type, the Symlinks
  group included, and Group by age, each as one `grouped_tree` and as one
  `filtered_tree` per group in one read, interleaved in one run.
  Delete `GroupedTreeQuery` and `MAX_TREE_GROUPS`, which leaves eight kinds, unless the
  grouped read is faster by more than the run’s spread between repeats.
  Record the figures beside the decision either way; if the kind stays, they replace the
  figure beside `MAX_TREE_GROUPS`, whose tree nobody can rebuild.

  A read then holds at most a new contract constant of projections, counted as fdu
  counts them: each query counts as the fdu projections the
  [projections table](#fdu-projections-per-kind) gives it.
  A read’s entry queries are one lookup (G1); each group of a grouped tree, if the kind
  stays, is one; a navigation query is two, one report per extension level, because U4’s
  level is a field of `Selection`, plus one per preset and per recency window; every
  other query is one.
  - `/api/diagnostics/pending-tallies` samples only as many paths as fit one read, at
    two projections plus one per path, so `PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT` falls
    to fit. It asks each path for one page of `INVENTORY_TREE_PAGE_ROWS` children, where
    today it asks for `budget.max_files` and ignores `next_page`, and reports
    `direct_children` as that page’s count with a flag saying the page has more.
  - The step checks every other consumer’s request against the bound, the shell page’s
    first tree among them.
  - Each `prioritize` call replaces the provider’s priority set, the rule #230 states
    for fdu; a hint changes when work happens, never an answer.
    `max_depth` stays: fdu ignores it until G37 adds a depth, which is a cost
    difference.

  Each bound names its fdu source beside its constant, or says it has none, and Phase
  1’s job holds it to that source:
  - the new projections-per-read constant: `MAX_READ_PROJECTIONS`;
  - `MAX_QUERIES_PER_READ`, which caps a read’s entry queries: G1’s batched-lookup
    maximum, which fdu has not fixed, so the job holds the contract’s bound within it
    once G1 lands;
  - `MAX_CHANGE_PATHS`: `MAX_DIRTY_PATHS` today and G2’s bounded lists after G2; it must
    admit every impact fdu delivers, so the provider never turns one all-dirty, and stay
    within `MAX_QUERIES_PER_READ`, so one read rereads a batch;
  - a new `PriorityRequest` bound: `MAX_PRIORITY_PATHS`;
  - `MAX_COMMAND_PATHS`, then for refresh alone: `MAX_REFRESH_PATHS`;
  - `INVENTORY_TREE_PAGE_ROWS` (`settings.py`): `MAX_PAGE_ROWS`; a provider may end any
    page early with a continuation, which every consumer follows or reports;
  - `MAX_TREE_GROUPS`, if the kind stays: none, since fdu counts a group as one
    projection.

- [ ] **0.6 The budget edges and the ignore rule follow fdu** (`mb-bxty`). The Python
  provider reports `truncated`, `budget` coverage, and a `resource_budget` issue only
  when discovery refused an admissible file after retaining `max_files`, as fdu’s
  `resource_budget` issue states its rule, closing `mb-8lc3`, where a tree of exactly
  `max_files` files reports a stop (`python_inventory.py`, after the boot walk).
  A query’s `max_work` edge already matches Q8, which #230 states: the Python provider
  answers whole at equality and refuses only past it, and one conformance case pins it.
  For a root outside a Git repository, the Python provider applies the `.gitignore`
  files at or below the root and none above it (decision 4): `build_gitignore_check`
  (`tree.py`) roots its filter at the served root where it finds no enclosing
  repository, instead of ignoring nothing, and `build_gitignore_check_for` (`walker.py`)
  stops returning no check there.
  Inside a repository nothing changes, and rules above a served subdirectory stay G14’s
  known difference. Each rule is a contract statement with one conformance case, and the
  ignore rule has a changelog fragment.

- [ ] **0.7 `metab --walk` reads the selected provider** (`mb-iyu7`). Decision 6. JSON,
  YAML, and text with a filter already read through the coordinator
  (`build_tree_envelope` in `walk.py`, through `inventory_provider_from_environment`).
  Text with no filter (`walk_report`, through `walk_collect`) and `--stream`
  (`stream_dump_lines`, through `stream_entries`) still drive the Python walker.
  - Text with no filter renders from the same coordinator read as JSON.
  - `--stream` prints what `/api/events` sends one connection, from the selected
    provider. It opens the runtime as `build_tree_envelope` does and reads through the
    live feed’s own snapshot and change projection (`_EventBus` in `events_route.py`):
    the snapshot’s entries, then each `fs.change` operation, one record per line,
    answering `fs.resync_required` with a new snapshot as the browser does.
    `stream_entries` and its walker path go.
    Its docstring (`walk.py`), which says the stream mirrors the server’s `fs.change`
    upserts, and the user guide’s `--stream` line (`docs/reference-cli.md`), which says
    it gives walker records as the live feed sends them, are corrected to say what it
    now prints.
  - The stream ends at the first settled phase that the snapshot’s own read or a later
    change reports. The settled phases are the set `build_tree_envelope` waits for,
    `ready`, `watching`, `stopped`, and `failed`, which the contract names once
    (`SETTLED_PHASES`) and `build_tree_envelope` then reads.
    Waiting for a later change alone would hang: discovery can settle before the
    snapshot is read, the bus forwards no change a connection’s snapshot already covers
    (`_change_is_covered`), and the runtime runs with its watch off, so no later change
    comes.
  - The phase is therefore on the wire.
    `fs.snapshot` gains the phase its read saw, which `_read_snapshot` has in its final
    read’s state; `complete` cannot stand in, since a root stopped by its budget is
    settled and incomplete.
    `capability.update` reports the phase of the change that sent it, never a later
    read’s, so the stream cannot end ahead of a change the relay has not yet projected.
  - The contract lacks one capability for this.
    It allows a state-only change batch but does not require one, so nothing promises a
    follower that the end of discovery reaches `changes()`. The step states that a
    change of lifecycle phase that the provider can still read reaches `changes()` as a
    batch that marks diagnostics dirty or is a reset.
    A handle that can no longer read its state raises from `changes()` instead
    ([A Failed Root](#a-failed-root)), and `close()` ends the stream rather than
    reporting `stopped`. The Python provider already sends a batch when discovery ends
    (the boot walk’s last `CapabilityUpdate`) and when discovery fails, and fdu commits
    one as a `StateTransition::IndexState`. One conformance case follows discovery to
    its settled phase, both complete and stopped by its budget, and a Python provider
    test follows a discovery failure to `failed`.
  - Neither provider fixes the order in which discovery commits entries, or how far it
    has got when the snapshot is read, so the record sequence differs by provider and by
    run. The `--stream` goldens therefore pin what the contract fixes: each path’s last
    record, sorted by path, which is its settled entry, and the stream’s end.
    One golden case streams a tree small enough to settle before its snapshot is read,
    and a route test settles discovery before it follows, so the end at the snapshot is
    pinned whatever the timing.
    Under the fdu job the goldens then exercise fdu, with no entry in the differences
    list.

  The walk goldens’ diffs are read, and the Consumer Mapping says that every mode of
  `metab --walk` reads the provider.

- [ ] **0.8 Vendor fdu at stack #228’s merge** (`mb-gkaf`). Waits for stack #228, now
  #219 to #235 and #242, to merge into fdu `main`. Land `vendor/fdu` as a source
  reference that nothing builds, imports, or ships, for reading the engine and preparing
  upstream fixes against the commit Phase 1 will build on, which is the reason
  `8963dd16e` gives. Port `claude/mb-groundwork-vendor-fdu` (`8963dd16e`) with its pin
  test, tool exclusions, and documentation, pinned to that merge commit rather than to
  `v0.6.0`. No tag names that commit, so the pin test records the commit alone until 1.1
  ties it to a release.

### Phase 1: A Native fdu Provider, Opt-In

**Starts when** one fdu release carries every item on fdu’s list
[Must Land Before an Embedder Integration Is Rebuilt](https://github.com/jlevy/fdu/blob/dab2c3cb4b3f8f2ff987a2de9c93be52fa42e555/docs/project/specs/active/plan-2026-11-30-fdu-query-semantics-paging-observation.md#must-land-before-an-embedder-integration-is-rebuilt)
at `dab2c3cb`, which fdu’s Q24 extended with U9, U4’s view level, G11, and U3’s strict
fix at this plan’s request ([decision 1](#decisions)). That is exactly, in fdu’s order:

1. stack #228 through #220: #219 and #220, above the six layers already merged;
2. decisions Q1 to Q9, all taken, with #230 stating Q7’s and Q8’s rules;
3. the public-types step (`fdu-o7xt`, #242), which brings every layer of stack #228
   below it, #234 (G26) among them, since fdu merges the stack through #242, never #235
   alone;
4. pinned reports (`fdu-p7q1`);
5. G12 (`fdu-q4qg`);
6. U1 (`fdu-2lvx`), U2 (`fdu-ab6j`), and U6 (`fdu-uan9`);
7. G9 (#235, `fdu-lzxo`);
8. G1 (`fdu-x510`), bounded and impact-only polls (`fdu-bxrr`), G2 (`fdu-toux`), G7
   (#232, `fdu-ete1`), and G8 (#233, `fdu-37a3`);
9. G19 and G20 (`fdu-61o0`);
10. G16 (`fdu-0gyj`), U8 (`fdu-faqv`), and U3’s strict fix (`fdu-15ie`: a selection that
    names leaf kinds lists them);
11. G35 (#231, `fdu-bosc`);
12. U9 (`fdu-ciw9`);
13. U4’s view level (`fdu-dkrn`), answered by the walk;
14. G11 (`fdu-u5x5`).

The list is the same at #223’s later head `5fb051c5`, where item 13 records that the
maintainer confirmed U4’s split on 2026-12-02: the view level must land, and maintained
keys follow
([#223 at `5fb051c5`](https://github.com/jlevy/fdu/blob/5fb051c52e7a380e0223f9b730f2251c657324e1/docs/project/specs/active/plan-2026-11-30-fdu-query-semantics-paging-observation.md#must-land-before-an-embedder-integration-is-rebuilt)),
as a cost item in [Phase 2](#phase-2-close-the-differences).
Bead `mb-8ujo`.

- [ ] **1.1 The `fdu` extra.** An optional, CPython-only extra pinned to that release;
  `uv.lock`; while the release is younger than the cool-off, its
  `[exclude-newer-package]` entry in `uv.toml`, as `kpress` and `softschema` have; a row
  in
  [Audited First-Party Exceptions](../../../../SUPPLY-CHAIN-SECURITY.md#audited-first-party-exceptions)
  with the release’s SBOM reviewed; `vendor/fdu` moved to the release’s tag, with the
  pin test holding the submodule, the extra’s pin, and the release equal.
  The release review confirms that `fdu.opened.OpenedIndexPanicError` exists in the
  pinned release, which [A Failed Root](#a-failed-root) needs.
  Ported from 4g (`663fe42b9`) and the install-cost evidence’s recommendations.
- [ ] **1.2 The handle.** `InventoryProvider` gains `fdu`. Open, state, `changes` over
  impact polls with `ChangeCancel`, `refresh` through `RefreshReceipt`, `prioritize`,
  and `close`; a failed root as [A Failed Root](#a-failed-root) describes, with the
  event bus resyncing every attached connection when `changes()` raises an
  `InventoryContractError`, the class step 0.1’s `_resync_unprojected` already handles
  for a failed projection, and keeping its log-and-backoff for any other exception; the
  `entry`, `directory`, `catalog`, and `diagnostics` kinds.
- [ ] **1.3 Resume by position.** With U9, a `directory` or `catalog` continuation
  resumes by position for both providers, and the host’s whole-assembly restart
  (`_MAX_ASSEMBLY_ATTEMPTS`, `_CATALOG_ASSEMBLY_ATTEMPTS`) goes.
  An assembly reports its chain’s first version, so the live stream’s changes after it
  cover every path that may differ.
  `inventory_version_moved` goes too if nothing raises it any longer.
- [ ] **1.4 The report kinds.** `filtered_tree`, `grouped_tree` if step 0.5 kept it,
  `recent`, `navigation`, and `rollup`, each from one read.
  A shape whose fdu item has not landed answers the typed unsupported projection.
- [ ] **1.5 Conformance and goldens under fdu.** `tests/provider_differences.py` and a
  CI job that installs the extra and runs the conformance registry, every golden, and
  the route tests named under [Testing Strategy](#testing-strategy) with
  `METABROWSER_INVENTORY_PROVIDER=fdu`; it also holds each contract bound to its fdu
  source. The goldens stop naming a provider here, the first point where a second one can
  fail them: the inventory harness, the registry, and the goldens serve the provider the
  variable selects, the two goldens that print the provider’s name match it as
  `[PROVIDER]`, one pin golden per installed provider prints it, and
  `test_ci_selects_every_provider_but_the_default` fails for a provider with no CI job.
  These come from `f3b17e199` on `claude/mb-groundwork-2-test-provider`, ported alone,
  without the five records commits beneath it.
- [ ] **1.6 The engine document and a benchmark.** `arch-inventory-engine-fdu.md`, and a
  serving-benchmark run with `--provider fdu` recorded in
  [Scale Benchmark](../../../benchmark-scale.md), as Adding a Provider requires; the run
  records the cost of a dirty batch’s reread, which closes `mb-l2eh`.

### Phase 2: Close the Differences

**Each step starts when** its fdu item is released.
Each fdu bump moves, in one commit, the extra, `uv.lock`, the `uv.toml` entry while the
release is younger than the cool-off, `vendor/fdu`, and the Audited First-Party
Exceptions row; removes the entries the release closes; and lets the strict check fail
on any entry that now passes.
Bead `mb-9umv`.

- [ ] The node budget (Q16, `fdu-g27f`): the rollup under a node.
- [ ] G14: rules above a served subdirectory.
- [ ] Cost items, each a benchmark rerun, with code only where the provider can then ask
  fdu for less: G15 (one `groups` view in place of a `summary` per preset), U4’s
  maintained keys (Q15: canonical keys, and logical keys only if their measured
  cardinality is bounded), G37 (the `prioritize` depth), A3, A4 to A6, pinned pages, and
  the report maximum (Q10).

### Phase 3: Decide the Default

**Starts when** no unsupported or known difference remains, so that only accepted ones
are listed; fdu publishes wheels for every target Metabrowser installs on (musl Linux,
Windows ARM64, and free-threaded CPython are missing; `fdu-8fu0` covers the last); and
the serving benchmark shows no regression against Python.
It is a decision, recorded here, not a stack, and it weighs each accepted difference.
Bead `mb-gnqu`.

## Decisions

The maintainer decided these on 2026-12-01, on review A of this plan’s pull request.

1. **fdu’s must-land list gains U9, U4, G11, and U3’s strict half.** Without them the
   fdu provider cannot serve what the shell reads first or a default view.
   U9: `/api/catalog` asks for `INVENTORY_MAX_FILES` rows, fdu’s `MAX_PAGE_ROWS` caps a
   page, and any commit fails a page chain, so the catalog cannot finish while discovery
   runs. U4: navigation is read by the root `/api/tree`, `/api/index/meta`, and
   `/api/capabilities`, and raw extension tallies would disagree with the filter
   vocabulary, which matches logical extensions.
   G11: Recent includes ignored files by default (`include_ignored` defaults on in
   `server.py`), and the browser marks their ignored folders.
   U3’s strict half: “Hide ignored” alone, and Group by’s age bands and Symlinks group,
   keep symlinks; the default Files view reads `directory` pages, which need no U3. G15
   is not needed: with U2, each preset tally is one `summary` under `group_ids = [g]` in
   the same read, which fdu’s G15 section states equals its `groups` row, so G15 is a
   cost item in Phase 2. fdu took this as its Q24 on #223, so its must-land list at
   `dab2c3cb` carries all four, U4 as the view level the walk answers, and Phase 1’s
   gate is that list.
2. **Type groups classify files only, and symlinks are listed and counted on their
   own.** This is fdu’s rule (U2: only a file has a classification), which fdu kept as
   its Q25. The Python provider stops placing every symlink in Other in step 0.4, so
   both providers agree before the shared golden corpus runs.
3. **Under fdu, the treemap does not colour a folder by its dominant extension.** U10
   stays parked in fdu, which records this decline under its Q18. This is an accepted
   difference, not a workaround: under fdu every folder node’s `dominant_ext` is empty,
   so a solid folder’s treemap cell draws with no type colour, and folders of equal size
   no longer sit together by type (`extensionOf` and `typeKey` in `treemap-layout.js`).
   The Python provider keeps both.
   The differences list carries it as an accepted entry, and Phase 3 weighs it rather
   than waiting on it.

fdu’s
[decisions](https://github.com/jlevy/fdu/blob/dab2c3cb4b3f8f2ff987a2de9c93be52fa42e555/docs/project/specs/active/plan-2026-11-30-fdu-query-semantics-paging-observation.md#decisions-both-plans)
at `dab2c3cb` hold Q18, Q24, and Q25.

The maintainer decided these on 2026-12-02, on review B of this plan’s pull request,
each chosen from options put to them.

4. **Outside a Git repository, Metabrowser follows fdu (Q7).** For a root outside a Git
   repository, Metabrowser applies the `.gitignore` files at or below the root and none
   above it, as fdu does there.
   Inside a repository nothing changes: Metabrowser still finds the enclosing repository
   (`_find_git_root` in `tree.py`) and applies its rules as before, and the rules above
   a served subdirectory stay G14’s known difference.
   fdu detects no repository at all, so its ignored set depends only on the tree under
   the root; that is fdu’s rule, and Metabrowser does not adopt it.
   This closes Open Question 1, and step 0.6 adopts it for the Python provider, so the
   providers agree outside a repository and Phase 1 lists no difference for it.
5. **Symlinks have a Symlinks group of their own, after Other, everywhere.** The
   maintainer chose the option “A separate group after Other, everywhere: working tree
   and Git revisions. The contract gains a kind selection so the group can be filtered.”
   The group’s place after Other and the contract’s kind selection are therefore the
   maintainer’s choice, and step 0.4 designs how each is built.
   The decision settles decision 2’s reading for Group by type on every surface that
   offers it, a Git revision included, where a symlink blob is a symlink, not a file
   classified by its name; this plan reads “everywhere” to include the diff sidekick.
   Step 0.4 builds it.
6. **`metab --walk --stream` reads the selected provider’s change feed,** so it prints
   what the live feed sends under fdu as under Python.
   Step 0.7 builds it, replacing the stream’s walker path.

## Testing Strategy

- **One golden corpus, two providers.** The goldens are the parity evidence for every
  inventory route the
  [Parity Registry](../../architecture/arch-parity-registry.md#routes) covers.
  They run unchanged under each provider: the default jobs on Python, one job on fdu.
  `tests/provider_differences.py` keys each entry by golden and command, never by whole
  golden, and gives its fdu bead and its kind:
  - *unsupported*: the command must print the typed unsupported answer naming that bead;
  - *known*: the command’s output differs, for a shape the provider cannot detect (G14);
  - *accepted*: the command’s output differs, by decision (decision 3).

  The fdu job requires every unlisted command to pass and every listed one to answer as
  its entry says, so a listed command that passes fails the job, and the list only
  shrinks. A rule both providers adopt changes the golden in the same commit, and its
  diff is read, never regenerated blind.

- **The routes no golden covers.** The Parity Registry exempts `/api/events`, because
  the stream never ends and leaves no envelope to pin, and `/_debug/inventory`, because
  its work counters carry wall and CPU times; both exemptions stand under fdu.
  Their fdu evidence is the conformance registry’s change cases (changes after a
  version, a cancelled wait, a dirty batch reread in one read, `all_dirty` past G2’s
  bounds, and an observer loss as `observation_gap`) and the route tests
  `tests/test_browser_events_route.py` and `tests/test_inventory_debug_route.py`, which
  the fdu job runs too.

- **Conformance is semantic.** Every case in the
  [conformance registry](../../architecture/arch-inventory-provider.md#provider-conformance-registry)
  runs against every factory, and asserts meaning and bounds rather than one provider’s
  values.

- **The provider only translates.** A structural test that the fdu provider imports
  nothing from the Python provider; one that it reads every bound from `fdu.opened`; one
  that a request makes exactly one `read()`; and one that, for each consumer’s request,
  the number of projections the fdu provider sends equals the contract’s count (step
  0.5).

- **Churn.** A writer that commits while reads run: every single-shot read answers, and
  after U9 every paged assembly completes.
  U9 guarantees each stable entry exactly once, not one version’s answer, so the test
  also rereads every path `changes(first..last)` names at the last version and asserts
  that the assembled answer, so corrected, equals one version’s answer.
  The retrospective’s churn probe becomes this test.

- **Observation.** fdu’s own tests own its watcher; Metabrowser’s cases check that an
  observer loss shows as `ready` with an `observation_gap` issue and that the stream
  keeps serving reads.

## Rollout Plan

- **Phase 0** changes nothing for fdu users: there are none.
  Python users see its changes in the changelog: a typed 503 where a route answered 500,
  symlinks in a group of their own under Group by type, on a folder and a Git revision,
  the budget edge, the ignore rule outside a repository, and `metab --walk --stream`
  printing what the live feed sends.
- **Phase 1** ships fdu behind the variable and the extra.
  Nothing installs fdu unless a person asks for the extra, and nothing imports it unless
  the variable selects it.
- **`vendor/fdu`** lands in step 0.8 at the fdu `main` commit where stack #228 merged,
  moves to the release tag Phase 1 installs, and then to each later release in the
  commit that bumps the extra.
  It always names the source of the fdu that Metabrowser builds against.
- **The default** changes only by the Phase 3 decision.

## Salvage From the Old Stack

Ideas and files worth carrying, each into the step named.
Everything else in the old stack’s 17 pull requests, listed under
[References](#references), and the unpublished layers 4i to 4n is superseded by an fdu
item above or not needed.

| Source | File or commit | Idea | Goes into |
| --- | --- | --- | --- |
| `claude/mb-groundwork-5-typed-503` | `614d4eff2` | Typed 503 answers for a moved version or an unavailable inventory, and the live stream’s resynchronization | 0.1 |
| #508 | `tests/test_inventory_provider_contract.py` | Conformance that asserts semantics and bounds | 0.2 |
| `claude/mb-groundwork-2-test-provider` | `f3b17e199` alone, not the records commits beneath it | The registry’s two-way registration check; the provider selected from the environment, goldens that match its name, one pin golden per provider, and the CI-selection test | 0.2 for the check, 1.5 for the rest |
| `claude/mb-groundwork-3-contract-filters` | `d4b11b248` | Complete-or-limit filtered and grouped trees, the contract owning the filter’s rules, and the three unused fields | 0.3, without `rejects_symlinks`, whose place 0.4’s kind selection takes |
| `claude/mb-groundwork-vendor-fdu` | `8963dd16e`: `.gitmodules`, `tests/test_vendored_source.py`, the tool exclusions | Vendored source that nothing builds, with a pin test | 0.8 |
| #985 (4g) | `inventory_engine/providers/fdu_inventory.py`, `tests/provider_differences.py`, the `fdu` extra and CI job | The native core, the expected-differences list, packaging | Phase 1, without composition, retries, or pools, and with the list kept per command |
| 4l, 4n | `13d12fbdf`, `28b3b7a44`, `tests/test_fdu_native.py` | Native Recent and filtered trees; the combination test comparing them with Python | 1.4, without the follow-up read and the symlink routing |
| Retrospective evidence | `install-cost.md` at `c03b53ecf` | Installation cost, platform coverage, and the extra’s workflows | 1.1 |

Three branches carry Python-provider defect fixes that are independent of fdu and of
this plan: `claude/mb-groundwork-6-watch-words`, `claude/mb-groundwork-7-watcher-races`,
and `claude/mb-groundwork-8-gitignore-dir-contents`. Each can land on its own merits.
The fourth, `claude/mb-groundwork-5-typed-503`, is step 0.1.

## Open Questions

1. **Ignore rules outside a repository (Q7).** Closed on 2026-12-02 by
   [decision 4](#decisions): Metabrowser follows fdu.
2. **The typed unsupported answer.** Reuse `UnsupportedSourceCapabilityError`, as this
   plan proposes, or give inventory its own outcome?
   That error means that the active subject does not implement the named capability
   (`source.py`), its reader sentence is “This is not available here.”, and
   `/api/capabilities` would still advertise the feature.
   If it is reused, each provider gap needs a capability name the browser and a
   transcript can tell from a subject gap, and `/api/capabilities` needs to report the
   gap.
3. **A root that panics.** After G26 it fails closed and answers 503
   `inventory_unavailable` ([A Failed Root](#a-failed-root)). Leave it failed until the
   server restarts, as this plan proposes, or reopen it once?
   Bead `mb-6o0l`, under Phase 1, holds the question.
4. **The Python provider’s future.** If fdu becomes the default, is Python kept as the
   reference and fallback where fdu has no wheel?
   The answer decides whether the three independent Python fixes are worth landing.
5. **The records.** Should the retrospective and its evidence come to `main` in a
   records-only pull request, or stay cited by commit as here?
6. **`no-build-package`.** #236 makes the sdist build on stable Rust.
   Keep the guard in `uv.toml`, so a target with no wheel fails fast instead of
   compiling?
7. **Existing beads.** The trees under `mb-hej8` and `mb-r75q` track the old stack and
   its follow-ups. Close them, or re-parent them under this plan’s epic?
   The three adoption gates the superseded pluggable-engine plan named already have a
   home here: `mb-iyu7` is step 0.7; `mb-6o0l` is Open Question 3, under Phase 1; and
   `mb-l2eh`, the host’s cost of rereading facts after a change, is answered by fdu’s G1
   and G2 and closes when step 1.6’s benchmark records that cost.

## References

- [Inventory Provider Contract](../../architecture/arch-inventory-provider.md) and
  [Python Inventory Engine](../../architecture/arch-inventory-engine-python.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md) and the
  [Parity Registry](../../architecture/arch-parity-registry.md)
- Superseded:
  [Inventory Provider Refactor and fdu Adoption](../archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md),
  [Pluggable Inventory Engine](../archive/plan-2026-08-23-pluggable-inventory-engine.md),
  and the
  [2026-08-23 research](../../research/research-2026-08-23-fdu-metabrowser-inventory-engine.md)
- The retrospective and its evidence: branch `claude/mb-groundwork-1-records` at
  `c03b53ecf`, under `docs/project/reviews/`
- fdu: plan pull request [#223](https://github.com/jlevy/fdu/pull/223), stack #228
  ([#219](https://github.com/jlevy/fdu/pull/219) to
  [#235](https://github.com/jlevy/fdu/pull/235), and
  [#242](https://github.com/jlevy/fdu/pull/242)), and
  [jlevy/fdu#215](https://github.com/jlevy/fdu/issues/215), Metabrowser’s integration
  proposal
- The old stack’s 17 pull requests: jlevy/metabrowser #498, #501, #502, #503, #507,
  #508, #518, #519, #520, #975, #976, #981, #982, #983, #984, #985, and #986, on
  `claude/cool-edison-avg57h` and the branches named `claude/cool-edison-avg57h-*`
- Beads: the epic `mb-14ro`, under the effort `mb-8127`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
