---
type: is
id: is-01mb5h3n92rg4558kywhac0d1q
title: Codify native macOS error styling and add direct CLI Setup/Check Setup action buttons
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
delegate: antigravity-cd325596@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-12-31T07:47:53.248Z
updated_at: 2026-12-31T07:48:13.859Z
started_at: 2026-12-31T07:48:13.849Z
---
Clean up native macOS error presentation and recovery actions: replace bright red/orange body prose with a semantic red/amber SF Symbol icon plus primary label ink (Open URL panel, Check Setup, CLI Setup, Plugins), add direct Open CLI Setup / Open Check Setup buttons wherever an error or empty state needs CLI setup or inspection (Open URL, Plugins, Folders, Event Log, future cache format alerts, GitHub failure), and codify these rules in docs/design-system.md.
