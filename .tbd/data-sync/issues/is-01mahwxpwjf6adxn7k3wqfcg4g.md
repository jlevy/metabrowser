---
type: is
id: is-01mahwxpwjf6adxn7k3wqfcg4g
title: Validate repo-pulse and contributors JS session envelopes against real backend models and trim golden-mirror pytest checks
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
review: null
created_at: 2026-12-23T16:49:32.556Z
updated_at: 2026-12-23T17:56:12.724Z
started_at: 2026-12-23T17:50:50.405Z
closed_at: 2026-12-23T17:56:12.724Z
close_reason: Implemented in Phase 1 Layer 3 (stack/err-p1-3-test-and-golden-cleanup)
resolution: null
duplicate_of: null
---
Follow tests/test_event_reports_session.py bidirectional cross-boundary pattern for tests/dom/repo-pulse-session.js and tests/dom/contributors-session.js (removing hand-crafted fake {outcome: "failed", message: "Network offline"} mocks so real backend PullRefreshStamp envelopes are exercised), and replace golden-mirror field-by-field assertions in tests/test_repo_pulse_session.py and tests/test_contributors_session.py with focused semantic invariants.
