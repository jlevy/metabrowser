---
type: is
id: is-01mbaphs4ztcjb9y3k9axyn56r
title: "Layer 6: declarative [[log_adapter]] head predicates and stateful abandon-and-re-prime /api/stream parsing"
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphtn2kyh2136zd7xr1rd7
parent_id: is-01mbaf8tazkq9ty59m9fy7kg4p
created_at: 2027-01-02T07:59:11.006Z
updated_at: 2027-01-02T07:59:12.544Z
---
Extend manifest.py, classify.py, jsonl_view.py, and sse.py: declarative [[log_adapter]] head-predicate schema, stateless /api/file parse, stateful per-reader /api/stream session_id/seq prefix priming, abandon-and-re-prime recovery on lost replies / 410 expiry, close: true, and continuous-parse equivalence tests.
