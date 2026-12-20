---
type: is
id: is-01ma89bdjf87em1q0qz6mqjcat
title: "PR #1132 A14: Fix head.repository test fixture, retell relative ages on /pulls, and prune objectsByNumber"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-d2920dc1@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma89b1xfn3n4jd86d9s51qmr
hold: null
hold_until: null
review: null
created_at: 2026-12-19T23:14:20.366Z
updated_at: 2026-12-19T23:38:15.335Z
started_at: 2026-12-19T23:14:21.137Z
closed_at: 2026-12-19T23:38:15.335Z
close_reason: "Fixed in 804114ab8: fixed head.repository in github-pulls-panel-session.js, wired mb.retellAge on /pulls rows, and pruned dropped PR numbers from objectsByNumber; confirmed by test_pulls_page_mounts_counts_activation_facets_and_filter_sync, test_cold_state_handoff_deferred_collection_and_generation_isolation, and cli-ui-github-pulls-panel.tryscript.md."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: tests/dom/github-pulls-panel-session.js:1344, pulls-page.js:346-354, pulls-panel.js:889.
