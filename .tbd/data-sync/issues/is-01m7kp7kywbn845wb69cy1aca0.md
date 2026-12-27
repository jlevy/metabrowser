---
type: is
id: is-01m7kp7kywbn845wb69cy1aca0
title: Conformance asserts semantics and bounds, not the Python implementation (R1, R2)
kind: task
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m7kp7rgntx2bzfsp2836gyw9
parent_id: is-01m0r8xt95921dabcddjjm7csf
hold: null
hold_until: null
review: null
created_at: 2026-11-17T02:44:00.604Z
updated_at: 2026-12-27T15:40:37.928Z
started_at: 2026-11-17T07:16:26.188Z
closed_at: 2026-12-27T15:40:37.928Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Rewrite the Python-pinning assertions (provider name, admission order, replay granularity, hard directory limit, watch strings, exact rows_visited, watching phase), register the unregistered grouped-tree case with a two-way check, and state and pin the implicit rules and the host coalescing rule. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, R1 and R2.

## Notes

Reopened: Delivered on an open stack PR that has not merged; reopened 2026-11-30 until it lands (docs audit).
