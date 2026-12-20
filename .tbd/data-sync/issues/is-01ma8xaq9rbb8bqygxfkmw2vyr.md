---
type: is
id: is-01ma8xaq9rbb8bqygxfkmw2vyr
title: "pull request #1136 A4: Surface HTTP/network errors on git-pulse and repo-metadata projections"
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
created_at: 2026-12-20T05:03:29.080Z
updated_at: 2026-12-20T05:22:32.762Z
started_at: 2026-12-20T05:03:33.321Z
closed_at: 2026-12-20T05:22:32.762Z
close_reason: "Fixed in bd828aabb: passed pulseError/metadataError from projection freshness() into describeRepoPulse and describeRepoStanding and surfaced background poll/POST failures via controls.fail(); confirmed by test_http_500_surfaces_error_retry_and_quiet_standing_fallback."
resolution: null
duplicate_of: null
---
Severity: High. pull request #1136 Review A (https://github.com/jlevy/metabrowser/pull/1136). Locations: src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js:620-650, 1791-1839; src/metabrowser/static/plugin-sdk-views.js:6207-6233; src/metabrowser/static/view-header.js:488-556.
