---
title: CLI 0.15.0 Interaction Phase Diagnosis
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-136
  title: CLI 0.15.0 Interaction Phase Diagnosis
  date: "2026-11-30"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-7f97ec9c, corpus shape 2
    corpus_files: 259320
    corpus_dirs: 13180
    host_cpu: Intel Xeon 6975P-C, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3"
    candidate: "Installed CLI 0.15.0.dev82+2a1cb33 wheel, 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1"
    bytecode: cached
    protocol:
      path: exp-136-protocol.txt
      sha256: 93e55a1e9d5afc250e95e6b82a5316459a23e0133ab13280fdd0f07f3e29558d
    record: "../results/runs.jsonl labels exp-136-cli-0150-2a1cb338a9a5-v0140 and exp-136-cli-0150-2a1cb338a9a5-candidate"
  observations:
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: control
      metric: per_capture_interaction_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 16
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: candidate
      metric: per_capture_interaction_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 16
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: control
      metric: per_capture_input_queue_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 0.5
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: candidate
      metric: per_capture_input_queue_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 0.7
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: control
      metric: per_capture_handler_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 0.1
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: candidate
      metric: per_capture_handler_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 0.1
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: control
      metric: per_capture_estimated_post_handler_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 16
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: candidate
      metric: per_capture_estimated_post_handler_p95_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 16
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: control
      metric: catalog_apply_total_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 666
    - phase: browser_rendering
      scenario: startup-interaction-phase
      condition: candidate
      metric: catalog_apply_total_ms
      unit: ms
      statistic: median
      sample_count: 5
      value: 653
  verdict:
    decision: diagnostic
    primary_metric: browser_interaction_p95_ms
    commit: 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1
    reason: >-
      Raw sentinel gestures reproduce every admitted profiler count and p95. The repeated interaction crossings are in the estimated post-handler interval, with no matching queue or handler increase and overlapping catalog costs. Repeated first-byte misses also persist. These clocks narrow the investigation but establish neither a rendering cause nor a release waiver.
---
# CLI 0.15.0 Interaction Phase Diagnosis

The raw event records reproduce every admitted profiler count and p95. In the two
matched pairs where interaction p95 rose from 16 to 32 ms, the additional interval was
after handling, with no corresponding input-queue or handler increase.
Catalog-processing costs overlapped.
This narrows the investigation to the interval before the next rendered update; it does
not identify a rendering cause or clear the release hold.
First-byte time also crossed the relative tolerance repeatedly.

## Provenance and Admission

[Run 46379370177](https://github.com/jlevy/metabrowser/actions/runs/46379370177), job
`141714501822`, completed successfully under driver
`2950672bf34923c30308903ccfb9098d5d2d5dc7`. The [protocol](exp-136-protocol.txt) is the
exact workflow committed before measurement.
Control was published 0.14.0, source `b0c894fe71f927827b0a30ea9f366e3ad04f24d3`, wheel
SHA-256 `b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`. Candidate
was `0.15.0.dev82+2a1cb33`, source `2a1cb338a9a53d22846932d7b0fdc00b3cf813b1`, wheel
SHA-256 `487cb5ea08ef920186eaef0fc0239ee4c7d72b5dad1d849d759da6c0459b7e6e`.

The public project-10 corpus had 259,320 inventory files, 13,180 directories, and
fingerprint `dbe11bf62920722aacb7e7bd4a1d642a4de45120db5e5b1637497007db73f8f4`. The
AWS-hosted runner used Node 24.18.0 and uv 0.11.26, with the image, CPU, and Chrome
identified in the frontmatter.
Neither installed wheel was modified.
The backend used each build’s locked environment; the browser comparison switched wheels
in one environment constrained by the candidate’s lock.

The driver installed a passive Event Timing observer before document scripts, retained
sentinel-event fields and Navigation Timing in raw captures, and removed only the two
diagnostic additions before standard recording.
The artifact retains the generated probe and capture driver with checked hashes.
The first control capture was refused for insufficient trusted-input coverage.
All 11 admitted records remain: five control and six candidate.
Pairs 2–6 provide five complete pairs; the unpaired candidate is excluded from paired
statistics but retained in generated per-label summaries.
Every admitted candidate passed the hard gates.
Five backend pairs preserved ordered rows and tallies with zero differences.

## Event Reconstruction and Phase Results

The analysis selects positive interaction identities with a sentinel-target event in the
profiler’s window. It groups each identity’s events and retains the first entry with the
maximum duration, matching the production profiler’s strict greater-than update rule.
Its percentile uses the same sorted-array index as the profiler.
All 11 captures match both the retained gesture count and interaction p95 exactly, with
no non-sentinel gesture in the analyzed window.

For each selected entry:

- Input queue is `processingStart - startTime`.
- Handler time is `processingEnd - processingStart`.
- Estimated post-handler time is `startTime + duration - processingEnd`.

The last quantity inherits the Event Timing API’s 8 ms duration rounding; it is not an
independent high-resolution presentation timestamp.
The observer threshold is 16 ms, so the distribution excludes shorter events.
These constraints are part of the
[Event Timing specification](https://www.w3.org/TR/event-timing/). The analysis keeps
the computed residual without clipping it.

| Pair | Gesture p95, control → candidate | Queue p95 | Handler p95 | Estimated post-handler p95 |
| --- | ---: | ---: | ---: | ---: |
| 2 | 32 → 16 ms | 0.4 → 1.0 ms | 0.1 → 0.1 ms | 31.5 → 15.9 ms |
| 3 | 16 → 32 ms | 0.5 → 0.7 ms | 0.1 → 0.1 ms | 15.9 → 31.8 ms |
| 4 | 16 → 16 ms | 0.7 → 0.3 ms | 0.1 → 0.1 ms | 16.0 → 16.0 ms |
| 5 | 16 → 16 ms | 0.5 → 0.7 ms | 0.1 → 0.1 ms | 15.9 → 16.0 ms |
| 6 | 16 → 32 ms | 1.7 → 0.5 ms | 0.1 → 0.1 ms | 16.0 → 31.8 ms |

Each column is its own percentile distribution, not an additive decomposition of one
percentile-ranked event.
The individual slow events support the same attribution: pair 3’s candidate had six slow
gestures among 66, five at 32 ms and one at 40 ms; pair 6 had seven among 64, all at 32
ms. Their queue times were at most 1.0 ms and handler times at most 0.2 ms.
Slow gestures occurred during startup and late loading, including final pointer-up
events, so attribution must inspect the tail as well as the initial render.

## Catalog Work and Remaining First-Byte Hold

For `knownFileCatalog:applyCatalogChange`, control total time had median 666 ms and
range 631–687 ms, versus candidate median 653 ms and range 631–674 ms.
The largest individual slice per capture had median 4 ms for both builds, with ranges
4–5 and 4–6 ms. The recorded totals do not support an increase in this JavaScript work.
They do not provide the task-level alignment needed to connect any slice to a delayed
presentation, nor do they cover uninstrumented layout or paint cost.

First-byte time exceeded 1.3× in three pairs.
Existing server clocks place most of the added wait inside middleware, outside encoding:

| Pair | First byte, control → candidate | Middleware wall time | Encoding within middleware |
| --- | ---: | ---: | ---: |
| 2 | 8 → 23 ms | 5.6 → 18.8 ms | 1.4 → 1.4 ms |
| 4 | 14 → 20 ms | 10.1 → 14.9 ms | 1.7 → 1.4 ms |
| 5 | 9 → 27 ms | 5.1 → 23.8 ms | 1.4 → 1.4 ms |

Request start stayed between 1.6 and 2.4 ms in these captures.
The clocks still do not separate middleware execution, filesystem waiting, executor
queueing, and scheduling.
A browser rendering optimization cannot be represented as resolving this separate hold.
The other browser and backend metrics had no matched crossing above 1.3×.

## Interpretation and Limits

Together with the same-wheel variation in
[experiment 135](exp-135-cli-0150-same-wheel-interaction-control.md), these results
support testing a narrowly isolated rendering change and tracing frame work.
They do not prove that hidden Overview content, any particular CSS rule, or the
compositor caused the interval.
The artifact contains event phases and aggregate labels, not a complete browser task and
frame trace. Observer overhead was not isolated, and duration rounding prevents fine
presentation-time claims.

Preserve both the interaction and first-byte holds from this diagnostic.
A targeted variant needs its own exact measurements and a subsequent standard
previous-release comparison.
Neither an unchanged aggregate median nor a successful workflow exit overrides repeated
matched-pair misses.

Artifact `15357944353`, `cli-0150-exp-136-2a1cb338a9a53d22846932d7b0fdc00b3cf813b1`,
preserves the raw event records, generated diagnostic scripts, backend results,
manifest, and host metadata.
The repository’s durable `.bench/` evidence directory retains that artifact and the
reproducible grouping analysis.
The protocol, admitted ledger, and this record preserve the public evidence without
copying machine paths from raw captures.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
