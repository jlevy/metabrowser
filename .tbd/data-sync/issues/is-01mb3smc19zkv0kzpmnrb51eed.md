---
type: is
id: is-01mb3smc19zkv0kzpmnrb51eed
title: Surface plugin availability and remedies in macOS Settings -> Plugins and app contract
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
labels: []
dependencies:
  - type: blocks
    target: is-01mb3sme63w8bgmmhba3sv0m9s
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
created_at: 2026-12-30T15:38:20.580Z
updated_at: 2026-12-30T15:38:22.780Z
---
PR 1.1: Atomically update apps/macos/metab-contract.toml (additive plugins[].enabled, availability_summary, remedy, and 'info' check state), PluginInventory.swift, thin data-driven disabled badge + copyable remedy action in PluginsPane.swift (zero tool-specific Swift logic), tests/golden/app-contract.txt, and Swift unit tests.
