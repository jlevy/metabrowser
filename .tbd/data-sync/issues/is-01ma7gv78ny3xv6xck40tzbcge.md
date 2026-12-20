---
type: is
id: is-01ma7gv78ny3xv6xck40tzbcge
title: "Repository Pulse Phase 2: Contributors (C) tab, cached/refreshed GitHub identity unification, and in-app profiles"
kind: feature
status: open
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies:
  - type: blocks
    target: is-01ma7gv885c2v2v405dvxhxf8a
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
child_order_hints:
  - is-01ma91byhtsp74tr2jvx5287jq
created_at: 2026-12-19T16:06:03.795Z
updated_at: 2026-12-20T06:14:03.577Z
---
Implement Phase 2 of plan-2026-12-14-repository-pulse-and-overview.md: GET /api/git/contributors and /api/git/contributor, commit_attributions (immutable OID PK) and contributor_profiles (TTL/ETag cached & async refreshed via POST contributors-refresh + refresh-plan.js, RP-4) tables in catalog.sqlite3, Contributors (C) folder tab with shared-axis sparklines and in-app Contributor Profile panel, and Overview Top Contributors drill-down.
