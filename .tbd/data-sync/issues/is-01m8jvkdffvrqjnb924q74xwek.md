---
type: is
id: is-01m8jvkdffvrqjnb924q74xwek
title: Unify Values page boundaries and branch disclosure
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/959
    at: 2026-11-29T05:19:54.057Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8jv44wsghj23229py0fxzgv
hold: null
hold_until: null
created_at: 2026-11-29T05:14:17.451Z
updated_at: 2026-11-29T06:13:18.439Z
started_at: 2026-11-29T05:17:34.989Z
closed_at: 2026-11-29T06:13:18.438Z
close_reason: "Implemented and independently reviewed in PR #959. Chrome, shared DOM sessions, PR CI 46229092009, exact full make verify 46229172652, and main CI 46231673362 passed."
resolution: null
duplicate_of: null
---
Use a 16-child page at the root and on explicit branch expansion, reserve complete automatic pages, and keep typed paths and authored entry order.
