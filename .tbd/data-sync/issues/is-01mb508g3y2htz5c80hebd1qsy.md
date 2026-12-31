---
type: is
id: is-01mb508g3y2htz5c80hebd1qsy
title: "Phase 2: SoftSchema SQLite LOCAL_SQLITE_POOL parity (normalized rows, schema admission, DirLock replacement, checkpoint/VACUUM)"
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01mb507sc0p0kb28h8qjsyr9yq
hold: null
hold_until: null
created_at: 2026-12-31T02:53:26.014Z
updated_at: 2026-12-31T06:04:31.173Z
started_at: 2026-12-31T06:04:31.172Z
---
Bring plugins/softschema/<hash>.sqlite to strict LOCAL_SQLITE_POOL parity with pull_catalog.py (coordinating directly with mb-jv7n): normalized tables, PRAGMA user_version + 100-byte header + exact sqlite_schema admission, zero triggers, LOCAL_SQLITE_POOL.replace_database() corruption recovery under DirLock, passive_checkpoint + bounded VACUUM, and keeping oversized Markdown bodies on local source files on disk.
