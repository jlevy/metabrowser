---
type: is
id: is-01mb1vfhrxt3w1s47pmth5wf1t
title: "Phase 1: Fix six verified scroll-jank bugs across Structured Tree, Commits list, Files nav shadow, inert TOC, PR keepPlace, and diff summary"
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1vfk8456sq9pe2s2bekc9w
  - type: blocks
    target: is-01mb1vfve1bjkx7a8nzc6nqhvy
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
hold: null
hold_until: null
review: null
created_at: 2026-12-29T21:32:10.908Z
updated_at: 2026-12-29T23:49:35.156Z
started_at: 2026-12-29T21:36:08.515Z
closed_at: 2026-12-29T23:49:35.156Z
close_reason: "Implemented and verified in PR #1302 (25/25 CI checks green including Chrome, goldens, admitted-git, lint, demo, and macOS Xcode/WebKit)."
resolution: null
duplicate_of: null
---
rAF-throttle and range-guard structured-tree.js; rAF-throttle git-panel.js onTreeScroll with row recycling; add dirty-state guard to initNavScrollShadow in app.js; make inert-toc.js scroll listener passive and update only changed links; replace linear keepPlace getBoundingClientRect scan in pull-page.js with binary search; cache scroll-container lookup in diff-summary.js.
