---
type: is
id: is-01m9xe3vc4zxh26hp87be40pc1
title: "Phase 2: ProviderBlobStore (Model 3) and consolidation of all 11 tiny GitHub sidecar families"
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1127
    at: 2026-12-15T20:06:07.741Z
delegate: antigravity-90a58a4e@macbookpro
labels: []
dependencies: []
parent_id: is-01m9wjsc4hznvccqy4ntcv3pj5
hold: null
hold_until: null
review: null
created_at: 2026-12-15T18:05:56.483Z
updated_at: 2026-12-15T21:14:30.480Z
started_at: 2026-12-15T18:07:06.081Z
closed_at: 2026-12-15T21:14:30.480Z
close_reason: "Merged Phase 2 PR #1127 into main (Model 3 ProviderBlobStore, CATALOG_SCHEMA=5 pull_ops/repo_ops/blob_meta, complete removal of GitHub source_alias_lock, and 3.14t LocalSqlitePool statement-cache close determinism fix)."
resolution: null
duplicate_of: null
---
Implement Phase 2 of plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md: add src/metabrowser/cache/provider_blobs.py (Model 3 Write-Ahead Blob, Pointer-Last with sharded blobs/<h[0:2]>/<h>.json, ABA utimensat dedup guard, BEGIN IMMEDIATE CAS in blob_meta, post-commit unlink, grace-period orphan sweep), upgrade catalog.sqlite3 to CATALOG_SCHEMA = 5 adding pull_ops, repo_ops, and blob_meta (decoupled from checkpoint.revision), migrate all 11 tiny < 4 KiB sidecar JSON families into pull_ops/repo_ops, migrate Tier 2 GitHub blobs (<n>.json, files, checks, core, timeline, stacks, labels) and repository_snapshot.publish_revision onto ProviderBlobStore, and remove all remaining source_alias_lock imports under src/metabrowser/builtin_plugins/github/.
