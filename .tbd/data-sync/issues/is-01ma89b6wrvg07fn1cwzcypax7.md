---
type: is
id: is-01ma89b6wrvg07fn1cwzcypax7
title: "PR #1132 A6: Honor ?state= on cold /pulls load, sync URL query, and avoid clobbering filter on handoff"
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
created_at: 2026-12-19T23:14:13.527Z
updated_at: 2026-12-19T23:38:12.341Z
started_at: 2026-12-19T23:14:14.274Z
closed_at: 2026-12-19T23:38:12.341Z
close_reason: "Fixed in 804114ab8: parsed ?state= on cold /pulls load, synced URL query in standalone filterChanged and popstate, avoided clobbering active panel filter on handoff, and preserved filter on fallback; confirmed by test_cold_state_handoff_deferred_collection_and_generation_isolation."
resolution: null
duplicate_of: null
---
Severity: High. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:443-446, 973-988. Parse ?state=, update URL in standalone filterChanged, preserve user filter on handoff/fallback.
