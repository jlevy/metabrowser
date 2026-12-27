---
type: is
id: is-01m7kp7qstpnem1zdnvznm2veb
title: Provider-neutral discovery signal, semantic precheck, and engine harness (R16, R18)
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
created_at: 2026-11-17T02:44:04.538Z
updated_at: 2026-12-27T15:40:37.979Z
started_at: 2026-11-17T05:40:01.237Z
closed_at: 2026-12-27T15:40:37.979Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Replace the Python log-line regex in bench_serving and the performance loop with a diagnostics field; add a cross-provider --api digest precheck; maintain the engine-only harness. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, Measuring Before and After.

## Notes

Reopened: Delivered on an open stack PR that has not merged; reopened 2026-11-30 until it lands (docs audit).
