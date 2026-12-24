---
type: is
id: is-01mam1cy2xdkv4kqb0vwz5v46y
title: Preload and cache Pulse, Activity, and Contributors upfront and eliminate breathing-box flicker on tab open
kind: feature
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1188
    at: 2026-12-24T15:28:30.130Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1189
    at: 2026-12-24T15:28:30.131Z
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
hold: null
hold_until: null
review: null
created_at: 2026-12-24T12:46:14.620Z
updated_at: 2026-12-24T21:53:08.686Z
started_at: 2026-12-24T13:55:30.014Z
closed_at: 2026-12-24T21:53:08.686Z
close_reason: "Merged to main via Formal Stack #1147 PRs #1188-#1189 (f6b742153)"
resolution: null
duplicate_of: null
---
Eliminate multi-second first-open wait and pulsing/flickering breathing placeholders on Pulse (L), Activity (Y), and Contributors (C) by aggressively preloading/warming and caching shared projections upfront after Overview first paint and stabilizing incremental repaints without layout/placeholder oscillation.
