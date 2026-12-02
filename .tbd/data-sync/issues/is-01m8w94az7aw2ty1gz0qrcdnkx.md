---
type: is
id: is-01m8w94az7aw2ty1gz0qrcdnkx
title: Keep destination icons with wrapping link labels
kind: bug
status: in_progress
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1017
    at: 2026-12-02T21:09:38.170Z
delegate: codex
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
child_order_hints:
  - is-01m8wbe5mv3wp9zf6ssaj7s1n1
  - is-01m8wcj6g87mh3pznja9bnwywb
  - is-01m8wcxjq69f0v4x1dg4r5tmjw
hold: null
hold_until: null
created_at: 2026-12-02T21:03:53.318Z
updated_at: 2026-12-02T22:49:49.508Z
started_at: 2026-12-02T21:03:58.992Z
---
Keep a destination mark with its adjacent link text while preserving normal prose wrapping. Reuse the file identity icon for resolved file links.

## Notes

Inline destination icons use their glyph’s natural width and a thin space beside the label. Navigation rows, inline file links, and file cards share file identity colors. File cards render sizes and ages through the same builders as the file header.

The Chrome regression measures the inline space next to both file and GitHub glyphs and exercises wrapping after the first word. The live kpress preview measured a 3 px thin space at its current text size.
