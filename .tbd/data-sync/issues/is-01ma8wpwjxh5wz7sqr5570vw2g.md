---
type: is
id: is-01ma8wpwjxh5wz7sqr5570vw2g
title: "PR #1135 A2: Scope release-notes blob_meta by reader and prune stale rows"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-c7077750@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8wpedymmp1sewnsmmc5cz7
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:52:39.132Z
updated_at: 2026-12-20T05:00:50.939Z
started_at: 2026-12-20T04:54:33.472Z
closed_at: 2026-12-20T05:00:50.939Z
close_reason: "Fixed in c213596b3: scoped release-notes blob_meta entity_key by reader via release_notes_entity_key, verified blob_meta.reader in read_release_notes, and pruned stale per-reader rows inside BEGIN IMMEDIATE with Step 3 unlink; verified by test_release_notes_blob_isolation_across_readers_and_stale_pruning"
resolution: null
duplicate_of: null
---
Severity: High. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:471,789-804,906-924. Scope blob_meta.entity_key by reader, verify reader in read_release_notes, and prune stale (kind=release-notes, reader=...) rows inside BEGIN IMMEDIATE with Step 3 unlink.
