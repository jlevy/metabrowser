---
type: is
id: is-01mappmcydfc63rpnj61zxx50w
title: "Address PR #1227 Review A (A1-A8)"
kind: task
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
labels: []
dependencies: []
parent_id: is-01mapnbsczh2jf8frnk2zw2fp3
review: null
created_at: 2026-12-25T13:35:48.172Z
updated_at: 2026-12-25T13:41:49.650Z
closed_at: 2026-12-25T13:41:49.650Z
close_reason: "Fixed Review A findings A1-A8 on PR #1227 at c2e907534"
resolution: null
duplicate_of: null
---
Fix all Review A findings on PR #1227: A1 composited light/dark contrast check in SwipeIndicatorPalette.resolve, A2 clamp SwipeIndicatorColor channels to 0...1, A3 refresh guided-review pins & ranges, A4 idempotent observer registration + real NSWindow appearance/observer tests + full-bar RTL test, A5 expand accent coverage to all 8 macOS accents + clamping & spread boundary tests, A6 update docs/design-system-icons.md, A7 deduplicate NavigationTitleBar horizontalMetrics, A8 skip redundant applyAppearance() across 60-120 Hz frames when armed state is unchanged.
