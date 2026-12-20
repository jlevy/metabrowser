---
type: is
id: is-01ma87z7zr77q7vs0qd2gsec0b
title: "PR #1131 A1: Scope-guard async ensure() and runProjection() against setScope()/invalidateScope()"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-fa288730@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87yn8yvekps0wvfezm7e90
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:50:12.855Z
updated_at: 2026-12-19T23:10:11.801Z
started_at: 2026-12-19T22:55:24.068Z
closed_at: 2026-12-19T23:10:11.801Z
close_reason: "Fixed in ec226262e: scope epochs + per-projection epoch + abort/delete inFlightEnsures on invalidateScope; confirmed by test_scope_guarded_async_ensure_and_projection_prevent_poisoning"
resolution: null
duplicate_of: null
---
Blocker. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/plugin-sdk-views.js:4416-4452, 4654-4673, 4814-4852. Stale in-flight ensure() and runProjection() responses poison the new scope after setScope()/invalidateScope().
