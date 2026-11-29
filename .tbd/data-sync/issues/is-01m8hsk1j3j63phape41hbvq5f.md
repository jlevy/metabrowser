---
type: is
id: is-01m8hsk1j3j63phape41hbvq5f
title: Verify explicit sources in Chromium and native WebKit
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-28-shared-navigation-history.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hj8hnhgn8342g68ddfp1ra
child_order_hints:
  - is-01m8j5pkff1dg6wyy3nkp9ehzq
  - is-01m8jv0z5ev0pj4cmwqwrjzqk9
hold: null
hold_until: null
created_at: 2026-11-28T19:19:53.666Z
updated_at: 2026-11-29T05:04:12.973Z
started_at: 2026-11-28T22:19:48.702Z
---
Advance main while away, restore the named URL, repeat with a fixed revision and a second window, and verify copied URLs and ordinary history traversal.

## Notes

Real Chromium passed qualified source selection and native WebKit passed an eight-checkpoint two-window history trace, including ref advancement and deletion. The exact-stack macOS and Linux workflows are the final handoff gate.
