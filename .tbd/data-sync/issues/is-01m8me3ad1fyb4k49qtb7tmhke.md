---
type: is
id: is-01m8me3ad1fyb4k49qtb7tmhke
title: Align vertical spacing on pull, commit, and stack overviews
kind: bug
status: in_progress
priority: 2
version: 3
delegate: codex@spud10.local
labels:
  - design-system
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
created_at: 2026-11-29T19:56:47.390Z
updated_at: 2026-11-29T20:10:34.725Z
started_at: 2026-11-29T19:58:19.932Z
---
Audit vertical spacing among status, opened/merged ages, author/merge summary, refs and labels, and change statistics on pull overview and the analogous commit and stack overview rows. Give these related layouts shared spacing and alignment tokens. Deliver a separate PR with real layout tests and an independent Astra technical/design review, then follow the repository merge workflow.
