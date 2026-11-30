---
type: is
id: is-01m8nqnyk2ktp1bbhp46wv7kwp
title: Attribute repeated relative interaction timing in CLI 0.15.0
kind: bug
status: in_progress
priority: 2
version: 8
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
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
child_order_hints:
  - is-01m8nr7n118cvz2qskhax2pjzf
hold: null
hold_until: null
created_at: 2026-11-30T08:03:29.505Z
updated_at: 2026-11-30T08:41:45.222Z
started_at: 2026-11-30T08:03:30.159Z
---
Exp-133 passed hard budgets, exact row and tally comparison, and the relative first-byte checks. Synthetic sentinel interaction p95 crossed 1.3x twice at 16 to 32 ms. Use the independent exp-134 repeat, a same-wheel control, and an event-phase trace to distinguish product scheduling or rendering work from quantization and browser-phase variability before release.

## Notes

Exp-133 and exp-134 admitted the exact prior candidate and preserved rows/tallies and hard browser budgets, but interaction p95 crossed 1.3× in 2/5 and 4/5 original pairs. Exp-135 matched identical wheel bytes and produced four reverse-order latency swings. Exp-136 reconstructed all 11 event profiles, with measured excess after the sentinel click handler and additional first-byte crossings inside shell middleware. Diagnostic records are committed locally in c77669ad1 for #972. PR #980 eliminates repeated closed Details writes. Exact post-merge installed-wheel comparisons are still required; no acceptance has been recorded.
