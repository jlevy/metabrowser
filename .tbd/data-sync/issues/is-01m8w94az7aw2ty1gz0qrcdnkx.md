---
type: is
id: is-01m8w94az7aw2ty1gz0qrcdnkx
title: Keep destination icons with wrapping link labels
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1017
    at: 2026-12-02T21:09:38.170Z
delegate: codex
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-12-02T21:03:53.318Z
updated_at: 2026-12-02T21:19:03.271Z
started_at: 2026-12-02T21:03:58.992Z
---
Keep a destination mark with its adjacent link text while preserving normal prose wrapping. Reuse the file identity icon for resolved file links.

## Notes

Use the navigation gap token and shared file identity colors. Render link-card sizes and ages through the same builders as the file header.
