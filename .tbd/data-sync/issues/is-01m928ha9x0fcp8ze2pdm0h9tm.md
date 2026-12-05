---
type: is
id: is-01m928ha9x0fcp8ze2pdm0h9tm
title: Exercise registered legend-row delivery in the treemap resize session
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/done/plan-2026-11-22-treemap-canvas-granularity.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m849sm0qja52cpa08ea7p6r9
hold: null
hold_until: null
created_at: 2026-12-05T04:48:56.636Z
updated_at: 2026-12-05T04:50:38.378Z
started_at: 2026-12-05T04:50:38.377Z
---
Review A1 on #1102 found that the fake observer delivered callbacks without proving that the legend row was registered. Model parentElement and deliver events only to explicit observed targets so the clamped stationary-pointer scenario exercises production wiring.
