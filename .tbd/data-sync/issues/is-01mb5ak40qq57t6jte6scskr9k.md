---
type: is
id: is-01mb5ak40qq57t6jte6scskr9k
title: "PR #1355 B4: Fail closed in inspect_cache_filesystem on EACCES, ESTALE, EIO, ELOOP, and ENOTDIR"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-3802ffa6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb56qza14dwg2svv9r8v4k3v
hold: null
hold_until: null
created_at: 2026-12-31T05:53:59.830Z
updated_at: 2026-12-31T05:54:00.765Z
started_at: 2026-12-31T05:54:00.764Z
---
Severity: Medium | PR #1355 | Review B: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570676541
Locations: src/metabrowser/cache/mount_locality.py:214-219, 469-512
