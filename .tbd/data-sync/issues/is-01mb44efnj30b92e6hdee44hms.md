---
type: is
id: is-01mb44efnj30b92e6hdee44hms
title: "Phase 3A: Honest zero-interference SoftSchema folder offer, ignore-relative scan, sharded sampling, and hidden schema pointers"
kind: bug
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44eg9mw5phbt7cd12w61k5
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
review: null
created_at: 2026-12-30T18:47:22.033Z
updated_at: 2026-12-31T06:03:49.014Z
started_at: 2026-12-31T01:15:07.370Z
closed_at: 2026-12-31T06:03:49.014Z
close_reason: "Merged in PR #1352: honest zero-interference SoftSchema discovery, / & authored-order projection, O(1) cross-table refs, /api/plugin/softschema/describe, Collection Overview, Record/Schema views, Pause-safe live refresh, and bounded table LRU; all 4 Round-1 reviews (A-D, 43/43 findings) addressed and 25/25 CI checks passed."
resolution: null
duplicate_of: null
---
PR 3: Retire blind _schema_folder() offers; exclude *.schema.* and fix top-level softschema key sniffing (no x-softschema or prose false positives); make has_collection() verify scoped records; replace flat BFS with measured sub-ms bounded sharded-directory sampling (zero softschema imports on offer); unify ignore policy so explicitly opened gitignored subtrees scan cleanly; support explicit hidden schema pointers (.state/schemas/...); add zero-interference offer benchmark.
