---
type: is
id: is-01m7kp7n0ew0br72a5f20rdpah
title: Typed watch vocabulary in ProviderDiagnostics (R4)
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/984
    at: 2026-11-30T12:11:57.499Z
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
review: null
created_at: 2026-11-17T02:44:01.678Z
updated_at: 2026-12-27T15:40:37.946Z
closed_at: 2026-12-27T15:40:37.946Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Replace free-form watch_mode/state/reason strings with a typed vocabulary; update /api/capabilities, goldens, parity rows, and CHANGELOG in the same change. Aggregate wire types are tracked by mb-gwlw and mb-nqgs (R3). See docs/project/research/research-2026-11-17-fdu-backend-revisited.md.
