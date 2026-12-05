---
type: is
id: is-01m93n1brf9avndr2gsmxswjwp
title: Quantify native highlighting and diff interaction costs
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47486675451/artifacts/15919697427
    title: Full highlighting, layout and intraline diff rows
    at: 2026-12-05T17:47:51.355Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-12-05T17:46:39.758Z
updated_at: 2026-12-05T17:50:17.208Z
started_at: 2026-12-05T17:50:17.208Z
---
Account for all failed highlight, diff layout and diff intraline rows. Document absolute latency by user journey, repeatability, timer precision, observer overhead and coexistence of small per-operation costs with possible aggregate blocking. Preserve original metric verdicts and identify focused fixes only where a user-visible effect is measured. Use fixed independent confirmation for any treatment.
