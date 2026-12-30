---
type: is
id: is-01mb3rhj324djj4d1yw01vk5vr
title: Fix extraneous right-left wiggles on shifting commit-graph lanes
kind: bug
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-30T15:19:19.893Z
updated_at: 2026-12-30T15:19:46.914Z
started_at: 2026-12-30T15:19:46.912Z
---
Replace the broken hardcoded 'V 6' quarter-arc S-curve in git-graph.js (whose r=3 arc over dx=-3, dy=+5 bulged +0.89 px rightward before turning left) with a monotonic cubic Bezier spline C x1 mid x2 mid x2 H and clean single-subpath merge fan-out arcs across both normal and compact row heights.
