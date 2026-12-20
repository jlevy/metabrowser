---
type: is
id: is-01ma87z8fhn340ws4qw94nyq7r
title: "PR #1131 A2: Initialize disclosure state on mount/re-mount and remove stale object/position closures in object-list.js"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-fa288730@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87yn8yvekps0wvfezm7e90
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:50:13.360Z
updated_at: 2026-12-19T23:10:12.176Z
started_at: 2026-12-19T22:57:47.218Z
closed_at: 2026-12-19T23:10:12.176Z
close_reason: "Fixed in ec226262e: extracted syncRowDisclosure invoked on initial/virtual remount and stored mutable object/position on MountedRowRecord; confirmed by test_disclosure_init_remount_and_fresh_closures"
resolution: null
duplicate_of: null
---
High. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/object-list.js:745-762, 822-834, 858-868, 921-938, 1185-1192, 1210-1217.
