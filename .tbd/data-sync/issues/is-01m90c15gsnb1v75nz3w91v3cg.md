---
type: is
id: is-01m90c15gsnb1v75nz3w91v3cg
title: Attribute CLI 0.17.0 browser timing regressions from exp-149
kind: bug
status: in_progress
priority: 1
version: 9
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47319009552/artifacts/15834146475
    at: 2026-12-04T11:17:32.602Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47326695206
    at: 2026-12-04T11:37:09.037Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47326695206/artifacts/15837870691
    at: 2026-12-04T11:47:39.527Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47391479144/artifacts/15873456325
    at: 2026-12-04T18:27:25.544Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T11:11:32.887Z
updated_at: 2026-12-04T18:27:25.545Z
started_at: 2026-12-04T11:17:26.929Z
---
Exp-149 reports repeat paired crossings for time to first byte (3 of 5) and interaction p95 (2 of 5), despite passing absolute browser budgets. Preserve the release hold, attribute the stages with controlled instrumentation, and make a focused runtime change only if evidence supports it.

## Notes

Astra independently reproduced the paired counts and checked equal browser arrival offsets. The browser artifact lacks document requestStart and Server-Timing. In the three TTFB crossings, maximum blocking stylesheet wait improved 73 to 37 ms, 85 to 38 ms, and 80 to 25 ms. The interaction pulse uses the same paint-only sentinel in both arms, with unchanged p50, zero long tasks in the two failing candidate arms, and no captured event phases. Differences can move between browser, document, and asset scheduling. Keep the registered hold. For attribution, retain document request phases and existing server logs plus bounded Event Timing input, processing and presentation phases. Keep gate, pulse and predicate unchanged.

The separately preregistered diagnostic 47326695206 completed all six startup and six settled documents. Driver 8371e90f63c130018415d67276675130f8925a99. Artifact 15837870691 ZIP SHA-256 cc7cc403e7e39bef3bfa9639499ad764af4433601cdd529cbecae9e430b34ed0. Candidate startup first-byte pairs 43.4 to 19.7, 60.1 to 46.7, and 24.4 to 21.5 ms. Settled 8.3 to 7.9, 8.4 to 7.8, and 8.0 to 7.9 ms. Startup request-wait medians 18.4 to 18.5 ms. CDP header server-wall pairs 15.3 to 16.8, 51.9 to 40.5, and 15.3 to 16.0 ms. One control spent 26.2 ms before sending its request. Raw CDP headers and server logs preserve server timing even though nested Navigation Timing JSON entries serialized empty.

Astra reproduced product event p95 values from individually retained events: 32 to 16, 32 to 32, and 16 to 32 ms in the three diagnostic pairs. All 613 trusted sentinel inputs match driver and product counts. 1,184 retained events group into 582 reported interactions with zero drops, quantized to 16, 24, 32 or 40 ms. Raw processing maxima were at most 0.3 ms. Candidate pair 3's second frame came mainly from the presentation residual around a cutoff. The sampled cgroup was the root, so the observed host counters do not establish service-level CPU throttling. No demonstrated runtime mechanism supports a safe product change based on these observations. Explicitly serialize Server-Timing properties and inspect the actual service cgroup in later instrumentation. The distinct arrival/logging/pulse protocol makes these attribution results inadmissible as exp-149 replacement runs.

Exp-150 on c28b4a061 retained all five original pairs and three permitted retries. First byte crossed at pair 3 (15 to 33 ms) and its same-order retry pair 6 (29 to 70 ms), despite the median improving from 32 to 20 ms across all eight pairs. First row and interaction p95 did not repeat their isolated crossings. The registered paired analyzer was run offline on the exact archive because the hosted job stopped at an independent stylesheet hard miss (mb-ezgg). Raw exp-150 preserves navigation response start and stylesheet timing, but not navigation request/connection phases or per-request server logs, so cannot fully attribute pair 3 or 6. Preserve the release hold while correcting proven startup work and improving attribution of any future observations.
