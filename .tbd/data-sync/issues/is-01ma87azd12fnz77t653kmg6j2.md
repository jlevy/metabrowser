---
type: is
id: is-01ma87azd12fnz77t653kmg6j2
title: "PR #1130 A4: Reject empty merged_at and unknown state in derive_pull_request_state"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-b5b5500d@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87afha714qvzse5xzwx9yf
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:39:08.704Z
updated_at: 2026-12-19T22:47:15.957Z
started_at: 2026-12-19T22:39:55.467Z
closed_at: 2026-12-19T22:47:15.957Z
close_reason: "Fixed in 23f52e94a: rejected empty/whitespace merged_at and validated normalized state before returning merged; confirmed by test_objects_common.py."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: src/metabrowser/objects/common.py:138-161. Treat empty/whitespace merged_at as unset and validate normalized state before returning merged.
