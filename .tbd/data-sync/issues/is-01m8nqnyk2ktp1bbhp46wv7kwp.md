---
type: is
id: is-01m8nqnyk2ktp1bbhp46wv7kwp
title: Attribute repeated relative interaction timing in CLI 0.15.0
kind: bug
status: in_progress
priority: 2
version: 12
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46376113377
    at: 2026-11-30T08:03:30.489Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46376113398
    at: 2026-11-30T08:03:30.490Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46378221570
    at: 2026-11-30T08:12:23.380Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46379370177
    at: 2026-11-30T08:12:23.381Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/980
    at: 2026-11-30T08:17:40.201Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46389654602
    at: 2026-11-30T09:22:28.267Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46389654604
    at: 2026-11-30T09:22:28.280Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46396737071
    at: 2026-11-30T10:11:46.265Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
child_order_hints:
  - is-01m8nr7n118cvz2qskhax2pjzf
hold: null
hold_until: null
created_at: 2026-11-30T08:03:29.505Z
updated_at: 2026-11-30T10:11:46.266Z
started_at: 2026-11-30T08:03:30.159Z
---
Exp-133 passed hard budgets, exact row and tally comparison, and the relative first-byte checks. Synthetic sentinel interaction p95 crossed 1.3x twice at 16 to 32 ms. Use the independent exp-134 repeat, a same-wheel control, and an event-phase trace to distinguish product scheduling or rendering work from quantization and browser-phase variability before release.

## Notes

Exp-133 and exp-134 reproduced interaction p95 crossings; exp-135 showed same-wheel frame-duration variation; exp-136 located excess after the handler without identifying the presentation stage. The reviewed Overview optimization is merged at 996b8c10b. Exact exp-137 clears the isolated interaction crossing on its matched retry, while independent exp-138 has two retained crossings, 16→32 and 16→24, despite equal p95 medians and ranges. Both exact runs pass candidate hard budgets and rows/tallies equivalence. The release comparison remains held pending a version-specific Chrome frame trace that distinguishes feedback and fallback, or required explicit acceptance.
