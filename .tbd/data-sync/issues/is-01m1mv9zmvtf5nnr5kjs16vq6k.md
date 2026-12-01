---
type: is
id: is-01m1mv9zmvtf5nnr5kjs16vq6k
title: "PR #101 R3.3: provider restart is unrecoverable"
kind: task
status: in_progress
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m0r8xt95921dabcddjjm7csf
parent_id: is-01m8skphpjxxj45gs2f44j460f
hold: null
hold_until: null
created_at: 2026-09-03T23:57:44.474Z
updated_at: 2026-12-01T23:12:33.063Z
started_at: 2026-12-01T23:10:54.339Z
---
DEFER until a native provider. Session identity is set once per opened root (src/metabrowser/inventory_engine/coordinator.py:607). If the provider's change stream fails or ends (coordinator.py:697-698), the relay logs, publishes one reset, and nothing restarts it (coordinator.py:663-671, :765-777); open() on the same root returns the current version without reopening (coordinator.py:315), and close() is terminal (coordinator.py:560). A crashed native engine would stop live updates for that root until the server restarts. Needs a reopen or supervise path, or the contract must state that provider restart is expressed as reset under an adapter-owned session.

## Notes

Coordinator reopen path implemented in layer 3b (jlevy/metabrowser#519); remains an adoption gate until the native adapter translates panics (R10).


2026-12-01 (review A15 on #1003): the fdu rebuild plan holds this as its Open Question 3 (a root that panics: leave it failed until restart, or reopen once?), under Phase 1 (mb-8ujo). Under fdu, after G26 (#234), a failed root fails closed; the provider reports phase failed and every route answers 503 inventory_unavailable via plan step 0.1 (mb-afth). The 3b supervisor (#519) is not rebuilt.
