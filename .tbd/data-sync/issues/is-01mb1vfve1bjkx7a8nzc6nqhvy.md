---
type: is
id: is-01mb1vfve1bjkx7a8nzc6nqhvy
title: "Phase 4: Overhaul Diff hydration lookahead/batching, eliminate Split intraline double DOM rebuild, fix trapped sticky header, and benchmark CSS containment"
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
created_at: 2026-12-29T21:32:20.800Z
updated_at: 2026-12-30T23:11:17.073Z
started_at: 2026-12-30T23:11:17.072Z
---
Widen lookahead beyond HYDRATION_AHEAD_PX, hydrate already-held files within a per-frame budget instead of 1 file per 2 rAFs, stop Split intraline from calling renderFileBody twice, fix .diff-file overflow:hidden trapping sticky .diff-file-bar, and measure contain/content-visibility:auto in Chrome and WebKit.
