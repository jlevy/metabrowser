---
type: is
id: is-01mb44egxbffxd8gtan4ptecdb
title: "Phase 3C: SoftSchema single-table auto-open, Pause-safe refresh, browser table LRU, Overview, Record View, and single-file awareness"
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44ejtq1fxt93k09w1y72d2
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
review: null
created_at: 2026-12-30T18:47:23.307Z
updated_at: 2026-12-31T06:03:49.044Z
started_at: 2026-12-31T01:15:08.203Z
closed_at: 2026-12-31T06:03:49.044Z
close_reason: "Merged in PR #1352: honest zero-interference SoftSchema discovery, / & authored-order projection, O(1) cross-table refs, /api/plugin/softschema/describe, Collection Overview, Record/Schema views, Pause-safe live refresh, and bounded table LRU; all 4 Round-1 reviews (A-D, 43/43 findings) addressed and 25/25 CI checks passed."
resolution: null
duplicate_of: null
---
PR 3: Auto-open single-table SoftSchema folders, use #table catalog fragment (#1323), show honest error on unknown ?table=, add key=v to folder Table manifest & docs; eliminate dual polling so Pause works; add bounded per-collection mounted-table LRU + verified MetabrowserSurfaceStore suspend/resume coherence; implement /api/plugin/softschema/describe, rich Collection Overview (mb-75do), layered SoftSchema Record View (mb-tb49 mountStructuredExcerpt, per-field errors, repairs, Markdown body, $defs sub-tables), and single-file SoftSchema record (Open in table) & .schema.yaml field-summary affordances.
