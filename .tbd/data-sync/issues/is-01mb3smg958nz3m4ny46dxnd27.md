---
type: is
id: is-01mb3smg958nz3m4ny46dxnd27
title: Implement fdu.report/14 and streaming fdu.graph/1 runners, graph aggregator, cache, and /report + /graph parity goldens
kind: feature
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
labels: []
dependencies:
  - type: blocks
    target: is-01mb3smh7a3ex8fqfr8q7h1smh
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
created_at: 2026-12-30T15:38:24.932Z
updated_at: 2026-12-30T15:38:25.896Z
---
PR 1.3: Implement fdu_runner.py (all 11 CLI views, default ignored=exclude, 0.8.1 clean-subtree graph batching + capability-probed --ignored=exclude fast path, 64-bit int normalization), graph_model.py (streaming JSONL ingestion, multi-language edge resolver, Tarjan SCC, blast radius, bounded symbol barcodes), cache.py (plugin_cache_directory + bounded LRU), routes.py (/report, /graph), arch-views-models-routes.md, arch-parity-registry.md, reference-keyboard-shortcuts.md, --api/--show goldens, and optional live fdu integration tests.
