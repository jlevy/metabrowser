---
type: is
id: is-01ma89bbxqe43swas078mvb327
title: "PR #1132 A12: Fix invalid readiness tone ok, verify real avatar img preservation, and exercise real facet lanes in tests"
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
created_at: 2026-12-19T23:14:18.678Z
updated_at: 2026-12-19T23:38:14.593Z
started_at: 2026-12-19T23:14:19.415Z
closed_at: 2026-12-19T23:38:14.593Z
close_reason: "Fixed in 804114ab8: replaced invalid readiness tone ok with success, added CDP Fetch intercept for real avatars.githubusercontent.com <img> preservation, and drove Chrome facets solely via real rowLines/rowReadiness lanes; confirmed by test_pulls_wide_row_page_layout_facets_and_themes_in_chrome and test_pulls_page_mounts_counts_activation_facets_and_filter_sync."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: tests/dom/github-pulls-page-chrome.mjs, tests/dom/github-pulls-page-session.js, tests/golden/cli-ui-github-pulls-page.tryscript.md.
