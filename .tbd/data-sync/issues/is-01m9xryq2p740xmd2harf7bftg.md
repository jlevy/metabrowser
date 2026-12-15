---
type: is
id: is-01m9xryq2p740xmd2harf7bftg
title: "Phase 3: Indexed scalar columns, FTS5 search, warm RAM overlay, and post-backfill VACUUM"
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1129
    at: 2026-12-15T23:51:39.365Z
delegate: antigravity-6c0c8d52@macbookpro
labels: []
dependencies: []
parent_id: is-01m9wjsc4hznvccqy4ntcv3pj5
hold: null
hold_until: null
created_at: 2026-12-15T21:15:22.581Z
updated_at: 2026-12-15T23:51:39.366Z
started_at: 2026-12-15T21:16:26.980Z
---
Implement Phase 3 of plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md: upgrade catalog.sqlite3 to CATALOG_SCHEMA = 6 adding indexed scalar columns (title, author, head_repository, head_ref, draft, merged_at), pulls_head_repo_number and pulls_author_number indexes, and external-content pulls_fts with sync triggers; rewrite catalog_heads and catalog_search off json_extract/Python UDF scans; add bounded process-local (epoch, revision) warm RAM overlay; add one-shot post-backfill VACUUM under maintenance DirLock above 5,000 rows with committed measurement alongside constants.
