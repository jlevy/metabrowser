---
type: is
id: is-01m8hp1z3amzj1rf3m309t1hcc
title: Verify the native and browser navigation trace end to end
kind: task
status: closed
priority: 2
version: 9
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hj8h41e2h8xzznm95n3bpq
hold: null
hold_until: null
created_at: 2026-11-28T18:18:08.361Z
updated_at: 2026-12-25T01:48:49.402Z
started_at: 2026-11-28T18:46:24.486Z
closed_at: 2026-11-29T05:40:21.458Z
close_reason: Verified native routing, menus, shortcut behavior, clipboard, compact layout, and badge display through the live demo and independent AppKit probe.
resolution: null
duplicate_of: null
---

## Notes

The combined app at 68b86833 was rebuilt and opened on the source-routing fixture. Verified command and bare bracket navigation, nonadjacent jumps in held Back and Forward menus, and readable history labels for the worktree, branch, and revision. Back restored the current main tip after it advanced, and Forward restored the same fixed commit. Copied the full branch URL from the title bar and pasted it back into the local demo to verify the exact string. AppKit geometry was independently measured at 480 and 1,000 points, with five points above and below. The permanent real-window test passed locally. The AppKit probe verified Shift badges appearing next to their arrows and disappearing, and the native bridge exercises modifier handling. The isolated demo remains open at the live main proof.
