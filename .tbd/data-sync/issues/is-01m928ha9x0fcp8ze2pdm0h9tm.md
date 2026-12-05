---
type: is
id: is-01m928ha9x0fcp8ze2pdm0h9tm
title: Exercise registered legend-row delivery in the treemap resize session
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/done/plan-2026-11-22-treemap-canvas-granularity.md
labels: []
dependencies: []
parent_id: is-01m849sm0qja52cpa08ea7p6r9
created_at: 2026-12-05T04:48:56.636Z
updated_at: 2026-12-05T04:48:56.636Z
---
Review A1 on #1102 found that the fake observer delivered callbacks without proving that the legend row was registered. Model parentElement and deliver events only to explicit observed targets so the clamped stationary-pointer scenario exercises production wiring.
