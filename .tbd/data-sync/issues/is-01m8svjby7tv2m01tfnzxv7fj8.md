---
type: is
id: is-01m8svjby7tv2m01tfnzxv7fj8
title: Log GitHub stack readiness and pull refresh decisions
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-01T22:28:24.128Z
updated_at: 2026-12-01T22:28:47.166Z
started_at: 2026-12-01T22:28:47.163Z
---
The structured event log reports stack reads and pull-refresh HTTP statuses, but omits whether a stack is idle pending and whether an HTTP 200 refresh did any work. Record bounded semantic fields on existing spans.
