---
type: is
id: is-01mb5btfeftqvvf92mwjk30kyn
title: Trim agent setup instructions to minimal prompt and ensure metab CLI provides full setup help
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-macos-first-run-and-settings-redesign.md
delegate: antigravity-cd325596@spud10.local
labels: []
dependencies: []
parent_id: is-01mb52az80g54agqevddjvm2bq
hold: null
hold_until: null
review: null
created_at: 2026-12-31T06:15:29.486Z
updated_at: 2026-12-31T07:02:04.647Z
started_at: 2026-12-31T06:17:25.122Z
closed_at: 2026-12-31T07:02:04.647Z
close_reason: Trimmed SetupGuide.agentInstructions to a minimal 5-line prompt covering uv, uv tool install metabrowser@latest, metab --help/doctor/docs, and the metab open (--open-in auto|app|browser) native-app/browser bridge; clarified metab --help and metab open --help and pinned them in apps/macos/metab-contract.toml; and set SettingsTypography.monospaced/monospacedNSFont to NSFont.smallSystemFontSize while keeping all proportional Settings text at NSFont.systemFontSize (verified with SetupGuideTests, SettingsWindowTests, AppContractTests, test_cli_v2, test_app_contract_golden, cli-surface.tryscript.md, and make lint-check).
resolution: null
duplicate_of: null
---
User live-review feedback: cut SetupGuide.agentInstructions down to an absolutely minimal few-line prompt for coding agents, and verify/ensure the metab CLI itself provides complete setup and troubleshooting help (metab --help, metab docs installation, metab doctor).
