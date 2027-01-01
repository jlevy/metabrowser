# Metabrowser Technical Architecture

**Status:** This overview describes the implemented system.
Active plans and records live under [project records](project/README.md#project-records)
and in `tbd` beads.

Metabrowser serves a folder or a Git revision through a Python process.
A browser tab and a native macOS window read the same routes and load the same views.
The command line can also query those routes directly, so an agent can inspect the data
behind a page it opens for a reader.
[Metabrowser Concepts](metabrowser-concepts.md) explains what a reader opens and how the
choice of source affects a view.
[Metabrowser System Design](metabrowser-system-design.md) explains the choices that led
to this structure.

## From a Target to a Page

1. A reader or agent gives `metab open TARGET` a folder, file, or GitHub URL. With the
   default automatic preference, a compatible installed Mac app opens the target.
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
   The same routes are available through `metab api`.
   [Views, Models, and Routes](project/architecture/arch-views-models-routes.md) maps
   the visible pages to their data.

## Layers

```text
metab CLI (cli/)                          native macOS shell (apps/macos/)
  │ serves, or answers api in process       │ supervises servers for open roots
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
| CLI | `cli/` | Parse subcommands, start the server and open the page, run `api`, `show`, `walk` and `diff` in process, and tunnel to a remote host | [CLI](project/architecture/arch-cli.md) |
| Server and routes | `server.py`, `view_routes.py`, `paths_safe.py`, `gz_io.py`, `http_caching.py`, `asset_stamps.py`, `inert_html.py`, `kpress_adapter.py` | Resolve every path beneath the served root, answer envelopes, raw bytes, and assets, and apply the content-trust model | [Server and Content](project/architecture/arch-server-and-content.md), [the map](project/architecture/arch-views-models-routes.md) |
| Inventory provider and engine | `inventory_engine/` (`contract.py`, `coordinator.py`, `factory.py`, engines under `providers/`), `inventory_rollup.py`, `file_type_registry.py`; the Python engine’s `walker.py` and `watch_backends.py`; `walk.py` for `--walk` | Hold a bounded index of the served tree and answer bounded, versioned queries over it | [Inventory Provider](project/architecture/arch-inventory-provider.md), [Python Engine](project/architecture/arch-inventory-engine-python.md) |
| Live delivery | `events.py`, `events_route.py`, `sse.py`, `active_tracker.py`, `activity.py`; `static/catalog-feed.js` | Carry the provider’s change feed to the browser’s stores, and recover a client that falls behind | [Live Delivery](project/architecture/arch-live-delivery.md) |
| Git | `git/` | Run every Git command on a served repository through one bounded process boundary (`git/process.py`), and serve history, graph checkpoints, commit detail, and Git trees | [Git](project/architecture/arch-git.md) |
| Source sessions and pins | `source.py`, `source_routes.py`, `root_identity.py`; `static/source-pin-guard.js` | Hold the one view a server shows, a folder’s working tree or a pinned revision, with its capabilities, and switch the pin | [Open Modes](project/architecture/arch-open-modes.md), [Source Sessions and Pins](project/architecture/arch-source-sessions-and-pins.md) |
| Diff | `diff/`, `builtin_plugins/diff/` | Build change sets from patch files, commits, and pull requests in File Diff Format, and hydrate them file by file | [Diff Pipeline](project/architecture/arch-diff-pipeline.md) |
| Repository cache and mirrors | `cache/`, `mirror_refresh.py` | Acquire repositories into the application cache as mirrors, keep their records, and refresh them in the background | [Storage and Data Flow](project/architecture/arch-storage-and-data-flow.md), [SQLite](project/architecture/arch-sqlite.md), [Repository Stores](project/architecture/arch-repository-stores.md), [Mirror Acquisition and Refresh](project/architecture/arch-mirror-acquisition-and-refresh.md) |
| GitHub provider | `builtin_plugins/github/`, behind `cache/providers.py` | Reduce GitHub URLs to sources and pins, and serve pull-request records, the catalog, changed files, checks, and stacks through `gh` | [GitHub Pull Requests](project/architecture/arch-plugin-github.md) |
| Kinds and plugin system | `plugin_loader/`, `plugin_api.py`, `file_kinds.py`, `builtin_plugins/*/manifest.toml` | Discover and validate manifests, classify files into kinds, mount data hooks and plugin assets, and gate the SDK version | [Plugin System](project/architecture/arch-plugin-system.md), [the map](project/architecture/arch-views-models-routes.md) |
| Browser shell and SDK | `static/` (`app.js`, `navigation.js`, `main-tabs.js`, `plugin-sdk.js`, `asset-loader.js`) | Own navigation, the tree, tabs, client stores, view mounting and disposal, asset loading, and the `window.metabrowser` SDK | [Browser Shell](project/architecture/arch-browser-shell.md), [Plugins](plugin-sdk-reference.md) |
| Renderers | `builtin_plugins/*/` views; KPress for Markdown | Draw each kind within the bounds of the large-content rules | [the map](project/architecture/arch-views-models-routes.md), [Rendering Large Content](arch-large-content-rendering.md), [Design System](design-system.md) |
| Recent targets | `recent_targets.py`, `cli/recent_cli.py` | Keep the one list of folders and repositories the user opened lately, which every shell reads through `metab` | [Recent Targets](project/architecture/arch-recent-targets.md) |
| Native macOS shell | `apps/macos/` | Supervise servers for open roots, host the browser shell in `WKWebView`, and manage windows, recent items, and restore | [macOS App](project/architecture/arch-macos-app.md) |

## Contributor References

The [project index](project/README.md#architecture) lists subsystem documents and file
formats. To add a file type, start with
[Adding Something](project/architecture/arch-views-models-routes.md#adding-something)
and the [Plugin System](project/architecture/arch-plugin-system.md).
For the interface implementation, see
[Files](project/architecture/arch-interface-files.md),
[Git History](project/architecture/arch-interface-git-history.md),
[Diffs](project/architecture/arch-plugin-diff-interface.md),
[Pull Requests and Stacks](project/architecture/arch-plugin-github-interface.md), and
[Agent Sessions](project/architecture/arch-plugin-agents.md).

| Document | Subject |
| --- | --- |
| [arch-performance.md](arch-performance.md) | End-to-end frontend, backend, and `WKWebView` performance architecture, testing gates, and measurement harnesses |
| [arch-caching.md](arch-caching.md) | Five-tier caching, top-down and intent-driven prefetching, concurrency contracts, and unified invalidation |
| [arch-large-content-rendering.md](arch-large-content-rendering.md) | What is expensive in a browser, and the rules for setting a limit |
| [arch-web-performance.md](arch-web-performance.md) | How a performance change is measured in a real browser while the page stays correct |
| [dev-realtime-debugging.md](dev-realtime-debugging.md) | Timing on both sides of the HTTP boundary, to place a slow preview |
| [arch-engine-performance-model.md](arch-engine-performance-model.md) | What may run once per entry, for any engine behind the provider contract |

The [security policy](../SECURITY.md), [plugin guide](plugin-sdk-reference.md),
[design system](design-system.md), [end-to-end testing](dev-e2e-testing.md), and
[development guide](dev-workflow.md) cover the rest of the contributor’s path.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
