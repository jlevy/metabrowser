---
type: is
id: is-01maq7cchh2kjdgqjwqh8etms6
title: Retry a GitHub hold's lift that does not take, and close the review's test gaps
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
created_at: 2026-12-25T18:28:31.409Z
updated_at: 2026-12-25T19:10:58.955Z
started_at: 2026-12-25T19:10:58.955Z
---
Follow-up to https://github.com/jlevy/metabrowser/pull/1233 from its second review: re-arm at a bounded backoff when a lift's re-read still names a past time or fails (server clock behind the browser's, as with metab remote); pin the surviving mutations; one owner for the Contributors enrichment ask, which is sent twice; split the Pulls list's warm pause by lane so a refused background batch cannot delay visible demand.
