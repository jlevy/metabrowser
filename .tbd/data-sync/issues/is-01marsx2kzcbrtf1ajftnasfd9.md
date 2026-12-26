---
type: is
id: is-01marsx2kzcbrtf1ajftnasfd9
title: The Issues list says there are no open issues when its first read fails
kind: bug
status: open
priority: 1
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T09:11:27.103Z
updated_at: 2026-12-26T09:11:27.103Z
---
Found 2026-12-26 on main 05df6ab6b (real browser, real server, fake gh). With the first read refused, answered 500, or never answered (after its 10 s allowance) the page says 'No open issues.' with no notice and no Retry, and sends nothing again in 240 s. With the read answered in the same state it says 'GitHub is temporarily unavailable. Retry'. The Issues panel also says '0 issues' beside 'Could not reach GitHub.'
