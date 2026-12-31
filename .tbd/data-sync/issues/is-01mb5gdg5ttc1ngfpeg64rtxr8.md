---
type: is
id: is-01mb5gdg5ttc1ngfpeg64rtxr8
title: Stage SQLite replacement writes outside the timed connection callback
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: TODO.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
created_at: 2026-12-31T07:35:47.127Z
updated_at: 2026-12-31T07:36:06.022Z
started_at: 2026-12-31T07:36:05.955Z
---
The first-use replacement test fails on clean main and #1356 under disk contention. Creating and filling the substitute database took 1.806 seconds on main before retry, longer than the production 1.5 second deadline. Prepare the data outside the callback while keeping the replacement, live WAL and retry assertions at first use. Keep all production behavior and budgets intact.
