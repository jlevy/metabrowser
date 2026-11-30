---
type: is
id: is-01m8nrs5wztc04t42erpa1jgrj
title: "PR #980 A1: Preserve overlapping Overview disclosure transitions"
kind: bug
status: closed
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8nr7n118cvz2qskhax2pjzf
hold: null
hold_until: null
created_at: 2026-11-30T08:22:43.870Z
updated_at: 2026-11-30T09:20:51.663Z
started_at: 2026-11-30T08:22:44.576Z
closed_at: 2026-11-30T09:20:51.663Z
close_reason: "Merged PR #980 at 996b8c10b with independent correctness and performance approvals on 92e9adacd. Full local lint, 11308 parallel tests, 84 serial tests, 100 Chrome tests and 168 goldens passed, as did exact hosted CI. Release timing comparisons remain under mb-newf."
resolution: null
duplicate_of: null
---
Independent Chrome reproduction showed the closing Details panel jumping from 19.16 px to 121.89 px when its nested family finished collapsing. Keep one-time family cleanup while only periodic closed row regeneration is deferred. Add focused regression coverage for the overlapping transitions.
