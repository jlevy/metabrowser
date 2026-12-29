---
type: is
id: is-01maz4as1erhb74kdzdnhvj19k
title: "Implement mb-g06n: symmetric Pulls and Issues overview page navigation, eyebrow breadcrumbs, filter sync, and sidebar parity"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-28-pulls-and-issues-overview-pages.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
review: null
created_at: 2026-12-28T20:09:08.396Z
updated_at: 2026-12-28T21:29:21.394Z
started_at: 2026-12-28T20:09:46.192Z
closed_at: 2026-12-28T21:29:21.394Z
close_reason: Implemented Phases 1-2 of Pulls and Issues overview navigation and parity (127 UI goldens, 6 Chrome suites, Swift HistoryFallbackTests); landed on stack/cosmetic-7-pulls-issues-overview (32a44872b)
resolution: null
duplicate_of: null
---
Implement Phases 1 and 2 of plan-2026-12-28-pulls-and-issues-overview-pages.md using the tentative decision answers: retire Pulls landOnTop auto-redirect, support active-tab re-click to return to /pulls or /issues (and reset/scroll top), mount .view-header-eyebrow breadcrumbs + U parent navigation on /pull/<n>, /stack/<n>, and /issue/<n>, synchronize sidebar & overview state toggles without stripping query params, replace /issues pending message with delayed skeleton, close Issues sidebar reveal/shortcut/ARIA/home()/Quick Search gaps, fix page-labels.js .issue-host selectors + gitPullRequest icon, update BrowserWindowController.swift history fallbacks, and update docs/design-system.md & tests.
