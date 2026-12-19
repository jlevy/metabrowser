---
type: is
id: is-01ma7gv885c2v2v405dvxhxf8a
title: "Repository Pulse Phase 3: Activity (Y) tab and unified GET /api/updates composer"
kind: feature
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies:
  - type: blocks
    target: is-01ma7gv981qj12njsytmqckv4s
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
created_at: 2026-12-19T16:06:04.804Z
updated_at: 2026-12-19T16:06:23.063Z
---
Implement Phase 3 of plan-2026-12-14-repository-pulse-and-overview.md: repo_activity WAL table (conditional-ETag /activity + bounded /events), core src/metabrowser/updates/ composer with UTC-span clumping and squash-merge pairing on GET /api/updates and /api/updates/item (OD-3), Activity (Y) folder tab (Pulse KPIs, velocity bars, cadence/weekday charts, Releases, Active Branches, filterable News Feed), and Overview Recent Activity upgrade.
