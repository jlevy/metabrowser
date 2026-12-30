---
type: is
id: is-01mb44ehj6s4c8x6sm4jvae5r2
title: "Phase 4A: Normalized durable SQLite SoftSchema index, incremental/schema invalidation, lock and progress hardening"
kind: feature
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
labels: []
dependencies:
  - type: blocks
    target: is-01mb44ejtq1fxt93k09w1y72d2
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
created_at: 2026-12-30T18:47:23.973Z
updated_at: 2026-12-30T18:47:25.269Z
---
PR 4: Replace single-cell _SNAPSHOT_VALUE_MAX_BYTES cache with normalized per-table SQLite storage supporting single-file stat-diff updates, reverse-schema-digest revalidation, atomic generation publication, and VersionedStore / metab cache clean / Reset saved data recovery (mb-h7t1, mb-wst8, mb-phci, mb-oxds); report cold parse/validation progress on local & pinned scans (mb-odgs); move CollectionIndex.stop() outside _LOCK (mb-33l2) and harden pinned_index teardown (mb-sysg).
