---
type: is
id: is-01mapq0679xq2tdn1xc4xjvmja
title: "Address PR #1204 reviews A, C (Quick Search, activity cache token & velocity)"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gv981qj12njsytmqckv4s
review: null
created_at: 2026-12-25T13:42:14.504Z
updated_at: 2026-12-26T05:26:13.980Z
closed_at: 2026-12-26T05:26:13.980Z
close_reason: "Merged to main in Stack #1205 (#1200-#1204, merge commit 5ab513f274173d28dcd39cd5fe971477f7abd64e)"
resolution: null
duplicate_of: null
---

## Notes

PR #1204 (stack/issues-p1-5-search-pulse-and-updates @ 9e62c2d0d). Formal GitHub Reviews A, C published on PR #1204. Fix:
- C1/A4 (Blocker): Include repo_ops('issue_checkpoint') and issues state in _read_catalog_cache_token static_part (activity.py:2735-2960).
- A1/C2 (High): Return has_issues_enabled in GET /api/plugin/github/issues?mode=quick (issue_catalog.py, sidekick.py) so createIssueProvider disabled-issues short-circuit works.
- A2 (High): Include snapshot.issue_rows and issues_overflow_updated_at in _window_validity_bounds (activity.py:1542-1589,3041-3098).
- A5/A6/C3: active_reader fallback to issue_checkpoint; empty-query Quick Search status mentions issues; IssuesUpdateSource closer attribution.
Verify: pytest -q tests/test_github_activity.py tests/test_search_controller.py.
