---
title: Plugin Stylesheet Probes During Shell Assembly
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-148
  title: Plugin Stylesheet Probes During Shell Assembly
  date: '2026-12-04'
  hypotheses: [H29]
  subject:
    corpus: Synthetic non-Git folder with one small Markdown file
    corpus_files: 1
    host_system: macOS 26.5.2 arm64
    browser: None, in-process ASGI requests
  method:
    control: 25a02d2eb705794bbd11a85ae4fa87cb82795eab
    candidate: Stamped plugin stylesheet discovery, source digests in the samples
    runs_per_condition: 7
    interleaved: true
    record: exp-148-shell-samples.jsonl
    protocol:
      path: exp-148-protocol.txt
      sha256: 42a3db3b66a9dba3eb2c5aa4f49b463c228e02b88fe272b6a8494f633d4eb97b
  observations:
    - {phase: startup, scenario: primed-shell-first-request, condition: control, metric: plugin_config, unit: ms, statistic: median, sample_count: 7, value: 0.313375}
    - {phase: startup, scenario: primed-shell-first-request, condition: candidate, metric: plugin_config, unit: ms, statistic: median, sample_count: 7, value: 0.109250}
    - {phase: startup, scenario: primed-shell-first-request, condition: control, metric: entire_asgi_request, unit: ms, statistic: median, sample_count: 7, value: 145.607}
    - {phase: startup, scenario: primed-shell-first-request, condition: candidate, metric: entire_asgi_request, unit: ms, statistic: median, sample_count: 7, value: 125.626}
    - {phase: navigation_api, scenario: primed-shell-repeat-request, condition: control, metric: plugin_config, unit: ms, statistic: median, sample_count: 7, value: 0.212854}
    - {phase: navigation_api, scenario: primed-shell-repeat-request, condition: candidate, metric: plugin_config, unit: ms, statistic: median, sample_count: 7, value: 0.063979}
    - {phase: navigation_api, scenario: primed-shell-repeat-request, condition: control, metric: entire_asgi_request, unit: ms, statistic: median, sample_count: 7, value: 1.170896}
    - {phase: navigation_api, scenario: primed-shell-repeat-request, condition: candidate, metric: entire_asgi_request, unit: ms, statistic: median, sample_count: 7, value: 0.980355}
    - {phase: navigation_api, scenario: primed-shell-repeat-request, condition: control, metric: stylesheet_probes, unit: count, statistic: median, sample_count: 7, value: 18}
    - {phase: navigation_api, scenario: primed-shell-repeat-request, condition: candidate, metric: stylesheet_probes, unit: count, statistic: median, sample_count: 7, value: 0}
  verdict:
    decision: diagnostic
    primary_metric: stylesheet_probes
    reason: The current stamp supplies stylesheet membership, avoiding one filesystem probe per plugin while emitting identical plugin configuration.
---
# Plugin Stylesheet Probes During Shell Assembly

The installed-asset path checked `styles.css` on disk for each plugin on every shell
request.
Using the plugin’s existing stamp for both the URL and membership removed all 18
probes and emitted byte-identical plugin configuration in all seven pairs.
Live trees still refresh their stamps.
The unstamped fallback checks the stylesheet in a worker.

| Metric | Control, median (range), ms | Candidate, median (range), ms |
| --- | ---: | ---: |
| First plugin configuration | 0.313 (0.298–0.345) | 0.109 (0.105–0.132) |
| Repeat plugin configuration | 0.213 (0.204–0.231) | 0.064 (0.060–0.071) |
| First full ASGI request | 145.607 (122.028–155.755) | 125.626 (122.501–149.903) |
| Repeat full ASGI request | 1.171 (1.054–1.277) | 0.980 (0.879–1.100) |

Repeat figures summarize the 30-request median in each process.
The full-request ranges overlap.
The timed requests used the development environment, with its real asset trees primed
and held fixed to reproduce the installed asset-stamp regime.
The result measures server work in this regime.
It leaves the installed-wheel
[release comparison](exp-147-cli-0170-current-installed-release-comparison.md) open.

The [protocol](exp-148-protocol.txt) specifies the alternating order and measurements.
The [runner](exp-148-shell.py.txt) records the first request, each repeat, source
digests, and the untimed probe count and output digest in the
[raw samples](exp-148-shell-samples.jsonl).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
