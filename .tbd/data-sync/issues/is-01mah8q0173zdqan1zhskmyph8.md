---
type: is
id: is-01mah8q0173zdqan1zhskmyph8
title: Redesign Activity branches and tags lists using ref-chooser tokens, two-column layout, and ref action menus
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
created_at: 2026-12-23T10:56:21.030Z
updated_at: 2026-12-23T10:56:21.030Z
---
Redesign the tags list and branches list in Activity (activity-view.js / activity.css) systematically to match Metabrowser's existing ref-chooser and git-panel primitives: (1) fix oversized tag name font size and apply the standard branch/tag color scheme and badge/typography rules from source-ref-selector.js / git-panel.js / styles.css consistently across all pages; (2) remove ad-hoc 'View branch' / 'View tag' buttons and instead provide consistent ref action dropdown menus (matching existing branch menus) for both branches and tags; (3) organize branches and tags cleanly into a two-column layout (one column for Branches, one for Tags) visualized like the working-tree/branch menu.
