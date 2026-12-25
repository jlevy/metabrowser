---
type: is
id: is-01mapsx0mzdns654gxeje07ma9
title: Activity says GitHub activity refreshes when the refresh was refused
kind: bug
status: closed
priority: 2
version: 3
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappvjykq0yf1sgjxap80h0n
hold: null
hold_until: null
created_at: 2026-12-25T14:32:56.223Z
updated_at: 2026-12-25T18:28:30.564Z
started_at: 2026-12-25T14:33:18.009Z
closed_at: 2026-12-25T18:28:30.564Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1233
resolution: null
duplicate_of: null
---
activity-model.js coverage summary infers a refresh from absent/not_cached; /api/updates reports github-activity pending for a refused ask. Reproduced 2026-12-25 under a core budget floor. Same fix as the repository header bead.
