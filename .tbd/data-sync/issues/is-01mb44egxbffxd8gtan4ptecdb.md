---
type: is
id: is-01mb44egxbffxd8gtan4ptecdb
title: "Phase 3C: SoftSchema single-table auto-open, Pause-safe refresh, browser table LRU, Overview, Record View, and single-file awareness"
kind: feature
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44ejtq1fxt93k09w1y72d2
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
created_at: 2026-12-30T18:47:23.307Z
updated_at: 2026-12-31T01:15:08.204Z
started_at: 2026-12-31T01:15:08.203Z
---
PR 3: Auto-open single-table SoftSchema folders, use #table catalog fragment (#1323), show honest error on unknown ?table=, add key=v to folder Table manifest & docs; eliminate dual polling so Pause works; add bounded per-collection mounted-table LRU + verified MetabrowserSurfaceStore suspend/resume coherence; implement /api/plugin/softschema/describe, rich Collection Overview (mb-75do), layered SoftSchema Record View (mb-tb49 mountStructuredExcerpt, per-field errors, repairs, Markdown body, $defs sub-tables), and single-file SoftSchema record (Open in table) & .schema.yaml field-summary affordances.
