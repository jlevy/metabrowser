---
type: is
id: is-01mapsx00fgwh7patga13y98gr
title: Repository header pulses forever and Pulse says nothing when GitHub reads are held
kind: bug
status: closed
priority: 1
version: 3
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappvjykq0yf1sgjxap80h0n
hold: null
hold_until: null
created_at: 2026-12-25T14:32:55.567Z
updated_at: 2026-12-25T18:28:30.225Z
started_at: 2026-12-25T14:33:17.551Z
closed_at: 2026-12-25T18:28:30.225Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1233
resolution: null
duplicate_of: null
---
Cold repository plus a catalog rate hold or GraphQL budget below its floor: refresh answers not_due, the envelope stays absent/not_cached with last_refresh null, and describeRepoStanding (static/view-header.js) and metaPending (folder/repo-pulse-panel.js) infer pending from that. Reproduced 2026-12-25 at 8eee372c. Fix: the envelope reports the hold; pending counts only real work.
