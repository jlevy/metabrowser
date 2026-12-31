---
type: is
id: is-01mb5d9n5zxzrdnhmfd3740388
title: Protect edits made during font publication and bound large Activity walks
kind: bug
status: in_progress
priority: 1
version: 4
spec_path: TODO.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1356
    at: 2026-12-31T07:03:56.630Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
created_at: 2026-12-31T06:41:15.437Z
updated_at: 2026-12-31T07:07:20.084Z
started_at: 2026-12-31T07:03:00.169Z
---
PR #1356 review at 2b13e06d2. A1 protects user edits through first publication and upgrade. A2 requires a usable partial history with an explicit byte budget, including sparse filters. Verify the edit before publication and history limit cases in regression tests alongside mb-e33v and mb-7ksh.

## Notes

A1, A2, A6, A11 and B1 address concurrent saves, byte-limited Git history, registry capacity, selective verification reuse and the writer's manifest size. Keep previously usable offline bytes.
