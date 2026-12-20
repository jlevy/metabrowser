---
type: is
id: is-01ma87b22257rbsr91nzmtvd80
title: "PR #1130 A8: Pin vocabulary tuples to Literal aliases and test ChangeTotals invalid statuses"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-b5b5500d@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87afha714qvzse5xzwx9yf
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:39:11.425Z
updated_at: 2026-12-19T22:47:17.468Z
started_at: 2026-12-19T22:39:56.962Z
closed_at: 2026-12-19T22:47:17.468Z
close_reason: "Fixed in 23f52e94a: pinned ObjectType/ViewShape Literal args to tuples and tested ChangeTotals invalid statuses; confirmed by test_objects_common.py."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: tests/test_objects_common.py:36-42,166-219. Assert OBJECT_TYPES == get_args(ObjectType.__value__) and VIEW_SHAPES == get_args(ViewShape.__value__), and add negative validation tests for ChangeTotals.statuses.
