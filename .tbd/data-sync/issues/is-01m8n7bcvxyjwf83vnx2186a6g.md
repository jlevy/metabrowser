---
type: is
id: is-01m8n7bcvxyjwf83vnx2186a6g
title: "Retryable inventory outcomes everywhere: consistency errors, the live relay, and a terminal failed root"
kind: bug
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/976
    at: 2026-11-30T06:54:16.633Z
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m7zxdvff7m5tfqva07bvjt4b
  - type: blocks
    target: is-01m7kp7rgntx2bzfsp2836gyw9
parent_id: is-01m7p4c19n2bybj7mna4qgwean
hold: null
hold_until: null
review: null
created_at: 2026-11-30T03:18:06.461Z
updated_at: 2026-12-27T15:40:37.409Z
started_at: 2026-11-30T04:44:30.863Z
closed_at: 2026-12-27T15:40:37.409Z
close_reason: "Superseded with closed parent epic mb-r75q (#498-#520 / stack #682 closed unmerged in favor of #1003 and plan-2026-12-01-swappable-inventory-backend-on-fdu.md)."
resolution: null
duplicate_of: null
---
Fdu swap stack 4b. From the 2026-11-30 swap-safety review items 4,6 and section 1.7: an in-flight read past RECOVERY_DRAIN_TIMEOUT_S raises unhandled InventoryConsistencyError (500); VersionUnavailableError in the SSE relay's _project_change logs 'events bus relay crashed' and backs off up to 30 s; a root that stays failed must not advertise Retry-After: 1; InventoryPublicationError/InventoryClosedError map to typed answers; add a golden for inventory_provider_failed. Overlaps mb-fhw6 and mb-e19z.
