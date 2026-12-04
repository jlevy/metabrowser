# Feature: Quick Search

**Date:** 2026-07-17 (last updated 2026-11-14)

**Author:** Metabrowser maintainers

**Status:** The client file catalog and its complete feed, the fuzzy finder (decision
`mb-ci04`), and pull-request completions (`mb-s3fi`) are implemented.
Bounded full-text search (Phase 3, `mb-wzy6`), evidence-gated indexing (Phase 4), and
the unchecked items of Phases 0 and 2 are planned; bounded server filename search is
deferred (`mb-3arq`).

## Overview

Press `T` or `/` to open the keyboard-first search palette.
It fuzzy-matches non-gitignored files under the served root in the browser and opens the
selected file through the existing navigation path.
On a GitHub repository, Quick Search also finds cached pull requests by number or title.
Start with `#` to show PR results alone.
The same palette searches files in a plain folder.

The browser intentionally knows less than the server inventory.
The initial event stream contains only the served root through depth two, lazy subtree
responses are held outside `FileStore`, and the Recent panel maintains a separate
bounded result set.
A client-side finder must therefore say when its candidate catalog is
partial. Phase 2 closes the gap from the other side: a minimal catalog feed makes the
client complete over non-gitignored filenames (see “Catalog Feed”), and a later
server-side full-text provider plugs into the same runtime without changing it.

## Goals

- Open a quick file finder with `T` or `/` unless focus is in an input, editor, select,
  or content-editable surface
- Fuzzy-match complete-catalog file basenames and served-root-relative paths, with
  basename matches weighted above parent-path matches
- Search every non-gitignored file admitted by the inventory, independent of navigation
  age, type, size, and gitignored filter presentation
- Navigate the result list with the keyboard and open each result through its existing
  route
- Find PRs for the served repository by number or title, across all Pulls filters
- Keep one minimal client catalog seeded by browser observations, completed by one
  gzipped bulk payload, and maintained by live inventory events
- Report how many files are searchable and whether the inventory is still scanning or
  stopped at its cap
- Define one DOM-independent search runtime and provider contract that can serve the
  palette and a future persistent navigation-panel search box
- Add bounded server-side filename search only if measured catalog size or latency makes
  the client-complete design unsuitable
- Add explicit full-text search as a later server-backed mode with bounded work,
  cancellation, and honest truncation
- Keep startup, initial tree rendering, and direct-file preview independent of search
  readiness

## Non-Goals

- Loading the rich 16-field inventory entry shape into the browser for search
- Running full-text search automatically for every filename query that has no match
- Persisting the finder query or coupling it to the navigation filters
- Replacing the Files tree with search results
- Requiring a database, external search daemon, native extension, or third-party fuzzy
  matching dependency
- Making client-local results appear complete when the browser has only observed part of
  the inventory

## Current State

The browser implements the complete-catalog file search phases over the existing
inventory and navigation prerequisites.

| Capability | Current State | Consequence |
| --- | --- | --- |
| Server inventory | The Python inventory provider discovers files asynchronously up to the effective [`inventory_max_files`](../../../reference-cli.md#global-settings) budget, without a depth limit, and can snapshot `all-known` entries | A server provider can search filenames without another crawl |
| Initial browser inventory | `/api/events?scope=root-depth-2` replaces `FileStore` with entries through depth two | `FileStore` is a partial candidate source, not a complete filename catalog |
| Lazy navigation | `/api/tree` returns the initial tree and lazy subtree responses; direct children are mounted in pages of 200 | Files encountered through navigation are known to the browser even though they are not added to `FileStore` |
| Recent files | `/api/recent` returns up to 2,000 files from the all-known inventory into `recentBaseEntries` | Recent files are another useful bounded candidate source |
| Navigation | `navigateToPath` reveals a tree row when possible and calls `selectFile` even when the row is unmounted | Finder selection can reuse existing preview and route behavior |
| Live updates | Scoped `fs.change` operations update shallow `FileStore` entries, while minimal `catalog.change` events pass through every scope | Deep filename coverage remains live without expanding the tree |
| Client search | The `T` and `/` palette, known-file catalog, and fuzzy matcher find files in the browser | Quick Search reports scanning or capped file coverage |
| Catalog feed | `/api/catalog` transfers minimal `{p, e}` rows once; events and authoritative reconnect fetches maintain membership | The client covers every indexed non-gitignored filename and retires deletions across gaps |
| Repository PR search | The GitHub catalog supplies compact title and number matches | Search covers cached PRs across all states and opens Conversation through its regular route |
| Server file search | No filename-query or content-search route exists | Deferred bounded providers can reuse the palette and local matcher if measurements justify them |

The earlier design treated keyword search as a filtered tree and as a shared filter
dimension.
That couples three distinct tasks: jumping to one file, filtering a hierarchy,
and finding text occurrences.
This plan separates them:

- **Quick Search** returns a ranked flat list and opens the selected file or pull
  request
- **Filter projection** returns a hierarchy and belongs to the unified-filtering plan
- **Full text** returns path and location matches and runs on the server

## Editor Pattern Review

Established editors separate fast navigation from deeper retrieval while reusing a
common quick-input vocabulary:

- VS Code’s [Quick Open](https://code.visualstudio.com/docs/editing/userinterface)
  searches and opens a file by name, while
  [Search across files](https://code.visualstudio.com/docs/editing/codebasics#_search-across-files)
  has a persistent search surface with results grouped by file and location.
  Its
  [Command Palette modes](https://code.visualstudio.com/docs/editing/getting-started#_use-the-command-palette)
  also use explicit prefixes to switch among files, commands, and symbols rather than
  treating every query as the same operation.
- VS Code’s
  [quick-access implementation](https://github.com/microsoft/vscode/blob/main/src/vs/platform/quickinput/browser/pickerQuickAccess.ts)
  combines immediate and delayed picks and cancels an obsolete provider request when the
  input changes. Its
  [Quick Open provider](https://github.com/microsoft/vscode/blob/main/src/vs/workbench/contrib/search/browser/anythingQuickAccess.ts)
  caps results, preserves active picks, and scores a label separately from its
  description, while its
  [search service](https://github.com/microsoft/vscode/blob/main/src/vs/workbench/services/search/common/search.ts)
  exposes distinct file-search and text-search queries.
- IntelliJ IDEA’s
  [Search Everywhere](https://www.jetbrains.com/help/idea/searching-everywhere.html)
  uses one popup with explicit file, symbol, action, and text contexts.
  It can show text results when other categories have few or no matches, but it also
  provides a dedicated Find tool window for deeper result inspection.

The Metabrowser design follows the common separation: Quick Search is optimized for
low-latency navigation; content search is optimized for retrieval, progress, grouping,
and locations. They share provider and cancellation machinery, not a
lowest-common-denominator result list.
Unlike an editor with a continuously maintained workspace index, Metabrowser must also
show whether the browser’s observed path catalog is incomplete.

## Architecture

### Search Runtime and Surfaces

`static/search-controller.js` owns provider registration, query lifecycle, cancellation,
fallback policy, result deduplication, and batch metadata.
It has no DOM dependency.
The application shell injects inventory observations and navigation actions rather than
letting search modules reach into private `app.js` globals.

UI surfaces consume the controller:

- `static/search-palette.js` is the transient, keyboard-first Quick Search dialog
- a future navigation-panel search box is a persistent surface that can show file
  groups, content excerpts, progress, scope controls, and more results
- later plugins may add entry points only through the documented SDK and provider
  registration boundary

The controller accepts synchronous and asynchronous providers through one
promise-compatible contract:

```text
SearchRequest
  query
  target: file | all | content
  match: fuzzy | literal | regex | approximate
  scope (optional)

SearchOptions
  includeFallback (optional explicit complete-coverage request)

SearchProvider
  id: stable provider identifier
  activation: immediate | fallback
  supports(request) -> bool
  search(request, context, signal) -> SearchBatch or Promise<SearchBatch>

SearchBatch
  provider_id
  results[]
  complete
  truncated
  revision (optional)
  status_message (optional)

FileResult
  kind: file
  id
  path
  label
  description
  score
  match_ranges[]

PullResult
  kind: pull
  id
  number
  title
  state

TextResult
  kind: text
  id
  path
  line
  column
  excerpt
  match_ranges[]
```

`complete` describes the provider’s candidate universe, while `truncated` describes the
returned result list.
The controller never infers one from the other.
It cancels the previous request when the query, mode, or scope changes and drops any
late batch whose request identity is no longer active.
Activation defaults to `immediate`, and immediate providers run together.
Fallback providers run only when the immediate composition is empty and incomplete, or
when a surface explicitly requests complete coverage.
It deduplicates results by kind and identity, using the path for a file and the number
for a PR in the served repository.
Each surface preserves its selected result by identity when asynchronous results arrive
so the highlight stays on the same item.

Phase 1 has one filename provider, so its ordinal scores are meaningful within one
batch. Before local and server filename batches can appear together, Phase 2 must either
define one cross-runtime comparable rank or let an authoritative complete batch replace
incomplete local results.
It must likewise define when complete server coverage supersedes incomplete local
coverage in aggregate status; provider-local ordinals and a conjunction of batch
completeness are not sufficient for an explicit complete search.

A folder search sends `{target: file, match: fuzzy}`. A GitHub repository uses
`target: all` to let the repository PR provider participate alongside the file provider.
The contract reserves literal, regex, and approximate matching for separate content
providers.
A future navigation-panel surface can select these capabilities explicitly and
group `TextResult` values by path without changing the Phase 1 palette.
For an empty Phase 1 query, the combobox placeholder explains what the field accepts and
the status region reports the observed file count and catalog completeness.
The two elements do not repeat the same instruction.

Keep the request and result unions limited to the kinds in use.
Providers stay independent of dialog elements.

### Known File Catalog

`static/known-file-catalog.js` owns the minimal client-side search candidates.
It stores only the fields required for discovery and navigation: path, basename, logical
extension when available, and the source that last observed the entry.
It does not duplicate file contents, directory aggregates, plugin views, or every
`FsEntry` field.

The application shell feeds the catalog through explicit adapters:

- the initial `/api/tree` response
- every lazy `/api/tree` subtree response, including rows beyond the first mounted page
- every `/api/recent` flat response
- `fs.snapshot` and `fs.change` file entries
- successful direct navigation to a file that was not observed through another source

Observation is idempotent by path.
Directory nodes are traversed to discover file leaves but are not candidates.
A root swap or `fs.resync_required` clears the catalog before new observations arrive.
Scoped remove operations delete matching candidates, but the catalog remains explicitly
partial and potentially stale for deep paths because the depth-two stream cannot report
every deep removal.

The catalog exposes an immutable snapshot and metadata:

```text
{ files, observed_count, complete, source_summary, revision }
```

Phase 1 always reports `complete=false` because observing all visible responses does not
prove that every inventory path reached the browser.
A later provider may report complete server results without changing this local fact.

### Client Fuzzy Matching

`static/file-fuzzy-match.js` is a pure strict module with deterministic tests and no new
dependency. A candidate is eligible when every query character can be matched in order
against its basename or served-root-relative path.
Queries without `/` compare the basename first and may fall back to the full path;
queries containing `/` compare path segments directly.

The scorer returns a named ranking vector instead of hiding behavior in one unexplained
number:

```text
FuzzyRank
  match_class
  boundary_hits
  contiguous_chars
  run_count
  gap_chars
  start_offset
  candidate_length
  directory_depth
  normalized_path
  original_path
```

Results use a deterministic comparison chain in this order:

1. `match_class`: exact basename, basename prefix, contiguous basename, basename
   subsequence, path-segment match, then full-path subsequence
2. More query characters on camel-case, dash, underscore, dot, or path-segment
   boundaries
3. More contiguous matched characters
4. Fewer matched runs and fewer skipped characters between runs
5. Earlier first match and fewer unmatched candidate characters
6. Shallower directory depth
7. Normalized path using deterministic code-unit ordering, then original path, as the
   total-order tie-breaker

This ordering makes exact and basename-local matches categorically better than matches
found only in a parent directory.
It also keeps tuning reviewable: changing the priority of a named component is distinct
from changing how that component is calculated.
The implementation may encode the vector as numbers for efficiency, but must expose the
named components to tests and diagnostic fixtures.

The initial ranking policy includes:

- exact basename and basename-prefix priority
- path-segment, word-boundary, camel-case, dash, underscore, and dot boundaries
- contiguous-character preference
- gap, candidate-length, and directory-depth penalties
- case-insensitive matching with an original-path final tie-breaker

Queries containing `/` remain path-aware.
For example, `srcapp` can match `src/metabrowser/static/app.js`, while `app` gives more
weight to the basename than to a parent directory named `app`. The result includes
character ranges so the palette can highlight why a candidate matched.

`tests/fixtures/file_fuzzy_ranking.json` is the review surface for ranking behavior.
Each scenario records a query, candidate paths, expected order, a short rationale, and
tags such as `exact`, `basename-vs-parent`, `boundary`, `gaps`, `path`, `case`,
`punctuation`, `unicode`, or `tie`. The fixture must cover both obvious winners and
close calls where a maintainer may want to revise the policy.
Every ranking change updates the fixture and the spike report at
`docs/project/research/research-2026-07-31-fuzzy-file-ranking.md` with the affected
before-and-after examples.

The file provider prepares the query once and scans the resident catalog while retaining
only the best results.
An ordered-subsequence check rejects a basename or full path before the matcher
allocates highlight offsets or scores an alignment.
Eligible candidates keep the same ranking and match ranges.

Small catalogs use a synchronous fast path.
Larger catalogs scan in cancellable chunks and yield through the same posted-task
scheduler as catalog updates.
This avoids the browser’s nested timer delay between chunks.
Measurements, rather than candidate count alone, decide whether a Web Worker is needed.

### Provider Selection and Fallback

Provider orchestration follows these rules:

1. The local file provider runs immediately for every non-empty filename query.
2. Phase 1 stops there and labels zero results as “No matches in *N* files.”
   If the catalog is incomplete, the status identifies the indexed scope and says that
   scanning continues.
3. After the server filename provider exists, the controller starts it automatically
   only when the local result set is empty and the local catalog is incomplete.
4. An explicit “Search all indexed files” action can start the server provider even when
   local matches exist.
5. Filename results never trigger full-text work automatically.
   If filename providers return no result, the active surface may offer “Search contents
   for …” as an explicit mode change.

This policy makes the common local hit immediate, gives incomplete local search a
complete fallback, and avoids changing query meaning or starting expensive content work
without user intent.
It is also compatible with a persistent nav search box: that surface can expose file and
content modes continuously, while the palette stays specialized for navigation.

### Pull-Request Completions

A GitHub checkout or managed repository offers the PR provider in Quick Search.
Type `#` to see recent cached PRs across open, closed, merged, and draft states.
Continue with digits to match PR number prefixes, with the exact PR first when cached.
Continue with words to match only PR titles.
A bare number checks the exact PR alongside file matches.
Other unprefixed queries look for title terms alongside file matches.
See `mb-jbfs`. Title terms match case-insensitively as literal substrings.
Multiple terms must all match the title.

The provider sends an abortable, debounced GET to the Pulls endpoint’s `q` mode.
The endpoint reads the same private SQLite catalog as the Pulls tab and projects the PR
number, title, and state.
Typing reads only cached summary data.
Catalog warming uses the shared Pulls refresh job and its existing rate and retry
controls. Cached matches appear as soon as they are available.
While the catalog is refreshing, an active recent, prefix, or title query checks for new
results within a bounded window.
The response separates catalog completeness, the title scan’s work limit, and the result
limit. The palette labels a list that has more matching results.
See
[Search From the Catalog](../done/plan-2026-10-01-github-pulls-tab.md#search-from-the-catalog).

A PR option shows its title, number, and state in the same listbox as file options.
The accessible name identifies the result as a pull request.
Keep the selected result by identity when another provider replies and make held rows
inactive while the input describes a different query.
Selecting a PR opens its Conversation through the same route as a direct link.
The address activates Pulls and adds one history entry.
Back returns to the previous selection.

### Keyboard and Accessibility Contract

The shared dispatcher, canonical key presentation, Help copy, hints, and modal shell are
owned by the
[contextual keyboard Help and tree-navigation plan](../done/plan-2026-08-12-contextual-keyboard-help-and-tree-navigation.md).
The same keyboard contract applies to file and PR results.

- `T` or `/` opens the finder with an empty query; `/` prevents the browser’s quick-find
  action
- the global handler ignores events already prevented, modifier chords, composition, and
  editable targets; pressing `/` inside the finder inserts the character normally
- `ArrowDown`, `ArrowUp`, `Home`, and `End` change the active result
- `Enter` opens the active result
- `Escape` closes the finder and restores the element focused before it opened
- opening an already-open finder focuses and selects its query rather than creating a
  second instance
- the palette uses a labelled dialog, a combobox with `aria-expanded` and
  `aria-controls`, a listbox, options, `aria-activedescendant`, and a polite status
  region for provider progress and completeness
- mouse selection and outside-click dismissal match the keyboard result path

The palette is attached outside replaceable tree and preview containers.
Inventory renders therefore cannot discard its focus or state.
Result rows show the basename as the label and the parent path as secondary text, reuse
the existing file icon vocabulary, and mount only the bounded result set.

### Navigation and Failure Contract

Opening a file delegates to an injected application action backed by `navigateToPath`.
The action should return a success or failure result so the palette can distinguish a
successful open from a stale catalog hit.
On success, the palette closes and the action returns the preview or other destination
that should receive focus.
Cancellation, Escape, and outside-click dismissal instead restore the element focused
before the palette opened.
On a not-found response, the catalog removes that path, the palette stays open, and an
inline status says that the file is no longer available.
Other failures preserve the query and result list and expose a retryable error.

### Catalog Feed: Client-Complete Filenames

Phase 2 makes the local catalog complete instead of adding a per-query server provider.
This supersedes this document’s original constraint that the browser must not download a
complete filename catalog — that constraint was sized against unfiltered inventories,
and measurement showed ~98% of a typical inventory is gitignored (this repository: ~270
non-gitignored files out of ~12,500 indexed).
The decision record is bead `mb-ci04`; at the 100k-non-ignored design center the full
catalog is 6–8 MB of minimal JSON, 1–2 MB gzipped, transferred once.

The feed has two halves, split along what each transport is actually good at:

**Bulk: `GET /api/catalog`.** A one-shot JSON response containing every non-gitignored
file at `all-known` scope in a minimal shape —
`{complete, truncated, revision, files: [{p, e}]}` where `p` is the served-root-relative
path and `e` the logical extension.
One-shot JSON is the right transport for bulk state because the gzip middleware
compresses it automatically (SSE is never compressed — Starlette excludes
`text/event-stream`), it can carry an ETag for cheap revalidation, and it can be encoded
off the event loop instead of as one synchronous dump inside the stream handler.
The full `FsEntry` wire shape is ~308 bytes across 16 fields, most of them
tree-decoration data the catalog never reads; the minimal shape is ~60–80 bytes raw.

**Deltas: `catalog.change` on the existing event stream.** Every `fs.change` batch
already flows through one inventory choke point; that point also derives a minimal
`catalog.change` event — file upserts as `{p, e}` (an upsert whose entry is gitignored
becomes an exact catalog removal, handling ignore-state flips), retained
file-to-directory or file-to-symlink transitions as provenance-independent exact
invalidations, removes passed through, and ordinary directory-only batches emitting
nothing. The provider carries only those type transitions through the bounded change
contract; the empty field is omitted from ordinary wire payloads.
Event-scope filtering passes non-`fs.change` event types through unchanged on every
scope, so the depth-two tree stream carries complete catalog deltas with no filter
changes, no second `EventSource`, and no separate resync story.

**Convergence without a consistency token.** The client opens the event stream first,
buffers `catalog.change` events, fetches `/api/catalog`, applies the bulk, then replays
the buffer. Ops are idempotent by path, so overlap between the snapshot and buffered
deltas converges.
The catalog refetches when delta continuity is lost: every event-stream
reopen and `fs.resync_required`. The sentinel paired with an open does not duplicate
that fetch; an unpaired sentinel still repairs defensively.
On one uninterrupted stream, walker completion only flips the completeness flag because
live ops already converged the data.
If a reconnect fetch landed mid-walk, it could not prove which files were deleted during
the gap, so the completion event triggers one finished, authoritative membership fetch
before the catalog claims convergence.

The client keeps its observation seams (initial tree, lazy subtrees, recent,
navigation): they provide coverage before the first fetch resolves and when
`EventSource` is unavailable, where the one-shot fetch alone still delivers
complete-as-of-fetch coverage.

**Bounded server search stays the beyond-cap fallback.** The original
`/api/search/files` design (consistent snapshot, Python scorer sharing the golden
fixtures, honest truncation metadata) is retained in bead `mb-3arq`, deferred until a
root whose *non-ignored* file count makes client-complete unreasonable is a demonstrated
use case. The provider runtime already supports it through fallback activation.

### Full-Text Provider

Phase 3 adds an explicit `text` mode and a separate endpoint:

```text
GET /api/search/text?q=needle&path=optional/subtree&limit=100
```

Full-text search has a different result and cost model from filename search.
Results include a file path, line and column, a bounded excerpt, and highlighted ranges.
The request contract must bound query length, subtree scope, files examined, bytes read,
wall time, result count, excerpt size, and decompression.
It applies the served-root containment and ignore policy and reads only file types the
existing preview pipeline classifies as text-searchable.

The implementation phase starts with a measured engine spike.
Metabrowser cannot assume `rg` is installed, and adding a runtime search dependency
requires supply-chain review.
The spike compares a bounded internal scanner with an optional subprocess adapter and
records cancellation, encoding, compressed-file, remote-root, and large-file behavior
before the engine becomes a contract.

Opening a text result requires a location-aware extension to the navigation action.
The file opens through the normal preview route, then a renderer that supports locations
reveals the match.
Renderers that do not support locations still open the file and report
that the exact line could not be focused.

### Separation From Unified Filtering

Quick file and full-text queries are transient discovery commands.
They do not persist through `mb.prefs`, change the Current or Recent chips, dim the
Files tree, or become a `FilterState` keyword dimension.

Complete filter hide mode needs a tree-shaped projection with ancestor directories and
filtered aggregates.
The unified-filtering plan owns that contract through a distinct `/api/filter/tree`
route. This keeps filename results flat, content results location-oriented, and filter
results hierarchical.

## Implementation Plan

### Phase 0: Existing Prerequisites

- [x] Build the bounded asynchronous inventory, lazy tree, index status endpoints, and
  live event plane
- [x] Provide `navigateToPath` and lazy reveal behavior that can open an unmounted path
- [ ] Add a monotonic public inventory revision and a revision-only event that survives
  event-scope filtering without sending deep entry snapshots.
  Only the deferred server filename provider (`mb-3arq`) needs it; the client catalog
  converges through `catalog.change` and its own change subscription (Phase 2.1)

### Phase 1: Client-Only Quick File Finder

- [x] Write the fuzzy-ranking spike report and scenario fixture, including the named
  comparison vector, expected ordering, rationale, and a tuning-change checklist
- [x] Add the DOM-independent search controller, request identity, cancellation, batch
  metadata, immediate and fallback provider activation, and flat file-result composition
- [x] Add the strict `known-file-catalog.js` module and feed it from initial tree, lazy
  tree, Recent, event, and successful-navigation observations
- [x] Add the pure fuzzy matcher with the documented comparison vector, path-aware
  scoring, match ranges, stable ties, and shared golden fixtures
- [x] Add a local provider that searches all catalog candidates, retains a bounded top
  set, yields during large scans, and cancels obsolete queries
- [x] Add `search-palette.js`, the `/` shortcut, accessible dialog and listbox behavior,
  focus restoration, pointer interaction, and a visible candidate-completeness status
- [x] Keep palette rendering and selection state outside provider implementations; add a
  headless contract test proving the local provider can run without palette DOM
- [x] Inject the existing navigation action, return an open outcome, and handle stale
  not-found candidates without losing the active query
- [x] Add performance fixtures for result latency, input responsiveness, and DOM count
  across shallow, Recent-sized, and heavily expanded client catalogs

### Phase 2: Client-Complete Catalog Feed

- [x] Add the `catalog.change` derivation at the inventory emit choke point, with
  ignore-flip removals, exact file-to-non-file invalidations, and ordinary directory
  skipping
- [x] Emit `capability.update` on walker completion so completeness is push-based
- [x] Add `GET /api/catalog` with the minimal non-gitignored file shape, off-event-loop
  encoding, an ETag with 304 support, and honest complete/truncated metadata
- [x] Give the known-file catalog a bulk-apply path, a `catalog.change` apply path, a
  real completeness state, and a revision-memoized snapshot
- [x] Add the catalog feed module owning connect-then-fetch ordering, delta buffering
  and replay, reopen/resync refetch triggers, and a final authoritative fetch when a
  reconnect payload landed mid-walk
- [x] Wire the feed into the event-stream handlers and update palette and provider
  status wording for the complete case
- [ ] Measure payload size, transfer time, and scan latency at the inventory cap.
  exp-034 priced `/api/catalog` at 300,000 rows on a settled flat corpus, a 15.9 MB body
  in 2,575 ms (`mb-qtgj`); the 500,000-file cap itself is unmeasured

The feed is authoritative about membership, not just contents.
A payload from a finished walk lists every file the index holds, so applying it retires
feed-sourced paths it no longer names; that is what lets a refetch express a deletion
that happened while the stream was down.
Paths seated by explicit navigation are the one exception, because a gitignored file the
user opened is absent from the feed by design.

Known limits:

- A truncated walk is complete for the index and permanently incomplete for the root, so
  the catalog reports incomplete coverage and the beyond-cap fallback stays deferred to
  `mb-3arq`.

### Phase 2.1: Convergence and Removal Cost

Two consequences of a catalog that is now complete and live, rather than a shallow set
that rarely moved.

- [x] Give the catalog a change subscription and re-run the palette’s active query when
  coverage moves underneath it (`mb-lzvb`)
- [x] Make batched removal cost independent of the number of removed paths (`mb-r8yg`)

**Convergence.** The palette subscribes to the search controller only, and the
controller publishes only in response to a keystroke, so a query typed while the bulk
feed is still arriving keeps its original results after coverage completes.
The catalog gains the subscriber list `fileStore` already has in `app.js`, and the
palette re-runs the active query, coalesced, when the revision moves.
This is safe because the machinery it rides is already tested: superseded searches
cancel, selection is preserved by result id, a re-run of an unchanged query repaints
through the held-rows path without flicker, and the query text never changes so rows
never go inert. The idle status line refreshes off the same signal.

The notification carries **invalidation only** — no snapshot, not even the revision.
That is load-bearing rather than stylistic.
The palette installs its listener for the application lifetime, so anything the notifier
computes runs on every delta, navigation, tree update, and resync, including while the
palette is closed, and ahead of the coalescing window meant to absorb exactly that.
Projecting a snapshot there sorts the whole catalog: measured at 500,000 files, one
upsert cost 0.01 ms with no subscriber and 149 ms with an idle no-op subscriber.
Passing nothing returns it to 0.01 ms and removes a correctness trap as well, because a
payload computed once before any listener runs is stale for every listener after one
that writes back. Consumers call `snapshot()` when they are ready to use it.

**Removal cost.** `removeWithoutRevision()` scans every entry per removed path to catch
directory-prefix removals.
That was cheap against a depth-2 set and is not against a complete one: a branch switch
or bulk delete is O(n·m) on the UI thread.

Grouping consecutive removes into one sweep is only half the fix, and the smaller half.
Testing each surviving entry against every removed prefix is still O(n·m); it merely
saves repeated map traversal.
The sweep instead asks the question from the candidate’s side — walk the entry’s
ancestor directories and look each up in a set of removed paths — so cost per entry is
its path depth rather than the size of the removal list.

Measured over 100k entries, one batch, removing every listed directory:

| Removes in the batch | Per-path scan | Ancestor lookup |
| --- | --- | --- |
| 100 | 95 ms | 32 ms |
| 500 | 358 ms | 35 ms |
| 2000 | 1441 ms | 52 ms |

Semantics are unchanged: only consecutive removes are collapsed, so a remove followed by
an upsert beneath it still keeps the child.
The behavior tests pin that ordering, which is what batching could plausibly break; the
speedup itself is a benchmark result rather than a CI assertion, because timing tests
are flaky.

Two alternatives were considered and are recorded so they are not rediscovered:

- A **segment trie** (nested maps keyed by path segment) gives subtree deletion the
  right asymptotics, but it only earns its complexity past the design center — where the
  dominant cost is the provider scan itself, not removals, and the answer is the
  server-side fallback rather than client data-structure work.
  Deferred behind the measurement checkbox above (`mb-s8zj`).
- A **deferred sweep** (mark removed prefixes, filter at snapshot time) looks free
  because `snapshot()` already pays a sort per revision, but `remove(dir)` followed by
  `upsert(child)` is only correct if every entry carries a sequence number.
  That is epoch semantics arriving through a performance patch, and it trades a bounded
  cost problem for an unbounded correctness one.
  Rejected.

### Phase 2 (deferred): Bounded Server Filename Search

Deferred to bead `mb-3arq` as the beyond-cap fallback; see “Catalog Feed” above for the
retained scope.

### Phase 3: Bounded Full-Text Search

- [ ] Run and record the engine spike before selecting an internal scanner, optional
  subprocess adapter, or other implementation
- [ ] Define text-searchability, encoding, compressed-file, large-file, ignore, timeout,
  byte, result, and excerpt policies
- [ ] Add bounded `/api/search/text` execution, cancellation, progress, and truncation
  metadata
- [ ] Add the explicit text mode, the no-filename-match content-search action, a
  persistent nav-panel search surface, grouped path/location results, and location-aware
  navigation
- [ ] Start with literal content matching; expose regex or approximate matching only
  through provider capability metadata and after separate correctness and performance
  evidence
- [ ] Test supported and unsupported renderers, stale files, concurrent changes, remote
  roots, and partial results

### Phase 4: Evidence-Gated Indexing

- [ ] Evaluate a secondary in-memory filename index only if bounded inventory scans miss
  the server query-latency budget
- [ ] Evaluate persisted filename or full-text metadata only if measured warm-start or
  capacity costs justify invalidation, versioning, and supply-chain complexity
- [ ] Evaluate a Web Worker only if chunked local search misses the input-responsiveness
  budget

## Testing Strategy

- Unit-test catalog ingestion, deduplication, source metadata, scoped removal, root
  resync, and immutable snapshots
- Golden-test fuzzy scoring for basename preference, boundaries, gaps, path queries,
  case, punctuation, Unicode, equal scores, and no match in JavaScript and Python
- DOM-test shortcut guards, focus restoration, composition, combobox/listbox semantics,
  result navigation, selection stability during asynchronous updates, outside click, and
  error recovery
- Integration-test initial tree, lazy subtree, Recent, event, and direct-navigation
  candidates flowing into one catalog
- Route-test malformed and oversized queries, containment, ignore policy, aborts,
  concurrent inventory changes, stale revisions, timeouts, and independent truncation
  fields
- Real-browser-test opening `T` and `/`, fuzzy selection and location reveal for an
  unmounted file, keyboard movement and dismissal, and honest complete-catalog status;
  test zero-local fallback and full-text mode switching with their later phases
- Golden-test exact PR number, title terms, mixed file and PR results, and late query
  responses. Verify the browserless palette opens the selected PR through its route.
- Browser-test PR completions on a GitHub checkout and a managed repository with warm
  and cold catalog data.
  Check keyboard and pointer selection, Back, and readable results from a saved catalog
  with `gh` unavailable.
- Record server work, client input delay, payload size, and mounted result count against
  public synthetic large-tree and large-text fixtures

## Risks and Mitigations

| Risk | Mitigation |
| --- | --- |
| Users mistake local results for the full root | Show the indexed count and explain that more files may appear while scanning continues |
| A deep file changes while the browser stream is disconnected | Pass complete catalog deltas through every stream scope and require one finished membership refetch after a reconnect gap |
| Fuzzy scoring blocks typing as the observed catalog grows | Bound displayed results, cancel obsolete searches, scan in yielding chunks, and add a Worker only after measurement |
| Server results reorder the highlighted local row | Preserve selection by result identity and use deterministic provider priority and tie-breaking |
| Automatic full-text fallback surprises users or scans large roots | Offer an explicit content-search action rather than starting content work automatically |
| One endpoint accumulates incompatible result shapes | Keep `/api/search/files`, `/api/search/text`, and `/api/filter/tree` separate behind one UI provider contract |
| A printable Quick Search shortcut interferes with document editing or browser behavior | Ignore editable, composing, modified, and already-handled events; cover every guard in DOM and real-browser tests |

## Rollout Plan

Phases 1 and 2 ship together in v0.3.0. Search stays client-side and bounded, while one
minimal startup catalog payload plus live deltas makes filename coverage complete over
the non-gitignored inventory.
The feed adds no public SDK method, persisted preference, or per-query request.
Phase 3 adds content search as an explicit mode after its engine and resource budgets
are measured.

## Phase 1 Spike Findings

Phase 1 was validated as a client-only navigation spike:

- `T` or `/` opens one modal Quick File surface; filename and path input uses the
  documented ordered-subsequence rank vector and opens through normal preview navigation
- the catalog includes files learned from initial and lazy trees, Recent responses,
  inventory events, and successful direct navigation, regardless of mounted tree rows
- search retains at most 100 results, cancels obsolete work, yields during large scans,
  and makes no search request
- the runtime keeps immediate and fallback providers separate, so a later server
  filename provider can run after an empty incomplete local result or an explicit
  complete-search action
- keyboard, pointer, focus, modal semantics, stale results, duplicate basenames, lazy
  unmounted paths, and replacement queries passed DOM and real-browser acceptance

The [ranking report](../../research/research-2026-07-31-fuzzy-file-ranking.md) records
the golden scenarios and measured shallow, 2,000-file, 50,000-file, and real-browser
fixtures. The full repository gate passed with the spike enabled.

Phase 1 shipped with the limits below.
Phase 2 and 2.1 closed the first two; the rest still hold.
They are listed apart so later work does not reopen questions that have already been
answered.

Closed since:

- local coverage was partial.
  The Phase 2 catalog feed makes the candidate set the whole non-gitignored inventory —
  complete once the walk finishes, and honestly incomplete when the walk stopped at the
  max-files cap.
- a query used one catalog snapshot, so files observed while it stayed open appeared
  only after the next input change or a reopen.
  Phase 2.1 re-runs the active query, coalesced, when coverage moves underneath it.

Still open, deliberate or evidence-gated:

- the local provider publishes one completed batch, so 50,000 observed files took about
  0.8 seconds to complete on the measured machine even though chunking kept queued input
  responsive
- matching does not perform typo correction, transposition, accent folding, or Unicode
  canonical normalization
- provider scores are batch ordinals; the deferred server provider (`mb-3arq`) must
  resolve comparable cross-runtime ranking before an explicit complete filename search
  is exposed
- content search, grouped excerpts, location reveal, and a persistent navigation-panel
  surface remain Phase 3 work

## Open Questions

- Which measured catalog size, transfer, or query-latency threshold should activate the
  bounded server filename provider?
- Which query-latency and input-delay budgets should trigger a secondary filename index
  or Web Worker?
- Which full-text engine satisfies offline installation, cancellation, remote-root,
  encoding, and supply-chain constraints?
- Which core and plugin renderers should support exact line and column reveal in the
  first full-text phase?
- Should a future persistent full-text panel share query history with the transient
  palette, or only reuse providers and result renderers?

## Phase 1 Acceptance Criteria

- `T` or `/` opens one finder and does not fire from editable, composing, modified, or
  already-handled keyboard events
- Typing fuzzy-matches every file observed from tree, lazy subtree, Recent, event, and
  successful navigation sources without making a search request
- Basename matches rank above equivalent parent-path matches and ordering is stable
- Arrow keys, Home, End, Enter, Escape, pointer selection, focus restoration, and screen
  reader semantics work as documented
- Selecting a result opens it through existing navigation even when its tree row is not
  mounted
- A stale not-found result is removed without clearing the query
- The finder reports observed candidate count and incomplete local coverage
- Search work and mounted results remain bounded and do not delay initial tree or direct
  file preview

## References

- [Core architecture](../../../metabrowser-architecture.md)
- [Design system](../../../design-system.md)
- [Scanning state and recent directories](../paused/plan-2026-07-16-scanning-state-and-recent-directories.md)
- [VS Code Quick Access provider](https://github.com/microsoft/vscode/blob/main/src/vs/platform/quickinput/browser/pickerQuickAccess.ts)
- [VS Code file and text search service](https://github.com/microsoft/vscode/blob/main/src/vs/workbench/services/search/common/search.ts)
- [IntelliJ IDEA Search Everywhere](https://www.jetbrains.com/help/idea/searching-everywhere.html)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
