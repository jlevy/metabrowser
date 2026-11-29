---
type: is
id: is-01m8mks63vhs1avrnw46vgd0xh
title: "PR #965 A1: preserve row geometry with browser minimum fonts"
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8mkr6ynwg2npy8ym3mxsn4r
hold: null
hold_until: null
created_at: 2026-11-29T21:36:06.777Z
updated_at: 2026-11-29T21:36:44.948Z
started_at: 2026-11-29T21:36:44.947Z
---
Review A, A1 Medium, src/metabrowser/static/styles.css:5783. https://github.com/jlevy/metabrowser/pull/965#pullrequestreview-6104908161. At Chrome minimum font 16 or 20 in a 360 px pane, the stack control grows beyond the authored envelope and child-relative lh yields inconsistent wrapped ref stride. Resolve an inherited typed length once in the common header using the actual button line box; add real minimum-font preference invariants.
