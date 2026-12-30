---
type: is
id: is-01mb3smg958nz3m4ny46dxnd27
title: Implement fdu.report/14 and streaming fdu.graph/1 runners, graph aggregator, cache, and /report + /graph parity goldens
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb3smh7a3ex8fqfr8q7h1smh
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
hold: null
hold_until: null
review: null
created_at: 2026-12-30T15:38:24.932Z
updated_at: 2026-12-30T18:22:13.286Z
started_at: 2026-12-30T16:18:54.898Z
closed_at: 2026-12-30T18:22:13.286Z
close_reason: "Merged in Phase 1 stack #1326 (PRs #1323, #1324, #1325 -> main 31208f5)."
resolution: null
duplicate_of: null
---
PR 1.3: Implement fdu_runner.py (all 11 CLI views, default ignored=exclude, 0.8.1 clean-subtree graph batching + capability-probed --ignored=exclude fast path, 64-bit int normalization), graph_model.py (streaming JSONL ingestion, multi-language edge resolver, Tarjan SCC, blast radius, bounded symbol barcodes), cache.py (plugin_cache_directory + bounded LRU), routes.py (/report, /graph), arch-views-models-routes.md, arch-parity-registry.md, reference-keyboard-shortcuts.md, --api/--show goldens, and optional live fdu integration tests.
