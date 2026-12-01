# Feature: Rebuild the Swappable Inventory Backend on fdu

**Date:** 2026-12-01 (last updated 2026-12-01)

**Author:** Drafted with LLM assistance (Claude Opus 5.5) for the maintainer’s review

**Status:** Draft, for the maintainer’s review.
No phase has started.
Phase 0 starts when fdu’s stack #228 merges.
Phase 1 waits for the fdu items named under it, Phase 2 closes one difference per fdu
item as each lands, and Phase 3 is a decision.
The epic is `mb-14ro`.

This plan supersedes
[Inventory Provider Refactor and fdu Adoption](plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md)
and [Pluggable Inventory Engine](plan-2026-08-23-pluggable-inventory-engine.md) for
everything not yet built.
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

- align its contract with the rules fdu has shown to be better;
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
  adopt it (fdu decisions Q7 and Q8, and the complete-or-limit filtered tree).
- The same golden transcripts pass under both providers, apart from a shrink-only list
  of expected differences.
- A seam small enough that swapping the backend costs one factory entry and one provider
  module.

## Non-Goals

- **No compatibility layers.** Nothing translates between an old and a new form of any
  contract, wire shape, or fdu API. Metabrowser builds against one fdu release at a
  time; the contract changes everywhere in one commit, as
  [AGENTS.md](../../../../AGENTS.md#compatibility-and-legacy-code) requires.
- **No workarounds for fdu gaps.** Metabrowser adds no composition, mirror, image, retry
  loop, merge of two reads, identity re-escaping, hard-coded fdu bound, or recovery
  policy around fdu. A gap gets an fdu item; until it lands, the affected shape answers
  typed unsupported under fdu.
- **No change of default provider.** Python stays the default until the decision in
  [Phase 3](#phase-3-decide-the-default).
- **No selection surface beyond the variable.** A command-line flag, a `config.yml` key,
  and the macOS app’s preference (`mb-e9uw`) wait for a consumer that needs them.
- **No provider-neutrality machinery for its own sake.** The perturbing test provider,
  the neutral lane, and the discovery-signal harness of the old stack are not rebuilt:
  fdu is the second implementation, and the conformance registry runs against it
  directly.
- **No Python-provider defect fixes.** The fixes prepared on the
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
cited here at `359e9474`):

- [Query semantics, change following, paging, and observation](https://github.com/jlevy/fdu/blob/359e947413a2bf63318fa8e9164a999565f8e968/docs/project/specs/active/plan-2026-11-30-fdu-query-semantics-paging-observation.md),
  which holds the recommended order, the decisions Q1 to Q23, and the item states;
- [Core efficiency and concurrency](https://github.com/jlevy/fdu/blob/359e947413a2bf63318fa8e9164a999565f8e968/docs/project/specs/active/plan-2026-11-30-fdu-core-efficiency-and-concurrency.md);
- [the upstream gap ledger](https://github.com/jlevy/fdu/blob/359e947413a2bf63318fa8e9164a999565f8e968/docs/project/reviews/review-2026-11-30-embedder-gap-ledger.md),
  gaps G1 to G38, each mapped to a plan item.

Where fdu stood on 2026-12-01, checked against jlevy/fdu:

- **Merged into `main`** (`6f90fac0`): #218 (registry schema 5; a refused watch names
  its path and keeps errno), the cost and accounting fixes #222 and #224 to #227, the
  toolchain and sdist fix #236, its follow-ups #238, and faster CI #237.
- **Approved, open as drafts, in formal stack #228:** #219 and #220 (observe around an
  unreadable directory; retire reconciled gaps; the watch-limit loss G21), #230 (stated
  contracts, including that a resumed tree page always has a row), #231 (exported
  bounds, G35), #232 (a cancellable change wait, G7), #233 (a refresh that finds nothing
  commits at most once, G8), #234 (`OpenedIndexPanicError`, G26), and #235 (recency
  ranking, G9: an explicit sort is strict, and `recent` with no sort ranks gitignored
  files last and reports `ignored_demoted`; report schema `fdu.report/13`).
- **In progress:** the public-types step (Q3, `fdu-o7xt`) and pinned reports
  (`fdu-p7q1`, on `claude/wip-wt-fdu-lock`, 80 commits behind `main`).
- **Decided, not started:** G12, U1, U2 (committed on a branch on the old selection
  type), U6, G1, bounded polls, G2, G19 and G20, G16, U8, U9, and the items fdu lists as
  able to follow.

## Design

### Approach

- **fdu first, translation last.** Phase 1 starts only when the fdu items it needs are
  in a release. The provider then translates a contract query into fdu projections and an
  fdu answer into contract records, and does nothing else.
- **One request, one read.** Each `ReadRequest` becomes one `OpenedIndex.read()` at one
  version. Single-shot kinds cannot move, so the provider has no retry loop; paged kinds
  resume by position once U9 lands (fdu decision Q5).
- **Native or typed unsupported.** A shape fdu cannot answer exactly returns a typed
  unsupported answer naming its fdu item, never a composed or approximate one.
  Each such shape is one entry in a shrink-only list of expected differences.
- **Adopt the better rule.** fdu’s decisions say that the embedder adapts where fdu’s
  rule is better (Q7, Q8) and fdu changes where Metabrowser’s is (Q9). Metabrowser’s
  contract follows those decisions for both providers, so the providers agree by
  construction rather than by translation.
- **Bounds come from fdu.** The provider reads fdu’s exported bounds (#231) and never
  copies one.

### The Provider Seam

The seam is derived from what the routes and the browser consume.
Every inventory-serving route reaches the engine through the coordinator
(`inventory_engine/coordinator.py`), and only the sealed factory
(`inventory_engine/factory.py`) imports a provider.
The route rows below are those the
[Views, Models, and Routes](../../architecture/arch-views-models-routes.md#data-routes)
map lists against the provider contract, and the
[Parity Registry](../../architecture/arch-parity-registry.md) gives each one a golden.

| Consumer | Query kinds it reads | Handle operations |
| --- | --- | --- |
| `/api/tree`: Files, its filters, and Group by | `directory` pages, `filtered_tree`, `grouped_tree`, and `navigation` for the root summary | `read`, and `prioritize` under an undiscovered parent |
| `/api/index/meta`, `/api/index/progress`, `/api/capabilities` | `navigation`, `diagnostics`, and the lifecycle state | `read` |
| `/api/rollup`: Overview and Treemap | `rollup`, `entry`, `diagnostics` | `read` |
| `/api/recent` | `recent` | `read` |
| `/api/catalog`: Quick File, wiki links, Markdown reconciliation | `catalog` pages | `read` |
| `/api/file`: the folder envelope | `entry` | `read` |
| `/api/events`: snapshot and live stream | `directory` pages, `entry` rereads, `catalog` changes, `diagnostics` | `read`, `changes` |
| `/api/activity` and the active tracker | `catalog` by predicates | `read`, `refresh` |
| `/_debug/inventory` | `diagnostics` | `read` |
| `metab --walk` | `directory`, `filtered_tree`, `entry`, `diagnostics` | `read` |

Every kind in the contract’s closed algebra has a consumer, and every handle operation
is called, so the seam is the existing contract: `InventoryBackend.open` returning an
`InventoryHandle` with `read`, `changes`, `refresh`, `prioritize`, and `close`, and the
nine registered query kinds.
The rebuild narrows it in Phase 0 and adds one outcome in Phase 1:

- **Narrowed:** a filtered or grouped tree is complete or limited, never paged, as fdu
  also decided (its query-semantics plan lists a tree that pages under a filter as a
  non-goal). Their continuation fields, the Python provider’s filtered-page memo, and
  `grouped_tree_admission` go.
  Any contract field Phase 0 finds no consumer reading goes too.
- **Added:** one typed unsupported projection, for a shape a provider cannot answer
  exactly. Routes answer it through the existing `UnsupportedSourceCapabilityError`
  handler (`source.py`), so the browser and the parity registry gain no new wire
  vocabulary.

Nothing else crosses the seam: no provider options map, no recovery policy, and no
provider name in any route except the diagnostics that already report it.

### fdu Projections per Kind

| Kind | fdu projection, one read | fdu items before it is exact |
| --- | --- | --- |
| `entry` | `Lookup` | G12 (portable identity); G1 for many paths in one read |
| `directory` | `Tree`, `Continue` | G12; U8 (emptiness) and G16 (completeness) for folder rows; U9 to finish under commits |
| `catalog` | `Flat`, `Aggregate` | G12; U1 (one filter); U9 to finish under commits |
| `filtered_tree` | `Report(tree)` | U1, U2, U6, pinned reports; U3 for filters that keep symlinks |
| `grouped_tree` | `Report(tree)` per group | U1, U2, pinned reports; G15 for type groups; U3 |
| `recent` | `Report(recent)` with no sort | G9 (#235), U1, U6 (prefix), pinned reports; G11 for the ignored folders it lists |
| `navigation` | `Report` with the summary, extensions, and types views | U1, pinned reports; U4 (logical extension level); G15 (preset tallies) |
| `rollup` | `Report` with the tree, extensions, and types views, under a node | U6, U8, G16, pinned reports; U4; the node budget (Q16); a dominant key per node (U10, parked) |
| `diagnostics` | `Diagnostics`, `state()` | None |

Change following uses fdu’s journal: impact polls bounded by the caller (core item 6),
exact changed paths (G2), one read for a dirty batch (G1), and `ChangeCancel` for a
cancelled wait (G7). Observation uses fdu’s own watcher; after G19 and G20 an observer
loss leaves the root readable and stale, which the contract already describes as `ready`
with an `observation_gap` issue.

### What Metabrowser No Longer Builds

Every workaround the retrospective and the old stack record, with the fdu change that
removes it. States are as of 2026-12-01: *merged* into fdu `main`; *approved*, an open
draft in stack #228 whose latest review approves it; *in progress*; *decided*, with a
recorded decision and no pull request; *parked* by decision.

| Workaround in the old stack | fdu fix | State | What Metabrowser does not build |
| --- | --- | --- | --- |
| Five kinds composed from a whole-index `Flat` image: `ImageProjector`, `_build_image`, `COMPOSED_QUERY_TYPES` (#985), and the adapter’s mirror | Native `Report` answers; U1 `fdu-2lvx` (one filter, portable report rows), U2 `fdu-ab6j`, U6 `fdu-uan9` | Decided; U2 in progress on a branch | No image, mirror, or composed kind |
| The journal-patched image (layer 4i, `fd47844cb`) | G1 `fdu-x510`, bounded and impact polls `fdu-bxrr`, G2 `fdu-toux` | Decided | No second incremental engine |
| The adapter’s retry loop, its `RETRY_*` constants, and three worker pools | Single-shot reads cannot move; pinned reports `fdu-p7q1`; U9 `fdu-ciw9` for pages | Pinned reports in progress; U9 decided | One worker pool, no retry loop |
| The rule that an unpinned first read is not retried (`577c34f23`) | None needed: an unpinned `read()` sees one version | fdu 0.6.0 | Nothing |
| A browser retry machine, `static/inventory-retry.js` (#981), and a three-outcome 503 vocabulary (#976) | U9 (resume by position, Q5) | Decided; fdu lists its implementation as able to follow | No retry machine and no new 503 outcomes |
| A supervisor, reopen budget, episodes, healthy window, and re-probe schedule (#519, #975) | G19 and G20 `fdu-61o0` (observation degrades, Q6); G26 #234 `fdu-e0dm` | G19 and G20 decided; #234 approved | No supervisor; a root that panics reports `failed` |
| Catching `BaseException` around a native panic | G26 #234 | Approved | Catches `OpenedIndexError` |
| A reconciling hold and host read-your-writes on refresh (D8, #518) | G8 #233 `fdu-37a3`, and `RefreshReceipt` | Approved | No hold |
| Short-timeout polls, so a cancelled task does not wait out its timeout | G7 #232 `fdu-ete1` | Approved | Uses `ChangeCancel` |
| Rereads split across reads at different versions when a batch exceeds fdu’s projection bound | G1 | Decided | One read per dirty batch |
| An all-dirty reset whenever a removal or `.gitignore` edit touches more paths, with ancestors, than fdu’s dirty-path bound | G2 (Q4) | Decided | No snapshot rebuild for a large removal |
| Bounds copied into the adapter | G35 #231 `fdu-bosc` | Approved | Reads `fdu.opened`’s exported bounds |
| Recent as two reports, `ignored=exclude` then `ignored=only`, merged (layer 4l, `13d12fbdf`) | G9 #235 `fdu-lzxo` (Q2) | Approved | One `recent` report with no sort |
| Recent’s `prefix` spelled as anchored globs with every escape continuation (4l) | G10, folded into U6 | Decided | No glob translation |
| Window edges spelled as `@seconds.nanoseconds` strings because Python’s `datetime` floors to microseconds (4l) | U1: nanosecond instants in Python | Decided | No instant formatting |
| Native report paths escaped again into portable identities | U1: `portable_path` on report rows | Decided | No re-escaping |
| A POSIX backslash spelled differently by the two providers | G12 `fdu-q4qg` (Q9): fdu escapes it as Metabrowser’s `canonical_inventory_name` does | Decided | No identity translation |
| Ignored folders above Recent rows read in unpinned follow-up lookups checked against the journal (`_ignored_ancestors`, 4l) | G11 `fdu-u5x5` (Q12) | Decided; fdu lists it as able to follow | No follow-up read; see [Open Questions](#open-questions) |
| `InventoryFilter.rejects_symlinks` routing filters that keep symlinks away from fdu (layer 4n, `28b3b7a44`) | U3 `fdu-15ie` (Q11) | Decided; able to follow | No routing |
| Type groups composed in the host (none of them mapped) | U2, and the groups tally G15 `fdu-xgkg` (Q19) | U2 in progress; G15 decided | No registry parsing in the host |
| Logical extension tallies composed (raw and logical rows differ) | U4 `fdu-dkrn` (Q15) | Decided; able to follow | Nothing |
| A second read to learn that a folder holds no files | U8 `fdu-faqv` | Decided | No emptiness probe |
| Folder totals shown as exact over an unreadable descendant | G16 `fdu-0gyj` | Decided | No withheld totals |
| A rollup that walks the subtree per request, and an open node-budget decision (D22) | U6, the node budget `fdu-g27f` (Q16), U4 | Decided; able to follow | No host rollup cache over fdu |
| The treemap’s dominant extension per node | U10 `fdu-v6cq` | Parked (Q18) | See [Open Questions](#open-questions) |
| Report walks that hold the index guard and stall every commit | Pinned reports `fdu-p7q1`; pinned pages `fdu-v19o` | In progress; pinned pages able to follow | No host throttling of reads |
| A fallback to composition when a report hits the work ceiling (`recent_ceiling_fallbacks`) | #224 (charge what was read); A3 `fdu-6wo3`; the report maximum `fdu-9q1b` (Q10) | #224 merged; the rest decided | A refused report answers `QueryLimitProjection` |
| Per-row cost and the binding validating rows it built | #222, #225, #226, #227; the columnar accessor `fdu-g20s` | Merged; the accessor parked (Q18) | No host row cache |
| The memory of the opened index | A4 `fdu-moka`, A5 `fdu-xp09`, A6 `fdu-5d6e`, A3 | In progress on branches | Nothing |
| Rewriting the registry to schema 4 (a 4g shim) | #218 `fdu-qz8h` | Merged | Passes its registry as it is |
| A refused watch that named the root and dropped errno | #218 `fdu-b827` | Merged | Nothing |
| Reopening unobserved after `EACCES` (a 4g shim) | #219 `fdu-idcf`; G20 for kqueue and link-following scopes; `fdu-e5z2` for a directory made readable outside Linux | #219 approved; the rest decided | Nothing |
| Hiding reconciled observation gaps (a 4g shim) | #220 `fdu-vcr1` | Approved | Nothing |
| A directory that arrives after the watch limit is silently unwatched (G21) | #220 (`c676f62d`, `fdu-30of`) | Approved | Nothing |
| The budget edge: #508 pinned the Python provider’s `>=` (`mb-8lc3`) | Q8: fdu stays complete until work is refused; #230 states it | Approved | The Python provider adopts fdu’s rule |
| No `.gitignore` applied outside a repository, where fdu applies every one below the root | Q7: fdu’s rule; #230 states it | Approved | The Python provider adopts fdu’s rule, if the maintainer confirms |
| Rules above a served subdirectory of a repository | G14 `fdu-qxjo` | Decided; able to follow | An expected difference until it lands |
| The sdist failing on current stable Rust, and `no-build-package` to stop the fallback build | #236 | Merged | Nothing new; whether to keep the guard is an open question |
| A provider selection surface: a flag, a `config.yml` key, availability checks (#982) | Not an fdu gap | — | The existing variable only |

### Components

**Metabrowser:**

- `inventory_engine/contract.py`: the narrowed filtered and grouped kinds, fdu’s rules
  for the budget edge and ignore rules, and the typed unsupported projection.
- `inventory_engine/providers/python_inventory.py`: the same rules, and no filtered-page
  memo.
- `inventory_engine/providers/fdu_inventory.py` (new): translation only.
  A structural test asserts that it imports nothing from the Python provider.
- `inventory_engine/factory.py`: one `InventoryProvider` entry, imported only inside its
  branch.
- `tests/test_inventory_provider_contract.py`: semantic conformance for every factory.
- `tests/provider_differences.py` (new): the shrink-only expected differences.
- `pyproject.toml`, `uv.lock`, `SUPPLY-CHAIN-SECURITY.md`, and `vendor/fdu`: the
  optional `fdu` extra and its source reference.
- `docs/project/architecture/arch-inventory-engine-fdu.md` (new), as
  [Adding a Provider](../../architecture/arch-inventory-provider.md#adding-a-provider)
  requires.

**fdu:** nothing beyond its own plans.
This plan asks fdu only to order some items earlier; see
[Open Questions](#open-questions).

### API Changes

All of these are internal contracts that change everywhere in one commit:

- **Phase 0:** `FilteredTreeQuery` and `GroupedTreeQuery` lose their continuations, and
  their projections are complete or `QueryLimitProjection`. The budget edge and the
  ignore rule outside a repository follow fdu, which changes what a Python-served folder
  shows in the cases those rules cover; each change gets a changelog fragment.
- **Phase 1:** the typed unsupported projection, and `fdu` as a value of
  `METABROWSER_INVENTORY_PROVIDER`.
- **After U9:** `directory` and `catalog` continuations resume by position, for both
  providers, and the host’s whole-assembly restart goes.

No change reaches the macOS app’s contract
([arch-app-contract.md](../../architecture/arch-app-contract.md)).

## Implementation Plan

Each phase is one stack of at most eight pull requests.
Every pull request passes `make verify` and carries the changelog fragments of the beads
it closes.

### Phase 0: Vendor fdu and Align the Contract

**Starts when** fdu’s stack #228 merges into fdu `main`. Python is the only provider.
Each layer after 0.1 is justified by the Python provider alone.
Bead `mb-n6ih`.

- [ ] **0.1 Vendor fdu at stack #228’s merge** (`mb-gkaf`). Land `vendor/fdu` as a
  source reference that nothing builds, imports, or ships, ported from
  `claude/mb-groundwork-vendor-fdu` (`8963dd16e`) with its pin test, tool exclusions,
  and documentation, but pinned to the fdu `main` commit where #235 lands rather than to
  `v0.6.0`. No tag names that commit, so the pin test records the commit alone until
  Phase 1 ties it to a release.
- [ ] **0.2 Filtered and grouped trees are complete or limited** (`mb-r6b0`). Delete
  their paging, the filtered-page memo, grouped page assembly, and
  `grouped_tree_admission`, ported from `claude/mb-groundwork-3-contract-filters`
  (`d4b11b248`) without its symlink routing.
  Confirm first that no route returns such a continuation to a client.
  Delete any contract field no consumer reads.
- [ ] **0.3 The contract adopts fdu’s decided rules** (`mb-bxty`). The budget edge per
  Q8, closing `mb-8lc3`; the ignore rule outside a repository per Q7, once the
  maintainer confirms it.
  Each rule is a contract statement with one conformance case, and the Python provider
  follows it.
- [ ] **0.4 Conformance asserts semantics, and goldens name no provider** (`mb-1q35`).
  Python-exact values move to `tests/test_python_inventory_provider.py`; the registry
  asserts meaning and bounds (#508’s idea, rebuilt).
  The two goldens that print the provider’s name match it as `[PROVIDER]`, and one pin
  golden per installed provider prints it (`claude/mb-groundwork-2-test-provider`,
  `f3b17e199`).

### Phase 1: A Native fdu Provider, Opt-In

**Starts when** one fdu release carries every item on fdu’s list
[Must Land Before an Embedder Integration Is Rebuilt](https://github.com/jlevy/fdu/blob/359e947413a2bf63318fa8e9164a999565f8e968/docs/project/specs/active/plan-2026-11-30-fdu-query-semantics-paging-observation.md#must-land-before-an-embedder-integration-is-rebuilt):
stack #228; the public-types step (`fdu-o7xt`); pinned reports (`fdu-p7q1`); G12
(`fdu-q4qg`); U1, U2, and U6; G1, bounded polls (`fdu-bxrr`), and G2; G19 and G20
(`fdu-61o0`); G16 and U8. It also needs U9 (`fdu-ciw9`), which fdu lists as able to
follow; see [Open Questions](#open-questions).
Bead `mb-8ujo`.

- [ ] **1.1 The `fdu` extra.** An optional, CPython-only extra pinned to that release;
  `uv.lock`; the `SUPPLY-CHAIN-SECURITY.md` record with the release’s SBOM reviewed;
  `vendor/fdu` moved to the release’s tag, with the pin test holding the submodule, the
  extra’s pin, and the release equal.
  Ported from 4g (`663fe42b9`) and the install-cost evidence’s recommendations.
- [ ] **1.2 The handle.** `InventoryProvider` gains `fdu`. Open, state, `changes` over
  impact polls with `ChangeCancel`, `refresh` through `RefreshReceipt`, `prioritize`,
  and `close`; the `entry`, `directory`, `catalog`, and `diagnostics` kinds.
- [ ] **1.3 The report kinds.** `filtered_tree`, `grouped_tree`, `recent`, `navigation`,
  and `rollup`, each from one read.
  A shape whose fdu item has not landed answers the typed unsupported projection.
- [ ] **1.4 Conformance and goldens under fdu.** `tests/provider_differences.py`, each
  entry naming its fdu bead, the cases and goldens it covers, and whether the shape is
  unsupported or a known difference.
  A CI job installs the extra and runs the conformance registry and every golden with
  `METABROWSER_INVENTORY_PROVIDER=fdu`.
- [ ] **1.5 The engine document and a benchmark.** `arch-inventory-engine-fdu.md`, and a
  serving-benchmark run with `--provider fdu` recorded in
  [Scale Benchmark](../../../scale-benchmark.md), as Adding a Provider requires.

### Phase 2: Close the Differences

**Each step starts when** its fdu item is released.
Each fdu bump moves the extra, `uv.lock`, `vendor/fdu`, and the supply-chain record in
one commit, removes the entries the release closes, and lets a strict check fail on any
entry that now passes.
Bead `mb-9umv`.

- [ ] U3: filters that keep symlinks, and the tree’s symlink leaves.
- [ ] U4 and G15: navigation’s extension and preset tallies, and grouped trees by type
  group.
- [ ] G11: Recent’s ignored folders.
- [ ] The node budget and the dominant key: the rollup and the treemap.
- [ ] G14: rules above a served subdirectory.
- [ ] U9, if it was not in Phase 1’s release: resume by position.
- [ ] Cost items (A3, A4 to A6, pinned pages): no code here, a benchmark rerun each.

### Phase 3: Decide the Default

**Starts when** the expected-differences list is empty, fdu publishes wheels for every
target Metabrowser installs on (musl Linux, Windows ARM64, and free-threaded CPython are
missing; `fdu-8fu0` covers the last), and the serving benchmark shows no regression
against Python. It is a decision, recorded here, not a stack.
Bead `mb-gnqu`.

## Testing Strategy

- **One golden corpus, two providers.** The goldens are the parity evidence for every
  inventory route. They run unchanged under each provider: the default jobs on Python,
  one job on fdu. A golden may differ under fdu only where
  `tests/provider_differences.py` lists it, with its fdu bead.
  A listed golden that passes fails the job, so the list only shrinks.
  A rule both providers adopt changes the golden in the same commit, and its diff is
  read, never regenerated blind.
- **Conformance is semantic.** Every case in the
  [conformance registry](../../architecture/arch-inventory-provider.md#provider-conformance-registry)
  runs against every factory, and asserts meaning and bounds rather than one provider’s
  values.
- **The provider only translates.** A structural test that the fdu provider imports
  nothing from the Python provider; one that it reads every bound from `fdu.opened`; and
  one that a request makes exactly one `read()`.
- **Churn.** A writer that commits while reads run: every single-shot read answers, and
  after U9 every paged assembly completes.
  The retrospective’s churn probe becomes this test.
- **Observation.** fdu’s own tests own its watcher; Metabrowser’s cases check that an
  observer loss shows as `ready` with an `observation_gap` issue and that the stream
  keeps serving reads.

## Rollout Plan

- **Phase 0** changes nothing for fdu users: there are none.
  Python users see the two rule changes in the changelog.
- **Phase 1** ships fdu behind the variable and the extra.
  Nothing installs fdu unless a person asks for the extra, and nothing imports it unless
  the variable selects it.
- **`vendor/fdu`** moves in three steps: to fdu `main` at #235’s merge (Phase 0), to the
  release tag Phase 1 installs, and to each later release in the commit that bumps the
  extra. It always names the source of the fdu that Metabrowser builds against.
- **The default** changes only by the Phase 3 decision.

## Salvage From the Old Stack

Ideas and files worth carrying, each into the step named.
Everything else in #498 to #986 and the unpublished layers 4i to 4n is superseded by an
fdu item above or not needed.

| Source | File or commit | Idea | Goes into |
| --- | --- | --- | --- |
| `claude/mb-groundwork-vendor-fdu` | `8963dd16e`: `.gitmodules`, `tests/test_vendored_source.py`, the tool exclusions | Vendored source that nothing builds, with a pin test | 0.1 |
| `claude/mb-groundwork-3-contract-filters` | `d4b11b248` | Complete-or-limit filtered and grouped trees, and the contract owning the time-window edges and suffix rule | 0.2, without `rejects_symlinks` |
| #508 | `tests/test_inventory_provider_contract.py` | Conformance that asserts semantics and bounds | 0.4 |
| `claude/mb-groundwork-2-test-provider` | `f3b17e199` | Goldens that match the provider name, and one pin golden per provider | 0.4 |
| #985 (4g) | `inventory_engine/providers/fdu_inventory.py`, `tests/provider_differences.py`, the `fdu` extra and CI job | The native core, the expected-differences list, packaging | Phase 1, without composition, retries, or pools |
| 4l, 4n | `13d12fbdf`, `28b3b7a44`, `tests/test_fdu_native.py` | Native Recent and filtered trees; the combination test comparing them with Python | 1.3, without the follow-up read and the symlink routing |
| Retrospective evidence | `install-cost.md` at `c03b53ecf` | Installation cost, platform coverage, and the extra’s workflows | 1.1 |

Four branches carry Python-provider defect fixes that are independent of fdu and of this
plan: `claude/mb-groundwork-5-typed-503` (a moved version answers 500 on `main`),
`claude/mb-groundwork-6-watch-words`, `claude/mb-groundwork-7-watcher-races`, and
`claude/mb-groundwork-8-gitignore-dir-contents`. Each can land on its own merits.

## Open Questions

1. **Items Metabrowser needs that fdu lists as able to follow.** The consumer map shows
   that U9 (the catalog is many fdu pages, since fdu’s `MAX_PAGE_ROWS` is below
   `INVENTORY_MAX_FILES`), U4 and G15 (navigation is read on every shell load), U3 (the
   commonest filter keeps symlinks), and G11 (Recent lists ignored folders) decide
   whether the fdu provider is usable at all.
   Should fdu move them into its must-land-before list?
   The recommendation is yes for all five, which leaves only the rollup’s cost and the
   dominant key for Phase 2.
2. **The dominant key.** U10 is parked until a second caller, and fdu’s decision says a
   dominant key composes from one `extensions` report per row.
   For a treemap that is one report per node, which fdu’s projection bound splits across
   reads. Should U10 be unparked for Metabrowser, or the tree report carry each node’s
   extension tally?
3. **Ignore rules outside a repository (Q7).** Adopting fdu’s rule changes what
   Metabrowser shows in a folder that is not a Git repository but holds `.gitignore`
   files. Confirm before 0.3 does it.
4. **The typed unsupported answer.** Reuse `UnsupportedSourceCapabilityError`, as this
   plan proposes, or give inventory its own outcome?
5. **A root that panics.** After G26 it fails closed.
   Leave it failed until the server restarts, as this plan proposes, or reopen it once?
6. **The Python provider’s future.** If fdu becomes the default, is Python kept as the
   reference and fallback where fdu has no wheel?
   The answer decides whether the independent Python fixes are worth landing.
7. **The records.** Should the retrospective and its evidence come to `main` in a
   records-only pull request, or stay cited by commit as here?
8. **`no-build-package`.** #236 makes the sdist build on stable Rust.
   Keep the guard in `uv.toml`, so a target with no wheel fails fast instead of
   compiling?
9. **Existing beads.** The trees under `mb-hej8` and `mb-r75q` track the old stack and
   its follow-ups. Close or re-parent them under this plan’s epic?

## References

- [Inventory Provider Contract](../../architecture/arch-inventory-provider.md) and
  [Python Inventory Engine](../../architecture/arch-inventory-engine-python.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md) and the
  [Parity Registry](../../architecture/arch-parity-registry.md)
- Superseded:
  [Inventory Provider Refactor and fdu Adoption](plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md),
  [Pluggable Inventory Engine](plan-2026-08-23-pluggable-inventory-engine.md), and the
  [2026-08-23 research](../../research/research-2026-08-23-fdu-metabrowser-inventory-engine.md)
- The retrospective and its evidence: branch `claude/mb-groundwork-1-records` at
  `c03b53ecf`, under `docs/project/reviews/`
- fdu: plan pull request [#223](https://github.com/jlevy/fdu/pull/223), stack #228
  ([#219](https://github.com/jlevy/fdu/pull/219) to
  [#235](https://github.com/jlevy/fdu/pull/235)), and
  [jlevy/fdu#215](https://github.com/jlevy/fdu/issues/215), Metabrowser’s integration
  proposal
- The old stack: jlevy/metabrowser #498, #501 to #503, #507, #508, #518 to #520, and
  #975 to #986, on branches `claude/cool-edison-avg57h-*`
- Beads: the epic `mb-14ro`, under the effort `mb-8127`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
