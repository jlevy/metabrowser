---
type: is
id: is-01mb2kp8kvdzq0hsaewqeth37n
title: Remove inconsistent sticky headroom scroll bars from PR and Issue detail pages
kind: task
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-30T04:35:16.730Z
updated_at: 2026-12-30T04:36:05.491Z
started_at: 2026-12-30T04:36:05.490Z
---
Remove the ad-hoc scroll-triggered sticky context bar (stickyHeaderBar / .github-sticky-slot / .github-sticky-header) from /pull/<n> and /issue/<n>. No other view (files, Markdown, commits, stacks, Activity, Overview) uses sticky headroom because the nav column on the left already carries page context, and pull-page.js vs issue-page.js did not even mount .github-sticky-slot in the same DOM position.
