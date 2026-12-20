---
type: is
id: is-01ma89b2r3f0vtsm33twnhy3ek
title: "PR #1132 A1: Fix /pulls row activation navigation via activeSession.open or openRoute"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-d2920dc1@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma89b1xfn3n4jd86d9s51qmr
hold: null
hold_until: null
review: null
created_at: 2026-12-19T23:14:09.283Z
updated_at: 2026-12-19T23:38:10.486Z
started_at: 2026-12-19T23:14:10.029Z
closed_at: 2026-12-19T23:38:10.486Z
close_reason: "Fixed in 804114ab8: routed /pulls row activation through activeSession.controller.activate (when shown) or mb.navigation.openRoute instead of mb.navigation.open; confirmed by test_pulls_page_mounts_counts_activation_facets_and_filter_sync, test_cold_state_handoff_deferred_collection_and_generation_isolation, and test_pulls_wide_row_page_layout_facets_and_themes_in_chrome."
resolution: null
duplicate_of: null
---
Severity: Blocker. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:1068-1074. Route activation through activeSession?.open / mb.navigation.openRoute(object.href) instead of mb.navigation.open({path}).
