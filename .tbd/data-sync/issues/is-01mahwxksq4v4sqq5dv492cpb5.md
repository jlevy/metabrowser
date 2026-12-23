---
type: is
id: is-01mahwxksq4v4sqq5dv492cpb5
title: Add AST gate and negative probe banning last_refresh.message reads in UI scripts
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
created_at: 2026-12-23T16:49:29.396Z
updated_at: 2026-12-23T17:33:29.030Z
started_at: 2026-12-23T17:09:30.683Z
closed_at: 2026-12-23T17:33:29.030Z
close_reason: Implemented in Phase 1 Layer 1 (stack/err-p1-1-outcome-policy-and-gates)
resolution: null
duplicate_of: null
---
Extend tests/dom/reader-message-literals.mjs and tests/test_reader_messages.py with a TypeScript AST rule and planted-violation negative probe forbidding reads of .message off last_refresh / lastRefresh / ghLast / refresh-stamp bindings outside console.* and diagnostic log viewers (event-reports.js, event-log-views.js). Mechanically enforces the assumption in SERVER_ALLOWLIST.
