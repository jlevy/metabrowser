---
type: is
id: is-01m8pwgrmxc3bks0q02j72qq34
title: Require the latest published metab for the alpha macOS app
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
hold: null
hold_until: null
created_at: 2026-11-30T18:47:16.891Z
updated_at: 2026-11-30T18:49:28.843Z
started_at: 2026-11-30T18:49:28.840Z
---
The owner confirmed that the alpha desktop app should use the latest published metab runtime, document the exact compatibility floor, and avoid shims or duplicate qualification of older runtimes. Update the first-release requirement to published CLI 0.15.0, plus the declared plist, relevant refusal/version tests, release notes and app guides. For independent future releases, qualify the app with the latest published runtime while retaining coordinated source updates to app-consumed CLI contracts.
