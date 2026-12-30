---
type: is
id: is-01mb3rhj324djj4d1yw01vk5vr
title: Fix extraneous right-left wiggles on shifting commit-graph lanes
kind: bug
status: closed
priority: 2
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-30T15:19:19.893Z
updated_at: 2026-12-30T17:11:36.298Z
started_at: 2026-12-30T15:19:46.912Z
closed_at: 2026-12-30T17:11:36.298Z
close_reason: "Merged in PR #1317 (head 6d9205837): Commits Show merges toggle, spring-compressed compact merge rows with uniform dots, swappable graph side, Fritsch-Carlson diagonal splines, and Files byte-total .size/.size-large coloring."
resolution: null
duplicate_of: null
---
Replace the broken hardcoded 'V 6' quarter-arc S-curve in git-graph.js (whose r=3 arc over dx=-3, dy=+5 bulged +0.89 px rightward before turning left) with a monotonic cubic Bezier spline C x1 mid x2 mid x2 H and clean single-subpath merge fan-out arcs across both normal and compact row heights.
