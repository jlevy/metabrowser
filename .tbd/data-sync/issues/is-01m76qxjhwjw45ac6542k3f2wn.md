---
type: is
id: is-01m76qxjhwjw45ac6542k3f2wn
title: "Binary view: WebKit's forced layout after each content-visibility chunk"
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1103
    at: 2026-12-05T04:37:26.725Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47478939822
    at: 2026-12-05T04:37:26.726Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47478270178
    at: 2026-12-05T04:37:26.726Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-11-12T02:03:21.019Z
updated_at: 2026-12-05T05:02:53.478Z
started_at: 2026-12-05T03:46:02.886Z
---
From the WebKit gate: after each chunk of content-visibility blocks, WebKit's forced layout takes 70-525 ms against Chrome's under 10 ms (open 1.86-1.99x, Load more 1.39-2.46x, accented 2.1-2.7x). No small fix found yet. Also: the binary view re-renders all loaded chunks 150 ms after the first, because the first ResizeObserver callback sees lastWidth 0.

## Notes

Exact focused patch on codex/binary-resize-metrics-guard preserves loaded DOM unless measured columns or line height change. Production mount/ResizeObserver regressions fail on original and pass corrected; independent Astra review approved. Full hosted project check is running at https://github.com/jlevy/metabrowser/actions/runs/47476227784. This only removes redundant resize rebuilds; the large native-vs-Chrome forced layout gap remains open on this bead.

2026-12-04 binary layout A/B run 47478939822 retained all 128 schedule slots. Chrome changed from 158.0.8127.89 to 158.0.8127.108 on every host and all four shards stopped. Verified four ZIPs and 209 stated members. There are 51 captures, including four with identity drift, and 77 not run. In the one fully observed WebKit 32 MiB cell, the explicit block size and size containment arm still spent 471–527 ms in the last synchronous layout versus 472–700 ms in the stock arm. Neither the partial diagnostic nor the Find probe established a releasable change. The separate resize guard in #1103 keeps the existing geometry and avoids rebuilding for equivalent widths. This bead stays open for actual WebKit layout cost.
