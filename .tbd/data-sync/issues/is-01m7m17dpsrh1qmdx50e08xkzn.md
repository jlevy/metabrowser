---
type: is
id: is-01m7m17dpsrh1qmdx50e08xkzn
title: Map moved-version errors to a typed retryable answer in every assembly consumer (R31)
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
created_at: 2026-11-17T05:56:08.536Z
updated_at: 2026-12-27T15:40:37.868Z
started_at: 2026-11-17T08:09:57.158Z
closed_at: 2026-12-27T15:40:37.868Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Tree, catalog, the SSE snapshot, and the --walk and --api paths let an unpinned VersionUnavailableError escape (server.py, events_route.py, walk.py); only the rollup route handles the pinned case. One mapping (503 with a retry hint), one golden. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, R31.

## Notes

Layer-3 PR closed unmerged 2026-12-02 (superseded by the rebuild plan, jlevy/metabrowser#1003). The implementation stays on its kept branch; the rebuild plan decides how this item returns.
