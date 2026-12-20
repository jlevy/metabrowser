---
type: is
id: is-01ma7gv30rbv5rdatr45g4h8x8
title: "Object Model Phase 2: Core types (file, folder, commit, ref, working-tree-changes) and /status"
kind: feature
status: open
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
labels: []
dependencies:
  - type: blocks
    target: is-01ma7gv3shgj858cd7w08f4cxr
  - type: blocks
    target: is-01ma7gv4kwjc70rk6pc91jkqsf
parent_id: is-01m7f2vek3t6sca32adhd4gq33
child_order_hints:
  - is-01ma8h5d90txgp4v0av16emy5t
created_at: 2026-12-19T16:05:59.446Z
updated_at: 2026-12-20T01:30:52.064Z
---
Implement Phase 2 of plan-2026-11-14-object-data-model-and-views.md: core object adapters for file, folder, commit, ref (unifying GitRef/SourceRef), singleton repository (OD-2), and working-tree-changes (/status), plus convergence with the unified GET /api/updates activity composer (OD-3).
