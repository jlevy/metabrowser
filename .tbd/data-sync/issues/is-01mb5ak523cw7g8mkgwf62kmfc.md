---
type: is
id: is-01mb5ak523cw7g8mkgwf62kmfc
title: "PR #1355 B5: Verify 0700 XDG_RUNTIME_DIR/TMPDIR parents before /tmp fallback and use $(id -u) in remedies"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-3802ffa6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb56qza14dwg2svv9r8v4k3v
hold: null
hold_until: null
review: null
created_at: 2026-12-31T05:54:00.898Z
updated_at: 2026-12-31T07:02:02.619Z
started_at: 2026-12-31T05:54:01.865Z
closed_at: 2026-12-31T07:02:02.619Z
close_reason: "Fixed in 45cc14194 (PR #1355 head 0602609ae); verified locally and in CI runs 52915724008 and 52915724171."
resolution: null
duplicate_of: null
---
Severity: Medium | PR #1355 | Review B: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570676541
Locations: src/metabrowser/cache/mount_locality.py:74, 83, 546-616
