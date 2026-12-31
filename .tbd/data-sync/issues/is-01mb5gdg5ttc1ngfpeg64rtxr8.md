---
type: is
id: is-01mb5gdg5ttc1ngfpeg64rtxr8
title: Stage SQLite replacement writes outside the timed connection callback
kind: bug
status: closed
priority: 2
version: 5
spec_path: TODO.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1366
    at: 2026-12-31T08:23:22.879Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
review: null
created_at: 2026-12-31T07:35:47.127Z
updated_at: 2026-12-31T09:06:18.324Z
started_at: 2026-12-31T07:36:05.955Z
closed_at: 2026-12-31T09:06:18.324Z
close_reason: "Squash-merged PR #1366 into main after Review A/A1, 14/14 CI green, and green main CI (52933328402)."
resolution: null
duplicate_of: null
---
The first-use replacement test fails on clean main and #1356 under disk contention. Creating and filling the substitute database took 1.806 seconds on main before retry, longer than the production 1.5 second deadline. Prepare the data outside the callback while keeping the replacement, live WAL and retry assertions at first use. Keep all production behavior and budgets intact.

## Notes

The replacement and live WAL writes still occur during first use, with the bulk preparation outside the timed window. Reproduced the original failure on clean main 89a19a6d2 and on the release branch. PR #1366 includes 19abe3796 and db432bee8, 47 focused cases, all 36 affected cases on rerun and a fault injection that exposed the swallowed child failure.
