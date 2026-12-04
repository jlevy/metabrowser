---
type: is
id: is-01m8z9rp1vgehzde590jtczztp
title: "CI: classify final golden shard cancellation after passing tests"
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z21dggyxv1pfh3x1n1vwr2
hold: null
hold_until: null
created_at: 2026-12-04T01:12:43.322Z
updated_at: 2026-12-04T01:13:11.395Z
started_at: 2026-12-04T01:13:11.394Z
---
PR #1066 exact head 234a2eebb75ba15fe313a36520e07b005c4f2112, run 47239630880, golden/serial shard 2/3 job 144728217311. All 57 goldens (440 commands) passed in 101.1 s, all 35 serial process-group tests passed in 44.83 s, and all action cleanup logged completion. Last line is runner Cleaning up orphan processes at 01:03:58 UTC, after 01:00:55 runner start. Structured annotation reports the configured 5m job cap; final metadata cancelled at 01:08:45. No source/test assertion failure. One focused retry of this job and dependent ci-ok is authorized; preserve passing shards and investigate if it repeats.
