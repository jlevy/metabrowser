---
type: is
id: is-01mb5m028nzk8bq3ekj31vdyqy
title: "Resolve PR #1356 integration conflicts and land validated release fixes"
kind: task
status: in_progress
priority: 1
version: 2
spec_path: TODO.md
delegate: codex-tracking-1339
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
created_at: 2026-12-31T08:38:21.204Z
updated_at: 2026-12-31T08:38:29.414Z
started_at: 2026-12-31T08:38:29.413Z
---
User authorized takeover of https://github.com/jlevy/metabrowser/pull/1356 after PR #1339. Fetch current state, resolve integration conflicts against main including #1339 and #1360, preserve both report-only Code behavior and release fixes, run required validation and final CI, and merge #1356 once gates pass. Install the latest test build using uv and verify the installed build. Coordinator owns source, git, GitHub, testing and install; this bead tracks the scoped landing task only. Existing mb-j477, mb-i2tn and mb-xrzg claims remain untouched. Effort epic mb-08aj already carries PR #1356 and is in_progress. Await coordinator landing and verification evidence before closure.
