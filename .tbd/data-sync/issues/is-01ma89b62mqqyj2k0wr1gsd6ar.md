---
type: is
id: is-01ma89b62mqqyj2k0wr1gsd6ar
title: "PR #1132 A5: Fix /pulls Load More button condition, pagination wiring, and stable button node"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-d2920dc1@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma89b1xfn3n4jd86d9s51qmr
hold: null
hold_until: null
review: null
created_at: 2026-12-19T23:14:12.691Z
updated_at: 2026-12-19T23:38:11.960Z
started_at: 2026-12-19T23:14:13.426Z
closed_at: 2026-12-19T23:38:11.960Z
close_reason: "Fixed in 804114ab8: added canLoadMore/loadingMore to PullsModel matching extendDisplay() bounds and kept one persistent Load More <button> node in /pulls; confirmed by test_load_more_paginates_past_display_rows_and_requests_scrolled_facets."
resolution: null
duplicate_of: null
---
Severity: High. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:938-949 and pulls-panel.js:668-676, 3685-3732. Expose explicit canLoadMore on controller model and reuse one stable button node.
