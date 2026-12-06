---
type: is
id: is-01m8yr5wga253svk4kg25p8kj0
title: Build a complete agent session catalog with live state and filters
kind: feature
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
delegate: codex@spud10.local
labels:
  - streaming
dependencies: []
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
child_order_hints:
  - is-01m967mp7arcb2geawh1m0b9ck
hold: null
hold_until: null
created_at: 2026-12-03T20:05:21.545Z
updated_at: 2026-12-06T17:50:16.296Z
started_at: 2026-12-06T17:44:14.426Z
---
Index local and archived sessions with model, project, full worktree, origin, activity and sort and filter controls. Distinguish live turn evidence from recent writes and stale observation.

## Notes

Cold startup investigation, Dec 6. On an empty private cache with the full Codex home, the server banner arrived at 2.96 s, first paint 0.36 s after navigation, Agents heading at 1.05 s, and active roster at 1.12 s (4.10 s from process launch). Another serve-mode probe got HTTP 200 in 2.43 s. The warmed browser run painted at 1.33 s and showed the live roster at 2.79 s. Catalog discovered 26,999 sessions and had checked only 19 while Agents was usable. A process sample showed filesystem and SQLite work. Measure the pre-banner server startup separately from catalog and file-tree work, and schedule deep summaries outside the initial active view. The first browser presentation in the agent environment could not bind and was recovered with a scoped loopback server.
