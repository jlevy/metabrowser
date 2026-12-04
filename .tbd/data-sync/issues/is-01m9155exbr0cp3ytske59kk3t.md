---
type: is
id: is-01m9155exbr0cp3ytske59kk3t
title: Default the configurable file inventory budget to one million
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m0k5xha8rmnc747e64g6a5wa
hold: null
hold_until: null
created_at: 2026-12-04T18:30:47.978Z
updated_at: 2026-12-04T18:30:49.220Z
started_at: 2026-12-04T18:30:49.219Z
---
Set the shared built-in inventory_max_files default to 1,000,000 for new folder inventories, Git revisions, and walks. Keep private operator overrides, reset semantics, and observable partial coverage. Update user docs and golden CLI and route evidence. The broader large-tree performance and truncation design remains tracked on the parent.
