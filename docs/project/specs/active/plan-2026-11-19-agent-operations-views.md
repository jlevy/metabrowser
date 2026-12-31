# Plan for Operational Views of Claude Code, Codex, and Gemini

**Date:** 2026-11-19 (revised 2026-12-30)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Phases 1 and 2 shipped (#636, #639, #640, #648, #654, and #655) and were
audited and hardened against current Claude Code (`2.1.358+`) and Codex (`0.180+`)
schemas, filesystem and SQLite boundaries, cache invalidation, and browser state
machines (`mb-xz3w`). The unmerged December 2026 live-sessions stack (#1061–#1091,
tracked under #1064) is superseded by this revision so later phases target current
`main` cleanly. Gemini support (Antigravity `~/.gemini/antigravity` and Gemini CLI
`~/.gemini`) is added as Phase 2B. All remaining phases stay tracked under `mb-elct`.

The initial design was reviewed in #623 and builds on the
[agent home visibility research brief](../../research/research-2026-11-19-agent-home-visibility.md),
which surveys file formats under `~/.claude` and `~/.codex` and recommends an `agents`
plugin built only on the public plugin contract.
Bead `mb-d7q6` tracks the original research.
[Open Questions](#open-questions) lists the remaining design decisions.

## The Owner’s Words

On 2026-11-19, after the research brief:

> Let’s also design from first principles what the operational visibility for Claude
> Code or Codex should be, including what the key things to keep aware of:
> 
> for all of history
> 
> - total number of sessions
> - sizes of sessions (maybe a histogram?)
> - timelines of these sessions (maybe a visual if we know, ordered by timeline and
>   scrollable somehow?)
> - tallies of model usage, token usage, etc.
> - logs to drill down on each and browse
> 
> for very recently active or live
> 
> - sessions
> - current events
> 
> and for all logs, historic and live
> 
> - tallies of all kinds of records, divided by type
> - color coding each type in a consistent design system across pages
> - coloring and showing tool usage rollups
> - performance on each kind of record, including time/latency reports
> 
> anything else? let’s make sure this is designed to give full visibility, and that this
> framework could be used to give a consistent UI for both Claude and Codex.
> There are things that are specific to Claude or Codex.
> We could put those too.

Then:

> we could use urollup as a tool for this and enhance it as needed to do rollups.
> For example, Metabrowser could work normally, but if it has that installed, it would
> have much faster roll-up of usage stats and token stats.

And:

> Let’s think of how to implement this in phases so the basic features all work, and
> then the more detailed stats are supported in phases as we implement them.

## Overview

An operator running coding agents needs to answer six questions at a glance and then
drill down from any answer to the records behind it:

1. **What is running now, and what is it doing?**
2. **What ran, when, where, and for how long?**
3. **What did it consume?** Tokens, by model, project, and day, and rate-limit headroom.
4. **What did it do?** Records by kind, tools by family, files changed, commands run.
5. **What was slow or failed?** Latency by event kind and tool, errors, retries,
   denials.
6. **Can I trust these numbers?** Which sources were read, which were skipped, and which
   record shapes the parsers did not recognize.

This plan designs one set of views that answers them identically for Claude Code, Codex,
and Gemini (Antigravity and Gemini CLI). Each agent is a provider registered in one
`PROVIDERS` table that maps its own files onto one shared model.
The views read only that model.
Agent-specific facts—such as Claude Code’s file history, Codex’s rate-limit windows, or
Antigravity’s brain artifacts—appear as provider sections.
A view shows a section only when the provider supplies it.

The work ships in phases:

- **Phase 1 (shipped):** Log view recognizes Claude Code transcripts and Codex rollouts.
- **Phase 2 (shipped and hardened):** Basic surfaces work end to end: catalog, home
  page, session list, session page, live strip, security/containment hardening, and
  Claude Code `2.1.358+` / Codex `0.180+` schema parity.
- **Phase 2B (shipped):** Refactored provider dispatch onto a `PROVIDERS` registry and
  added first-class Gemini support (Antigravity `~/.gemini/antigravity` and Gemini CLI
  `~/.gemini`).
- **Phases 3A and 3B:** Resumable follow reads (`log-tail`), paged live Conversation
  with nested subagents, cross-session Timeline, and live events tail (detailed
  first-principles architecture in
  [Real-Time Agent Conversations, Subagent Mirroring, and Telemetry](plan-2026-12-30-realtime-agent-conversations-and-telemetry.md);
  preserved December 2026 reference implementation in draft
  [#1347](https://github.com/jlevy/metabrowser/pull/1347)).
- **Phase 4:** Compressed `.zst` reading, usage and ownership ledger on
  `LOCAL_SQLITE_POOL`, Usage page and live meter, and optional `urollup` acceleration.
- **Phase 5:** Event tallies, tool rollups, latency histograms, Errors view, and
  `session-list.js` / `agent-log.js` view modernization.
- **Phase 6:** Children, Changes, Configuration (with secret masking), agent-specific
  provider sections, and Health.

## Goals

- One home page, session list, session page, conversation view, timeline, and statistics
  vocabulary across Claude Code, Codex, and Gemini, so a reader who learns one agent’s
  views can read the others’.
- Every number drills down to the sessions and events it counts, with copied history
  counted once.
- One color per event kind, used everywhere that kind appears: Log badges, tally bars,
  chart series, timeline segments, and live events.
- Live and historic data use the same model, so live views need no special cases.
- Whole history stays fast.
  Cached per-session summaries and versioned local SQLite stores ensure restarts re-read
  only what changed. When `urollup` is installed with incremental cache support, usage
  rollups use it.
- Every route has a `metab api` equivalent and a golden, per the parity rules in
  `AGENTS.md`.
- Every file read and SQLite open enforces strict served-root containment, symlink and
  FIFO rejection, and read-only guest SQLite hardening.

## Non-Goals

- **Acting on an agent:** no stopping sessions, editing settings, approving permissions,
  or sending prompts. The views are read-only.
- **Sending data anywhere.** Everything stays on the machine.
- **Pricing in early phases.** Estimated cost needs a maintained price table, tracked as
  an open question alongside `urollup`.
- **Pi home indexing yet.** Pi keeps its Log adapter until its home directory layout
  warrants a full provider.

## Background

The research brief and the December 2026 end-to-end engineering review establish the
constraints this plan rests on:

- **Format drift is continuous.** Between November and December 2026, Claude Code added
  five transcript record types (`api-request-route` carrying a `credential` field,
  `call-started`, `data-flow-records`, `derived-from`, and `bridge-session`) plus
  compressed subagent transcripts (`agent-*.jsonl.zst`), and Codex added
  `thread_turns.client_turn_id`, PascalCase `event_msg/item_completed` item types
  (`CommandExecution`, `McpToolCall`, `SubAgentActivity`, `Extension`), and
  `functionCallOutput` / `subAgentActivity` / `sleep` history items.
  Mapping tables and drift reporting must stay explicit and easy to update.
- **Compressed rollouts and transcripts need zstd.** Codex compresses most idle rollouts
  with zstd and Claude Code compresses archived transcripts and subagents with zstd.
  `pyproject.toml` supports Python `>=3.12,<4.0`: Python `3.14+` includes
  `compression.zstd` in the standard library, while `3.12` and `3.13` need a vetted
  `backports.zstd` conditional dependency under `SUPPLY-CHAIN-SECURITY.md`.
- **Catalog indexing differs by provider.** Codex keeps indexed catalogs in
  `state_<N>.sqlite` and `thread_history_<N>.sqlite`, Antigravity keeps
  `conversation_summaries.db` beside JSONL logs under
  `brain/<uuid>/.system_generated/logs/`, Claude Code requires walking `projects/`, and
  Gemini CLI stores single-document JSON chats under `tmp/<slug>/chats/session-*.json`.
- **Tokens must be deduplicated.** Claude Code writes one assistant record per content
  block and copies history on resume and fork; Codex has cumulative and per-turn
  counters across rollout segments; Antigravity logs both compact (`transcript.jsonl`)
  and full (`transcript_full.jsonl`) transcripts.
- **Liveness must be verified, never inferred from stale state.** Claude Code leaves
  stale pid files (checked via `ps -o lstart=` match), Codex leaves orphaned
  `inProgress` turns (checked via `active_chat_turns` and recent updates), and
  Antigravity holds POSIX `flock` locks on `presence/<uuid>.lock` while a conversation
  is active.
- **`urollup` readiness.** [`urollup`](https://github.com/jlevy/urollup) (`0.1.0`) is a
  first-party Rust CLI that reconciles copied history and reads zstd across Claude Code,
  Codex, and Antigravity
  (`--agent claude,codex,antigravity --no-default-sources --source <path> --format json`).
  Whole-history scans still take tens of seconds without an incremental `--cache-dir`
  mode, so Metabrowser must not invoke `urollup` on HTTP request paths until either
  `urollup` ships incremental caching or a background worker caches its per-home rollup
  output.

## Design

### The Shared Model

Every provider maps its files onto these entities:

| Entity | Claude Code | Codex | Gemini (Antigravity and Gemini CLI) |
| --- | --- | --- | --- |
| **Home** | `~/.claude` | `~/.codex` | `~/.gemini/antigravity` (Antigravity) and `~/.gemini` (Gemini CLI) |
| **Session** | One transcript (`sessionId`) | One thread (`threads.id`), across its segments | One Antigravity conversation (`conversation_summaries.db` / `brain/<uuid>`) or one Gemini CLI chat (`tmp/<slug>/chats/session-*.json`) |
| **Child session** | Subagent transcript, joined by `agentId` and `toolUseId` | Spawned thread, joined by `thread_spawn_edges` | Antigravity nested conversation (`parent_conversation_id`, `nesting_depth`, `invoke_subagent`) |
| **Turn** | User prompt to the end of the agent’s response | A `thread_turns` row or `turn_context` span | User turn to final assistant response in `transcript_full.jsonl` or `messages[]` |
| **Record** | Transcript JSONL line | Rollout JSONL line or `thread_items` row | Transcript JSONL line (Antigravity) or `messages[]` item (Gemini CLI) |
| **Model request** | Assistant records sharing one `message.id` | Response with its `token_usage_record` | Assistant step with token metadata (`usage` / `tokens`) |
| **Tool call** | `tool_use` and its `tool_result` | Function or command call and its output | Tool invocation and result (`tool_use` / `tool_result` or `toolCalls[]`) |

A session carries the same fields across all providers:

- **Identity:** agent, session id, title, parent session, and children.
- **Origin:** human, scheduled, subagent, automatic review, or automation.
- **Place:** project (the working directory or primary workspace URI) and git branch,
  where recorded.
- **Time:** start, end, active time, and waiting time.
- **Size:** bytes on disk, records, turns, and model requests.
- **Models used**, and **status:** running, finished, failed, or unknown.

Waiting time is the gap between the end of a turn and the next prompt.
It is shown apart from active time so an overnight session does not look slow.

### Events and Kinds

The unit every tally, color, and latency report counts is an **event**, not a raw
record. One raw record can yield several events.
A Claude Code assistant record yields one per content block, plus a `metering` event
when it carries `usage`. A Codex `thread_items` row yields one.
An Antigravity transcript record yields one per block or tool action.

Each provider maps every event to exactly one kind through an ordered mapping table: the
first rule matching the raw type, subtype, and content-block type wins.
The provider keeps the raw type for drill-down.

| Kind | Meaning | Claude Code examples | Codex examples | Gemini examples |
| --- | --- | --- | --- | --- |
| `prompt` | Input from the user, a schedule, or a queue | `user` text, `queue-operation` | `user_message`, user `response_item` | `user` message / prompt record |
| `text` | The agent’s visible output | `assistant` text block | `agent_message`, `agentMessage` | `assistant` / `gemini` text block |
| `thinking` | Reasoning | `thinking` block | `reasoning`, `Reasoning` | `thinking` / `thoughts` block |
| `tool-call` | A tool invoked, including subagent spawn or edit | `tool_use` block | `function_call`, `exec_command_begin`, `fileChange` | `tool_use`, `toolCalls[]` |
| `tool-result` | A tool’s output | `tool_result` block | `function_call_output`, `CommandExecution`, `functionCallOutput` | `tool_result`, tool response |
| `metering` | Token, request, or rate-limit accounting | `usage`, `cost-state`, `api-request*` | `token_count`, `token_usage_record`, `raw_response_completed` | token usage metadata |
| `control` | Permission, hook, and approval events | `permissionDecision`, hook attachments | approvals, sandbox decisions | approval and policy events |
| `context` | Session setup, titles, state, and compaction | `system` init, `compact_boundary`, `custom-title`, `call-started`, `data-flow-records`, `derived-from`, `bridge-session`, `worktree-state` | `session_meta`, `turn_context`, `world_state`, `SubAgentActivity`, `additional_tools`, `sleep` | session metadata, workspace context, brain artifacts |
| `error` | A failure | `api_error`, error stubs | `error_json`, `turn_aborted`, error events | tool or model errors |
| `unknown` | An event no rule matches | any new type | any new type | any new type |

Subagent spawns and file changes are tool calls.
Their tool family (`subagent` or `edit`) and provider sections set them apart so they
never count twice. Claude Code `call-started` records classify as `context` (not
`tool-call`) so they do not double-count `assistant/tool_use` calls, and
`api-request-route` records render only their provider name—never their `credential`
field.

Each provider’s mapping table is a value in code.
Goldens (`tests/golden/agents-mapping-*.txt`, checked by
`tests/test_agents_mapping_golden.py`) pin every mapping table and tool-family table.
`unknown` is never silently dropped; it feeds the drift report under
[Trust and Health](#trust-and-health).

Tools are grouped by family: shell, read, edit, search, web, MCP (as
`mcp:<server>.<tool>`), subagent, and other.

### One Color System

Color carries one meaning on these pages: the event kind, or the tool family where tools
are rolled up.

- The `agents` plugin’s stylesheet defines `--agent-kind-<kind>-bg` and `-text` for
  badges, and `-fill` for chart series, tally bars, and timeline segments, and
  `--agent-tool-<family>-*` the same way.
  They live in the plugin, not the shell, built from the shell’s palette tokens.
- `tests/test_agent_kind_palette.py` pins contrast (`>= 4.5:1` in both themes), hue
  stability across themes, minimum perceptual fill distance across kinds and tool
  families, and exact agreement between `charts.py` and `agent-log.js` (including
  `usage` and `rate_limit`).
- The agent and origin are shown as labels and icons, never as color, so combined
  multi-provider views read identically to single-provider views.
- Status (`running`, `failed`) uses the shell’s `--status-*` and `--badge-*` tokens.

### Latency

Each measure is defined once.
Where providers’ records cannot support the same definition, the difference is named and
labeled.

| Measure | From | To | Notes |
| --- | --- | --- | --- |
| **Event latency by kind** | Previous event in the session | This event, counted under this event’s kind | From timestamps; gaps before `prompt` are waiting time, not latency |
| **Model latency** | Triggering prompt or tool result | First event of response | Time to first block, plus recorded time to first token where written |
| **Model request duration** | Triggering prompt or tool result | Last event of response | Inferred, or recorded where written |
| **Tool latency** | Tool call | Matching tool result by call id | Includes human approval wait unless split out; uses recorded command duration where present |
| **Turn duration** | Prompt | End of turn | Recorded in `thread_turns` (Codex) or inferred from timestamps |
| **Waiting time** | End of turn | Next prompt | Kept apart from active time |

Distributions are stored as fixed log-spaced histograms with exact count, sum, minimum,
and maximum. Merging is exact across any group (day, project, model, kind, or tool),
giving exact means and maxima and percentiles accurate within one bucket.

### Copied History and Ownership

Agents copy history on resume, fork, segment rotation, or dual compact/full logging:

- **Replays marked in the file:** the provider marks an event as a replay when the
  record’s provenance names another session (for example, another `sessionId` in a
  Claude Code main transcript, with subagents exempt).
  Antigravity reads `transcript_full.jsonl` when present and falls back to
  `transcript.jsonl`, never double-counting both files for one conversation.
- **Requests copied without a mark:** resolved at query time via the Phase 4 ownership
  table in a versioned local SQLite store (`LOCAL_SQLITE_POOL` + `VERSIONED_STORES`).
  Each request identity (`message.id`, response id) has one owner—named by provenance,
  or the earliest created session—so aggregates sum each request once and re-resolve
  automatically as sessions arrive or are pruned.
- **Events:** event tallies exclude events marked as replays; the Session view shows
  replayed events apart.
- **Parents and children:** a parent’s total including children adds each child’s owned
  requests once.

### Drill-Down

Every number links to what it counts:

- An aggregate cell opens the `sessions` route with that filter.
- Summaries keep bounded locators (session id plus line/item locator) for every error
  and for the slowest events of each kind and tool.
- The `records` route streams one session’s normalized events filtered by kind, tool, or
  locator, allowing slowest-instance links to open the Log at that event.

### Architecture Prerequisites on Current `main`

Every phase built from this point forward targets `main`’s current architecture rather
than pre-`v0.17` contracts:

1. **Provider registry dispatch (`PROVIDERS`).** Replace binary `agent == "claude"`
   checks in `homes.py`, `store.py`, `catalog.py`, `routes.py`, and browser views with a
   uniform provider protocol (`agent`, `label`, `is_home`, `nested_dir`, `discover`,
   `summarize`, `stream`, `live`, `family_versions`). Adding Antigravity or Gemini CLI
   then touches one registry entry instead of eight call sites.
2. **Containment and guest SQLite isolation.** `homes.py:is_within` and
   `readers.py:open_regular` enforce served-root containment, symlink rejection, and
   non-blocking FIFO rejection across discovery, summarization, streaming, and liveness.
   `readers.py:open_readonly` hardens in-process guest SQLite reads (pre-open `os.lstat`
   symlink and sidecar checks, rejecting non-empty rollback `-journal` files,
   `query_only`, `trusted_schema=OFF`, `cell_size_check=ON`, read-only authorizer,
   per-step opcode and deadline progress guard, and `PRAGMA table_list` base-table
   verification). As a structural follow-up (`mb-e01x`), migrating guest SQLite reads for
   Codex and Antigravity onto `metabrowser.sqlite_readers` moves POSIX lock probing
   (`SHM_DMS_BYTE`) into an isolated reader subprocess, matching
   [caching architecture](../../../arch-caching.md) and closing copied/crashed WAL-index
   edge cases completely.
3. **Owned SQLite persistence via `LOCAL_SQLITE_POOL` and `VERSIONED_STORES`.** Phase
   4’s usage history and ownership ledger must open through
   `metabrowser.cache.local_sqlite` and register in `VERSIONED_STORES` per
   [caching architecture](../../../arch-caching.md), never through ad-hoc
   `sqlite3.connect` calls.
4. **SDK `0.10` UI and design-system gates.** Every new or updated browser view must
   meet:
   - `PLUGIN_SDK_VERSION = "0.10"` (structured `mb.renderIndexProgress` payloads);
   - `tests/test_loading_states.py` (shape-only pending states, zero visible loading
     prose);
   - `mb.mountInfiniteScrollSentinel` (no manual “Load more” / “Load earlier” buttons);
   - automatic live updates without withheld-update offer buttons;
   - `MetabrowserSurfaceStore` retention discipline (`dispose` / opt-in `retainable`
     `suspend` and `resume`);
   - square color swatches (`--radius-swatch`), optical monospace scales, and
     `mb.fileTypes.distributionColor` for charts;
   - strict `tsconfig.json` coverage (no additions to the legacy JS allowlist, and
     moving `agent-log.js` onto strict checking in Phase 5).
5. **Optional CLI tool integration (`urollup`).** Export optional-tool status helpers
   from `metabrowser.plugin_api` (following the `code-analysis` / `fdu`
   `PluginAvailability` pattern) so `agents` can integrate `urollup` without violating
   `tests/test_agents_import_boundary.py`.

### Superseding the December 2026 Live-Sessions Stack (#1061–#1091)

The 10-PR stack under #1064 (#1061–#1091) branched before `v0.17.0` and diverged from
`main` across SDK `0.8` -> `0.10`, shape-only loading gates, auto-scroll pagination,
automatic live updates, `MetabrowserSurfaceStore`, `LOCAL_SQLITE_POOL`, companion-rail
layout (#1085 contradicts `main`’s rail layout directly), and the `metab api` CLI
redesign. Rebasing 93 commits across 10 layers would rewrite every UI view, stylesheet,
cache layer, and golden while carrying obsolete layout changes.

Instead, that stack is superseded and replaced by smaller, focused PRs built directly on
`main`:

- **Salvage selectively (clean, self-contained backend and pure state logic):**
  - `line_framing.py`, `follow_file.py`, and regular-file read guards (Phase 3A);
  - `conversation.py`, `conversation_attachments.py`, `turn_activity.py`, and
    `conversation-state.js` (Phase 3B);
  - `usage.py`, `usage_sources.py`, `usage_history.py`, `usage-model.js`,
    `usage-state.js`, and `usage-colors.js` ported to `mb.fileTypes.distributionColor`
    (Phase 4).
- **Do not carry forward (superseded by `main`):**
  - `plan-2026-12-04-view-widths.md` and #1085 (contradicts `main`’s companion rails and
    `.view-header-topic`);
  - SDK `0.8` views with visible loading text (`tail-view.js`, `conversation.js`,
    `usage-meter.js`, `usage-history.js`, `turn-activity.js`) and manual “Load more”
    buttons—rebuild cleanly on SDK `0.10` and `mountInfiniteScrollSentinel`;
  - raw SQLite `usage_index.py`—replace with `LOCAL_SQLITE_POOL` and `VERSIONED_STORES`;
  - pre-`metab api` CLI golden transcripts.

### Surfaces

Each surface is a view of the `agents` plugin backed by a data-hook route reachable
through `metab api`. No surface registers a new URL address space:
[Plugin System](../../architecture/arch-plugin-system.md#registration-surfaces-not-built)
and the [object data model plan](plan-2026-11-14-object-data-model-and-views.md) place
new pages on `folder` and file kinds.

- **Folder views (Agents home and Session list):** offered on any folder that is or
  directly holds a Claude Code (`.claude`), Codex (`.codex`), or Gemini (`.gemini` /
  `.gemini/antigravity`) home, with Agents home as the default.
- **Session file views:** Claude Code transcripts, plain Codex rollouts, Antigravity
  `transcript*.jsonl` logs, and Gemini CLI `session-*.json` files open with Session,
  Log, Charts, and Raw views (with Conversation added in Phase 3B). Compressed
  `.jsonl.zst` files open through `agent-thread` until Phase 4 adds zstd decompression
  directly.
- **Agents home:** totals (sessions, running now, disk size; later tokens and events),
  live strip of active sessions, sessions per day, log-spaced size histogram, recent
  sessions, and later usage, event-kind, and tool panels.
- **Session list:** sortable, filterable table (agent, origin, project, model, status,
  date window), hiding Codex automatic reviews by default, migrating onto shared table
  and infinite-scroll primitives in Phase 5.
- **Session page:** header (identity, origin, project, branch, times, turns, records,
  size, models, status, parent/children) and tabs: Log, Conversation (Phase 3B), Stats
  (Phase 5), Children and Changes (Phase 6), Raw, and declared provider sections.
- **Timeline (Phase 3B):** horizontal time axis, one lane per project, nested child
  bars, visible-window virtualization, zoom from hours to months, and Chrome-measured
  rendering technique per
  [rendering large content](../../../arch-large-content-rendering.md).
- **Live events (Phase 3B):** merged following tail across running sessions via `live`
  cursor polling, pause/filter, and drill-down into any session.
- **Usage (Phase 4):** live token meter and historical usage by day, model, project,
  origin, and agent, separating input, output, cache read, and cache creation, plus
  Codex rate-limit headroom.
- **Records, tools, and errors (Phase 5):** two-level event tallies, tool family
  rollups, latency percentiles with slowest-instance links, and grouped error reports.
- **Configuration and health (Phase 6):** read-only settings, hooks, MCP servers,
  skills, and schedules with known secret fields masked (`oauth_creds.json`,
  `daemon/hub_*.json` `csrfToken`, tokens, API keys), plus the Health and drift page.

### Agent-Specific Sections

A provider declares which sections it supplies, and a view shows only declared sections:

- **Claude Code:** file-history diffs, hook outcomes and permission decisions,
  `cost-state`, workflow runs and scheduled tasks, and project memory files.
- **Codex:** rate-limit windows, reasoning effort / approval / sandbox policy,
  `guardian_review` origin, goals and automations, thread attachments (PRs and
  worktrees), and `logs_*` warnings.
- **Gemini (Antigravity and Gemini CLI):** Antigravity brain artifacts (plans,
  walkthroughs, media, browser evidence), nested subagent trees (`nesting_depth`),
  presence lock state, and Gemini CLI `projects.json` / `settings.json` context (with
  `oauth_creds.json` and `daemon/hub_*.json` credentials strictly excluded/masked).

### Trust and Health

A Health page, and a line on the home page, report:

- Every source read and every source skipped (compressed, over limit, symlink outside
  home, unreadable).
- Counts of `unknown` events and unexpected or missing SQLite columns, by raw type and
  table, so upstream format drift surfaces immediately.
- Catalog progress, cache state, and freshness per measure family.
- Which engine produced each measure family (built-in Python engine or `urollup` with
  version).

### Engines and the Catalog

Each provider exposes four operations through the `PROVIDERS` registry:

- **Discover** the sessions in a home.
- **Summarize** one session into a summary.
- **Stream** a session’s normalized events.
- **Report live state**, verified against live processes, active turns, or file locks.

A summary is split into **measure families**, each with its own schema version:

- **Session:** identity, origin, place, time, size, models, status, and children.
- **Usage:** per-request rows under the ownership rule and rate-limit samples.
- **Events:** two-level tallies, tool rollups, latency histograms, locators, and errors.
- **Drift:** unknown types, schema drift, and read errors.

**The catalog** stores each session’s summary in an owner-only plugin cache directory
(`plugin_cache_directory("agents")`), keyed by source file stats, subagent sidecar
stats, fast-pass lineage and metadata (`parent_id`, `child_ids`, `title`, `origin`,
`models`), store update times, and family versions.

- **Fast pass:** cheap stat/edge walk or indexed SQLite read, bounded by duty factor.
- **Summary pass:** background single-flight worker, newest sessions first, bounded by
  byte budget per pass.
- **Incremental updates:** startup or file changes re-read only sessions whose key
  changed.
- **Built-in engine:** pure Python inside `agents`, always available.
- **`urollup` optional engine:** detected via `PluginAvailability` (`plugin_api`
  optional-tool helpers) once `urollup` exposes an incremental `--cache-dir` mode (or
  backed by a worker-cached rollup).
  Engines are never mixed within a family; synthetic homes carry hand-computed expected
  usage so both engines match the fixture’s truth, never each other.

### SDK Additions

Each addition lands in the commit that first uses it:

| Addition | Status / First needed by |
| --- | --- |
| Registry-driven adapter detection, `plugin_api` bounded reads, plugin cache directory, conditional folder views, binary path-claimed kinds | Shipped in Phase 2 |
| Read zstd through `ArtifactPath` (`compression.zstd` / `backports.zstd`) | Phase 4, compressed Codex and Claude transcripts |
| Export optional-tool status helpers (`PluginAvailability` / tool environment) in `plugin_api` | Phase 4, optional `urollup` integration without breaking `test_agents_import_boundary.py` |
| Expose guest SQLite reader helper in `plugin_api` (backed by `metabrowser.sqlite_readers`) | Follow-up hardening (`mb-e01x`) for Codex and Antigravity SQLite isolation |
| Expose owned local SQLite pool and `VERSIONED_STORES` registration in `plugin_api` | Phase 4, usage history and ownership ledger without violating `test_agents_import_boundary.py` |

### Routes and Parity

| Route | Returns | Phase |
| --- | --- | --- |
| `catalog` | Homes, totals, size-histogram buckets, progress, freshness, cache, drift, and engines | 2 (shipped) |
| `sessions` | Filtered, sorted session rows and facets | 2 (shipped) |
| `session` | One session’s summary, parent/children, drift, and provider sections | 2 (shipped) |
| `records` | One session’s normalized events, by kind, tool, or locator | 2 (shipped) |
| `live` | Running sessions; from Phase 3B, also events since a cursor | 2 (shipped) / 3B |
| `conversation` | Paged live conversation turns and nested subagent previews | 3B |
| `timeline` | Sessions and turns in a time window | 3B |
| `usage` | Token tallies, live meter, and historical usage for a filter and grouping | 4 |
| `stats` | Event tallies, tool rollups, and latency for a filter and grouping | 5 |
| `errors` | Errors grouped by class, with locators | 5 |
| `changes` | One session’s file changes, with diffs | 6 |
| `config` | Configuration, with secrets masked | 6 |
| `health` | Sources, skips, drift, and engines | 6 |

Every route ships with a `metab api` golden over the synthetic homes, a row in the
[Parity Registry](../../architecture/arch-parity-registry.md), and an entry in
[the views, models, and routes map](../../architecture/arch-views-models-routes.md).
Browser-owned state machines (session list, poller, conversation, timeline zoom/scroll,
live tail follow/pause) run browserlessly against production JavaScript with golden
sessions; only canvas/SVG geometry, chart paint, and scroll anchoring are paint-only
exemptions with focused Chrome tests.

## Implementation Plan

Every phase is usable on its own and lands as focused, reviewable pull requests on
`main`. User-visible phases carry a fragment in `changelog.d/`.

### Phase 1: Recognize Every Log (Shipped)

- [x] Recognize Claude Code session transcripts by record shape beyond the first 20
  lines.
- [x] Add `codex-rollout` adapter for plain `.jsonl` rollouts.
- [x] Classify `codex` and `codex-rollout` logs as `agent-log`.

### Phase 2: Basic Views and Security / Schema Hardening (Shipped)

- [x] Land Phase 2 SDK additions, `agents` plugin package, and import-boundary test.
- [x] Move the five log adapters and `agent-log` views into `agents`.
- [x] Define shared model, event kinds, mapping tables, and goldens
  (`agents-mapping-*`).
- [x] Add unified kind and tool-family color tokens and `test_agent_kind_palette.py`.
- [x] Build background catalog worker, owner-only disk cache, routes, and basic views
  (home, session list, session page, live strip) with synthetic-home goldens and Chrome
  tests.
- [x] **Hardening and schema parity (`mb-xz3w`):**
  - Enforce served-root containment and non-symlink/non-FIFO opens across `homes.py`,
    `readers.py`, `claude.py`, `codex.py`, and `routes.py` (blocking external
    `threads.rollout_path`, symlinked nested homes/stores, symlinked SQLite sidecars,
    and symlinked `home_of` stop escape).
  - Harden `readers.py:open_readonly` (`query_only`, `trusted_schema=OFF`,
    `cell_size_check=ON`, read-only authorizer, opcode/deadline progress guard, and
    `sqlite_master` base-table check rejecting attacker views and virtual tables).
  - Close Claude Code `2.1.358+` and Codex `0.180+` drift (`api-request-route` without
    credential leak, `call-started`, `data-flow-records`, `derived-from`,
    `bridge-session`, `worktree-state`, subagent `.jsonl.zst`, `client_turn_id`,
    PascalCase `event_msg/item_completed` rules and tool attribution,
    `functionCallOutput`/`subAgentActivity`/`sleep`, `usage`/`rate_limit` chart
    palette).
  - Fix cache key invalidation on lineage/sidecar changes, `_publish` duplicate-id
    precedence, `live()` single-flight and explicit-`now` isolation, `records` skipping
    live probes, parser null/type guards and `uuid` timestamp bug, `charts.py` cache
    locking and root reset, and JS prototype-key safety, null count display, empty-page
    offset clamping, abort handling, and visibility-aware polling.

### Phase 2B: Gemini Support (Antigravity and Gemini CLI) (Shipped)

- [x] Refactor `homes.py`, `store.py`, `catalog.py`, `routes.py`, and views from binary
  `claude`/`codex` branching onto a `PROVIDERS` registry (`providers.py`).
- [x] Add `AntigravityLogParser` and `ANTIGRAVITY_RULES` (with mapping goldens for
  Antigravity and Gemini CLI) so
  `brain/<uuid>/.system_generated/logs/transcript_full.jsonl` and `transcript.jsonl`
  classify as `agent-log` instead of `unknown`.
- [x] Add the Antigravity provider (`~/.gemini/antigravity`): read
  `conversation_summaries.db` (hardened read-only) for fast discovery, parent/child
  nesting (`parent_conversation_id`, `nesting_depth`), and workspace URIs; read
  `transcript_full.jsonl` (falling back to `transcript.jsonl`) for summaries and
  streaming; check `presence/<uuid>.lock` via non-blocking shared `flock` probe for
  liveness.
- [x] Add Gemini CLI home discovery (`~/.gemini`): discover single-document JSON chats
  under `tmp/<slug>/chats/session-*.json`, classify them as `agent-thread`, tolerate
  dangling symlinks safely inside the home root, and exclude `oauth_creds.json` and
  Antigravity `daemon/hub_*.json` (`csrfToken`).
- [x] Extend `tests/agents_synthetic_home.py` with synthetic `.gemini` / Antigravity
  fixtures and add `metab api` goldens and Parity Registry rows.

**Done when:** serving `~`, `~/.gemini`, or `~/.gemini/antigravity` surfaces Gemini and
Antigravity sessions alongside Claude Code and Codex in one unified home, session list,
session view, and live strip.

### Phase 3A: Resumable Follow Reads and `log-tail`

- [ ] Salvage bounded framing and follow-read logic (`line_framing.py`,
  `follow_file.py`) into clean core/plugin modules with strict regular-file and
  containment checks.
- [ ] Build the `log-tail` view on SDK `0.10`: automatic live updates by construction,
  shape-only pending states (`tests/test_loading_states.py`), and
  `mountInfiniteScrollSentinel` for older history.
- [ ] Add `metab api` goldens and browserless follow-state session tests.

**Done when:** active plain-text and JSONL logs follow live appends smoothly without
re-parsing the whole file or leaking loading prose.

### Phase 3B: Live Conversation, Timeline, and Live Events

- [ ] Salvage `conversation.py`, `conversation_attachments.py`, `turn_activity.py`, and
  `conversation-state.js` onto SDK `0.10` (`mountInfiniteScrollSentinel`,
  `MetabrowserSurfaceStore` retention, no visible loading text) with nested subagent
  transcript disclosure across Claude Code, Codex, and Antigravity.
- [ ] Measure Timeline rendering in Chrome, set technique and bounds from the
  measurement, and build the project-lane Timeline with nested children.
- [ ] Add cursor-based incremental events to the `live` route and build the merged Live
  Events tail.
- [ ] Add `conversation`, `timeline`, and `live` cursor goldens plus browserless
  state-machine sessions.

**Done when:** operators can read live paged conversations with nested subagents, scroll
all history as a timeline, and watch one merged tail of running sessions.

### Phase 4: Usage, Tokens, `zstd`, and Optional `urollup`

- [ ] Add zstd support to `ArtifactPath` and `agents/readers.py` using stdlib
  `compression.zstd` on Python `>=3.14` and vetted `backports.zstd` on `<3.14` (per
  `SUPPLY-CHAIN-SECURITY.md`).
- [ ] Build the per-request usage family and cross-session ownership ledger backed by
  `LOCAL_SQLITE_POOL` and `VERSIONED_STORES` (`docs/arch-caching.md`).
- [ ] Salvage `usage.py`, `usage_sources.py`, `usage-model.js`, and `usage-state.js` to
  build the Usage page, home usage panel, live token meter, and Codex rate-limit
  headroom on SDK `0.10` and `mb.fileTypes.distributionColor`.
- [ ] Export optional-tool status helpers in `metabrowser.plugin_api` and wire `urollup`
  through `PluginAvailability` and `metab doctor` once `urollup` ships an incremental
  `--cache-dir` mode (or a worker-cached rollup), with CI equality tests against
  hand-computed synthetic fixtures.
- [ ] Migrate `agents` guest SQLite reads (`readers.py:open_readonly`) onto
  `metabrowser.sqlite_readers` for full subprocess lock/WAL-index isolation.
- [ ] Add `usage` goldens.

**Done when:** deduplicated token usage by model, project, origin, and day matches
hand-computed fixture totals across Claude Code, Codex (including `.zst` rollouts), and
Antigravity, with or without `urollup`.

### Phase 5: Events, Tools, Latency, Errors, and View Modernization

- [ ] Add the events family: two-level tallies, tool rollups, log-spaced latency
  histograms, turn spans, and bounded locators.
- [ ] Add per-turn breakdown to the Timeline.
- [ ] Build the session Stats tab, Records and Tools page, and Errors page.
- [ ] Modernize `session-list.js` onto Metabrowser’s shared table and infinite-scroll
  primitives and move `agent-log.js` under strict `tsconfig.json` checking.
- [ ] Add `stats` and `errors` goldens.

**Done when:** every event kind and tool has counts, error rates, and latency
percentiles with direct drill-down to slowest instances, and all `agents` JS modules sit
under strict type checking.

### Phase 6: Agent-Specific Depth, Configuration, and Health

- [ ] Add Children and Changes tabs (diff rendering through the `diff` plugin).
- [ ] Add declared provider sections for Claude Code, Codex, and Gemini/Antigravity.
- [ ] Build the Configuration page with strict secret masking (`oauth_creds.json`,
  `daemon/hub_*.json` `csrfToken`, tokens, API keys).
- [ ] Build the Health page and drift report.
- [ ] Add `changes`, `config`, and `health` goldens.

**Done when:** every operator question has a dedicated view and Health accounts for
every discovered, skipped, and drifted source.

## Testing Strategy

- **Synthetic homes:** `tests/agents_synthetic_home.py` builds synthetic `~/.claude`,
  `~/.codex`, and (in Phase 2B) `~/.gemini` / `~/.gemini/antigravity` homes from pinned
  schemas. Real homes hold private data and are never fixtures.
- **Security and boundary tests:** symlink escapes, external SQLite `rollout_path`,
  non-regular files/FIFOs, symlinked SQLite sidecars, attacker views/virtual tables,
  prototype-key event kinds (`toString`, `constructor`), and credential redaction
  (`api-request-route`, `oauth_creds.json`, `csrfToken`).
- **Hand-computed expectations** for session summaries, usage deduplication, and
  tallies, written from fixture construction.
- **Goldens:** `metab api` goldens for every route and mapping goldens for every
  provider’s rule table.
- **Engine equality:** built-in Python and `urollup` engines both match hand-computed
  synthetic totals.
- **Browserless state machines** for list state, polling, conversation, timeline, and
  live tail; focused Chrome tests for paint-only behaviors and measurements.
- **Design checks:** `test_agent_kind_palette.py`, `test_loading_states.py`, and shared
  design-vocabulary checks across light and dark themes.

## Open Questions

1. **Served root (decided 2026-11-19):** Each home is served on its own, and the
   combined home shows when the served folder holds multiple homes (`.claude`, `.codex`,
   `.gemini`).
2. **zstd (blocks Phase 4):** Proposed default uses stdlib `compression.zstd` on Python
   `>=3.14` and vets `backports.zstd` on Python `<3.14` under
   `SUPPLY-CHAIN-SECURITY.md`, preserving the `>=3.12` floor in `pyproject.toml`.
3. **Cost:** Show estimated cost from a price table, and if so, share `urollup`’s table?
4. **`urollup` incremental mode and floor:** Which `urollup` release adds `--cache-dir`
   incremental mode, and should `metab doctor` offer installing it via `uv tool install`
   when absent?
5. **Default filters:** Keep Codex automatic reviews hidden by default; should Claude
   Code and Antigravity subagents also default to hidden in the flat session list and
   appear nested under their parents instead?
6. **Retention:** Should Health report subagent and archive disk usage only, or link to
   agent-specific cleanup docs?

## References

- [Agent home visibility research brief](../../research/research-2026-11-19-agent-home-visibility.md)
- [Plugin Authoring](../../../plugin-sdk-reference.md)
- [Caching Architecture](../../../arch-caching.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Rendering large content](../../../arch-large-content-rendering.md)
- [Command-line dependencies and doctor plan](../done/plan-2026-11-18-cli-dependencies-and-doctor.md)
- [Design System](../../../design-system.md)
- [Object data model plan](plan-2026-11-14-object-data-model-and-views.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
