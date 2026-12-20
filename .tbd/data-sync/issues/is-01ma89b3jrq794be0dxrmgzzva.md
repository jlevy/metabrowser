---
type: is
id: is-01ma89b3jrq794be0dxrmgzzva
title: "PR #1132 A2: Render /pulls header countSummary via countPartsNodes preserving counts and bold styling"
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
created_at: 2026-12-19T23:14:10.135Z
updated_at: 2026-12-19T23:38:10.866Z
started_at: 2026-12-19T23:14:10.882Z
closed_at: 2026-12-19T23:38:10.866Z
close_reason: "Fixed in 804114ab8: rendered .view-header-line counts via mb.countPartsNodes preserving bold .summary-number spans; confirmed by test_pulls_page_mounts_counts_activation_facets_and_filter_sync and test_pulls_wide_row_page_layout_facets_and_themes_in_chrome."
resolution: null
duplicate_of: null
---
Severity: High. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:685-719. Replace broken formatCountPartsText reading nonexistent part.text with mb.countPartsNodes / MetabrowserFormatters.countPartsHtml.
