---
title: CLI 0.14.0 Early Candidate Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-121
  title: CLI 0.14.0 Early Candidate Compared With 0.13.0
  date: "2026-11-28"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-6738dbaf, corpus shape 2
    corpus_files: 258480
    corpus_dirs: 13180
    host_cpu: AMD EPYC 9V45, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, Linux 7.0.0-1020-azure, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI v0.13.0 wheel, 51ca65a3ecf58bee890ad9c8ec724c8f15840267"
    candidate: "Installed CLI 0.14.0.dev1197+a853d65 wheel, a853d65368546ade3ebcc4eca6f8dcfce1d599c9"
    bytecode: cached
    protocol:
      path: exp-121-protocol.txt
      sha256: 6d5ec3fb4c98a98a6c6f8eb7b55dad800cbeb26417023eea1dcae47f9b7f3cae
    record: "../results/runs.jsonl labels exp-121-cli-014-a853d6536854-v0130 and exp-121-cli-014-a853d6536854-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 149
      candidate_median: 160
      control_range: [122, 167]
      candidate_range: [155, 193]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 14
      candidate_median: 26
      control_range: [13, 19]
      candidate_range: [15, 29]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 96
      candidate_median: 128
      control_range: [88, 100]
      candidate_range: [96, 132]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16, 16]
      candidate_range: [32, 32]
      overlapping: false
    - metric: backend_first_row_ms
      control_median: 13
      candidate_median: 24
      control_range: [12, 27]
      candidate_range: [18, 25]
      overlapping: true
  verdict:
    decision: rejected
    primary_metric: browser_first_row_ms
    commit: a853d65368546ade3ebcc4eca6f8dcfce1d599c9
    reason: >-
      All candidate captures passed the absolute budgets. Time to the first HTTP response byte,
      p95 interaction latency, and backend time to first rows repeatedly exceeded 1.3 times
      control. The cause remains unresolved. The wheel environments differ.
---
# CLI 0.14.0 Early Candidate Compared With 0.13.0

**Rejected for release.** The early candidate passed every absolute browser budget.
Across five complete pairs, browser first rows stayed within the 1.3× tolerance.
Time to the first HTTP response byte, p95 interaction latency, and backend time to first
rows repeatedly crossed it.
The release comparison remains open.

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Early candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 149 (122–167) | 160 (155–193) | 0/5 |
| browser_ttfb_ms | 14 (13–19) | 26 (15–29) | 4/5 |
| browser_fcp_ms | 96 (88–100) | 128 (96–132) | 2/5 |
| browser_interaction_p95_ms | 16 (16–16) | 32 (32–32) | 5/5 |
| backend_first_row_ms | 13 (12–27) | 24 (18–25) | 4/5 |

The workflow installed each wheel with its own locked runtime dependencies.
Both ran against the same public project-10 corpus.
Each browser capture used a fresh visible profile and origin after the server answered
an HTTP readiness probe.
Pair order alternated.
The control in pair 1 missed the 80% trusted-input coverage requirement.
Its candidate capture remains in the ledger as an unpaired observation.
Pairs 2 through 6 supplied the browser comparison.
The backend comparison used its own five runs per build.
[Protocol](exp-121-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl)

The backend preserved the ordered rows and reported two tally differences.
Adding Lean advanced the file-type registry revision from 4 to 5 and changed its
fingerprint. Those expected metadata differences account for the backend equivalence
refusal. The browser comparator separately refused the different runtime dependency
environments.
The table describes the observed release-wheel timings; it cannot attribute
the differences to a code change or a dependency.
The rejected verdict applies to this exact candidate.
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46196273297)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
