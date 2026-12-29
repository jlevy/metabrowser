---
type: is
id: is-01mb1rb5zmc9txc0p7nj0th1mv
title: "Phase 0B-1: Shared Issue and PR entity presentation module and renderCommentTally primitive"
kind: feature
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1rb6j9xp0j2mysz93b1b3m
parent_id: is-01mb1n7k8yt2038tye9jscvydz
hold: null
hold_until: null
created_at: 2026-12-29T20:37:22.034Z
updated_at: 2026-12-29T20:39:12.638Z
started_at: 2026-12-29T20:39:12.635Z
---
Create builtin_plugins/github/entity-presentation.js defining GitHubEntityDescriptor, unified pullCommentsCount (totalCommentsCount matching issue_comments + review_comments + non-empty review bodies), constituent breakdown tooltip helper, and shared renderCommentTally (Lucide message-square glyph, tabular numerals, optical centerline, D3 hide-0 in lists / show-0 on detail headers, D4 compact [icon N] vs detail [icon N comments]).
