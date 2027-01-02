# Feature: Protocol-First Trusted Plugin Backends and Live Per-Repo Activation

**Date:** 2027-01-01 (last updated 2027-01-01)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft (revised after Review A). Replaces the stdio-worker and OS-confinement
design in `plan-2026-11-12-plugin-sources.md` (archived in pull request #1458).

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
atomic plugin overlay scoped exclusively to trusted worktree reads.
Enabling a backend switches open worktree files immediately to the domain’s views;
disabling or crashing a backend reverts cleanly to built-in fallbacks without
destabilizing core browsing, pinned Git revision tabs, or any other window.

## Goals

- **Protocol boundary, not a software dependency:** Plugin backends speak a small,
  language-agnostic HTTP/1.1 contract (`mb-backend/v1`) over authenticated loopback HTTP
  (`127.0.0.1:0` with mandatory 256-bit `Authorization: Bearer <token>` on every
  endpoint). A backend never needs to install or pin `metabrowser` or share its
  dependency lock.
- **Instant per-repo activation without restart:** Enabling or attaching a backend on a
  running `metab` server hot-mounts its manifests, static assets, data hooks, and log
  adapters and reconciles open tabs over `/api/events` so the active worktree file
  switches to the new UI immediately and recovers cleanly across disconnects.
- **Scoped routing and lifecycle isolation across repositories and sources:** Enabling a
  backend for one repository affects only trusted worktree reads on that server instance
  and never alters pinned Git revisions, untrusted mirrors, or other open repositories.
- **Fault containment:** A slow, broken, crashing, or missing backend never blocks
  window startup, never stalls core routes, and degrades only its own routes and views
  via `plugin_error` envelopes, per-backend concurrency bounds, and `/api/health`
  subsystem diagnostics.
- **Works for both library repos and downstream consumers:** Opening either a domain
  library repository or a downstream application repository that depends on that library
  in its `.venv` passively discovers the available backend without executing repository
  code, then launches it inside the approved checkout’s own environment once the user
  approves out-of-DOM.
- **Single-origin security and CLI parity preserved:** Proxying through `metab` keeps
  `connect-src 'self'`, `_HostValidationMiddleware`, macOS `WKWebView` single-origin
  bridges, `metab remote` single-tunnel SSH forwarding, and full `metab show`,
  `metab api`, and `metab doctor` CLI parity intact by construction.
- **Multi-backend federation:** One `metab` server can mount multiple backends at once
  (and one backend process can serve multiple plugins), allowing both manifest-level
  extension (new kinds, extra view tabs on existing kinds, wire-level tables, and
  hook-backed containers) and same-origin frontend data merging across backends.
- **Low-friction Python authoring:** Ship an optional, tiny helper package
  (`metabrowser-backend`) that eliminates boilerplate for Python plugin authors while
  remaining strictly optional to the language-neutral protocol and conformance fixtures.

## Non-Goals

- **OS-level sandboxing of untrusted Python backends:** Experience from
  `plan-2026-11-12-plugin-sources.md` (archived in pull request #1458) showed that
  maintaining cross-platform kernel confinement (`sandbox-exec`, Landlock, seccomp
  allowlists, signed-app TCC attribution) adds severe complexity while in-page plugin
  JavaScript still shares the application origin’s authority.
  In this design, enabling a backend is an explicit, honest trust decision: trusted
  backend code runs with the user’s OS filesystem privileges and trusted JS shares the
  page’s JavaScript thread.
  Process separation provides **dependency isolation, deterministic routing isolation,
  crash recovery, and clean lifecycle**, not untrusted-code sandboxing.
- **Confining in-page plugin JavaScript:** Trusted backend JS runs in the application
  page under `window.metabrowser` with error-boundary fault containment per view mount
  and reversible UI registration.
  An isolated `iframe sandbox` and `postMessage` view tier for untrusted third-party UIs
  is out of scope and can be layered independently later without changing
  `mb-backend/v1`.
- **Automatic execution of repository code:** Opening a folder never spawns a
  repository’s backend or runs its interpreter until the user explicitly approves it
  through an out-of-DOM surface (CLI or macOS native sheet).
- **Automatic environment provisioning:** Metabrowser reports when a declared
  environment is missing rather than guessing `uv sync` or executing repository build
  commands.
- **Git-pin and untrusted-mirror backend execution in v1:** Backends activate only on
  trusted local worktree reads (`--untrusted`, Git URL mirrors, and pinned Git
  revisions—even inside a server whose primary root is a trusted local checkout—stay
  built-in only and cause zero backend calls).
  A read-only host content callback for Git pins is deferred until a real backend needs
  it.
- **Windows supervised sidecars in v1:** Although loopback HTTP works uniformly on
  Windows, `src/metabrowser/home.py` currently fails closed on Windows for private
  storage. Windows v1 supports explicit, bearer-authenticated loopback attachment
  (`metab serve --backend`); supervised Windows sidecars are gated on verified Windows
  private storage and process-tree cleanup.
- **Unix domain socket (`AF_UNIX`) transport in v1:** v1 standardizes on one universal
  authenticated loopback HTTP transport to avoid maintaining two transports, stale
  socket files after `SIGKILL`, and macOS’s 104-byte `sun_path` limit.
  `AF_UNIX` remains a clean future enhancement for multi-user shared Linux hosts or
  endpoint firewalls without changing any HTTP endpoint or payload.
- **Replacing `[[external_tool]]`, installed entry points, or `--plugins-dir`:** Pure
  JS-only plugins stay on `--plugins-dir`, installed plugins keep working, and stateless
  CLI binaries (`fdu`, linters) stay on `[[external_tool]]` and `plugin_subprocess.py`.
  HTTP backends complete the tier for stateful, library-heavy, or repo-scoped plugins.

## Background

### Motivating Use Cases

Three concrete consumer patterns drive this design:

1. **A domain library repository with rich visual views and log formats:** A Python
   workflow-engine library ships a plugin defining five domain file kinds (frontmatter
   Markdown specs, JSON resource reports, generated structure reports, and two JSONL
   execution-log formats), six server-side JSON `GET` hooks computing graph models,
   charts, and rollups using the library’s own Pydantic and SoftSchema models, two JSONL
   log adapters feeding Metabrowser’s built-in Log viewer and live `/api/stream`
   tailing, and browser views reusing core `markdown` and `agents` providers via
   `mb.plugins.load(...)`. Today this plugin must install into Metabrowser’s Python
   environment and pin an exact `metabrowser` release, causing version skew and
   unresolvable dependency conflicts against the global `metab` CLI and macOS app.
2. **A downstream application repository depending on that library:** An application
   repository locks the workflow library in its own `.venv` alongside its own domain
   extensions (loaded dynamically by the library’s hooks) and potentially its own
   app-specific plugin views.
   When opened in the native macOS app, the user wants a one-click way (through a native
   approval sheet) to enable the repository’s plugin backends inside that repository’s
   `.venv` so domain files render immediately, without altering any other open window.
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
hook-backed containers, and table sources
([arch-plugin-system.md](../../architecture/arch-plugin-system.md)).

## Design

### Approach

Separate **where plugin code runs**, **who authorizes execution**, and **how the browser
reaches it**:

```text
Browser / macOS WKWebView                     Operator CLI / macOS Native Sheet
  │ Single origin: http://127.0.0.1:<port>      │ Out-of-DOM authority:
  │ (read, toggle already-approved only)        │ - State-home DirLock backends.toml
  ▼                                             │ - Separate loopback control listener (0600 token)
Core `metab` server (one process per opened folder)
  ├── base_snapshot (built-ins, installed entry points, --plugins-dir; immutable)
  │     └── ALWAYS used for pinned Git revisions, --untrusted roots, and Git mirrors
  ├── worktree_snapshot (base_snapshot and active backends; single-owner atomic swap)
  │     ├── Scoped strictly to trusted local worktree reads (per-request bound source)
  │     ├── Overlay fingerprint in /api/file ETags and projection/sniff caches
  │     └── Dynamic reverse proxy (buffered hooks, verified static assets, concurrency cap)
  └── Trusted Plugin Backends (separate processes, own runtime/env, language-agnostic)
        ├── Supervised local sidecar (127.0.0.1:0, --ready-file, mandatory bearer, Darwin guardian / Linux PDEATHSIG)
        └── Attached external or dev server (127.0.0.1:<port> with mandatory bearer)
```

### The `mb-backend/v1` Wire Protocol

A backend is any HTTP/1.1 server speaking `mb-backend/v1` over **loopback HTTP
(`127.0.0.1:<port>`) with mandatory `Authorization: Bearer <token>`** on **every
endpoint** (`/_mb/health`, `/_mb/manifest`, `/_mb/static/*`, `/_mb/hook/*`, and all
optional extension endpoints).
Unauthenticated backends are refused: before mounting any supervised or attached
backend, core probes `GET /_mb/health` without credentials and refuses to mount any
listener that does not answer `401 Unauthorized`.

Supervised sidecars bind `127.0.0.1:0` (ephemeral OS-assigned port, freed immediately by
the kernel on process exit) with a random 256-bit bearer token passed strictly via
environment variable and atomically write `{"port": <int>, "instance_id": "<str>"}` to a
private `0600` `--ready-file <path>` (keeping stdout free for library output).
Optional Unix domain socket transport (`AF_UNIX`) may be added later without changing
the HTTP contract.

One backend process may expose **one or more plugins**, and one `metab` server may mount
**multiple backend processes** simultaneously.

#### Credential Handling and Peer Identity

- **No secrets in URLs, argv, logs, or browser payloads:** Bearer tokens are read only
  from an environment variable (`--token-env VAR` or `METABROWSER_BACKEND_TOKEN_<ID>`),
  a `0600` token file (`--token-file PATH`), or stdin during `metab backends attach`.
  Tokens are never accepted on CLI flags or inside target URLs and are redacted from
  stderr logs, event logs, and diagnostics.
- **Peer identity on handshake and reconnect:** `GET /_mb/health` returns `backend_id`
  and a random per-process `instance_id` minted when the backend starts.
  Attached TCP sessions bind to `(backend_id, instance_id, manifest_digest)`. If a
  reconnect or health check observes a different `backend_id` or `instance_id` (for
  example, another local process reusing a port after restart), core trips the backend
  into `peer_changed`, refuses to serve its routes or assets, and requires explicit
  operator re-attachment rather than silently mounting swapped JavaScript.

#### Versioning and Optional Capability Separation

The wire contract separates three orthogonal version dimensions:

1. **Wire protocol (`protocol: "mb-backend/v1"`):** Transport and `/_mb/*` endpoint
   framing.
2. **Plugin SDK (`sdk_version` in each plugin’s `manifest.toml`):** Browser SDK and
   manifest schema compatibility, checked by `manifest.py`’s pre-schema Cargo caret gate
   (`mb-jn5e`).
3. **Optional backend capabilities (`capabilities: ["log_adapter", "table_source"]` in
   `/_mb/health`):** Feature flags declaring which optional extension endpoints the
   backend implements, validated by language-neutral JSON conformance fixtures.

#### Required Endpoints

| Method and Path | Purpose | Wire Contract |
| --- | --- | --- |
| `GET /_mb/health` | Liveness, handshake, and peer identity | `200 OK` JSON: `{protocol: "mb-backend/v1", backend_id, instance_id, capabilities: [...], status: "ok" \| "degraded", plugins: [...], detail?: string}` |
| `GET /_mb/manifest` | Plugin declarations and asset inventories | `200 OK` JSON: `{protocol: "mb-backend/v1", generation: "<digest>", plugins: [{name, manifest_toml, assets: [{path, sha256, bytes}]}]}` |
| `GET /_mb/static/<plugin>/<file>` | Browser JS, CSS, templates, and icons | Manifest-inventory-only raw bytes with `Content-Type`. Core serves under content-stamped `/plugin-static/<plugin>/<sha256>/<file>`, verifies exact `bytes` length and `sha256` before caching or forwarding, enforces `X-Content-Type-Options: nosniff`, and returns HTTP `404` or `502` on missing or mismatched assets (never a `200` JSON envelope). |
| `ANY /_mb/hook/<plugin>/<route>` | Domain data-hook routes declared in `[[data_hook]]` | Proxied at `/api/plugin/<plugin>/<route>` only for methods declared in `[[data_hook]].methods`. In v1, core **buffers** responses up to a measured byte cap before sending `http.response.start`, guaranteeing that timeouts, disconnects, oversize bodies, or 5xx replies convert cleanly into `plugin_error` without partial-body corruption. Streaming hooks are deferred until a concrete consumer needs post-commit abort and cancellation semantics. |

#### Optional Extension Endpoints (Federated Wire Surfaces)

- **Containers reuse existing `[[kind]].container` hooks:** Existing `manifest.py`
  already models container expansion via `[[kind]].container.children` naming one of the
  plugin’s declared `[[data_hook]]` routes.
  Remote containers reuse that exact contract over `/_mb/hook/<plugin>/<route>` with no
  separate `[[container]]` manifest table or `/_mb/container/*` endpoint.

| Method and Path | Purpose | Wire Contract |
| --- | --- | --- |
| `POST /_mb/log-adapter/<plugin>/<adapter>/parse` | Stateful JSONL log parsing for `/api/file` and live `/api/stream` | Request JSON: `{session_id?: str, seq?: int, lines: [str, ...], flush: bool, close?: bool}`. Response JSON: `{events: [LogEvent, ...]}` matching `metabrowser.logutil.parsing.LogEvent` (and `410 Gone` if an expired `session_id` is referenced). |
| `GET /_mb/table/<plugin>/<kind>/{tables,schema,rows,record,card}` | Built-in Table view over backend-owned tabular formats | Matches `metabrowser.table_source` wire envelopes (`tables_wire`, `schema_wire`, `page_wire`, `record_wire`, `card_wire`, `error_wire`) and the language-neutral JSON conformance fixtures covering query validation, cursors, generations, and refusal payloads. |

#### Stateful Log-Adapter Session and Replay Contract

Live JSONL streaming (`src/metabrowser/sse.py`, route `/api/stream`; there is no
`/api/tail` route) retains stateful parser context across batches and primes new readers
to a complete-line cursor:

- **One-shot `/api/file` parse:** Core sends a self-contained single-pass parse (or
  bounded chunks under one ephemeral `session_id` ending with
  `flush: true, close: true`). Failed or degraded parses are never cached.
- **Per-reader `/api/stream` session:** Each SSE reader owns its own `session_id` with
  monotonic `seq` starting at `0`. When connecting at `start_cursor > 0`, core replays
  prefix lines up to the complete-line `acknowledged_cursor` (bounded by
  `_LARGE_FILE_BYTES`, matching `_prime_parser_to_cursor` in `sse.py`) before streaming
  appends.
- **Abandon-and-re-prime recovery:** If a batch request times out, returns a transport
  or 5xx error, drops a reply (leaving backend `seq` ambiguous), or gets `410 Gone`
  after a backend restart or idle expiry, core abandons that `session_id`, opens a fresh
  `session_id`, and re-primes from line `0` to `acknowledged_cursor` without re-emitting
  already-acknowledged events.
  On SSE disconnect, file rotation, or truncation, core sends a best-effort
  `close: true`, and backends enforce an idle session TTL and a maximum active-session
  cap so abandoned sessions never leak memory.

#### Outbound Header Allowlist and Host-Enforced Proxy Policy

Core owns the HTTP boundary (`plugin_loader/static_assets.py` and the new backend proxy)
and never forwards headers or responses blindly:

- **Outbound (Core to Backend):** Core builds outbound headers from an explicit
  allowlist (stripping caller `Authorization`, `Cookie`, and any incoming
  `X-Metabrowser-*` headers), attaches the backend’s configured bearer credential when
  using loopback HTTP, and injects host context headers exactly once:
  - `X-Metabrowser-Protocol: mb-backend/v1`
  - `X-Metabrowser-Root: <canonical served root path>`
  - `X-Metabrowser-Subject: worktree`
  - `X-Metabrowser-Deadline-Ms: <remaining budget in ms>`
  - `X-Metabrowser-Request-Id: <correlation id for event log spans>`
- **Inbound (Backend to Browser):**
  - Always sets `X-Content-Type-Options: nosniff`.
  - Strips hop-by-hop headers and refuses all `3xx` redirects, `Set-Cookie`,
    `Access-Control-*`, `Location`, and backend-supplied `X-Metabrowser-*` headers
    before mounting or forwarding.
  - Enforces measured per-request timeouts, buffered response byte caps, and
    **per-backend in-flight concurrency and queue bounds** so a burst of slow backend
    requests cannot exhaust host connections or stall core routes.
  - Maps hook timeouts, connection refusals, saturation, malformed responses, oversize
    bodies, or 5xx replies to core’s existing degraded `plugin_error` JSON envelope
    (`200 OK` with `{type: "plugin_error", plugin, route, error, detail, warning}` and
    `Cache-Control: no-store`, matching `plugin_loader/static_assets.py`) and records a
    structured span in `event_log`. Static asset errors always return HTTP error status
    codes (`404` or `502`), never a `200` JSON envelope.

### Declarative Remote Manifest Subset and Deterministic Ownership

Remote manifests are validated against a **strict declarative-only subset** before any
import-capable loader or offer resolver ever inspects them:

1. **No in-process Python callables:** Remote manifests must omit every field that
   imports or invokes local Python or binaries (`[plugin].register`,
   `[[data_hook]].sidekick`, `[[table_source]].adapter`, `offer`, `directory_offer`,
   `availability`, and `[[external_tool]]`). Any manifest containing a forbidden field
   is rejected with a clear diagnostic while valid sibling plugins stay mounted.

2. **Remote `[[data_hook]]`:** Requires `route` and explicit `methods` (without
   `sidekick`), dispatched to `/_mb/hook/<plugin>/<route>`.

3. **Declarative `[[log_adapter]]` head predicates:** A backend plugin serving custom
   `.jsonl` formats declares bounded, host-evaluated head predicates in its manifest:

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
   Only files matching a backend-owned adapter call
   `POST /_mb/log-adapter/<plugin>/<adapter>/parse` during `/api/file` and
   `/api/stream`.

4. **Wire-backed `[[table_source]]`:** Declares `kind` and `wire = true` (omitting
   `adapter`), routing `/api/plugin/table/*` for that kind through
   `/_mb/table/<plugin>/<kind>/*`.

5. **Deterministic ownership, non-overridable built-ins, and requirement
   recomputation:**
   - **Built-in surfaces are non-overridable:** Remote backends cannot shadow a built-in
     plugin name, a built-in `(kind, view_id)` slot (remote backends may append new view
     IDs to a built-in kind, never replace an existing built-in view ID), a built-in
     log-adapter name, or a built-in table-source kind.
   - **Unique ownership across backends:** Across active backends, plugin names,
     `(kind, view_id)` slots, log-adapter names, and table-source kind bindings must
     have unique owners. Collisions are resolved deterministically by canonical
     `(backend_id, plugin_name)` ordering—never by startup or enable order—rejecting the
     colliding plugin with a diagnostic while healthy siblings remain mounted.
   - **Deterministic classifier precedence:** Built-in vs backend kind rules break ties
     by explicit manifest priority and then canonical `(backend_id, plugin_name)`.
   - **Live `requires` recomputation:** Every overlay swap re-runs
     `resolve_requirements` (`discovery.py`). If a backend providing plugin `X` is
     disabled or degrades, any backend plugin requiring `X` is cleanly suspended in the
     new snapshot and restored when `X` returns.

### Live Hot-Enable, Per-Request Source Selection, Cache Identity, and Reversible Browser Activation

Today `server.py` builds `_LOADED_PLUGINS`, `_PLUGIN_KIND_RULES`,
`_PLUGIN_VIEWS_BY_KIND`, `_PLUGIN_CLASSIFY`, and Starlette routes once at import time,
and `git/content_routes.py` imports those globals directly.
Making activation live and safe across multi-source servers requires five coordinated
invariants:

#### 1. Per-Request Source Selection (`base_snapshot` vs `worktree_snapshot`)

A single `metab serve` process can serve working-tree reads and pinned Git revision
reads simultaneously (`src/metabrowser/tree_sources.py` binds `scope[_BOUND_SOURCE]` and
`source_for_read`; `git/content_routes.py` reads revisions under
`UNTRUSTED_CAPABILITIES`):

- Core keeps an immutable **`base_snapshot`** (built-ins, installed entry points, and
  `--plugins-dir`, overlay digest `"base"`) alongside an atomically swapped
  **`worktree_snapshot`** (`base_snapshot` plus active trusted backends).
- Every request—shell HTML, `/api/plugins/assets`, `/api/file`, `/api/folder`,
  `/api/plugin/*`, `/plugin-static/*`, `/api/stream`, container/table routes, and
  `git/content_routes.py`—captures **one** snapshot at request entry via
  `effective_plugin_runtime(app, bound_source, capabilities)` and passes it through
  classification, views, offers, folder markers, tables, and hooks.
- **Only trusted local worktree reads (`source.kind == "worktree"` with trusted
  capabilities) receive `worktree_snapshot`.** Pinned revisions, `--untrusted` folders,
  and Git mirrors always resolve `base_snapshot` and cause zero backend requests.
  In the browser, backend views apply only to worktree pages and never to revision tabs.

#### 2. Single-Owner Publication and SSE Reconnect Recovery

- **`BackendManager`** serializes all desired-state transitions (enable, disable,
  attach, detach, restart, circuit-breaker trip) and `worktree_snapshot` publication
  under one asyncio lock.
- **Attempt IDs:** Every pending start, health poll, restart, attach, or breaker
  callback carries a monotonic `attempt_id`. Before publishing a ready client into a new
  `PluginRuntimeSnapshot`, `BackendManager` verifies `attempt_id` still matches the
  backend’s current desired state; superseded clients are immediately closed without
  ever reaching `worktree_snapshot`.
- **Snapshot identity and reconnect reconciliation:** Every snapshot carries
  `server_instance_id` (random per server process), monotonic `generation`, and
  deterministic `overlay_digest` (SHA-256 over canonical active
  `(plugin_name, manifest_digest)`, or `"base"`).
  - The initial shell bootstrap, `GET /api/plugins/assets`, the `/api/events` initial
    SSE `snapshot` frame (`events_route.py` skips pre-connect ring events by design),
    and live `plugins_changed` SSE events
    (`{server_instance_id, generation, overlay_digest, changed_backends}`) all carry
    `(server_instance_id, generation)`.
  - On every SSE connect, reconnect, or `FsResyncRequired`, the browser compares the
    frame’s `(server_instance_id, generation)` against its last applied pair; on any
    mismatch it fetches `/api/plugins/assets`, discards any out-of-order response older
    than the latest applied generation, and reconciles.

#### 3. Fixed Dynamic Dispatchers and Cache / ETag Identity

- Mount two fixed Starlette catch-all dispatchers at startup for dynamic
  `/plugin-static/` and `/api/plugin/` lookup through the request’s captured snapshot
  (never mutating Starlette’s router table at runtime).
- **ETags and validators:** Include `overlay_digest` via `build_scoped_etag` in **both**
  `/api/file` ETag paths (compressed `pre_etag` and main `etag` in `server.py`) and in
  any folder/catalog/retained-view cache keys whose payload depends on active plugin
  classification or views.
  Using a content-derived `overlay_digest` (not only an in-memory counter) stays
  coherent across server restarts and prevents stale HTTP `304` responses when a backend
  is enabled, disabled, or replaced on an unchanged file.
- **Projection and sniff caches:** Key `_PARSE_CACHE` (`projections.py`) and
  `_JSONL_ADAPTER_CACHE` by `(filepath, overlay_digest)`, reject late writes from prior
  generations, and **never cache a degraded or failed remote parse** so transient
  backend errors remain immediately retryable upon recovery.

#### 4. Reversible Browser Activation (`activate(mb)`)

Because browsers cache imported ES module URLs for the lifetime of a document, clearing
host maps alone does not re-run top-level registration on re-enable, and a slow `import`
can finish after a backend is disabled:

- **Explicit activation contract for hot-loadable modules:** Backend plugin modules
  export `export function activate(mb) { ... return () => { /* dispose */ }; }` (while
  existing built-in and static `--plugins-dir` plugins keep their existing top-level
  registration unchanged).
- **Generation-scoped registrar:** `MetabrowserPluginHost` passes a registrar `mb` bound
  to `(pluginName, activationToken)` and records every registered view, contribution
  slot, stylesheet `<link>`, and listener in one `ActivationRecord`.
  - If an async `import()` completes after the plugin was disabled or superseded by a
    newer generation, `activate` is not called (and any stale registrar calls are
    refused).
  - On disable or replacement, the host calls the disposer inside an error boundary,
    revokes all tracked views, contributions, stylesheets, and listeners, clears
    `_pluginLoads`, `_pluginStyleLoads`, and `_pluginAssetLoads` entries for that
    plugin, and cascades revocation to dependent plugins whose `requires` broke.
  - On **re-enable of the exact same URL**, calling `mod.activate(freshRegistrar)`
    re-registers all views cleanly even when the browser returns the cached ES module
    namespace; when backend asset digests change, content-stamped
    `/plugin-static/<plugin>/<sha256>/<file>` URLs force a fresh module import.
  - In `static/app.js`, applying a new asset generation clears `fileCache` and
    `fileETags`, marks retained preview surfaces dirty in `surface-store.js`, refreshes
    tree folder markers, and re-renders an active worktree view if its kind or views
    changed.
- **Scope of revocation:** View-mount `render()` and `dispose()` run inside error
  boundaries in `view-composition.js`. Revocation cleanly removes UI registrations,
  stylesheets, listeners, and active mounts; it cannot unload arbitrary JavaScript
  already evaluated in the page heap without reloading the tab, which is why backends
  are explicitly trusted.

### Multi-Backend Frontend and API Federation

Because core `/api/*` and every enabled backend’s `/api/plugin/<name>/*` share the same
origin:

- **Cross-backend view composition:** A plugin view can fetch from core routes (for
  example, `/api/plugin/agents/charts` or `/api/file`) and from multiple mounted
  backends in parallel without CORS, multi-origin CSP changes, or server-to-server
  reverse callbacks.
- **Extra view tabs on existing kinds:** A backend can append new view tabs onto
  built-in kinds (`markdown`, `json`, `folder`) or onto another backend’s kinds while
  preserving non-overridable built-in view IDs.
- **Shared SDK federation helper (`mb.federate`):** A small browser SDK helper built on
  `request-error.js` and `navigation.js` claims that fans out requests across named
  plugin hook routes, aborts on navigation, and returns `{results, degraded}` so
  multi-backend views degrade partially when one backend is unavailable.
- **Folder Overview and contribution slots:** Generation-scoped registration over
  `static/contribution-registry.js` and `mb.objects` so enabled backends can contribute
  Folder Overview cards or status badges alongside core inventory metadata and have them
  revoked automatically on disable.

### Discovery, Exact Launch Binding, Out-of-DOM Trust, Control Channel, and Supervision

#### 1. Passive Discovery and Exact Python Entry-Point Execution (Zero Code Executed)

When `metab` inspects a trusted local folder, `BackendDiscovery` scans two passive
sources under strict byte and file bounds without spawning any repository interpreter:

1. **Explicit repository manifest (`.metabrowser/backends.toml`):**

   ```toml
   [[backend]]
   id = "domain-service"
   display_name = "Domain Service"
   description = "Visualizations and analysis for this repository's artifacts"
   command = ["uv", "run", "--project", "{exec_cwd}", "--no-sync", "domain-metab-backend", "--root", "{root}", "--host", "127.0.0.1", "--port", "0", "--ready-file", "{ready_file}", "--token-env", "METABROWSER_BACKEND_TOKEN"]
   env_passthrough = ["DOMAIN_HOME"]
   ```

2. **Environment entry-point metadata (`metabrowser.backends`):** Scans
   `<primary_checkout>/.venv/lib/python*/site-packages/*.dist-info/entry_points.txt`
   (and workspace `pyproject.toml` when `.venv` is absent) as plain text for
   `[project.entry-points."metabrowser.backends"]` entries of strict `module.path:attr`
   identifier grammar (never imported during discovery).
   - **Exact callable invocation:** Because custom entry-point groups do not generate
     `bin/` console wrappers and `python -m <module>` exits without calling `:main` when
     a module lacks a `__main__` block, approved launch invokes:
     `<approved_venv>/bin/python -P -c <fixed importlib bootstrap> <module> <attr> --root <served_root> --host 127.0.0.1 --port 0 --ready-file <ready_file> --token-env METABROWSER_BACKEND_TOKEN --exit-on-eof`
     passing `<module>` and `<attr>` as positional `sys.argv` parameters (never
     interpolated into the `-c` source string).
   - If declared in `pyproject.toml` without a built `.venv`, `metab` reports
     `environment_missing` with an informational note instead of running setup commands.
   - **Why this solves downstream consumer repos:** Any repository whose `.venv` depends
     on a library shipping a `metabrowser.backends` entry point discovers it passively,
     and executing it via that repository’s `.venv/bin/python -P` loads all of the
     repository’s own dependencies and library extensions.

#### 2. Separating Approved Execution Context from Served Data Root

A linked Git worktree must never silently redirect a primary checkout’s approved launch
to an unreviewed branch’s `.venv` or working-directory imports:

- **Canonical launch description and digest:** Before approval and before every launch
  or automatic restart, core resolves one canonical launch description:
  `{exec_cwd, launcher_executable, project_or_venv, provider_or_entry_point, argv_template, env_passthrough_names}`
  and hashes the full structure into `launch_digest` (SHA-256). Any edit—including an
  `env_passthrough`-only edit or a changed launcher path—changes `launch_digest` and
  suspends auto-start until re-approved.
- **Separate `exec_cwd` from `{root}`:** Supervised backends spawn with `cwd = exec_cwd`
  (`<primary_checkout>`), with `-P` (`PYTHONSAFEPATH=1`) for Python and explicit
  `--project <primary_checkout> --no-sync` when `uv run` is used, passing the active
  folder strictly as data via `--root <served_root>` and `X-Metabrowser-Root`.
- **Honest trust scope and per-worktree overrides:** Approving a checkout explicitly
  trusts that checkout’s approved environment and the dynamic extensions it loads.
  Where a linked worktree cannot share the primary checkout’s execution context—or
  explicitly wants to run its *own* modified backend or `.venv`—it requires separate
  explicit approval bound to that worktree rather than silently inheriting the primary
  checkout’s approval.

#### 3. Out-of-DOM Trust Authority, Per-Server Control Channel, and Cross-Process Registry

Three distinct states are kept separate:

1. **Persistent approval and startup policy**
   (`~/.local/state/metabrowser/backends.toml`): Read and atomically updated under a
   state-home **`DirLock`** writer lock matching `src/metabrowser/recent_targets.py`
   (`with _writing(home):` re-read, validate expected record/digest, then
   `write_private_file_atomic(..., lock_temporaries=False)`), while keeping damaged or
   newer-format trust files **fail-closed** (never auto-resetting a damaged trust
   registry to empty). Extending `cli/doctor.py` to check `METABROWSER_STATE_DIR` and
   `XDG_STATE_HOME` divergence (`mb-eazg`) ensures Terminal and app-launched servers
   share one registry.
   - **Per-clone repository approval (`kind = "repository"`):** Bound to a clone-owned
     random token under `.git/metabrowser-clone-id`, canonical clone path, backend `id`,
     canonical `launch_digest`, and desired startup policy (`auto_start: bool`).
   - **Operator registration (`kind = "registered"`):** Added via `metab backends add`
     (`scope = "everywhere"` or `folders = [...]`).
2. **Per-server live runtime state and private admin control channel:** Each trusted
   local `metab serve` instance binds a separate loopback-only admin control listener
   (`127.0.0.1:0`, never exposed on non-loopback `--host` binds and separate from the
   browser origin) authenticated by a random 256-bit `control_token` stored strictly in
   an owner-only `0600` JSON descriptor under
   `state_directory()/run/server-<instance_id>.json`
   (`{instance_id, pid, root, url, control_url, control_token}`), cleaned up on exit and
   pruned when its PID is dead.
   - `metab backends ps [--root PATH] [--json]` lists running server instances.
   - `metab backends attach <id>=<target> [--instance ID | --root PATH]` and
     `metab backends detach <id> [--instance ID | --root PATH]` address a specific
     running server over its authenticated loopback control listener (refusing with a
     listing when multiple servers share `--root` without `--instance`).
   - **Stop/detach versus revoke:** `disable` or `detach` affects only the targeted
     running server (and **never kills** an externally attached service).
     `metab backends revoke <id>` removes persistent approval under `DirLock` and
     signals matching running servers over their control listeners to stop and unmount
     it; supervised auto-restarts also re-read `backends.toml` before respawning so a
     revoked backend never restarts.
3. **One-shot CLI inspection parity:** `metab show`, `metab api`, and `metab check`
   accept `--backend <id>=<target>` (Phase 1) and opt-in `--with-approved-backends`
   (Phase 2) so in-process CLI commands exercise the exact same backend configuration as
   a running server.

#### Authorization Matrix

| Operation | CLI / Control Listener | macOS Native Sheet | Browser HTTP (loopback) | Browser HTTP (non-loopback) | `metab open` / Untrusted / Revision |
| --- | --- | --- | --- | --- | --- |
| Discover / list backends (`GET /api/backends`) | Allowed | Allowed | Allowed (read-only) | Allowed (read-only) | Refused / base-only |
| First-time repo approval or changed `launch_digest` | Allowed (`--expect <digest>`) | Allowed (native confirmation outside `WKWebView`) | **Refused (`403`)** | **Refused (`403`)** | **Refused** |
| Register global backend / live `attach` new endpoint | Allowed | Allowed | **Refused (`403`)** | **Refused (`403`)** | **Refused** |
| Toggle already-approved backend (`enable` / `disable` / `restart`) | Allowed | Allowed | Allowed (exact stored `launch_digest` re-checked) | **Refused (`403`)** | **Refused** |
| Revoke persistent trust (`revoke`) | Allowed | Allowed | **Refused (`403`)** | **Refused (`403`)** | **Refused** |

Approval copy is explicit and honest: *“Trusted backend: runs as your user account with
access to your files and loads JavaScript into this repository’s Metabrowser window.
Other repositories and Git revision views are unaffected.”*

#### 4. Process Supervision and Surviving Cleanup Owner

The supervised-launch contract is separate from the four HTTP endpoints:

- **macOS (primary native app platform):** Generalize and reuse the repository’s
  existing Darwin session guardian (`src/metabrowser/git/darwin_group.py`), which owns
  an exclusive lifeline pipe and deterministically reaps the backend’s entire session
  and process group (including hung children and grandchildren) even if `metab` dies via
  `SIGKILL`.
- **Linux:** Spawn in a new session/process group (`start_new_session=True`,
  `close_fds=True`, explicit environment allowlist plus approved `env_passthrough`,
  `cwd = exec_cwd`), combine `PR_SET_PDEATHSIG` with cooperative `--exit-on-eof` and
  graceful `SIGTERM` → grace period → `SIGKILL` process-group teardown, and document the
  exact kernel boundary for non-cooperating grandchildren after parent `SIGKILL`.
- **Stale descriptor recovery:** Every `metab serve` startup sweeps dead-PID descriptor
  and ready-file entries under `state_directory()/run/` before creating its own runtime
  files (TCP ports themselves are freed immediately by the kernel when a process exits).
- **Attached services untouched:** Guardian ownership and termination sequences apply
  strictly to supervised sidecars; detaching or stopping `metab` never signals an
  externally attached server.
- **Non-blocking readiness, breaker, and health:** Core serves the folder immediately
  while enabled backends start asynchronously and poll `GET /_mb/health` up to a
  measured startup deadline.
  Repeated crashes trip a per-backend cooldown and circuit breaker; each backend exposes
  an in-memory subsystem row in `GET /api/health` (`health_routes.py`, zero subprocesses
  or disk I/O on poll) plus a capped, secret-redacted stderr tail via
  `GET /api/backends/{id}/log`.

### Optional Mini Python Helper (`metabrowser-backend`)

To reduce boilerplate for Python plugin authors without creating a dependency on
`metabrowser`:

- A tiny, standalone, standard-library-first package (`packages/metabrowser-backend/` in
  this repository, independent `pyproject.toml`, published independently to PyPI once
  `mb-backend/v1` is validated against a real library and downstream checkout; ~200 LOC,
  zero dependency on `metabrowser`, `softschema`, `pydantic`, or `kpress`).
- Language-neutral JSON fixtures—not this Python helper—define `mb-backend/v1`
  conformance.
- Provides:
  1. `BackendApp` (minimal ASGI app—runs on `uvicorn` if the plugin already uses
     Starlette or Uvicorn, or via a built-in stdlib loopback HTTP server for
     zero-dependency backends, enforcing `Authorization: Bearer` on every route).
  2. Automatic `GET /_mb/health` (with minted `instance_id` and advertised
     `capabilities`), `GET /_mb/manifest` (reading `manifest.toml` and computing asset
     SHA-256 digests and byte lengths), and traversal-guarded `GET /_mb/static/*`.
  3. Registration helpers: `@app.hook("viz-model")`,
     `@app.log_adapter("batch_run", parser_factory=...)`, and `@app.table_source(...)`
     (plus standard `@app.hook` for `[[kind]].container.children`).
  4. Safe root-contained helpers bound to the backend’s active `--root` or
     `X-Metabrowser-Root`: `resolve_path`, `resolve_directory`, `relativize_path`, and a
     gzip-transparent `ArtifactPath` reader.
  5. Built-in CLI runner (`run_backend_cli(app)`) handling `--root`, `--host`, `--port`
     (including `--port 0` with atomic `--ready-file`), `--token-env`, `--token-file`,
     and `--exit-on-eof`.
- Non-Python authors ignore this package completely and validate directly against
  `metab backends check`.

### Components

| Component | Path (New or Modified) | Responsibility |
| --- | --- | --- |
| Protocol, fixtures, and client | `src/metabrowser/backends/protocol.py`, `src/metabrowser/backends/client.py`, `tests/fixtures/backend_protocol/` | `mb-backend/v1` types, versioned language-neutral conformance fixtures, stdlib `asyncio` authenticated loopback HTTP/1.1 client, pre-mount `401` auth check, allowlist headers, peer identity check, buffered caps, and concurrency limiter |
| Discovery and trust | `src/metabrowser/backends/discovery.py`, `src/metabrowser/backends/registry.py` | Passive `.metabrowser/backends.toml` and `.venv` `entry_points.txt` scanner; canonical launch-description digest; fail-closed `DirLock` state-home `backends.toml` and clone-token binding |
| Supervision and control | `src/metabrowser/backends/supervisor.py`, `src/metabrowser/backends/control.py`, `src/metabrowser/git/darwin_group.py` | Generalized Darwin session guardian, Linux `PDEATHSIG` and process-group lifecycle, private `0700` runtime dir, `--ready-file` handshake, separate loopback admin control listener with `0600` token descriptor, stale-descriptor sweep, and redacted stderr ring buffer |
| Live overlay and caches | `src/metabrowser/plugin_loader/runtime.py`, `src/metabrowser/server.py`, `src/metabrowser/git/content_routes.py`, `src/metabrowser/projections.py`, `src/metabrowser/events_route.py` | Single-owner `BackendManager`, `base_snapshot` vs `worktree_snapshot` per-request resolution, attempt IDs, `overlay_digest`-scoped ETags and projection caches, `/api/plugins/assets`, `/api/backends*`, and SSE generation reconciliation |
| Manifest and JSONL | `src/metabrowser/plugin_loader/manifest.py`, `src/metabrowser/plugin_loader/classify.py`, `src/metabrowser/jsonl_view.py`, `src/metabrowser/sse.py` | Strict declarative remote manifest validator, non-overridable built-in view slots, deterministic ownership, declarative `[[log_adapter]]`, wire-backed `[[table_source]]`, and stateful abandon-and-re-prime `/api/stream` sessions |
| Health and CLI | `src/metabrowser/health_routes.py`, `src/metabrowser/cli/commands/backends_cmd.py`, `src/metabrowser/cli/backends_cli.py`, `src/metabrowser/cli/present.py`, `src/metabrowser/cli/doctor.py` | In-memory backend health rows, `metab backends` subcommands (`ps`, `list`, `attach`, `detach`, `enable`, `disable`, `revoke`, `add`, `remove`, `check`), `--backend` on `serve`, `show`, `api`, and `check`, `metab open` handoff refusal, and `mb-eazg` state-home check |
| Browser shell | `src/metabrowser/static/plugin-sdk.js`, `src/metabrowser/static/app.js`, `src/metabrowser/static/view-composition.js`, `src/metabrowser/static/surface-store.js` | Explicit `activate(mb)` generation-scoped registrar and revocation, SSE `(server_instance_id, generation)` reconciliation, worktree-only overlay guard, view error boundaries, `mb.federate`, and backend status controls |
| Native macOS app | `apps/macos/metab-contract.toml`, `apps/macos/Sources/ShellCore/Setup/`, `apps/macos/Sources/Metabrowser/` | Thin Settings > Plugins and Backends panel reading `metab backends list --json`, native Swift approval sheet outside `WKWebView`, and contract goldens |
| Optional Python helper | `packages/metabrowser-backend/` | Zero-Metabrowser-dependency mini library and CLI runner for Python backends |

### API Changes

#### Server HTTP Routes (Reachable via `metab api` and Covered in Parity Registry)

- `GET /api/backends` — lists discovered, registered, attached, and running backends for
  the active root with state (`available`, `starting`, `running`, `degraded`,
  `peer_changed`, `stopped`, `environment_missing`, `approval_changed`), declared
  plugins, effective source, and resolved `launch_digest`.
- `POST /api/backends/{id}/enable` — starts an **already-approved** backend whose
  resolved `launch_digest` matches the stored approval (loopback only; returns `403` for
  undecided, digest-changed, or non-loopback requests).
- `POST /api/backends/{id}/disable` — stops or detaches the backend on this server only,
  swaps `worktree_snapshot`, and broadcasts `plugins_changed`.
- `POST /api/backends/{id}/restart` — recycles a degraded or updated approved supervised
  backend (re-checking `backends.toml` and `launch_digest` before respawn).
- `GET /api/backends/{id}/log` — returns the bounded, redacted recent stderr lines.
- `GET /api/plugins/assets` — returns
  `{server_instance_id, generation, overlay_digest, plugins, kinds}` derived from the
  request’s bound source (`base_snapshot` for revision or untrusted requests;
  `worktree_snapshot` for trusted worktree reads).
- SSE `/api/events`: initial `snapshot` frame includes
  `{server_instance_id, plugin_generation, overlay_digest}`; live `plugins_changed`
  event carries `{server_instance_id, generation, overlay_digest, changed_backends}`.

#### CLI Commands

- `metab serve|show|api|check <target> --backend <id>=<loopback_url>` — attach one or
  more external backends for this invocation (with `--token-env` / `--token-file` for
  mandatory bearer credentials; explicitly refused by `metab open` and its detached
  `serve` handoff).
- `metab backends ps [--root PATH] [--json]` — list live trusted local server instances
  and their `instance_id`, PID, root, and URL.
- `metab backends attach <id>=<loopback_url> [--instance ID | --root PATH] [--token-env VAR | --token-file PATH]`
  and `metab backends detach <id> [--instance ID | --root PATH]` — live attach or detach
  against a specific running server over its authenticated loopback control listener
  (never killing an attached external service).
- `metab backends list [--root PATH] [--json]` — inspect discovered, registered, and
  approved backends with resolved launch descriptions and digests.
- `metab backends enable <id> [--root PATH] [--expect SHA256]`, `disable <id>`,
  `revoke <id>`, `add`, and `remove` — out-of-DOM approval, startup policy, revocation,
  and operator registration under `DirLock`.
- `metab backends check <loopback_url> [--token-env VAR | --token-file PATH]` — run the
  versioned language-neutral protocol, authentication (`401` probe), and
  advertised-capability conformance suite.
- `metab doctor` — validates state-home readability, flags Terminal-versus-app
  `XDG_STATE_HOME` and `METABROWSER_STATE_DIR` divergence (`mb-eazg`), and reports
  backend manifest, ownership, or SDK problems.

#### Security Boundary Check and Planned Dedicated Reviews

Per [arch-threat-model.md](../../architecture/arch-threat-model.md):

- Initial approval, changed-digest re-approval, registration, revocation, and live
  endpoint attachment are strictly out-of-DOM (CLI, separate loopback control listener
  authenticated by a `0600` token file, or macOS native sheet); the served browser HTTP
  origin can never mint execution trust or mount an unapproved endpoint.
- Remote manifests cannot specify any in-process Python callable or override built-in
  view slots; every backend endpoint enforces bearer auth (verified with a pre-mount
  unauthenticated `401` probe, credentials off argv/URL) and verifies peer identity
  `(backend_id, instance_id)` on reconnect; revisions and untrusted sources never enter
  `worktree_snapshot`.
- Update `arch-threat-model.md`, `arch-views-models-routes.md`,
  `arch-parity-registry.md`, and `arch-plugin-system.md` in the same pull requests that
  introduce each route and boundary.
- When implementation pull requests open, schedule dedicated **security** review of
  launch/attachment authority, **correctness** review of snapshot publication and
  stateful log replay, and **performance** review of proxy and log-adapter concurrency
  under load.

## Implementation Plan

Keep delivery to **three cohesive, independently verifiable phases**, each producing
immediate end-to-end value:

### Phase 1: `mb-backend/v1` Protocol, Per-Source Live Overlay, Control Listener, Reversible SDK, and Mini Helper

Deliver a race-free, cache-coherent, end-to-end multi-backend slice with live CLI
attachment and language-neutral conformance:

- [ ] Refactor `server.py` and `git/content_routes.py` plugin state into immutable
  `base_snapshot` and single-owner `worktree_snapshot` resolved per request via
  `effective_plugin_runtime(app, bound_source, capabilities)`, with fixed dynamic
  `/plugin-static/` and `/api/plugin/` dispatchers.
- [ ] Implement `BackendManager` (serialized publication and `attempt_id` cancellation),
  `overlay_digest`-scoped ETags (`build_scoped_etag` on both `/api/file` paths) and
  projection/sniff cache keys (never caching degraded remote parses), and SSE
  `(server_instance_id, generation)` reconciliation on `/api/events` and
  `GET /api/plugins/assets`.
- [ ] Implement `backends/protocol.py`, `backends/client.py`, and versioned JSON
  conformance fixtures (`tests/fixtures/backend_protocol/`): stdlib `asyncio`
  authenticated loopback HTTP/1.1 client, pre-mount unauthenticated `401` verification,
  peer `(backend_id, instance_id)` binding, outbound header allowlist, buffered v1 hooks
  up to a measured cap, verified static assets with HTTP errors, per-backend concurrency
  bounds, `plugin_error` degradation, and `/api/health` subsystem rows.
- [ ] Implement strict declarative remote-manifest validation in `manifest.py` (banning
  all Python callables, protecting built-in `(kind, view_id)` slots, deterministic
  ownership and classifier tie-breaking, live `resolve_requirements`).
- [ ] Implement the separate loopback admin control listener with `0600` token
  descriptor (`backends/control.py`), `metab backends ps`, `attach`, `detach`, and
  `check`, `--backend` on `serve`, `show`, `api`, and `check`, and `metab open` refusal
  (CLI flags and detached `serve` handoff).
- [ ] Update `static/plugin-sdk.js`, `static/app.js`, `static/surface-store.js`, and
  `static/view-composition.js` for explicit `activate(mb)` generation-scoped
  registration and revocation, worktree-only overlay scoping, SSE reconnect
  reconciliation, and view-mount error boundaries.
- [ ] Create `packages/metabrowser-backend/` (independent packaging, zero `metabrowser`
  dependency) and prove both Python and Node mock backends pass `metab backends check`.
- [ ] Update Parity Registry, Route Map, Threat Model, and CLI and DOM goldens.

### Phase 2: Passive Discovery, Exact Launch Binding, `DirLock` Registry, Guardian Supervision, and macOS App

Deliver one-click per-repo enablement inside the native macOS app and CLI:

- [ ] Implement `backends/discovery.py` (bounded, import-free scanner for
  `.metabrowser/backends.toml` and `.venv/**/dist-info/entry_points.txt` /
  `pyproject.toml` `metabrowser.backends`) and exact callable invocation via
  `<approved_venv>/bin/python -P -c <bootstrap> <module> <attr>`.
- [ ] Implement canonical launch-description resolution and `launch_digest` separating
  `exec_cwd` (`<primary_checkout>`) from `--root <served_root>`, with separate approval
  required when a linked worktree needs its own environment or modified backend.
- [ ] Implement `backends/registry.py` in the private state home using `DirLock`
  (`recent_targets.py` writer pattern, fail-closed on damage/newer schema, clone token
  under `.git/`, live revocation broadcast over control listeners, pre-restart re-check)
  and close `mb-eazg` in `cli/doctor.py`.
- [ ] Generalize `src/metabrowser/git/darwin_group.py` and implement
  `backends/supervisor.py` (Darwin session guardian on macOS, `PR_SET_PDEATHSIG` and
  process-group teardown on Linux, `127.0.0.1:0` with `0600` `--ready-file` handshake
  and per-launch bearer env token, startup stale-descriptor sweep, redacted stderr ring
  buffer, non-blocking startup).
- [ ] Add `metab backends list|enable|disable|revoke|add|remove`, loopback-only toggle
  routes `POST /api/backends/{id}/{enable,disable,restart}` (exact approved
  `launch_digest` required; `403` on unapproved/changed/non-loopback), and
  `GET /api/backends/{id}/log`.
- [ ] Add thin macOS app integration (`apps/macos/metab-contract.toml`, Settings >
  Plugins and Backends panel, native Swift approval sheet outside `WKWebView`,
  `AppContractTests`, and raising the CLI version floor in the accompanying minor
  release) plus a non-blocking CLI browser status banner displaying exact out-of-DOM
  approval instructions.

### Phase 3: Wire-Level Federated Extension Surfaces (Stateful JSONL Log Adapters, Tables, Containers, and Frontend Composition)

Complete full feature parity for rich domain library plugins and multi-backend merging:

- [ ] Add declarative `[[log_adapter]]` head-predicate schema to `manifest.py` and
  `classify.py`, and wire stateless `/api/file` and stateful per-reader `/api/stream`
  sessions (`session_id`, `seq`, prefix priming, abandon-and-re-prime recovery, `410`
  expiry handling, `close: true`) into `jsonl_view.py` and `sse.py`.
- [ ] Wire wire-backed `[[table_source]]`
  (`/_mb/table/<plugin>/<kind>/{tables,schema,rows,record,card}`) and language-neutral
  table/container conformance fixtures (reusing `[[kind]].container.children` data
  hooks) into core’s container resolver and `table` plugin routes.
- [ ] Add `mb.federate` multi-backend fetch helper (abort-on-navigation and partial
  degradation) and generation-scoped Folder Overview / contribution slot registration on
  `contribution-registry.js` and `mb.objects`.
- [ ] Validate end to end against a real multi-kind workflow-engine backend (both its
  own checkout and a downstream repository depending on it in `.venv`), measuring
  startup latency, loopback HTTP proxy overhead, concurrent load responsiveness, JSONL
  batched throughput, and memory footprint, and record measured bounds beside every
  constant.

## Testing Strategy

- **First end-to-end acceptance test:** Start `metab serve` on a Git checkout with both
  a worktree tab and a pinned Git revision tab open on the same path (holding different
  bytes). Attach a real backend from a second CLI process via `metab backends attach`,
  verify the worktree tab switches live while the revision tab causes zero backend calls
  (including across a pin switch mid-request), disconnect the tab’s `/api/events` SSE
  stream, detach the backend (confirming the external backend process stays alive),
  reconnect SSE with an unchanged filesystem, and verify the built-in view returns.
- **Protocol conformance and polyglot proof:** Run `metab backends check` against both a
  Python backend built on `metabrowser-backend` and a non-Python (Node) server across
  required endpoints and advertised optional capabilities (paged table, stale cursor,
  invalid query refusal, virtual container child, and stateful log adapter).
- **Linked-worktree and launch-binding tests:** Exercise two real linked worktrees with
  conflicting `.venv` providers, an `env_passthrough`-only edit invalidating
  `launch_digest`, and a downstream `.venv` entry point exposing only
  `def main(argv=None)` with no `__main__` block or console script (proving discovery
  never imports it and approved launch runs it cleanly).
- **Out-of-DOM authority and transport security tests:** Verify direct HTTP `POST`
  attempts to approve an undecided backend, attach an endpoint, or toggle over a
  non-loopback bind return `403`; test `metab open` flag and handoff refusal; test
  missing TCP bearer credentials, listener replacement (`instance_id` change →
  `peer_changed`), redirect refusal, and token redaction across logs.
- **Publication races, cache identity, and reversible SDK tests:** Race disable during
  startup, two simultaneous enables, and out-of-order `/api/plugins/assets` responses;
  verify conditional `If-None-Match` on unchanged `.md`, `.md.gz`, and `.jsonl` files
  never returns stale `304` or stale `unknown` parses across enable/disable/replacement
  and never caches transient failures; run Node/DOM SDK probes for unchanged-URL
  disable→re-enable, same-name v1→v2 replacement, late `import()` after disable, and
  throwing `activate()`.
- **Manifest ownership and fault-injection tests:** Enable conflicting backends in both
  orders (`A` then `B` vs `B` then `A`), inject forbidden Python callable fields
  alongside valid siblings, attempt built-in `(kind, view_id)` shadowing, drop a
  provider plugin with active dependents, fail a hook mid-body after the first chunk,
  verify bad static asset digests return HTTP `502`, and verify core routes stay
  responsive under a burst of slow backend requests.
- **Cross-process registry and guardian cleanup tests:** Race a revoke of backend `A`
  against registration of `B` in two concurrent processes (verifying both survive under
  `DirLock`) and verify damaged registries fail closed.
  Test supervised cleanup on normal disable, server exit, parent `SIGKILL` before
  readiness, a non-reading child with a grandchild, leader exiting first, and
  stale-descriptor recovery.
- **Stateful log-adapter equivalence tests:** Compare `/api/file` preview plus streamed
  `/api/stream` appends (with two concurrent readers and a dropped batch reply forcing
  abandon-and-re-prime) against one continuous parse on a stateful fixture.
- **CLI and macOS app contract parity:** Run two concurrent servers on one root and
  control only the targeted `--instance` from a third CLI process; add tryscript goldens
  for `metab backends`, `metab api /api/backends`, and `metab doctor` (`mb-eazg`), plus
  `apps/macos/metab-contract.toml` and `AppContractTests` in Phase 2.

## Rollout Plan

- **Phase 1** is strictly additive: existing built-in plugins, installed entry-point
  plugins, and `--plugins-dir` plugins keep working unchanged.
  Ship behind explicit `--backend` and `metab backends attach` first so real downstream
  plugins can migrate and exercise `mb-backend/v1` and `packages/metabrowser-backend/`
  before freezing the helper API.
- **Phase 2** ships passive discovery, supervised sidecars, `DirLock` registry, and the
  macOS Settings and native approval sheet in a `metab` minor release and raises the
  macOS app’s minimum CLI version floor (`docs/dev-publishing.md`).
- **Phase 3** unlocks full migration for stateful JSONL log-adapter and table/container
  domain plugins, allowing downstream libraries to drop their `metabrowser` package
  dependency completely.
- Keep existing in-process `metabrowser.plugins` entry points supported until downstream
  consumers have run cleanly on `mb-backend/v1` for at least one release cycle.

## Resolved Decisions and Open Questions

### Resolved for v1

- **Universal authenticated loopback HTTP transport (`127.0.0.1:0`):** v1 uses one
  transport across supervised sidecars (`--ready-file` + per-launch env bearer token),
  attached dev servers, and the separate loopback admin control listener (`0600` token
  descriptor), with pre-mount `401` verification.
  Unix domain sockets (`AF_UNIX`) are deferred as a possible future enhancement (for
  multi-user shared Linux hosts or endpoint firewalls) without changing the HTTP
  contract.
- **First-time trust and live attachment authority:** Strictly out-of-DOM (CLI,
  authenticated loopback control listener, or macOS native Swift confirmation sheet);
  the served browser UI only toggles already-approved backends matching their stored
  `launch_digest`.
- **Windows v1 scope:** Explicit bearer-authenticated loopback attachment works
  immediately; Windows supervision waits for verified private storage in `home.py` and
  process-tree cleanup.
- **Backend-to-core callbacks:** Unidirectional Core → Backend in v1; views compose
  same-origin built-in routes (such as `/api/plugin/agents/charts`) via `mb.federate`.
- **One sidecar per serving instance:** Keeps fault isolation and lifecycle simple while
  passing `X-Metabrowser-Root` on every request so an opt-in shared daemon remains
  possible later only if multi-worktree memory measurements justify its complexity.

### Open for Owner Confirmation

1. **Helper package publishing cadence:** Confirm keeping
   `packages/metabrowser-backend/` in-repo with independent packaging (unpublished
   during Phase 1 validation against a real library and downstream checkout, then
   published to PyPI as `metabrowser-backend`).
2. **Linked-worktree modified-backend workflow:** Confirm requiring separate explicit
   approval whenever a linked worktree wants to run its own modified `.venv` or
   `.metabrowser/backends.toml` rather than inheriting the primary checkout’s approved
   `exec_cwd` environment.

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
