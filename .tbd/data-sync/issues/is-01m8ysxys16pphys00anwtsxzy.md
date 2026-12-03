---
type: is
id: is-01m8ysxys16pphys00anwtsxzy
title: Qualify the README demo stack with the current vidtk
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1012
    at: 2026-12-03T20:52:22.839Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tea5pgdemjy8yegfsy7chm
hold: null
hold_until: null
review: null
created_at: 2026-12-03T20:35:58.879Z
updated_at: 2026-12-03T21:07:18.822Z
started_at: 2026-12-03T20:36:12.235Z
closed_at: 2026-12-03T21:07:18.821Z
close_reason: Verified latest Metabrowser main and both draft PR heads. Native README recording passes all ten checks. Set 81d87e29dd06 is staged, passes HTTP read-back, and passes the local publish preflight before GitHub. Both calibrated transition checks and the exact-head GitHub CI runs passed. Publication stays on mb-44an for operator confirmation.
resolution: null
duplicate_of: null
---
Refresh Metabrowser stack #1013 (#1011 and #1012) against main with the pinned vidtk submodule. Check the scripted native README journey and both transition fixtures, and verify locally before uploads. The first-publication step stays on the parent.

## Notes

Native GitHub stack #1013 is on Metabrowser main 7d342d7 with vidtk pin 979fc76. Plan eb90446 and publish 8c1e42d passed their exact-head CI runs. The 15-step native take passed all ten checks. Prepared set 81d87e29dd06 passed digest and size read-back for all five files on loopback. Both calibrated transition runs passed without blank frames or unexplained gaps. The ready media is staged under attic/gui-demo/quick-macos-frame in the dedicated worktree. Evidence is in the shared vidtk-main-stabilization-01a2394f evidence directory under metabrowser/readme-demo-8c1e42d and metabrowser/readme-demo-289b540. The first public demos release remains on the parent task for operator confirmation.
