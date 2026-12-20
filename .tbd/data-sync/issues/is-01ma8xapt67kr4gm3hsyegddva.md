---
type: is
id: is-01ma8xapt67kr4gm3hsyegddva
title: "pull request #1136 A3: Preserve clean idle abort state and resume polling/auto-POST on re-acquire"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-7972c022@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8xan0np5c44tz1xat5qerr
hold: null
hold_until: null
review: null
created_at: 2026-12-20T05:03:28.581Z
updated_at: 2026-12-20T05:22:32.397Z
started_at: 2026-12-20T05:03:32.956Z
closed_at: 2026-12-20T05:22:32.397Z
close_reason: "Fixed in bd828aabb: bumped proj.epoch and cleared inFlight before onIdle() on cancel-capable projections, tracked activePostController to reset autoRefreshAttempted on aborted cold POST, and added onResume() to restart unsettled polling/auto-POST on re-acquire; confirmed by test_on_idle_and_reacquire_resumes_all_three_unsettled_states."
resolution: null
duplicate_of: null
---
Severity: High. pull request #1136 Review A (https://github.com/jlevy/metabrowser/pull/1136). Locations: src/metabrowser/static/plugin-sdk-views.js:5241-5249, 5322-5327, 5362-5371, 5544-5674, 5691-5955.
