---
title: Local Shell Responses During and After Inventory Scanning
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-139
  title: Local Shell Responses During and After Inventory Scanning
  date: '2026-11-30'
  hypotheses:
  - H57
  subject:
    corpus: Synthetic public project-10, corpus shape 2
    corpus_files: 270070
    corpus_dirs: 14100
    host_cpu: arm64, 10 logical CPUs; model not captured
    host_system: macOS 26.5.2, CPython 3.13.13, recorded high host load
    browser: None; server-only loopback HTTP
    cold: true
    power:
      low_power_mode: 1
      source: AC Power
  method:
    runs_per_condition: 5
    interleaved: true
    control: Published CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3
    candidate: CLI 0.15.0.dev85+92e9ada wheel, 92e9adacd47fed68e983382e7690755ad41879ba
    bytecode: cached
    protocol:
      path: exp-139-protocol.txt
      sha256: 8a723a2c48ff36056eb4770cb06b83776aba93911f17fa2846bba593c7f4e4c5
    record: exp-139-server-evidence.json
  observations:
  - phase: navigation_api
    scenario: shell-scanning
    condition: control
    metric: per_run_median_srv_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 4.25
  - phase: navigation_api
    scenario: shell-scanning
    condition: control
    metric: per_run_median_encode_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 1.5
  - phase: navigation_api
    scenario: shell-scanning
    condition: candidate
    metric: per_run_median_srv_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 4.1
  - phase: navigation_api
    scenario: shell-scanning
    condition: candidate
    metric: per_run_median_encode_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 1.5
  - phase: navigation_api
    scenario: shell-settled
    condition: control
    metric: per_run_median_srv_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 7.6
  - phase: navigation_api
    scenario: shell-settled
    condition: control
    metric: per_run_median_encode_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 3.1
  - phase: navigation_api
    scenario: shell-settled
    condition: candidate
    metric: per_run_median_srv_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 7.65
  - phase: navigation_api
    scenario: shell-settled
    condition: candidate
    metric: per_run_median_encode_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 3.1
  annotations:
  - kind: finding
    text: Five alternating pairs show overlapping server-response costs during scanning and after inventory completion.
  - kind: limitation
    text: Server-only Mac diagnostic with initial Low Power Mode enabled and high recorded load.
  verdict:
    decision: diagnostic
    primary_metric: srv_ms
    commit: 92e9adacd47fed68e983382e7690755ad41879ba
    reason: No consistent candidate server-response increase appeared in five matched runs per condition. Repeated
      requests, host load, power mode and a different corpus limit attribution.
---
# Local Shell Responses During and After Inventory Scanning

Five alternating pairs showed no consistent candidate increase in server response time
for `/view/`. Median server time across run medians was 4.25 → 4.10 ms during scanning
and 7.60 → 7.65 ms after inventory completion.
The test sent repeated loopback HTTP requests on one Mac.

## Builds, Corpus, and Host

Control was published CLI 0.14.0, source `b0c894fe71f927827b0a30ea9f366e3ad04f24d3`;
candidate was the reviewed Overview change at
`92e9adacd47fed68e983382e7690755ad41879ba`, packaged as `0.15.0.dev85+92e9ada`. The
[portable protocol](exp-139-protocol.txt) records both exact wheel hashes and the
original registration hashes.
Each run passed installed-wheel attestation, dependency-list equality, `uv pip check`,
and the CPython 3.13.13/native YAML parser checks.
Both conditions used one candidate-locked runtime with `ruamel.yaml.clib` 0.2.15 and
compiled bytecode.

The measured candidate and `996b8c10b0627d6f9c9e6a03e1800900bec079c4` have identical
`src/`, `apps/`, `pyproject.toml`, `uv.lock`, `package.json`, `package-lock.json`, and
`uv.toml`. The measured wheel was built and attested at `92e9ada`.

The synthetic public project-10 corpus contains copies of public source and installed
dependencies.
It had 270,070 visible files and 14,100 visible directories; its raw marker
reports 401,492 files and 38,891 directories.
The fingerprint remained
`75d0cdf0d9aa4c30313e970a1a0817c90cd08e53d624333de123c89d3c874416` through the warm-up
and all ten measured runs.
It differs from the hosted comparison corpus.

The host was macOS 26.5.2 on arm64 with ten logical CPUs.
Initial Low Power Mode was enabled; AC power was recorded before every measured run.
One-minute load averages across requests ranged from 8.718 to 20.964. The local pre-push
suite had exited before measurement.
Power mode was captured once at campaign start.

## Sequence and Setup Deviation

An unmeasured control scan and corpus fingerprint preceded five fresh-server pairs.
Order alternated control/candidate and candidate/control.
Active samples recorded inventory progress before and after each request; ten
completion-boundary samples remain separate.
Each run then waited two seconds and captured ten settled requests at quarter-second
intervals. The inherited harness fingerprinted after each run and stopped only its own
server. All eleven used ports, including warm-up, were closed at completion.

The first setup attempt exited before launching a server or recording an HTTP sample.
The driver had combined the `uv` environment banner on stderr with JSON stdout.
A preserved amendment separated those streams, retained both in logs, and changed no
measurement condition.
The original protocol and driver, failure log, amended protocol and measured driver
remain byte-for-byte in the durable local archive.
All ten measured runs are retained.
The summary script was added while the campaign ran; it implements the registered
per-run statistics without filtering observations.

## Per-Run Measurements

Each cell below is a run median followed by its full request range, in milliseconds.
Counts are requests within each server run.
The [portable evidence](exp-139-server-evidence.json) retains all 122 active, ten
transition, and 100 settled samples, their progress and host-load readings, and the
derived summaries.

| Pair | Order | Condition | Active n | Active srv | Active encode | Settled n | Settled srv | Settled encode |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | C→N | control | 12 | 4.15 (3.7–40.7) | 1.50 (1.5–3.4) | 10 | 7.45 (4.4–19.5) | 3.10 (1.5–3.1) |
| 1 | C→N | candidate | 12 | 4.05 (3.5–59.4) | 1.50 (1.5–3.3) | 10 | 7.65 (4.8–24.9) | 3.10 (1.8–3.1) |
| 2 | N→C | control | 12 | 4.40 (3.4–50.8) | 1.50 (1.5–2.8) | 10 | 7.65 (5.5–29.8) | 3.10 (2.1–3.2) |
| 2 | N→C | candidate | 12 | 4.10 (3.8–48.6) | 1.50 (1.5–2.8) | 10 | 7.70 (5.7–25.5) | 3.10 (1.9–3.2) |
| 3 | C→N | control | 12 | 4.25 (3.6–7.2) | 1.50 (1.5–1.6) | 10 | 7.60 (3.5–27.7) | 3.10 (1.5–3.1) |
| 3 | C→N | candidate | 13 | 4.00 (3.3–40.7) | 1.50 (1.5–2.7) | 10 | 6.35 (3.5–23.9) | 2.40 (1.5–3.3) |
| 4 | N→C | control | 13 | 4.40 (3.6–27.0) | 1.50 (1.5–1.5) | 10 | 7.40 (3.9–28.3) | 3.05 (1.5–3.2) |
| 4 | N→C | candidate | 12 | 4.60 (3.7–34.2) | 1.50 (1.5–3.9) | 10 | 7.75 (7.1–29.8) | 3.10 (2.0–3.2) |
| 5 | C→N | control | 12 | 3.90 (3.6–8.2) | 1.50 (1.5–1.6) | 10 | 7.80 (5.2–17.2) | 2.80 (1.5–3.1) |
| 5 | C→N | candidate | 12 | 4.15 (3.4–39.7) | 1.50 (1.5–4.0) | 10 | 7.60 (4.2–22.1) | 3.10 (1.7–3.1) |

C denotes control and N denotes candidate.
Inventory scans completed in 11.511–12.660 seconds.
Individual server intervals ranged from 3.3 to 59.4 ms during scanning and 3.5 to 29.8
ms after settling.

| Pair | Active srv ratio | Settled srv ratio |
| --- | ---: | ---: |
| 1 | 0.976 | 1.027 |
| 2 | 0.932 | 1.007 |
| 3 | 0.941 | 0.836 |
| 4 | 1.045 | 1.047 |
| 5 | 1.064 | 0.974 |

Ratios are candidate/control within each pair.
Their medians were 0.976 during scanning and 1.007 after settling.
Encoding medians across run medians were 1.50 → 1.50 ms active and 3.10 → 3.10 ms
settled. Corresponding client time-to-headers medians were 5.079 → 4.977 ms and 9.185 →
9.252 ms. Medians of the per-run `srv - encode` remainder medians were 2.75 → 2.60 ms
active and 4.50 → 4.55 ms settled.

## Interpretation and Evidence

Settled responses had higher median server times in both builds, including their
encoding intervals.
The test changes inventory state and request cadence between regimes.
It records wall time, so thread CPU and executor-phase attribution remain open.

The hosted release comparison measures the first browser navigation and applies the
[standard publishing gate](../../../docs/dev-publishing.md).
The earlier first-byte crossings still need attribution.

The full raw archive is retained under
`.bench/release-comparisons/local-shell-wait-v0140-to-92e9adacd47fed68e983382e7690755ad41879ba-exp139/`.
Its SHA-256 manifest covers the exact original and amended protocols, both drivers,
measured wheels, setup failure, server logs, dependency attestations, source
configuration, and all results.
Public evidence contains synthetic-corpus readings and portable paths only.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
