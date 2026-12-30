---
type: is
id: is-01mb44efnj30b92e6hdee44hms
title: "Phase 3A: Honest zero-interference SoftSchema folder offer, ignore-relative scan, sharded sampling, and hidden schema pointers"
kind: bug
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
labels: []
dependencies:
  - type: blocks
    target: is-01mb44eg9mw5phbt7cd12w61k5
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
created_at: 2026-12-30T18:47:22.033Z
updated_at: 2026-12-30T18:47:22.675Z
---
PR 3: Retire blind _schema_folder() offers; exclude *.schema.* and fix top-level softschema key sniffing (no x-softschema or prose false positives); make has_collection() verify scoped records; replace flat BFS with measured sub-ms bounded sharded-directory sampling (zero softschema imports on offer); unify ignore policy so explicitly opened gitignored subtrees scan cleanly; support explicit hidden schema pointers (.state/schemas/...); add zero-interference offer benchmark.
