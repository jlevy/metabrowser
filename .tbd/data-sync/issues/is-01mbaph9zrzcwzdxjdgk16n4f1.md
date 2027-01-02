---
type: is
id: is-01mbaph9zrzcwzdxjdgk16n4f1
title: "Layer 2: declarative remote manifest validator and deterministic ownership"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphcn13n6m5tm4tc8wbp3e
parent_id: is-01mbaf7t3bp11bhmptync6d9mx
review: null
created_at: 2027-01-02T07:58:55.477Z
updated_at: 2027-01-02T18:07:32.810Z
closed_at: 2027-01-02T18:07:32.810Z
close_reason: "Implemented and verified in PR #1477 (Layer 2 of Stack #1482, CI green)."
resolution: null
duplicate_of: null
---
Extend src/metabrowser/plugin_loader/manifest.py and add remote_manifest.py: strict remote-only declarative manifest validator rejecting all Python-callable fields before any import-capable resolver, non-overridable built-in plugin names and (kind, view_id) slots, canonical (backend_id, plugin_name) ownership and classifier tie-breaking, and live resolve_requirements recomputation.
