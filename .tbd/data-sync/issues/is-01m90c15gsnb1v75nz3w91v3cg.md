---
type: is
id: is-01m90c15gsnb1v75nz3w91v3cg
title: Attribute CLI 0.17.0 browser timing regressions from exp-149
kind: bug
status: in_progress
priority: 1
version: 5
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47319009552/artifacts/15834146475
    at: 2026-12-04T11:17:32.602Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47326695206
    at: 2026-12-04T11:37:09.037Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T11:11:32.887Z
updated_at: 2026-12-04T11:37:09.038Z
started_at: 2026-12-04T11:17:26.929Z
---
Exp-149 reports repeat paired crossings for time to first byte (3 of 5) and interaction p95 (2 of 5), despite passing absolute browser budgets. Preserve the release hold, attribute the stages with controlled instrumentation, and make a focused runtime change only if evidence supports it.

## Notes

Astra independently reproduced the paired counts and checked equal browser arrival offsets. The browser artifact lacks document requestStart and Server-Timing. In the three TTFB crossings, maximum blocking stylesheet wait improved 73 to 37 ms, 85 to 38 ms, and 80 to 25 ms. The interaction pulse uses the same paint-only sentinel in both arms, with unchanged p50, zero long tasks in the two failing candidate arms, and no captured event phases. Differences can move between browser, document, and asset scheduling. Keep the registered hold. For attribution, retain document request phases and existing server logs plus bounded Event Timing input, processing and presentation phases. Keep gate, pulse and predicate unchanged.
