---
type: is
id: is-01m8t62fnwgkxtttwv6tgkz8v6
title: "PR #1003 C1: --stream waits for a settled-phase change that never comes when discovery settles before the snapshot"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t622zmmt3m5anpvpzsys6p
hold: null
hold_until: null
created_at: 2026-12-02T01:31:58.012Z
updated_at: 2026-12-02T01:33:50.777Z
started_at: 2026-12-02T01:33:50.777Z
---
Medium. Plan step 0.7 (plan:557-562); events_route.py _project_change/_change_is_covered (a covered change is never forwarded), _read_snapshot; walk.py build_tree_envelope (watch_mode off, settled set READY/WATCHING/FAILED/STOPPED); FsSnapshot carries only complete. Fix: end at the first settled phase the snapshot's own read or a later change reports, expose the phase, add a golden for a tree that settles before the snapshot; match step 0.7's branch claude/mb-fdu-p0-7-walk-stream. Review C on #1003: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331588812
