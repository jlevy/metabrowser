# Feature: Protocol-First Trusted Plugin Backends and Live Per-Repo Activation

**Date:** 2027-01-01 (last updated 2027-01-01)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft. Replaces the stdio-worker and OS-confinement design in
`plan-2026-11-12-plugin-sources.md` (archived in pull request #1458).

## Overview

Metabrowser should let a user enable rich, domain-specific plugin functionality—custom
file kinds, interactive browser views, server-side computation, and JSONL log
adapters—from a trusted repository or local service inside an **already-running
Metabrowser CLI server or native macOS app**, with **instant UI activation**, **zero
reinstallation of `metab`**, **zero shared Python environment**, and **zero impact on
other open repositories**.

Instead of importing third-party Python modules into Metabrowser’s process or injecting
a host-shipped runtime into a foreign interpreter over custom stdio framing, the
boundary between Metabrowser and a plugin backend is a **small, versioned HTTP protocol
(`mb-backend/v1`)**. A plugin backend runs as an independent local process—in its
repository’s own Python `.venv`, or in Rust, Go, Node, or any language that speaks
HTTP—behind Metabrowser’s **same-origin HTTP gateway**. An optional, tiny Python helper
package lets Python authors stand up a conformant backend in a handful of lines without
ever depending on `metabrowser` itself.

Because the macOS app already runs one `metab serve <root>` process per opened folder,
enabling a backend attaches it strictly to that folder’s running server via a live,
atomic plugin overlay.
Enabling a backend switches open files immediately to the domain’s views; disabling or
crashing a backend reverts cleanly to built-in fallbacks without destabilizing core
browsing or any other window.

## Goals

- **Protocol boundary, not a software dependency:** Plugin backends speak a small,
  language-agnostic HTTP/1.1 contract (`mb-backend/v1`) over a Unix domain socket (or
  loopback HTTP with a bearer token for attached dev servers).
  A backend never needs to install or pin `metabrowser` or share its dependency lock.
- **Instant per-repo activation without restart:** Enabling or attaching a backend on a
  running `metab` server hot-mounts its manifests, static assets, data hooks, and log
  adapters and notifies open tabs over `/api/events` so the active file switches to the
  new UI immediately.
- **Complete isolation across repositories:** Enabling a backend for one repository
  affects only that repository’s server instance and never changes behavior, memory
  footprint, or stability in other open repositories.
- **Fault containment:** A slow, broken, crashing, or missing backend never blocks
  window startup, never stalls core routes, and degrades only its own routes and views
  via `plugin_error` envelopes and `/api/health` subsystem diagnostics.
- **Works for both library repos and downstream consumers:** Opening either a domain
  library repository or a downstream application repository that depends on that library
  in its `.venv` passively discovers the available backend without executing repository
  code, then launches it inside the repository’s own environment once the user approves.
- **Single-origin security and CLI parity preserved:** Proxying through `metab` keeps
  `connect-src 'self'`, `_HostValidationMiddleware`, macOS `WKWebView` single-origin
  bridges, `metab remote` single-tunnel SSH forwarding, and full `metab show`,
  `metab api`, and `metab doctor` CLI parity intact by construction.
- **Multi-backend federation:** One `metab` server can mount multiple backends at once
  (and one backend process can serve multiple plugins), allowing both manifest-level
  extension (new kinds, extra view tabs on existing kinds, wire-level tables and
  containers) and same-origin frontend data merging across backends.
- **Low-friction Python authoring:** Ship an optional, tiny helper package
  (`metabrowser-backend`) that eliminates boilerplate for Python plugin authors while
  remaining strictly optional to the protocol.

## Non-Goals

- **OS-level sandboxing of untrusted Python backends:** Experience from
  `plan-2026-11-12-plugin-sources.md` (archived in pull request #1458) showed that
  maintaining cross-platform kernel confinement (`sandbox-exec`, Landlock, seccomp
  allowlists, signed-app TCC attribution) adds severe complexity while in-page plugin
  JavaScript still shares the application origin’s authority.
  In this design, enabling a backend is an explicit, honest trust decision for a
  repository or local service the user trusts; process separation provides **dependency
  isolation, crash resilience, and clean lifecycle**, not untrusted-code sandboxing.
- **Confining in-page plugin JavaScript:** Trusted backend JS runs in the application
  page under `window.metabrowser` with error-boundary fault containment per view mount.
  An isolated `iframe sandbox` and `postMessage` view tier for untrusted third-party UIs
  is out of scope and can be layered independently later without changing
  `mb-backend/v1`.
- **Automatic execution of repository code:** Opening a folder never spawns a
  repository’s backend or runs its interpreter until the user explicitly enables it.
- **Automatic environment provisioning:** Metabrowser reports when a declared
  environment is missing rather than guessing `uv sync` or executing repository build
  commands.
- **Git-pin and untrusted-mirror backend execution in v1:** Backends activate only on
  trusted local folder roots (`--untrusted`, Git URL mirrors, and pinned revisions stay
  built-in only). A read-only host content callback for Git pins is deferred until a real
  backend needs it.
- **Replacing `[[external_tool]]` or `--plugins-dir`:** Pure JS-only plugins stay on
  `--plugins-dir`, and stateless CLI binaries (`fdu`, linters) stay on
  `[[external_tool]]` and `plugin_subprocess.py`. HTTP backends complete the third tier
  for stateful, library-heavy, or repo-scoped plugins.

## Background

### Motivating Use Cases

Three concrete consumer patterns drive this design:

1. **A domain library repository with rich visual views and log formats:** A Python
   workflow-engine library ships a plugin defining five domain file kinds (frontmatter
   Markdown specs, JSON resource reports, generated structure reports, and two JSONL
   execution-log formats), six server-side JSON `GET` hooks computing graph models,
   charts, and rollups using the library’s own Pydantic and SoftSchema models, two JSONL
   log adapters feeding Metabrowser’s built-in Log viewer and live tailing, and browser
   views reusing core `markdown` and `agents` providers via `mb.plugins.load(...)`.
   Today this plugin must install into Metabrowser’s Python environment and pin an exact
   `metabrowser` release, causing version skew and unresolvable dependency conflicts
   against the global `metab` CLI and macOS app.
2. **A downstream application repository depending on that library:** An application
   repository locks the workflow library in its own `.venv` alongside its own domain
   extensions (loaded dynamically by the library’s hooks) and potentially its own
   app-specific plugin views.
   When opened in the native macOS app, the user wants a one-click way to enable the
   repository’s plugin backends inside that repository’s `.venv` so domain files render
   immediately, without altering any other open window.
3. **Polyglot or externally managed local backends:** A developer iterating on a plugin
   with hot reload or a debugger, or a repository whose domain engine is written in
   Rust, Go, or Node, wants to attach a local HTTP server directly to a running
   Metabrowser window without packaging a Python wheel or importing any Metabrowser
   code.

### Why Previous Approaches Stalled

The prior `plan-2026-11-12-plugin-sources.md` plan (archived in pull request #1458) and
its [research brief](../../research/research-2026-11-12-plugin-sources.md) established
two facts that remain valid:

- Shared Python environments (`--with`, `site.addsitedir`, PEP 734 subinterpreters) fail
  on exact dependency pins and native extension modules such as `pydantic_core`.
- A repository’s plugin metadata can be discovered in tens of milliseconds by reading
  static files (`pyproject.toml`, `*.dist-info/entry_points.txt`) without starting a
  foreign interpreter, and clone trust must bind to a clone-owned token rather than
  reusable inodes or forgeable `.git` origin files.

What stalled that plan was coupling **process isolation** to **two heavy commitments**:
(1) injecting a host-owned `metabrowser_sdk` package (100+ Python symbols and
bidirectional stdio RPC callbacks) into foreign interpreters, and (2) building an
OS-level kernel confinement layer across macOS, Linux, and Windows even though browser
UI code remained in-origin.
Moving to an explicit-trust HTTP protocol removes both commitments while directly
reusing the HTTP contracts Metabrowser already exposes for data hooks, static assets,
navigation containers, and table sources
([arch-plugin-system.md](../../architecture/arch-plugin-system.md)).

## Design

### Approach

Separate **where plugin code runs** from **how the browser reaches it**:

```text
Browser / macOS WKWebView / metab CLI
        │  Single origin: http://127.0.0.1:<port>
        │  (CSP connect-src 'self', Host allowlist, metab remote SSH tunnel, CLI parity)
        ▼
Core `metab` server (one process per opened folder)
  ├── Static built-in plugins (always available, cannot be shadowed)
  ├── Live PluginRuntimeSnapshot overlay (atomic swap, SSE `plugins_changed`)
  │     ├── Passive discovery (.metabrowser/backends.toml and .venv entry_points.txt)
  │     ├── Per-clone trust registry (~/.local/state/metabrowser/backends.toml)
  │     └── Dynamic reverse proxy, circuit breaker, and /api/health subsystems
  └── Trusted Plugin Backends (separate processes, own runtime/env, language-agnostic)
        ├── Supervised local sidecar (Unix domain socket and stdin-EOF lifeline)
        └── Attached external or dev server (Unix socket or loopback HTTP with bearer token)
```

### The `mb-backend/v1` Wire Protocol

A backend is any HTTP/1.1 server speaking `mb-backend/v1` over either a **Unix domain
socket** (default for supervised local sidecars on macOS and Linux—eliminating port
collisions, macOS Local Network prompts, and stray browser-tab access) or **loopback
HTTP** (`127.0.0.1:<port>` with `Authorization: Bearer <token>` for attached dev
servers).

One backend process may expose **one or more plugins**, and one `metab` server may mount
**multiple backend processes** simultaneously.

#### Required Endpoints

| Method and Path | Purpose | Wire Contract |
| --- | --- | --- |
| `GET /_mb/health` | Liveness and protocol handshake | `200 OK` JSON: `{protocol: "mb-backend/v1", backend_id, status: "ok" \| "degraded", plugins: [...], detail?: string}` |
| `GET /_mb/manifest` | Plugin declarations and asset inventories | `200 OK` JSON: `{protocol: "mb-backend/v1", generation: "<digest>", plugins: [{name, manifest_toml, assets: [{path, sha256, bytes}]}]}` |
| `GET /_mb/static/<plugin>/<file>` | Browser JS, CSS, templates, and icons | Raw file bytes with `Content-Type` and optional `ETag`. Core proxies at `/plugin-static/<plugin>/<file>` under a generation stamp and enforces `X-Content-Type-Options: nosniff`. |
| `ANY /_mb/hook/<plugin>/<route>` | Domain data-hook routes declared in `[[data_hook]]` | Proxied by core at `/api/plugin/<plugin>/<route>` preserving query string, method, bounded request body, and streaming or conditional responses (`If-None-Match`, `ETag`, `Cache-Control`, `Accept-Encoding`). |

#### Optional Extension Endpoints (Federated Wire Surfaces)

| Method and Path | Purpose | Wire Contract |
| --- | --- | --- |
| `POST /_mb/log-adapter/<plugin>/<adapter>/parse` | JSONL log parsing for built-in Log view and live `/api/tail` and `/api/stream` | Request JSON: `{lines: [str, ...], flush: bool, session_id?: str}`. Response JSON: `{events: [LogEvent, ...]}` matching `metabrowser.logutil.parsing.LogEvent`. |
| `GET /_mb/container/<plugin>/<kind>/children` | Navigation container expansion | Matches existing container wire shape: `?path=<container>` → `{children: [{name, path, badge?, muted?}]}`. |
| `GET /_mb/table/<plugin>/<kind>/{tables,schema,rows,record,card}` | Built-in Table view over backend-owned tabular formats | Matches the exact wire envelopes already defined in `metabrowser.table_source` (`tables_wire`, `schema_wire`, `page_wire`, `record_wire`, `card_wire`, `error_wire`). |

#### Host-Injected Context Headers (Core to Backend)

On every proxied request, core injects:

- `X-Metabrowser-Protocol: mb-backend/v1`
- `X-Metabrowser-Root: <canonical served root path>`
- `X-Metabrowser-Subject: folder` (reserved for future source kinds)
- `X-Metabrowser-Deadline-Ms: <remaining budget in ms>`
- `X-Metabrowser-Request-Id: <correlation id for event log spans>`

#### Host-Enforced Proxy Policy (Backend to Browser)

Core owns the HTTP boundary (`plugin_loader/static_assets.py` and the new backend proxy)
and never forwards backend responses blindly:

- Always sets `X-Content-Type-Options: nosniff`.
- Strips hop-by-hop headers and refuses `Set-Cookie`, `Access-Control-*`, and `Location`
  redirects from backend hooks.
- Blocks backends from injecting core-owned `X-Metabrowser-*` response headers.
- Enforces measured per-request timeouts and response byte limits; timeouts, connection
  refusals, malformed responses, or 5xx replies map to core’s existing degraded
  `plugin_error` JSON envelope (`200 OK` with
  `{type: "plugin_error", plugin, route, error, detail, warning}` and
  `Cache-Control: no-store`, matching `plugin_loader/static_assets.py`) and record a
  structured span in `event_log`.
- Validates every manifest returned by `/_mb/manifest` through `PluginManifest` and the
  SDK version gate (`manifest.py`, pre-schema `0.MINOR[.PATCH]` check from `mb-jn5e`). A
  backend plugin that fails validation or collides with a built-in plugin name is
  refused with a clear diagnostic while valid sibling plugins and all built-ins keep
  running.

### Declarative Manifest Extensions

To support HTTP backends without executing backend code on the classification hot path:

1. **Manifest `[[data_hook]]` without Python `sidekick`:** For a remote backend
   manifest, `[[data_hook]]` requires `route` and `methods` while `sidekick` is omitted
   (core dispatches to `/_mb/hook/<plugin>/<route>`). Existing in-process entry-point
   manifests keep requiring `sidekick`.

2. **Declarative `[[log_adapter]]` head predicates:** A backend plugin that serves
   custom `.jsonl` formats declares bounded, host-evaluated head predicates in its
   manifest:

   ```toml
   [[log_adapter]]
   name = "batch_run"
   match_any = [
     { field = "event", equals = "batch_start" },
   ]

   [[log_adapter]]
   name = "process"
   match_any = [
     { field = "event", in = ["process_start", "step_start", "item_start"], has_any_key = ["process", "step_id"] },
     { field = "event", prefix = "item_" },
   ]
   ```

   Core evaluates these bounded predicates over the existing
   `_JSONL_ADAPTER_SNIFF_LINES` prefix in `server.py` without waking any backend for
   unrelated `.jsonl` files.
   Only files that match a backend-owned adapter call
   `POST /_mb/log-adapter/<plugin>/<adapter>/parse` during `/api/file` and live
   `/api/tail` and `/api/stream` tailing.

3. **Wire-backed `[[table_source]]`:** A backend manifest may declare `[[table_source]]`
   with `kind` and `wire = true` (omitting `adapter = "mod:fn"`), routing
   `/api/plugin/table/*` for that kind through `/_mb/table/<plugin>/<kind>/*`.

### Live Hot-Enable and Hot-Disable (`PluginRuntimeSnapshot`)

Today `server.py` builds `_LOADED_PLUGINS`, `_PLUGIN_KIND_RULES`,
`_PLUGIN_VIEWS_BY_KIND`, `_PLUGIN_CLASSIFY`, and mounted Starlette routes once at module
import time. Enabling a backend inside a running Metabrowser window requires making the
overlay dynamic without adding lock contention to hot request paths:

1. **Immutable runtime snapshot:** Extract plugin runtime state in `server.py` into a
   frozen `PluginRuntimeSnapshot` dataclass (`builtins` base and active `backends`
   overlay) stored on `app.state.plugin_runtime`:
   - `plugins` (ordered list: built-ins, entry points, `--plugins-dir`, active backends)
   - `text_classifier`, `binary_classifier`, `magic_rules`, `folder_markers`
   - `views_by_kind`, `folder_offers`, `directory_offers`, `file_offers`
   - `asset_config_payload` (exact JSON shape consumed by
     `MetabrowserPluginHost.configureAssets`)
   - `backend_routes` (lookup map `(plugin_name, route) -> BackendClient`)
   - `remote_log_adapters` (declarative detectors and `BackendClient` parser binding)
   - `generation` (monotonic integer incremented on every overlay change)
2. **Fixed Starlette catch-all dispatchers:** Mount two stable routes once at startup
   for backend-owned static files and hooks (falling back from static built-in routes or
   resolving through `app.state.plugin_runtime`), avoiding mutating Starlette’s router
   table at runtime.
3. **Atomic swap and live browser update:**
   - Enabling, disabling, restarting, or tripping the circuit breaker on a backend
     builds a new `PluginRuntimeSnapshot`, swaps `app.state.plugin_runtime` atomically,
     clears `_JSONL_ADAPTER_CACHE`, updates `tree.set_folder_markers`, and broadcasts a
     `plugins_changed` SSE event on `/api/events` carrying
     `{generation, changed_backends}`.
   - Add `GET /api/plugins/assets` returning the current `asset_config_payload`.
   - In `static/plugin-sdk.js`, make `MetabrowserPluginHost.configureAssets(config)`
     re-entrant on hot updates: register newly added plugin descriptors, detach removed
     plugins’ view registrations and stale stylesheet tags cleanly, and keep already
     loaded built-in plugins untouched.
   - In `static/app.js`, handling `plugins_changed` fetches `/api/plugins/assets`, calls
     `configureAssets`, clears `fileCache` and `fileETags`, marks retained preview
     surfaces dirty in `surface-store.js`, updates folder markers in the tree, and
     re-renders the currently open file or folder if its kind or view list changed—so an
     open domain document transitions immediately to its custom UI.
4. **Frontend view fault containment:** Wrap plugin `render()` and `dispose()` calls in
   `view-composition.js` so an exception from a backend plugin’s JS stays scoped to that
   view tab with a clean fallback notice and never breaks navigation or other tabs.

### Multi-Backend Frontend and API Federation

Because core `/api/*` and every enabled backend’s `/api/plugin/<name>/*` share the same
origin:

- **Cross-backend view composition:** A plugin view can fetch from core routes (for
  example, `/api/plugin/agents/charts` or `/api/file`) and from multiple mounted
  backends in parallel without CORS or multi-origin CSP changes.
- **Extra view tabs on existing kinds:** Because `PluginRuntimeSnapshot` runs
  `merge_views` across built-ins and active backends, a backend can register additional
  view tabs on built-in kinds (`markdown`, `json`, `folder`) or on another backend’s
  kinds.
- **Shared SDK federation helper (`mb.federate`):** Add a small browser SDK helper built
  on `request-error.js` and `navigation.js` claims that fans out requests across named
  plugin hook routes, aborts on navigation, and returns `{results, degraded}` so
  multi-backend views degrade partially when one backend is unavailable.
- **Folder Overview and contribution slots:** Expose safe registration over
  `static/contribution-registry.js` and `mb.objects` so enabled backends can contribute
  Folder Overview cards or status badges alongside core inventory metadata, cleanly
  disposed if the backend is disabled.

### Discovery, Trust, and Lifecycle

#### 1. Passive Discovery (Zero Code Executed)

When `metab` serves a trusted local folder (and whenever the user refreshes backend
discovery), `BackendDiscovery` scans two passive sources under strict byte and file
bounds without spawning any repository interpreter:

1. **Explicit repository manifest (`.metabrowser/backends.toml`):** Declares one or more
   backends checked into the repository:

   ```toml
   [[backend]]
   id = "domain-service"
   display_name = "Domain Service"
   description = "Visualizations and analysis for this repository's artifacts"
   command = ["uv", "run", "--no-sync", "domain-metab-backend", "--root", "{root}", "--socket", "{socket}"]
   env_passthrough = ["DOMAIN_HOME"]
   ```

2. **Environment entry-point metadata (`metabrowser.backends`):** Scans
   `<primary_checkout>/.venv/lib/python*/site-packages/*.dist-info/entry_points.txt`
   (and workspace `pyproject.toml` files when `.venv` is absent) as plain text for the
   `[project.entry-points."metabrowser.backends"]` group (for example,
   `workflow = "workflow.metabrowser_backend:main"`).
   - If the entry point is present in `.venv`, `metab` proposes launching it with
     `<venv>/bin/python -m <module> --root {root} --socket {socket}` (or invoking its
     callable entrypoint wrapper).
   - If declared in `pyproject.toml` without a built `.venv`, `metab` shows the backend
     as `environment_missing` with an informational note instead of running setup code.
   - **Why this solves the downstream-repo case:** Any repository whose `.venv` depends
     on a library shipping a `metabrowser.backends` entry point discovers that backend
     automatically, and running it via the repository’s own `.venv/bin/python` ensures
     all of the repository’s own library extensions and dependencies are loaded.

#### 2. Trust Registry in the State Home

All trust decisions and global or scoped registrations live in one private, fail-closed
file under Metabrowser’s state home (`~/.local/state/metabrowser/backends.toml`), read
and atomically written through `src/metabrowser/home.py` (`state_directory`,
`PrivateDirectory`, and its lock).
Extending `cli/doctor.py` to check `METABROWSER_STATE_DIR` and `XDG_STATE_HOME`
divergence between Terminal and app-launched servers (`mb-eazg`) ensures CLI and macOS
app always see the same registry.

Three registration kinds share one schema:

- **Per-clone repository approval (`kind = "repository"`):** Binds to a clone-owned
  random token stored under `.git/metabrowser-clone-id`, the canonical clone path, the
  backend `id`, and a SHA-256 digest of the approved launch command and executable path.
  - Linked Git worktrees listed in the clone’s `worktrees/*/gitdir` inherit the primary
    clone’s approved backend using the primary checkout’s environment and declaration
    (preventing an unreviewed branch in a linked worktree from silently changing the
    executed command).
  - If `.metabrowser/backends.toml` changes its command or executable, the digest
    mismatch suspends auto-start and asks for approval again.
  - Approval copy is explicit and honest: *“Trusted backend: runs as your user account
    and loads JavaScript into this repository’s Metabrowser window.
    Other repositories are unaffected.”*
- **Global or folder-scoped operator backend (`kind = "registered"`):** Explicitly added
  by the user via `metab backends add` or Settings (`scope = "everywhere"` or
  `folders = [...]`), either as a supervised command or an attached endpoint.
- **Ephemeral attached dev backend (`--backend` or live attach):**
  `metab serve . --backend workflow=http://127.0.0.1:8123` (or
  `--backend workflow=unix:///tmp/workflow.sock`) connects to an already-running local
  server with optional `--backend-token` or `METABROWSER_BACKEND_TOKEN_<ID>` for rapid
  iteration with hot reload or a debugger.

#### 3. Process Supervision, Lifeline, and Health

Supervised sidecars reuse Metabrowser’s process-group lifecycle conventions
(`plugin_subprocess.py` and `git/process.py` patterns):

- **Startup:** Spawned in a new session and process group (`start_new_session=True`,
  `close_fds=True`, `cwd=<served_root>`, explicit environment allowlist and declared
  `env_passthrough`) with a private Unix socket created under a `0700` per-server
  runtime directory (`home.py`), and `stdin=PIPE` held open by `metab`.
- **Parent-exit lifeline:** `metab` passes `--exit-on-eof` (matching its own macOS app
  contract); closing stdin when `metab` exits—or even dies via `SIGKILL`—causes the
  sidecar to exit promptly.
  On graceful disable or shutdown, `metab` closes stdin, sends `SIGTERM` to the
  backend’s process group, waits a measured grace period, then sends `SIGKILL` and reaps
  the leader before retiring the socket path.
- **Non-blocking readiness and circuit breaker:** Core starts serving the folder
  immediately while enabled backends start in background tasks and poll
  `GET /_mb/health` up to a measured startup deadline.
  Repeated crashes trip a per-backend cooldown and circuit breaker so a broken backend
  cannot spin CPU or spam restarts; the user can click **Restart** or inspect its
  capped, secret-redacted stderr tail.
- **Observability:** Each discovered, enabled, or degraded backend exposes an in-memory
  subsystem row in `GET /api/health` (`health_routes.py`, zero subprocesses or disk I/O
  on poll) and surfaces in the status popover and a dedicated Backends popover with
  Enable, Disable, Restart, and View Log actions.

### Optional Mini Python Helper (`metabrowser-backend`)

To reduce boilerplate for Python plugin authors without creating a dependency on
`metabrowser`:

- A tiny, standalone, standard-library-first package (`packages/metabrowser-backend/` in
  this repository, published independently as `metabrowser-backend`, ~200 LOC, zero
  dependency on `metabrowser`, `softschema`, `pydantic`, or `kpress`).
- Provides:
  1. `BackendApp` (minimal ASGI app—runs directly on `uvicorn` if the plugin already has
     Starlette or Uvicorn, or via a built-in stdlib `http.server` Unix-socket server for
     zero-dependency backends).
  2. Automatic `GET /_mb/health`, `GET /_mb/manifest` (reading `manifest.toml` and
     computing asset SHA-256 digests), and traversal-guarded `GET /_mb/static/*`.
  3. Registration helpers: `@app.hook("viz-model")`,
     `@app.log_adapter("batch_run", parser_factory=...)`, `@app.table_source(...)`, and
     `@app.container(...)`.
  4. Safe root-contained helpers bound to the backend’s active `--root` or
     `X-Metabrowser-Root`: `resolve_path`, `resolve_directory`, `relativize_path`, and a
     gzip-transparent `ArtifactPath` reader.
  5. Built-in CLI runner (`run_backend_cli(app)`) handling `--root`, `--socket`,
     `--host`, `--port`, `--token-env`, and `--exit-on-eof` (stdin lifeline thread).
- Non-Python authors ignore this package completely and implement the 4 required HTTP
  endpoints directly against a checked-in conformance test suite
  (`metab backends check`).

### Components

| Component | Path (New or Modified) | Responsibility |
| --- | --- | --- |
| Protocol and client | `src/metabrowser/backends/protocol.py`, `src/metabrowser/backends/client.py` | `mb-backend/v1` types, async Unix-socket and loopback HTTP/1.1 proxy client (stdlib `asyncio` or an audited dependency under `SUPPLY-CHAIN-SECURITY.md`), bounds, header policy, and circuit breaker |
| Discovery and trust | `src/metabrowser/backends/discovery.py`, `src/metabrowser/backends/registry.py` | Passive `.metabrowser/backends.toml` and `.venv` `entry_points.txt` scanner; state-home `backends.toml` fail-closed persistence and clone-token binding |
| Supervision | `src/metabrowser/backends/supervisor.py` | Process-group spawn, private Unix-socket directory, stdin-EOF lifeline, stderr ring buffer, readiness probe, and graceful or forced teardown |
| Live overlay | `src/metabrowser/plugin_loader/runtime.py`, `src/metabrowser/server.py` | Immutable `PluginRuntimeSnapshot`, catch-all dynamic static and hook dispatchers, `/api/plugins/assets`, `/api/backends*` routes, and `plugins_changed` SSE |
| Manifest and JSONL | `src/metabrowser/plugin_loader/manifest.py`, `src/metabrowser/plugin_loader/classify.py`, `src/metabrowser/jsonl_view.py` | Remote `[[data_hook]]`, declarative `[[log_adapter]]` head predicates, wire-backed `[[table_source]]`, and batched HTTP log parsing |
| Health and CLI | `src/metabrowser/health_routes.py`, `src/metabrowser/cli/commands/backends_cmd.py`, `src/metabrowser/cli/backends_cli.py`, `src/metabrowser/cli/doctor.py` | In-memory backend health rows, `metab backends` subcommands, `--backend` serve flag, and `mb-eazg` state-home divergence check |
| Browser shell | `src/metabrowser/static/plugin-sdk.js`, `src/metabrowser/static/app.js`, `src/metabrowser/static/view-composition.js` | Re-entrant `configureAssets`, `plugins_changed` live refresh, view mount error boundaries, `mb.federate`, and repo backend enable banner |
| Native macOS app | `apps/macos/metab-contract.toml`, `apps/macos/Sources/ShellCore/Setup/`, `apps/macos/Sources/Metabrowser/` | Thin Settings > Plugins and Backends panel reading `metab backends list --json`, native confirmation for repo-proposed backend enablement, and contract goldens |
| Optional Python helper | `packages/metabrowser-backend/` | Zero-Metabrowser-dependency mini library and CLI runner for Python backends |

### API Changes

#### Server HTTP Routes (All Reachable via `metab api` and Covered in Parity Registry)

- `GET /api/backends` — lists passively discovered, registered, attached, and running
  backends for the active root with state (`available`, `starting`, `running`,
  `degraded`, `stopped`, `environment_missing`, `approval_changed`), declared plugins,
  and effective source.
- `POST /api/backends/{id}/enable` — activates an approved or explicitly confirmed
  backend on this running server (requires same-origin proof, `application/json`, and
  expected command digest; returns updated status).
- `POST /api/backends/{id}/disable` — stops the backend on this server, removes its live
  overlay, and broadcasts `plugins_changed`.
- `POST /api/backends/{id}/restart` — recycles a degraded or updated supervised backend
  and reloads its manifest.
- `GET /api/backends/{id}/log` — returns the bounded, redacted recent stderr lines for
  diagnostics.
- `GET /api/plugins/assets` — returns the live `configureAssets` descriptor payload for
  hot-reloading browser plugin state.
- SSE `/api/events`: new `plugins_changed` event `{generation, backends}`.

#### CLI Commands

- `metab serve <root> --backend <id>=<url_or_unix_socket>` — attach one or more external
  backends for this session.
  (Explicitly refused by `metab open`, pinned by test, preserving the agent sandbox
  command prefix.)
- `metab backends list [--root PATH] [--json]` — inspect discovered, registered, and
  active backends.
- `metab backends enable <id> [--root PATH] [--expect SHA256]`, `disable <id>`, `add`,
  and `remove` — manage per-clone approvals and operator registrations from the
  terminal.
- `metab backends check <url_or_socket>` — protocol conformance checker for any Python
  or non-Python backend implementation.
- `metab doctor` — validates state-home readability, flags Terminal-versus-app
  `XDG_STATE_HOME` and `METABROWSER_STATE_DIR` divergence (`mb-eazg`), and reports
  backend manifest or SDK problems.

#### Security Boundary Check

Per [arch-threat-model.md](../../architecture/arch-threat-model.md):

- Persistent trust writes (`POST /api/backends/{id}/enable` for an undecided repo
  backend) are gated behind an explicit confirmation token or `--expect <digest>` and
  cannot be triggered by a cross-site page (`_HostValidationMiddleware` same-origin
  proof and `application/json`), an untrusted folder (`--untrusted`), a Git mirror or
  pin, or `metab open`.
- Proxy response headers enforce `nosniff`, refuse cookies, CORS headers, and redirects,
  and keep active HTML and SVG responses sandboxed unless explicitly permitted.
- Update `arch-threat-model.md`, `arch-views-models-routes.md`,
  `arch-parity-registry.md`, and `arch-plugin-system.md` in the same PRs that introduce
  each route and boundary.

## Implementation Plan

Keep delivery to **three cohesive, independently verifiable phases**, each producing
immediate end-to-end value:

### Phase 1: `mb-backend/v1` Protocol, Live Overlay Proxy, Attached Mode, and Mini Python Helper

Deliver a working end-to-end multi-backend slice without supervision or app UI churn:

- [ ] Refactor `server.py` plugin state into immutable `PluginRuntimeSnapshot` with
  fixed dynamic `/plugin-static/` and `/api/plugin/` proxy dispatchers and
  `GET /api/plugins/assets`.
- [ ] Implement `backends/protocol.py` and `backends/client.py` (Unix-socket and
  loopback HTTP proxy, header policy, measured timeouts and response caps,
  `plugin_error` degradation, circuit breaker, and `GET /api/health` subsystem rows).
- [ ] Extend `manifest.py` to admit remote `[[data_hook]]` declarations without local
  `sidekick` specs and keep built-in plugin names non-shadowable.
- [ ] Add `metab serve --backend <id>=<target>` (with refusal test on `metab open`),
  `metab backends check`, and live `/api/backends` inspection and hot attach or detach
  broadcasting `plugins_changed` over `/api/events`.
- [ ] Update `static/plugin-sdk.js`, `static/app.js`, and `static/view-composition.js`
  for re-entrant `configureAssets`, live view re-classification on `plugins_changed`,
  and view-mount error boundaries.
- [ ] Create the optional mini Python helper package (`packages/metabrowser-backend/`)
  with a minimal runnable example and verify a non-Python (Node or shell) mock server
  passes `metab backends check`.
- [ ] Update Parity Registry, Route Map, Threat Model, and CLI and DOM goldens.

### Phase 2: Passive Discovery, Supervised Sidecars, Per-Clone Trust Registry, and macOS App Integration

Deliver one-click per-repo enablement inside the native macOS app and CLI:

- [ ] Implement `backends/discovery.py` (bounded, import-free scanner for
  `.metabrowser/backends.toml` and `.venv/**/dist-info/entry_points.txt` or
  `pyproject.toml` `metabrowser.backends`).
- [ ] Implement `backends/registry.py` in the private state home (`home.py` lock and
  atomic write, clone token under `.git/`, verified worktree back-pointer inheritance,
  command-digest invalidation) and close `mb-eazg` in `cli/doctor.py`.
- [ ] Implement `backends/supervisor.py` (process-group launch, private `0700` Unix
  socket dir, stdin-EOF lifeline, stderr ring buffer, non-blocking startup, clean
  teardown on disable, exit, or `SIGKILL`).
- [ ] Add `metab backends list`, `enable`, `disable`, `add`, and `remove`, plus
  `POST /api/backends/{id}/{enable,disable,restart}` and `GET /api/backends/{id}/log`.
- [ ] Add non-blocking in-page backend notification and enable controls (for CLI browser
  users) and thin macOS app integration (`apps/macos/metab-contract.toml`, Settings >
  Plugins and Backends panel, native approval sheet, `AppContractTests`, and raising the
  CLI version floor in the accompanying minor release).

### Phase 3: Wire-Level Federated Extension Surfaces (JSONL Log Adapters, Tables, Containers, and Frontend Composition)

Complete full feature parity for rich domain library plugins and multi-backend merging:

- [ ] Add declarative `[[log_adapter]]` head-predicate schema to `manifest.py` and
  `classify.py`, and wire batched `POST /_mb/log-adapter/<plugin>/<adapter>/parse` into
  `jsonl_view.py` and live `/api/tail` and `/api/stream` tailing.
- [ ] Wire remote `[[container]]` children and wire-backed `[[table_source]]`
  (`/_mb/table/<plugin>/<kind>/{tables,schema,rows,record,card}`) into core’s container
  resolver and `table` plugin routes.
- [ ] Add `mb.federate` multi-backend fetch helper (abort-on-navigation and partial
  degradation) and backend-safe registration for Folder Overview and contribution slots
  on `contribution-registry.js` and `mb.objects`.
- [ ] Validate end to end against a real multi-kind workflow-engine backend (both its
  own checkout and a downstream repository depending on it in `.venv`), measuring
  startup latency, proxy overhead, JSONL batched-parse throughput, and memory footprint,
  and record measured bounds beside every constant.

## Testing Strategy

- **Protocol conformance and polyglot proof:** Run `metab backends check` in unit tests
  against both a Python backend built on `metabrowser-backend` and a tiny Node HTTP
  backend (proving zero Python or Metabrowser dependency in the wire protocol).
- **Fault-injection and stability tests:** Verify core browsing stays green and
  responsive while a backend (a) fails to start, (b) hangs past its request deadline,
  (c) returns oversized bodies or forbidden headers (`Set-Cookie`, `Location`,
  `X-Metabrowser-*`), (d) crashes mid-request (`SIGKILL`), and (e) throws inside its
  browser `render()` function.
  Verify per-backend circuit breaker and clean recovery on Restart.
- **Process-tree cleanup tests:** Spawn a supervised sidecar, then test normal disable,
  normal server shutdown, and abrupt `SIGKILL` of the parent `metab` process—asserting
  the sidecar exits via its stdin-EOF lifeline and no orphan process or stale socket
  file remains.
- **Hot-enable and hot-disable browserless and Chrome tests:** Drive `tests/dom/`
  session goldens and a real Chrome test where an open Markdown or JSONL file initially
  renders as generic `markdown` or `unknown-jsonl`, a backend is enabled live,
  `plugins_changed` fires, and the open pane switches in place to the custom view;
  disabling reverts it cleanly.
- **Per-repo isolation and trust-boundary tests:** Run two concurrent `metab` servers on
  separate folders, enable a backend on folder A, and verify folder B sees zero routes,
  assets, or kinds from it.
  Test forged `.git` worktree links, modified `.metabrowser/backends.toml` command
  digests (forcing re-approval), `--untrusted` and Git-pin refusal, and `metab open`
  flag refusal.
- **CLI and macOS app contract parity:** Add tryscript goldens for `metab backends`,
  `metab api /api/backends`, and `metab doctor` state-home divergence (`mb-eazg`), plus
  `apps/macos/metab-contract.toml` and `AppContractTests` coverage in Phase 2.
- **Paired performance measurements:** Measure cold backend launch, Unix-socket hook
  round-trip overhead, and batched JSONL log-adapter throughput before setting default
  timeouts, batch sizes, and buffer caps in code.

## Rollout Plan

- **Phase 1** is strictly additive: existing built-in plugins, entry-point plugins, and
  `--plugins-dir` plugins keep working unchanged.
  Ship behind explicit `--backend` invocation first so real downstream plugins can
  migrate and exercise `mb-backend/v1`.
- **Phase 2** ships discovery, supervised sidecars, and the macOS Settings and contract
  additions in a `metab` minor release and raises the macOS app’s minimum CLI version
  floor (`docs/dev-publishing.md`).
- **Phase 3** unlocks full migration for JSONL log-adapter and table or container domain
  plugins, allowing downstream libraries to drop their `metabrowser` package dependency
  completely.
- Keep existing in-process `metabrowser.plugins` entry points supported until downstream
  consumers have run cleanly on `mb-backend/v1` for at least one release cycle.

## Open Questions

1. **Helper package location and distribution:** Should `metabrowser-backend` live in a
   workspace directory (`packages/metabrowser-backend/`) published to PyPI alongside
   Metabrowser, or start as a tiny standalone repository or copyable single-file module
   until `mb-backend/v1` settles?
2. **Backend-to-core callback for shared built-in hooks:** In the motivating workflow
   plugin, one chart hook falls back to core’s agent-log chart extractor.
   Is having the frontend call `/api/plugin/agents/charts` directly (same origin, zero
   server-to-server callback) sufficient, or do we also want an optional
   reverse-callback token so a backend can query core’s read-only `/api/raw` or
   `/api/plugin/*` endpoints?
3. **In-page approval versus native or CLI-only approval:** For a CLI `metab serve .`
   session in a regular browser (without the macOS app), should clicking **Enable** in
   the web UI approve a repo-proposed backend (protected by same-origin proof, command
   digest, and an explicit confirmation modal), or should first-time trust writes
   require a terminal confirmation or macOS native sheet while the web UI only toggles
   already trusted backends?
4. **Windows transport:** Unix domain sockets work cleanly on macOS and Linux (and
   modern Windows 10 and 11 support AF_UNIX in Python 3.12+, though client transport
   behavior on Windows needs verification).
   Should Windows supervised sidecars default to loopback HTTP with a random per-launch
   bearer token?
5. **Multi-window memory sharing (future):** Per-folder sidecars give strict isolation
   and clean lifecycle.
   If opening many worktrees of the same repository later shows meaningful memory
   pressure, we can measure and evaluate an opt-in shared-daemon mode behind the same
   `mb-backend/v1` protocol without changing any backend implementation.

## References

- [Plugin System Architecture](../../architecture/arch-plugin-system.md)
- [Browser Shell Architecture](../../architecture/arch-browser-shell.md)
- [Native macOS App Architecture](../../architecture/arch-macos-app.md)
- [The macOS App’s Contract with metab](../../architecture/arch-app-contract.md)
- [Threat Model](../../architecture/arch-threat-model.md)
- [Plugin SDK Reference](../../../plugin-sdk-reference.md)
- [Research: Loading Plugins from Any Source](../../research/research-2026-11-12-plugin-sources.md)
- Prior superseded plan: `plan-2026-11-12-plugin-sources.md` (archived in pull request
  #1458)
- Related open beads: `mb-jn5e` (SDK version gate, pull request #1459), `mb-eazg`
  (Doctor state-home mismatch), `mb-x1j5` (hook response header inventory)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
