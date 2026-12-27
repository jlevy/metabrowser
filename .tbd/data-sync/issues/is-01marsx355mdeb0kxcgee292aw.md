---
type: is
id: is-01marsx355mdeb0kxcgee292aw
title: The Issues list stops polling after one failed poll
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
review: null
created_at: 2026-12-26T09:11:27.653Z
updated_at: 2026-12-27T16:05:44.564Z
started_at: 2026-12-26T09:12:02.573Z
closed_at: 2026-12-27T16:05:44.564Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Found 2026-12-26 on main 05df6ab6b (real browser). With a fetch running, one status read per view answered 500: neither view read again in 57 s and the page kept 'Refreshing...' with no rows while the server had the list current. By reading: readWindow in builtin_plugins/github/issues-panel.js reschedules only on 200 and 304.
