---
type: is
id: is-01ma87zctwey1rpfqsm3bjjzyc
title: "PR #1131 A11: Dispatch modifier chords in tests/dom/object-list-session.js and verify defaultPrevented === false"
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
created_at: 2026-12-19T22:50:17.819Z
updated_at: 2026-12-19T23:10:15.710Z
started_at: 2026-12-19T23:01:56.341Z
closed_at: 2026-12-19T23:10:15.710Z
close_reason: "Fixed in ec226262e: added Alt/Ctrl/Meta modifier-chord dispatches in tests/dom/object-list-session.js verifying defaultPrevented === false and unchanged focus/activations; confirmed by test_pane_keyboard_disclosure_sections_and_in_place_updates and tests/test_modified_keys.py"
resolution: null
duplicate_of: null
---
Medium. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: tests/test_modified_keys.py:135-142; tests/dom/object-list-session.js:394-402, 472-479.
