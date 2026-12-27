---
type: is
id: is-01m7krf558hqc66yc8d6qabedg
title: Publish a refresh's provider batches as one host change (D8, R2, R27)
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
created_at: 2026-11-17T03:23:04.744Z
updated_at: 2026-12-27T15:40:37.861Z
started_at: 2026-11-17T08:09:56.480Z
closed_at: 2026-12-27T15:40:37.861Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
fdu's refresh is several commits, the first of which only changes state (fresh to reconciling); the host emits it as its own capability.update before the data change, so a touch test failed 20 of 32 runs with fdu and 0 of 32 with Python. Fold every provider batch up to the refresh receipt's version into one host change, alongside read-your-writes refresh (R27); outside a refresh, tests assert convergence rather than envelope counts. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, D8.

## Notes

Layer-3 PR closed unmerged 2026-12-02 (superseded by the rebuild plan, jlevy/metabrowser#1003). The implementation stays on its kept branch; the rebuild plan decides how this item returns.
