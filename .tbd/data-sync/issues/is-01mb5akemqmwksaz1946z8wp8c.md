---
type: is
id: is-01mb5akemqmwksaz1946z8wp8c
title: "PR #1355 C4: Walk Linux mountinfo hierarchy (mount_id/parent_id) and cross-check st_dev in match_linux_mount"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-3802ffa6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb56qza14dwg2svv9r8v4k3v
hold: null
hold_until: null
review: null
created_at: 2026-12-31T05:54:10.710Z
updated_at: 2026-12-31T07:02:02.713Z
started_at: 2026-12-31T05:54:11.544Z
closed_at: 2026-12-31T07:02:02.713Z
close_reason: "Fixed in 45cc14194 (PR #1355 head 0602609ae); verified locally and in CI runs 52915724008 and 52915724171."
resolution: null
duplicate_of: null
---
Severity: High | PR #1355 | Review C: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570801060
Locations: src/metabrowser/cache/mount_locality.py:347-395, 471-512
