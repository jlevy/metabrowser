---
type: is
id: is-01mahwxtvhdkzr1zbvrtwwpase
title: Surface per-source catalog schema compatibility diagnostics in metab --cache-list
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m7x1jaewjm2pnxm8dnmnqdtq
review: null
created_at: 2026-12-23T16:49:36.623Z
updated_at: 2026-12-24T02:25:29.854Z
closed_at: 2026-12-24T02:25:29.854Z
close_reason: "Merged in Phase 3 formal stack #1180 (#1177, #1178, #1179) -> origin/main bf2e9ef"
resolution: null
duplicate_of: null
---
Consume the shared VersionedStore compatibility registry in src/metabrowser/cli/cache_maintenance.py so metab --cache-list reports newer/unknown pulls/catalog.sqlite3 schemas in each source health and diagnostics instead of reporting ok.
