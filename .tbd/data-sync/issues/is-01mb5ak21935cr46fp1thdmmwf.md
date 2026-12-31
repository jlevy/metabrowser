---
type: is
id: is-01mb5ak21935cr46fp1thdmmwf
title: "PR #1355 B2: Eliminate DirLock _try_reclaim/acquire TOCTOU and add grace window to unlocked temp sweep"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-3802ffa6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb56qza14dwg2svv9r8v4k3v
hold: null
hold_until: null
created_at: 2026-12-31T05:53:57.800Z
updated_at: 2026-12-31T05:53:58.729Z
started_at: 2026-12-31T05:53:58.727Z
---
Severity: High | PR #1355 | Review B: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570676541
Locations: src/metabrowser/dir_lock.py:258-264, 438-451, src/metabrowser/home.py:1236-1259
