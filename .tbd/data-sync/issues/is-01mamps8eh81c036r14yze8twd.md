---
type: is
id: is-01mamps8eh81c036r14yze8twd
title: "Layer 4: Implement native AppKit swipe navigation, HorizontalScrollProbe, edge chevron pill, and title-bar pulse"
kind: feature
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
delegate: antigravity-9c04149d@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mamps9c5jspmmbcps8dr3p0a
parent_id: is-01mamnstq296tsjgn38wjfypg8
hold: null
hold_until: null
review: pending
review_changed_at: 2026-12-24T21:38:17.854Z
created_at: 2026-12-24T18:59:58.544Z
updated_at: 2026-12-24T23:18:44.451Z
started_at: 2026-12-24T19:38:59.592Z
---

## Notes

Branch: fix_webview_swipe_navigation @ 96b614ab8 (rebased onto origin/main 8d0996571). PR #1209 (Layer 4 of Stack #942). Native AppKit trackpad swipe + HorizontalScrollProbe + rounded-square SwipeIndicatorView edge chevron + NavigationArrow.pulse() + frameless right-aligned Copy icon & unified clickable URL+arrow button + pure AppKit tooltips. CI passed (23/23, including macOS app).
