---
type: is
id: is-01ma89ba76d3pbkzed2mp7m0pq
title: "PR #1132 A10: Drive /pulls facets from page-owned rowLines/rowReadiness lanes without 100-row cap or sidebar clobber"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-d2920dc1@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma89b1xfn3n4jd86d9s51qmr
hold: null
hold_until: null
review: null
created_at: 2026-12-19T23:14:16.933Z
updated_at: 2026-12-19T23:38:13.822Z
started_at: 2026-12-19T23:14:17.700Z
closed_at: 2026-12-19T23:38:13.822Z
close_reason: "Fixed in 804114ab8: gave mountPullsPage its own rowLines/rowReadiness lanes driven by mounted viewport rows and scroll events without 100-row cap or sidebar want() clobber; confirmed by test_load_more_paginates_past_display_rows_and_requests_scrolled_facets and test_cold_state_handoff_deferred_collection_and_generation_isolation."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:892-912. Give mountPullsPage its own rowLines/rowReadiness lanes driven by mounted/visible rows.
