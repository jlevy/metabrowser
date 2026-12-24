---
type: is
id: is-01mah8q0173zdqan1zhskmyph8
title: Redesign Activity branches and tags lists using ref-chooser tokens, two-column layout, and ref action menus
kind: bug
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mah8gf2wy0czttvn6qerrn9j
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
hold: null
hold_until: null
review: null
created_at: 2026-12-23T10:56:21.030Z
updated_at: 2026-12-24T21:53:05.111Z
started_at: 2026-12-23T19:39:53.537Z
closed_at: 2026-12-24T21:53:05.111Z
close_reason: "Merged to main via Formal Stack #1147 PR #1162 (d01547c6f)"
resolution: null
duplicate_of: null
---
Redesign Activity's Branches and Tags systematically using existing ref-chooser and git-panel primitives: (1) dedicated collapsible Branches and Tags section (borderless .section-heading and .heading-tally) in a clean two-column grid (Branches | Tags, 50/50 >= 52rem, stacked narrow) populated for both local and GitHub repos; (2) replace oversized monospace tag/branch chips (activity.css:483-495) with standalone mb.refChip(..., { kind: 'local'|'remote'|'tag', menu: 'inline' }) on non-clickable rows (delegated automatically by plugin-sdk-views.js without mb.mountRefMenus; reserve overlay menu: true + mb.mountRefMenus with unmount cleanup strictly for clickable rows) inheriting .git-ref-local, .git-ref-remote, .git-ref-tag, --git-ref-font-size, --compact-chip-height; (3) delete ad-hoc 'View branch' / 'View tag' buttons so all ref actions live uniformly in the ref dropdown menu; (4) adopt source-ref-selector.js row and line-2 linked-PR anatomy (.source-ref-selector-badge, right-aligned .git-commit-sha and mb.ageLabel, pullStateIcon + bold title + #N + +K); (5) use .git-ref and .git-commit-sha pills in Activity Band 3 News Feed and Overview Pulse.
