# Object Data Model, Store, and Views

**Status:** Phase 1 implemented (`mb-ihv9`): shared Python primitives
(`metabrowser.objects`), `metab --show` canonical `object:` identity, aligned
`--present` / `SelectionKind` tokens, shell-independent view-header frames
(`static/view-header.js`), browser `mb.objects` store, collection, and projection
handles (`static/plugin-sdk-views.js`), the on-demand `static/object-list.js` host, and
the GitHub `pull-request` object summary, facet lanes, and `/pulls` wide-row page.
Phases 2–4 (core object types, manifest declarations, and agent `ViewState` / `present`
intents) remain planned in the
[Object Data Model plan](../specs/active/plan-2026-11-14-object-data-model-and-views.md).

Metabrowser models every browsed entity—files, folders, commits, pull requests, and
future repository views—through one canonical type vocabulary, one shared browser object
store, and shared view-shape hosts so summary rows, full pages, and cross-surface badges
never drift into parallel ad-hoc schemas.

## Python Primitives (`metabrowser.objects`)

`src/metabrowser/objects/common.py` (re-exported by `metabrowser.objects`) defines
closed Pydantic v2 wire models (`extra="forbid"`) with zero `softschema` or `jsonschema`
import cost. `tests/test_objects_common.py` pins every contract and boundary check.

- **Vocabulary:** `CORE_OBJECT_TYPES`, `GITHUB_OBJECT_TYPES`, `OBJECT_TYPES`, and
  `VIEW_SHAPES` in `src/metabrowser/objects/common.py` define the canonical lowercase
  hyphenated object-type tokens and closed host-owned rendering shapes;
  `tests/test_objects_common.py` pins each tuple to the `ObjectType` and `ViewShape`
  `Literal` aliases.
- **Base header (`ObjectHeader`):** `type`, `id`, `href`, `title`, optional
  `updated_at`, and optional `actor`.
- **Shared value sub-objects:** `Reference`, `CollectionRef`, `Actor`, `ContributorId`,
  `BranchSide`, `ChangeTotals`, `FolderTotals`, `Label`, `LabelColor`, `CommitSha`, and
  `UtcTimestamp` (`format_utc_timestamp` / `parse_utc_timestamp`, fixed-width UTC
  seconds `YYYY-MM-DDTHH:MM:SSZ` so ISO string order matches chronological order).
- **Pull-request state (`PullRequestState`):**
  `derive_pull_request_state(*, state, draft=False, merged=False, merged_at=None)` maps
  raw GitHub fields to one four-valued token (`open`, `draft`, `merged`, `closed`).
- **Collection envelopes:**
  `collection_envelope(*, rows, next_after, complete, truncated, generation, extra=None)`
  builds the shared five-key paging envelope (`rows`, `next_after`, `complete`,
  `truncated`, `generation`) plus any non-colliding `extra` keys.
- **CLI and app alignment:** `cli/show_cli.py` prints `object: <type> <id>` on every
  `metab --show` response, and `cli/present.py` aligns `--present` target kinds and the
  macOS app’s `SelectionKind` (`apps/macos/metab-contract.toml`) to canonical
  object-type tokens with an explicit `is_root` boolean.

## Browser Object Store (`mb.objects`)

`static/plugin-sdk-views.js` instantiates one `MetabrowserObjectStore` singleton at
`window.metabrowser.objects` (on demand inside the `sdk-views` bundle, adding zero bytes
to the eager startup path).
`tests/dom/object-store-session.js` (`cli-ui-object-store.tryscript.md`,
`tests/test_object_store_session.py`) pins every invariant:

- **Typed storage and atomic facets:** `get(ref)`, `put(object, options?)`,
  `subscribe(ref, listener)`, and `ensure(ref, options?)` store canonical objects in
  per-type tables keyed by `canonicalObjectKey(ref)` (`(type, id)` with optional acyclic
  `parent` chain), validating headers and safe `href` values (`isSafeObjectHref`). Base
  summaries obey timestamp and same-feed monotonic generation precedence (`feed`,
  `generation`, `force`), while named facet lanes (such as `changes` and `readiness`)
  merge independently with monotonic `facetRevisions` (`facetsOnly`, `facets`,
  `facetRevisions`).
- **Collections and projections:** `registerCollection(name, factory)` /
  `collection(ref)` expose normalized live collection handles (`rows`, `freshness`,
  `more`, `refresh`, `subscribe`, `release`) shared across surfaces;
  `registerProjection(name, factory)` / `projection(ref)` expose ref-counted singleton
  aggregate projections with stale-while-revalidate caching, scope invalidation, and
  bounded idle LRU eviction.
- **How a refresh ended:** a projection handle’s `refreshRun(options)` starts the
  refresh that `refresh(options)` does and resolves, never rejecting, to how that run
  ended (`MetabrowserRefreshRun` in `static/types.d.ts`): `applied` with the answer the
  projection took; `failed` with the error that ended a run still the projection’s own;
  `superseded` when the projection had moved past the run, to another refresh, a
  restart, an invalidation, or its disposal; and `aborted` when the run’s request was
  aborted with nothing in its place, as a source aborts its ask when the browser loses
  its connection, or the handle had been released before it asked.
  The end is read from how the run’s own promise settled and whether the projection was
  still at that run, so nothing a source’s hook throws on the way tells another end, and
  a caller that joined the run hears the same.
  A caller decides its next step from that, not from the handle’s state when its promise
  settles: the projection’s subscribers are told first, and one of them may have started
  another run by then
  ([a view asks for what its rows lack](arch-plugin-github.md#contributors)). After
  `superseded` it looks at what overtook the run.
  After `aborted` nothing is on its way, so a caller that asked again as it heard would
  ask without end.
- **Scope isolation:** `setScope({ revision?, repository? })`, `scope()`, and
  `invalidateScope(targetScope)` drop `"revision"`, `"repository"`, or `"root"` entries,
  in-flight ensures, collections, and projections when the served revision pin or
  repository changes; `static/plugin-sdk-views.js` listens for `metabrowser:pin-changed`
  events to invalidate revision-scoped state automatically.
- **Restarting projections:** `restartProjections(names)` asks every live projection of
  those names afresh after the server discarded what their sources read: one a surface
  holds runs its explicit `refresh()` past the run on its way, whose answer is dropped,
  and keeps its value until the refresh answers; one no surface holds is disposed, so
  the next acquire reads with a new source.
  Work a source reports with `controls.track` belongs to the run that started it, as
  that run’s answer does (`trackedWork`): the restart drops its count, so a request the
  source’s cancel does not reach never holds the restarted projection at `refreshing`,
  and its late answer releases nothing the new run counts.
  The reset of saved GitHub data
  ([Clearing the Cache](arch-plugin-github.md#clearing-the-cache)) is its caller.
- **View registry and refresh integration:** `registerType`,
  `registerView(type, shape, renderer)`, `getView`, `registerRefreshPart`,
  `prefetchList`, and `mountList` connect registered renderers to the shared list host
  and navigation Refresh button.

### Revalidation

A source can say when what it holds is due to be read again: `revalidateAt(snapshot)`
answers a time in milliseconds, `Infinity` for only when a surface next takes it, or
null for never. The GitHub sources answer when an envelope’s hold lifts
([Refresh Holds](arch-plugin-github.md#refresh-holds)).

- **One timer per projection.** Each value a projection takes, and each read that fails,
  arms its one revalidation (`armRevalidation`) at that time, while a surface holds it.
  Release to idle and disposal clear it, and it belongs to the epoch it was armed in, so
  a restart, invalidation, or superseding refresh leaves it nothing to do.
- **Never sooner than a floor.** A time less than `REVALIDATION_RETRY_MS` ahead, as an
  answer that still names a hold already due or a failed read leaves, is read again
  after a wait that doubles each time to `REVALIDATION_RETRY_MAX_MS`, and an answer that
  names no time or one ahead starts it over.
  A server whose clock is behind the browser’s is read until it lets the ask through,
  and one that keeps naming a near time cannot read the projection in a loop.
- **Behind what it shows.** The read it starts joins one on its way and keeps the
  freshness shown until it lands, so a surface does not flash to loading.
- **As eagerly as its holders.** What a source asks of its own accord, at a lift as on a
  first read, is speculative only when every surface holding the projection then took it
  so (`controls.speculative()`), however eager one that has since left was.
- **Only on a shown page.** A revalidation due while the page is hidden waits until it
  is shown (`whenVisible`).
- **On take.** A surface that takes a projection whose value names a revalidation time,
  past or future, reads it first, in place of `onResume` and `onAcquire`, and its source
  decides what to ask once the answer lands.

`createObjectStore`’s `now`, `setTimeout`, `clearTimeout`, `isVisible`, and
`whenVisible` are what it runs on, so `tests/dom/github-refresh-hold-lift-session.js`
(`cli-ui-github-refresh-hold-lift.tryscript.md`,
`tests/test_github_refresh_hold_lift_session.py`) drives it on a recorded clock.

## Shared View-Header Frame and Object List Host

- **View-header frame (`static/view-header.js`):** `mountFrame` (exposed to plugins as
  `mb.mountViewHeaderFrame`) provides the shell-independent `.view-header` frame
  (optional eyebrow, heading row with icon and title group, whose title is followed by
  its `.view-header-end` slot for the View on GitHub button and then the metadata line,
  and `.tab-bar.view-header-tabs`) so route-backed plugin pages share the exact header
  anatomy and tokens of files and folders (`shell.view-header-frame` in the
  [Parity Registry](arch-parity-registry.md)).
- **Object list host (`static/object-list.js`):** an on-demand ES module (`object-list`
  bundle in `server.py`) exporting `createVariableWindow`, `createListModel`,
  `describeHeaderFallback`, `paintHeaderFallback`, and `mountList`. It provides
  variable-height virtual windowing, keyed DOM row reuse across refreshes and facet
  arrivals, single roving `tabindex` keyboard navigation
  (`ArrowUp`/`ArrowDown`/`J`/`K`/`Home`/`End`/`Enter`), optional collapsible group rows,
  anchor-preserving scroll updates, and clean disposal
  (`tests/dom/object-list-session.js`, `cli-ui-object-list.tryscript.md`,
  `tests/test_object_list_session.py`).

## First End-to-End Consumer: GitHub Pull Requests

Phase 1 validates the whole architecture on GitHub pull requests without changing the
SQLite catalog schema (`CATALOG_SCHEMA` in `builtin_plugins/github/pull_catalog.py`):

- **Server projection:** `PullRequestSummary(ObjectHeader)` and `project_pull_list_row`
  in `builtin_plugins/github/pull_list.py` project every catalog row on
  `GET /api/plugin/github/pulls`, `POST /api/plugin/github/pulls-refresh`, and
  `GET /api/plugin/github/stacks` leaders to one canonical `pull-request` object summary
  (`type`, `id`, `href`, `title`, `updated_at`, `actor`, `number`, `state`,
  `created_at`, `closed_at`, `merged_at`, `base`, `head`, `labels`).
- **Shared controller and facets:** `createPullsController` in `pulls-panel.js` seeds
  `mb.objects` with canonical `pull-request` objects and publishes `changes` (from
  `row-lines.js`) and `readiness` (from `row-readiness.js`) into keyed facet lanes while
  keeping its own compact `PullRow` comparison structure small.
- **Wide-row `/pulls` page:** `builtin_plugins/github/pulls-page.js` registers the
  `pull-request` type, `wide-row` renderer, and `pulls` collection source, mounting
  `/pulls` with `mb.mountViewHeaderFrame`, live Open / Closed / All filter tabs,
  `mb.mountCounterpart`, the shared faceted toolbar (`github-list-chrome.js`), and
  `mb.objects.mountList` (`tests/dom/github-pulls-page-session.js`,
  `cli-ui-github-pulls-page.tryscript.md`, `tests/test_github_pulls_page_chrome.py`).
  Under a filter or an order the rows are a window of the same saved list, put in the
  store as the list’s own feed, and `filtered-pulls.js` decides when it is read and what
  may be said of it (`tests/dom/github-filtered-pulls-session.js`,
  `cli-ui-github-filtered-pulls.tryscript.md`).
- **Wide-row `/issues` page and Issues sidebar:**
  `builtin_plugins/github/issues-page.js` and `issues-panel.js` register the `issue`
  type, `wide-row` renderer, and `issues` collection source backed by WAL
  `CATALOG_SCHEMA = 9` (`issues`, `issues_fts`, `issue_checkpoint`, `issue_ops`),
  sharing `github-list-chrome.js` with `/pulls`
  (`tests/dom/github-issues-page-session.js`, `cli-ui-github-issues-page.tryscript.md`).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
