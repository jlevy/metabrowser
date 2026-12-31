---
type: is
id: is-01mb5m028nzk8bq3ekj31vdyqy
title: "Resolve PR #1356 integration conflicts and land validated release fixes"
kind: task
status: closed
priority: 1
version: 3
spec_path: TODO.md
delegate: codex-tracking-1339
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
review: null
created_at: 2026-12-31T08:38:21.204Z
updated_at: 2026-12-31T09:19:39.443Z
started_at: 2026-12-31T08:38:29.413Z
closed_at: 2026-12-31T09:19:39.443Z
close_reason: "PR #1356 merged as 06b21e541e701a05c14c4a8bd0adb8bab9ab7429 with the exact verified combined tree. Evidence: https://github.com/jlevy/metabrowser/pull/1356#issuecomment-8249522107; verified head 0587f580e; passing CI https://github.com/jlevy/metabrowser/actions/runs/52934514038 and https://github.com/jlevy/metabrowser/actions/runs/52934514141; 252 passing Swift tests; native tool trust fixed. Installed 0.20.0.dev320+06b21e5 with uv; doctor, navigation and FDU present/old/missing checks succeeded. Coordinator is watching in-progress postmerge CI. Other beads, claims and epics remain outside this closure."
resolution: null
duplicate_of: null
---
User authorized takeover of https://github.com/jlevy/metabrowser/pull/1356 after PR #1339. Fetch current state, resolve integration conflicts against main including #1339 and #1360, preserve both report-only Code behavior and release fixes, run required validation and final CI, and merge #1356 once gates pass. Install the latest test build using uv and verify the installed build. Coordinator owns source, git, GitHub, testing and install; this bead tracks the scoped landing task only. Existing mb-j477, mb-i2tn and mb-xrzg claims remain untouched. Effort epic mb-08aj already carries PR #1356 and is in_progress. Await coordinator landing and verification evidence before closure.
