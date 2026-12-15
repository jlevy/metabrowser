---
type: is
id: is-01m9xe3vc4zxh26hp87be40pc1
title: "Phase 2: ProviderBlobStore (Model 3) and consolidation of all 11 tiny GitHub sidecar families"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md
labels: []
dependencies: []
parent_id: is-01m9wjsc4hznvccqy4ntcv3pj5
created_at: 2026-12-15T18:05:56.483Z
updated_at: 2026-12-15T18:05:56.483Z
---
Implement Phase 2 of plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md: add src/metabrowser/cache/provider_blobs.py (Model 3 Write-Ahead Blob, Pointer-Last with sharded blobs/<h[0:2]>/<h>.json, ABA utimensat dedup guard, BEGIN IMMEDIATE CAS in blob_meta, post-commit unlink, grace-period orphan sweep), upgrade catalog.sqlite3 to CATALOG_SCHEMA = 5 adding pull_ops, repo_ops, and blob_meta (decoupled from checkpoint.revision), migrate all 11 tiny < 4 KiB sidecar JSON families into pull_ops/repo_ops, migrate Tier 2 GitHub blobs (<n>.json, files, checks, core, timeline, stacks, labels) and repository_snapshot.publish_revision onto ProviderBlobStore, and remove all remaining source_alias_lock imports under src/metabrowser/builtin_plugins/github/.
