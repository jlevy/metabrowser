---
type: is
id: is-01mbaphs4ztcjb9y3k9axyn56r
title: "Layer 6: declarative [[log_adapter]] head predicates and stateful abandon-and-re-prime /api/stream parsing"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphtn2kyh2136zd7xr1rd7
parent_id: is-01mbaf8tazkq9ty59m9fy7kg4p
review: null
created_at: 2027-01-02T07:59:11.006Z
updated_at: 2027-01-02T18:07:34.521Z
closed_at: 2027-01-02T18:07:34.521Z
close_reason: "Implemented and verified in PR #1481 (Layer 6 of Stack #1482, CI green)."
resolution: null
duplicate_of: null
---
Extend manifest.py, classify.py, jsonl_view.py, and sse.py: declarative [[log_adapter]] head-predicate schema, stateless /api/file parse, stateful per-reader /api/stream session_id/seq prefix priming, abandon-and-re-prime recovery on lost replies / 410 expiry, close: true, and continuous-parse equivalence tests.
