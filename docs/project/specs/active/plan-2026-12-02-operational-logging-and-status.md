---
title: Operational Logging and Status
description: Make existing operational status surfaces accurately describe recording, failures, and their scope across the app, browser, and CLI
author: Joshua Levy (github.com/jlevy) with LLM assistance
---
# Operational Logging and Status

**Date:** 2026-12-02

**Author:** Joshua Levy with LLM assistance

**Status:** Draft. Source and existing work reviewed; implementation remains below.

## Overview

Make the existing status areas, PR Details, event log, and Check Setup agree about what
operation failed, whether this server is recording, and which evidence is available.
Keep structured operational events in the canonical JSONL event log and preserve the
native launch log for failures that happen before a server can record.

The immediate trigger was a user-facing diagnostic listener launched with
`METABROWSER_EVENT_LOG` explicitly disabled.
That launch configuration was a mistake; normal served sessions already enable logging
by default. This plan protects normal recording in diagnostic launches and makes live
writer health visible to the people using them.

A separate live failure came from the native app retaining a saved CLI path after the
global CLI was upgraded.
The older runtime refused the newer cache layout.
Pulls reported a generic cache-write failure and the full stack comparison reported a
missing store. Keep the version mismatch actionable throughout refresh, and verify the
version of the running child when deploying an update.

## Goals

- Keep logging enabled for user-facing, support, diagnostic, manual QA, and benchmark
  listeners, with intentional exceptions made explicit and confined to their process.
- Distinguish configured logging policy, the live writer’s health, and readable saved
  evidence. A directory or a previous segment does not prove this server is recording.
- Record typed operation outcomes once at their authoritative transition, including
  background failures behind successful HTTP responses.
- Show concise status beside the affected operation, with useful details in the existing
  diagnostic surfaces and the same semantics available through the CLI.

## Non-Goals

- A second log store, a new diagnostics dashboard, remote telemetry, or an export
  system.
- Changes to retention, cache cleanup, retry policy, or broad performance work.
- Reimplementing the Pulls operational status work or the pending stack readiness and
  refresh decision instrumentation.
  Those are integration inputs to this plan.

## Background

The [structured event log plan](plan-2026-11-19-structured-event-log.md) established
bounded JSONL records for requests, jobs, subprocesses, browser reports, and lifecycle
events. [Real-time debugging](../../../realtime-debugging.md) describes its readers and
the existing Details panel.
[Message guidance](../../../design-system-messages.md) separates a document’s advisories
from operational status.

The implementation has several distinct meanings of “logging”: an environment policy, an
allocated sink, a currently open segment, older readable segments, browser reporting,
and native stderr capture.
The UI currently compresses some of these into a boolean.
The following inventory records the source reviewed for this plan; it is not a second
registry of routes or event types.
The [parity registry](../../architecture/arch-parity-registry.md) and
`devtools/check_parity.py` own that contract.

| Path or surface | Existing behavior | Gap or integration responsibility |
| --- | --- | --- |
| `event_log.py`: `open_log`, `enabled`, `off_reason`, writer recovery | Served processes enable JSONL by default. Explicit opt-out and log self-observation can suppress it. Write failures pause the sink and retry with bounded backoff. | `enabled()` means a sink exists; it can remain true while no segment is writable. Expose policy and actual writer state separately. |
| `cli/serve.py` and `server.py` | Serving opens and closes the log; request context connects request, job, and subprocess spans. Setup work can precede log opening. | Preserve correlation and identify the pre-listen coverage boundary. JSONL cannot explain every failure that prevents startup. |
| `event_log_route.py` | `/api/event-log` returns directory state, files, current segment, records, and open spans. Older files remain readable with no writer. | Add a typed health snapshot; keep filesystem presence distinct from writer health. A one-shot route call must not claim to observe another process. |
| `event_log_reports.py` and `static/event-reports.js` | HTML settings supply a logging boolean and reason. The on-demand reporter sends bounded, validated events through `/api/event-log/client`. | Details should read current health rather than rely only on the HTML snapshot. Preserve policy opt-outs and the existing reporting boundary. |
| `builtin_plugins/github/pull-page.js` and PR Details | A page opens Details with its client identifier and failure window. Details can show that page’s records alongside server-wide open spans and failure summaries. | Label server-wide logging health and nearby server failures accurately; neither is a PR-specific diagnosis by itself. |
| `builtin_plugins/github/pull_list_route.py`, `pull_list_refresh.py`, and Pulls status | The pending Pulls work records semantic refresh outcomes in the existing job span and renders operational status separately from document advisories. | Integrate this work. Cached HTTP success and background refresh failure must remain independently visible; polling must not repeat the operation event. |
| `static/source-freshness.js`, pull waits, and stack readiness | Source and PR refresh waits already have status/reporting paths. Stack readiness and refresh decision records have focused work in progress. | Reuse their state transitions and test late paths. Do not create a parallel spinner, breadcrumb, or refresh-reporting system. |
| `cli/doctor.py`: `event_log_check` | Doctor checks its own environment and storage location. An existing directory currently yields “a server writes an event log here.” | Report configuration and storage capability without asserting live recording. Extend the existing app-versus-Terminal state-directory check. |
| Native `ChildEnvironment`, `ServerLog`, and `ServerProcess` | The app passes permitted logging/state overrides from its launch environment. It captures child stderr and supervisor output independently of JSONL. | Preserve both channels. Name JSONL explicitly when it is disabled or unavailable; do not say nothing is recorded. |
| Native runtime selection and repository refresh | A saved native runtime can remain in use after installing another CLI. On a newer cache, the old runtime can report generic cache admission failure or a missing stack store. | Record the selected executable and live child version, and carry the typed cache layout mismatch through refresh status and Doctor. Keep upgrade guidance close to the failed operation. |
| Native `EventLogLocation`, Help commands, and Check Setup | The app uses a one-shot route call to locate saved event logs; Check Setup runs Doctor with the app’s child environment. | Saved-log discovery is not live-writer discovery. Keep the existing menu and CLI paths consistent with that distinction. |
| Automated runners and diagnostic launches | Pytest and golden runners intentionally opt out by default to isolate deterministic tests. Normal serving inherits its launch environment. | Confine test overrides to tests. A listener handed to a person must use normal logging, even when launched for diagnosis or measurement. |

## Design

### Logging Policy and Launches

Retain the existing default in `event_log.enabled_by_environment`. Explicit user opt-out
remains supported and visible; tooling must not choose it on the user’s behalf for an
ordinary listener. User-facing, support, diagnostic, manual QA, and benchmark listeners
run with normal logging.
Isolate their state when appropriate without disabling the evidence needed to
investigate them.

There are narrow exceptions: deterministic automated tests that are not testing
recording, the existing protection against observing the log by changing it, and an
isolated experiment whose stated variable is logging overhead.
Logging tests explicitly enable recording into disposable state.
A benchmark that is not comparing logging overhead keeps it enabled.
None of these exceptions becomes a shared shell export, app launch override, or default
in a preview helper.

Keep self-observation precise: a server rooted at or inside the event-log directory does
not write an event log; an ancestor-root server suppresses requests for the log’s files
while continuing to record other work.
Do not turn the ancestor case into a blanket opt-out.

Audit launch helpers and test harnesses for process-local environment construction.
A test’s environment must not leak into a later listener.
Doctor and Details should make an explicit opt-out recognizable and explain how to
remove it without silently overriding the user’s setting.
Record only the relevant configuration source name, never a dump of the launch
environment.

### One Typed Health Snapshot

Add a small, immutable health snapshot owned by `event_log.py`. Read the writer’s
existing state under its synchronization; do not probe the disk or create a segment
merely to answer status.
The model separates these facts:

| Fact | Meaning |
| --- | --- |
| Process role | A served process can report its own writer. A one-shot CLI call describes its own configuration and saved files, not another listener’s health. |
| Effective policy and source | Default-enabled, explicit environment opt-out, or self-observation suppression, with a bounded typed reason and configuration source. |
| Writer health | Recording, temporarily paused after a write failure, unavailable after startup failure, or not started in this process. These are distinct from policy. |
| Current evidence | Current segment when present, separate from the list of saved segments and whether those files can be read. |
| Known interruption | The actual failure/recovery state already held by the writer. Do not invent a dropped-event count, completed recovery, or a promise to replay missing records. |

Use this snapshot in the initial browser settings, the existing `/api/event-log`
response, and Doctor’s configuration model where applicable.
Keep the route’s existing filesystem `state` meaning; adding health must not reinterpret
it.
Preserve bounded queries and return meaningful health independently of whether record
reading succeeds. There is no new log-status endpoint or CLI mode.

An in-process `metab --api` call continues to expose the model and saved evidence
without starting a writer.
A live browser request reports the listener that answered it.
Goldens must make this scope difference visible.
If an existing native contract consumes changed fields, update its model and golden in
the same change; no fallback wire format or compatibility shim is needed.

Logging remains best effort for an already running server.
Write failure must not block serving or grow an unbounded queue.
Existing stderr warnings remain available when the JSONL writer cannot record its own
failure.
Recovery restores truthful health, not a claim that the interrupted interval was
fully captured.

### Existing Status Surfaces

Keep operational status near the operation, using the shared status renderer being
introduced for Pulls.
Loading, retry, cancellation, and completion belong to its existing state machine.
A failed refresh can leave cached content usable.
Document and PR advisories continue to describe the content itself.

PR Details should distinguish the current operation, this page’s correlated records,
recent server-wide failures, and **this server’s event logging**. A nearby failure is
context until correlation establishes that it caused the operation.
Query current health when Details opens, including when the initial settings said
logging was off. An unreadable status response is unknown health, not evidence that
logging is disabled.
Saved segments can remain available without implying they cover the current operation.

Replace the broad “nothing this server does is recorded” explanation with a precise
statement about structured event recording.
For example, explicit opt-out explains that this server’s event log is disabled; a write
interruption explains that event recording is paused.
Keep the existing native launch log discoverable for startup and supervision failures.
Do not route those logs into a second structured event store.

Browser reporting policy and writer health are separate.
Explicit opt-out must still prevent browser telemetry records.
A temporarily unwritable sink must not permanently freeze Details at its bootstrap value
or trigger an unbounded browser retry queue.
Preserve on-demand loading, disposal, and the caller’s cancellation semantics.
Status reads must not create a feedback loop when viewing the log itself.

Doctor reports the environment of the process running it and what that configuration
allows. An existing events directory proves only that saved storage exists.
Check Setup in the app uses its child environment; Terminal Doctor can differ.
Reuse the existing state-home mismatch work so that a user can understand which location
each launch uses.
Do not infer a live writer from files or enumerate unrelated processes.

### Typed Outcomes and Correlation

Adopt the pending Pulls change’s existing job span, `note_refresh_outcome` and
`note_failure` pathway.
Keep durable action, scope, semantic outcome, and only facts already represented by
typed errors, such as a cause or rate-limit status.
Preserve request/client context at job creation.
An HTTP success serving cached data does not turn a failed background operation into a
successful operation.

Transport and protocol failures use the existing validated browser event-report route.
The pending reporter change retains quick failures and can report an invalid response
with its original request correlation.
It must not emit a second semantic failure for the server’s completed refresh job.
Retry attempts are distinct operations; repeated polls of the same completed outcome are
not.

Keep new attributes bounded and allowlisted.
Do not add URLs, credentials, response bodies, or raw remote exception text.
Reuse the current event renderer and failure grouping.
Consume the pending stack readiness and pull refresh decision records at their existing
transitions rather than adding another instrumentation layer.

### Bounded Browser Operations

A loading indicator and a serial request queue both need a defined end to each wait.
Give short metadata reads a shared deadline and the owner’s cancellation signal.
When a read expires, release the queue slot, preserve usable cached rows, and expose a
retryable status through the existing renderer.
Closing the view ends its waits and prevents old responses from updating a new owner.
An operation waiting on a prerequisite can abandon its own wait.
Acquire shared claims after prerequisites finish, against the current owner and demand.

Treat a refresh acknowledgement separately from the job it starts.
Once a request is sent, an expired acknowledgement leaves admission uncertain.
Use the next status read to resolve that uncertainty before repeating the operation.
Keep shared jobs available to their other consumers.
Retry repeats the failed read or refresh, and a later acknowledgement cannot clear an
unresolved read failure.

Put these rules in the shared browser request or controller boundary that knows the kind
of work. Start with Pulls, the standalone pull and stack pages, and the file trees that
they share.
Large comparisons, imports shared by multiple views, and streamed content use
their own measured lifecycles.
The display follows the current request or server job, using the shared progress
indicator while work is active.
Log a deadline once through the existing correlated operational outcome.

## Implementation Plan

### Phase 1: Truthful Logging Health

- [ ] Implement the shared health snapshot and expose it through existing settings and
  routes, with startup failure, pause, recovery, explicit opt-out, self-observation, and
  one-shot scope covered.
- [ ] Make Details read current health and label server-wide evidence accurately.
  Correct Doctor’s storage-versus-recording claim and integrate the existing
  app-versus-Terminal state-home check.
- [ ] Audit launch environments and add regression evidence that automated test opt-outs
  cannot become user-facing diagnostic or benchmark defaults.
  Keep explicit user opt-outs visible and process-scoped.
- [ ] Verify the CLI selected by the app and the server process it launches after an
  upgrade. Preserve the cache layout mismatch as a typed operation failure with the
  existing compatible-version guidance.
  Test both an older runtime against a newer cache and a successful refresh after
  selecting a compatible runtime.
- [ ] Update the existing debugging guide, message guidance, parity evidence, and any
  affected native contract together.
  Add a CLI release fragment for observable changes.

### Phase 2: Integrate Operational Outcomes

- [ ] Reconcile the Pulls status/logging work and the stack readiness/refresh decision
  work with the released tree.
  Reuse completed changes and their tests.
- [ ] Exercise semantic failure with cached content, transport/protocol failure,
  cancellation, retry, and repeated polling through the shared status renderer and
  canonical event log.
  Verify correlation and the absence of duplicate terminal events.
- [ ] Extend existing browserless sessions and CLI goldens for Details, Pulls, and
  refresh waits. Use the existing early-reporter and late-wait beads for remaining
  coverage; measure before changing load tiers or thresholds.
- [ ] Apply shared metadata and acknowledgement lifecycles to the related navigation
  paths. Exercise timeout, cancellation, serial queue release, and Retry through the
  existing status and logging surfaces.
- [ ] Qualify the same scenarios in browser and native WebKit, including app Check Setup
  and the two existing log-opening paths.
  Record implementation and remaining limits in the original structured event log plan
  rather than leaving stale checkboxes.

### Existing Work and Tracking

The following beads were relevant at research time.
Re-read them before implementation and link the applicable work to this plan; preserve
existing ownership and dependencies.
Do not recreate their implementations as new tasks.

| Bead | Relationship to this plan |
| --- | --- |
| `mb-i2i1` | Existing event log and observability effort; coordinate the shared lifecycle and status work here. |
| `mb-fos2` | Pulls refresh failures through shared operational status and logs; Phase 2 consumes this focused work. |
| `mb-z0yd` | Stack readiness and pull refresh decision logging; pending focused instrumentation is an integration input. |
| `mb-14w1` | Missing current pulls in a running native app; reproduce with the saved older runtime and verify against the compatible runtime. |
| `mb-t1vj` | Stack row and file sidebar waits and retry ordering. |
| `mb-2168` | Shared bounded metadata and acknowledgement handling for related browser operations. |
| `mb-71qm` | This plan and coordination of existing logging and status work. |
| `mb-eazg` | Doctor state-home differences between Terminal and app servers; reuse for Phase 1. |
| `mb-nhf2` | Requests in flight before the on-demand reporter installs; retain honest coverage limits and use the existing work if extending capture. |
| `mb-fqy1` | Late PR/source refresh wait tests and threshold measurement; reuse the scenarios without silently changing timing policy. |

## Testing Strategy

Use isolated state, cache, and configuration directories.
The acceptance checks below are candidates for implementation beads, not claims that the
new behavior is already tested.
Exercise production models and transitions rather than repeating enum values or UI text
in shallow tests.

| Acceptance check | Required evidence |
| --- | --- |
| Normal launches record | Served CLI, browser, and native child configurations with no opt-out produce canonical events. Diagnostic/manual QA/ordinary benchmark helpers retain logging; test child overrides leave their parent environment unchanged. |
| Opt-outs are narrow and visible | Explicit opt-out, a server rooted inside events, and ancestor-root request suppression have distinct expected results. Unrelated ancestor-root requests still record. One-shot commands create no writer. |
| Health follows actual writes | Inject initial open failure, short/failed writes, retry, and recovery. Status follows the writer while serving remains usable; old readable segments do not imply recording. |
| Details has honest scope | Open after a writer transition without reloading HTML; show current server health, correlated page evidence, and wider context separately. A failed status fetch is unknown. Close/remount cannot accept stale updates. |
| Doctor makes supportable claims | Existing files, missing storage, unusable storage, explicit opt-out, and different app/Terminal state homes produce configuration findings without claiming live activity. |
| Semantic failure survives HTTP success | A failed Pulls refresh returns usable cached projection and records one failed operation with action/scope/outcome and existing request context. Polling the same result adds no second completion. |
| Browser failures preserve the boundary | Quick transport/HTTP failures and malformed protocol responses reach the existing validated reporter. Semantic refresh failure is not reported twice; expected aborts do not masquerade as failed refreshes. |
| Typed records stay safe and useful | Assert field bounds, rejection/redaction, absence of raw remote text, renderer acceptance, and grouping on actual emitted records. Retry is a new attempt; cancellation remains cancellation. |
| Existing waits remain observable | PR/source late waits and pending stack decisions use their established transitions. A request predating reporter installation is not presented as fully captured without evidence. |
| A stalled wait releases its owner | Hold one metadata response open until its real deadline. The loading state ends, a later item can use the released queue slot, and Retry reissues the failed read. A late acknowledgement preserves a read failure and can reveal an already admitted job. |
| App, browser, and CLI agree | Pin route and browserless-session goldens; run focused Chrome/WebKit behavior checks and native environment/log-location tests where affected. A one-shot reader is visibly different from a live listener. |

Extend the existing suites: `test_event_log.py`, `test_event_log_reports.py`,
`test_event_log_views.py`, `test_cli_event_log.py`, `test_doctor.py`,
`test_github_pull_list.py`, `test_event_reports_session.py`,
`test_source_freshness_session.py`, and `test_macos_app_pins.py`. The production
JavaScript sessions and their transcripts are already named in the parity registry;
update those entries with the behavior.
Native coverage belongs beside `RuntimeDiscoveryTests`, `EventLogLocationTests`,
`LogFailureTests`, and `AppContractTests` as appropriate.

Run `make verify` for each implementation boundary and the focused native gate for
native changes. Keep browser-only evidence limited to actual platform behavior.
Retain existing limits in their defining code and measure before changing a reporting
threshold, eager asset cost, or synchronous work bound.

## Rollout Plan

Land the health contract and its current consumers together.
Then integrate the operation-specific changes against that contract, avoiding duplicate
work already merged from the focused branches.
No log migration is required: the canonical event format and retained files remain the
evidence source.

Qualify a normal launch and a deliberately isolated failure case before release.
If recording becomes unavailable, the operation and its status must still work while
Details accurately reports the evidence gap.
Do not ship a diagnostic override as a runtime default or treat restarting a local
listener as the product fix.

## Implementation Decisions to Confirm

- Choose the smallest typed snapshot that can express the writer’s actual state without
  duplicating its state machine.
  Pin its serialization and concurrency behavior before connecting UI copy.
- Reconcile focused branch status when implementation starts.
  Pending instrumentation and reporter coverage should keep their existing beads;
  unrelated observability enhancements are not prerequisites for truthful logging
  health.

## References

- [Real-time debugging](../../../realtime-debugging.md)
- [Design system messages](../../../design-system-messages.md)
- [Structured event log plan](plan-2026-11-19-structured-event-log.md)
- [Parity registry](../../architecture/arch-parity-registry.md)
- [App contract](../../architecture/arch-app-contract.md)
- [macOS architecture](../../architecture/arch-macos-app.md)
- [Development and verification](../../../development.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
