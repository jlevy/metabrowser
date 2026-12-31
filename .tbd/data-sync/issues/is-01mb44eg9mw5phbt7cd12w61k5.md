---
type: is
id: is-01mb44eg9mw5phbt7cd12w61k5
title: "Phase 3B: SoftSchema schema projection, authored/coverage column ordering, multi-key/nested refs, fast focused-folder scan"
kind: feature
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44egxbffxd8gtan4ptecdb
  - type: blocks
    target: is-01mb44ehj6s4c8x6sm4jvae5r2
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
review: null
created_at: 2026-12-30T18:47:22.675Z
updated_at: 2026-12-31T06:03:49.025Z
started_at: 2026-12-31T01:15:07.800Z
closed_at: 2026-12-31T06:03:49.025Z
close_reason: "Merged in PR #1352: honest zero-interference SoftSchema discovery, / & authored-order projection, O(1) cross-table refs, /api/plugin/softschema/describe, Collection Overview, Record/Schema views, Pause-safe live refresh, and bounded table LRU; all 4 Round-1 reviews (A-D, 43/43 findings) addressed and 25/25 CI checks passed."
resolution: null
duplicate_of: null
---
PR 3: Resolve $defs/$ref per top-level field for enums/types/titles/descriptions; map scalar arrays to TableField(list=True); order columns by identity/label + authored record order + coverage and hide all-valid $state by default; generalize primary keys beyond literal id (populate schema.key & field.key) and index scalar/list/nested cross-table refs with O(1) backlinks & human table_labels; sort $problems after contract tables and treat unbound as informational; fix NaN/Infinity, unbound inference, large nested cells, root source_wire, sort-index held_bytes; enable C-first YAML default (mb-j39d), JSON fast-path, and opened-folder-first cold publication.
