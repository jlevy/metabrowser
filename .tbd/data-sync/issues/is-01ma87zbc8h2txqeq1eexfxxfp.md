---
type: is
id: is-01ma87zbc8h2txqeq1eexfxxfp
title: "PR #1131 A8: Fix object-list.js pending cleanup, collapsed focus, stable section keys, window guard, and setCurrent sync"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-fa288730@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87yn8yvekps0wvfezm7e90
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:50:16.327Z
updated_at: 2026-12-19T23:10:14.559Z
started_at: 2026-12-19T22:57:48.301Z
closed_at: 2026-12-19T23:10:14.559Z
close_reason: "Fixed in ec226262e: cleared root on empty pending, restricted focus to visible rows, keyed sections by (id, occurrence), guarded window lookup, and mounted/re-described current rows in setCurrent(); confirmed by test_interactive_target_guards_single_focus_callback_jk_pending_and_href_safety and test_pane_keyboard_disclosure_sections_and_in_place_updates"
resolution: null
duplicate_of: null
---
Medium. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/object-list.js:264, 331-345, 629, 1098-1122, 1370-1374.
