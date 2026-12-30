---
type: is
id: is-01mb3skmnqv8bj80fn3aq5aysc
title: "Harden folder-tab SDK seams: shared OKLCH palette, topological before placement, and #<viewId> routing"
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb3smg958nz3m4ny46dxnd27
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
hold: null
hold_until: null
created_at: 2026-12-30T15:37:56.658Z
updated_at: 2026-12-30T15:40:46.083Z
started_at: 2026-12-30T15:40:46.083Z
---
PR 1.1: Expose read-only mb.fileTypes.distributionColor(key) in static/plugin-sdk-views.js (shared by folder and code_analysis, zero eager bytes), update _place_folder_views() in server.py to preserve before chains topologically, generalize preferredView() for #<viewId> folder fragments on root and subfolders, and update types.d.ts and docs/plugin-sdk-reference.md.
