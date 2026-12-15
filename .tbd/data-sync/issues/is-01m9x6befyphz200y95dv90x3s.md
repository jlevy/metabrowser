---
type: is
id: is-01m9x6befyphz200y95dv90x3s
title: "Phase 1: Local SQLite WAL engine, FD-free privacy check, CATALOG_SCHEMA = 4, and softschema migration"
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1126
    at: 2026-12-15T17:58:05.725Z
delegate: antigravity-63af83c4@macbookpro
labels: []
dependencies: []
parent_id: is-01m9wjsc4hznvccqy4ntcv3pj5
hold: null
hold_until: null
review: null
created_at: 2026-12-15T15:50:16.829Z
updated_at: 2026-12-15T18:04:56.267Z
started_at: 2026-12-15T15:51:43.273Z
closed_at: 2026-12-15T18:04:56.267Z
close_reason: "Implemented, verified, and merged Phase 1 in PR #1126 (https://github.com/jlevy/metabrowser/pull/1126, merge commit 5a15ac779480802cb651fa9bc97f29ceb272b0ec)."
resolution: null
duplicate_of: null
---
Implement Phase 1 of plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md: PrivateDirectory.verify_entry (home.py), src/metabrowser/cache/local_sqlite.py (LocalSqlitePool, hardened WAL PRAGMA profile, >= 3.51.3 wal_autocheckpoint gate, BEGIN IMMEDIATE + jittered SQLITE_BUSY retry, 4-case RO/zero-side-effect GET WAL matrix, DirLock maintenance, deterministic teardown), upgrade pull_catalog.py to WAL CATALOG_SCHEMA = 4 with in-place v1/v3-to-v4 migration removing PROCESS_HANDLES and catalog source_alias_lock + _confirm_missing_checkpoint, and migrate softschema/indexer.py onto cache/local_sqlite.py.
