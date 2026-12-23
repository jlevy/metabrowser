---
type: is
id: is-01mah8q0173zdqan1zhskmyph8
title: Redesign Activity branches and tags lists using ref-chooser tokens, two-column layout, and ref action menus
kind: bug
status: open
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies:
  - type: blocks
    target: is-01mah8gf2wy0czttvn6qerrn9j
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
created_at: 2026-12-23T10:56:21.030Z
updated_at: 2026-12-23T11:09:39.470Z
---
Redesign Activity's Branches and Tags systematically using existing ref-chooser and git-panel primitives: (1) dedicated collapsible Branches & Tags section (borderless .section-heading + .heading-tally) in a clean two-column grid (Branches | Tags, 50/50 >= 52rem, stacked narrow) populated for both local and GitHub repos; (2) replace oversized monospace tag/branch chips (activity.css:483-495) with mb.refChip(..., { kind: 'local'|'remote'|'tag', menu: 'inline' }) + mb.mountRefMenus inheriting .git-ref-local, .git-ref-remote, .git-ref-tag, --git-ref-font-size, --compact-chip-height; (3) delete ad-hoc 'View branch' / 'View tag' buttons so all ref actions live uniformly in the ref dropdown menu; (4) adopt source-ref-selector.js row & line-2 linked-PR anatomy (.source-ref-selector-badge, right-aligned .git-commit-sha + mb.ageLabel, pullStateIcon + bold title + #N + +K); (5) use .git-ref and .git-commit-sha pills in Activity Band 3 News Feed and Overview Pulse.
