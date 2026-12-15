---
type: is
id: is-01m9wjsc4hznvccqy4ntcv3pj5
title: Local SQLite WAL and hybrid blob provider cache
kind: epic
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md
labels: []
dependencies:
  - type: blocks
    target: is-01m9twcn4jcva1ffc97arqxgw6
created_at: 2026-12-15T10:08:21.647Z
updated_at: 2026-12-15T10:08:39.090Z
---
Prerequisite storage cleanup replacing GitHub provider flock (source_alias_lock), sqlite_access.PROCESS_HANDLES, and tiny < 4 KiB JSON sidecars with cache/local_sqlite.py WAL, unified per-source catalog.sqlite3 (CATALOG_SCHEMA = 4), and Model 3 ProviderBlobStore for >= 4-16 KiB blobs, while preserving core Git-cache flock on repos/<store key>/.
