---
type: is
id: is-01m7kp7qf40tbnx48zc2myjcbr
title: Provider-selectable harnesses, discovery seams, and per-provider goldens (R12, R13)
kind: task
status: open
priority: 1
version: 6
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m7kp7rgntx2bzfsp2836gyw9
parent_id: is-01m0r8xt95921dabcddjjm7csf
hold: null
hold_until: null
created_at: 2026-11-17T02:44:04.196Z
updated_at: 2026-12-03T08:07:51.283Z
started_at: 2026-11-17T05:40:00.967Z
closed_at: null
close_reason: null
resolution: null
duplicate_of: null
---
Select the provider for tests/inventory_harness.py and the conformance registry from the environment; replace monkeypatches of walk_tree, MAX_ASSEMBLED_ROWS, and build_rollup with provider-owned seams; run goldens per provider with a named placeholder. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md.

## Notes

Reopened: Delivered on an open stack PR that has not merged; reopened 2026-11-30 until it lands (docs audit).
