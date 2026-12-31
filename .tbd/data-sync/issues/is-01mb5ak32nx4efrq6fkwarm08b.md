---
type: is
id: is-01mb5ak32nx4efrq6fkwarm08b
title: "PR #1355 B3: Harden DirLock owner.json reading against FIFO hangs, OverflowError, and NaN/Infinity/future heartbeat_at"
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
created_at: 2026-12-31T05:53:58.868Z
updated_at: 2026-12-31T07:02:02.588Z
started_at: 2026-12-31T05:53:59.719Z
closed_at: 2026-12-31T07:02:02.588Z
close_reason: "Fixed in 45cc14194 (PR #1355 head 0602609ae); verified locally and in CI runs 52915724008 and 52915724171."
resolution: null
duplicate_of: null
---
Severity: High | PR #1355 | Review B: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570676541
Locations: src/metabrowser/dir_lock.py:107-125, 364-380, 413-433
