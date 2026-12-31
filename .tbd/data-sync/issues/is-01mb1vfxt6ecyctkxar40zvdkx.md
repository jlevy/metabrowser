---
type: is
id: is-01mb1vfxt6ecyctkxar40zvdkx
title: "Phase 5: macOS WKWebView ready-time reveal, launch prewarm, background scheduling, sticky port, parallel shell-tools check, and WebKit image fixes"
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
child_order_hints:
  - is-01mb2vzxawmj5p9d89zac1vm8p
hold: null
hold_until: null
review: null
created_at: 2026-12-29T21:32:23.237Z
updated_at: 2026-12-31T01:57:18.804Z
started_at: 2026-12-31T00:52:46.839Z
closed_at: 2026-12-31T01:57:18.804Z
close_reason: "Merged Phase 5 formal Stack #1350 (PRs #1348 and #1349 -> main c2cffca) with 100% green CI/macOS 26 and Review C Approve; all 5 phases of Instant Navigation and Smooth Large-Page Scrolling shipped to main."
resolution: null
duplicate_of: null
---
Related: mb-25nv, mb-w4kd, mb-mjc0. Reveal FolderPage on metabrowser:first-view-settled instead of didCommit, prewarm a blank WKWebView at launch, configure WKPreferences.inactiveSchedulingPolicy, land sticky port per root, re-evaluate parallel shell-tools, and replace remaining loading=lazy WebKit blank-image traps.
