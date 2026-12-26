---
type: is
id: is-01mapr411f7y89apnyw7kmeycc
title: View on GitHub corner grows 1px as its button lands, failing the stack page's first-paint check
kind: bug
status: closed
priority: 2
version: 3
delegate: claude-code@vm
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-25T14:01:48.847Z
updated_at: 2026-12-25T16:39:15.404Z
started_at: 2026-12-25T14:19:17.387Z
closed_at: 2026-12-25T16:39:15.404Z
close_reason: "Fixed in the stack merged to main at e96cb8b95: the button's slot no longer grows as the counterpart answer lands"
resolution: null
duplicate_of: null
---
On main, .view-header-end has automatic height: the counterpart button's baseline sits half a pixel off the title strut's, so the corner grew from 30 to 31 px when /api/counterpart answered. tests/test_github_stack_page_chrome.py ('nothing moves from first paint') fails whenever the first frame precedes the answer; it reproduced on main and on PR #1228 in CI. Fix: a fixed block size on the corner.
