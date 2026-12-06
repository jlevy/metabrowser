# Feature: Live Agent Usage and Conversations

**Date:** 2026-12-03

**Author:** Codex, for owner review

**Status:** Native implementation in review on
[stack #1064](https://github.com/jlevy/metabrowser/pull/1091). The integrated draft has
single-file Tail, the Agents meter and historical charts, and paged Conversation.
Folder-wide following, provider qualification, and complete historical analysis remain
open.

## Overview

An operator with several coding agents running should be able to see how many model
responses just completed, where the tokens went, and what an individual agent is doing.
Add a built-in Metabrowser plugin, proposed name `live-agents`, with two independently
addressable views. **Usage** opens on an agent home or a folder containing agent homes.
**Conversation** opens on a session file or on a catalog session with indexed history.
A usage bar leads to the sessions and responses that contributed to it.
A message or tool result opens its source record.
Both views work against saved sessions as well as live writers.

The existing `agents` plugin supplies identity, discovery and normalized provider facts.
A separate `log-tail` plugin supplies the file and folder Tail views for plain text and
JSONL. Metabrowser supplies file observation and resumable reads to both.
A user can open a server log with Tail without enabling either agent plugin.

Opening a recognized Claude or Codex home is the primary entry point.
Its existing Agents and Sessions views provide nearby links to Usage for the same folder
and Conversation for the chosen session.
Users can move from a chart or recent session to a source record and return with their
place and filters intact.
Navigating the directory and opening files continue to work through the normal
Metabrowser shell.

## Goals

- Show metered responses, input and output in the last minute across the selected
  sources, with per-model history, historical totals, coverage and source drill-down.
- Make a complete conversation readable while it grows, including recorded intermediate
  work, child sessions and original records.
  Preserve the reader’s place.
- Let the chooser, full session catalog, usage filters, timeline and conversation agree
  on the identity, scope and activity of a session.
- Make new records visible with a measured append-to-paint delay, bounded resource use,
  and recoverable progress when a writer rotates a file or a reader falls behind.
- Give terminal users the same records, aggregates, ordering and coverage.
  Support external plugins through declared, versioned interfaces.

## Non-Goals

Agent control, prompt submission, approval actions and editing agent settings belong to
the agent client. Reconstructing unrecorded reasoning, exact provider-side token
streaming, and authoritative account billing require sources beyond a transcript.
The first release covers Claude Code and Codex operational views.
Existing Gemini and Pi log inspection remains available.
Provider instrumentation, pricing feeds and remote archive services are separate
decisions.

## Background

The November operations plan defines the session catalog, event taxonomy, ownership of
copied history and CLI parity.
Its later usage, records, latency and timeline families are design work.
The native checkout already ships the folder views, file views, routes, bounded readers,
read-only history access, private summary cache and drift reporting in
`src/metabrowser/builtin_plugins/agents/`. Its `Event` holds a locator and a clipped
summary. The `records` route pages by ordinal, replays its prefix and eventually reaches
a scan ceiling. A compressed Codex thread can display indexed items when its history
database is available.
Usage and exact raw records require the rollout that contains them.
[Agent operations plan](plan-2026-11-19-agent-operations-views.md) ·
[Agent-home source survey](../../research/research-2026-11-19-agent-home-visibility.md)

The December local spike established the interaction model with real Codex files.
Its long ranges opened a bounded sample of up to 48 rollouts.
In a separate short Codex observation, 14 usage records reached a local reader a median
137 ms after their producer timestamp.
The measurement includes polling and excludes browser paint.
The records arrived in bursts, usually at response boundaries.
A quiet recent Claude sample supplied historical joins between request starts and usage,
but no live writes during that observation.
These results motivate separate provider-cadence, file-delivery and paint measurements.
The spike’s Node server, private asset imports, desktop path discovery and short history
window require native implementations.

## Design

### Ownership and Delivery

| Owner | Keep or build here | Consumers and boundary |
| --- | --- | --- |
| Metabrowser host | Inventory changes, safe content reads, file-generation sampling, subscription lifecycle, bounded recent/range reads and opaque resumable cursors. CLI uses the same reader. | Public SDK plus route/model parity. No agent home, metering, turn or tool semantics. |
| `log-tail` plugin | Lazy file/folder Tail, follow controls, source-labelled merged rows, bounded text display, generic JSONL inspection, source navigation and shared log-row mounting. | Structured plugin owns Tree. Agents, unknown JSONL and Event Log can consume explicit presentation exports. Tail has no dependency on Agents. |
| Existing `agents` plugin | `homes.py`, catalog workers and cache, providers, session/child identity, existing adapters, taxonomy, drift and normalized record, turn and usage families. | Publish typed, versioned data-hook responses and declared narrow exports. Both existing operations views and the new plugin consume them. |
| `live-agents` plugin | Usage and Conversation registrations, chooser integration, query state, presentation, inter-view links, scope and follow controls. | Requires Agents and any renderer it actually mounts, including Markdown and Structured. It uses Log Tail’s generic row or follow controls through its declared exports. |
| Markdown, Structured and shell design system | Inert KPress rendering of message fragments, virtualized JSON/YAML Tree, native dates, disclosures, tooltips, chart wrapper and keyboard controls. | Add missing fragment or component exports at their owner, with lifecycle tests and SDK documentation. |
| Downstream workflow plugins | Interpret their own workflow artifacts, extra schemas and process identifiers. | May open a session or mount Tail through public capabilities. No downstream dependency in the host or the agent plugins. |

The existing host has one page event stream, `GET /api/events`, and registered file
watches. `mb.watchFile(path, {generation, onChange, onState})` bridges reading and
registering, coalesces invalidations, releases watches for hidden pages and registers
again after reconnect.
The separate JSONL `/api/stream` uses a complete-line byte offset, polls a single file
and closes on rotation or a size limit.
Core should extract its line framing into a seekable reader and attach the new follow
consumer to existing file generations.
A content cursor belongs to a source generation.
An event bus ID identifies a delivery notification.
Keep both in traces and test recovery independently.
[Live delivery](../../architecture/arch-live-delivery.md) ·
[Plugin SDK](../../../plugin-sdk-reference.md#browser-sdk)

### Existing Surfaces and Migration

The implementation in review keeps the overview and its meter in `agents`, the sortable
catalog in Sessions, and Conversation in Session.
The standalone `log-tail` plugin contributes Tail to eligible files.
The proposed separate Usage registration, cross-view links, and `live-agents` package
boundary listed below remain design work.
Preserve the existing entry points as those capabilities are added.
Keep file navigation, bookmarked view IDs and CLI query semantics through the
transition. Change built-in consumers together when removing internal code.
Introduce a compatibility wrapper only when a released external consumer requires one.

| Current registration or consumer | Disposition | What the reader sees and what changes in code |
| --- | --- | --- |
| `folder/agents` (Agents, default on a recognized home), `catalog`, `live` | Keep and rework | Retain summary, recent sessions, counts, progress and Running now. Link to Usage in the same scope and Conversation for one session. Replace recurring catalog/live page polls with catalog invalidation plus an explicit freshness fallback for liveness probes. |
| `folder/agent-sessions` (Sessions), `sessions` | Keep and extend | Full sortable, paged catalog. Extend its filters and status evidence and reuse its query in the chooser. Preserve the existing automatic-review filter as visible state. |
| `agent-log/session`, `agent-thread/session` (Session, defaults), `session` | Keep | Identity, family links, facts and diagnostics. Add Conversation for supported providers. Exports outside a catalog still open in the existing Log fallback and can gain Conversation when detected file content suffices. |
| `agent-log/log`, `agent-thread/log`, `records` | Rework internals | Keep event-kind inspection, filtering, replay labels and source locators. The thread Log keeps its indexed source label. Introduce seekable paging for new clients, then migrate the event list and retain unknown events. |
| `agent-log/charts`, `charts` | Keep | Single-file charts remain available. Usage starts with a session preset from this view. Cross-session usage numbers come from the ledger. |
| `agent-log/raw` (Raw JSON) | Keep and rework | Show stored JSON through Structured, share the exact-record drill-down and page backward. A compressed thread gets access to original records only when its decoded rollout is readable. A database-only item opens as a database item. |
| `agents/index.js:loadLogRenderers`, unknown JSONL `log/raw`, Event Log `raw`, shell live append | Deprecate generic rendering in Agents | Move generic raw/row mounting to Log Tail and migrate imports together. Keep the agent-specific event labels and tool palette in Agents, and Event Log’s own timeline, latency, kinds and errors. |
| `text/source`, structured Tree, ordinary folder Overview | Keep | Explicit Tail is an additional view on eligible text/JSONL and folder scopes. Rewritten JSON/YAML refreshes the existing Structured view by generation. An arriving write preserves the reader’s current tab. |

The source manifest separately matches Claude, Codex exec, Codex rollout, Gemini and Pi
for `agent-log`, and names a binary `agent-thread` kind for compressed rollouts.
Add a view eligibility check that uses the classified adapter, source address space, and
available capabilities already carried by the file or session model.
Extend the host registry if needed.
The existing text-prefix `offer` runs only on text envelopes, which excludes both JSONL
logs and binary threads.
Pin the view list through `metab --api` for Claude, both Codex file forms, unsupported
Gemini and Pi logs, and Git pins.
Keep expensive module imports, styles, discovery and archive reads out of folder offer
checks. Git pins can display a historical projection from the pinned content with follow
unavailable. An unrecognized format opens its existing Source or Log view.
[Agents manifest](../../../../src/metabrowser/builtin_plugins/agents/manifest.toml)

### Follow Contract

A proposed host read takes a served subject, root-relative source selector, direction
(recent, before or after a cursor) and limits.
It returns an ordered frame of records with source, generation, encoding/framing, stable
record locators, continuation cursors, end-of-range flags and any gap.
A bounded initial suffix and its end cursor come from one open generation.
Register the watch with that generation, consume changes after the committed cursor, and
catch up immediately if registration sees a newer generation.
A generation includes mutable file state.
Append reconciliation must establish continuity of the same file incarnation and
committed boundary even when its size or mtime changes.

- Emit complete newline-delimited records once.
  Buffer partial UTF-8 and split lines up to measured limits.
  If a record exceeds a bound, advance to a verified boundary with an explicit omission,
  size and source locator.
  A malformed completed JSONL line remains a readable raw row.
  Preserve original bytes or expose a bounded byte reader for exact source.
- Serialize reads per source, advance only by acknowledged complete records, and
  coalesce writes while a read is in flight.
  Share reads for identical source ranges.
  Bound queued bytes, descriptors, active sources, historical decoding and browser work.
  Admit sources fairly during bursts.
  Report deferred sources and observation gaps.
  Present folder records in arrival order while preserving order within a source.
- Follow the named file through rename/create.
  Drain an accessible old descriptor, mark the boundary and reopen through the host
  safe-path resolver. Detect truncation, replacement, fixed-size rewrite and regrowth
  past the old offset using an incarnation plus validated boundary evidence.
  When continuity cannot be established, send a reset or identified gap.
  A missing path may reappear.
  Rewritten JSON/YAML produces a replacement snapshot.
- Track per-source progress in a bounded multi-source cursor or a scoped token that
  references it. Reconnect or restore a hidden view by reconciling every active source.
  An expired token yields a bounded authoritative snapshot and a visible discontinuity.
  Existing overflow and stale-watcher signals reach the view.
  Cancel pending reads, timers, registrations and draws on disposal.
- For broad home scopes the server indexes active candidates and multiplexes coalesced
  projection invalidations so clients can observe a broad scope within a bounded watch
  count. Expose watch mode, last observation, unresolved gaps, source counts and deferred
  admissions in the connection popover.
  Show a quiet source, disconnected observer, active turn and idle session as separate
  facts.

Keep hot append work proportional to newly read bytes and affected groups.
Resume with a bounded checkpoint if a reader restarts mid-turn.
A reclassification or historical backfill invalidates just the affected range and
aggregate keys. Proposed data-hook families `usage`, `turns` and `record` sit under
`/api/plugin/agents/`. The first two accept the same source scope, time bounds and
filters as their views.
`record` takes a validated locator and exposes original data when available.
Return the used bounds, schema/projection version, completeness and continuation on
every applicable response.
Keep hot recent reads separate from queued cold backfill.

For terminal following, give a single text file a pipeable raw stream, and give merged
sources an optional JSONL envelope with identity, sequence and boundary events.
Support recent lines or bytes, start at end, retry on absence, folder include/exclude
filters and orderly broken-pipe handling.
Choose the final CLI spelling against `--present`, `--view` and `--api`. Publish a route
or model golden for every functional operation, including failure and resume.

### Usage Ledger and Speedometer

Commit one revisionable usage fact per provider model response.
Carry agent harness, provider, model ID, account ID or configured label with provenance,
source root, project, worktree, session, parent, turn, response identity, source
locator, producer time, observation time and measurement method.
Store nullable token subclasses and provider-specific fields.
A configured source label identifies that scope.
It becomes an account grouping only through an explicit mapping.
Keep unclassified values visible.
Keep source roots separate even when session IDs or aliases collide.
Allow an operator to select multiple agent homes under the served root through the same
scope model in the browser and CLI. Include sibling homes for the same harness.
Resolve and authorize each root independently, and address sessions by home, agent, and
session ID so their links remain unambiguous.
Use canonical ownership across proven copies, forks and resumed segments within an
identity domain. When evidence conflicts, retain the alternatives and expose the
ambiguity.

| Source | Measurement rule |
| --- | --- |
| Codex rollout | Count a primary metered response once by its recorded response ID. Attribute model from matched turn context, looking up older segments if the bounded initial read missed it. Treat mirrored `token_count` and cumulative totals as reconciliation signals. For older formats use supported positive deltas only across a proven continuous counter and label inferred counts. Clock regressions, resets or missing history create explicit uncertainty. |
| Claude transcript | Group usage-bearing content blocks by message ID, correlate `requestRef` with observed `api-request.id`, and deduplicate repeated blocks and copied history. Distinguish started requests, metered responses, observed terminal failures and unresolved starts. Expire unresolved starts to unknown, with coverage. |
| Input/output detail | Codex input already includes cached input. Claude input totals combine uncached input, cache reads and cache creation. Treat reasoning/thinking as a subset of output when supplied. Report missing fields and denominators. Totals must conserve known parts and keep unclassified remainder visible. |
| Corrected or overlapping sources | Upsert by stable identity with revision and evidence priority. Retract the old contribution before applying its replacement. Multiple records of one response, duplicate history imports and replays leave aggregate totals invariant. Prescribe deterministic tie handling and flag conflicts for inspection. |

Show the Token speedometer in the default Agents overview when Metabrowser opens a Codex
or Claude Code home.
It starts with the live window defined by `DEFAULT_LIVE_BUCKET` in `usage-model.js` and
`LIVE_INTERVALS` in `usage.py` across the homes in scope, with separate rates for
completed requests, input tokens and output tokens.
Use the same query for historical Usage and per-session analysis.
Show per-response segments in clock-aligned bars and label each plot’s bar duration and
vertical range. Slide in the new slot before revealing its observed response segments.
Reveal new segments in the current slot as they arrive.
Honor reduced motion.
Place the neutral completed-request plot above the two token directions on one shared
time grid. Keep all three per-minute readings on the right.
Use slightly narrower bars for output while keeping their full time slots and
independent scale.
Use the initial ceilings in `usage-model.js`. A lane grows its ceiling
by steps when a bar exceeds it, then retains that ceiling for the life of the view.
The horizontal input and output charts keep a ceiling for each selected time range and
reserve a labeled row for each model.
Hover retains the bars’ geometry and darkens their own colors.
Keep hover details to facts about the active bar, including its exact interval and
counts. Anchor the shared tooltip outside the plot and account for viewport edges in the
shared positioner. Draw the cache and reasoning breakdown separately.
Place the input/output diagram in the same strip as the latest model and token counts,
using the lanes’ colors and direction.
It represents usage reported on completion.
A live clock ages observations out of the trailing window without waiting for a new
write.

Use the same native single-select segmented range control on the speedometer and session
activity, with the supported periods for each surface.
Allow native fitting and wrapping in a narrow pane.
Model history starts at `DEFAULT_HISTORY_RANGE` in `usage-state.js`. Changing the
history range or live bar interval names the requested selection in a progress message
while the existing charts stay in place.
The speedometer stays live while the overview is visible.
The Model history Live button holds the history clock and its session-activity plot, and
indexing can finish for that held window.
Label historical totals and bucket widths explicitly.
With archive coverage, add All history and a date interval to the historical controls.
Bound the bucket count for either selection and keep each bucket linked to the records
that contributed to it.
Present provider/model stacks and subtotals, and allow grouping and filtering by
account, provider, model, project, worktree, session and optionally descendants.
“Other” drills down to the member groups.
A selection in a chart opens the filtered catalog and matching records for that period.
Use one query/reducer for all of these, including the per-session preset and CLI. Record
time places facts in historical buckets.
Ingestion time explains a late arrival.
Expose range coverage even when some sources have zero observations.

Persist only the private derived index necessary for repeated queries, using the
existing home-scoped cache location and permissions.
Transactionally checkpoint source incarnations, parser/family versions, request
ownership, turn locators, covered time intervals and failed/skipped sources.
Resume interrupted backfill and replace a rewritten or removed source’s contributions
atomically. Build compact rollups over owned facts and use bounded cold reads to verify
individual rows. Bound cache size, support inspect/clear/rebuild and prune obsolete
generations. A cache write failure leaves bounded recent views usable with degraded
coverage.

Discover archived sessions and compressed rollouts explicitly, including the older
single-document Codex rollouts and untyped JSONL described in the format survey.
Give each known format a discovery and decoding fixture.
Recover readable messages and report unavailable metering when the source lacks usage
evidence.
Decode zstd incrementally with bounded decoded bytes, expansion ratio, time and
concurrency. For deep paging measure sparse checkpoints or a private rebuildable seek
index. Read-only SQLite history is a labelled fallback for events and turn activity.
Report discovered/read/failed/deferred sources, covered interval or known gaps, and
earliest metered event.
A range with partial coverage is a lower bound only when the known facts justify one.
Restore or removal of an archive triggers ownership reconciliation.
Optional `urollup` acceleration must match the reference reducer, report its version and
coverage, and leave native reads available.
A monetary estimate requires explicit rate-table version, effective date, currency,
billable category and coverage.
Expose recorded cost separately from an estimate and leave unsupported costs
unavailable.

### Conversation and Session Navigation

Use the session catalog for both the full list and the searchable quick chooser.
Open a home, one session, or one session with its descendants through a stable,
shareable subject and view selection.
Give indexed sessions without a rollout a home-qualified Conversation address.
Open it from the same chooser and use the database source identity when drilling into an
item. Sort and filter active and historical sessions by agent, provider, account, model,
project, worktree, origin, last activity and status.
Each chooser row identifies checkout type and path, title, model and native relative
age. Reveal full values on focus or hover.
The connection popover lists which files feed the current scope and when each last
supplied a record. A restored link or Back navigation restores the selected session,
range, record anchor and scope.

The initial Conversation page paints its recent records immediately.
When a file tail lacks a prompt, the client follows the earlier cursor within the
opening budget in `conversation-state.js` to find recent prompt context.
Load earlier continues from the same cursor.
The same pure reducer consumes historical and appended observations.
Distinguish a human prompt from developer or runtime instructions, display visible
assistant prose as inert Markdown, and group ordered intermediate work between messages.
Show tool name/command, captured status and duration when present.
Match arguments and result by call ID. Ongoing commands update their existing row.
Unpaired records remain individually inspectable.
A clarification or follow-up during execution retains its recorded position.
Keep compacted/replayed history visibly attributable and group recognized duplicate
message representations once.
Preserve recorded reasoning summaries or thinking content that the source makes
readable.

Use a short preview with an explicit expansion for long prompts.
Put the braces source action after the final line where it fits.
Place timestamps for messages, boundaries and nested agent actions on the same right
edge. Use the conversation scroll area for expanded groups.
Each item can open its original record in the shared structured Tree or JSON Source.
Reveal large payloads on demand.
Include the raw records behind a many-to-one row.
Keep opaque or unrecognized records in Raw.
Preserve both the presentation and source location when switching between Conversation
and Raw.

Resolve child transcripts through explicit parent/spawn identities.
Expand children in context on demand with their own cursor, omit a copied parent prefix
only when evidence identifies it, and indicate missing, denied or archived children.
Detect repeated edges and cycles and bound nesting.
Allow opening a child as the main session.
Recursive usage scopes deduplicate responses shared across the family.

Follow stays stable while new messages arrive.
Scrollback, selection or explicit pause anchors the first visible item, preserves open
rows and reports the count since that anchor.
Jump to latest resumes following.
Short viewports retain the range control, session chooser and readable messages.
A session activity disclosure shows turn starts from hours through months.
Filter multi-session lanes by project and expand them to turns.
Label turn counts separately from usage, drill to a time/record, and render only visible
lanes and buckets.

#### Native Subagent Slice

Conversation is an on-demand presentation within the Agents Session view.
The existing Events presentation remains available for record-kind filtering.
Conversation uses `agents/conversation` for the selected file or a provider, home and
session ID, so an indexed-only child has the same transcript as a child with a rollout.

An explicit spawn or agent-return record places a collapsed child at that point in the
parent. The Subagents list provides access when the spawn is outside the loaded page or
there is only catalog evidence.
Opening one of those children as a conversation gives it the full pane.
Back restores the parent’s reading position and focus.
Each expanded child owns its own page and follow cursor.
Collapsing a child or its enclosing Activity stops the child’s requests and watch
(`mb-370z`). Reopening resumes the retained window and cursor.

The API reports which source it read and carries byte or index locators for the original
records displayed in the shared JSON Tree.
It reports missing history and source rewrites explicitly.
The first slice uses the provider’s recorded observations and verifies rollout follow,
indexed paging and nested reads separately.
Assistant messages use the shared inert Markdown fragment renderer.
Family usage aggregation and provider-specific task grouping remain in the broader plan.

### Native Design System

Build additions at the shared component owner.
Before adding a variant, inventory the existing shell, KPress and plugin components and
name the gap using the proposed view.
Extend the closest primitive with a documented size, state or layout when existing
variants fall short.
Publish its keyboard, focus, theme, reduced-motion and disposal behavior together with
visual examples. Exercise the extension in both its existing surface and Live Agents.
Plugin CSS owns composition and data visualization layout.
The shared design system owns typography, controls, status surfaces and disclosures.

| Surface | Native implementation and verification |
| --- | --- |
| Chrome, chooser and tabs | Use existing page/section headers, `.tab-bar`, `.tab-btn`, `filterControls`, the shell keyboard and focus contract, host status badges, two-line Agents rows and navigation-age styles. Keep a compact picker on the session title and one accessible table for the full list. |
| Messages and raw content | Markdown plugin exposes a sanitized KPress **fragment** surface for message bodies, with `chrome-prose` sans role and native headings, code, lists and tables. Structured owns tree virtualization, keyboard controls, JSON syntax and tally annotations. Source owns exact text and monospace presentation. |
| Disclosures, dates and source actions | Give the shell compact-control and document-size disclosure variants. Let Tree retain its own geometry. Use the registry chevron rotating right to down, native 24 px icon buttons, `mb.formatAge`, `mb.formatTimestamp` and one local-time tooltip. Promote missing tooltip mounting/disposal at its owner. |
| Weights and scales | At the standard theme scale verify document prose and work headings at 15 px regular, ages and source text at 12 px, body facts at 14 px, chooser rows at 13 px and chart micro labels at 10 px. Use native tokens so reader scale and theme changes propagate. Keep bold for native title/label roles. |
| Charts and density | Use `mb.chart` and the native chart palette, numeric and tooltip formatters. Requests, Input and Output use the Meter section-heading role. Present narrow tooltips vertically with one detail per line. Preserve event-kind and tool-family colors on rows and status semantics on badges. Each lane and series has a text label. Provide screen-reader values, keyboard activation, reduced motion, light/dark and short/narrow layouts. |

Render the waveform and LIVE label as one standalone toggle, with one hit target, stable
visible and accessible labels, and a clear pressed styling.
The off state remains actionable.
Reserve the disabled appearance and semantics for an unavailable action.
Reuse the shared standalone toggle style and show connectivity independently.
Use the native downward caret on actual menus.
Test both segmented controls at widths that force fitting or wrapping.
Let the Usage section size to its contents.
When a narrow or short pane overflows, the page scrolls past the section in regular
document flow. The meter has no inner scroll area and does not auto-scroll its header
when the range changes.

Export missing reusable primitives alongside design-system examples and public SDK
typing. Replace the spike’s Markdown worker, vendored selectors, copied CSS, locally
extracted date/tooltip logic, ad hoc SSE and local archive scanning with the owners
above. Reuse its meter and turn fixtures as behavioral evidence after removing local
identifiers. A plain folder should fetch the plugin registration stub only.
[Design system](../../../design-system.md#the-agents-views) ·
[Browser loading tiers](../../architecture/arch-browser-shell.md#asset-loading-tiers)

### Privacy and Trust

Authorize every source, reopen, seek and child expansion within the current served
subject. Use existing root and symlink checks, read-only SQLite access and archive
budgets. Expose root-relative source locators.
A reported working directory is display metadata and grants no filesystem access.
Read account identity from approved, nonsecret provenance or explicit local mappings.
Do not inspect credential files for labels.
Treat transcript text, tool output, JSON and links as untrusted.
Use inert rendering and the host’s remote-resource policy to suppress active content and
automatic external fetches.
Bound previews and keep exact content behind a deliberate source action within the same
authorization scope.
Telemetry records counts, timings and reason codes.
Exclude message bodies, file contents, account identifiers and full local paths from
diagnostics and test evidence.

## Implementation Plan

### Delivery and Beads

The November Operations plan records the merged baseline.
The December draft stack adds the capabilities below.
An earlier integrated build passed lint, unit, CLI golden, Chrome, and formal stack
integration checks. All ten layers have since been rebased onto the green main revision
that contains the release-evidence link correction.
Bead `mb-ea6m` tracks fresh hosted qualification.
The individual guides and the complete stack guide are on the draft pull requests.
Beads `mb-0vpi` and `mb-jfzc` track the remaining layer reviews and review publication.
[Integrated CI](https://github.com/jlevy/metabrowser/actions/runs/47468682639) ·
[Complete stack guide](https://github.com/jlevy/metabrowser/pull/1091) ·
[Shared layout and delivery](plan-2026-12-04-view-widths.md#implementation-plan)

| Area | Implementation in the draft stack | Outstanding beads |
| --- | --- | --- |
| Native delivery and shared controls | The Agents plugin owns the meter and Conversation. Its date labels and disclosures use shared primitives. Tail, Agents, and SQLite use the shared Live control. [Plan #1061](https://github.com/jlevy/metabrowser/pull/1061), [foundation #1062](https://github.com/jlevy/metabrowser/pull/1062), [controls #1071](https://github.com/jlevy/metabrowser/pull/1071) | Integration and public follow boundary `mb-tmfs`, date and disclosure coverage `mb-3vlx`, shared Live control delivery `mb-ssqo` |
| Following and Tail | Generation-aware bounded recent and resumed reads, file watches, and native Tail for local text and JSONL. [Foundation #1062](https://github.com/jlevy/metabrowser/pull/1062), [Tail #1063](https://github.com/jlevy/metabrowser/pull/1063) | Backward reads and multi-source recovery `mb-5x0c`, Tail qualification and remaining shared rendering `mb-216i` and `mb-cso0`, folder sources `mb-cugj`, deferred ordinary JSONL projection `mb-df5u`, performance comparison `mb-2r23` |
| Live meter and history | Claude and Codex observations feed the default home meter with model colors, coverage and source details, historical backfill, and aggregate Codex turn activity. Startup, Conversation navigation, and the five-request feed are in the top layer. [Meter #1073](https://github.com/jlevy/metabrowser/pull/1073), [history #1074](https://github.com/jlevy/metabrowser/pull/1074), [scales #1090](https://github.com/jlevy/metabrowser/pull/1090), [overview #1091](https://github.com/jlevy/metabrowser/pull/1091) | Scope and attribution through the ledger `mb-46et`, per-session and catalog history lanes `mb-8z0x`, account and provider grouping `mb-fubh`, full catalog coverage `mb-50mb` |
| Conversation | Session opens Conversation first. It pages supported records, follows writes, expands recorded children, renders supported Markdown, and opens available originals in Tree and JSON Source. [Conversation #1071](https://github.com/jlevy/metabrowser/pull/1071), [overview #1091](https://github.com/jlevy/metabrowser/pull/1091) | Child feature and remaining qualification `mb-r41a` and `mb-cchl`, Claude lineage and teams `mb-rqu7`, complete archive and structured-record pagination `mb-txl1` |
| Release qualification | Synthetic Claude and Codex fixtures, CLI parity, wide and narrow Chrome runs, and local Codex dashboard checks cover the implemented paths. [Integrated CI](https://github.com/jlevy/metabrowser/actions/runs/47468682639) | Controlled end-to-end qualification for both providers `mb-27v6`, full-stack review `mb-0vpi`, review publication `mb-jfzc`, stack requalification `mb-ea6m`, local Git fixture timeouts `mb-4y3q` |

The earlier prototype and Claude spike beads are `mb-4i3h` and `mb-ff79`. The native
stack now supplies the shared Claude and Codex meter.
The native gaps are tracked in the table.
Conversation fragments use the shared bounded Markdown renderer with the source locator
as their context. Indexed and large plain sources can display formatted replies through
the same renderer. Bead `mb-4pu9` tracks this change.
Conversation mounts visible replies first and publishes formatted content in a single
update. It retains mounted replies across tab switches (`mb-o3up`). Replies that consist
of a JSON object or array use the shared expandable Tree and keep the original log
record in JSON Source (`mb-tutm`). Conversation prose uses the shared sans-serif role.
The meter shows requests per minute to one decimal place and token rates as whole
numbers (`mb-6n00`).

Conversation uses the file viewer’s Tree for JSON tool inputs, outputs, and replies,
including replies consisting of a JSON code fence.
The shared Tree owns the chevron rotation, and JSON Source retains the original record
(`mb-xk1z`). Session starts the bounded Conversation read and its assets while it reads
the header. It consumes a successful opening page once.
Browser timing records the transcript read separately from the paint (`mb-pq00`). One
local rollout trace showed the generic file response was 4.7 MB, followed by a 141 KB
bounded Conversation response.
The generic file projection happens before Session and is tracked in `mb-m9uk`.

The catalog cache keys reused summaries on discovered family links, so a Claude sidecar
or new child can update Conversation without an append to the parent transcript
(`mb-gh12`). Before discovery finishes, an explicit child result can resolve its
same-bundle transcript directly (`mb-tu0f`). Opening the child keeps that exact path
even if catalog discovery later chooses another bundle with the same ID. The catalog
still owns the family tree.
Bead `mb-uz8s` records the initial reconciliation.
The tracker retains the complete issue lists, including closed design and spike reviews,
under the three linked specs:

```sh
tbd list --all --spec plan-2026-12-03-live-agent-sessions.md
tbd list --all --spec plan-2026-11-19-agent-operations-views.md
tbd list --all --spec plan-2026-12-04-view-widths.md
```

### Phase 1. Shared File Following and Tail

- [x] Implement generation-aware recent and resumed reads, a disposable SDK observer,
  and scoped CLI parity and recovery tests (`mb-5x0c`).
- [x] Implement lazy `log-tail` for a single text or JSONL file.
  It loads a bounded recent window and resumes appends (`mb-216i`).
- [ ] Qualify the Tail layer for release and finish bounded backward reads and
  multi-source recovery (`mb-5x0c`, `mb-216i`).
- [ ] Follow bounded selected folder sources and refresh rewritten structured files
  through their own renderer (`mb-cugj`, `mb-cso0`).
- [ ] Move the shared generic row and raw renderer and update its known consumers.
  Release when current logs, downstream extension fixtures and plain-folder load costs
  pass, and tail parity is measured (`mb-cso0`, `mb-2r23`).

### Phase 2. Native Usage and Conversation on Recent Data

The Agents overview uses the Usage route to show the live meter and model history.
The live meter samples recent plain JSONL sources in scope, reports which files it read,
and marks incomplete coverage.
During Codex catalog discovery, the live meter samples a bounded set of recent sources
through the same scoped reader and marks the first result as partial (`mb-2idw`).
Measure first populated meter readings separately from the shell, active roster, history
charts, and completion of the background catalog.
Token axes and recent requests show grouped whole counts.
Token rates round only at display time (`mb-0esg`). Model history backfills separately
and can read supported compressed rollouts.
Conversation can show indexed thread items when a readable rollout is absent, with
source limitations labeled.
Metered responses are timed at completion.
Cold Codex history uses seconds when an indexed session has no millisecond timestamp
(`mb-bga0`). Codex SQLite readers check the database and its WAL and SHM companions
before opening them (`mb-8gcj`). The regression fixtures exercise matching cold and
indexed usage totals, regular live SQLite reads, and rejection before the connector
opens an indirect companion.

- [x] Put the live speedometer, recent requests, model history, and source coverage on
  the Agents overview.
  Pin the usage and activity models in CLI goldens (`mb-7zqx`, `mb-tr4m`, `mb-oipj`,
  `mb-6b19`, `mb-o63s`).
- [x] Render cursor-paged Conversation from supported sources, with child expansion,
  follow, shared reading components, and available exact records.
  Pin the Conversation route in a CLI golden (`mb-8sm8`, `mb-sq2y`, `mb-wnhy`,
  `mb-7o5a`).
- [ ] Finish the shared scope, session-level Usage, interactive source drill-down,
  launcher and provider coverage (`mb-tmfs`, `mb-46et`, `mb-50mb`, `mb-cchl`).
- [ ] Release for supported sources with clearly stated recent coverage.
  Retain the Agents overview as the default agent-home view.
  Require provider fixtures and a controlled live write-to-paint check for each
  supported provider (`mb-27v6`).

#### Desktop Chat UX Parity

Use the same tasks to compare Metabrowser Conversation with Codex and Claude Code
Desktop. Preserve Metabrowser’s chat layout, compact ages, disclosures, Markdown, Tree,
JSON Source and shared file and diff views.
Match observable behavior for each supported workflow, including keyboard access and
focus return.

The baseline at `22655e46ad` passed the focused Conversation route tests and the nested
Codex and Claude Chrome scenario.
This covers supported text, source inspection, and nested following and resume.
The initial comparison uses a Codex screenshot and vendor documentation.
Direct inspection of Codex was blocked and Claude Desktop did not return a usable view.
Native interaction details remain unverified until the matched desktop walkthrough
(`mb-yqoy`, under `mb-e10i`).
[Codex desktop workflows](https://openai.com/index/introducing-the-codex-app/) ·
[Claude Code Desktop](https://code.claude.com/docs/en/desktop)

| Work | Acceptance evidence | Bead |
| --- | --- | --- |
| Messages, attachments and artifacts | Compare text, long prompts, Markdown, links and code actions. Show typed input and output previews when available, with a visible state for missing assets. | `mb-lw24` |
| Tool activity | Present a call and its ordered output as one expandable item. Show command, working directory, status, duration, exit code and errors when recorded. Verify file, search and structured tool results, with each original record reachable. | `mb-osq1` |
| Reasoning, plans and task lifecycle | Show provider-exposed reasoning, compaction, plan updates, task state and turn outcomes where recorded. Follow stable item IDs without repeating content. Keep missing states explicit. | `mb-3o2k` |
| Subagents and background work | Exercise parent, child and grandchild activity, unavailable sources, collapse while following, single catch-up, and Back with retained focus and position. Extend existing lineage and provider coverage. | `mb-3o2k`, `mb-r41a`, `mb-rqu7`, `mb-cchl` |
| Transcript navigation | Find and reopen an early message or action in a long or indexed session. Retain identity, focus and position through paging, appends and tab switches. Use the archive and structured-record pagination work for older data. | `mb-eu6a`, `mb-txl1` |
| Turn changes and review | Open a changed file or diff from its recorded turn. Resolve source and worktree identity. Verify exact references and visibly handle missing revisions. Route review feedback through the interactive controls when the provider supports it. | `mb-qcmm` |
| Live provider connection | Compare file-record follow with live item deltas, ownership, reconnect and replay behavior. Verify which new, resumed or externally owned sessions each provider can expose. | `mb-bq74` |
| Interactive chat controls | Exercise compose and attach, queue or steer, stop and continue, approvals and questions. Expose resume, fork or rewind, and model, effort and permission controls per provider capability. Verify expired requests, reconnect and one response per request. | `mb-nvzl`, after `mb-bq74` |

**Recorded Conversation delivery.** The first implementation adds case-insensitive Find
within loaded records, with the selected match retained as pages arrive.
Exact provider IDs link a tool call to its result when both are loaded.
Activity disclosures show recorded execution details, plan text, task lists, turn
outcomes and explicit patches.
User messages show attachment type and name when recorded.
The existing source viewer still opens the original record for each item.

- Extend Find to the retained archive and indexed record sources.
  Stable links need the source identity and generation plus a record locator.
  Resolve the link against that exact source, page around it and report a missing or
  replaced record explicitly (`mb-eu6a`, `mb-txl1`).
- Extend paired activity to ordered output chunks and structured file, search and MCP
  results. Reconcile task updates by recorded task identity.
  Qualify parent and nested activity through a matched live walkthrough (`mb-osq1`,
  `mb-3o2k`, `mb-yqoy`).
- Open supported assets and recorded patches through shared preview and diff views after
  resolving exact source ownership and revision.
  Render a placeholder when the asset or revision is unavailable (`mb-lw24`, `mb-qcmm`).

**Matched walkthrough.** Use disposable repositories and one session per provider.
Send a multiline prompt, a file and an image.
Ask the agent to plan, read a file, run a harmless command that fails, change a fixture
file and delegate a subtask.
Follow it live, expand each action and child, inspect the turn’s diff and original
records, and page backward while new records arrive.
Repeat with a narrow pane, large text, keyboard operation, both themes and reduced
motion. Exercise approval, interruption and session actions in the native clients, then
repeat in Metabrowser when an adapter exposes them.
Capture desktop version, provider, environment, Metabrowser revision, expected behavior
and evidence per row.
Record each result as passes, partial, gap, provider-specific or unverified.
Include indexed and archived fixtures in the reader pass and keep local and cloud
capabilities explicit.

**Provider boundaries.** File replay follows recorded observations and their available
timestamps. A provider connection can supply live deltas and can accept actions when its
session and permissions allow them.
Keep existing desktop sessions file-backed.
The documented Codex history reads and Claude session reads expose persisted history.
Live actions and deltas need an explicitly owned connection.

- For Codex, qualify an owned App Server connection over stdio.
  Exercise thread start and explicit resume of an idle owned thread, then scoped turn
  and item notifications.
  Keep the text-only queue distinct from steering a specific active turn.
  [Codex App Server](https://learn.chatgpt.com/docs/app-server)
- For Claude, qualify an owned Agent SDK streaming query with partial messages.
  Check how completed subagent messages carry their parent tool identity, and exercise
  permission callbacks and interruption through the owning client.
  [Claude Agent SDK streaming](https://code.claude.com/docs/en/agent-sdk/streaming-output)
  · [Claude Agent SDK sessions](https://code.claude.com/docs/en/agent-sdk/sessions)
- Prove the adapter contract with a fake provider before disposable real-session runs.
  Scope events to connection, session, turn and item.
  Reconcile partial content with completed items, and expire pending actions on
  disconnect. Reconnect by reading available state.
  Require a new user action before issuing a mutation again (`mb-bq74`, ahead of
  `mb-nvzl`).

Compare adjacent side chats, terminals, previews and workspace switching in a separate
pass.

### Phase 3. Complete History and Cross-Session Analysis

- [x] Implement historical usage backfill, a private usage index, supported compressed
  sources, and aggregate Codex turn activity for the home view (`mb-oipj`, `mb-6b19`).
- [ ] Complete archive discovery and pagination, reconciliation across copied histories,
  index coverage and recovery, provider/model/account grouping, and time-windowed
  activity lanes across the catalog (`mb-txl1`, `mb-46et`, `mb-fubh`, `mb-8z0x`).
  Integrate an accelerator after parity and cost measurements.
- [ ] Release each historical query with coverage, source drill-down and measured cold/
  warm performance. Offer a new default only after the navigation and parity review.

## Testing Strategy

| Check | Acceptance evidence |
| --- | --- |
| Reader correctness and recovery | Synthetic sequenced writers exercise split UTF-8, CRLF, no final newline, malformed JSON, an oversized record, rotation, truncate/regrow, same-size rewrite, deletion/reappearance, hidden pages, restart, overflow and concurrent sources. Compare captured identities and order against a writer ledger. Require zero silent loss or duplicate delivery, or an explicitly delimited unrecoverable gap. |
| Provider and ledger accounting | Golden fixtures for Claude multi-block messages and retries, Codex response/summary echoes and counter resets, resumed/copied segments, children, revisions, unknown models, absent breakdowns, compressed and database-only sources. Use two sibling homes with the same session ID to verify separate account totals and navigation. Compare historical totals and drill-down through the CLI and Usage for an observation older than 90 days. Exercise the chooser, indexed record and Back with the rollout absent. |
| Terminal and plugin parity | Register every new route, persisted state and functional interaction with its `metab --api` golden or production-JavaScript browserless session. Load an independent sample adapter/renderer using only public contracts. Exercise plugin absence, data-hook errors, navigation, keyboard and disposal. Run the parity checker and `make verify` in the native checkout. |
| Native UI and performance | Browser evidence in both themes, short and narrow panes, enlarged type, long names, large trees and child expansions. Assert computed text roles, icon orientation, single tooltip, native Markdown and virtualized Tree, keyboard disclosure, focus and scroll anchoring. Pin screenshots for the latest-model strip with its token-flow diagram, vertical tooltips, and matching Meter and chart headings. Golden-test selecting each segmented range and activating the shared lightning Live toggle by mouse and keyboard, including its pressed and disabled semantics. Check retained DOM size, frame time and hidden-tab work during bursts. |
| Tail and live latency | Use one reproducible synthetic writer, filesystem and watch mode. Compare steady-state single-file output to GNU `tail -F`, multi-file fairness and resources to lnav or MultiTail, and big-file initial read to lnav or klogg. Measure writer-to-read, read-to-paint, observation lag, cold first paint, throughput, idle CPU, RSS, descriptors and bytes reread. Include a 30-minute steady run, a noisy writer beside a sparse one, and rotation/reconnect. Publish medians, p95 and worst run. |
| Boundaries and privacy | Test served-root escapes, symlink swaps at reopen, unsafe links and Markdown, archived expansion limits, unrelated homes and account scopes, read-only/locked SQLite, unwritable cache, revoked child access and content-free observability. Test concurrent cache rebuild and removal while querying. |

For the CLI, begin with the spike’s proposed 10% noninferiority margin against native
tail for p95 steady-state latency and throughput, with an explicit absolute tolerance
when timing resolution dominates.
Establish browser append-to-paint and first-open budgets from native measurements before
rollout. Use an instrumented writer with a monotonic clock and distinguish source
emission cadence from delivery and paint.
Record benchmark version, workload and limits next to the constants they justify.

## Rollout Plan

Ship the follow reader/Tail first with CLI and plugin fixtures.
Expose the speedometer in the Agents overview, with links to detailed Usage and session
Conversation. Maintain one named source of truth per fact while migrating built-in
consumers.
Qualify both providers and confirm ordinary folder, log, exported file and Git
navigation before release.
On an unsupported source the interface retains accessible historical views and names the
unavailable capability.
Switching off live projection or rebuilding the derived cache preserves original agent
files and existing navigation.

Compare the checkout before and after on the same Claude and Codex folder fixtures.
For both providers, open the folder through the standard CLI and browser entry, find a
running session, follow a controlled append, inspect the exact JSON, return to the
folder and open a second session.
Verify that existing catalog filters, session details, Log and Raw inspection, copied
history, bookmarked views and ordinary folder navigation still work.
The new path must add folder-wide live usage and paged live conversations without
regressing measured first paint or folder resource use beyond the defined budgets.
Repeat with read-only live homes when available and record which provider events were
actually observed. Review the rendered surfaces in light and dark themes at normal and
compact widths before promoting a new default.

Update the public plugin SDK, CLI parity registry, routes map, design system and live
delivery architecture with each released contract.
Add SDK version changes where required, a changelog fragment for each user-visible
change and a migration note for any externally consumed renderer export.
Keep the earlier operations plan as the owner of broader statistics (event kinds, tools,
latency, changes and trust reporting).
Link the delivery of its shared usage, session and timeline requirements here.

## Open Questions

- Which active-source and queue budgets meet p95 latency without starving a sparse
  writer, and at what fan-out does one coalesced multi-source read pay for itself?
  Phase 1 measures this before setting constants.
- Which provider versions give stable, nonsecret account identity and request
  boundaries? Until qualified, use explicit mappings, unknown groups and the narrower
  recorded measurement.
- What disk budget and seek-index policy make 90-day queries and deep compressed paging
  practical? Compare native indexing and optional `urollup` on the same archive,
  including interruption, repair and eviction.
- Which session-file default best supports both an operator following a chat and a
  reader opening a single exported log?
  Keep Session as the initial default and evaluate explicit entry points before changing
  it.

## References

- [Agent operations and phased statistics](plan-2026-11-19-agent-operations-views.md)
- [Agent Session Browser implementation](../../../../src/metabrowser/builtin_plugins/agents/)
- [Live delivery, watches and recovery](../../architecture/arch-live-delivery.md)
- [Plugin system and extension boundaries](../../architecture/arch-plugin-system.md)
- [Public plugin authoring and SDK](../../../plugin-sdk-reference.md)
- [Design system and component roles](../../../design-system.md)
- [CLI and functional parity registry](../../architecture/arch-parity-registry.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
