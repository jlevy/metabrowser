---
type: is
id: is-01mas9x7najhncygtr2pvyyye3
title: Unify active/pressed filter chips and toggles onto standard --highlight-bg/--link selected vocabulary (retire subtle gray multi-select fill)
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-26T13:51:09.481Z
updated_at: 2026-12-27T12:45:08.701Z
started_at: 2026-12-26T13:51:26.322Z
closed_at: 2026-12-27T12:45:08.701Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Retire the subtle gray (--hover-bg + --text) pressed fill on .chip-group[data-select="many"] > .chip[aria-pressed="true"] and .chip-toggle[aria-pressed="true"] in src/metabrowser/static/styles.css so every active/selected/pressed filter chip and toggle (single-select, multi-select, boolean toggle, and active menu trigger) uses the single standard --highlight-bg / --link / --weight-medium selected vocabulary from docs/design-system.md, reserving --hover-bg strictly for hover. Replace test_single_and_multi_select_use_different_fills in tests/test_browser_filter_ui.py with an invariant enforcing unified active-chip highlight tokens.
