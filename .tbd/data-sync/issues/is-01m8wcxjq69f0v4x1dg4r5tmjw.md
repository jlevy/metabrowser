---
type: is
id: is-01m8wcxjq69f0v4x1dg4r5tmjw
title: Add a Markdown first-H1 title fallback in document preprocessing
kind: feature
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
labels: []
dependencies: []
parent_id: is-01m8w94az7aw2ty1gz0qrcdnkx
created_at: 2026-12-02T22:10:06.173Z
updated_at: 2026-12-02T22:10:06.173Z
---
When front matter has no nonblank title, let Markdown preprocessing supply the first H1 as the document title. Keep extraction in a format-specific title provider that can reuse the bounded parser or pre-parsing projection. Other easily parsed formats can opt in through their own providers when they have a reliable title convention. Authored metadata takes precedence. A document with neither source of a title has no title line.
