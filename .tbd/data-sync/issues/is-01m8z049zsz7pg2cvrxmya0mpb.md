---
type: is
id: is-01m8z049zsz7pg2cvrxmya0mpb
title: Keep the spike meter readable and chart tooltips off the plots
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
delegate: claude-code@spud10.local
labels:
  - streaming
dependencies: []
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
hold: null
hold_until: null
review: null
created_at: 2026-12-03T22:24:18.424Z
updated_at: 2026-12-03T22:31:29.842Z
started_at: 2026-12-03T22:24:19.139Z
closed_at: 2026-12-03T22:31:29.842Z
close_reason: Verified in the built-in browser at normal and compact sizes. Both ranges use the same segmented control, the fixed-label Live button has one pressed state, and vertical bar details open outside an unclipped meter.
resolution: null
duplicate_of: null
---
Use a natural-height meter with page-level overflow, show fixed limits alongside the bars, and anchor narrow vertical hover details outside the current plot.
