---
type: is
id: is-01m918q10h4exr1dccqfd9s28n
title: "PR #1087 A1: exercise the resolved dark KPress palette in diff tests"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m918pzcm96gtrbr53mqn7d9y
hold: null
hold_until: null
review: null
created_at: 2026-12-04T19:32:49.295Z
updated_at: 2026-12-04T19:33:18.890Z
started_at: 2026-12-04T19:32:50.180Z
closed_at: 2026-12-04T19:33:18.889Z
close_reason: "Resolved in 2ea9cdcad, verified with both Chromium harnesses, and disposition posted on #1087. Follow-up round B and CI cover the exact new head."
resolution: null
duplicate_of: null
---
Medium. The Chrome loops in tests/dom/diff-markdown-spacing-chrome.mjs and tests/dom/diff-current-chrome.mjs set data-theme but omitted data-kpress-resolved-theme, unlike app.applyThemeMode. The purported dark comparison reused the light palette. Review: https://github.com/jlevy/metabrowser/pull/1087#pullrequestreview-6195413533.
