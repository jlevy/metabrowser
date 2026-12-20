---
type: is
id: is-01ma87b0sekvnfkxz5wc2zee8h
title: "PR #1130 A6: Normalize ChangeTotals.statuses keys across GitHub and Git projections"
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
created_at: 2026-12-19T22:39:10.125Z
updated_at: 2026-12-19T22:47:16.719Z
started_at: 2026-12-19T22:39:56.220Z
closed_at: 2026-12-19T22:47:16.719Z
close_reason: "Fixed in 23f52e94a: normalized GitHub removed to deleted in ChangeTotals.from_change_sums and documented canonical statuses; confirmed by test_objects_common.py."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: src/metabrowser/objects/common.py:222-269. Normalize GitHub 'removed' to 'deleted' in ChangeTotals.from_change_sums and document canonical status keys.
