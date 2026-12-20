---
type: is
id: is-01ma89bb2acqkfszg4j34rd11a
title: "PR #1132 A11: Use avatarUrl allowlist, abortable non-latching ensureLabelColors, and tip in labelsKey"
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
created_at: 2026-12-19T23:14:17.801Z
updated_at: 2026-12-19T23:38:14.205Z
started_at: 2026-12-19T23:14:18.576Z
closed_at: 2026-12-19T23:38:14.205Z
close_reason: "Fixed in 804114ab8: replaced safeAvatar with pull-page.js avatarUrl, passed page AbortSignal and non-latching retry to ensureLabelColors, and included tip in labelsKey; confirmed by test_describe_pull_wide_row_projects_branches_labels_and_facets and test_pulls_page_mounts_counts_activation_facets_and_filter_sync."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:68-70, 293, 813-863. Reuse avatarUrl from pull-page.js, pass AbortSignal, retry transient failure, include l.tip in labelsKey.
