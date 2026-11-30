---
type: is
id: is-01m8nrs5wztc04t42erpa1jgrj
title: "PR #980 A1: Preserve overlapping Overview disclosure transitions"
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8nr7n118cvz2qskhax2pjzf
hold: null
hold_until: null
created_at: 2026-11-30T08:22:43.870Z
updated_at: 2026-11-30T08:22:44.577Z
started_at: 2026-11-30T08:22:44.576Z
---
Independent Chrome reproduction showed the closing Details panel jumping from 19.16 px to 121.89 px when its nested family finished collapsing. Keep one-time family cleanup while only periodic closed row regeneration is deferred. Add focused regression coverage for the overlapping transitions.
