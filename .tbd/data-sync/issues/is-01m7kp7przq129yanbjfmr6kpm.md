---
type: is
id: is-01m7kp7przq129yanbjfmr6kpm
title: refresh() returns before the host relay publishes the receipt's version (R27)
kind: bug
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
created_at: 2026-11-17T02:44:03.487Z
updated_at: 2026-12-27T15:40:37.875Z
started_at: 2026-11-17T08:09:56.141Z
closed_at: 2026-12-27T15:40:37.875Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
A route read right after refresh can see an older host version; the rollup validator test fails with a multi-commit refresh. Make refresh read-your-writes at the host. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, R27.

## Notes

Layer-3 PR closed unmerged 2026-12-02 (superseded by the rebuild plan, jlevy/metabrowser#1003). The implementation stays on its kept branch; the rebuild plan decides how this item returns.
