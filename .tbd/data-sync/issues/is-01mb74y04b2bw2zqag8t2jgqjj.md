---
type: is
id: is-01mb74y04b2bw2zqag8t2jgqjj
title: Reorder nav header controls and tune activity meter to 8 header bars / 10s buckets
kind: task
status: closed
priority: 2
version: 4
delegate: antigravity-52589921@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-31T22:53:33.702Z
updated_at: 2027-01-01T01:41:38.944Z
started_at: 2026-12-31T22:54:02.576Z
closed_at: 2027-01-01T01:41:38.944Z
close_reason: "Merged to main via PR #1395 (Stack #1392, bca77e9): reordered nav header controls ([name][8-bar 10s meter+cloud] left, [info][refresh][gear] right), raised global activity bucket to 10s / 240s, and unbound monitor sources on stop()."
resolution: null
duplicate_of: null
---
Move Cloud Status meter+cloud (#nav-network-btn) immediately right of the repo name (#header-home) and right-align [info] [refresh] [gear] (#root-details, #nav-refresh, #settings-control) in .app-header. Reduce compact header meter from 12 to 8 bars (23px wide, 80s history) and change global activity bucket step from 5s to 10s (ACTIVITY_BUCKET_S=10, ACTIVITY_WINDOW_S=240 for 24 full 10s popover bars = 4m totals).

## Notes

PR #1395: https://github.com/jlevy/metabrowser/pull/1395
