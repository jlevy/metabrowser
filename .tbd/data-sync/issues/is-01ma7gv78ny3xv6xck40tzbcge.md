---
type: is
id: is-01ma7gv78ny3xv6xck40tzbcge
title: "Repository Pulse Phase 2: Contributors (C) tab, cached/refreshed GitHub identity unification, and in-app profiles"
kind: feature
status: closed
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1141
    at: 2026-12-21T02:08:38.986Z
delegate: antigravity-f9c9953b@192.168.2.128
labels: []
dependencies:
  - type: blocks
    target: is-01ma7gv885c2v2v405dvxhxf8a
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
child_order_hints:
  - is-01ma91byhtsp74tr2jvx5287jq
  - is-01maahyzj3tyb34z3k0713k3kq
  - is-01maahz02f80dmxh3m0y7er7qp
  - is-01maahz0jzjfsvhgrzwr62m7nn
hold: null
hold_until: null
review: null
created_at: 2026-12-19T16:06:03.795Z
updated_at: 2026-12-21T04:07:23.652Z
started_at: 2026-12-20T20:23:16.664Z
closed_at: 2026-12-21T04:07:23.652Z
close_reason: "Merged Formal Stack #1142 (#1139, #1140, #1141) into main at 59c1538"
resolution: null
duplicate_of: null
---
Implement Phase 2 of plan-2026-12-14-repository-pulse-and-overview.md: GET /api/git/contributors and /api/git/contributor, commit_attributions (immutable OID PK) and contributor_profiles (TTL/ETag cached & async refreshed via POST contributors-refresh + refresh-plan.js, RP-4) tables in catalog.sqlite3, Contributors (C) folder tab with shared-axis sparklines and in-app Contributor Profile panel, and Overview Top Contributors drill-down.
