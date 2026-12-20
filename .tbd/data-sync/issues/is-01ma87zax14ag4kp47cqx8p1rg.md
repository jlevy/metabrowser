---
type: is
id: is-01ma87zax14ag4kp47cqx8p1rg
title: "PR #1131 A7: Fix projection refresh during read(), bound idle projection retention, and close post-release/invalidation subscriber leaks"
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
created_at: 2026-12-19T22:50:15.840Z
updated_at: 2026-12-19T23:10:14.107Z
started_at: 2026-12-19T22:55:25.158Z
closed_at: 2026-12-19T23:10:14.107Z
close_reason: "Fixed in ec226262e: superseded offline read() on explicit refresh(), bounded idle projection LRU retention with source.dispose(), guarded post-release subscribe/refresh, and notified/cleaned collection handles on invalidation/release; confirmed by test_projection_refresh_during_read_idle_eviction_collection_invalidation_and_pin_event"
resolution: null
duplicate_of: null
---
Medium. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/plugin-sdk-views.js:4427-4432, 4756-4777, 4814-4852, 4897-4927.
