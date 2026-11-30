---
type: is
id: is-01m8ctxev3fsj2c86tpsrvadsq
title: Build shared structured-data tabs and navigation
kind: task
status: in_progress
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/913
    at: 2026-11-27T09:59:03.129Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8ctvgrty5asxe2xh62gzn8v
child_order_hints:
  - is-01m8q6k22fnerym0kkx2dfkzty
hold: null
hold_until: null
created_at: 2026-11-26T21:06:51.349Z
updated_at: 2026-11-30T21:43:17.833Z
started_at: 2026-11-26T21:23:14.382Z
---
Extract the core SDK mount and shared navigation, and enable Table, Tree and Source at the same address for YAML and JSON roots. Cover browserless history, focus and virtualized layouts.

## Notes

Standalone YAML and JSON and Markdown frontmatter share app-owned Table, Tree, and Source renderers. The Table previews three levels and expands branches in place. Revision-checked row copy includes the whole field or subtree, and record grids copy the original item after sorting. Chrome, API goldens, and browserless interactions passed. Canonical deep-link history, structured fences, historical diffs and collection-cell three-view integration remain in the tracked plan.

Standalone PR #913 passes its full 43-check GitHub run with the published dependency lock. It can land independently of the SoftSchema collection rollout.
