---
type: is
id: is-01m8n2snma3dwpb018w4zk0xqn
title: Attribute the repeated CLI navigation first-byte timing regression
kind: bug
status: in_progress
priority: 1
version: 13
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
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46396942012
    at: 2026-11-30T10:11:45.938Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46402939033
    at: 2026-11-30T11:29:21.791Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-30T01:58:31.305Z
updated_at: 2026-11-30T18:02:02.734Z
started_at: 2026-11-30T02:11:21.762Z
---
The merged CLI 0.14.1 candidate and v0.14.0 match ordered rows and tallies and pass all absolute budgets. Browser first-byte time exceeded the 1.3× relative threshold in two of five pairs in experiment 130 and three of five pairs in experiment 131. Interaction p95 also exceeded the threshold in two of five pairs in the repeat. Exact candidate febffde168a52582ddf418e707f86e3200b0465e, control b0c894fe71f927827b0a30ea9f366e3ad04f24d3.

A local diagnostic using the same wheel hashes measured little browser pre-request delay, large variance during scanning, and no pair exceeding tolerance in a settled small corpus. It does not explain the hosted regression. Run 46337563893 measures navigation request timing and Server-Timing on the public corpus without changing either wheel.

Release preparation PR #972 stays in draft until the reproduced result is explained or fixed and retested under the publishing runbook.

## Notes

The exact exp-137 hold retains paired first-byte timings of 13→18 and 8→14 ms. The matched exp-140 16→26 ms crossing included 16.766 ms worker wall time and 0.558 ms worker CPU, with a different pair spending 7.575 ms before worker execution. Reverse-direction delay included inventory handoffs. Median request CPU and encode times overlapped. Traced exp-142 adds A/B 9→24 and 13→13 ms, and identical-wheel A/A 10→19 and 13→17 ms in capture order. No release-specific cause or safe attach-time shortcut was established. The earlier standard hold remains pending a fix or explicit acceptance under docs/publishing.md.

The owner accepted the recorded timing results for CLI 0.15.0 publication. The exact release completed successfully. Continue tracking the unresolved attribution separately from the completed publication.
