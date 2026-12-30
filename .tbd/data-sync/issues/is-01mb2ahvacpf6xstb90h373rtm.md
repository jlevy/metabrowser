---
type: is
id: is-01mb2ahvacpf6xstb90h373rtm
title: "Fix vertical clipping of diff summary statuses under text-box-trim + overflow: hidden"
kind: bug
status: in_progress
priority: 1
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-30T01:55:34.859Z
updated_at: 2026-12-30T01:55:44.634Z
started_at: 2026-12-30T01:55:44.633Z
---
On the PR page header, .github-pull-summary .change-line-statuses receives both text-box: var(--text-box-trim) (from .summary-toggle .change-line-group > span and .github-pull-summary-brief .change-line-group > span) and overflow: hidden with 0px vertical padding, clipping digit overshoot (top of 3) and commas in '3A, 1M'. Fix cleanly without shifting baseline/row height, audit every sibling text-box + overflow: hidden selector across the codebase, and enforce the invariant by construction in tests/test_design_vocabulary.py + Chrome tests.
