# Synthetic source-clock observability

Status: prepared for a separate, bounded capability test.
No browser or product capture has been launched from this bundle.
This test does not change the release hold or admit the previous presentation fit.

The authenticated synthetic run 47458590235, artifact 15906191628, retained both fixed
captures but refused its presentation clock.
Its late residual p90 values were 3.628 ms and 3.417 ms.
The separate replay in [historical-refusal-replay.json](historical-refusal-replay.json)
verifies the relevant eight capture members and also refuses source-clock inference: the
original trace did not record `Scheduler::BeginFrame`.

## Fixed experiment and provenance

[source-provenance.json](source-provenance.json) records the original run, artifact,
source head, ZIP digest, member-manifest digest, and each copied dependency digest.
[prepare.cjs](prepare.cjs) verifies those inputs and applies unique-anchor
transformations to exactly two runtime files:

- Add the passive `cc` trace category to the existing categories.
  All trace limits, browser flags, and observation hooks stay unchanged.
- Attach [source-clock.cjs](source-clock.cjs) to the original guarded runner and write
  separate source-clock evidence and a comparison verdict.

The synthetic page, prelude, input sequence, receipt replay, presentation analyzer,
comparison thresholds, and owned-process cleanup are byte-identical to the original
authenticated source.
There are 17 independently counted stock clicks followed by 17 dephased clicks in a
fresh browser. Each condition has the same four-second target span.
The offset follows the acknowledged mouse move, before the press and release.
[sequence.cjs](calibration/sequence.cjs) and the unchanged
[original mocks](calibration/smoke.cjs) pin those values and ordering.

There is no additional animation, page mark, active polling, request, input, product
server, or corpus. Trace collection can still perturb scheduling.
Results establish observability and phase control only under this synthetic tracing
configuration; they cannot establish product performance or comparability with earlier
captures.

## Independent source-clock contract

The new reader accepts only `Scheduler::BeginFrame` records from the aligned renderer
process with explicit `args.args` fields `type`, `subtype`, `source_id`,
`sequence_number`, `frame_time_us`, and `interval_us`. IDs must be positive, safe
integers. Each native top-renderer `AnimationFrame` used in the analysis joins by exact
source and sequence.
Identical duplicate tick payloads collapse; conflicting duplicates, missing joins, a
changed source, or a late frame without identity refuse inference.

The clock is the explicit `frame_time_us`, never the trace event’s execution timestamp
or a presentation endpoint.
The declared interval determines the period.
Prelude and late source ticks must pass the minimum coverage, sequence span, interval
range, and 3 ms progression checks defined beside `LIMITS` in the reader.
Every unique native sentinel click must fall between retained consecutive source ticks
and inside the preceding tick’s declared interval.
Missing or ambiguous coverage refuses inference; the reader does not extrapolate across
a missing tick.

Native click start remains the outcome-independent phase basis.
Native gesture maximum latency and observer selection remain in the original evidence.
They do not choose the source, tick, interval, or sample population.
The source-clock comparison calls the unchanged original comparison function, preserving
counts, bridge validation, native processing validation, mean-spacing allowance, phase
concentration, and quartile gates.

This is a separate inference.
`calibration.json.verdict`, its status, and the runner’s exit code still come from the
original presentation analyzer.
A passing source-clock result cannot replace a refused presentation verdict.
A source-clock refusal is an answer to this capability question, with no category
escalation, threshold change, replacement capture, or product contrast.

## Known capability risk

Current upstream Chromium records the scheduler payload through `args.AsValue()` in
[scheduler.cc](https://raw.githubusercontent.com/chromium/chromium/main/cc/scheduler/scheduler.cc).
Its
[BeginFrameArgs serializer](https://raw.githubusercontent.com/chromium/chromium/main/components/viz/common/frame_sinks/begin_frame_args.cc)
passes source identity to
[`TracedValue::SetInteger`](https://raw.githubusercontent.com/chromium/chromium/main/base/trace_event/traced_value.h),
whose parameter is an `int`. The prior native source identity was 4294967296. This
suggests the legacy payload may narrow it to zero.
These upstream files are supporting evidence, not a verified source snapshot of the
pinned Chrome revision, which could not be retrieved.
Actual capability remains a question for the retained trace.
Zero, truncated, or mismatching identities cause refusal; suffix matching cannot recover
their identity.

## Execution and evidence

Copy this entire directory as one self-contained bundle.
It needs the previously validated Linux x64 Node 24.18.0, Python 3.13.14 through uv,
Xvfb, and the exact Chrome product, revision, and JavaScript version in
[provenance.json](provenance.json).
There are no new dependencies or installs in this bundle.
Set task-specific `TMPDIR`, `UV_CACHE_DIR`, and `CARGO_TARGET_DIR` before running:

```sh
sha256sum --check SHA256SUMS
node prepare.cjs
node smoke.cjs
node calibration/run.cjs --chrome /path/to/google-chrome \
  --python /path/to/python3.13 --output /path/to/new-capture-directory
```

Preparation and mocks are idempotent.
The capture output directory must be new.
The two captures should take about half a minute, excluding hosted setup; the unchanged
runner retains its per-process timeout.
The runner stops after these captures or the first operational failure.
Exit 2 still means the original presentation inference was refused.
Retain artifacts for every exit status; do not rerun to replace a refusal.

All prior raw trace, native receipts, command send/acknowledgement times, browser
identity, process outcome, and cleanup receipts remain.
New files are `stock.source-clock.json`, `dephased.source-clock.json`, and
`source-clock-verdict.json`; `calibration.json` also embeds them separately.
Completed captures are written before cleanup.
Cleanup terminates only owned process groups and does not delete browser profiles or
erase completed evidence.

[smoke.json](smoke.json) records the new focused checks.
They cover exact identity joins, consecutive tick coverage, timestamp semantics, missing
or unsafe fields, source changes, conflicting duplicates, unchanged presentation
refusal, and unchanged original scheduling and cleanup checks.
These are synthetic mocks; the exact browser’s payload shape and actual phase
distribution remain untested locally.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
