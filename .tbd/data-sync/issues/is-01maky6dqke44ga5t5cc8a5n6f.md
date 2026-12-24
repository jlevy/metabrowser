---
type: is
id: is-01maky6dqke44ga5t5cc8a5n6f
title: Show last several releases with ages in Overview Pulse right rail
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1186
    at: 2026-12-24T12:22:23.395Z
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
hold: null
hold_until: null
review: null
created_at: 2026-12-24T11:50:15.538Z
updated_at: 2026-12-24T21:53:07.693Z
started_at: 2026-12-24T11:50:32.026Z
closed_at: 2026-12-24T21:53:07.693Z
close_reason: "Merged to main via Formal Stack #1147 PR #1186 (8351f373d)"
resolution: null
duplicate_of: null
---
In Overview's Pulse Overview right rail, display the last several cached releases (from RepoPulseMeta.recent_releases, e.g. up to 4-5 recent releases) with each release's tag/title, semantic status cue, and age (mb.ageLabel with exact-timestamp tooltip), linking into Pulse (#pulse-releases) rather than showing only the single latest release.
