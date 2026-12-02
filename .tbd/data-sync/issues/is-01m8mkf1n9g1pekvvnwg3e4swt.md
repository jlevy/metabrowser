---
type: is
id: is-01m8mkf1n9g1pekvvnwg3e4swt
title: Verify native macOS window shortcuts
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/966
    at: 2026-11-29T21:46:26.135Z
delegate: codex@spud10.local
labels:
  - macos
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-11-29T21:30:34.535Z
updated_at: 2026-11-29T22:34:09.524Z
started_at: 2026-11-29T21:30:46.241Z
closed_at: 2026-11-29T22:34:09.523Z
close_reason: "Merged #966 at e75fd6c46ba39556c436ad347307da5df7c6e5c9 after Astra review, browser shortcut parity, and exact hosted main and macOS checks."
resolution: null
duplicate_of: null
---
Verify the native app window keyboard shortcuts for minimize, fill, and fullscreen. Use AppKit menu and window behavior and test that browser key handling leaves the native shortcuts available. Track this independently from the green control fix in mb-tymm.

## Notes

Metabrowser declares the native nil-target AppKit actions for Command-M and Control-Command-F. The focused production-menu test passed on macOS 26.5.2 without taking desktop focus, and the browser golden passed with Control-Command combinations across eight focus contexts. macOS supplies the Fn-Control-F Fill action. Physical shortcuts and fullscreen Space transitions are covered by the separate native UI smoke under mb-tymm.
