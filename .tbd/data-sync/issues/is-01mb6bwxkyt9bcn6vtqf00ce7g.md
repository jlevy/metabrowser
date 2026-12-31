---
type: is
id: is-01mb6bwxkyt9bcn6vtqf00ce7g
title: Eliminate Code Analysis loading flicker and initial directory crawl reload storm
kind: bug
status: in_progress
priority: 1
version: 3
delegate: antigravity-c7a72ff5@spud10
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
hold: null
hold_until: null
created_at: 2026-12-31T15:36:03.964Z
updated_at: 2026-12-31T16:43:53.444Z
started_at: 2026-12-31T16:43:53.442Z
---
During initial directory walk on a fresh server, mb.onInventoryChange fires every ~1-2s and triggers fetchData({ fresh: true }) -> retireAll(), blanking the entire Code tab and spawning 22+ concurrent fdu/git scans. Also keep rendered content in place during same-scope refreshes and avoid Code River flipping axes mid-hydration.

## Notes

Root causes verified in server log (/var/folders/.../metab-present-anehhx0d.log): (1) Initial Python inventory crawl emits fs.change batches every ~1-2s for 25s; code-analysis-view.js listens to mb.onInventoryChange ignoring changedPaths and triggers fetchData({fresh: true}) every 400ms -> 22 simultaneous fresh=1 /graph + /history scans (stretching /history from 0.7s to 32s and inventory walk from 2.9s to 25.7s). (2) fetchData() always called retireAll(), wiping report/graph/history and hiding both canvases on same-scope refreshes instead of updating smoothly in place (violating docs/design-system.md 'Refreshing Content'). (3) Initial load ran /report sequentially before /graph+/history and Code River flipped Import Depth -> Languages mid-hydration when /graph returned before /history. Fix: fire /report, /graph, /history together; keep rendered content in place on same-scope refreshes (retireAll only on path/ignored scope change); scope-filter onInventoryChange + coalesce behind in-flight fetches (like createInventoryWatch) and ignore initial-crawl progress chatter; hold Code River on loading mark until /history settles when historyPending.
