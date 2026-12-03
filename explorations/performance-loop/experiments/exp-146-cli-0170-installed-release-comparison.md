---
title: CLI 0.17.0 Installed Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-146
  title: CLI 0.17.0 Installed Release Comparison
  date: '2026-12-03'
  hypotheses:
    - H57
  subject:
    corpus: Public project-10, tree-93d78872, corpus shape 2
    corpus_files: 262640
    corpus_dirs: 13260
    host_cpu: AMD EPYC 9V74 80-Core Processor, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261129.29.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.88 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 6
    interleaved: true
    control: Installed published CLI 0.16.0, 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
    candidate: Installed CLI 0.17.0.dev224+69d2381, 69d2381018f81f669f5ec5c80e8721892a96a436
    bytecode: cached
    protocol:
      path: exp-146-protocol.txt
      sha256: 8bc54409be9a2ca8ded371047a75ef94aaf99804dabb9175d5562745fccddd27
    record: ../results/runs.jsonl labels exp-146-cli-0170-69d2381018f8-v0160 and
      exp-146-cli-0170-69d2381018f8-candidate
  results:
    - metric: browser_ttfb_ms
      control_median: 22.5
      candidate_median: 22.5
      control_range:
        - 15
        - 33
      candidate_range:
        - 12
        - 26
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 94
      candidate_median: 98
      control_range:
        - 88
        - 128
      candidate_range:
        - 88
        - 112
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 161.5
      candidate_median: 163.5
      control_range:
        - 150
        - 197
      candidate_range:
        - 149
        - 172
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 32
      candidate_median: 16
      control_range:
        - 16
        - 32
      candidate_range:
        - 16
        - 16
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 18711
      candidate_median: 19024
      control_range:
        - 18088
        - 19308
      candidate_range:
        - 18104
        - 19431
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 3127
      candidate_median: 3138
      control_range:
        - 3118
        - 3149
      candidate_range:
        - 3125
        - 3155
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 14
      candidate_median: 14
      control_range:
        - 13
        - 15
      candidate_range:
        - 12
        - 14
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 9680
      candidate_median: 9784
      control_range:
        - 9640
        - 9823
      candidate_range:
        - 9610
        - 9877
      overlapping: true
    - metric: backend_tally_overlap_tally_ms
      control_median: 1086.2
      candidate_median: 1082.2
      control_range:
        - 1080.5
        - 1097.3
      candidate_range:
        - 1054.3
        - 1170.5
      overlapping: true
  verdict:
    decision: accepted
    primary_metric: browser_first_row_ms
    commit: 69d2381018f81f669f5ec5c80e8721892a96a436
    reason: The browser gate passes and no deciding metric has a repeatable crossing beyond 1.3x. All
      backend rows and other tally values match, with no missing fields or responsiveness failures.
      The release assessment accepts only the intended registry revision and fingerprint change
      from the documented Markdown color update. The raw workflow failure and stock backend
      valid:false remain preserved.
---
# CLI 0.17.0 Installed Release Comparison

The candidate passes this rough-cut release comparison with explicit acceptance of the
intended file-type registry metadata change.
All 12 admitted browser captures passed the standard hard budgets, and no deciding
metric had a repeatable slowdown beyond 1.3×. One first-byte crossing cleared its
prescribed same-order retry.

The
[hosted workflow](https://github.com/jlevy/metabrowser/actions/runs/47216071886/job/144645804975)
finished with **failure**, and all five stock backend comparisons retain `valid: false`.
Their only differences are the file-type registry revision and fingerprint changed by
the Markdown color update.
Those two differences meet the
[release checklist](../../../docs/dev-publishing.md#release-checklist) allowance for
intentional response changes documented in the release changelog.
No validator result was rewritten, no gate was relaxed, and no second campaign was run.

## Method and Identities

The [preregistered protocol](exp-146-protocol.txt) ran at diagnostic commit
`d59e91c58e2d68fc9246c628c3d88eac6a5f62ed`. Its parent is the exact candidate
`69d2381018f81f669f5ec5c80e8721892a96a436`. The isolated diagnostic branch retains the
reviewed backend helper and paired analyzer byte for byte from
`5cba6fb0bb2e6643c0f50eb7d1edca12393b1558`, with their action and tool pins, capture
instrumentation, budgets, alternating order, retry rules, and 90-minute cap.

The control was the actual published `metabrowser-0.16.0-py3-none-any.whl`, source
`86902f246ac4d6b2ca93155d17d38fd1f3d42bb6`, SHA-256
`4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795`. Official PyPI
metadata was checked before launch and again on the runner; downloaded bytes matched
that digest. The candidate was built once from its clean locked source without build
isolation: `metabrowser-0.17.0.dev224+69d2381-py3-none-any.whl`, SHA-256
`5c728bd1e0fbcb97c611547aae830ac158894a63dedc62cf29835bf8f5b6cfbc`. Both ran as
installed console scripts with compiled bytecode and checked versions.
Installed-wheel attestation ran at serve and record time.

The two sources have identical `uv.lock` and `uv.toml`. Browser arms used one fresh
dependency environment and replaced only Metabrowser between arms; the ordinary
comparator passed its environment check.
Backend arms used separate environments from each product’s lock.
The campaign used a fresh public project-10 corpus, shape 2, with 262,640 visible files
and 13,260 visible directories, label `tree-93d78872`, and fingerprint
`21622e0ce9103b1b61bc2ce61597c78c96a60567ef40bcb9fe788ff1f38951ae`. Its unfiltered
corpus marker records 390,572 files and 37,601 directories; the backend fingerprint also
counts that marker. No samples were pooled with another corpus or host.

The four-vCPU AMD EPYC 9V74 runner used Ubuntu image `20261129.29.1`, CPython 3.13.14,
Chrome 158.0.8127.88, Node 24.18.0 and uv 0.11.26. The CPU, Ubuntu image and Chrome
patch differ from experiment 145; the Python, Node and uv versions match.
Each browser capture used a fresh server, origin and visible headed Xvfb Chrome profile
at 1600 × 1040 after the warm-up traversal, with the unchanged trusted-input pulses
across loading and settle.

## Paired Results

The table gives median and range in milliseconds.
The final column counts candidate observations strictly above their adjacent control by
1.3×. Browser pairs 1–5 are the originals; pair 6 is the prescribed control-first retry
of pair 3. All attempts were admitted, giving six complete browser pairs and five
alternating backend pairs.

| Metric | Published 0.16.0, ms | Candidate, ms | Pairs Above 1.3× |
| --- | ---: | ---: | ---: |
| First byte | 22.5 (15–33) | 22.5 (12–26) | 1/6 |
| First contentful paint | 94 (88–128) | 98 (88–112) | 0/6 |
| First directory row | 161.5 (150–197) | 163.5 (149–172) | 0/6 |
| Interaction p95 | 32 (16–32) | 16 (16–16) | 0/6 |
| Browser inventory | 18,711 (18,088–19,308) | 19,024 (18,104–19,431) | 0/6 |
| CLI spawn to serving | 3,127 (3,118–3,149) | 3,138 (3,125–3,155) | 0/5 |
| Backend first row | 14 (13–15) | 14 (12–14) | 0/5 |
| Backend inventory | 9,680 (9,640–9,823) | 9,784 (9,610–9,877) | 0/5 |
| Tally under concurrent reads | 1,086.2 (1,080.5–1,097.3) | 1,082.2 (1,054.3–1,170.5) | 0/5 |

Pair 3’s first byte changed from 15 to 21 ms (1.4×); its same-order retry, pair 6,
changed from 22 to 13 ms (0.591×). Pair 4’s 20 to 26 ms is exactly the 1.3× boundary.
Every other browser deciding metric stayed within tolerance.
All ranges overlap, including interaction p95 at the shared 16 ms boundary, so this
round makes no precise speedup claim.

The workflow skips its backend retry branch when the stock backend status is nonzero.
Independent arithmetic confirmed that no backend deciding metric crossed the registered
tolerance in any original pair, so no backend timing retry was due:

| Backend Metric | Largest Candidate/Control Ratio |
| --- | ---: |
| spawn_to_serving | 1.011867× |
| first_row | 1.076923× |
| index_done | 1.020351× |
| tally_overlap_tally_ms | 1.083295× |

## Correctness and Scoped Equivalence

All five stock backend reports have no process errors, an unchanged corpus, zero
ordered-row differences, and no missing required fields.
Each complete tally comparison reports exactly two differences:
`file_type_registry.revision` changes from 5 to 6, and `file_type_registry.fingerprint`
changes from `526dd932ae6bbed9e2e5e4a2d134b3f4aeacf9abcb6a156a9f3b94724c16708c` to
`543bdc2b720f4c582a4e6df8c815fb0408a6fa39b9e52629fa18db2d8b3513c6`. There are no
unrelated tally differences.

Those identities exactly match each source’s checked
`src/metabrowser/data/file-rollup-format/recommended-file-types.json`.
[Commit e00e6be](https://github.com/jlevy/metabrowser/commit/e00e6be1143299c16c21dcb8d5d44137c999746a)
changes the TOML registry revision and Markdown’s hue, lightness rank and explanatory
deviation. The generated JSON differs only in those family values and the
revision/fingerprint.
The registry schema remains `file-type-registry-v5` with schema version 5;
classification declarations, extensions, groups and kinds are unchanged.
The candidate’s `changelog.d/mb-d4pz.md` describes the intended darker link-blue
Markdown icons.

The frozen stock comparator compares the entire tally response.
Its `normalise` only sorts object keys, and its recursive comparison preserves arrays,
value types and nested schema fields.
The reports’ two differences are below its diagnostic cap of 25, so that cap did not
truncate an unknown set.
The stock reports retain the exhaustive comparison results rather than the original
complete response bodies.
This record audits those results and the exact source schemas; it does not claim a fresh
full-body replay.

Every backend arm retained positive progress samples under competing tally work and no
overlap/request errors.
The largest progress response was 48.0 ms for the control and 71.5 ms for the candidate,
within the unchanged stock responsiveness boundary.
The stock invalid verdict remains intact because its checker cannot infer that the
registry metadata change was deliberate.
The release checklist’s documented response-change acceptance accounts for exactly those
two fields.

## Hard Budgets and Evidence

The ordinary browser comparator reports
`PASS — evidence is admissible and every hard responsiveness budget passed`. Independent
arithmetic checked every hard metric against the candidate source’s
`performance-budgets.toml` for all 12 normalized records.
Both conditions passed.
Candidate maxima were 32 ms for captured interaction, 172 ms for first directory row, 8
ms for inventory delivery callbacks, and 3.8% for inventory delivery work.
All captured long-task maxima were zero.
Correctness, visibility, trusted-input coverage, settled fetches, catalog completeness,
delivery attribution and startup budgets passed.
The shared roadmap misses, HTTP 4xx and frame reservation, remain reported targets.

[Artifact 15780189927](https://github.com/jlevy/metabrowser/actions/runs/47216071886/artifacts/15780189927)
was verified against the service ZIP SHA-256
`83844a863a5aeb9889af3c8f27c751aad280982b7c50e6e77699950b4c87ebe5` and all 99 member
hashes. Its protocol bytes match the preregistration, SHA-256
`8bc54409be9a2ca8ded371047a75ef94aaf99804dabb9175d5562745fccddd27`; both reviewed
helpers match too. The local evidence archive is `.bench/cli-0170-release/exp-146/`,
retaining the original ZIP, full job log, raw captures, normalized ledger, stock backend
failures, pair and retry mappings, environment/source manifests, and independent
integrity, equivalence and gate arithmetic.
The committed ledger appends all 12 admitted records verbatim.
The generated report summarizes six admitted arms per condition.

The release preparation also includes the
[onboarding changes](https://github.com/jlevy/metabrowser/pull/1059). The only Python
source change after the measured candidate is CLI help text.
The served routes, renderers, and startup work measured here are unchanged.

The measured performance and hard gates qualify the candidate, with the intended
registry metadata differences explicitly accepted and the failed automation preserved as
evidence.
Final publication still depends on the release owner’s exact release commit and
notes approval.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
