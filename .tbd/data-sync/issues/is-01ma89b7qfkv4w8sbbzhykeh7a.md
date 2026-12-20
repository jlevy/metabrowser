---
type: is
id: is-01ma89b7qfkv4w8sbbzhykeh7a
title: "PR #1132 A7: Pass incoming top.generation to holdRows and namespace feed per filter"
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
created_at: 2026-12-19T23:14:14.382Z
updated_at: 2026-12-19T23:38:12.706Z
started_at: 2026-12-19T23:14:15.132Z
closed_at: 2026-12-19T23:38:12.706Z
close_reason: "Fixed in 804114ab8: passed incoming top.generation and filter name to holdRows/ingestObjects and namespaced mb.objects feeds per filter (pulls-list:<name>, pulls-stacks); confirmed by test_cold_state_handoff_deferred_collection_and_generation_isolation."
resolution: null
duplicate_of: null
---
Severity: High. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-panel.js:904-926, 2016-2018, 2530, 2643-2654, 3602. Pass top.generation and list name explicitly; scope feed to pulls-list:<name>.
