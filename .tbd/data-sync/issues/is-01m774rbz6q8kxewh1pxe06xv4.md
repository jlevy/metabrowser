---
type: is
id: is-01m774rbz6q8kxewh1pxe06xv4
title: Syntax highlighting in a worker
kind: task
status: closed
priority: 3
version: 5
spec_path: docs/project/specs/active/plan-2026-11-11-ui-apparent-performance.md
labels: []
dependencies:
  - type: blocks
    target: is-01m7exbshjz1sx7r322nye458d
parent_id: is-01m774q0ep0jq6vhb790rart0v
review: null
created_at: 2026-11-12T05:47:41.925Z
updated_at: 2026-12-31T02:09:45.121Z
closed_at: 2026-12-31T02:09:45.121Z
close_reason: "Shipped in Phase 4 (Stack #1346 #1344, 73be26693): lazy shared classic Highlight.js Web Worker (static/syntax-worker.js) with zero eager startup bytes added."
resolution: null
duplicate_of: null
---
Run highlight.js in a worker and apply its markup once. Measured as long tasks on large source files.
