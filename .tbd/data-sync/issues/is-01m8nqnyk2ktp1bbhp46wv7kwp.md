---
type: is
id: is-01m8nqnyk2ktp1bbhp46wv7kwp
title: Attribute repeated relative interaction timing in CLI 0.15.0
kind: bug
status: in_progress
priority: 2
version: 3
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46376113377
    at: 2026-11-30T08:03:30.489Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46376113398
    at: 2026-11-30T08:03:30.490Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-30T08:03:29.505Z
updated_at: 2026-11-30T08:03:30.490Z
started_at: 2026-11-30T08:03:30.159Z
---
Exp-133 passed hard budgets, exact row and tally comparison, and the relative first-byte checks. Synthetic sentinel interaction p95 crossed 1.3x twice at 16 to 32 ms. Use the independent exp-134 repeat, a same-wheel control, and an event-phase trace to distinguish product scheduling or rendering work from quantization and browser-phase variability before release.
