---
type: is
id: is-01mb1vfqcc2yaad7xn8fh7ax19
title: "Phase 2: Bounded surface LRU for recent Files, Commits, and PR pages, single-layout Markdown mount, and idle sibling view-tab pre-mount"
kind: feature
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
hold: null
hold_until: null
created_at: 2026-12-29T21:32:16.646Z
updated_at: 2026-12-30T03:37:05.509Z
started_at: 2026-12-30T03:37:05.509Z
---
Related: mb-wki1 (H112, H99a, H100, H105). Retain bounded LRU of recent surfaces with existing ETag/fileNeedsRevalidate/head_moved staleness checks, eliminate Markdown staging double layout, use content-visibility: hidden for hidden view tabs, and pre-mount sibling view tabs at idle.
