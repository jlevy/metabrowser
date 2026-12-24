---
type: is
id: is-01mah8gd4ams7jsyb0cxab1h8n
title: Design system audit for Pulse/Activity/Contributors headings and sort dropdown
kind: bug
status: closed
priority: 1
version: 9
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mah8gfyg4282nk65eg84t82e
  - type: blocks
    target: is-01mah8q14ng7tvj4ytnstgyg43
  - type: blocks
    target: is-01mah8q0173zdqan1zhskmyph8
  - type: blocks
    target: is-01mah8gf2wy0czttvn6qerrn9j
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
hold: null
hold_until: null
review: null
created_at: 2026-12-23T10:52:45.065Z
updated_at: 2026-12-24T21:53:03.887Z
started_at: 2026-12-23T18:15:01.131Z
closed_at: 2026-12-24T21:53:03.887Z
close_reason: "Merged to main via Formal Stack #1147 PR #1160 (aee5b9f66)"
resolution: null
duplicate_of: null
---
Design-system foundation fixes across Overview Pulse, Activity, Contributors, and View Header: (1) add <button> UA chrome reset to button.section-disclosure-trigger in static/styles.css:2075 (eliminates raw gray OS boxes on activity-view.js:556,575,2169 and contributors-view.js:1338); (2) replace boxed --viz-surface-raised heading/section cards and bespoke subheadings (activity.css, contributors.css, pulse.css) with borderless small-caps <h2 class='section-heading'> and hairline divisions on --bg; (3) replace raw native <select class='field folder-contributors-sort'> (contributors-view.js:261) with mb.filterControls.menuGroupHtml (select: 'one') and align search field to --ui-small-font-size/--chip-height; (4) remove forbidden scaleY(1.08) vertical bar hover across pulse.css/activity.css/contributors.css and use var(--viz-data-mark-hover-filter) and --viz-hover-grow-duration/--viz-hover-grow-ease; (5) fix .file-header-badge white light-mode background (--badge-*-bg/--text), merged PR blue->purple (exposing a host merged-state token in static/styles.css matching --github-pull-merged hue 296 and shared with mb-62nb's --chart-series-merge, or loading the github stylesheet on demand alongside pullStateIcon so builtin_plugins/folder never depends on an unloaded plugin token), .git-commit-sha ink (--muted), unstyled .chip.active (use aria-pressed/data-active), mid-row ages->right-aligned with exact-timestamp tip, missing aria-controls, duplicate id='activity-releases'->data-section, and view-header.js:791 latest-release click handler; (6) extend tests/test_design_vocabulary.py to gate all builtin_plugins/folder/*.{js,css} by construction.
