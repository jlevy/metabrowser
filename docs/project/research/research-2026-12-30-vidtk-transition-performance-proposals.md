# Proposals for Upstream `vidtk` Transition-Performance Auditing

**Date:** 2026-12-30

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Proposal — informed by building and running Metabrowser’s standalone
performance click-walk harness
([`click-audit.mjs`](../../../explorations/performance-loop/click-audit.mjs)) across
Phases 2–5 of
[Instant Navigation and Smooth Large-Page Scrolling](../specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md).

## Problem and Motivation

`vidtk` already provides high-leverage primitives for deterministic scripted GUI walks,
screen capture, and visual verification (`vidtk take`, camera frames, and `chrome` /
`macos` backends). When Metabrowser built its dedicated performance click-walk auditor
([`click-audit.mjs`](../../../explorations/performance-loop/click-audit.mjs) and
[`click-audit.vidtk.md`](../../../explorations/performance-loop/click-audit.vidtk.md)),
five measurement capabilities had to be layered outside `vidtk`:

1. **Correlating network requests with the exact visual transition window.** Knowing
   that a step fired an HTTP request is not enough; an auditor needs to know whether
   that request ran between the user’s input (`input_anchor`) and the last visual pixel
   change (`visual_settle`), or harmlessly in the background afterward.
2. **Measuring first visual change versus visual settle.** A transition that paints a
   skeleton at 18 ms and fills final content at 380 ms looks fast if you only measure
   first change, and looks frozen if you only measure total settle.
   Both timestamps and the number of frames showing busy indicators
   (`busy_camera_frames`) are needed.
3. **Comparing two runs for per-step regressions.** Performance loops run a control
   commit and a candidate commit back to back and need an automated per-step diff that
   flags regressions in frame count, settle time, or newly missed prefetches.
4. **Capturing request ground truth and memory footprint on macOS `WKWebView`.** Unlike
   Chrome DevTools Protocol (`Network.*`), macOS `WKWebView` does not expose subresource
   requests to an external test driver, so `click-audit.mjs` on `--backend macos` cannot
   attribute missed prefetches or track RSS growth across a walk without an in-harness
   proxy and process-tree telemetry.
5. **Reusing the audit workflow across repositories.** Any GUI web application or
   WebView desktop shell (not just Metabrowser) benefits from a standard `vidtk` skill
   that teaches agents how to write, run, and interpret click-walk performance audits
   without conflating them with marketing or documentation demo scripts.

## Proposed Upstream `vidtk` Features

### 1. First-Class Transition Window Attribution (`[input_anchor, visual_settle]`)

Add a `--measure-transitions` mode (or `vidtk audit` subcommand) that records, for every
interactive step:

- `input_anchor_ms`: monotonic timestamp immediately before the click, key press, or
  pointer gesture is dispatched.
- `first_change_ms`: elapsed milliseconds from `input_anchor_ms` to the first captured
  frame whose perceptual diff exceeds a configurable pixel threshold
  (`--diff-threshold`).
- `visual_settle_ms`: elapsed milliseconds from `input_anchor_ms` to the last frame
  whose pixel diff against the settled end-of-step frame exceeds the threshold.
- `transition_frames`: count of distinct visual frames between `first_change_ms` and
  `visual_settle_ms`.
- `busy_camera_frames`: count of captured frames during `[input_anchor, visual_settle]`
  where a caller-supplied busy-indicator predicate (DOM selector such as
  `.loading, .spinner, .skeleton, [aria-busy="true"]` on `chrome`, or a template/region
  check on `macos`) is visible.
- `step_requests`: HTTP requests whose response arrived inside
  `[input_anchor_ms, visual_settle_ms]`, separated from background requests arriving
  after `visual_settle_ms`.

Emitting these fields directly in `vidtk`’s step JSON avoids duplicating frame-diffing
and request-window slicing in every consumer repository.

### 2. Built-In Transition Classification and RAIL Thresholds

Classify each step in severity precedence (`FAILED` > `BUSY` > `MISSED_PREFETCH` >
`SLOW` > `INSTANT`) using explicit, configurable thresholds modeled on RAIL response
budgets (matching `classifyStep` in `click-audit.mjs`):

| Verdict | Meaning |
| --- | --- |
| `FAILED` | Step target missing, timed out, or threw an uncaught page error |
| `BUSY` | One or more `busy_camera_frames` or `blank_frames` appeared during the transition (skeleton, breathing box, blank pane, or spinner flash) |
| `MISSED_PREFETCH` | Zero busy or blank frames, but one or more non-cached or repeated data requests ran inside `[input_anchor, visual_settle]` |
| `SLOW` | Zero busy or blank frames and zero blocking step requests, but visual settle exceeded the instant budget (CPU, layout, or paint bottleneck) |
| `INSTANT` | Visual settle within the instant budget (`INSTANT_MAX_MS` in `click-audit.mjs`), zero busy or blank frames, and zero blocking step requests |

Exposing thresholds via CLI flags (`--instant-ms`, `--slow-ms`, `--busy-selector`) keeps
the verdicts portable across applications while letting CI fail deterministically on
`BUSY` or `MISSED_PREFETCH` regressions.

### 3. Native Run Comparison (`vidtk audit --compare baseline.json candidate.json`)

Provide a built-in comparator that aligns steps by label across two audit JSON files and
reports:

- Verdict transitions (for example, `MISSED_PREFETCH -> INSTANT` or regressions such as
  `INSTANT -> BUSY`).
- Median and P95 deltas for `first_change_ms`, `visual_settle_ms`, and
  `transition_frames`.
- Newly introduced blocking requests by normalized route pattern (stripping query noise
  or dynamic IDs via configurable redaction rules).
- Non-zero exit code when any step regresses in verdict or exceeds a configured
  tolerance multiplier, ready for local performance loops and CI gates.

### 4. macOS Host Request Proxy and Process-Tree Memory Telemetry

Extend the `macos` backend with two optional flags for desktop WebView apps:

- `--proxy-origin <http://127.0.0.1:PORT>`: starts a transparent loopback HTTP proxy in
  front of the app’s local server (mirroring Metabrowser’s
  [`wkprobe.mjs`](../../../explorations/performance-loop/wkprobe.mjs) proxy pattern) so
  `vidtk` captures exact request timing, status codes (`200` vs `304`), and response
  sizes on `WKWebView` without needing private WebKit APIs.
- `--sample-memory-pid <PID>` (or `--sample-memory-app <AppName>`): samples process-tree
  physical footprint (`phys_footprint` / RSS) and macOS memory pressure at step
  boundaries, flagging retained-surface memory leaks or runaway WebContent growth during
  long navigation walks.

### 5. Dedicated `vidtk` Transition-Performance Auditing Skill

Ship a dedicated agent skill alongside `vidtk` (separate from the existing
demo-recording skill) covering:

- Separating **performance audit scenarios** (fast, stripped of decorative pauses, dense
  step-to-step clicks, explicit revisit pairs, raw frame cleanup) from **demo and
  marketing scripts** (paced for human viewing).
- Diagnosing each verdict (`MISSED_PREFETCH` -> check prefetch tier and cache key;
  `BUSY` -> check delayed-loading threshold and surface retention; `SLOW` with zero
  requests -> check synchronous DOM/layout/highlight work on the main thread).
- Running paired baseline-versus-candidate comparisons (`--compare`) and enforcing
  artifact hygiene (keeping JSON summaries and discarding raw per-frame PNG directories
  after analysis).

## Suggested Adoption Order in `vidtk`

1. **Step metrics and frame-diff settle detection** (`first_change_ms`,
   `visual_settle_ms`, `busy_camera_frames`) inside the existing `vidtk take` pipeline.
2. **Per-step request windowing and `vidtk audit --compare`** for Chrome first, where
   CDP network events are already available.
3. **macOS loopback request proxy and memory sampling** so `chrome` and `macos` produce
   schema-identical audit reports.
4. **Upstream agent skill** documenting the audit workflow and verdict triage loop.

## References

- [Performance Engineering and Testing Architecture](../../arch-performance.md#systematic-click-walk-transition-auditing)
- [Instant Navigation and Smooth Large-Page Scrolling](../specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md)
- [Shared Demo Toolkit Plan](../specs/active/plan-2026-12-01-shared-demo-toolkit.md)
- [Performance-Loop Runbook](../../../explorations/performance-loop/README.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
