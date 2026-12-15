---
type: is
id: is-01m9wjsc4hznvccqy4ntcv3pj5
title: Local SQLite WAL and hybrid blob provider cache
kind: epic
status: closed
priority: 2
version: 11
spec_path: docs/project/specs/active/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1124
    at: 2026-12-15T15:51:25.248Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1126
    at: 2026-12-15T17:58:06.246Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1127
    at: 2026-12-15T20:06:08.126Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1129
    at: 2026-12-15T23:51:39.753Z
delegate: antigravity-f9c9953b@macbookpro
labels: []
dependencies:
  - type: blocks
    target: is-01m9twcn4jcva1ffc97arqxgw6
child_order_hints:
  - is-01m9x6befyphz200y95dv90x3s
  - is-01m9xe3vc4zxh26hp87be40pc1
  - is-01m9xryq2p740xmd2harf7bftg
hold: null
hold_until: null
review: null
created_at: 2026-12-15T10:08:21.647Z
updated_at: 2026-12-15T23:59:06.648Z
started_at: 2026-12-15T15:50:16.715Z
closed_at: 2026-12-15T23:59:06.648Z
close_reason: "Phases 1-3 implemented, verified, CI-green, and merged in PRs #1126 (5a15ac779), #1127 (56e7b5fb0), and #1129 (5f6b81064). Optional Phase 4 (NFS HOME auto-relocation and ~/.config DirLock) tracked as a standalone follow-up bead."
resolution: null
duplicate_of: null
---
Prerequisite storage cleanup replacing GitHub provider flock (source_alias_lock), sqlite_access.PROCESS_HANDLES, and tiny < 4 KiB JSON sidecars with cache/local_sqlite.py WAL, unified per-source catalog.sqlite3 (CATALOG_SCHEMA = 4), and Model 3 ProviderBlobStore for >= 4-16 KiB blobs, while preserving core Git-cache flock on repos/<store key>/.
