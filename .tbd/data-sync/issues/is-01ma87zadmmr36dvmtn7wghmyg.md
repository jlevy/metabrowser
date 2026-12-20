---
type: is
id: is-01ma87zadmmr36dvmtn7wghmyg
title: "PR #1131 A6: Guard interactive targets in onKeyDown, preserve native Enter navigation, deduplicate onFocusChange, and support J/K"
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
created_at: 2026-12-19T22:50:15.348Z
updated_at: 2026-12-19T23:10:13.704Z
started_at: 2026-12-19T22:57:47.944Z
closed_at: 2026-12-19T23:10:13.704Z
close_reason: "Fixed in ec226262e: guarded interactive targets in onKeyDown, preserved native Enter when onActivate is omitted, deduplicated onFocusChange, and added uppercase J/K support; confirmed by test_interactive_target_guards_single_focus_callback_jk_pending_and_href_safety"
resolution: null
duplicate_of: null
---
High. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/object-list.js:339-345, 431-448, 829-834, 1302-1335.
