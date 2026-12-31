---
type: is
id: is-01mb5h3n92rg4558kywhac0d1q
title: Codify native macOS error styling and add direct CLI Setup/Check Setup action buttons
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1367
    at: 2026-12-31T08:26:47.201Z
delegate: antigravity-cd325596@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
review: null
created_at: 2026-12-31T07:47:53.248Z
updated_at: 2026-12-31T08:26:48.896Z
started_at: 2026-12-31T07:48:13.849Z
closed_at: 2026-12-31T08:26:48.896Z
close_reason: "Opened https://github.com/jlevy/metabrowser/pull/1367: replaced bright red/orange native error prose with tinted SF Symbol icons + primary/secondary ink, added direct Open CLI Setup / Open Check Setup recovery buttons across Open URL, Plugins, Folders, and alerts, codified the native design-system rules in docs/design-system.md, and verified 95 macOS Swift tests + icon catalog + docs discipline + app contract + rebuilt /Applications/Metabrowser.app."
resolution: null
duplicate_of: null
---
Clean up native macOS error presentation and recovery actions: replace bright red/orange body prose with a semantic red/amber SF Symbol icon plus primary label ink (Open URL panel, Check Setup, CLI Setup, Plugins), add direct Open CLI Setup / Open Check Setup buttons wherever an error or empty state needs CLI setup or inspection (Open URL, Plugins, Folders, Event Log, future cache format alerts, GitHub failure), and codify these rules in docs/design-system.md.
