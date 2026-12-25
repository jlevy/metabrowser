---
type: is
id: is-01mapr411f7y89apnyw7kmeycc
title: View on GitHub corner grows 1px as its button lands, failing the stack page's first-paint check
kind: bug
status: in_progress
priority: 2
version: 2
delegate: claude-code@vm
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-25T14:01:48.847Z
updated_at: 2026-12-25T14:19:17.387Z
started_at: 2026-12-25T14:19:17.387Z
---
On main, .view-header-end has automatic height: the counterpart button's baseline sits half a pixel off the title strut's, so the corner grew from 30 to 31 px when /api/counterpart answered. tests/test_github_stack_page_chrome.py ('nothing moves from first paint') fails whenever the first frame precedes the answer; it reproduced on main and on PR #1228 in CI. Fix: a fixed block size on the corner.
