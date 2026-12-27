---
type: is
id: is-01marsx2kzcbrtf1ajftnasfd9
title: The Issues list says there are no open issues when its first read fails
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
review: null
created_at: 2026-12-26T09:11:27.103Z
updated_at: 2026-12-27T16:05:44.556Z
started_at: 2026-12-26T09:12:02.175Z
closed_at: 2026-12-27T16:05:44.556Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Found 2026-12-26 on main 05df6ab6b (real browser, real server, fake gh). With the first read refused, answered 500, or never answered (after its 10 s allowance) the page says 'No open issues.' with no notice and no Retry, and sends nothing again in 240 s. With the read answered in the same state it says 'GitHub is temporarily unavailable. Retry'. The Issues panel also says '0 issues' beside 'Could not reach GitHub.'
