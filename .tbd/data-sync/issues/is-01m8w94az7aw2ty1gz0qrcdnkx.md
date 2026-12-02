---
type: is
id: is-01m8w94az7aw2ty1gz0qrcdnkx
title: Keep destination icons with wrapping link labels
kind: bug
status: in_progress
priority: 2
version: 8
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
updated_at: 2026-12-02T22:10:06.173Z
started_at: 2026-12-02T21:03:58.992Z
---
Keep a destination mark with its adjacent link text while preserving normal prose wrapping. Reuse the file identity icon for resolved file links.

## Notes

Use the navigation gap token and shared file identity colors. Render link-card sizes and ages through the same builders as the file header.

The wrapping, shared icon spacing and color, and measurement styling passed Chrome and macOS CI at 49c1d28a1. The child issue tracks the separate tooltip-loading follow-up.
