---
type: is
id: is-01mb3smc19zkv0kzpmnrb51eed
title: Surface plugin availability and remedies in macOS Settings -> Plugins and app contract
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb3sme63w8bgmmhba3sv0m9s
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
hold: null
hold_until: null
review: null
created_at: 2026-12-30T15:38:20.580Z
updated_at: 2026-12-30T18:22:13.270Z
started_at: 2026-12-30T15:40:46.095Z
closed_at: 2026-12-30T18:22:13.270Z
close_reason: "Merged in Phase 1 stack #1326 (PRs #1323, #1324, #1325 -> main 31208f5)."
resolution: null
duplicate_of: null
---
PR 1.1: Atomically update apps/macos/metab-contract.toml (additive plugins[].enabled, availability_summary, remedy, and 'info' check state), PluginInventory.swift, thin data-driven disabled badge + copyable remedy action in PluginsPane.swift (zero tool-specific Swift logic), tests/golden/app-contract.txt, and Swift unit tests.
