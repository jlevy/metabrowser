---
type: is
id: is-01ma7gv885c2v2v405dvxhxf8a
title: "Repository Pulse Phase 3: Activity (Y) tab and unified GET /api/updates composer"
kind: feature
status: closed
priority: 2
version: 10
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@192.168.2.128
labels: []
dependencies:
  - type: blocks
    target: is-01ma7gv981qj12njsytmqckv4s
  - type: blocks
    target: is-01mah9d3t8r92ayak3g76vmp4z
  - type: blocks
    target: is-01mah8gd4ams7jsyb0cxab1h8n
  - type: blocks
    target: is-01mah8ge5f07dqz4qy7qvbp43f
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
child_order_hints:
  - is-01mabcj96vqet9jcntxzjevxy5
  - is-01mabcj9p0syw1esa35mfdnn0h
  - is-01mabcja57x3ebm249429mexbq
hold: null
hold_until: null
review: null
created_at: 2026-12-19T16:06:04.804Z
updated_at: 2026-12-24T21:53:03.456Z
started_at: 2026-12-21T04:08:14.194Z
closed_at: 2026-12-24T21:53:03.456Z
close_reason: "Merged to main via Formal Stack #1147 PRs #1144-#1146 (186c3fa21)"
resolution: null
duplicate_of: null
---
Implement Phase 3 of plan-2026-12-14-repository-pulse-and-overview.md: repo_activity WAL table (conditional-ETag /activity + bounded /events), core src/metabrowser/updates/ composer with UTC-span clumping and squash-merge pairing on GET /api/updates and /api/updates/item (OD-3), Activity (Y) folder tab (Pulse KPIs, velocity bars, cadence/weekday charts, Releases, Active Branches, filterable News Feed), and Overview Recent Activity upgrade.
