---
type: is
id: is-01m849sm0qja52cpa08ea7p6r9
title: Treemap view lays the map out twice on first paint
kind: bug
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/done/plan-2026-11-22-treemap-canvas-granularity.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1102
    at: 2026-12-05T04:37:26.389Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47478270178
    at: 2026-12-05T04:37:26.390Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m82yzrw40w07dnw6zhsg8jep
child_order_hints:
  - is-01m928ha9x0fcp8ze2pdm0h9tm
hold: null
hold_until: null
review: null
created_at: 2026-11-23T13:33:44.341Z
updated_at: 2026-12-05T05:30:39.215Z
started_at: 2026-12-05T03:48:31.574Z
closed_at: 2026-12-05T05:30:39.214Z
close_reason: "Merged #1102 at ae215d74. The initial Treemap uses its final legend and status geometry, skips identical resize echoes, and retargets a stationary pointer when the viewport moves. Native engine qualification remains tracked separately."
resolution: null
duplicate_of: null
---
Found by the WebKit gate's treemap case (apps/macos/webkit-gate, treemap-100k) on 2026-11-23, in both engines: the viewport is 415-416 px tall when the labels mount and 392-393 px a frame later, so the ResizeObserver in builtin_plugins/folder/treemap.js lays all cells out again. At PAINT_MAX_CELLS (25,000 cells) that second layout is most of the ~110 ms between the first forced layout and the next frame. Find which row above the map grows after the first layout (the legend row's entries arriving, the totals bars, or the status line), keep its box from the start (docs/design-system.md, Regions Keep Their Boxes), and add a check that a first paint lays out once. Also explain the metric switch's cost beyond the layout: Bytes measured 1.21-1.38x Chrome in WebKit in that run.

## Notes

Exact focused patch on codex/treemap-first-paint-geometry stages legend/status before measurement and avoids unchanged observer redraws. Independent review caught and reverified the fix for stationary pointer retargeting when the viewport origin changes at the same clamped size. Three goldens, six targeted checks, all browser type projects and formatter passed. Full hosted project check is running at https://github.com/jlevy/metabrowser/actions/runs/47476227784. Native performance gate pending.
