---
type: is
id: is-01m8m53e8hnxxb59nwy24m4c8n
title: Grow expanded Values rows cumulatively
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:19:34.160Z
updated_at: 2026-11-29T17:21:42.973Z
started_at: 2026-11-29T17:21:42.973Z
---
Keep every already-visible row. More adds 16, then 32, then 64, and keeps doubling until the collection ends, at the root and in each branch. Keep continuation aligned with the rows.
