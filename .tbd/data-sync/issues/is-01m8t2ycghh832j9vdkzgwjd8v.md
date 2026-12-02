---
type: is
id: is-01m8t2ycghh832j9vdkzgwjd8v
title: "PR #1006 A2: inventory_unavailable loses its traceback and span error"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t2ybeg2s4q1rhbq61nap63
hold: null
hold_until: null
created_at: 2026-12-02T00:37:17.969Z
updated_at: 2026-12-02T00:37:23.184Z
started_at: 2026-12-02T00:37:23.184Z
---
src/metabrowser/server.py:6319-6325, events_route.py:487 and :784. Fix: exc_info=error for UNAVAILABLE, moved version stays INFO with no traceback; stream paths log inventory_unavailable at the route's level. Severity: Low. PR #1006, review A: https://github.com/jlevy/metabrowser/pull/1006#issuecomment-7330731870
