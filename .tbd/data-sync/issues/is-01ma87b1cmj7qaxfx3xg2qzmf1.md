---
type: is
id: is-01ma87b1cmj7qaxfx3xg2qzmf1
title: "PR #1130 A7: Reject bool generation in collection_envelope"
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
created_at: 2026-12-19T22:39:10.739Z
updated_at: 2026-12-19T22:47:17.097Z
started_at: 2026-12-19T22:39:56.593Z
closed_at: 2026-12-19T22:47:17.097Z
close_reason: "Fixed in 23f52e94a: rejected bool generation in collection_envelope; confirmed by test_objects_common.py."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: src/metabrowser/objects/common.py:339-356. Guard isinstance(generation, bool) and raise TypeError.
