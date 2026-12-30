---
type: is
id: is-01mb1rb57at0100b556rfgmvrw
title: "Phase 0A-2: Remove inline status text and upgrade test_loading_states.py to AST + HTML gate"
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1rb76009d28pe103d8t68p
parent_id: is-01mb1n7k8yt2038tye9jscvydz
hold: null
hold_until: null
review: null
created_at: 2026-12-29T20:37:21.257Z
updated_at: 2026-12-30T00:33:47.187Z
started_at: 2026-12-29T20:39:12.097Z
closed_at: 2026-12-30T00:33:47.187Z
close_reason: "Merged in formal GitHub Stack #1300 (PRs #1296, #1297, #1298, #1299 -> main 8a42a7f)"
resolution: null
duplicate_of: null
---
Eliminate all visible inline status text (Refreshing..., Fetching..., Checking..., Reading..., Listing..., Scanning..., Opening..., Searching..., Grouping..., Cloud Status Refreshing chip) across github-list-chrome.js, issue-page.js, issues-panel.js, pull-page.js, pull-files-view.js, agents/*, app.js, revision-ages.js, plugin-sdk-views.js, search-palette.js, source-freshness.js, and health-status.js. Narrow renderIndexProgress to typed factual counts and drop message param from treeLazyLoadingHtml. Upgrade tests/test_loading_states.py + tests/dom/reader-message-literals.mjs to AST + HTML template gate with empty allowlist {} and negative probes.
