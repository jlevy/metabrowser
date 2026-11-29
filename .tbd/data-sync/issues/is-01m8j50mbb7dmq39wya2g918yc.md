---
type: is
id: is-01m8j50mbb7dmq39wya2g918yc
title: Resolve repeatable 0.14.0 release startup and interaction regressions
kind: bug
status: in_progress
priority: 1
version: 15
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
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/f58778b95
    at: 2026-11-29T00:16:38.796Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46205852230
    at: 2026-11-29T00:37:33.104Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46207198737
    at: 2026-11-29T00:37:33.107Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46209306621
    at: 2026-11-29T01:21:30.483Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46210550790
    at: 2026-11-29T01:21:30.485Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46211817784
    at: 2026-11-29T01:58:12.773Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46212109751
    at: 2026-11-29T01:58:12.774Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/950#pullrequestreview-6100982873
    at: 2026-11-29T01:58:12.774Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/954
    at: 2026-11-29T01:58:12.774Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-28T22:39:33.225Z
updated_at: 2026-11-29T01:58:14.462Z
started_at: 2026-11-28T22:44:08.126Z
---
Early CLI 0.14 performance run 46196273297, control v0.13.0 at 51ca65a3 and candidate a853d653. Five complete pairs passed absolute budgets and preserved ordered rows, but relative TTFB, FCP, interaction latency, and backend first row exceeded the 1.3x release tolerance repeatedly. Trace and address the cause, then rerun exact integrated candidate before publishing.

## Notes

Experiments 121 through 125 are recorded on the release-preparation branch. The initial backend first-row, time-to-first-byte, first-paint and stylesheet misses improved after lazy origin acquisition, shell metadata batching and stylesheet preparation. Experiment 124 caught a 299 ms main-thread task at the deep compact treemap response. In experiment 125 all absolute budgets passed and TTFB and first paint improved in every pair. Interaction p95 was still above tolerance in four of five. Next exact candidate preserves compact map coverage, reuses the compact response encoding, and moves pure layout off the main thread.

PR #950 merged after exact-head performance review. In experiment 129, the integrated candidate passed every hard budget and matched or improved main's interaction p95 in all five pairs. Release preparation #954 explicitly accepts the remaining experiment 128 relative regression against 0.13.0: two of five headed Chrome virtual-display captures rose from 16 ms to 32 ms p95, with a 48 ms candidate maximum and a 200 ms hard limit. Keep this bead open for visible-display profiling or a compositor improvement that preserves map detail and keyboard behavior. The stock comparator refusal and experiment 128's rejected relative verdict remain in the records.
