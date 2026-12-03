---
type: is
id: is-01m8nq57h3ymc9q0ve4zj47vp2
title: fdu provider has no polling observer (F20)
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
created_at: 2026-11-30T07:54:21.603Z
updated_at: 2026-12-03T08:07:51.283Z
---
watch_mode=poll and WATCHFILES_FORCE_POLLING take the degraded unobserved path under fdu; two tests are expected differences in the fdu lane until fdu adds polling or untrusted-filesystem detection (F20/F28, mb-pvc4).
