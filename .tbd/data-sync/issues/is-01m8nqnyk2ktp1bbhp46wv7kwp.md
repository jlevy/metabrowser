---
type: is
id: is-01m8nqnyk2ktp1bbhp46wv7kwp
title: Attribute repeated relative interaction timing in CLI 0.15.0
kind: bug
status: in_progress
priority: 2
version: 14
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
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46398929566
    at: 2026-11-30T10:46:43.146Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46402939033
    at: 2026-11-30T10:46:43.148Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
child_order_hints:
  - is-01m8nr7n118cvz2qskhax2pjzf
hold: null
hold_until: null
created_at: 2026-11-30T08:03:29.505Z
updated_at: 2026-11-30T10:46:43.484Z
started_at: 2026-11-30T08:03:30.159Z
---
Exp-133 passed hard budgets, exact row and tally comparison, and the relative first-byte checks. Synthetic sentinel interaction p95 crossed 1.3x twice at 16 to 32 ms. Use the independent exp-134 repeat, a same-wheel control, and an event-phase trace to distinguish product scheduling or rendering work from quantization and browser-phase variability before release.

## Notes

Exact merged product 996b8c10b passes complete verification. The independent exp-138 timing hold follows retained interaction crossings 16→32 and 16→24 ms. The Chrome calibration established an exact native endpoint and fallback classifier. Exp-141 retained all 16 standard profiles while refusing all sidecars because the diagnostic looked up the removed sentinel. Some traces also exceeded the limit after an empty startup category list. The first five aligned captures are exploratory only. The independently checked correction runs separately as exp-142 with explicit categories, pre-removal sentinel identity and snapshot/delivery timing.
