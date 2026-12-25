---
type: is
id: is-01mappvjykq0yf1sgjxap80h0n
title: Audit all views so breathing loading skeletons only render while work is actively in flight
kind: task
status: open
priority: 2
version: 2
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T13:39:43.698Z
updated_at: 2026-12-25T13:44:12.688Z
---
Systematically verify describeRepoStanding, repo-pulse-panel, pull-page, pulls-panel, object-list, pulse-view, activity-view, and contributors-view never render breathing loading skeletons on terminal, paused, or format-error states.

## Notes

Audit describeRepoStanding (static/view-header.js:586), repo-pulse-panel.js (metaPending line ~1047), pull-page.js, pulls-panel.js (listStatus line ~4751), object-list.js (renderSkeletons line ~1221), pulse-view.js, activity-view.js, and contributors-view.js. Ensure mb-loading-block / recent-loading / tally-pending / row skeletons ONLY render when an actual request/job is actively in flight — never on paused, failed, rate-limited, or newer_cache/unknown_cache states.
