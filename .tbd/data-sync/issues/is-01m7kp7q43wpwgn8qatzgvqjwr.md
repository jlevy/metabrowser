---
type: is
id: is-01m7kp7q43wpwgn8qatzgvqjwr
title: Isolate native provider failures and recover the change relay (D14, R26)
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
hold: null
hold_until: null
review: null
created_at: 2026-11-17T02:44:03.842Z
updated_at: 2026-12-27T15:40:37.881Z
started_at: 2026-11-17T08:09:56.807Z
closed_at: 2026-12-27T15:40:37.881Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Translate pyo3 PanicException (a BaseException) and poisoned-root errors into typed provider failures; the coordinator relay catches only Exception today. Close, reopen, and publish a host reset; extends mb-6o0l. Pin with an injected-failure case. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, D14.

## Notes

Layer-3 PR closed unmerged 2026-12-02 (superseded by the rebuild plan, jlevy/metabrowser#1003). The implementation stays on its kept branch; the rebuild plan decides how this item returns.
