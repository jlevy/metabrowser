---
type: is
id: is-01m8nq56rg8dcanxchfpe19tna
title: "Python and fdu providers: one test-only discovery gate below the root (F18)"
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
created_at: 2026-11-30T07:54:20.815Z
updated_at: 2026-12-03T08:07:51.283Z
---
fdu cannot hold a DiscoveryGate below the opened root, so three conformance cases and test_api_tree_uses_pending_inventory_without_filesystem_fallback are expected differences in the fdu lane. Needs fdu's test seam (F18) or a provider-neutral alternative.
