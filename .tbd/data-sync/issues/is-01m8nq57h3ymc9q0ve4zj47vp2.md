---
type: is
id: is-01m8nq57h3ymc9q0ve4zj47vp2
title: fdu provider has no polling observer (F20)
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
review: null
created_at: 2026-11-30T07:54:21.603Z
updated_at: 2026-12-27T15:40:37.902Z
closed_at: 2026-12-27T15:40:37.902Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
watch_mode=poll and WATCHFILES_FORCE_POLLING take the degraded unobserved path under fdu; two tests are expected differences in the fdu lane until fdu adds polling or untrusted-filesystem detection (F20/F28, mb-pvc4).
