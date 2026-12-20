---
type: is
id: is-01ma89b9cgsewf15c90e0m5mr2
title: "PR #1132 A9: Subscribe pulls collection source to subscribeActivePullsPanel for deferred mount handoff"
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
created_at: 2026-12-19T23:14:16.079Z
updated_at: 2026-12-19T23:38:13.432Z
started_at: 2026-12-19T23:14:16.831Z
closed_at: 2026-12-19T23:38:13.432Z
close_reason: "Fixed in 804114ab8: subscribed registered pulls collection source to subscribeActivePullsPanel for automatic wake-up and cleanup on release; confirmed by test_cold_state_handoff_deferred_collection_and_generation_isolation."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:533-634, 657-664. Rebind and notify subscribers when Pulls panel mounts or unmounts.
