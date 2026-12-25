---
type: is
id: is-01m8hsk1j3j63phape41hbvq5f
title: Verify explicit sources in Chromium and native WebKit
kind: task
status: closed
priority: 2
version: 8
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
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
updated_at: 2026-12-25T01:48:50.995Z
started_at: 2026-11-28T22:19:48.702Z
closed_at: 2026-11-29T05:44:03.836Z
close_reason: "The navigation stack #942 passed exact-head Linux and macOS workflows across #930, #940 and #941. Browser and native history, branch freshness, pinned revisions, clipboard, and title-bar layout were verified end to end. Independent reviews, guides, and disposition replies are published."
resolution: null
duplicate_of: null
---
Advance main while away, restore the named URL, repeat with a fixed revision and a second window, and verify copied URLs and ordinary history traversal.

## Notes

Real Chromium passed qualified source selection and native WebKit passed an eight-checkpoint two-window history trace, including ref advancement and deletion. The exact-stack macOS and Linux workflows are the final handoff gate.
