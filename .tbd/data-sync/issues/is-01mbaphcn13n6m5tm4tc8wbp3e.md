---
type: is
id: is-01mbaphcn13n6m5tm4tc8wbp3e
title: "Layer 3: per-source PluginRuntimeSnapshot overlay, BackendManager, overlay-scoped ETags/caches, and live SSE"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphf4wjkasztc82fbe07cw
parent_id: is-01mbaf7t3bp11bhmptync6d9mx
review: null
created_at: 2027-01-02T07:58:58.208Z
updated_at: 2027-01-02T18:07:33.235Z
closed_at: 2027-01-02T18:07:33.235Z
close_reason: "Implemented and verified in PR #1478 (Layer 3 of Stack #1482, CI green)."
resolution: null
duplicate_of: null
---
Refactor server.py, git/content_routes.py, projections.py, and events_route.py into base_snapshot vs single-owner worktree_snapshot resolved once per request via effective_plugin_runtime, attempt_id publication serialization, overlay_digest-scoped ETags on both /api/file paths and _PARSE_CACHE/_JSONL_ADAPTER_CACHE keys, dynamic /plugin-static/ and /api/plugin/ dispatchers, /api/plugins/assets, /api/backends, /api/backends/{id}/log, /api/health rows, and SSE (server_instance_id, plugin_generation, overlay_digest) + plugins_changed.
