# Feature: Inventory Provider Refactor and fdu Adoption

**Date:** 2026-08-23 (last updated 2026-11-30)

**Author:** Metabrowser maintainers with OpenAI Codex planning assistance

**Status:** Phase 1 and Checkpoint 2B shipped in v0.10.0 through #74, #99, and #101;
Checkpoint 2A was measured.
Checkpoints 2C and 2D (`mb-hej8`) were revised on 2026-11-17 against fdu 0.6.0 by the
[revisited fdu backend research](../../research/research-2026-11-17-fdu-backend-revisited.md)
after two review rounds.
Layers 1 to 3 of Checkpoint 2C are implemented in #501 to #520, a stack not yet merged
(`mb-r75q`), and follow-ups 4a to 4e are implemented on top of it, not yet merged
either; layers 4 to 7 and Checkpoint 2D have not started.
The first seven layers need no fdu release; items that depend on a decision open pending
fdu wait for fdu’s answer.
On 2026-11-30 the thin adapter landed in the same unmerged stack, ahead of fdu’s
open-time group, as an experimental provider that only an explicit choice selects
(`mb-urh5`): it composes the kinds fdu cannot answer under D12 as amended, and works
around the open-time findings in the adapter rather than waiting for them, so Checkpoint
2C’s adapter item no longer blocks on F1 or on an observed open that fails.
Python stays the default until the [default-flip gates](#default-flip-gates) pass.
The [2026-11-30 integration review](../../reviews/review-2026-11-30-fdu-integration.md)
re-checked this plan against fdu and `main`, and
[Path to Shipping fdu](#path-to-shipping-fdu) states the staged rollout it supports.
The same day’s
[report projection audit](../../reviews/review-2026-11-30-fdu-report-projection-audit.md)
and
[its adversarial review](../../reviews/review-2026-11-30-fdu-report-projection-review.md)
found composition’s premise false: fdu’s `ReportProjection` answers Recent and the
filtered trees whose filter rejects symlinks natively on 0.6.0. D12 now states
composition as a temporary bridge whose kinds only shrink toward the Phase 2 exit, D7 is
decided, and the native kinds land in layers above the vendored fdu, each removing its
kind from composition; the ordered upstream list is in
[the fdu engine document](../../architecture/arch-inventory-engine-fdu.md#upstream-dependencies).

## Overview

Metabrowser will deliver the pluggable inventory engine in two independently shippable
phases.

Phase 1 moves the existing Python inventory, walker, rollups, watcher integration, and
live delivery behind the final Metabrowser-owned provider contract.
It preserves the current product behavior and ships without an fdu dependency.
At its exit, Python is the only production provider, but routes and browser code no
longer know which provider is running.

Phase 2 implements the same contract with the fdu Rust library through a thin PyO3
adapter. Python remains the reference provider and rollback path.
fdu becomes selectable only after semantic parity, and becomes the automatic default
only after the standing correctness, resource, and end-to-end performance gates pass.

The [pluggable inventory-engine plan](plan-2026-08-23-pluggable-inventory-engine.md)
owns the semantic design and adoption gates.
This document owns implementation order, the Phase 1 preservation boundary, and the
definition of done for each provider.
When a spike exposes a bad seam, both project designs change before either side adds an
adapter workaround.

## Goals

- Make the current Python implementation a complete reference provider behind the same
  contract fdu will implement.
- Keep provider construction in one composition root and run exactly one authoritative
  provider for an opened root.
- Preserve current navigation, rollup, filtering, recency, catalog, activity, live
  update, failure, and partial-scan behavior through the Python refactor.
- Give every read one atomically captured version, cursor, state, and set of projections
  so payloads, retained bodies, and ETags cannot describe different generations.
- Keep filesystem facts inside the selected provider and Metabrowser-only decorations in
  a sparse overlay; do not build a second inventory in the coordinator or adapter.
- Let fdu implement the contract without changes to route handlers, browser code, plugin
  contracts, or wire serializers.
- Add the provider identity to the existing performance framework in Phase 1, then use
  the same measurements for the Python/fdu comparison in Phase 2.
- Delete the old singleton and direct-consumer seams as each migration slice lands.

## Non-Goals

- Requiring fdu, PyO3, Rust build tooling, or an fdu-shaped stub in Phase 1.
- A public third-party backend API, entry-point discovery, capability negotiation, or a
  stable external provider ABI.
- Calling the fdu CLI, parsing fdu reports, or rebuilding fdu’s native index in Python.
- Running Python and fdu against one changing root in production or merging their
  results.
- Preserving internal `InventoryIndex`, `FsEntry`, singleton, event, or route-helper
  APIs after all co-shipped consumers move in the same change.
- Claiming a Phase 1 speedup.
  The refactor should stay within measured harness noise or explain and correct any
  regression before it ships.
- Adding prefix entry deltas, lazy snapshot blocks, or other optional optimizations
  before the measurements in the broader plan require them.

## Design Constraints

### One Composition Root and One Runtime Owner

The application lifespan constructs an `InventoryCoordinator` for one canonical served
root.
The coordinator selects a provider from a sealed in-tree factory, opens one handle,
owns the sparse overlay and host event ordering, and closes the handle before a root
replacement or process shutdown completes.

```text
routes, serializers, and browser wire
                 |
      InventoryCoordinator + overlay
                 |
       InventoryHandle protocol
          /                 \
 _PythonInventoryStore     fdu-backed store
       Phase 1                 Phase 2
```

Provider selection appears only in the factory and composition root.
Route modules, SSE projection, recent-file collection, activity discovery, and folder
hooks depend on the coordinator or provider-neutral values.
A source check should fail if those modules import a concrete provider.

A root transition is serialized as close-old, invalidate host caches and cursors,
open-new, then publish the new state.
`close()` cancels and joins discovery, refresh, watch, polling, and adapter work.
No task from the old root may publish after the new handle is visible.

### Sealed Provider Contract

The interface has one factory level and one opened-root level:

```python
class InventoryBackend(Protocol):
    async def open(
        self,
        root: Path,
        config: InventoryConfig,
    ) -> InventoryHandle: ...


class InventoryHandle(Protocol):
    async def read(self, request: ReadRequest) -> ReadResult: ...
    def changes(self, *, after: ChangeCursor | None) -> AsyncIterator[ChangeBatch]: ...
    async def refresh(self, request: RefreshRequest) -> RefreshReceipt: ...
    async def prioritize(self, request: PriorityRequest) -> None: ...
    async def close(self) -> None: ...
```

The protocol contains Metabrowser’s inventory needs, not one method for every current
`InventoryIndex` method and not an fdu report escape hatch.
Its concrete semantic values, bounds, state machine, and error types belong in a new
inventory-engine architecture document.
The
[shared semantic contract](../../research/research-2026-08-23-fdu-metabrowser-inventory-engine.md#shared-semantic-contract)
is the starting point.

`InventoryConfig` separates semantic scope and classification inputs from execution,
cache, watch, and resource policy.
The immutable File Rollup registry document is the classification input; providers parse
it and derive its identity rather than accepting a caller-asserted fingerprint.
`DiscoveryBudget.max_files` is the regular-file execution bound; directory rows use
bounded query pages and do not consume that budget.
Discovery depth is unbounded and query depth is selection, so neither budget nor depth
participates in scope identity.
The Python walker and watcher both apply the configured exact hidden-name allowlist.
The v1 config explicitly names hidden admission, non-followed symlinks, crossed
filesystem boundaries, and admitted files, directories, and symlinks; unsupported values
fail at construction.
Semantic inputs use the portable canonical scope-fingerprint encoding defined by the
contract rather than a Python representation.
Execution facts remain telemetry.
An explicit resource stop reports partial coverage and its cause.

### Coherent Closed Reads

`ReadRequest` composes closed, typed projections for entry lookup, directory pages or
bounded trees, filtered trees, rollups, navigation tallies, recent entries, and catalog
pages. The route-to-projection map remains the one in the
[inventory-engine research](../../research/research-2026-08-23-fdu-metabrowser-inventory-engine.md#one-closed-query-algebra-not-a-generic-report-escape-hatch).

Every `ReadResult` returns the following values from one read boundary:

- an opaque engine version and a resume cursor;
- lifecycle phase, coverage, freshness, source, progress, and typed issues;
- the requested typed projections;
- deterministic semantic work in the same vocabulary as fdu;
- separate boundary metrics for lock wait, elapsed wall time, exact CPU time when
  measured, and bytes copied across the binding.
  CPU time is unavailable when the provider cannot measure it exactly; zero never means
  unavailable.

Lifecycle issue count and detail bytes are bounded before they cross the provider
boundary. `DiagnosticsQuery` returns the fixed `ProviderDiagnostics` record used by the
host and performance harness, not an extensible provider-defined mapping.

Metabrowser derives a host version from the returned engine version and overlay
revision.
Routes derive validators and retained-body keys from that host version plus the
canonical request fingerprint and build identity.
A route never samples a revision, dispatches work, and assigns the earlier revision to
the later payload.

Large results are bounded or paged at the provider seam.
When an existing HTTP response is intentionally complete, including Quick File, tree
responses, and the initial browser snapshot, the coordinator assembles pages from one
version-pinned sequence and one sparse-overlay boundary.
A provider may require a full restart if it no longer retains that version; it may not
mix pages from two versions.
If any page has time-dependent semantics, the coordinator chooses one `as_of_ns` before
the first page and reuses it for the complete assembly.

### Live Changes and Sparse Decorations

`changes()` yields bounded invalidations with a cursor, resulting version, dirty paths
or projections, state transitions, and queue/work counters.
It does not send a second copy of the inventory.
On relevant dirtiness, the coordinator performs one bundled coherent read, projects the
result into the current host event behavior, and resumes after the cursor returned by
that read. Overflow produces an all-dirty or reset marker, never a silently incomplete
suffix.

The Python provider may reuse its current batched mutation machinery internally, but
`StreamEvent` and browser wire records do not cross the provider contract.
This ensures Phase 1 proves the live seam that fdu will use instead of preserving a
Python-only event API until Phase 2.

Active state, PID labels, preview choices, and plugin labels live in a sparse overlay
keyed by the same lossless path identity.
The activity tracker reads bounded candidates, updates only the overlay, and submits a
refresh hint when it observes changed filesystem metadata.
Its catalog request carries terminal-extension, ancestor-name, and size predicates so a
native provider returns only candidates across the binding.
The coordinator joins decorations only onto returned rows and combines overlay changes
with provider invalidations in host event order.

The selected provider owns the one primary filesystem watcher.
The Python handle runs the existing native-or-polling observer; the fdu handle will run
its native equivalent.
Both feed verified observations through their own mutation path and expose watcher gaps
as stale freshness plus a typed issue.
They reconcile the affected scope when recovery is available; an unrecoverable observer
failure remains stale.
Coverage changes only if reconciliation discovers or cannot resolve an enumeration hole.
The coordinator invalidates host projection caches and emits browser invalidations from
provider changes, so neither watcher imports application wire types.
Reset and all-dirty changes clear every projection cache; bounded changes invalidate
only their canonical dirty paths.
A failed watcher batch is a watcher gap and stops the observer rather than losing a
suffix while freshness remains green.
A completed refresh accounts for every requested path and returns the provider version
after every accepted observation has passed through that provider’s mutation path.
Providers may publish coherent sub-batches while processing one request; callers use the
receipt as the terminal completion boundary and do not assume a cross-path transaction.

### Behavior Preserved by the Python Provider

Phase 1 treats current product behavior as a regression boundary, even though the
internal APIs can change together.
Preservation does not freeze a named correctness bug: the atomic ETag fix and any other
intentional semantic correction update their producers, consumers, goldens, and
documentation in one slice.

| Surface | Provider-neutral operation | Phase 1 preservation check |
| --- | --- | --- |
| Progressive root open | `open`, `DirectoryQuery`, state | Startup remains nonblocking; breadth-first discovery exposes shallow rows early; pending and partial states stay explicit |
| Files tree and filters | `DirectoryQuery`, `FilteredTreeQuery`, `NavigationQuery` | Tree shape, lazy boundaries, tracked/ignored totals, logical extensions, recency and type filters, and incomplete-state behavior match normalized wire goldens |
| Folder overview and treemap | `RollupQuery` | File Rollup Format, populations, bounds, conservation, ranking, remainder fields, and cache behavior match; payload and ETag use the same returned version |
| Recent files | `RecentQuery` | Window, prefix, extension, ignored-file cap policy, ancestor markers, ordering, totals, and truncation match |
| Quick File catalog | version-pinned `CatalogQuery` pages | The complete nonignored universe, logical extensions, gzip, validators, live convergence, and bounded provider reads match |
| File and folder facts | `EntryQuery` | Safe-path validation remains above the engine; presence is present, absent, or unknown; folder facts do not use a second filesystem truth path |
| Live browser state | `changes` plus coherent reread | Initial snapshot, incremental convergence, reconnect, queue overflow, resync, and per-tab isolation preserve current behavior |
| Activity badges | catalog query plus overlay | Active and PID labels render and age out with the existing cadence without changing filesystem totals or provider versions |
| Watch and refresh | `changes`, `refresh`, state | Native/poll selection, verified mutations, gitignore refresh, watcher failure, root replacement, cancellation, and stale/partial reporting stay visible |
| Diagnostics | state and work records | Existing progress, index metadata, capabilities, request timing, and pending-tally diagnostics remain available and gain the selected provider identity |

Remove current direct-filesystem fallbacks from inventory-serving routes once
progressive-read tests prove the provider covers their user-visible purpose.
If measurement shows one is still necessary, it must live inside the Python provider
with an explicit source and coverage state.
A route cannot retain a parallel path around the coordinator.

### Target Module Boundary

The implementation should converge on a focused package with these responsibilities:

- `inventory_engine.contract`: immutable semantic values, queries, results, state,
  cursors, typed failures, and the two protocols;
- `inventory_engine.coordinator`: root lifecycle, provider-neutral reads, host versions,
  cache invalidation, change-to-host projection, and diagnostics;
- `inventory_engine.overlay`: sparse application decorations and overlay revision;
- `inventory_engine.providers.python_inventory`: the existing Python walker, retained
  state, reducers, refresh, and watcher behavior behind `InventoryHandle`;
- `inventory_engine.providers.fdu`: a Phase 2 translation layer that owns no derived
  state;
- one sealed factory at the composition root.

The final file split may consolidate modules when that improves cohesion.
It may not put provider selection into routes or recreate the current monolith under a
new filename.

## Implementation Plan

### Phase 1: Extract and Ship the Python Reference Provider

#### Fix the Contract and Preservation Baseline

- [x] Add the inventory-engine architecture document with the exact values, query
  algebra, lifecycle transitions, errors, bounds, route mapping, and invariants; link it
  from the architecture map and name the check that keeps registered projections and
  consumers aligned.
- [x] Capture normalized goldens for every row in the preservation table, plus a
  provider-neutral semantic digest for representative complete, progressive, partial,
  ignored, symlinked, and failing trees.
- [x] Record a back-to-back Python baseline in the existing engine, server, and browser
  performance harness before moving code.
- [x] Define the sealed factory, protocols, immutable semantic records, and a contract
  test harness. Use a small deterministic test provider only where it proves coordinator
  behavior; do not add a runtime fdu placeholder.

#### Extract Ownership Without a Compatibility Facade

- [x] Move current retained entries, child indexes, reducers, walker, refresh mutation
  path, and watcher lifecycle into a private store that directly implements the
  five-method `InventoryHandle` protocol while preserving algorithms and observation
  semantics.
- [x] Give every Python read atomic payload/version/cursor capture.
  Fix the existing rollup payload/ETag race and equivalent catalog or snapshot races in
  the same slice.
- [x] Add `InventoryCoordinator` as the sole application owner, serialize root changes,
  await close, centralize response-cache invalidation, and replace process-wide mutable
  access with explicit dependency access from the application lifespan.
- [x] Move active state and labels into the sparse overlay while preserving current
  browser event and `/api/activity` behavior.
- [x] Convert Python mutations into bounded `ChangeBatch` invalidations and implement
  coordinator read-on-dirty, cursor resume, coalescing, all-dirty, reset, and host event
  ordering.

#### Migrate Every Consumer and Remove the Old Seam

- [x] Move `/api/tree`, `/api/rollup`, `/api/recent`, `/api/catalog`, `/api/index/*`,
  `/api/capabilities`, folder facts in `/api/file`, and folder plugin hooks onto bundled
  coordinator reads.
- [x] Move tree helpers, recent collection, activity candidate discovery, event routing,
  watcher refresh, diagnostics, tests, and root-reset logic off concrete
  `InventoryIndex` imports.
- [x] Remove route-level filesystem fallback branches or contain the proven necessary
  behavior in the Python provider with honest source and coverage.
- [x] Delete the public singleton accessor, old event subscription surface, obsolete
  response revision reads, duplicate walker/index paths, and tests of removed internals.
  Do not retain aliases for in-repository consumers.
- [x] Add `provider=python` to benchmark inputs and result records, with provider and
  contract identities in diagnostics, even though Python is the only Phase 1 provider.
- [x] Run the normalized wire, browser, lifecycle, race, bound, work-counter, and
  performance comparisons after each vertical migration slice.
- [x] Reaudit the rebased implementation against the landed large-tree performance work.
  Preserve cooperative discovery yields, tree-first browser startup, bounded navigation
  refreshes, exact catalog invalidation, constant-work cache hits, off-loop bulk catalog
  materialization, and one Python catalog scan per complete response.
- [x] Make an empty projection bundle the explicit constant-work checkpoint read, so
  validators and retained-body caches can observe a coherent provider boundary without
  coupling either provider to a dummy metadata or diagnostics query.
- [x] Harden the reviewed seam: rename the Python provider module descriptively, enforce
  canonical paths and unique priority requests, apply semantic scope inputs, distinguish
  the file budget from page rows, assemble complete tree pages at one host boundary,
  attach snapshots without a stale-delta gap, fail closed on watcher-batch loss, and
  invalidate projection caches on broad changes, and define catalog predicate semantics
  independently of the host Python version.
- [x] Remove the superseded Python-only filtered-tree reducer and unused metadata query,
  replace open-ended diagnostics with a typed record, bound lifecycle issues, return a
  terminal version from refresh, and avoid repeating full Python tree projection work
  across continuation pages.

**Phase 1 exit:** Metabrowser ships with only the Python provider and no fdu dependency.
Every inventory consumer crosses the provider-neutral coordinator, one handle owns all
authoritative filesystem state for the root, current product behavior passes the
preservation suite, coherent reads fix torn validators, and the paired performance run
shows no unexplained regression outside harness noise.
Adding a provider requires a factory entry and an `InventoryHandle` implementation, not
a route or browser change.

### Phase 2: Implement and Adopt the fdu Provider

The reviewed fdu design and implementation are in
[fdu pull request 48](https://github.com/jlevy/fdu/pull/48). Its
`plan-2026-08-25-fdu-opened-root-inventory-engine.md` is the cross-repository execution
map.
Pull requests 44 and 47 remain research and implementation sources; neither owns the
current contract.

#### Checkpoint 2A: Measure the Unchanged Contract

- [x] Build and install an exact fdu wheel from revision `0583a1a`; reject a sibling
  source-tree import and record the wheel digest.
- [x] Inject a disposable fdu backend directly into `InventoryCoordinator` without
  changing the shipping factory or Python default.
- [x] Run the registered provider cases, selected route and SSE tests, one repository
  corpus, and a complete open-to-close application lifecycle.
- [x] Record every temporary full materialization, sort, aggregate pass, binding page,
  latency, and memory observation in
  [the exact-wheel spike](../../../../explorations/fdu-inventory-adapter/README.md).

The spike proves that the public Python handle has the required lifecycle shape.
It also shows why the unchanged contract cannot be the durable boundary: resource
refusal, journal capacity, discovery barriers, and recursive-removal coalescing need
explicit shared rules.
Complete materialization and Python projection work are measured duplication, not an
acceptable adapter implementation.

#### Checkpoint 2B: Revise the Contract and Python Oracle

- [x] Pass immutable registry content at open instead of trusting a caller-supplied
  fingerprint. Derive both scope and semantic identities inside each provider.
- [x] Make discovery budget execution policy with honest partial state, and move maximum
  depth to bounded read selection.
  Name hidden, symlink, filesystem-boundary, and object-kind scope explicitly.
- [x] Align lifecycle, coverage, freshness, source, and issue values with fdu’s total
  vocabulary. Resource refusal is terminal for expansion and observation rather than a
  nominally watching state.
- [x] Add request work limits and typed limit results.
  Replace exact suffix remainders with opaque continuations plus exact-or-capped totals,
  and stable version pinning.
- [x] Carry portable-path completeness and bounded issue examples through tree and flat
  projections.
- [x] Specify one active change iterator, provider-batch replay capacity, iterator-only
  cancellation, reset semantics, and the host coalescing boundary for recursive changes.
- [x] Update the Python provider, coordinator, page assembly, routes, and the closed
  conformance registry.
  The Python provider must pass before fdu is registered.

The resource-stop slice is complete: the Python reference provider remains readable,
reports partial budget coverage in terminal `stopped`, and joins its watcher with an
explicit `resource_budget` diagnostic.
It still verifies retained leaves, rejects refreshes that could expand the stopped
scope, and treats priority hints as inert.
The scope-and-classification slice is also complete: config names the supported v1
filesystem scope, the discovery budget is not part of semantic identity, reads own their
depth selection, and each provider parses the supplied registry document and uses that
same parsed value for identity, filters, navigation tallies, and rollups.
The lifecycle slice is complete: the contract pins exhaustive, same-named coverage,
freshness, source, and issue vocabularies, while `opening` remains an explicit
host-owned phase before a provider has native state to report.
The paging-and-count-value slice is complete: page control uses only opaque,
version-pinned continuations; bounded host assembly proves conservation without exact
suffix counts; and product counts distinguish exact values from proven lower bounds.
The work-and-ordering slice is complete: every broad query has a deterministic work
bound and typed nonpartial limit result; common work uses fdu’s exact semantic
vocabulary while timing remains a separate boundary metric; directory rows use
directory-first canonical UTF-8 name order and catalogs use canonical UTF-8 path order.
The provider admits one active change iterator, retains bounded replay, and leaves
fan-out to the coordinator’s host stream.

The 2B checklist above records two items differently from what shipped.
Portable-path completeness was replaced by a total canonical escape, so no path is ever
incomplete.
The host coalescing boundary is opportunistic: the coordinator merges what is
already queued, and no rule bounds how a recursive change is split.
Checkpoint 2C states that rule as D8 and pins it in its second and third layers.

The [revisited research](../../research/research-2026-11-17-fdu-backend-revisited.md)
re-derived the remaining work against fdu 0.6.0 and a new Linux spike in
[`explorations/fdu-provider-spike/`](../../../../explorations/fdu-provider-spike/README.md).
Its decisions (D1 to D22), fdu changes (F1 to F28), and Metabrowser refactors (R1 to
R31) are referenced by number below; the research holds their reasons and evidence, and
marks each decision decided or open pending fdu.

#### Checkpoint 2C: Neutral Contract, Thin Adapter, Native Projections

The fdu-independent work lands as a stack of seven layers, each with only the Python
provider and each pull request a separate review unit.
A layer item that depends on a decision open pending fdu waits for fdu’s answer, and the
layers after it do not.
A ticked item is implemented in the pull request named beside it; none of them has
merged yet.

Layer 1, test and benchmark seams (three pull requests):

- [x] Make harnesses and the conformance registry provider-selectable with
  provider-owned discovery seams, and add the test-only wrapper provider that perturbs
  batch granularity, identity, replay capacity, relay timing, and faults (R12; layers 1a
  and 1b, #501 and #502).
- [x] Run goldens per provider with a named placeholder for provider identity (R13;
  layer 1a, #501).
- [x] Replace the log-line completion signal and keep the engine-only harness, which
  does not poll the engine it times (R16, R18; layer 1c, #503). The same layer shipped
  R17’s semantic-equality precheck as `devtools/inventory_digest.py`.

Layer 2, decisions and neutral conformance:

- [x] Record decisions D1 to D22 in the inventory-provider architecture document, with
  Metabrowser’s unilateral decisions marked decided and the rest open pending fdu (layer
  2a, #507).
- [x] Rewrite conformance as semantics and bounds, register every parametrized case,
  make the registration check two-way, and state and pin the implicit rules (R1, R2;
  layer 2b, #508). Python-exact assertions move to provider-specific tests rather than
  being deleted.

Layer 3, host consistency:

- [x] Make `refresh()` read-your-writes at the host, with a relay wait that fails fast
  on a dead or reset relay, and coalesce transient freshness transitions under D8 (R27;
  layer 3a, #518).
- [x] Recover the change relay from a supervisor task with a bounded close and capped
  reopen attempts, exercised through the wrapper provider’s fault seam (D14, R26; layer
  3b, #519, and follow-up 4a, `mb-kd8g`). Layer 3b added the supervisor; 4a makes one
  budget span every reopened handle, bounds the reopen, starts recovery from a panic on
  the read path, and leaves a root past its budget failed, reported by the index routes,
  and re-probed.
- [x] Map an exhausted assembly or an unpinned provider failure to one typed retryable
  outcome for every multi-page assembly consumer, pinned by one golden (R31; layer 3c,
  #520). Follow-up 4b extends it to the live relay, consistency errors, and a root left
  failed (`mb-q08k`), and 4c makes the browser retry it (`mb-y95s`).

Layer 4, honest Python semantics:

- [ ] Lift the Git ignore oracle and the File Rollup packet to provider cases (R8).
- [ ] Route `metab --walk` text and stream modes through the runtime (R23).
- [ ] Report unreadable directories honestly and merge the host status helpers (R6, D1).
- [ ] Observe exactly the admitted scope and live ignore edits in the Python watcher
  (R7, D3, D4).

Layer 5, contract types:

- [ ] Type the watch vocabulary (R4).
- [ ] Move rollup and navigation wire shaping and registry identity to the host behind
  contract-owned aggregate types, once fdu answers D22 (R3).
- [ ] Pass the engine-facing classification profile to providers, once D9’s profile is
  agreed (R9).

Layer 6, bounds and paging:

- [ ] Carry bounded entry facts on change batches and remove per-row revalidation first
  (R19, R20), then measure page sizes.
- [ ] Apply shared bounds and the batched lookup query (R5, D11).
- [ ] Apply D6’s progress rule to directory pages and make selected trees
  complete-or-limit (R5, D6, D7); both adopt designs fdu has recorded, so they need
  fdu’s confirmation rather than new fdu work.
- [ ] Apply D13’s paging rule and D20’s dirty-path rules, with the coordinator’s
  per-session dirty ledger and the churn property test, only after fdu agrees (R5).

Layer 7, package and host costs:

- [ ] Delete the dead tree helpers and fix the remaining scope bypass (R24), as its own
  pull request ahead of the package move so it carries no dead code.
- [ ] Move the walker, watcher, and ignore builder under the Python provider package
  (R25).
- [ ] Feed the activity tracker incrementally and re-measure Python-motivated host
  tuning per provider (R21, R22). `main` has already bounded the tracker’s tick: it
  rereads its catalog only when the engine version moves and probes a bounded sweep
  (`active_tracker.py`), so what R21 has left is that reread, which a provider with
  finer-grained versions triggers more often.
- [ ] Re-measure the corrected Python provider as the “before” arm (R30).

Every layer item that changes observable behavior or a wire field updates its parity row
and the views-models-routes map, and writes a changelog fragment
(`changelog.d/<bead>.md`), in the same change.

The thin fdu adapter, which landed on 2026-11-30 ahead of fdu’s open-time group (F1, F3,
F5, F6, F19, F24, and F26), working around each in the adapter: an observed open that
fails is reopened unobserved with D5’s degraded state, fdu’s bounds are restated and
probed against the wheel, and the registry is written as a classification profile:

- [x] In one change, implement `providers/fdu_inventory.py`, answering natively where
  fdu can and composing the other kinds from one image at one version, bounded and
  counted, under D12 as amended (composition as a bridge), with the `fdu` factory entry,
  `metab --inventory-provider fdu` marked experimental in its changelog fragment, and
  the `metabrowser[fdu]` extra and its supply-chain review (D12, R10, R11, R14);
  [fdu Inventory Engine](../../architecture/arch-inventory-engine-fdu.md) is its engine
  document.
- [x] Compose in `src/` instead of keeping a fallback harness outside it (R29,
  superseded by D12 as amended): the Python provider’s `ImageProjector` answers the
  composed kinds.
- [ ] Register fdu in the serving benchmark with wheel attestation and the
  semantic-equality precheck (R17); `devtools/inventory_digest.py` and
  `devtools/bench_engine.py` already take it.
- [x] Run the conformance registry, the product suites, every golden, and a digest
  differential against fdu in the Linux CI job `inventory-fdu` (`make test-fdu`), with
  the expected differences, each naming its bead, as strict expected failures that can
  only shrink (`tests/provider_differences.py`). One golden pins fdu’s name, under the
  rule for optional providers
  (`test_each_installed_provider_has_the_one_golden_that_pins_its_name`, follow-up 4d,
  `mb-d58g`), and runs only where fdu is installed.
- [ ] Delete the spike adapters in `explorations/fdu-inventory-adapter/` and
  `explorations/fdu-provider-spike/` once the production adapter and maintained
  harnesses cover their measurements; keep their READMEs and evidence as the Checkpoint
  2A and 2026-11-17 records.

Native projections and cost, in the order of the
[upstream dependencies](../../architecture/arch-inventory-engine-fdu.md#upstream-dependencies),
whose U1 to U11 are that list’s and not the research’s measuring steps (where U3 is the
paired campaign):

- [x] Make Recent native on fdu 0.6.0 through `ReportProjection`, composed only where no
  report selection states its filter exactly or fdu’s work ceiling refuses it, with the
  conformance registry’s Recent cases and the digest differential run against fdu’s own
  answer (layer 4l, `mb-y9z6`).
- [x] Make the filtered trees whose filter drops every symlink native on fdu 0.6.0, the
  dispatch reading the Python provider’s own symlink rule, with the filter space and the
  digest differential run against fdu’s own answer (layer 4n, `mb-tyss`).
- [ ] Make each other composed kind native as soon as fdu can answer it exactly, pinned
  by the same conformance cases and digests, and remove it from composition: D7’s
  contract change, which needs nothing from fdu; filtered trees that keep symlinks (U3);
  then grouped trees (U1 to U3), navigation (U4), and the rollup (U4, U6, U10, and the
  node budget D22 leaves open).
  Delete the image, the projector’s use, and the composition counters when the last kind
  leaves, with a test that the adapter imports nothing from the Python provider.
- [ ] As fdu releases the first-answers group (F10, F12, F14, F15) and then the rest of
  the algebra (F7 to F9, F11, F13), adopt each where it makes a native kind cheaper.
- [ ] Adopt the cost, observation, and test-support group (F4, F16 to F18, F21, F25,
  F27) as it releases, and turn to retained versions (F22) only if D13’s re-reads
  dominate under churn.

#### Checkpoint 2D: Prove the Composed Product

- [ ] Run the same provider conformance registry, File Rollup packet, route tests, and
  deterministic observation sessions against Python and fdu on Linux and macOS.
- [ ] Record a normalized golden session covering progressive open, bounded reads and
  paging, live mutation, refresh, replay loss, iterator cancellation, root replacement,
  joined close, and an injected native failure.
  Normalize only generated identities, time, platform metadata, and the provider-name
  placeholder; preserve complete stable request, result, state, impact, work, route, and
  SSE payloads.
- [ ] Build the exact fdu revision as a wheel in a clean Metabrowser environment on
  every supported Python and platform job.
  A source-tree import must not make integration pass.
- [ ] Give the macOS app a provider preference (R15).
- [ ] Run the paired campaign in the research’s measuring section (U3, `mb-wb7e`) on
  Linux and on the M1 Pro that holds the Python baseline, including the macOS validation
  list.
- [ ] Resolve every correctness, resource, interaction, recovery, packaging, and
  supported-platform regression, including the concurrency and memory budgets (D15,
  D16). The adoption gate requires every query kind native, F14 and F15 adopted, and the
  adoption-gate group resolved: the path grammar (F2, D10) and observation on remote or
  unknown filesystems (F20 or F28, D21). Any default change is a separate reversible
  decision after these gates: `auto`, with a fallback that is never silent, belongs to
  the default-on phase of [Path to Shipping fdu](#path-to-shipping-fdu), not to this
  implementation phase.

**Phase 2 exit:** both providers pass the same contract and product suites; the fdu
adapter retains no mirror state, so composition, the bridge D12 allows meanwhile, is
gone; explicit fdu operation is reliable on supported platforms; and the recorded
end-to-end comparison is sufficient for a separate default decision.
Routes, browser code, plugins, and wire serializers are unchanged by provider choice.

#### Default-Flip Gates

fdu serves by default only when every gate holds, each measured the way its row says.
An `auto` choice, fdu where it is installed and Python otherwise with the reason
reported, while an explicit `fdu` stays a typed failure, is warranted at the flip and
not before.

1. **Conformance.** Every provider conformance case passes against fdu unwrapped and in
   both perturbed wrappings, on Linux and macOS, and the expected-difference list in
   `tests/provider_differences.py` is empty.
2. **Digests.** The digest differential finds every corpus equal, the D2 and backslash
   corpora and the large references included, so `DIGEST_DIFFERENCES` is empty.
3. **Native kinds.** Every kind is native: the adapter composes nothing, and no image or
   composition count is ever nonzero.
   A native kind serves outside the experimental lane only once fdu no longer walks the
   index under its read guard for it: a selection report holds the guard for the whole
   walk, which stalls every commit and every other read for 0.8 s at 51,105 entries and
   6.8 s at 301,105
   ([the lock hold](../../architecture/arch-inventory-engine-fdu.md#the-lock-hold)), so
   U5 and U7, which serve views from maintained state and make a selection walk cost
   what `ages` costs, are prerequisites, not tuning.
4. **Work ceiling.** A native answer covers every root the Python provider answers: fdu
   refuses a report whose charge passes `MAX_PAGE_WORK`, two to three times its entries,
   so native answers end between about 333,000 and 500,000 entries while the Python
   provider answers up to the query’s own `max_work`; fdu must charge what is read or
   lift the ceiling for reports.
5. **Churn.** Reads complete under churn at the Python provider’s rate (F26, D13). Today
   a composed read completes only while fdu’s version outlives an image build, 1.7 s at
   50,000 files and 11 s at 300,000, and one appended-to file moves the version about
   once an append: at 50,000 files 4 of 8 composed reads answered with one append a
   second and none with five, and at 300,000 none with one, where Python’s all complete
   ([the churn envelope](../../architecture/arch-inventory-engine-fdu.md#the-churn-envelope)).
6. **macOS.** The macOS validation list (`mb-6xfh`), D18’s spelling cases included,
   passes, and a macOS CI tier runs the fdu lane.
7. **Performance.** The paired campaign (U3, `mb-wb7e`) finds fdu no worse than Python
   end to end; today a repeated catalog read is about seven times slower.
8. **Memory.** Settled memory is no more than Python’s on one corpus (D16); today peak
   resident memory is about 1.9 times Python’s.
9. **Observation.** Native observation degrades as D5 says when fdu’s own observer fails
   (F3), and a remote or unknown filesystem is observed by polling or reported as D21
   says (F20, F28).
10. **Recovery.** D14’s recovery is exercised against a real fdu fault, not only the
    wrapper provider’s (F18).

## Testing Strategy

Phase 1 establishes every provider-independent test and runs it against Python.
Phase 2 adds fdu to the same parametrized harness rather than creating an fdu-only
suite.

- **Contract tests:** query bounds, coherent version and cursor capture, lifecycle,
  bounded typed issues and diagnostics, terminal refresh receipts, change resume,
  overflow/reset, prompt close, and work records.
- **Preservation tests:** normalized route and SSE goldens, existing DOM behavior,
  plugin hooks, root replacement, progress, partial and failure states, active overlays,
  and HTTP caching.
- **Semantic oracles:** the File Rollup packet, normalized observation replay after each
  mutation barrier, and static plus stepwise-mutated filesystem scenarios.
- **Concurrency tests:** reads during discovery and writes, mutation during a bundled
  read, subscriber overflow, cancellation, root replacement, read/close races, and PyO3
  work with the GIL released.
- **Structural tests:** no inventory consumer imports a concrete provider, no route
  reads provider revisions separately from results, and provider-specific values stop at
  the adapter.
- **Performance tests:** deterministic work-counter and bound assertions in CI; paired
  wall-clock, CPU, memory, event-loop, browser, and physical-floor measurements on the
  controlled performance host.

Shared CI does not use wall-clock thresholds.
A Phase 1 regression or Phase 2 adoption decision uses a same-host before/after run and
the standing performance-loop method.

### Phase 1 Preservation Evidence

The provider-parametrized registry in
`docs/project/architecture/arch-inventory-provider.md` is the Phase 2 parity entry
point. Its maintained tests cover coherent checkpoints, time-pinned paging, semantic
digests, explicit budget stops, lossless opaque paging, unavailable versions, change
resume and reset recovery, verified refresh, joined close, lifecycle, and session
stability. `tests/test_python_inventory_provider.py` adds implementation-specific
progressive, failure, refresh, paging, bound, and work-counter checks for the reference
store without expanding the public handle.

The existing product suites remain the wire and browser preservation oracle:

| Surface | Evidence |
| --- | --- |
| Progressive open and lifecycle | `tests/test_startup_nonblocking.py`, `tests/test_browser_lifespan_e2e.py` |
| Tree, filters, and folder facts | `tests/test_browser_walk.py`, `tests/test_tree_filter.py`, `tests/test_api_folder_envelope.py` |
| Rollups and validators | `tests/test_inventory_rollup.py`, `tests/test_rollup_route.py`, `tests/test_browser_rollup.py` |
| Recent files and catalog | `tests/test_browser_recent.py`, `tests/test_catalog_feed_server.py` |
| Live delivery and recovery | `tests/test_e2e_filesystem_to_sse.py`, `tests/test_browser_events_route.py` |
| Activity overlay | `tests/test_browser_active_tracker.py`, `tests/test_inventory_overlay.py` |
| Watch, refresh, and root replacement | `tests/test_browser_watch_backends.py`, `tests/test_inventory_coordinator.py` |
| Diagnostics and provider-neutral ownership | `tests/test_perf_instrumentation.py`, `tests/test_inventory_provider_ownership.py` |

The serving comparison uses the same 100,000-file corpus and the `--provider python`
axis shown in the performance-loop documentation.
The corrected harness waits for a visible filesystem mutation and a changed ETag before
timing fresh aggregation, rejects failed route responses, and samples process resources
only after discovery completes so the instrumentation does not perturb the cold walk.
It separately times first-pass and memoized navigation reads and the catalog’s first
body, retained body, and `304` paths.
The harness checks the navigation count against the settled walker and requires repeated
catalog bodies and validators to agree.

## Rollout Plan

Phase 1 lands in vertical slices but never leaves two production ownership paths.
Within a slice, producers, consumers, tests, and documentation move together.
The Python provider remains the only selection and current route and plugin behavior
remains available.

Phase 2 first exposes `fdu` as an explicit development and benchmark selection.
Its snapshot identity includes the provider contract, semantic scope, registry, and
native engine identity, so incompatible caches fail closed.
The engine version’s semantic fingerprint also covers every answer-affecting tag rule
and reducer registration, not only the File Rollup registry.
`auto` is added only after the recorded adoption review.
Selecting `python` is the rollback and does not require a second live index or an older
server API.

The repository’s standing compatibility answers apply.
Internal server, route, browser, and built-in plugin consumers update together, so the
refactor keeps no speculative facade around `InventoryIndex` or old event shapes.
A plugin-SDK change, if one becomes necessary, bumps the SDK gate and every built-in
manifest in the same change.

## Path to Shipping fdu

fdu ships in three stages, each a separate release decision, and each later stage needs
the one before it. The
[2026-11-30 integration review](../../reviews/review-2026-11-30-fdu-integration.md)
gives the evidence and the full sequence.

1. **Python-only groundwork.** The stack #498 to #520 and its follow-ups, implemented
   and not yet merged: 4a bounds recovery (`mb-kd8g`), 4b makes the retryable outcomes
   complete (`mb-q08k`), 4c makes the browser retry them (`mb-y95s`), 4d adds the
   provider selection surface with `python` its only value (`mb-d58g`), and 4e brings
   these documents current (`mb-g2md`). Nothing here adds fdu code, an extra, or a
   default change.
2. **Default-off experimental fdu** (`mb-urh5`): the thin adapter, used only when
   selected explicitly, implemented on 2026-11-30 on top of the groundwork and not yet
   merged. Rather than wait upstream on F1, fdu’s refusal of registry schema 5, on fdu’s
   observed open failing with `EACCES` when any directory under the root is unreadable,
   and on the rest of the open-time group (`mb-xd56`), it works around each in the
   adapter. A selected fdu that cannot open fails loudly with a typed error; it never
   falls back to Python silently.
3. **Default-on through `auto`,** only after the
   [default-flip gates](#default-flip-gates) pass, the paired measurement (U3,
   `mb-wb7e`), macOS validation (`mb-6xfh`), and every kind native among them.
   `auto` serves fdu where it is available and Python otherwise, and reports the
   fallback and its reason wherever it reports the provider; the flip is a minor
   release, and selecting `python` stays the rollback.

Upstream fdu has had no engine changes since 0.6.0 (2026-11-12), and Metabrowser’s
proposal in [jlevy/fdu#215](https://github.com/jlevy/fdu/issues/215) has no response, so
upstream work, not Metabrowser’s, sets the schedule for stage 3.

## Open Questions

Phase 1 has no unresolved contract question.
Complete catalog and tree assembly use bounded continuations, one version-pinned read
sequence, and one host-overlay boundary.
Initial stream attachment adds a per-connection version floor, so an older queued
invalidation cannot follow a newer snapshot.

Two Phase 2 optimizations remain measurement-gated:

- whether prefix or catalog entry deltas beat invalidation plus bounded coherent reads;
- whether bulk snapshot load and revalidation miss the warm-usefulness budget at a
  supported corpus and require lazy blocks.

## References

- [Pluggable inventory engine](plan-2026-08-23-pluggable-inventory-engine.md)
- [fdu and Metabrowser inventory-engine alignment](../../research/research-2026-08-23-fdu-metabrowser-inventory-engine.md)
- [fdu as the inventory backend, revisited on fdu 0.6](../../research/research-2026-11-17-fdu-backend-revisited.md)
- [fdu backend design review, two rounds](../../reviews/review-2026-11-17-fdu-backend-design.md)
- [fdu integration review, 2026-11-30](../../reviews/review-2026-11-30-fdu-integration.md)
- [fdu report projection audit, 2026-11-30](../../reviews/review-2026-11-30-fdu-report-projection-audit.md)
  and
  [its adversarial review](../../reviews/review-2026-11-30-fdu-report-projection-review.md)
- [Inventory provider contract](../../architecture/arch-inventory-provider.md)
- [State and delivery](../../architecture/arch-live-delivery.md)
- [File Rollup Format](../../architecture/file-rollup-format/file-rollup-format.md)
- [End-to-end load time](plan-2026-08-21-load-time-performance.md)
- [Metabrowser performance loop](../../../../explorations/performance-loop/README.md)
- [fdu pull request 44](https://github.com/jlevy/fdu/pull/44)
- [fdu pull request 47](https://github.com/jlevy/fdu/pull/47)
- [fdu pull request 48](https://github.com/jlevy/fdu/pull/48)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
