---
type: is
id: is-01mbbycjg6ncgzfb6hdrzncrbx
title: Add /api/git/pulse/calendar route, bounded day samples, caching, and CLI parity
kind: feature
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-02-main-overview-prs-and-activity-redesign.md
delegate: antigravity-872551ba@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mbbyczbzqmsy7q8d71810pka
parent_id: is-01mbbybtqjsmc88fbwnqgv9908
hold: null
hold_until: null
created_at: 2027-01-02T19:35:23.379Z
updated_at: 2027-01-02T19:36:18.975Z
started_at: 2027-01-02T19:36:18.970Z
---
Extend PulseIndex with bounded daily commit samples (<=3 commits/day, <=400 active days, spliced on fast-forward), add project_pulse_calendar + GET /api/git/pulse/calendar with GIT_ANSWERS memoization and prepare_initial_pulse pre-warming, and update arch-git.md, arch-views-models-routes.md, arch-parity-registry.md, unit tests, and cli-api-git-pulse-calendar.tryscript.md.
