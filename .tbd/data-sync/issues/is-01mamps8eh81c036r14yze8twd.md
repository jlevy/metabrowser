---
type: is
id: is-01mamps8eh81c036r14yze8twd
title: "Layer 4: Implement native AppKit swipe navigation, HorizontalScrollProbe, edge chevron pill, and title-bar pulse"
kind: feature
status: closed
priority: 2
version: 8
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
delegate: antigravity-9c04149d@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mamps9c5jspmmbcps8dr3p0a
parent_id: is-01mamnstq296tsjgn38wjfypg8
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-25T01:43:54.338Z
created_at: 2026-12-24T18:59:58.544Z
updated_at: 2026-12-25T01:50:10.726Z
started_at: 2026-12-24T19:38:59.592Z
closed_at: 2026-12-25T01:43:54.338Z
close_reason: "Merged in Stack #942 (#930/#940/#941/#1209) onto main at aa5589531f43a0eb8e762c3601f6c69f8a75b9fe"
resolution: null
duplicate_of: null
---

## Notes

Branch: fix_webview_swipe_navigation @ 96b614ab8 (rebased onto origin/main 8d0996571). PR #1209 (Layer 4 of Stack #942). Native AppKit trackpad swipe + HorizontalScrollProbe + rounded-square SwipeIndicatorView edge chevron + NavigationArrow.pulse() + frameless right-aligned Copy icon & unified clickable URL+arrow button + pure AppKit tooltips. CI passed (23/23, including macOS app).
