---
type: is
id: is-01ma87z9ecd0yd9hnvzpb6rqkx
title: "PR #1131 A4: Fix put() summary merge precedence and monotonic facet revision ordering (also #1132 A17)"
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
created_at: 2026-12-19T22:50:14.347Z
updated_at: 2026-12-19T23:10:12.948Z
started_at: 2026-12-19T22:55:24.430Z
closed_at: 2026-12-19T23:10:12.948Z
close_reason: "Fixed in ec226262e: tracked owning summaryFeed/summaryGeneration without default-feed bypass or stale cross-feed recording, enforced monotonic numeric/epoch:seq generations and facet revisions; confirmed by test_normalizer_merge_precedence_and_atomic_facets"
resolution: null
duplicate_of: null
---
High. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150) and PR #1132 whole-stack A17. Where: src/metabrowser/static/plugin-sdk-views.js:4545-4582.
