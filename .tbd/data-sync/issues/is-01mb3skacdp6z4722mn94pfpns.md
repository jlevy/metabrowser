---
type: is
id: is-01mb3skacdp6z4722mn94pfpns
title: Add declarative plugin availability checks across discovery, metab plugins, and metab doctor
kind: feature
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb3smc19zkv0kzpmnrb51eed
  - type: blocks
    target: is-01mb3sme63w8bgmmhba3sv0m9s
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
hold: null
hold_until: null
review: null
created_at: 2026-12-30T15:37:46.116Z
updated_at: 2026-12-30T18:22:13.233Z
started_at: 2026-12-30T15:40:46.013Z
closed_at: 2026-12-30T18:22:13.233Z
close_reason: "Merged in Phase 1 stack #1326 (PRs #1323, #1324, #1325 -> main 31208f5)."
resolution: null
duplicate_of: null
---
PR 1.1: Add optional [plugin] availability = 'module:callable' to plugin_loader/manifest.py, PluginAvailability/DisabledPlugin in plugin_loader/availability.py, DiscoveryResult.disabled (keeping result.plugins enabled-only by construction) with transitive requires disabling in discovery.py, STATUS column + additive JSON fields (enabled, availability_summary, remedy) in cli/plugins.py, and 'info' CheckState + automatic plugin availability Check emission in cli/doctor.py.
