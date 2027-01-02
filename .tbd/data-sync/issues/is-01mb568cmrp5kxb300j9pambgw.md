---
type: is
id: is-01mb568cmrp5kxb300j9pambgw
title: Diagnose failed Nightly checks and local startup and refresh races
kind: bug
status: in_progress
priority: 1
version: 5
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
updated_at: 2027-01-02T03:23:04.900Z
started_at: 2026-12-31T05:09:32.096Z
---
A9. Reproduce and fix identified GitHub smoke, layout, connectivity and timing failures. Exercise the targeted tests and trace remaining environment-specific errors.

## Notes

Intermittent Chrome failure on main at 4237c581a in CI 52924244837, job 163852186485. The Files tree returned before the README preview had mounted. Previous main passed the same test. The corrected wait in aeb00ebb5 preserves the offline assertions. The same run exposed the known layout failure mb-zy93, addressed by 34fec9f58. Both fixes passed the full #1356 job set at f0d58607b.

2027-01-02 update: Nightly checks are green again after PR #1356 merged (06b21e541) — runs 52966433255 (2026-12-31, e5e3153) and 53139854470 (2027-01-01, d049226) both passed 42/42 jobs. Closed GitHub issue #1187 (https://github.com/jlevy/metabrowser/issues/1187#issuecomment-8297735014). Follow-up to auto-close [Nightly] CI failure on recovery tracked in mb-rtyc. Leaving mb-13d3 in_progress for owner/release-qualification sign-off on its parent.
