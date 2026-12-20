---
type: is
id: is-01ma8xarq85tb9qas1xwjcvdmz
title: "pull request #1136 A7: Reject protocol-relative hrefs, drop Recent Activity candidate tally, drop paginated openCount fallback"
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
created_at: 2026-12-20T05:03:30.536Z
updated_at: 2026-12-20T05:22:33.868Z
started_at: 2026-12-20T05:03:34.389Z
closed_at: 2026-12-20T05:22:33.868Z
close_reason: "Fixed in bd828aabb: added safeRelativeHref rejecting //, /\\, and control chars; omitted Recent Activity .heading-tally (and updated design-system.md); removed paginated pullsRows.length fallback for openCount; confirmed by test_topic_cap_treemap_refresh_href_tally_and_row_replacement and test_design_vocabulary.py."
resolution: null
duplicate_of: null
---
Severity: Medium. pull request #1136 Review A (https://github.com/jlevy/metabrowser/pull/1136). Locations: src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js:701, 917, 972, 1092, 1721-1724, 1803-1805.
