---
type: is
id: is-01mb1rtfx2e9ex8bcmkwmcv012
title: "Phase 0A-3: Render merge commits in non-bold weight in Commits tab"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01mb1n7k8yt2038tye9jscvydz
hold: null
hold_until: null
review: null
created_at: 2026-12-29T20:45:43.713Z
updated_at: 2026-12-30T00:33:47.195Z
started_at: 2026-12-29T20:45:52.170Z
closed_at: 2026-12-30T00:33:47.195Z
close_reason: "Merged in formal GitHub Stack #1300 (PRs #1296, #1297, #1298, #1299 -> main 8a42a7f)"
resolution: null
duplicate_of: null
---
In the Commits navigation tab (git-panel.js / styles.css), merge commits (multiple parents) currently display boldface subjects because titleHtml bolds subjects lacking a conventional-commit prefix. Make merge commit rows default to non-bold weight so substantive underlying commits stand out over merge plumbing (Principle 10), document in docs/design-system.md, and cover with a focused test.
