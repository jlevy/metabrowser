---
title: CLI 0.14.0 Startup Fixes Compared With Main
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-129
  title: CLI 0.14.0 Startup Fixes Compared With Main
  date: "2026-11-28"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-22186749, corpus shape 2
    corpus_files: 258560
    corpus_dirs: 13180
    host_cpu: AMD EPYC 9V74, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, Linux 7.0.0-1020-azure, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI 0.14.0.dev1222+bebf846 wheel, bebf84608ba123ad29b7f2fb5433cd26c1c062b9"
    candidate: "Installed CLI 0.14.0.dev1229+62340bb wheel, 62340bb757119ca3dbcd98cba552dc4aa174f7c9"
    bytecode: cached
    protocol:
      path: exp-129-protocol.txt
      sha256: 6536c572f473b1eadb3182ff5855ecb201f2b1ed062ab2604e52f9dda12bdad5
    record: "../results/runs.jsonl labels exp-129-cli-014-62340bb75711-main and exp-129-cli-014-62340bb75711-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 193
      candidate_median: 158
      control_range: [172, 803]
      candidate_range: [156, 170]
      overlapping: false
    - metric: browser_ttfb_ms
      control_median: 27
      candidate_median: 23
      control_range: [21, 305]
      candidate_range: [15, 26]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 148
      candidate_median: 104
      control_range: [140, 948]
      candidate_range: [84, 112]
      overlapping: false
    - metric: browser_interaction_p95_ms
      control_median: 32
      candidate_median: 16
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 21
      candidate_median: 15
      control_range: [18, 26]
      candidate_range: [14, 16]
      overlapping: false
    - metric: walk_elapsed_ms
      control_median: 18930
      candidate_median: 18509
      control_range: [13778, 19466]
      candidate_range: [18016, 19179]
      overlapping: true
  verdict:
    decision: accepted
    primary_metric: browser_first_row_ms
    commit: 62340bb757119ca3dbcd98cba552dc4aa174f7c9
    reason: >-
      The startup changes passed every candidate hard budget, improved first row and
      first paint in every pair, and matched or improved interaction p95 in every pair.
      Backend rows and tallies matched exactly.
---
# CLI 0.14.0 Startup Fixes Compared With Main

**Accepted for merge.** Five interleaved installed-wheel pairs isolate the changes in
[PR #950](https://github.com/jlevy/metabrowser/pull/950) from changes already on main.
Every candidate capture passed the hard budgets.
First paint and first row improved in every pair.
Interaction p95 matched main in two pairs and improved in three.
Backend rows and tallies matched exactly.

| Metric | Main median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first row | 193 (172–803) | 158 (156–170) | 0/5 |
| Browser TTFB | 27 (21–305) | 23 (15–26) | 0/5 |
| First contentful paint | 148 (140–948) | 104 (84–112) | 0/5 |
| Browser interaction p95 | 32 (16–32) | 16 (16–32) | 0/5 |
| Backend first row | 21 (18–26) | 15 (14–16) | 0/5 |
| Browser inventory elapsed | 18,930 (13,778–19,466) | 18,509 (18,016–19,179) | 1/5 |

The first control passed capture admission but exceeded its first-row and blocking
percentage budgets. It remains in the comparison.
The same pair had the fastest control inventory and the only candidate inventory ratio
beyond tolerance. The other four candidate inventory timings improved slightly.

The stock comparator refused the distinct wheel environment fingerprints.
The installed dependency lists match after excluding the Metabrowser wheel itself.
The table uses recorded pair order and the shared corpus fingerprint.

[Protocol](exp-129-protocol.txt) · [Browser ledger](../results/runs.jsonl) ·
[Hosted comparison](https://github.com/jlevy/metabrowser/actions/runs/46211817784)

## Release Disposition Against 0.13.0

**Accepted for 0.14.0 with the measured interaction regression.**
[Experiment 128](exp-128-cli-014-viewport-compositing.md) retains its rejected relative
verdict. Interaction p95 was 16 ms on the control and 32 ms on the candidate in two of
five pairs. The other three pairs matched.
All candidate absolute budgets passed, and the maximum observed interaction was 48 ms
against the 200 ms hard limit.
Median first byte fell from 13 to 8 ms, first paint from 100 to 76 ms, and first row
from 116 to 114 ms.

In the headed Chrome virtual display measurement, slow interactions took an extra
refresh interval after paint.
Some occurred up to 864 ms after the canvas first appeared, after the initial draw had
finished.
Changing canvas contexts, delaying compositing, and simplifying the placeholder
did not produce a repeatable gain.
Reducing map detail removed visible paths without shortening the p95 tail.
The full overview retains those paths and its keyboard behavior.
Local WebKit verified geometry, pixels, and focus.
Its locked display prevented a presentation timing comparison.

Keep the overview intact and track the remaining presentation cost under `mb-5w2j`.
Revisit the tradeoff with repeatable visible-display measurements or a compositor change
that preserves the map output.
The original threshold and experiment verdict remain in force for later candidates.

[Previous release comparison](https://github.com/jlevy/metabrowser/actions/runs/46209306621)
·
[Canvas context comparison](https://github.com/jlevy/metabrowser/actions/runs/46210550790)
·
[Presentation timing by phase](https://github.com/jlevy/metabrowser/actions/runs/46212109751)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
