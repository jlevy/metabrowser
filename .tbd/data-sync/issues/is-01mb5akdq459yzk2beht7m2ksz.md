---
type: is
id: is-01mb5akdq459yzk2beht7m2ksz
title: "PR #1355 C3: Use local monotonic observation in DirLock reclaim, decouple grace/stale from timeout, and eliminate release rmdir race"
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
created_at: 2026-12-31T05:54:09.763Z
updated_at: 2026-12-31T05:54:10.599Z
started_at: 2026-12-31T05:54:10.598Z
---
Severity: High | PR #1355 | Review C: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570801060
Locations: src/metabrowser/dir_lock.py:45-48, 211-265, 288-294, 390, 408-433, src/metabrowser/recent_targets.py:181, 577
