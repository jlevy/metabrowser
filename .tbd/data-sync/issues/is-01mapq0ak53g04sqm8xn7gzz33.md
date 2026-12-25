---
type: is
id: is-01mapq0ak53g04sqm8xn7gzz33
title: "Address PR #1219 reviews A, B, C, D (PR commits UI, commit-scoped diff routes, checks state)"
kind: task
status: open
priority: 0
version: 2
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01mamjydsj214xbaa8bb2p3q67
created_at: 2026-12-25T13:42:18.980Z
updated_at: 2026-12-25T13:56:55.616Z
---

## Notes

PR #1219 (stack/issues-p3-2-pr-commits-tab-ui @ 17c8904a9). Formal GitHub Reviews A, B, C, D published on PR #1219. Fix:
- A1 (Blocker): Pass commit-scoped rendered_route and image_route (left=<parent_or_empty>&right=<commit_oid>) to single-commit diff in pull-commits-view.js & pull-page.js.
- A2/C1 (Blocker/High): Match backend 'pass'|'fail'|'pending'|'neutral' for head_checks.state in pull-commits-view.js & github/styles.css.
- A3/C2 (High): Clear wantedCommit=null when switching to Commits list or leaving Commits tab (pull-page.js).
- A4 (High): Wrap .diff-stat-add/.diff-stat-del inside .change-line-stats (pull-commits-view.js).
- C3/C4 (High): Reload commits on model.pull.head change; update detail navBar/summaryCard on envelope refresh even when keepDiff holds diff; sequence fetchCommits vs triggerRefresh with generation token + ETag reset (race audit).
- D1/D2 (High): Hoist Intl.DateTimeFormat and parsed SVG icon to module singletons; skip list grouping in detail mode; reconcile commit list rows in place.
- User mb-ecqn: Align .github-commit-checks-pill & .github-commit-verified-pill to --radius-chrome + --compact-chip-height tokens.
- A5-A9/B1: Remove allChangesLink.cloneNode(true); check PR number before reading wantedCommit from pathname; actionable refresh failure + Retry + 429 handling; include commits in tabCounts; Escape back to commits list; validate commit.href & 40-hex pSha.
