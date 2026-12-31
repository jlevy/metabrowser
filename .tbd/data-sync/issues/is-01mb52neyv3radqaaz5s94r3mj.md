---
type: is
id: is-01mb52neyv3radqaaz5s94r3mj
title: "PR #1352 B3/B6: Enforce session.lease, session-scoped root, no host-path leak, and token bounds in describe_handler"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-c8a71cd6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4yhtarbjvkee0scd6tw7rp
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:35:27.962Z
updated_at: 2026-12-31T05:52:51.383Z
started_at: 2026-12-31T03:36:00.706Z
closed_at: 2026-12-31T05:52:51.383Z
close_reason: "Fixed in PR #1352 commits c3a344940 and c58f1542e (all 25/25 CI checks green including CI/ci-ok and macOS Xcode build)"
resolution: null
duplicate_of: null
---
Review B B3 (High) + B6 (Low): routes.py:194,280,325-326,345-377, source.py:1653,1690.
