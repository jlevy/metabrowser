---
type: is
id: is-01man5941f7sg93jxb5te792vy
title: Activity tab misses handleGhActivitySettlement() on mount when Overview idle preload already settled github-activity
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-9c04149d@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-24T23:13:18.382Z
updated_at: 2026-12-25T12:24:07.501Z
started_at: 2026-12-25T01:53:20.770Z
closed_at: 2026-12-25T12:24:07.501Z
close_reason: "Merged PR #1222 onto main at 050d64f71ea74e8856471e5259cf9076df9802a4 (22/22 CI checks green)"
resolution: null
duplicate_of: null
---
Root cause of intermittent test_activity_chrome.py failures on origin/main (introduced by f6b742153 idle preloading):

1. Overview (repo-pulse-panel.js:3209) acquires the shared 'updates' projection ({window: '30d', scope: 'default'}) before GitHub activity is cached, leaving a cached 'current' snapshot with local-Git rows and github-activity: absent.
2. Overview idle preloading (repo-pulse-panel.js:2852) warms 'github-activity' ({window: '30d'}, {speculative: true}). When that background refresh finishes before the user (or activity-chrome.mjs) opens the Activity tab, both 'updates' (stale local-only) and 'github-activity' (state: 'current') are already 'current' and idle in mb.objects.
3. Activity tab mount (src/metabrowser/builtin_plugins/folder/activity-view.js:1502-1508) calls acquireGhActivity(), acquireUpdates(), and repaint(), without calling handleGhActivitySettlement(). Because projection.subscribe() (plugin-sdk-views.js:5670) does not invoke listeners synchronously on reused 'current' projections, handleGhActivitySettlement() never runs, updatesHandle.refresh() never fires, and the Activity feed stays stuck on local-Git-only rows (0 clumped GitHub push disclosures), causing activity-chrome.mjs line 305 (github_activity_ready) to time out after 25s.

Fix: invoke handleGhActivitySettlement() right after acquireGhActivity() and acquireUpdates() (and/or inside acquireUpdates() when reusing a cached projection). Also check the secondary Load-more race (activity-chrome.mjs:383) where a deferred background catalog/activity refresh shifts the /api/updates generation mid-pagination and triggers 409 updates_stale resetting to page 1.
