---
type: is
id: is-01marsx355mdeb0kxcgee292aw
title: The Issues list stops polling after one failed poll
kind: bug
status: in_progress
priority: 2
version: 2
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T09:11:27.653Z
updated_at: 2026-12-26T09:12:02.573Z
started_at: 2026-12-26T09:12:02.573Z
---
Found 2026-12-26 on main 05df6ab6b (real browser). With a fetch running, one status read per view answered 500: neither view read again in 57 s and the page kept 'Refreshing...' with no rows while the server had the list current. By reading: readWindow in builtin_plugins/github/issues-panel.js reschedules only on 200 and 304.
