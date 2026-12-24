---
type: is
id: is-01majmhh22nk3bgactvwszve0t
title: "fix(tests): park pointer off tooltip-bearing content in folder-home-chrome.mjs"
kind: bug
status: closed
priority: 2
version: 3
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-23T23:42:19.199Z
updated_at: 2026-12-24T00:40:02.012Z
started_at: 2026-12-23T23:42:40.213Z
closed_at: 2026-12-24T00:40:02.012Z
close_reason: "Merged PR #1168 to main (dynamic pointer parking in tests/dom/folder-home-chrome.mjs)"
resolution: null
duplicate_of: null
---
tests/dom/folder-home-chrome.mjs hardcodes AWAY = { x: 900, y: 700 } (and literal { x: 900, y: 700 } on line 319) inside #preview-pane, which lands directly on the File Overview treemap bar ('DocumentationPlain text1,001 files · 3.8 KB') whenever sections above File Overview shift vertically (deterministically failing PR #1160 chrome 4/6). Park the pointer off .header-path and outside #preview-pane / tooltip targets.
