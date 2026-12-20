---
type: is
id: is-01ma87zdvcr8hhq73g5edhsxw5
title: "PR #1131 A13: Freeze frame.slots in mountFrame and share canonicalObjectKey helper with object-list.js"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-fa288730@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87yn8yvekps0wvfezm7e90
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:50:18.859Z
updated_at: 2026-12-19T23:10:16.458Z
started_at: 2026-12-19T22:57:48.658Z
closed_at: 2026-12-19T23:10:16.458Z
close_reason: "Fixed in ec226262e: froze frame.slots in mountFrame and delegated objectRefKey/isSafeRowHref in object-list.js to MetabrowserObjectStore helpers when loaded; confirmed by test_sdk_view_header_frame_updates_in_place_and_disposes and test_interactive_target_guards_single_focus_callback_jk_pending_and_href_safety"
resolution: null
duplicate_of: null
---
Low (Suggestion). PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/view-header.js:465,514,522; src/metabrowser/static/object-list.js:32-34.
