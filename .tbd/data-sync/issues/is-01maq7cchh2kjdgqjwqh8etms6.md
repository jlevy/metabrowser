---
type: is
id: is-01maq7cchh2kjdgqjwqh8etms6
title: Retry a GitHub hold's lift that does not take, and close the review's test gaps
kind: bug
status: in_progress
priority: 2
version: 3
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T18:28:31.409Z
updated_at: 2026-12-25T20:27:45.839Z
started_at: 2026-12-25T19:10:58.955Z
---
Follow-up to https://github.com/jlevy/metabrowser/pull/1233 from its second review: re-arm at a bounded backoff when a lift's re-read still names a past time or fails (server clock behind the browser's, as with metab remote); pin the surviving mutations; one owner for the Contributors enrichment ask, which is sent twice; split the Pulls list's warm pause by lane so a refused background batch cannot delay visible demand.

## Notes

Status, 2026-12-25 20:30 UTC. https://github.com/jlevy/metabrowser/pull/1235 at 7ad5fb4dd passed CI but must not merge as it is.

Review results:
- Contributors "ask once" (claimSpeculative) is a regression: a target stays claimed when the server answers joined (its single-flight job drops the new targets) or when the job fails, so its details stay missing until a reload. On main, reopening the view recovers.
- Pulls list pause split by lane: the claim that rows in view waited 29 s was an artifact of the test rig. In Chromium with stubbed routes, main and the branch both ask about 0.2 s after the list lands. By reading pull_cores.py, a held batch never reaches GitHub, so the split may benefit nobody.
- The retry of a lift that does not take, and eagerness derived from current holders, passed review.

In progress: a ruling on what to keep, made by running the real server and a real browser. It also checks the merged pull requests for the same kind of false inference. Parts without a benefit in a real browser are dropped.

Two commits after 7ad5fb4dd are not pushed: a correction of the prefetch rig's stub and sampling (wanted), and an unreviewed work-in-progress repair of claimSpeculative (probably dropped).
