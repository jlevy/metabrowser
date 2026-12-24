---
type: is
id: is-01makps67axejrjk8d3rjy9jx5
title: "Repository Pulse Phase 3.6: Split Pulse (L) and Activity (Y) root tabs and Overview into Pulse Overview and Recent Activity"
kind: feature
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1181
    at: 2026-12-24T10:18:42.919Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1185
    at: 2026-12-24T12:22:23.020Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1186
    at: 2026-12-24T12:22:23.020Z
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
hold: null
hold_until: null
review: null
created_at: 2026-12-24T09:40:41.833Z
updated_at: 2026-12-24T21:53:07.220Z
started_at: 2026-12-24T09:41:45.190Z
closed_at: 2026-12-24T21:53:07.220Z
close_reason: "Merged to main via PR #1181 (spec) and Formal Stack #1147 PRs #1185-#1186 (8351f373d)"
resolution: null
duplicate_of: null
---
Split the combined Activity tab into two dedicated, conceptually crisp root tabs — Pulse (L) (full repository telemetry/standing: timeframe, KPIs, stacked commit bars/cadence, weekday chart, paginated Releases, two-column Branches|Tags) and Activity (Y) (dedicated chronological Activity Feed with kind/actor filters, clumping, and Load more) — and split Overview above File Overview and README into two matching abbreviated collapsible sections: Pulse Overview and Recent Activity. Update RP-1/RP-2 in plan-2026-12-14-repository-pulse-and-overview.md and ship cleanly on top of Formal Stack #1147.

## Notes

Plan spec PR #1181 independently approved (Round 2 Review B) and merged to main (b4491c993). Rebasing Formal Stack #1147 onto origin/main, then implementing Layers 9-10 on Formal Stack #1147.
