---
type: is
id: is-01ma87zbvnrd79qphzfcyzp7w3
title: "PR #1131 A9: Support ref.parent in canonicalObjectKey, validate href schemes, and wire mb.objects to metabrowser:pin-changed (also #1132 A16/A17)"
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
created_at: 2026-12-19T22:50:16.820Z
updated_at: 2026-12-19T23:10:14.938Z
started_at: 2026-12-19T22:55:25.521Z
closed_at: 2026-12-19T23:10:14.938Z
close_reason: "Fixed in ec226262e: added recursive parent encoding to canonicalObjectKey, validated safe href schemes in validateObjectHeader and object-list.js, and wired singleton mb.objects to metabrowser:pin-changed (0 eager bytes added); confirmed by test_normalizer_merge_precedence_and_atomic_facets, test_projection_refresh_during_read_idle_eviction_collection_invalidation_and_pin_event, and test_interactive_target_guards_single_focus_callback_jk_pending_and_href_safety"
resolution: null
duplicate_of: null
---
Medium (High in #1132 A16). PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150) and PR #1132 whole-stack A16/A17. Where: src/metabrowser/static/plugin-sdk-views.js:4170-4181, 4234-4236, 5023-5039; src/metabrowser/static/object-list.js:772, 897.
