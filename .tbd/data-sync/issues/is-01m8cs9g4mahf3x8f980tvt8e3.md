---
type: is
id: is-01m8cs9g4mahf3x8f980tvt8e3
title: Improve measured post-load navigation and provider fetch bottlenecks
kind: task
status: open
priority: 1
version: 8
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/894
    at: 2026-11-26T21:19:42.905Z
delegate: null
labels: []
dependencies: []
parent_id: is-01m8cs8jdw8yh0hvdy6449jm9j
child_order_hints:
  - is-01m8sx0bzp14pcae6w6ek91011
hold: null
hold_until: null
created_at: 2026-11-26T20:38:28.747Z
updated_at: 2026-12-01T22:53:31.508Z
started_at: 2026-11-26T20:55:40.744Z
---
Highest-priority diagnostic: on the fresh Pulls journey, a checkout-store Git fetch began before the click and ended 15.1 s after it. The selected PR job's first gh account check began 0.28 s after that, and the description appeared around 18.3 s after click. Catalog refresh accounted for half of overlapping gh spans. Test whether a selected description read can publish while Git acquisition is in flight, without invalidating account, generation, or cache ownership. Then test startup history preparation and prefetch priority. Initial image continuity fix and headless preparation and HTTP probes are committed. Judged timing and native WKWebView remain.

## Notes

Exp-111 measured 9.75 seconds to the first Changes hunk in a refused live sample; the wildcard origin fetch overlapped the click. Exp-110 isolates completed-store attachment. Exp-112 establishes provider-slot ordering for selected Conversation without increasing its cap.
