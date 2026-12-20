---
type: is
id: is-01ma8xapb5eha91gzh0grs1z4j
title: "pull request #1136 A2: Wake repo-metadata refresh poll sleep on cancelWork to prevent permanent hang"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-7972c022@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8xan0np5c44tz1xat5qerr
hold: null
hold_until: null
review: null
created_at: 2026-12-20T05:03:28.100Z
updated_at: 2026-12-20T05:22:32.035Z
started_at: 2026-12-20T05:03:32.602Z
closed_at: 2026-12-20T05:22:32.035Z
close_reason: "Fixed in bd828aabb: tracked pollWaiterResolve in repo-metadata refresh() and resolved it immediately inside cancelWork() so refresh() always settles and never wedges proj.inFlight; confirmed by test_repo_metadata_refresh_wakes_on_idle_cancel_mid_poll."
resolution: null
duplicate_of: null
---
Severity: Blocker. pull request #1136 Review A (https://github.com/jlevy/metabrowser/pull/1136). Locations: src/metabrowser/static/plugin-sdk-views.js:5691-5702, 5880-5890, 5210-5260.
