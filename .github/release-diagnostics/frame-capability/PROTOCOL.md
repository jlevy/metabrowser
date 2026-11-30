# Linux Chrome Presentation Capability Calibration

Status: fixed discovery protocol, pending one hosted Linux capture.
This is a synthetic instrumentation check.
It does not run Metabrowser, compare wheels, or clear a release hold.

## Question

Can the Chrome build used for the release evidence export an identifiable trusted input,
its native Event Timing interval, its same-frame group, and a separately named
presentation or fallback endpoint, with consistent page and trace clocks?

The immediate uncertainty is the meaning and availability of the exported native events.
A quantized browser interaction duration cannot answer that question.

## Fixed Procedure

Run [capability.cjs](capability.cjs) once on the hosted Linux runner, with the exact
installed Chrome 158 product string pinned in the command.
Keep the existing runner and browser installation.
Do not download another browser, run a local Mac calibration, repeat until a desired
event appears, or add artificial handler delays.

```shell
node --check capability.cjs
node --test test-capability.cjs
xvfb-run -a node capability.cjs \
  --repo "$GITHUB_WORKSPACE" \
  --out "$GITHUB_WORKSPACE/.bench/frame-capability-capture" \
  --chrome /usr/bin/google-chrome \
  --expected-browser Chrome/158.0.8127.36
```

The expected version above must match the predeclared release runner pin; a mismatch
aborts before inputs.
Use a fresh output directory.
Stage this protocol beside the script so its hash is retained.
Archive the staged source and outputs even if the command fails.
The workflow should have a separate short outer timeout to bound a process or driver
failure.

The script serves one small loopback page and launches one headed Chrome window under
Xvfb. It reuses `dispatchTrustedClickAtPoint` from the repository capture driver and
records that helper’s file hash.
It sends eight fixed trusted clicks, alternating:

- **No change:** a listener records the event without changing the DOM.
- **Change:** a listener changes a large element’s background between two colors.

There are four clicks per condition, with a fixed 600 ms wait after each and 500 ms
settles before and after the sequence.
Targets have no hover styles, transitions, focus behavior, or default action.
The script does not request animation frames or screenshots to force presentation.
These conditions test different native timing paths; they do not guarantee that either
path will produce a particular marker.

The capture has a 60-second watchdog that closes its CDP connection and kills its own
Chrome process. Ordinary startup and individual command bounds are smaller.
Normal capture activity is approximately six seconds after launch; startup and bounded
cleanup are additional.
The workflow outer timeout is still required if Node itself stalls.

## Evidence and Limits

The script requests `latency`, `devtools.timeline`, and `blink.user_timing`, plus the
compositor categories listed in `CATEGORIES`. Missing required categories abort the
capture. `LIMITS` in the script bounds the browser buffer, retained raw bytes, native
rows, and page sidecar.
These are administrative caps, not performance thresholds.
Reaching a cap invalidates attribution rather than proving poor product performance.

The output directory contains:

- `trace.jsonl`: complete native trace records up to the declared caps, including flow
  records and arguments; preserve it unchanged
- `page.json`: trusted pointer and click events, event timestamps, marks, observed
  Performance Event Timing entries, color changes, and visibility changes
- `metadata.json`: `Browser.getVersion`, including revision; driver and protocol hashes;
  target backend node IDs; frame ID; trace categories, completion and loss information;
  capture bounds and counts; bounded Chrome stderr
- `analysis.json`: clock validation, native identity and flow coverage, separately
  reported fallback markers, and explicit limits on the inference

The public PerformanceObserver threshold is 16 ms.
Its omission of short events is expected; the native trace and trusted pointer sidecar
carry the calibration evidence.
No public percentile or frame count is computed.
Page instrumentation and tracing can perturb scheduling, so durations here are not
measurements of uninstrumented product speed.

## Association Rules

1. Match unique start and end User Timing marks on the same renderer thread.
   Compare their page-to-trace offsets using `LIMITS.clockDriftUs`. Changed renderer,
   missing marks, or inconsistent offsets make the mapping unavailable.
2. Match each trusted click to one native `EventTiming` interval by exact target backend
   node ID, frame ID and event type, with a bounded timestamp consistency check.
   Native begin/end identity must reproduce the trace’s unrounded duration.
3. Use that native event’s creation timestamp and legacy timestamp to derive its clock
   offset. Match a unique `EventProcessing` interval by both processing endpoints within
   two microseconds. This is a check of the same native timestamps, not a nearest-event
   heuristic.
4. Require that processing interval to belong to one `EventsInAnimationFrame` interval
   on the same native track.
   Follow exact process-scoped flow IDs from that group’s marker to `EventPresentation`
   or `EventFallbackTime`. A nearby paint, draw, swap or `PipelineReporter` interval is
   never substituted for a missing identity.
5. Preserve mixed groups.
   `EventFallbackTime` indicates a fallback in the group; it does not establish that
   every event in the group used the fallback.
   A group containing a fallback is not reported as confirmed presentation for the
   click. An event endpoint must equal the group’s presentation timestamp before that
   association is reported.

The analyzer supports native complete and begin/end slices and separate `s`/`t`/`f` flow
records. If this Chrome’s JSON export omits typed fields or uses a different flow
representation, retain the capture and report partial capability.
Do not guess the missing fields or silently switch to time proximity.

## Interpretation and Next Step

A **complete capture** requires the intended trusted clicks, a valid clock mapping,
explicitly false protocol data loss, and no capture errors.
A successful process exit means evidence was retained; it is not a release verdict.

`presentation-flow-observed` additionally requires all clicks to have unique native
identities and a mapped same-frame group, with at least one presentation association.
Otherwise the capability is partial or unavailable.
Fallback observation is reported separately, including when none appeared.
Lack of a fallback example does not prove the path cannot occur.
Do not add repeated or modified inputs under this protocol to force one.

Review the installed browser revision against its Chromium source before using these
relationships for causal analysis.
The initial source reading identifies the relevant
[Event Timing grouping and fallback logic](https://chromium.googlesource.com/chromium/src/+/d7620add3baca563609eb6fcc0cb0160685f66a1/third_party/blink/renderer/core/timing/window_performance.cc),
but that historical revision is not an attestation of the installed Chrome build.
Chromium’s
[frame lifecycle](https://chromium.googlesource.com/chromium/src.git/+/main/docs/life_of_a_frame.md)
also explains that presentation feedback may be estimated.
Headed Chrome on Xvfb does not prove physical display scanout.
`PipelineReporter` alone does not establish the causal link to the input.

If this capture validates the required relationships, freeze a separate product
instrumentation protocol and analyze its exact events.
Keep server first-byte phase instrumentation separate initially: it can explain server
and transport time without adding browser trace overhead.
Any later combined diagnostic must declare that overhead.
Existing release holds remain in force until their own evidence and admission rules are
satisfied. This calibration supplies no statistical waiver and no A/B verdict.

## Local Checks

[test-capability.cjs](test-capability.cjs) checks event/frame matching, explicit
fallback, clock disagreement, native duration consistency, absent flow identities,
ambiguity, trace loss and caps, trusted-input coverage, page-script syntax, and the
browser pin. It executes no browser.
These synthetic checks validate rejection paths; the hosted capture is still needed to
establish the actual exported data shape.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
