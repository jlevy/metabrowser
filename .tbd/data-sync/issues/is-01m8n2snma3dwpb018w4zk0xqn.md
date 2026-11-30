---
type: is
id: is-01m8n2snma3dwpb018w4zk0xqn
title: Attribute the repeated CLI navigation first-byte timing regression
kind: bug
status: in_progress
priority: 1
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T02:11:40.230Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46337563893
    at: 2026-11-30T02:11:40.230Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46376113377
    at: 2026-11-30T07:47:36.483Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46376113398
    at: 2026-11-30T07:47:36.484Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46389654602
    at: 2026-11-30T09:22:28.610Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46389654604
    at: 2026-11-30T09:22:28.611Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-30T01:58:31.305Z
updated_at: 2026-11-30T09:22:28.611Z
started_at: 2026-11-30T02:11:21.762Z
---
The merged CLI 0.14.1 candidate and v0.14.0 match ordered rows and tallies and pass all absolute budgets. Browser first-byte time exceeded the 1.3× relative threshold in two of five pairs in experiment 130 and three of five pairs in experiment 131. Interaction p95 also exceeded the threshold in two of five pairs in the repeat. Exact candidate febffde168a52582ddf418e707f86e3200b0465e, control b0c894fe71f927827b0a30ea9f366e3ad04f24d3.

A local diagnostic using the same wheel hashes measured little browser pre-request delay, large variance during scanning, and no pair exceeding tolerance in a settled small corpus. It does not explain the hosted regression. Run 46337563893 measures navigation request timing and Server-Timing on the public corpus without changing either wheel.

Release preparation PR #972 stays in draft until the reproduced result is explained or fixed and retested under the publishing runbook.

## Notes

Experiment 132 used the same two wheels and the same public corpus, with extra Navigation Timing and Server-Timing captured before normalization. Six admitted matched pairs passed all hard limits and preserved backend equivalence. Browser TTFB was 11 to 12 ms median; only pair 5 exceeded relative tolerance, and the matched-order retry did not repeat it. In that outlier, middleware wall time was 5.7 to 17.9 ms while encode time was 1.3 to 1.4 ms and pre-request time decreased from 2.8 to 2.0 ms. The extra delay is after request start, mostly within application middleware wall time. This does not establish which work or scheduling causes the variance. A local diagnostic also found similar settled request time with both wheels.

The release draft remains on hold. Continue with decomposition of the async shell metadata operation and server CPU timing if the relative startup limit still fails, then validate the actual candidate that includes any subsequent product fixes.

The combined merged CLI 0.15.0 candidate is 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1. Exp-133 runs the instrumented paired check and full verification. Exp-134 independently repeats the ordinary paired check. Review normalized pair ratios from both exact artifacts before release.
