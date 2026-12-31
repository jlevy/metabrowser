---
type: is
id: is-01mb568cmrp5kxb300j9pambgw
title: Diagnose failed Nightly checks and local startup and refresh races
kind: bug
status: in_progress
priority: 1
version: 4
spec_path: TODO.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1356
    at: 2026-12-31T05:24:20.960Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
created_at: 2026-12-31T04:38:13.911Z
updated_at: 2026-12-31T07:51:05.530Z
started_at: 2026-12-31T05:09:32.096Z
---
A9. Reproduce and fix identified GitHub smoke, layout, connectivity and timing failures. Exercise the targeted tests and trace remaining environment-specific errors.

## Notes

Intermittent Chrome failure on main at 4237c581a in CI 52924244837, job 163852186485. The Files tree returned before the README preview had mounted. Previous main passed the same test. The corrected wait in aeb00ebb5 preserves the offline assertions. The same run exposed the known layout failure mb-zy93, addressed by 34fec9f58. Both fixes passed the full #1356 job set at f0d58607b.
