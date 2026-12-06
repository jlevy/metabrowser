---
type: is
id: is-01m8yysaepqc6z0hzd3g0t2145
title: Measure live tail throughput and latency against existing log viewers
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
delegate: codex@spud10.local
labels:
  - streaming
dependencies: []
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
hold: null
hold_until: null
created_at: 2026-12-03T22:00:49.877Z
updated_at: 2026-12-06T18:19:45.858Z
started_at: 2026-12-06T18:16:49.220Z
---
Compare time to first record, append latency, throughput, CPU, and memory with tail and lnav. Include multiple active sessions, structured Markdown and JSON, rotations, and historical ranges.

## Notes

Final-review disposition for stack 1064: measure the shared Tail reader on dense short records and large lines, and measure browser layout and paint for the maximum retained wrapped window. Record the workload, observed cost, and chosen bounds beside the constants in follow_file.py and log_tail/tail-view.js. The existing deterministic bounds and hosted tests qualify initial review while this controlled comparison remains open.
