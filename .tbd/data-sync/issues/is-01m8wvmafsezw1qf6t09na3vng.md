---
type: is
id: is-01m8wvmafsezw1qf6t09na3vng
title: Explain the repeatable browser interaction p95 miss in CLI 0.16.0
kind: bug
status: in_progress
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47016891963
    at: 2026-12-03T02:28:58.304Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47020390652
    at: 2026-12-03T02:41:36.292Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8qhwdxrsqcjym8wvahfv6na
hold: null
hold_until: null
created_at: 2026-12-03T02:27:11.480Z
updated_at: 2026-12-03T02:41:36.293Z
started_at: 2026-12-03T02:28:57.074Z
---
The exact 0.16.0 candidate at 541f4ddb measured browser interaction p95 of 32 ms versus the 0.15.0 control at 16 ms in exp-143 pair 6 and its registered same-order retry pair 8. Both put the candidate first and record a 16 ms median within captures. All candidate hard budgets pass. Stock backend rows, tallies and progress are equivalent. Compare the event delay, handler and presentation phases with exact-endpoint A/B and identical-wheel A/A on tagged installed artifacts. Report any scoped code-path cause and treat any remaining repeatable miss as a release hold until explained or explicitly accepted.
