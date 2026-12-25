---
type: is
id: is-01mapq0679xq2tdn1xc4xjvmja
title: "Address PR #1204 reviews A, C (Quick Search, activity cache token & velocity)"
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gv981qj12njsytmqckv4s
created_at: 2026-12-25T13:42:14.504Z
updated_at: 2026-12-25T13:56:52.868Z
---

## Notes

PR #1204 (stack/issues-p1-5-search-pulse-and-updates @ 9e62c2d0d). Formal GitHub Reviews A, C published on PR #1204. Fix:
- C1/A4 (Blocker): Include repo_ops('issue_checkpoint') and issues state in _read_catalog_cache_token static_part (activity.py:2735-2960).
- A1/C2 (High): Return has_issues_enabled in GET /api/plugin/github/issues?mode=quick (issue_catalog.py, sidekick.py) so createIssueProvider disabled-issues short-circuit works.
- A2 (High): Include snapshot.issue_rows and issues_overflow_updated_at in _window_validity_bounds (activity.py:1542-1589,3041-3098).
- A5/A6/C3: active_reader fallback to issue_checkpoint; empty-query Quick Search status mentions issues; IssuesUpdateSource closer attribution.
Verify: pytest -q tests/test_github_activity.py tests/test_search_controller.py.
