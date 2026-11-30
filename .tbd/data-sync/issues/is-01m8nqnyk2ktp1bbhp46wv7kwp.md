---
type: is
id: is-01m8nqnyk2ktp1bbhp46wv7kwp
title: Attribute repeated relative interaction timing in CLI 0.15.0
kind: bug
status: in_progress
priority: 2
version: 10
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
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
child_order_hints:
  - is-01m8nr7n118cvz2qskhax2pjzf
hold: null
hold_until: null
created_at: 2026-11-30T08:03:29.505Z
updated_at: 2026-11-30T09:22:28.947Z
started_at: 2026-11-30T08:03:30.159Z
---
Exp-133 passed hard budgets, exact row and tally comparison, and the relative first-byte checks. Synthetic sentinel interaction p95 crossed 1.3x twice at 16 to 32 ms. Use the independent exp-134 repeat, a same-wheel control, and an event-phase trace to distinguish product scheduling or rendering work from quantization and browser-phase variability before release.

## Notes

The exact prior product passed hard budgets and backend equivalence. Interaction p95 crossed 1.3× in 2/5 and 4/5 original pairs of exp-133 and exp-134. The same-wheel control exp-135 produced four 32 to 16 ms swings across both run orders. Exp-136 reconstructed all 11 event profiles and measured excess after the sentinel handler, with stage attribution unresolved. The reviewed Overview optimization merged in #980 at 996b8c10b. Exp-137 and exp-138 now compare that exact candidate against v0.14.0 with normalized metrics and complete same-order retry records; no release timing acceptance yet.
