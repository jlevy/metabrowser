---
type: is
id: is-01mapq07z0c2hc2zp003hqp163
title: "Address PR #1214 reviews A, B, C, D + P0 mb-374x (issue page auto-fetch, held, commentMeta, rail)"
kind: task
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gvaaaagkbeedp2acjebhh
review: null
created_at: 2026-12-25T13:42:16.287Z
updated_at: 2026-12-26T05:35:37.244Z
closed_at: 2026-12-26T05:35:37.244Z
close_reason: "Merged to main in Stack #1217 (#1212-#1216, merge commit 68031bf)"
resolution: null
duplicate_of: null
---

## Notes

PR #1214 (stack/issues-p2-3-issue-page-and-pr-detail-parity @ a2b91ed56). Owns USER P0 BLOCKER mb-374x, user mb-ecqn rail width, AND formal GitHub Reviews A, B, C, D on PR #1214. Fix:
- USER P0 mb-374x + A1/C1/A8 (Blocker):
  1) issue-page.js:730-732 askRefresh sends boolean held: opts.held to POST /api/plugin/github/issue-refresh, which issue_route.py:451-456 rejects with HTTP 400 invalid_request ('The refresh could not be started.')! ONLY send held when envelope?.record_revision is a 64-hex string (never boolean).
  2) issue-page.js:684-698 only auto-refreshes on state==='stale', NEVER on state==='absent', causing dead 'This issue has not been fetched yet. [Fetch issue]' screen! Auto-trigger POST issue-refresh immediately on state==='absent' (when reason is not_cached/missing/corrupt/unreadable/incompatible/incompatible_schema, has_issues_enabled!==false, is_pull_request!==true, reason!=='not_github', online, not rate-limited).
  3) Paint known catalog summary (mb.objects/issue-state.js title, state icon, number) on cold open + quiet-period loading skeleton (.github-pull-cold/pendingSection) matching pull-page.js.
  4) Wire visible-first speculative prefetch (POST /api/plugin/github/issues-prefetch) in issues-panel.js & issues-page.js.
  5) Expose refresh() on mountIssuePage view handle.
- User mb-ecqn: Remove .page-reading-column from .github-detail-shell (issue-page.js:888; apply reading measure on inner .github-detail-main) so @container (min-width: 68rem) 15rem right-hand metadata rail expands on wide panes.
- A2/C2 (Blocker): Look up timelineProjection.commentMeta with "comment:<id>" and "review:<id>" keys (issue-page.js:1240, pull-page.js:1140-1153).
- A3 (High): Repaint descriptionCard, timeline cards, and reviewThreads in pull-page.js when POST pull-timeline resolves.
- A4/C3 (High): Parse x-metabrowser-verified ("<by> <iso>") properly on 304 (issue-page.js:654).
- A5 (High): Read last.reset_at in issueRateLimitLifts; add not_cached/schema_mismatch to ABSENT_REASONS; use not_found_or_private in REFRESH_FAILURES.
- A6/C5/D1 (High): Diff/memoize paintBody and paintRail by revision+timeline key so 30s 304 polls never tear down DOM/avatars/rail <details> or leak Mermaid textDiagrams (always dispose replaced diagrams).
- A7/C4 (High): Read item.href (not item.html_url) for cross-repo linkedPrs (issue-page.js:428).
- B1/A9/A10/D2: Validate redirectTo (/pull/<n>) & openRoute (safe internal path); scroll to comment fragment on in-app openRoute too; reuse sharedRenderedTextCache + O(1) comment lookup Map.
Verify: pytest -q tests/test_github_issue_page_session.py tests/test_github_pull_page_session.py tests/test_github_pull_header_chrome.py tests/test_github_pull_timeline_chrome.py.
