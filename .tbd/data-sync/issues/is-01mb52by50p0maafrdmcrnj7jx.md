---
type: is
id: is-01mb52by50p0maafrdmcrnj7jx
title: Build non-modal startup CLI prompt window and five-tab Settings window redesign
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-30-macos-first-run-and-settings-redesign.md
delegate: antigravity-cd325596@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb52c7bc6hj4sy4kcnzntpy7
  - type: blocks
    target: is-01mb52cpf2ngsywbmerexkey9q
parent_id: is-01mb52az80g54agqevddjvm2bq
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:30:15.837Z
updated_at: 2026-12-31T04:15:31.501Z
started_at: 2026-12-31T03:43:30.311Z
closed_at: 2026-12-31T04:15:31.501Z
close_reason: null
resolution: null
duplicate_of: null
---
Phase 1 (macOS UI): Implement CLISetupPromptWindowController + AppDelegate StartupPromptPolicy wiring (LaunchLocationNotice serialization, Continue -> CLI Setup, auto-dismiss on adoption), refactor SettingsWindow into 5 tabs (CLI Setup/terminal, General/gearshape, Folders/folder, Plugins/puzzlepiece.extension, Check Setup/stethoscope), update SetupGuideView/CLISetupPane with uv instructions + copyable uv tool install metabrowser@latest + agent handoff card, update SettingsWindowTests, check-setup-flows.sh, and apps/macos/changelog.d fragment.
