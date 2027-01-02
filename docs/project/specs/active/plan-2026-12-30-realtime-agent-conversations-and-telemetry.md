# Real-Time Agent Conversations, Subagent Mirroring, and Telemetry

**Date:** 2026-12-30

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft plan for Phases 3 through 5 of the `agents` plugin on top of current
`main` and Stack #1341 (`#1338` and `#1340`, tracked under epic `mb-elct`). Preserved
December 2026 reference code lives on draft
[#1347](https://github.com/jlevy/metabrowser/pull/1347)
(`reference/dec-2026-live-agent-sessions`, commit `c3d1ad3bd3`, do not merge).

## Overview

Any browser connected to Metabrowser should be able to open an active or historic coding
agent session, or any of its nested subagents, and read a clean, structured mirror of
the conversation in soft real time (within roughly one to two seconds of new output),
alongside live token telemetry and historical statistics rollups across Claude Code,
Codex, Antigravity, and Gemini CLI.

Equally important: none of these features may block or degrade basic file browsing.
Opening a folder, navigating the tree, inspecting ordinary files, or polling
`/api/health` must stay responsive while agent indexes warm up in the background and
advanced conversation and telemetry surfaces stream in results incrementally.

This specification supersedes the unmerged December 2026 live-sessions plan
(`plan-2026-12-03-live-agent-sessions.md`, preserved in
[#1347](https://github.com/jlevy/metabrowser/pull/1347)) and defines the concrete
architecture for Phases 3A, 3B, 4, and 5 of
[Operational views of Claude Code, Codex, and Gemini](plan-2026-11-19-agent-operations-views.md).

## First-Principles Design Requirements

1. **Zero blocking of basic file browsing.** Opening a `.jsonl` transcript must never
   force `/api/file` to parse and serialize tens of megabytes of log events before the
   default `Session` view mounts.
   Background catalog and usage indexing must stay off the asyncio event loop and
   Starlette’s request threadpool, yielding cooperatively so `/api/tree`, `/api/file`,
   and `/api/health` remain fast even during a cold index pass.
2. **Progressive streaming over upfront waits.** Initial indexing of multi-gigabyte
   agent histories may take seconds or tens of seconds cold; the system streams partial
   snapshots immediately using shape-only loading placeholders, commits checkpoints to a
   local SQLite WAL ledger, and serves subsequent opens from memory and disk in
   milliseconds.
3. **O(delta) steady-state monitoring.** Once a session or home is loaded and monitored,
   live updates read only newly appended bytes (or changed SQLite ordinals), never
   re-parsing a full transcript on every append.
4. **Soft real time (1 to 2 seconds) without connection exhaustion.** Live conversation
   mirrors, nested subagent views, and the token speedometer receive coalesced push
   notifications over the tab’s existing `GET /api/events` SSE stream and fetch bounded
   deltas, keeping HTTP/1.1 connection usage flat and pausing automatically when a tab
   or disclosure is hidden or collapsed.
5. **One uniform provider contract across all four agents.** Every conversation, live
   follow, subagent lineage, and usage capability dispatches through the `PROVIDERS`
   registry (`src/metabrowser/builtin_plugins/agents/providers.py`) across Claude Code,
   Codex, Antigravity, and Gemini CLI, with explicit support for both append-only JSONL
   transcripts and single-document JSON chats.
6. **Scalable DOM for large sessions and deep subagent trees.** Sessions with thousands
   of steps and dozens of subagents must keep DOM node counts, Markdown render round
   trips, and active file watches bounded.
7. **CLI parity and read-only safety by construction.** Every new route has a
   `metab api` golden and parity entry in the
   [Parity Registry](../../architecture/arch-parity-registry.md); every guest file and
   SQLite read stays read-only, symlink-safe, and strictly contained under the served
   root and agent home.

## Preserved Reference Implementation (#1347)

The December 3–6 live-agents stack (`#1061`–`#1091`) built working versions of
single-file tailing, paged Conversation chat rendering, nested subagent inspection, live
token metering, historical charts, and session overview grouping, but drifted more than
250 commits behind `main` before merging.
All 93 commits (219 files) are preserved intact in draft
[#1347](https://github.com/jlevy/metabrowser/pull/1347)
(`reference/dec-2026-live-agent-sessions` at `c3d1ad3bd3` against
`reference/dec-2026-live-agent-sessions-base` at `0933ea5d61`), and the 10 original
`origin/codex/*` branches remain on `origin` for lookup.

Rather than rebasing stale code onto changed SDK (`PLUGIN_SDK_VERSION` `0.8` to `0.10`),
SQLite pool, and provider internals, we treat #1347 as a verified design and test
oracle, salvaging proven modules and redesigning every bottleneck observed during code
review and live testing.

### Salvage vs. Redesign Matrix

| Area | Preserved in #1347 | Keep and Port | Redesign Cleanly |
| --- | --- | --- | --- |
| **File follow and framing** | `line_framing.py`, `follow_file.py`, `log_tail/*` | FD-pinned `O_NOFOLLOW` / `S_ISREG` reads, dual-end 256-byte content anchors, incarnation/truncation reset, concurrent-append re-verification, `skipping_start` oversized-line state machine, standalone `log-tail` view | Add `before` (backward) paging directly to `follow_file.py` so `conversation.py` stops duplicating byte paging; drop the 64 MiB eager-parse prerequisite in `/api/file` |
| **Conversation projection** | `conversation.py`, `conversation_attachments.py` | Duplicate-message collapsing, namespaced tool call/result IDs, explicit reasoning headings, metadata-only attachment descriptors, `interrupted` turn status, cold Claude subagent file resolution | Dispatch through `PROVIDERS` for all 4 agents (add Antigravity JSONL and Gemini CLI single-document JSON ordinal paging); drop double JSON encode (`decode_json_object` and `JSONResponse`); replace `pragma_index_list` queries blocked by `readers.py`’s `_sqlite_authorizer`; collapse 24 serial client opening-prompt lookbacks into 1 bounded server scan |
| **Conversation UI and subagents** | `conversation.js`, `conversation-state.js`, `conversation.css`, `session.js` | Pure browserless `conversation-state.js` state machines, prompt bubble 4-line clamp, collapsed `Activity (N records)` disclosures, 1:1 tool call↔output jump, `{}` raw JSON dialog, inline subagent branches (depth 3) and full-pane drill-down with Back focus/scroll restoration, Find in records, watch release on collapse | Window/bound DOM rows on huge sessions; merge adjacent `Activity` groups cleanly across prepend/append boundaries; batch Markdown fragment renders instead of 1 `POST /api/kpress/render` per message; multiplex subagent watches so 50+ subagents never exhaust `FILE_WATCH_MAX_PATHS`; align with SDK `0.10`, `MetabrowserSurfaceStore` retention, and shape-only loading gates |
| **Storage and catalog indexing** | `usage_index.py` (raw `sqlite3.connect`), `SummaryStore` (per-session JSON files) | Incremental `(dev, ino, byte_offset, anchor)` append checkpoints and persisted `turn_models` | Unify catalog summaries and usage facts into one format-isolated SQLite WAL ledger on `LOCAL_SQLITE_POOL` and `VERSIONED_STORES`; replace Claude `ps` subprocess probes with in-process `_pid_start_time`; make Gemini CLI `discover()` stat-only |
| **Live meter, charts, and overview** | `usage.py`, `usage_sources.py`, `usage-meter.js`, `usage-history.js`, `usage-model.js`, `usage-state.js`, `usage-colors.js`, `turn_activity.py`, `home.js` | Response-level deduplication (`revised_responses`), inclusive input and optional sub-token denominators, monotonic speedometer scaling, recent completions feed, deterministic provider-hue model palette, sweep-line Codex turn concurrency, Human vs. Automated overview grouping | Feed live meter from incremental byte-offset deltas instead of re-reading 512 KiB tails on every 1 KiB append; extend `usage.py` to Antigravity and Gemini CLI; add a 3rd hue arc to `usage-colors.js` for Gemini/Antigravity via `mb.fileTypes.distributionColor`; adopt SDK `0.10` shape-only loading and `304` ETags |
| **Historical rollups and cost** | Partial zstd backfill in `usage_history.py`; no cost model | Hand-computed fixture truth testing and explicit coverage reporting | Add zstd to `ArtifactPath` (`compression.zstd` on `>=3.14`, vetted `backports.zstd` on `3.12–3.13`); wire optional background `urollup` acceleration through `PluginAvailability` and `run_bounded_tool` for multi-core cold backfills and list-price cost estimates |

## System Architecture

The design separates interactive browsing, soft real-time monitoring, and cold archival
indexing into three decoupled planes so heavy work in one plane cannot stall another.

```mermaid
flowchart LR
    subgraph Interactive["Fast Interactive Plane (ms)"]
        FileRoute["/api/file metadata fast path (prefix sniff)"]
        TreeHealth["/api/tree, /api/file, /api/health"]
        ConvRoute["/api/plugin/agents/conversation (bounded cursor)"]
        TailRoute["/api/plugin/log-tail/records (FD follow)"]
        UsageRoute["/api/plugin/agents/usage and catalog (ETag 304)"]
    end

    subgraph Realtime["In-Memory Soft Real-Time Monitor (1-2 s)"]
        WatchMgr["FileWatches and SessionMonitor (O(delta) byte/ordinal state)"]
        EventBus["Shared /api/events SSE bus (coalesced invalidations)"]
    end

    subgraph Persistence["Incremental Persistence & Cold Backfill"]
        WalLedger["Unified SQLite WAL Ledger (LOCAL_SQLITE_POOL)"]
        DeltaWorker["Low-priority Delta Worker (bound_cache_worker)"]
        UrollupBg["Optional Background urollup (PluginAvailability)"]
    end

    FileRoute --> ConvRoute
    WatchMgr --> EventBus
    EventBus --> ConvRoute
    EventBus --> UsageRoute
    WatchMgr --> WalLedger
    DeltaWorker --> WalLedger
    UrollupBg --> WalLedger
    WalLedger --> UsageRoute
    WalLedger --> ConvRoute
```

### 1. Fast Interactive Plane: Non-Blocking `/api/file` and Bounded Reads

Live testing on a 16.7 MiB Antigravity `transcript_full.jsonl` confirmed the main source
of sluggishness when opening a session: `server.py:_api_file_impl` unconditionally calls
`parse_jsonl_file_cached()` on every `.jsonl` file, serializing tens of megabytes of
`events` and `raw_text` (and failing outright past `_JSONL_PARSE_MAX_BYTES`) even though
`agent-log`’s default view is `Session`, which ignores `parsed.events` and fetches
bounded plugin routes instead.

**Core fix (`src/metabrowser/plugin_loader/manifest.py`,
`src/metabrowser/jsonl_view.py`, `src/metabrowser/server.py`,
`src/metabrowser/static/app.js`):**

- Add `accepts_metadata: bool = False` and `local_file: bool = False` to `ViewSpec` in
  `manifest.py` (following #1347’s capability model).
  Mark `agent-log/session` and `log-tail/tail` with `accepts_metadata = true`.
- Add `sniff_jsonl_file_adapter(filepath)` to `jsonl_view.py`, reading at most the first
  bounded prefix (20 non-empty lines within 64 KiB) to detect the adapter and classify
  `kind`.
- In `server.py:_api_file_impl`, when `ext == ".jsonl"` and the caller did not pass
  `?projection=full`, run `sniff_jsonl_file_adapter` and `_classify_with_plugins`. If
  the kind’s default view declares `accepts_metadata = True`, return a lightweight
  metadata envelope (`type: "jsonl"`, `kind`, `views`, `path`, `size`, `mtime`,
  `mtime_hash`, `metadata_only: true`, `summary: {adapter}`) in a few milliseconds
  regardless of file size (10 KiB or 500 MiB).
- When a user switches explicitly to `Log`, `Charts`, or `Raw JSON` on an `agent-log`
  file, the shell requests `/api/file?path=...&projection=full` on demand (or `Log`
  renders from bounded `records`/follow pages so large transcripts stay fast in every
  tab).
- Plain-folder detection (`homes.holds_homes`) remains `O(1)` (`stat` and bounded
  `scandir`), never initializes `METABROWSER_CACHE_DIR`, and never touches SQLite.
- Add scoped ETags (`http_caching.build_scoped_etag`) and `304 Not Modified` handling to
  `catalog`, `sessions`, `session`, `live`, and `usage` routes so unchanged polls cost
  negligible serialization and bandwidth.

### 2. Core Bidirectional Follow Reader and Standalone `log-tail`

Extend #1347’s `line_framing.py` and `follow_file.py` into clean, reusable core
primitives exported via `src/metabrowser/plugin_api.py`:

- **Safe open and generation sampling:** Export `open_regular` (segment-by-segment
  `dir_fd` walk with `O_NOFOLLOW` and `S_ISREG`), `stat_result_generation`, and
  `FollowPage` / `FollowLine` from `plugin_api.py`.
- **Single bidirectional pager:** Support `mode = "recent" | "after" | "before"` in
  `follow_file.py` with one opaque, scope-bound cursor format carrying
  `(scope, incarnation, size, mtime, offset, anchor, skipping_start)`. Both `log-tail`
  and JSONL conversation providers share this single battle-tested reader rather than
  maintaining two divergent byte-paging implementations.
- **Standalone `log-tail` built-in plugin
  (`src/metabrowser/builtin_plugins/log_tail/`):** Registers the `Tail` view
  (`key = "l"`, `local_file = true`, `accepts_metadata = true`) for live plain-text logs
  (`.log`, `.out`, `.err`), `unknown-jsonl`, and `agent-log`. Retains a bounded rolling
  window in the DOM, auto-pauses when scrolled above the bottom or when text is
  selected, and detaches `mb.watchFile` when hidden.

### 3. Unified SQLite WAL Ledger (`LOCAL_SQLITE_POOL`)

Replace both per-session JSON files (`SummaryStore`, which took ~20 s to reload 2,190
warm Claude files per `catalog.py` measurements) and #1347’s raw `sqlite3.connect`
(`usage_index.py`) with **one unified, format-isolated SQLite WAL ledger per served
scope** under `plugin_cache_directory("agents")/<format-id>/ledger.sqlite3`, registered
in `VERSIONED_STORES` (`docs/arch-caching.md`) and accessed exclusively through a narrow
`open_plugin_sqlite` wrapper over `LOCAL_SQLITE_POOL` exported in `plugin_api.py`.

#### Ledger Schema

Five compact tables store metadata, append checkpoints, and response-level
metering—never full transcript bodies:

- **`sources`**:
  `(source_id PK, home_key, agent, rel_path UNIQUE, dev, ino, size, mtime_ns, byte_offset, anchor_256b, schema_ver, status, drift_json)`
  — records incremental append checkpoints so unchanged files cost zero bytes read and
  appended JSONL files seek straight to `byte_offset`.
- **`sessions`**:
  `(home_key, agent, session_id PK, title, parent_id, origin, cwd, git_branch, started_at, ended_at, last_activity, size_bytes, records, replayed_records, turns, status, models_json, source_paths_json, family_versions_json, summarized, updated_pass)`
  with indexes on `(home_key, last_activity DESC)`, `(home_key, parent_id)`,
  `(home_key, status)`, and `(home_key, cwd)`.
- **`usage_facts`**:
  `(source_id, home_key, agent, session_id, response_id, at, model, turn_id, input_tokens, output_tokens, cached_input, cache_write_input, reasoning_output, cost_usd_est, rev_seq)`
  with indexes on `(home_key, at DESC)` and `(home_key, agent, response_id)` for fast
  range queries and cross-session response deduplication.
- **`turn_models`**: `(source_id, turn_id PK, model)` — persists Codex `turn_context`
  model attribution across incremental append resumes.
- **`rate_limits`**: `(home_key, agent, observed_at, limit_type, status, window_json)` —
  records provider rate-limit observations for headroom reporting.

#### Warm Startup and Incremental Indexing Loop

1. **Instant warm paint (< 100 ms target):** The first request opens the WAL ledger
   read-only via `LOCAL_SQLITE_POOL` (zero-side-effect RO matrix) and populates an
   in-memory warm overlay for the active scope, answering `catalog`, `sessions`, and
   `usage` immediately with freshness marked `revalidating`.
2. **Fast stat-delta discovery:**
   - Claude Code, Antigravity, and Gemini CLI compare `(dev, ino, size, mtime_ns)`
     against `sources`. Unchanged files read zero bytes.
     `gemini.py:discover()` becomes stat-only during fast discovery, deferring JSON
     parsing to changed files.
   - Codex queries `state_<N>.sqlite` incrementally
     (`WHERE updated_at_ms > last_seen_ms`) instead of scanning all 30,000 rows on every
     pass.
3. **Incremental append ingestion:** When a plain JSONL file keeps the same
   `(dev, ino)`, grew (`size > prev_size`), and its 256-byte dual-end `anchor_256b`
   matches, the worker seeks to `byte_offset` and parses only the newly appended bytes,
   updating `sessions` and appending new `usage_facts` in one bounded `BEGIN IMMEDIATE`
   transaction.
4. **Priority-tiered worker isolation:** At most two dedicated daemon threads (bound via
   `bound_cache_worker`) run indexing, completely separated from Starlette’s request
   threadpool:
   - **Hot lane:** Active and recently modified sessions (last 24 hours, plain files),
     yielding between bounded byte slices (`time.sleep(0)` plus short cooperative pacing
     while interactive requests are in flight) so CPython’s GIL never stalls
     `/api/file`, `/api/tree`, or `/api/health`.
   - **Cold lane:** Older history and compressed `.jsonl.zst` archives, running only
     after the hot lane is caught up, or delegated to optional background `urollup`.

### 4. In-Memory Session Monitor and Soft Real-Time Push Delivery

To achieve a 1 to 2 second mirror in any browser without opening extra SSE connections
or re-parsing files:

- **In-memory `SessionMonitor` (`agents/monitor.py`):** Tracks active watched sessions,
  their open subagent descendants, and per-home live telemetry tails using small
  in-memory cursor states `(dev, ino, byte_offset, anchor_256b)` (or `last_ordinal` for
  Codex SQLite / `last_message_count` for Gemini CLI).
  - Byte-substring prefiltering (`b'"usage"'`, `b'"token_usage_record"'`,
    `b'"input_tokens"'`) skips > 90% of non-metering JSONL lines in C before
    `json.loads`.
  - Claude liveness replaces `subprocess.run(["ps", ...])` per PID file with in-process
    `_pid_start_time` (matching `cache/local_sqlite.py`), cutting probe time from tens
    of milliseconds of process forks to sub-millisecond.
- **Multiplexed push over `GET /api/events`:** Rather than opening per-view
  `EventSource` streams (which collide with HTTP/1.1’s 6-connection browser limit and
  `LONG_LIVED_PATHS`), add a small host hook
  `publish_plugin_event(app, plugin, topic, payload)` in `plugin_api.py` (riding
  `_EventBus`) alongside `mb.watchFile`.
  - Active views subscribe to compact coalesced change notifications (at most once per
    1.0 to 2.0 s per scope when a cursor or generation actually moved).
  - On notification, the browser issues a bounded delta GET (`?after=<cursor>` for
    Conversation, conditional `If-None-Match` for `usage?range=live` or `live`), keeping
    `metab api` parity exact, reusing `_EventBus` backpressure (`fs.resync_required`),
    and pausing completely when `document.visibilityState !== "visible"` or a subagent
    disclosure is collapsed.
- **Watch multiplexing for large subagent trees:** `FileWatches` caps each tab at
  `FILE_WATCH_MAX_PATHS = 32` (`file_watches.py`). Instead of registering one host file
  watch per expanded subagent panel, the Conversation view registers one scope-level
  monitor subscription for the root session (which tracks the root plus its currently
  expanded child set in `SessionMonitor`) and dispatches delta notifications to mounted
  child branches in memory.
  Collapsing either a child `<details>` or its enclosing `Activity` `<details>`
  immediately drops that child from the monitored set.

## Uniform Provider Contract (`PROVIDERS`)

Extend the `Provider` dataclass in `src/metabrowser/builtin_plugins/agents/providers.py`
with four explicit hooks so `routes.py`, `conversation.py`, `monitor.py`, and `usage.py`
contain zero agent-specific `if/elif` branches:

| Hook | Responsibility |
| --- | --- |
| `direct_file_summary(home, path)` | Fast bounded header summary for a single file before catalog discovery finishes, so clicking a transcript opens immediately even while indexing runs |
| `read_conversation_page(home, session, source, cursor, direction, limit)` | Bounded backward/forward page of normalized conversation items, opening-prompt lookback within one request, and observed child links |
| `extract_usage_delta(home, source_state)` | Incremental response-level token usage observations (and rate-limit observations) from newly appended bytes or changed document state |
| `live_targets(home, now)` | Active sessions and watchable file/DB targets for `SessionMonitor` |

### Per-Provider Implementation Details

| Provider | Conversation Source and Paging | Subagent Discovery and Naming | Usage and Live Delta Strategy |
| --- | --- | --- | --- |
| **Claude Code** | `follow_file.py` bidirectional byte paging on `.jsonl` (and zstd fallback when archived); strips foreign-`sessionId` replays; projects `user`, `assistant` (`text`, `thinking`, `tool_use`), `tool_result`, `system:api_error`, and attachments | Catalog `subagents/agent-*.jsonl` and `.meta.json` `parentAgentId`; cold `toolUseResult.agentId` direct resolution | Incremental byte-offset `assistant.message.usage` keyed by `message.id` (inclusive input, cache read/write, and reasoning); in-process `_pid_start_time` liveness |
| **Codex** | `follow_file.py` bidirectional byte paging on plain `.jsonl` rollout; `thread_history_<N>.sqlite` ordinal paging (`rollout_ordinal < / > ?`) when rollout is `.zst`-compressed (verifying index safety without violating `_sqlite_authorizer`); strips `<environment_context>` / `AGENTS.md` boilerplate; collapses `response_item`/`event_msg` duplicates; distinguishes `interrupted` turns (`turn_aborted`) | `thread_spawn_edges` and `CollabAgentToolCall` / `SubagentActivity` spawn links | Incremental byte-offset `token_usage_record` (`response_id`) and persisted `turn_models` (`turn_context`); `codex.db:active_chat_turns` and top-N `updated_at_ms` liveness; sweep-line turn concurrency from `thread_turns` |
| **Antigravity** | `follow_file.py` bidirectional byte paging on `transcript_full.jsonl` (fallback `transcript.jsonl`); projects `USER_INPUT`, `PLANNER_RESPONSE` (`thinking`, `content`, `tool_calls`, usage), `GENERIC` tool outputs/exit codes, `CHECKPOINT`, `ERROR_MESSAGE`, `SYSTEM_MESSAGE` | `conversation_summaries.db` `parent_conversation_id` / `nesting_depth` and `invoke_subagent` tool calls; subagent titles from `agent_name` and `SYSTEM_MESSAGE` `[Message] ... content=` task prompt (already shipped in `#1340`) | Incremental byte-offset `PLANNER_RESPONSE` and `CHECKPOINT` token counts (`input_tokens`, `output_tokens`, `cache_read_tokens`), never double-counting compact and full transcripts; non-blocking `LOCK_SH \| LOCK_NB` `flock` on `presence/<uuid>.lock` |
| **Gemini CLI** | **Ordinal-paged JSON source** over `tmp/<slug>/chats/session-*.json` (`messages[]`, bounded by `MAX_CHAT_BYTES`): opaque cursor `(scope, generation, message_index)` pages backward/forward cleanly even though Gemini CLI rewrites the whole JSON file per turn; projects `user` prompts, `gemini` replies, `thoughts`, inline `toolCalls` (paired call and result), and errors | None currently (extensible when Gemini CLI adds subagent records) | `(dev, ino, size, mtime_ns)` change check and message-index diff over `messages[].tokens` (`input`, `output`, `cached`); throttle re-parse cadence on live files > 4 MiB to protect GIL |

## User Experience Design

### 1. Conversation View (Default Inside `Session`)

Opening any `agent-log` or `agent-thread` file opens the **Session** view (`key = "e"`),
which presents a compact header (title, agent label, status badge including
`interrupted`, models, active age, duration, turns, size, Parent link, and the
closed-by-default `▸ Children · N` disclosure) above a roving-tabindex tablist switching
between **Conversation** (default) and **Events** (the existing kind-filtered `records`
stream).

- **Turn layout and readability:**
  - Human prompts render right-aligned in inverted-contrast bubbles, clamped to 4 lines
    with an inline `"Read full message"` disclosure for long prompts.
  - Assistant replies render full-width as top-level Markdown turns via a **batched**
    `POST /api/kpress/render` fragment endpoint (sanitized through `inert-html.js` with
    `{ allowImages: false }` so untrusted transcript Markdown cannot trigger external
    network fetches) or, when a message is pure JSON / fenced `json`, via Metabrowser’s
    inline virtualized JSON Tree (`mb.loadStructuredTree()`).
  - Non-prose records (`thinking`, `tool-call`, `tool-result`, `plan`, `task-list`,
    `context`, `metering`, `error`) between messages collapse into a single contiguous
    `Activity (N records)` `<details>` group with the latest compact relative age on the
    right. Prepending or appending pages **merges with adjacent `Activity` groups** so
    boundaries never fragment into stacked partial groups.
- **Rich tool, reasoning, and source inspection:**
  - Paired 1:1 tool call and output records (via provider-namespaced IDs) offer
    `"Go to output"` / `"Go to call"` jump controls that open ancestor disclosures and
    focus the peer.
  - Tool items render structured metadata (`Working directory`, `Status`, `Exit code`,
    `Duration`), formatted command lines (`shlex.join`), folded raw arguments,
    file-change patches, task checklists, and JSON Tree or monospace outputs.
  - Reasoning blocks distinguish `"Reasoning summary"`, `"Reasoning"`, and
    `"Reasoning (no readable content)"`.
  - Attachments show safe metadata-only pills (`image` / `document` and validated
    filename).
  - Every message and activity row provides a `{}` button opening a native `<dialog>`
    with locator metadata, interactive JSON Tree, `"Open source file"`, and
    `"JSON source"` syntax view.
- **Effortless subagent mirroring:**
  - **Header drawer:** Collapsed `▸ Children · N` lists all direct subagents with
    human-readable names (e.g. `research: Audit the agents plugin…`), status, duration,
    and size; clicking either scrolls to the inline spawn anchor or opens the full-pane
    child conversation.
  - **Inline expansion (up to depth 3):** Spawn/subagent rows inside `Activity` carry a
    collapsed `<details>` that lazily mounts the child’s live conversation branch when
    opened and immediately suspends monitoring when collapsed.
  - **Full-pane drill-down:** `"Open conversation"` pushes a full-width frame onto a
    navigation stack with `"Back to parent"` restoring the parent’s exact scroll offset
    and keyboard focus; ancestry checks prevent cycles.
- **Fast opening, smooth scrolling, and bounded DOM:**
  - **Single-RTT opening lookback:** When the newest page ends inside a long
    tool-activity tail, the server scans backward within a single bounded budget
    (replacing #1347’s 24 sequential client HTTP round trips) so the opening response
    arrives with the most recent user prompt visible immediately.
  - **Windowed conversation list:** Retain a bounded active window of rendered turns in
    the DOM (e.g. evicting far-offscreen top pages when scrolling through
    multi-thousand-step sessions while preserving scroll anchors and a lightweight turn
    index) so 16+ MiB transcripts stay smooth at 60 fps.
  - **Smart live follow:** Shared `Live` lightning toggle
    (`mb.filterControls.liveToggle`) auto-scrolls only when already pinned within 4 px
    of the bottom with no active Find or text selection; otherwise shows a compact
    `"Jump to latest (N)"` button.
  - **Find:** Collapsible Find bar searches loaded records (highlighting matches and
    auto-expanding ancestor `<details>`) with a follow-up server-side search parameter
    for very long histories.
  - **Surface retention:** Integrates cleanly with `MetabrowserSurfaceStore`
    (`suspend()`/`resume()`/`dispose()`) from
    [Phase 2 surface retention architecture](../done/plan-2026-12-29-phase2-surface-retention-architecture.md)
    so switching tabs and returning never replays cold fetches or leaks watchers.

### 2. Live Telemetry, Stats Rollups, and Agents Home Overview

Opening an agent home (`~/.claude`, `~/.codex`, `~/.gemini`, `~/.gemini/antigravity`) or
a parent directory (`~`) opens the **Agents** overview:

- **Live Speedometer and Recent Completions Feed** (top collapsible disclosure,
  streaming in independently of full history indexing):
  - Recent 5 completed model requests with per-request input, output, cache, and
    reasoning tooltips.
  - Live bi-directional token plot (`↑` input tokens, `↓` output tokens) alongside
    completed requests per minute, with monotonic ceiling scaling, animated packet
    arrivals, and `5s` / `10s` / `30s` / `1m` bucket control.
  - Deterministic, collision-free **3-arc model palette** built on
    `mb.fileTypes.distributionColor` (cool arc for OpenAI/Codex, warm arc for Claude,
    distinct third arc for Gemini/Antigravity, tint bands encoding compact / standard /
    large tiers).
  - Expandable `Meter sources` disclosure naming sampled files, partial coverage notes,
    and active engine provenance.
- **Historical Stats Rollups (`5m`, `15m`, `60m`, `6h`, `24h`, `7d`, `30d`, `90d`, and
  All-Time):**
  - Response-level deduplicated counts (`revised_responses` surfaced cleanly) and honest
    sub-token denominators (`cached_input`, `cache_write_input`, `reasoning_output`
    showing `N of M reported` rather than coercing missing fields to zero).
  - Stacked requests-by-model timeline, horizontal input-token and output-token charts
    by model/project/origin, Codex peak concurrent turns-in-flight (`turn-activity`),
    and rate-limit headroom when recorded.
  - Shared `Follow model history live` toggle that freezes `now` when paused.
- **Grouped Active and Recent Sessions:**
  - Two-column **Human-started** vs.
    **Automated** grouping for both Live and Recent sessions (with explicit **Origin
    unconfirmed** note when Claude sessions are not yet summarized), whole-row links,
    and `interrupted` status badge.

### 3. Optional `urollup` Acceleration and `zstd` Support

- **Always-available built-in engine:** The Python and `LOCAL_SQLITE_POOL` incremental
  ledger powers all four providers (including Gemini CLI) and 1 to 2 second live
  telemetry with zero external dependencies.
- **Compressed `.jsonl.zst` support:** Add zstd decoding to `ArtifactPath` (`gz_io.py`)
  and `agents/readers.py` using Python `>=3.14` stdlib `compression.zstd` and a vetted
  `backports.zstd` conditional dependency for Python `3.12–3.13` (following
  [SUPPLY-CHAIN-SECURITY.md](../../../../SUPPLY-CHAIN-SECURITY.md)).
- **Background `urollup` acceleration:** Wire `urollup` through `plugin_api.py`’s
  existing `PluginAvailability`, `Remedy`, `run_bounded_tool`, and
  `stream_bounded_tool_lines` helpers, surfaced in `metab doctor` and `catalog.engines`.
  - Never invoked on synchronous HTTP request paths.
    Runs inside `bound_cache_worker` with
    `--no-default-sources --source <authorized-home> --no-progress --format jsonl` to
    accelerate cold multi-core historical backfills (`7d`/`30d`/`90d`/all-time),
    archived `.zst` rollouts, cross-session ownership reconciliation, and list-price
    cost estimates (`pricing` coverage surfaced explicitly).
  - Engine provenance is reported per `(home, measure_family)` (never silently mixing
    engines inside one home’s totals), and CI pins equality between the built-in engine
    and `urollup` against hand-computed synthetic fixtures.
    When `urollup` adds an incremental `--cache-dir` flag, the worker passes
    `plugin_cache_directory("agents") / "urollup"` with no route or UI change.

## Core Platform Additions Required

Keep all core additions minimal, consumer-agnostic, and documented in
[Plugin Authoring](../../../plugin-sdk-reference.md):

1. **`ViewSpec.accepts_metadata` and `ViewSpec.local_file`** (`manifest.py`,
   `jsonl_view.py:sniff_jsonl_file_adapter`, `server.py:_api_file_impl`, `app.js`):
   deferred `/api/file` JSONL parsing so `Session` and `Tail` mount in milliseconds on
   arbitrary file sizes.
2. **Bidirectional FD-safe follow primitives** (`line_framing.py`, `follow_file.py`,
   `filesystem_directory.py:open_regular`, `table_source.py:stat_result_generation`,
   exported in `plugin_api.py`).
3. **Owned local SQLite pool helper** (`open_plugin_sqlite` wrapping `LOCAL_SQLITE_POOL`
   and `DirLock` in `plugin_api.py`, preserving `test_agents_import_boundary.py`), plus
   `ArtifactPath` zstd support in `gz_io.py`.
4. **Coalesced plugin event publishing on `_EventBus`** (`publish_plugin_event` in
   `plugin_api.py`, keeping `/api/events` as the single per-tab SSE connection),
   **batched KPress fragment rendering** (`POST /api/kpress/render` accepting fragment
   batches), `inert-html.js` `{ allowImages: false }` merged cleanly onto current
   `imageFallback` handling, and SDK helpers (`liveToggle`, `mountMarkdownFragment`).
5. **Typed `catalog_incomplete` status handling:** Return HTTP `409` (or preserve typed
   `progress` JSON through the plugin fetch helper) so Conversation and Session progress
   polling always receives structured `progress` counts.

## Phased Delivery Roadmap

Deliver as a sequence of clean, independently reviewable stacked PRs, each passing
`make verify`, `devtools/check_parity.py`, Chrome tests, and CLI goldens before moving
upstack:

### Phase 1: Core Non-Blocking Foundations and Standalone `log-tail`

- [ ] Implement `ViewSpec.accepts_metadata` / `local_file`, `sniff_jsonl_file_adapter`,
  and metadata-only `/api/file` fast path for `agent-log` (deferring full JSONL parse to
  explicit `Log` / `Charts` / `Raw JSON` views).
- [ ] Port and extend `line_framing.py` and `follow_file.py` with bidirectional
  (`recent` / `after` / `before`) FD-safe paging and export them in `plugin_api.py`.
- [ ] Add `open_plugin_sqlite` (`LOCAL_SQLITE_POOL` wrapper), `publish_plugin_event` on
  `_EventBus`, batched `POST /api/kpress/render` fragments, `inert-html.js`
  `{ allowImages: false }`, and SDK `liveToggle` / `mountMarkdownFragment`.
- [ ] Ship the standalone `log-tail` built-in plugin (`Tail` view, `key = "l"`) on SDK
  `0.10` with `cli-api-log-tail` and `cli-ui-log-tail` goldens.

**Done when:** Clicking a 16+ MiB `.jsonl` transcript opens `Session` in under 50 ms
without parsing the full file, arbitrary live logs stream smoothly in `Tail`, and plain
folder browsing is completely unaffected.

### Phase 2: Unified SQLite WAL Ledger and In-Memory Session Monitor

- [ ] Replace `SummaryStore` JSON fan-out with the unified `LOCAL_SQLITE_POOL` WAL
  ledger (`sources`, `sessions`, `usage_facts`, `turn_models`, `rate_limits`),
  registered in `VERSIONED_STORES`, with instant warm-overlay startup and incremental
  byte-offset append ingestion.
- [ ] Make `gemini.py:discover()` stat-only, add Codex incremental `updated_at_ms` delta
  queries, replace Claude `ps` subprocess probes with in-process `_pid_start_time`, add
  `interrupted` status semantics, and add scoped ETags (`304`) to agent routes.
- [ ] Build `agents/monitor.py` (`SessionMonitor`) with priority-tiered background lanes
  (hot active sessions vs.
  cold historical backfill), cooperative GIL yielding, and coalesced `/api/events` push
  invalidations.

**Done when:** Reopening a multi-thousand-session home paints from the warm WAL ledger
in under 100 ms, ongoing appends ingest O(delta) bytes without stalling `/api/health` or
`/api/tree`, and all four providers stream delta updates within 1 to 2 seconds.

### Phase 3: Live Conversation View and Nested Subagent Mirror (All Four Providers)

- [ ] Extend `Provider` (`providers.py`) with `direct_file_summary` and
  `read_conversation_page` across Claude Code, Codex (rollout and
  `_sqlite_authorizer`-safe indexed fallback), Antigravity (`transcript_full.jsonl` and
  subagent prompt titles), and Gemini CLI (ordinal-paged single-document JSON chats).
- [ ] Port and modernize `conversation.py`, `conversation_attachments.py`,
  `conversation-state.js`, `conversation.js`, and `conversation.css` on SDK `0.10`:
  single-RTT server opening-prompt lookback, single-pass JSON serialization, batched
  lazy Markdown and inline JSON Tree, cross-page `Activity` merging, windowed DOM for
  huge sessions, 1:1 tool call↔output navigation, `{}` source dialog, Find, inline
  depth-3 and full-pane subagent navigation with focus/scroll restore, and
  scope-multiplexed watch suspension on collapse.
- [ ] Wire `Session` tablist (`Conversation` default and `Events`),
  `MetabrowserSurfaceStore` retention (`suspend()` / `resume()`), Parity Registry rows,
  `metab api` goldens, browserless JS state-machine goldens, and headless Chrome tests
  in light and dark themes.

**Done when:** Opening any session or nested subagent from Claude Code, Codex,
Antigravity, or Gemini CLI renders a live, responsive chat mirror within 1 to 2 seconds
of new writes, even on 16+ MiB transcripts with 50+ subagents.

### Phase 4: Live Token Speedometer, Stats Rollups, `zstd`, and Optional `urollup`

- [ ] Add `ArtifactPath` zstd decoding (`compression.zstd` on `>=3.14`; vetted
  `backports.zstd` on `3.12–3.13`) and migrate guest SQLite reads to
  `metabrowser.sqlite_readers` subprocess isolation.
- [ ] Extend `usage.py` and `usage_sources.py` to all four providers (Antigravity step
  tokens, Gemini CLI message tokens, Claude and Codex deduplicated responses, and
  rate-limit samples), fed incrementally from `SessionMonitor` and the WAL ledger.
- [ ] Port and modernize `usage-meter.js`, `usage-history.js`, `usage-model.js`,
  `usage-state.js`, `usage-colors.js` (3-arc provider palette), `turn_activity.py`, and
  `home.js` Human/Automated session groups on SDK `0.10` with shape-only loading states
  and `metab api` / DOM / Chrome goldens.
- [ ] Integrate optional background `urollup` acceleration through `PluginAvailability`
  and `run_bounded_tool` for fast multi-core cold backfills and list-price cost
  estimates, verified against hand-computed synthetic fixtures across both engines.

**Done when:** The Agents overview streams live request and token rates within 1 to 2
seconds, historical charts (`5m` to `90d` and all-time) query the WAL ledger cleanly,
and built-in and `urollup` totals match fixture truth.

### Phase 5: Performance, Caching, Navigation, Rendering Polish, and Speedometer Refactoring (`mb-13u0`)

Informed by live testing of Stack `#1341` on a real 165k-file / 2,380-session / 1.59 GB
Antigravity home:

- [x] **WAL ledger bulk query reliability (`mb-vaxl`):** Expose `read_opcodes` on
  `PluginSqliteStore.read()`, eliminate redundant SQL `ORDER BY` temp B-trees and
  non-Codex `turn_models` joins in `ledger.py`, use one `idx_usage_facts_at` scan with a
  measured opcode budget (`BULK_READ_OPCODES`), and surface read failures as
  `history_state = "error"` instead of silently returning `0` responses.
- [x] **Cooperative GIL pacing & instant navigation caching (`mb-dly7`):** Shrink append
  slices to `512 KiB`, yield cooperatively between background slices (keeping core
  routes such as `/api/health` and `/api/tree` responsive on the shared GIL, with wider
  yields while interactive agents routes run and zero yield when `sync=1` callers wait),
  fast-skip warm unchanged files via one bulk checkpoint lookup, switch live tailing in
  `usage_sources.py` to incremental byte-offset appends with 256-byte tail-anchor
  verification, add `suspend()` / `resume()` on `home.js`, and cache bounded per-folder
  snapshots on the client so back/forward navigation paints instantaneously.
- [x] **Above-the-fold progress spinners with measured counts (`mb-rib2`):** Place the
  `agents-progress` status row directly below the `Agents` heading, pass
  `showUnit: true` to `mb.renderIndexProgress` across `home.js`, `session.js`,
  `session-list.js`, and `usage-history.js` (`"1,200 of 2,380 sessions checked"`,
  `"155 of 160 files indexed"`), and publish historical chart snapshots on an adaptive
  time cadence instead of powers of two.
- [x] **Zero-flash Conversation formatting (`mb-b6xc`):** Batch and cache inert KPress
  HTML fragments (`renderFragmentsBatch` in `static/inert-html.js` and
  `mb.renderMarkdownFragments`) before synchronous mounting in `conversation.js` so
  initial and live assistant prose opens formatted on frame 1 without raw-Markdown
  reflow.
- [x] **MenuMeters / Speedometer alignment (`mb-z5rd`):** Extract shared MenuMeters
  conveyor clock, reduced-motion/visibility pause, pixel-snapped glide, idle-hairline,
  and directional `↑`/`↓` rate zero-muting primitives into on-demand
  `static/meter-primitives.js` reused by both the Cloud Status API Speedometer
  (`health-status.js`) and the Agents Token Speedometer (`usage-meter.js`).

#### Phase 5D: Live-Load Session-Open Latency and Steady-State Monitor Elimination (`mb-uoc9`, `mb-3xld`)

Live profiling on a 207k-file / 2,450-session `~/.gemini/antigravity` home showed that
intrinsic session opens take ~94 ms on a quiet server (`file?projection=metadata` +
`agents/session` + `agents/conversation` + `kpress/render`), while live multi-second
stalls came from three stacked bottlenecks: core server event-loop gzip and
`/api/catalog` storms (fixed independently on `main` in
[#1462](https://github.com/jlevy/metabrowser/pull/1462), `mb-wxrb`), background monitor
rescan/cold-scan storms (`mb-uoc9`), and serial KPress IPC / session-open waterfall
(`mb-3xld`):

- [x] **Phase 5D-1 — O(1) hot monitor updates, Antigravity delta discovery, and
  zero-work cold backfill (`mb-uoc9`):**
  - Replace full-home `cat.refresh(0.0, force=True)` calls in `monitor.py` with
    single-session `HomeCatalog.update_session_from_file(path)` updates (with bounded
    re-summary cooldown for multi-MiB active transcripts and O(1) `entry_for` /
    `status_tuple` lookups so steady-state ticks never copy all entries or run
    `merge_drift`).
  - Add indexed `since` delta discovery to `antigravity.discover()` /
    `antigravity.discover_since()` over `conversation_summaries.last_modified_time` (and
    mtime-filtered `brain/` fallback) and preserve parent `child_ids` across incremental
    `_publish_delta` merges in `catalog.py`.
  - Replace `_cold_backfill_home()`’s per-second full-home `lstat` + per-file SQLite
    scan with a `discovery_revision`-keyed `_ColdHomeQueue` built once from
    `ledger.all_source_checkpoints()` (re-queueing partial `more=True` multi-slice files
    and performing zero `lstat` / zero SQLite queries once caught up).
- [x] **Phase 5D-2 — Single-IPC cached KPress fragment batching and parallel session
  open (`mb-3xld`):**
  - Add a bounded content-hashed server-side KPress fragment LRU cache in `server.py`
    and a single-IPC `render_inert_batch` operation in `markdown_projection_worker.py`
    (with per-fragment refusal isolation and non-blocking worker pre-warm on Agents
    routes).
  - Mount `conversation.js` in parallel with `GET /api/plugin/agents/session` in
    `session.js`, revalidate header updates conditionally (`If-None-Match` / throttled),
    and prerender the newest visible prose tail before first paint in `conversation.js`
    while backfilling older off-screen turns immediately after paint.
  - Note: omitting `raw` blobs on `/api/plugin/agents/conversation` and adding an
    on-demand `GET /api/plugin/agents/record` endpoint remains explicitly deferred to
    Phase 6 because `FOLLOW_PAGE_BYTES` already caps loopback page transfer to ~10 ms.

### Phase 6: Desktop Chat UX Parity, Timeline, Events/Latency Rollups, and Health

- [ ] Add turn-level file diffs (through the `diff` plugin), server-side full-transcript
  search, cross-session project-lane Timeline, event-kind and tool latency rollups,
  Configuration (with strict secret masking), and Health drift reporting.
- [ ] Complete the matched Desktop Chat UX Parity walkthrough (`mb-yqoy`, recorded in
  [#1347](https://github.com/jlevy/metabrowser/pull/1347)) across Claude Code, Codex,
  Antigravity, and Gemini CLI; keep interactive write/control actions (sending prompts,
  approvals, stopping agents) strictly out of scope until a separate security and
  provider-connection plan approves them.

## Verification and Performance Gates

Every phase must measure before setting bounds
([Rendering large content](../../../arch-large-content-rendering.md),
[Performance architecture](../../../arch-performance.md)) and record measurements beside
the constants they justify:

- **Non-blocking browsing benchmark:** Under an active cold background index pass over
  multi-gigabyte synthetic homes, verify `/api/health`, `/api/tree`, and ordinary
  `/api/file` p95 latencies stay within normal interactive budgets (no multi-second GIL
  stalls).
- **Soft real-time write-to-paint check:** Controlled synthetic writer for each of the
  four providers measures writer-to-monitor, monitor-to-SSE-push, and SSE-to-DOM-paint
  latency (target <= 2 s p95), verifying zero duplicate records, zero lost appends, and
  zero work while tabs or disclosures are hidden/collapsed.
- **Scale and DOM check:** Synthetic 20 MiB transcript with 60 nested subagents verifies
  first-open `/api/file` metadata response, single-RTT opening lookback, bounded DOM
  node count during scroll, and watch count staying strictly under
  `FILE_WATCH_MAX_PATHS`.
- **Security and boundary tests:** Symlink/FIFO escapes, cross-file cursor reuse,
  untrusted Markdown external image/script blocking (`allowImages: false`), attachment
  path/base64 stripping, hardened guest SQLite authorizer checks, `NaN`/`Infinity`
  rejection, and strict exclusion of `oauth_creds.json` and `daemon/hub_*.json`
  (`csrfToken`).
- **Parity and quality gates:** `make verify`, `devtools/check_parity.py`,
  `tests/test_loading_states.py`, `tests/test_agents_import_boundary.py`, browserless
  Node state-machine goldens, and headless Chrome tests in light and dark themes.

## Open Questions

1. **Windowed DOM retention depth:** What exact turn-count window balances smooth Ctrl+F
   / Find-in-loaded-records against layout cost on 20+ MiB sessions?
   Measure in headless Chrome during Phase 3 before freezing the constant.
2. **Gemini CLI live cadence on very large single-document JSON chats:** Above what file
   size should `SessionMonitor` step down Gemini CLI re-parse frequency (e.g. from 1.5 s
   to 3 s) to protect CPU and GIL headroom?
   Measure on 1 MiB, 8 MiB, and 32 MiB synthetic JSON chats during Phase 2.
3. **Shared cost table when `urollup` is absent:** Should the built-in usage engine
   leave cost `null` unless `urollup` is installed, or ship a small dated static price
   table shared with `urollup`? Decide before Phase 4 ships.
4. **Separate `live-agents` plugin vs.
   keeping inside `agents`:** Keeping Conversation and Usage inside the built-in
   `agents` plugin (while keeping `log-tail` standalone so any log file benefits) avoids
   cross-plugin internal coupling and matches how `manifest.toml` and `PROVIDERS`
   already ship as one unit.
   Confirm before Phase 3.

## References

- [Preserved December 2026 live-agents reference implementation (#1347, do not merge)](https://github.com/jlevy/metabrowser/pull/1347)
- [Operational views of Claude Code, Codex, and Gemini](plan-2026-11-19-agent-operations-views.md)
- [Phase 2 surface retention architecture](../done/plan-2026-12-29-phase2-surface-retention-architecture.md)
- [Cache format isolation and seamless refetch](plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md)
- [Agents plugin architecture](../../architecture/arch-plugin-agents.md)
- [Live delivery, watches, and recovery](../../architecture/arch-live-delivery.md)
- [Storage, caching, schemas, and data flow](../../architecture/arch-storage-and-data-flow.md)
- [Performance architecture](../../../arch-performance.md)
- [Caching architecture](../../../arch-caching.md)
- [Rendering large content](../../../arch-large-content-rendering.md)
- [Plugin Authoring and SDK](../../../plugin-sdk-reference.md)
- [Design System](../../../design-system.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
