# Inventory Provider Contract

**Status:** Built: the contract in `inventory_engine/contract.py`, the coordinator, and
one provider, the Python reference engine
([Python Inventory Engine](arch-inventory-engine-python.md)). Planned: a native fdu
provider behind this same contract
([rebuild plan](../specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md)).

Metabrowser owns a sealed interface between application behavior and the engine that
walks, retains, aggregates, and watches one served root.
The interface lets any engine answer the same requests without exposing its
retained-index types or concurrency model.
This document states what every provider guarantees; everything that depends on one
engine’s implementation is in that engine’s document.

The provider is authoritative for filesystem facts and aggregate indexes.
The application coordinator (`inventory_engine/coordinator.py`) owns root selection,
host-only decorations, response caching, browser event projection, and serialization.
Routes depend on the coordinator and cannot select or inspect a provider.

```text
routes and browser event projection
                |
      InventoryCoordinator + overlay
                |
          InventoryHandle
                |
       one provider per engine
```

`InventoryHandle` is a structural protocol, not a wrapper class: a provider implements
its five operations directly, and its helpers stay private without a forwarding object
that duplicates the API.

## One Opened Root

`InventoryBackend.open(root, config)` returns one `InventoryHandle`. Opening does not
wait for a cold scan: the handle reports partial coverage while breadth-first discovery
runs. Its five operations are:

- `read(request)`, which returns one coherent version, cursor, state, typed projections,
  and work record
- `changes(after=cursor)`, a bounded invalidation stream
- `refresh(request)`, for verified filesystem or reconciliation hints
- `prioritize(request)`, which changes discovery order without changing semantics
- `close()`, which cancels and joins provider work before it returns

The application constructs the backend in its lifespan composition root
(`inventory_engine/runtime.py`). A root change closes the old handle, invalidates host
caches and cursors, opens the replacement, and then makes the new coordinator state
visible.
Tasks belonging to a closed session cannot publish into the replacement session.
The provider session, scope fingerprint, and semantic fingerprint are immutable for the
life of a handle. A read or refresh carrying different identity raises
`InventoryConsistencyError`; the change relay treats the same violation as provider
failure and publishes a host reset so stream consumers recover coherently.
Every concurrent `close()` caller joins the same shutdown before returning.

`METABROWSER_INVENTORY_PROVIDER` selects an entry of the sealed factory
(`InventoryProvider` in `inventory_engine/factory.py`), which lists the providers this
build ships. An unknown value fails at startup instead of falling back.
The performance harnesses take the same selection as `--provider`, so a new provider
needs no second benchmark path.

## Configuration and Identity

Configuration separates state identity from execution policy:

| Class | Fields | Effect |
| --- | --- | --- |
| Semantic filesystem scope | hidden admission and exact allowlist, symlink following, filesystem boundary, and admitted object kinds | Included in the versioned scope fingerprint |
| Classification | Immutable File Rollup registry document | Parsed by each provider; its provider-derived identity contributes to the semantic fingerprint |
| Execution | discovery budget and change-queue size | A budget stop reports partial coverage but does not redefine semantic scope |
| Observation | watch mode | Reported through source, freshness, and diagnostics |
| Selection | depth, row, and work bounds carried by each query | Changes one answer without changing the opened root’s identity |

Query `max_rows` bounds each returned page independently, and complete directory-style
consumers follow every continuation.
Metabrowser route and initial-stream tree assembly use `INVENTORY_TREE_PAGE_ROWS` rather
than reusing the discovery budget.
One `ReadRequest` contains at most `MAX_QUERIES_PER_READ` queries, which also bounds a
dirty-path projection batch.
The opened provider discovers without a depth limit.
Discovery and observation both apply `hidden_allowlist`; a name that changes scope
cannot be fingerprinted without also changing observation behavior.

Traversal is breadth-first.
The contract names and validates one observation-compatible scope: hidden components are
excluded except for the allowlist, symlinks are visible leaves and never followed,
filesystem boundaries are crossed, and files, directories, and symlinks are admitted.
An unsupported scope fails at config construction; providers cannot silently ignore
inert options.

Every provider computes the scope fingerprint with the application helper
`inventory_scope_fingerprint`, whose docstring defines the portable encoding; none
hashes a language-specific object representation.
Discovery budget, query depth, registry content, queue capacity, and observation mode
are not part of it.

An `EngineVersion` consists of a session identity, monotonic sequence, scope
fingerprint, and semantic fingerprint.
The semantic fingerprint changes when any non-scope rule or reducer that can change a
complete answer changes: the parsed File Rollup registry, and any reducer behavior of
the provider’s own. A provider with several components hashes them in the same canonical
`[name, value]` form.
A caller never supplies a fingerprint as proof of different registry content.
A `ChangeCursor` contains the same session and sequence at the read boundary.
A provider may implement coherent reads with a lock, an immutable image, or
version-check-and-retry, provided that:

1. a projection cannot mix generations;
2. the returned version and cursor describe the projection’s observation boundary; and
3. a frequent or unbounded read cannot hold a writer indefinitely.

### Version Pins

A version-pinned request either returns that version or raises
`VersionUnavailableError`. It never continues on a newer version.
This rule lets the coordinator assemble complete paged catalogs and trees without
joining generations.
`InventoryReadSession` leases the root and retains an immutable sparse-overlay snapshot
while those pages assemble.
It does not hold the coordinator lock across provider I/O; root replacement and shutdown
wait on its operation lease.
If the provider stops retaining the pinned version, the whole bounded assembly restarts;
cursors must advance and the final page must omit its continuation.
Exhausted retries fail the request with `VersionUnavailableError`; a complete consumer
never substitutes a partial first page.
The host answers that error, and the same error from an unpinned read such as the
rollup’s fallback, as the retryable outcome `inventory_version_moved` that
`inventory_outcome.py` defines: a route answers 503 with `Retry-After`, the event stream
asks for a resync, and `metab --walk` and `metab --show` stop with a typed error.
Every other inventory error is `inventory_unavailable`, with no retry hint
(`tests/test_inventory_outcome.py`, `tests/golden/cli-api-inventory-moved.txt`). The
protocol does not promise indefinite retention: a provider states its own eviction
policy, and an unrelated old version-pinned request may expire.

A provider may answer a repeated root-summary read from an earlier coherent boundary
while its version moves, provided the version, cursor, state, and entry projection all
come from that boundary and only recency rows are evaluated at the query’s `as_of_ns`. A
provider whose tallies are maintained incrementally may always return a newer exact
boundary.

## The Cap

`DiscoveryBudget.max_files` limits how many regular files a provider discovers;
directory rows do not count against it.
The application sets it from the effective `inventory_max_files` operator setting
(`default_inventory_config` in `inventory_engine/runtime.py`). `INVENTORY_LIMIT` in
`user_settings.py` declares its default, validation, help, and scope, referencing the
built-in `INVENTORY_MAX_FILES` in `settings.py`, whose comment records its reason.
The independent `DEFAULT_DISCOVERY_MAX_FILES` in the provider contract applies only to
standalone provider configurations, which do not read operator configuration.

The [settings CLI](../../reference-cli.md#global-settings) saves only explicit
nondefault overrides in the existing operator config.
Inventories snapshot the value when constructed; changing it requires a new inventory or
server restart. Git revision sources snapshot the same setting for their blob index,
cached projections, and coverage envelopes.
Per-read page/work budgets and browser view limits remain independent.
A higher coverage budget permits more discovery, with increased retained memory and
startup work; it does not promise that every projection or browser view can materialize
the full index at once.

When discovery reaches the budget, a provider guarantees:

- coverage is partial with reason `budget`, and the state carries a `resource_budget`
  issue, which routes report as index status `truncated`;
- what was discovered stays readable, and lookups outside it answer `unknown`, never
  `absent`;
- observation stops and the phase becomes `stopped`, because a provider must not claim
  to watch a scope it can no longer expand (see
  [State and Failures](#state-and-failures)).

Browsing a tree larger than the cap, rather than stopping at it, is planned
([load-time plan](../specs/active/plan-2026-08-21-load-time-performance.md)).

## Closed Query Algebra

`ReadRequest.queries` accepts only the registered records below.
Each record has a request-local `query_id`, identifiers must be unique within a bundled
read, and the bundle itself has the `MAX_QUERIES_PER_READ` bound.
Output bounds are mandatory at the provider boundary even when an HTTP route later
assembles a complete response from version-pinned pages.

`ReadRequest()` with no projections is the constant-work checkpoint form.
It returns only the coherent version, cursor, lifecycle state, and work envelope.
Routes use it to validate retained bodies before paying for a projection; an empty read
must not traverse inventory entries or manufacture a diagnostics dependency.

| Kind | Query | Required bound | Result |
| --- | --- | --- | --- |
| `entry` | `EntryQuery` | One relative path | Present, absent, or unknown lookup plus filesystem facts |
| `directory` | `DirectoryQuery` | Positive depth, page-row, and work bounds | Directory-first, canonical UTF-8 name-ordered rows and an opaque continuation |
| `filtered_tree` | `FilteredTreeQuery` | Positive depth, page-row, and work bounds | Matching tree rows and selected scalar totals |
| `grouped_tree` | `GroupedTreeQuery` | Positive depth, page-row, and work bounds; one to `MAX_TREE_GROUPS` groups | Each group’s filtered tree from one pass: its first page, totals, and a filtered-tree continuation |
| `rollup` | `RollupQuery` | Nonnegative depth and ranking bounds; positive node and work bounds; an ignored scope, `include` or `exclude`, and an encoding, `json` or `compact` | Typed File Rollup Format record for one directory |
| `navigation` | `NavigationQuery` | Positive tally-row and work bounds | Typed population, extension, family, preset, and recency record |
| `recent` | `RecentQuery` | Positive row, count, and work bounds plus explicit observation time | Newest matching files and an exact-or-lower-bound product count; truncation is derived |
| `catalog` | `CatalogQuery` | Positive page-row, count, and work bounds; optional terminal-extension, ancestor-name, and size predicates | Canonical UTF-8 path-ordered file identities, logical extensions, opaque continuation, and an exact-or-lower-bound product count |
| `diagnostics` | `DiagnosticsQuery` | Fixed `ProviderDiagnostics` record | Provider identity, indexed counts, watch state, request count, and cumulative work |

`tests/test_inventory_provider_contract.py` checks that this table names every
registered query. The row orders above are total, and the module docstring of
`contract.py` states them.

A grouped tree is Group by’s read (`metabrowser/tree_groups.py`). It answers each group
exactly as the `FilteredTreeQuery` that `GroupedTreeQuery.group_query` names, from one
pass over the index: the shared filter is tested once per leaf, and each group adds only
its type group and age band.
A group whose rows outrun the page bound carries that filtered tree’s continuation at
the grouped read’s version, so a caller completes every group from one engine version.
A folder stands in every group that holds something under it, with that group’s totals,
so grouped rows take no host decoration join.
`/api/tree` admits one grouped assembly at a time per runtime
(`InventoryRuntime.grouped_tree_admission`), so overlapping grouped reads take turns;
the Python engine’s reason, its retained continuations, is in
[Retained State](arch-inventory-engine-python.md#retained-state).

Recency filters carry `as_of_ns`; an unchanged engine version does not freeze a
time-dependent answer.
Recent ranks ignored files last, then newest first, then by canonical path, and applies
its row bound after that ranking, so a dependency install that writes thousands of files
cannot crowd out the reader’s own work; the rows it keeps are then ordered newest first.
The ranking holds whatever the match count.
Recent returns `RecentRecord` rows containing path, extension, size, modification time,
and ignored state. The name derives from the canonical path; directory aggregates and
host preview and activity decorations are absent because the Recent response consumes
neither. `tests/test_browser_recent.py` checks the wire fields and the absence of a
coordinator decoration join, alongside filtering and ordering.
Providers may return `valid_until_ns` when the answer has a known expiry.
The coordinator includes that time boundary in request fingerprints, validators, and
retained-body keys. A caller assembling a time-dependent result from several
version-pinned pages chooses one `as_of_ns` before the first page and reuses it for
every page in that assembly.

Catalog terminal extensions follow `catalog_terminal_suffix`, which spells the rule
rather than leaving it to a path library, so `archive.tar.gz` has `.gz` and `.gitignore`
has none. Predicate lists contain unique values.
Ancestor names are nonempty, case-sensitive path components other than `.` and `..` and
contain neither separator; `size_less_than` is an exclusive byte bound.

Every potentially broad query carries `max_work`. A provider that cannot produce the
complete bounded projection returns `QueryLimitProjection` with the query kind, bound,
and deterministic charged work; it never returns a partial value in the ordinary result
type. Recent and catalog counts stop claiming exactness after `count_cap` and return a
proven `at_least` lower bound.
Consumers use continuations for completeness and counts for display; neither count kind
controls paging.

The algebra has no generic report name, provider command, HTTP status, response header,
or provider-specific options map.
Adding a query requires adding its record and result to `REGISTERED_QUERY_TYPES`,
documenting its cost and bound in this table, extending the contract harness, and
implementing it in every production provider.

## Filesystem Records and Host Decorations

`InventoryEntry` contains served-root-relative filesystem facts: lossless path identity,
object type, logical extension (the bounded compound tail `fs_paths.derive_ext` defines,
so `archive.tar.gz` has `.tar.gz`), size, modification time, ignore state, and optional
directory aggregates.
Path-bearing contract records use one canonical POSIX-relative grammar: the root is
`""`, absolute paths, backslashes, nulls, `.` and `..` segments, duplicate separators,
and trailing separators are rejected at construction.
That grammar is **total**: every entry has a canonical path, because the form is derived
by escaping (`canonical_inventory_name`, which states the escapes) rather than by
requiring the platform name to already be representable, and the escaping is injective,
so two names never share a form.
Because every name has a canonical form, a directory has one population, and a lookup
distinguishes:

- `present`: the entry is known and returned
- `absent`: complete coverage proves it is not present
- `unknown`: current coverage cannot prove either state

Symlinks are visible leaves but do not contribute to regular-file totals.
The contract does not expose special filesystem objects because the browser wire cannot
represent them; every provider excludes them rather than reclassifying them as regular
files. Hidden components outside the exact-name allowlist are pruned from scope.
Gitignored visible entries remain in the `all` population and are excluded from the
`unignored` population.
File Rollup classification and conservation follow the
[File Rollup Format](file-rollup-format/file-rollup-format.md).

Active state, process labels, preview selections, and plugin labels belong to a sparse
application overlay (`inventory_engine/overlay.py`) keyed by the same path identity.
They do not cross the provider contract, advance an engine version, or contribute to
filesystem totals. The coordinator combines the engine version and overlay revision into
the host version used for browser events and caches.
Entry-bearing projections receive decorations automatically.
Provider-returned paths have already passed contract construction, so sparse-overlay
reads perform only deduplication and dictionary lookups.
Canonical validation occurs on overlay writes, where untrusted host paths first enter
that store. Catalog projections return identities rather than entries, so a coordinator
caller must opt in to catalog decorations.
`/api/activity` opts in; the activity tracker’s tick and bulk Quick File delivery do not
traverse the overlay.

## State and Failures

State reports independent lifecycle, coverage, freshness, source, progress, and issue
facts. A same-phase observation is always valid; cross-phase transitions follow
`ALLOWED_PHASE_TRANSITIONS` in `contract.py`, which
`tests/test_inventory_provider_contract.py::test_lifecycle_transition_graph_is_explicit_and_terminal`
checks: every live phase may stop or fail, `stopped` is terminal, and `failed` may only
stop.

`ready` means the handle is open and answering without discovery, reconciliation, or a
live filesystem observer.
`watching` requires a live observer; a provider configured with observation off, or one
whose observer has failed while the retained index remains readable, reports `ready`.
Resource-budget refusal remains readable but shuts down observation and reports
`stopped`. Refresh may still verify a retained file or symlink, including its removal,
but rejects unknown paths and retained directories because either could expand the
stopped scope. Priority hints are inert after this stop.

Coverage is either complete with no reason or partial with a `CoverageReason`, and
`Freshness` says whether answers are current.
An observation gap makes freshness stale and adds a typed `observation_gap` issue;
coverage changes only if reconciliation discovers or cannot resolve an enumeration hole.
`IssueCode` also distinguishes permission failures, disappearance, invalid metadata,
resource stops, and provider failures.
Providers preserve the original path and cause when the current layer can handle them.
`IndexState` contains at most `MAX_INVENTORY_ISSUES` records, and each issue detail is
at most `MAX_ISSUE_DETAIL_BYTES` UTF-8 bytes; a provider coalesces or summarizes larger
failure sets before constructing the state record.
Zero progress is honest for a provider that does not expose progressive state; a
provider never invents progress.

## Change Delivery

`changes()` yields `ChangeBatch`, not entry replicas or browser events.
Each batch has a resulting version and cursor, state, work counters, and one of:

- bounded dirty paths (at most `MAX_CHANGE_PATHS`) or query kinds
- `all_dirty` when individual dirtiness exceeds its bound
- `reset` when the requested cursor or consumer queue has a gap
- a state-only transition

Batches from one handle retain the opened scope and semantic fingerprints and have
strictly increasing sequences.
The coordinator rejects a mixed-identity or nonmonotonic group before it coalesces any
dirtiness or work. A handle allows one active change iterator.

The coordinator rereads the affected visible projections, resumes from the read’s
cursor, and projects results into browser events; see
[Live Delivery](arch-live-delivery.md).
A slow consumer causes a reset and coherent reread; it cannot block discovery or receive
a suffix presented as complete.
That consumer-side reset does not describe a provider observation gap.
A provider watch gap makes answers stale while the provider reconciles the affected
scope when recovery is available; an unrecoverable observer failure remains stale with
its typed issue. The coordinator may continue coherent reads and must not treat either
state as a failed reset recovery.

Refresh and priority requests contain at most `MAX_COMMAND_PATHS` unique canonical paths
and cannot be empty.
Refresh adds a typed reason; priority adds a positive depth.
A notification remains a hint: a provider verifies filesystem state before applying a
mutation. A completed refresh accounts for every requested path as accepted or rejected
and returns the terminal `EngineVersion` after every accepted observation has passed
through the provider’s mutation path.
A provider may publish coherent sub-batches while it works; the receipt is a completion
boundary, not a claim that the whole request was one transaction.
An adapter cannot return before it can name that terminal version or fan a bounded
request into untracked background work.

The primary filesystem observer belongs to the opened provider, so baseline discovery,
observation capture, reconciliation, and freshness share one lifecycle.
A provider establishes its observation boundary before discovery scans a path, so a
change made during discovery is either observed or scanned, and `close()` stops and
joins the observer before releasing anything it uses.
`refresh()` also accepts bounded external hints from activity probes or application
writes; it is not a second watcher.
If a batch of observations cannot be applied completely, observation stops and reports a
gap. A provider never drops one failed chunk and continues while claiming freshness.

## The Per-Entry Rule

This contract is crossed by queries, which are few, not by every discovered entry, so an
engine follows the
[per-entry rule](../../arch-engine-performance-model.md#the-per-entry-rule): nothing
goes on the per-entry path without a measured reason.
That is why the contract’s entry type is not what a walker yields, and why a provider
keys its store by the canonical identity rather than escaping on every row of every
read. Each engine states its unit costs against the rule in its own document.

## Work and Performance Evidence

Every read and change reports one semantic work vocabulary, `WorkCounters`:
deterministic charges, such as rows visited and filesystem entries read, with the same
meaning in every provider.
`BoundaryMetrics` separately records binding bytes, lock wait, wall time, and exact CPU
time when available; unavailable CPU time remains `None` rather than becoming zero.
Diagnostics use the fixed `ProviderDiagnostics` record rather than a provider-defined
mapping, and `/_debug/inventory` reports it when `METABROWSER_DEBUG` is set.

The serving benchmark records the same identities, so runs on two providers differ by a
declared provider axis rather than by separate harnesses;
[Scale Benchmark](../../benchmark-scale.md) says what it measures and how to run it.
The performance gate shared by every provider is in the
[load-time plan](../specs/active/plan-2026-08-21-load-time-performance.md) and in Phase
3 of the
[rebuild plan](../specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md#phase-3-decide-the-default).

## Consumer Mapping

| Consumer | Queries |
| --- | --- |
| `/api/tree` | Version-pinned `DirectoryQuery` or `FilteredTreeQuery` pages, with `NavigationQuery` at the same host boundary for root tallies; with `group_by`, one `GroupedTreeQuery` and its groups’ version-pinned continuations |
| `/api/rollup` and folder hooks | `RollupQuery` |
| `/api/recent` | `RecentQuery` |
| Quick File catalog | Empty checkpoint read followed, on a cache miss, by version-pinned `CatalogQuery` pages of `budget.max_files` rows, so a catalog that fits the budget is one page |
| `/api/file` folder facts | `EntryQuery` |
| Initial browser stream | A lossless version-pinned snapshot assembled before atomic queue attachment; covered older changes are suppressed per connection |
| Live browser stream | `changes()` plus coherent rereads |
| Activity discovery | Provider-filtered catalog reads by terminal extension, ancestor name, and size, repeated only when the engine version moves; each tick probes a bounded part of the result (`ACTIVE_TRACKER_SWEEP_FILES` in `settings.py`) and updates the host overlay |
| Index metadata and capabilities | `NavigationQuery`, lifecycle state, engine identity, and `DiagnosticsQuery` |
| `/api/diagnostics/pending-tallies` | One read of `DiagnosticsQuery` and, for each sampled path (`PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT` in `settings.py`), an `EntryQuery` and a one-level `DirectoryQuery` of `budget.max_files` rows |
| The shell page’s first tree | One read of one-level `DirectoryQuery` listings of the root and of a landing’s folders (`_INLINE_LANDING_DEPTH` in `server.py`), with an `EntryQuery` for the root’s totals |
| `metab --walk` | JSON, YAML, and text with a filter (`--type`, `--age`, `--min-size`, or `--no-ignored`): the `/api/tree` queries, through the coordinator; text with no filter, and `--stream`: the Python walker directly, not the provider (`mb-iyu7`) |
| `/_debug/inventory` | `DiagnosticsQuery` |

Safe-path validation and file-content reads remain above the engine.
No inventory-serving route performs a second filesystem walk or reads a concrete
provider directly.
Every provider implements flat filtered-tree and catalog continuations
natively with the requested version and mandatory row bound.
An adapter cannot materialize an unbounded result, retain a mirror solely to page it, or
claim a truncated first page is terminal.
Continuations are opaque, one-shot, and version-pinned; a provider that no longer holds
one reports unavailability rather than reconstructing cursor authority from caller data.
A typed work-limit result does not consume a continuation, so a caller can retry the
same version and token with an adequate bound; a successfully returned page does.

## Adding a Provider

Only the sealed factory imports a concrete provider; routes, browser-event projection,
and activity tracking use the coordinator, and each provider owns its own observer.
A new provider:

1. adds its entry to `InventoryProvider` and its construction to
   `create_inventory_backend` (`inventory_engine/factory.py`);
2. joins `PROVIDER_FACTORIES` in `tests/test_inventory_provider_contract.py`, so every
   case in the registry below runs against it;
3. adds an engine document beside
   [Python Inventory Engine](arch-inventory-engine-python.md) with its walker,
   concurrency, observer, retained state, and unit costs; and
4. reruns the serving benchmark with `--provider` and records the result in
   [Scale Benchmark](../../benchmark-scale.md).

Nothing above this contract changes, with one exception: `metab --walk` (`walk.py`), in
text with no filter and with `--stream`, calls the Python walker’s `walk_tree` directly,
so those two modes walk with the Python engine whichever provider serves, as the
`metab --walk` row of the [Consumer Mapping](#consumer-mapping) says.
Step 0.7 of the
[rebuild plan](../specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md)
moves both onto the provider.

## Provider Conformance Registry

This is the adoption gate shared by every provider factory.
A test in `tests/test_inventory_provider_contract.py` joins it by running against
`PROVIDER_FACTORIES`, and the named check
`test_architecture_document_registers_every_provider_conformance_case` verifies, in both
directions, that the rows below are exactly those tests.

A case asserts what every provider must answer: a filesystem fact, an order, a bound, or
a state transition. It never asserts what the contract leaves to a provider, such as its
name, whether its observer is live, which files a budget stop retains, how many batches
one change takes, or what a query is charged.
`tests/test_python_inventory_provider.py` pins the Python provider’s own choices.

| Test |
| --- |
| `test_checkpoint_read_returns_only_a_coherent_constant_work_envelope` |
| `test_paged_time_dependent_reads_reuse_one_as_of` |
| `test_provider_semantic_digest` |
| `test_provider_derives_registry_identity_from_supplied_content` |
| `test_provider_uses_supplied_registry_content_for_classification` |
| `test_provider_budget_stop_is_explicit_and_absence_remains_unknown` |
| `test_directory_pages_are_lossless_when_directories_outnumber_file_budget` |
| `test_filtered_tree_and_recent_share_filter_semantics_before_caps` |
| `test_grouped_tree_answers_each_group_as_its_filtered_tree` |
| `test_group_filters_cut_age_bands_at_their_edges_and_keep_symlinks` |
| `test_catalog_predicate_semantics_are_runtime_independent_and_exact` |
| `test_catalog_pages_are_lossless_without_suffix_counts` |
| `test_provider_applies_work_bounds_to_continuation_pages` |
| `test_provider_returns_typed_query_limits_without_partial_answers` |
| `test_provider_counts_are_exact_or_proven_lower_bounds` |
| `test_provider_uses_canonical_portable_row_order` |
| `test_provider_version_pins_fail_instead_of_moving` |
| `test_provider_changes_resume_and_report_history_gaps_as_reset` |
| `test_provider_allows_only_one_active_change_iterator` |
| `test_provider_refresh_verifies_the_filesystem_instead_of_trusting_the_hint` |
| `test_provider_close_joins_change_delivery_and_is_idempotent` |
| `test_provider_lifecycle_is_monotonic_and_one_handle_keeps_one_session` |

## References

- [Python Inventory Engine](arch-inventory-engine-python.md): the reference engine
- [Live Delivery](arch-live-delivery.md): what the application does with `changes()`
- [Engine Performance Model](../../arch-engine-performance-model.md): measurement
  discipline
- [Pluggable inventory engine](../specs/archive/plan-2026-08-23-pluggable-inventory-engine.md)
- [fdu and Metabrowser inventory-engine alignment](../research/research-2026-08-23-fdu-metabrowser-inventory-engine.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
