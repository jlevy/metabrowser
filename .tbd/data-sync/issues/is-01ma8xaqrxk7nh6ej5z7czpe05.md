---
type: is
id: is-01ma8xaqrxk7nh6ej5z7czpe05
title: "pull request #1136 A5: Prevent wide-band repo-pulse-rail from overlapping File Overview legend rail"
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
created_at: 2026-12-20T05:03:29.565Z
updated_at: 2026-12-20T05:22:33.128Z
started_at: 2026-12-20T05:03:33.676Z
closed_at: 2026-12-20T05:22:33.128Z
close_reason: "Fixed in bd828aabb: capped Overview rail topic chips at OVERVIEW_RAIL_MAX_TOPICS=6 with a +N more tooltip chip, laid .repo-pulse-body as a 2-column in-flow CSS Grid at >=70rem so the rail can never collide with File Overview's legend rail, and asserted pulseRail.bottom <= legendRail.top in Chrome; confirmed by test_root_standing_and_repository_pulse_in_chrome and test_topic_cap_treemap_refresh_href_tally_and_row_replacement."
resolution: null
duplicate_of: null
---
Severity: Medium. pull request #1136 Review A (https://github.com/jlevy/metabrowser/pull/1136). Locations: src/metabrowser/builtin_plugins/folder/pulse.css:383-406, src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js:521-528, tests/dom/repo-pulse-chrome.mjs:416-419.
