---
type: is
id: is-01ma8xar8268rcjxkzr15xc4wr
title: "pull request #1136 A6: Refresh root view-header-standing on shell Refresh from root Treemap tab"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-7972c022@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8xan0np5c44tz1xat5qerr
hold: null
hold_until: null
review: null
created_at: 2026-12-20T05:03:30.049Z
updated_at: 2026-12-20T05:22:33.504Z
started_at: 2026-12-20T05:03:34.029Z
closed_at: 2026-12-20T05:22:33.504Z
close_reason: "Fixed in bd828aabb: exposed refreshRepoStandings(root) on MetabrowserObjectStore and invoked it on root folder refresh in view-composition.js#refresh (coalescing via proj.inFlight); confirmed by test_topic_cap_treemap_refresh_href_tally_and_row_replacement and test_root_standing_and_repository_pulse_in_chrome."
resolution: null
duplicate_of: null
---
Severity: Medium. pull request #1136 Review A (https://github.com/jlevy/metabrowser/pull/1136). Locations: src/metabrowser/static/plugin-sdk-views.js:6191-6278, src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js:1893-1900, src/metabrowser/builtin_plugins/folder/overview.js:283-291.
