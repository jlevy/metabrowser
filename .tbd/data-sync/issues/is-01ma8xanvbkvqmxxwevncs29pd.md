---
type: is
id: is-01ma8xanvbkvqmxxwevncs29pd
title: "pull request #1136 A1: Stop unbounded 409 pin_changed fetch storm on metabrowser:pin-changed"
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
created_at: 2026-12-20T05:03:27.594Z
updated_at: 2026-12-20T05:22:31.670Z
started_at: 2026-12-20T05:03:32.254Z
closed_at: 2026-12-20T05:22:31.670Z
close_reason: "Fixed in bd828aabb: deduplicated metabrowser:pin-changed invalidation in plugin-sdk-views.js and guarded repo-pulse-panel.js against auto-refreshing on stale-pinned pages or repeating refreshes for the same revision; confirmed by test_pin_changed_409_does_not_loop_and_deduplicates_events."
resolution: null
duplicate_of: null
---
Severity: Blocker. pull request #1136 Review A (https://github.com/jlevy/metabrowser/pull/1136). Locations: src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js:1795-1798, src/metabrowser/static/plugin-sdk-views.js:6312-6329.
