---
type: is
id: is-01mazv1cc15r6k4ddmxyjznbf9
title: Fix selected .chip-menu-item row height jump (+11px) from untrimmed .chip-menu-check
kind: bug
status: closed
priority: 2
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-29T02:45:57.759Z
updated_at: 2026-12-30T00:33:47.249Z
started_at: 2026-12-29T22:20:12.661Z
closed_at: 2026-12-30T00:33:47.249Z
close_reason: "Merged in formal GitHub Stack #1300 (PRs #1296, #1297, #1298, #1299 -> main 8a42a7f)"
resolution: null
duplicate_of: null
---
In src/metabrowser/static/styles.css, commit cdc2af841 added text-box: var(--text-box-trim) to .menu-item-label (~5.83px tall), while .chip-menu-check (line 4908) only sets width: 12px with no height or line-height. Unselected iconless .chip-menu-item rows collapse to 17.83px (chkH=0), while the selected row grows to 29px (chkH=17px for '✓'), visibly adding ~11px vertical padding only to the selected item. Fix: give .chip-menu-check height: var(--icon-box); align-items: center; line-height: 1; and .menu-item min-height: calc(var(--icon-box) + 12px) (matching .menu-item-icon rows). Also ensure .file-header-badge[hidden] { display: none; }.
