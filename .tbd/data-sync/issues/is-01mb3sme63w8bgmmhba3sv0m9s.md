---
type: is
id: is-01mb3sme63w8bgmmhba3sv0m9s
title: Wire fdu CLI status check, code_analysis self-disable manifest, metab doctor fixtures, and macOS ToolPaths.fdu
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb3smg958nz3m4ny46dxnd27
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
hold: null
hold_until: null
review: null
created_at: 2026-12-30T15:38:22.780Z
updated_at: 2026-12-30T18:22:13.279Z
started_at: 2026-12-30T15:59:34.645Z
closed_at: 2026-12-30T18:22:13.279Z
close_reason: "Merged in Phase 1 stack #1326 (PRs #1323, #1324, #1325 -> main 31208f5)."
resolution: null
duplicate_of: null
---
PR 1.2: Add builtin_plugins/code_analysis/ (manifest.toml declaring availability, fdu_status.py reusing tool_install helpers with FDU_MINIMUM=(0,8,0), capability probe for --extract=graph --ignored=exclude, package-manager Remedy, offer.py, routes.py /status, minimal index.js stub), ToolPaths.fdu + RuntimeDiscovery.resolveTools in apps/macos, deterministic tests/fixtures/fdu-status/ stand-ins, cli-doctor.tryscript.md and app-contract.txt goldens, and self-disable/auto-enable tests.
