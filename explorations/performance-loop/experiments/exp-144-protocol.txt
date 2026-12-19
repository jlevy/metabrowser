# CLI 0.16.0 Interaction Endpoint Diagnostic

Experiment 143 measured interaction p95 of 16 milliseconds on published 0.15.0 and 32
milliseconds on the candidate twice in candidate-first matched pairs.
Experiment 144 diagnoses the observation using the endpoint driver from experiment 142
and the installed wheel procedure from experiment 143.

## Frozen conditions

The published control source is `32575b57390ddebaa082075b5107aa966fba7f55` and wheel
SHA-256 is `917f477a04feb03379ec100d89f0227a78e1aaef2d6f79913291925a7cc491c2`. The
candidate source is `541f4ddb73fc014fc868f09ecffc21ec10d5b3e7` and wheel SHA-256 is
`8356bfc8d5f851df6b400ba99095afce2da935b7ba279a5275a2627eeea20575`. Each has its own
checked, locked dependency set as shipped.
Both A/A roles use the very same candidate executable and environment.
Compare relative results within this runner’s public project-10 corpus.
All captures use fresh servers, ports and Chrome profiles after warming one initial
control traversal.

Chrome is headed under Xvfb on Ubuntu 24.04. The exact Chrome 158.0.8127.36 revision is
`14d6f648e8cd7ad750a4044200ce94d3321be260`. Use the standard 1600×1040 viewport and the
existing trusted 3 px startup pulse, which toggles only the sentinel’s paint.
The product startup milestones and standard profile export stay in the existing capture
driver.
The diagnostic reads the sentinel’s native node and top-frame IDs after the final
pulse settles and before the existing removal.
The derived probe records two clock reads around the existing profile snapshot.
The observer records its delivery time and source for each batch.
The recorder receives the unchanged standard profile fields.

Start with two blocks of one A/A and one A/B pair.
Block 1 runs A/B (control, candidate) then A/A (candidate-a, candidate-b). Block 2 runs
A/A in reversed order then A/B in reversed order.
Each pair gets one same-order replacement if an arm’s capture or sidecar attribution is
refused. The retained evidence shows all attempted arms and their normalized records.
A timing crossing does not trigger a replacement.

A single DOM read after the profiled input window records the folder Overview bounds,
file-link decoration count, and each TOC’s named container width.
These counts establish whether the relevant surfaces were mounted.
They do not time any decoration work.

## Measurement and Interpretation

Require the same nonce, frozen wheels, browser revision, successful standard profile
record, unique page/trace clock mapping, and intact bounded trace.
Use the `latency`, `devtools.timeline` and `blink.user_timing` event families.
Request those three trace categories explicitly.
The list reported before navigation can be empty while renderer categories are
registering. The driver keeps raw trace events and observer entries with explicit
overflow and protocol data-loss evidence.
Perform endpoint analysis on the retained complete pairs.

Match each profiler-visible interaction event to a unique native Event Timing event and
typed processing interval using the sentinel’s node, top frame, interaction ID, type,
and aligned clock. Check Chromium’s 8 ms rounding and reconstruct the standard profiler
gesture count and p95 before interpreting unrounded durations.
For each observed gesture, use the largest duration among its matching native events.
Record exact input delay, processing time, time after processing, and whether the native
endpoint carried explicit fallback or the browser’s presentation feedback.
Use the profiler’s ordered index `min(n - 1, floor(0.95 × n))` for each capture.
Report rounded and exact p90 and p95, input, processing and post-processing times for
the corresponding gestures, sample counts, paired order, frame intervals and long-frame
counts when identifiable.
Separate each A/B order from the same-wheel A/A order.
Retain all attempted captures.
Trace intervals with no provable match stay unattributed.

The synthetic capability capture on this Chrome revision validated exact endpoint and
fallback classification.
Legacy JSON export omits the full native frame-flow link.
Browser presentation feedback and time after processing cannot identify physical scanout
or isolate a compositor-only delay.
Tracing and the additional observer can affect scheduling.
Four complete pairs can localize discrepancies and reveal same-wheel variation.
Release acceptance still requires the standard comparison evidence and a disposition for
each repeated relative timing miss.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
