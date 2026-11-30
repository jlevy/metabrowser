# Architecture

**Status:** This overview describes the implemented system.
The [roadmap](../TODO.md) tracks work in progress.

Metabrowser serves a folder or a Git revision through a Python process.
A browser tab and a native macOS window read the same routes and load the same views.
The command line can also query those routes directly, so an agent can inspect the data
behind a page it opens for a reader.
[Metabrowser Concepts](concepts.md) explains what a reader opens and how the choice of
source affects a view.

## From a Target to a Page

1. A reader or agent gives `metab TARGET --present` a folder, file, or GitHub URL. With
   the default automatic preference, a compatible installed Mac app opens the target.
   When no app can take it, `metab` starts a server and opens the page in a browser if
   browser delivery is enabled.
   The app supervises the servers it launches.
   [CLI](project/architecture/arch-cli.md) and
   [macOS App](project/architecture/arch-macos-app.md) describe both entry points.
2. The server resolves the target to a root and reads paths within it.
   For a working tree, the inventory scans in the background and streams changes to the
   shell. For a pinned revision, file reads come from Git objects, so readers can inspect
   a commit without checking it out.
   See [Open Modes](project/architecture/arch-open-modes.md) and
   [Live Delivery](project/architecture/arch-live-delivery.md).
3. Opening a file returns its kind and available views.
   A plugin supplies the renderer and can register a route for data the view needs.
   For example, a SQLite view asks the shared table routes for a page of records.
   The same routes are available through `metab --api`.
   [Views, Models, and Routes](project/architecture/arch-views-models-routes.md) maps
   the visible pages to their data.

## Layers

```text
metab CLI (cli/)                          native macOS shell (apps/macos/)
  │ serves, or answers --api in process     │ supervises servers for open roots
  ▼                                         ▼
server and routes (server.py)  ◄──  kinds and plugin system (plugin_loader/)
  ├─ source session (source.py): a folder’s working tree, or a pinned revision
  ├─ inventory provider (inventory_engine/): bounded queries over the served tree
  ├─ live delivery (events_route.py): the change feed as server-sent events
  ├─ Git (git/) and diff (diff/)
  └─ repository cache and mirrors (cache/), GitHub provider (builtin_plugins/github/)
  │ HTTP and server-sent events
  ▼
browser shell and SDK (static/)  ──►  renderers (builtin_plugins/*/)
```

Module paths are under `src/metabrowser/` unless they start with `apps/`.

| Layer | Modules | Job | Document |
| --- | --- | --- | --- |
| CLI | `cli/` | Parse the one flat command, start the server and open the page, run `--api`, `--show`, `--walk`, and `--diff` in process, and tunnel to a remote host | [CLI](project/architecture/arch-cli.md) |
| Server and routes | `server.py`, `view_routes.py`, `paths_safe.py`, `gz_io.py`, `http_caching.py`, `asset_stamps.py`, `inert_html.py`, `kpress_adapter.py` | Resolve every path beneath the served root, answer envelopes, raw bytes, and assets, and apply the content-trust model | [Server and Content](project/architecture/arch-server-and-content.md), [the map](project/architecture/arch-views-models-routes.md) |
| Inventory provider and engine | `inventory_engine/` (`contract.py`, `coordinator.py`, `factory.py`, `seams.py` for test and measurement seams, engines under `providers/`), `inventory_moved.py` for the retryable outcome, `inventory_rollup.py`, `file_type_registry.py`; the Python engine’s `walker.py` and `watch_backends.py`; `walk.py` for `--walk` | Hold a bounded index of the served tree and answer bounded, versioned queries over it | [Inventory Provider](project/architecture/arch-inventory-provider.md), [Python Engine](project/architecture/arch-inventory-engine-python.md), [fdu Engine](project/architecture/arch-inventory-engine-fdu.md) |
| Live delivery | `events.py`, `events_route.py`, `sse.py`, `active_tracker.py`, `activity.py`; `static/catalog-feed.js` | Carry the provider’s change feed to the browser’s stores, and recover a client that falls behind | [Live Delivery](project/architecture/arch-live-delivery.md) |
| Git | `git/` | Run every Git command on a served repository through one bounded process boundary (`git/process.py`), and serve history, graph checkpoints, commit detail, and Git trees | [Git](project/architecture/arch-git.md) |
| Source sessions and pins | `source.py`, `source_routes.py`, `root_identity.py`; `static/source-pin-guard.js` | Hold the one view a server shows, a folder’s working tree or a pinned revision, with its capabilities, and switch the pin | [Open Modes](project/architecture/arch-open-modes.md), [Source Sessions and Pins](project/architecture/arch-source-sessions-and-pins.md) |
| Diff | `diff/`, `builtin_plugins/diff/` | Build change sets from patch files, commits, and pull requests in File Diff Format, and hydrate them file by file | [Diff Pipeline](project/architecture/arch-diff-pipeline.md) |
| Repository cache and mirrors | `cache/`, `mirror_refresh.py` | Acquire repositories into the application cache as mirrors, keep their records, and refresh them in the background | [Repository Cache](project/architecture/arch-repository-cache.md), [Mirror Acquisition and Refresh](project/architecture/arch-mirror-acquisition-and-refresh.md) |
| GitHub provider | `builtin_plugins/github/`, behind `cache/providers.py` | Reduce GitHub URLs to sources and pins, and serve pull-request records, the catalog, changed files, checks, and stacks through `gh` | [GitHub Pull Requests](project/architecture/arch-github-pull-requests.md) |
| Kinds and plugin system | `plugin_loader/`, `plugin_api.py`, `file_kinds.py`, `builtin_plugins/*/manifest.toml` | Discover and validate manifests, classify files into kinds, mount data hooks and plugin assets, and gate the SDK version | [Plugin System](project/architecture/arch-plugin-system.md), [the map](project/architecture/arch-views-models-routes.md) |
| Browser shell and SDK | `static/` (`app.js`, `navigation.js`, `main-tabs.js`, `plugin-sdk.js`, `asset-loader.js`) | Own navigation, the tree, tabs, client stores, view mounting and disposal, asset loading, and the `window.metabrowser` SDK | [Browser Shell](project/architecture/arch-browser-shell.md), [Plugins](plugins.md) |
| Renderers | `builtin_plugins/*/` views; KPress for Markdown | Draw each kind within the bounds of the large-content rules | [the map](project/architecture/arch-views-models-routes.md), [Rendering Large Content](large-content-rendering.md), [Design System](design-system.md) |
| Recent targets | `recent_targets.py`, `cli/recent_cli.py` | Keep the one list of folders and repositories the user opened lately, which every shell reads through `metab` | [Recent Targets](project/architecture/arch-recent-targets.md) |
| Native macOS shell | `apps/macos/` | Supervise servers for open roots, host the browser shell in `WKWebView`, and manage windows, recent items, and restore | [macOS App](project/architecture/arch-macos-app.md) |

## Design Principles

- **Keep content inside its source and trust boundary.** A request resolves a path and
  the source it belongs to before the server decides what it may return.
  Pinned Git content always uses the untrusted profile, including a commit in the
  reader’s own checkout.
  [Server and Content](project/architecture/arch-server-and-content.md) describes the
  checks. The [Threat Model](project/architecture/arch-threat-model.md) connects each
  boundary to the evidence that exercises it.
- **Keep the meaning of a view accessible from the command line.** Routes own such
  decisions as which rows match a filter or which files belong to a diff.
  An agent can inspect them with `metab`. Golden transcripts record the results, and the
  [Parity Registry](project/architecture/arch-parity-registry.md) identifies the tests
  for interactions owned by the browser.
- **Give format-specific behavior to plugins.** The core resolves sources, classifies
  artifacts, and mounts views.
  A plugin can add a kind, a view for an existing kind, or a data source that uses an
  existing renderer. The server, shell, and built-in plugins ship in the same Python
  distribution, so a changed internal route and its callers ship together.
  See [Plugin Authoring](plugins.md) and
  [Compatibility and Legacy Code](development.md#compatibility-and-legacy-code).
- **Bound the work a reader waits for.** The inventory provider answers bounded queries
  while indexing continues.
  Expensive renderers load on demand, and a view’s limits reflect measurements in a real
  browser. The [inventory contract](project/architecture/arch-inventory-provider.md)
  defines what a caller can count on.
  [Rendering Large Content](large-content-rendering.md) and the
  [Scale Benchmark](scale-benchmark.md) describe how those bounds are measured.

## Contributor References

The [project index](project/README.md#architecture) lists subsystem documents and file
formats. To add a file type, start with
[Adding Something](project/architecture/arch-views-models-routes.md#adding-something)
and the [Plugin System](project/architecture/arch-plugin-system.md).

| Document | Subject |
| --- | --- |
| [large-content-rendering.md](large-content-rendering.md) | What is expensive in a browser, and the rules for setting a limit |
| [web-performance-framework.md](web-performance-framework.md) | How a performance change is measured in a real browser while the page stays correct |
| [realtime-debugging.md](realtime-debugging.md) | Timing on both sides of the HTTP boundary, to place a slow preview |
| [engine-performance-model.md](engine-performance-model.md) | What may run once per entry, for any engine behind the provider contract |

The [security policy](../SECURITY.md), [plugin guide](plugins.md),
[design system](design-system.md), [end-to-end testing](e2e-testing.md), and
[development guide](development.md) cover the rest of the contributor’s path.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
