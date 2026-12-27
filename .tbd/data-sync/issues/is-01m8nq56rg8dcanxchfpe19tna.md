---
type: is
id: is-01m8nq56rg8dcanxchfpe19tna
title: "Python and fdu providers: one test-only discovery gate below the root (F18)"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
review: null
created_at: 2026-11-30T07:54:20.815Z
updated_at: 2026-12-27T15:40:37.953Z
closed_at: 2026-12-27T15:40:37.953Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
fdu cannot hold a DiscoveryGate below the opened root, so three conformance cases and test_api_tree_uses_pending_inventory_without_filesystem_fallback are expected differences in the fdu lane. Needs fdu's test seam (F18) or a provider-neutral alternative.
