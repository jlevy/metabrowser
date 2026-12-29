---
type: is
id: is-01mb1vfekkj4yzw14cqxgdeqg6
title: "Phase 1: Eliminate Commits tab serial waterfall, fix skeleton CSS bug, add eager warm-up and local comparison/detail cache"
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1vfk8456sq9pe2s2bekc9w
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
hold: null
hold_until: null
review: null
created_at: 2026-12-29T21:32:07.662Z
updated_at: 2026-12-29T23:49:35.138Z
started_at: 2026-12-29T21:36:07.252Z
closed_at: 2026-12-29T23:49:35.138Z
close_reason: "Implemented and verified in PR #1302 (25/25 CI checks green including Chrome, goldens, admitted-git, lint, demo, and macOS Xcode/WebKit)."
resolution: null
duplicate_of: null
---
Related: H131. Reuse init() /api/git/repo, parallelize refs/log/summary, preload diff sub-modules alongside comparison, stop blocking revisits on /api/git/repo, warm refs/summary/textconv/newest commit on server startup and client idle, add local-folder comparison and commit-detail LRU + ETag/304, fix .git-history-skeleton.mb-delayed-loading CSS animation override and immediate .tally-pending pulse.
