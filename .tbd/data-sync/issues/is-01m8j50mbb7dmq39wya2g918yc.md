---
type: is
id: is-01m8j50mbb7dmq39wya2g918yc
title: Resolve repeatable 0.14.0 release startup and interaction regressions
kind: bug
status: in_progress
priority: 1
version: 8
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46196273297
    at: 2026-11-28T22:44:07.426Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/950
    at: 2026-11-28T23:09:48.523Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46198227652
    at: 2026-11-28T23:09:48.524Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46200062749
    at: 2026-11-28T23:09:48.524Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/e853f2f94
    at: 2026-11-28T23:38:01.820Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46202199649
    at: 2026-11-28T23:38:01.821Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46203506862
    at: 2026-11-29T00:01:16.280Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46204214407
    at: 2026-11-29T00:01:16.281Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hmakgyx3k77mn13v0yj6ek
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-28T22:39:33.225Z
updated_at: 2026-11-29T00:01:16.281Z
started_at: 2026-11-28T22:44:08.126Z
---
Early CLI 0.14 performance run 46196273297, control v0.13.0 at 51ca65a3 and candidate a853d653. Five complete pairs passed absolute budgets and preserved ordered rows, but relative TTFB, FCP, interaction latency, and backend first row exceeded the 1.3x release tolerance repeatedly. Trace and address the cause, then rerun exact integrated candidate before publishing.

## Notes

Experiment 122 recorded ten admitted captures for integrated candidate 089c7612. Backend first rows, browser first paint, browser first rows, and inventory were within 1.3x in every pair. TTFB crossed it in four of five and p95 interaction in two. Pair 3 missed the absolute startup stylesheet server budget (90.5 ms against 75). Ordered rows matched. The second attribution captures shell scheduling, CSS phases, Chrome CPU profiles, and trusted interaction timings before a fresh exact-candidate run.
