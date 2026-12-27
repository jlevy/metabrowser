---
type: is
id: is-01maq7cchh2kjdgqjwqh8etms6
title: Retry a GitHub hold's lift that does not take, and close the review's test gaps
kind: bug
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T18:28:31.409Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-25T19:10:58.955Z
closed_at: 2026-12-25T21:27:14.629Z
close_reason: Merged in https://github.com/jlevy/metabrowser/pull/1235
resolution: null
duplicate_of: null
---
Follow-up to https://github.com/jlevy/metabrowser/pull/1233 from its second review: re-arm at a bounded backoff when a lift's re-read still names a past time or fails (server clock behind the browser's, as with metab remote); pin the surviving mutations; one owner for the Contributors enrichment ask, which is sent twice; split the Pulls list's warm pause by lane so a refused background batch cannot delay visible demand.

## Notes

Merged 2026-12-25 as https://github.com/jlevy/metabrowser/pull/1235 (main 8b2d7522f), after a ruling made by running the real server and Chromium.

Kept: reading again when a hold's lift does not take, the tests for it, eagerness from current holders, and the corrected prefetch rig. Added: the Releases retry crash found by the ruling (a single-use slot entered once a page). Dropped by revert: claimSpeculative and one pause per lane.

Facts settled against the real server, for later work:
- joined drops the ask's targets. A failed contributors job writes nothing and backs off 60 s. A batch is capped at 20 commits and 20 logins.
- A refusal from the speculative share alone answers not_due with hold null, the same as satisfied.
- Held, busy, joined, and not_due answers never reach GitHub.
- The server lifts a hold within 10 ms of retry_at.
