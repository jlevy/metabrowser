---
type: is
id: is-01ma8h8g81z85c4czxsyz309g5
title: "Pulse Phase 1 Layer 2: GitHub repo_metadata WAL table (CATALOG_SCHEMA = 7) and 1-pt GraphQL snapshot"
kind: feature
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1135
    at: 2026-12-20T04:14:02.640Z
delegate: antigravity-f9c9953b@192.168.2.128
labels: []
dependencies:
  - type: blocks
    target: is-01ma8h8gqdkqwgkfrfwvynbvxd
parent_id: is-01ma7gv679da694p7ks1j1987b
child_order_hints:
  - is-01ma8wpedymmp1sewnsmmc5cz7
  - is-01ma91bzjnqzxbvte55zc7srkw
hold: null
hold_until: null
review: null
created_at: 2026-12-20T01:32:33.408Z
updated_at: 2026-12-20T20:22:50.658Z
started_at: 2026-12-20T02:09:59.624Z
closed_at: 2026-12-20T20:22:50.658Z
close_reason: "Merged in PR #1135 via Formal Stack #1137 into main (e7f6c55)."
resolution: null
duplicate_of: null
---
Extend unified WAL sources/<slug>/pulls/catalog.sqlite3 to CATALOG_SCHEMA = 7 with repo_metadata (+ ProviderBlobStore for oversized release notes); implement builtin_plugins/github/repo_metadata.py using 1-point RepoPulseMeta GraphQL query under gh_budget.py; mount offline GET /api/plugin/github/repo-metadata and async 202 POST /api/plugin/github/repo-metadata-refresh; wire clear_pulls, test_github_route_table.py, test_github_drawn_from_disk.py, goldens, parity rows, and arch-plugin-github.md.
