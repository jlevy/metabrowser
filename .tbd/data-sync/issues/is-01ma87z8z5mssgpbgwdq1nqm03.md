---
type: is
id: is-01ma87z8z5mssgpbgwdq1nqm03
title: "PR #1131 A3: Split syncData/syncWindow for O(log N + visible) scrolling, measure sections, and anchor before range()"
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
created_at: 2026-12-19T22:50:13.860Z
updated_at: 2026-12-19T23:10:12.572Z
started_at: 2026-12-19T22:57:47.588Z
closed_at: 2026-12-19T23:10:12.572Z
close_reason: "Fixed in ec226262e: split syncData/syncWindow for O(log N + visible) scrolling, measured mounted section headings, reused spacers, and applied virtual anchor before range(); confirmed by test_virtualized_scroll_avoids_rebuilds_and_large_prepend_mounts_anchor"
resolution: null
duplicate_of: null
---
High. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/object-list.js:1069-1299, 1337-1341.
