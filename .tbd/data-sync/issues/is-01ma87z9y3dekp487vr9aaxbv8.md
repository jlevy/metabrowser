---
type: is
id: is-01ma87z9y3dekp487vr9aaxbv8
title: "PR #1131 A5: Prevent ensure() from joining aborted flights and populate facet cache from direct load() returns"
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
created_at: 2026-12-19T22:50:14.850Z
updated_at: 2026-12-19T23:10:13.324Z
started_at: 2026-12-19T22:55:24.787Z
closed_at: 2026-12-19T23:10:13.324Z
close_reason: "Fixed in ec226262e: removed flightKey before aborting last waiter, refused joining aborted flights, and populated facet cache from direct/structured load() returns; confirmed by test_aborted_ensure_relaunches_direct_load_caches_facets_and_cap_stays_o1"
resolution: null
duplicate_of: null
---
High. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/plugin-sdk-views.js:4634-4729.
