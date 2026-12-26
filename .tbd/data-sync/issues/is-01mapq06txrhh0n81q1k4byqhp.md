---
type: is
id: is-01mapq06txrhh0n81q1k4byqhp
title: "Address PR #1212 reviews A, B, C, D (Model 3 records, timelines & golden budget)"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gvaaaagkbeedp2acjebhh
review: null
created_at: 2026-12-25T13:42:15.132Z
updated_at: 2026-12-26T05:35:37.231Z
closed_at: 2026-12-26T05:35:37.231Z
close_reason: "Merged to main in Stack #1217 (#1212-#1216, merge commit 68031bf)"
resolution: null
duplicate_of: null
---

## Notes

PR #1212 (stack/issues-p2-1-records-and-timelines @ 253015635). Formal GitHub Reviews A, B, C, D published on PR #1212. ALSO fixes pre-existing CI failure on #1212 and #1213! Fix:
- A1 (Blocker — CI failure): tests/golden/cli-api-shell.tryscript.md is 2,011 lines (> 2,000-line golden budget in devtools.check_goldens & tests/test_check_goldens.py). Split/trim cleanly ON #1212 so #1212 and #1213 both pass lint + unit (3.13, 3/5)!
- A2 (High): Include schema version + review_threads, closing_issues, comment_meta, description_edited_at, labels/state/title in _discussion_revision (pull_timeline.py).
- A3/C1 (High): Persist explicit enriched: bool on IssueRecord so unenriched records still run _enrich_issue_graphql on 304+304; merge new commenters when issue_reused && !comments_reused (issues.py:550-577).
- A4 (High): Populate PullRequest.reactions from GraphQL/issue endpoint (pulls.py:314 / pull_timeline.py).
- C2 (High): Add expected/observed_at CAS guard to write_issue_record (issue_record.py, issues.py — race audit).
- C3 (High): Set kept.probed_mono in finally on PullDataError + track background probe tasks on scoped set (issue_route.py).
- B1/B2/B3/A5/A6/C4/C5/C6/D1/D2/A7: Strict urlsplit HTTPS validation (issues.py, timeline_events.py); isascii() and isdigit() inside try (issues.py:441); preserve cross-repo LinkedEntityRef/closer external URLs (never local /pull/ or /issue/); skip closingIssuesReferences/reviewThreads on GraphQL page 2 + pass now=; single stamp read + avoid discarded cached_has_issues_enabled; detect pull_request key in REST issue response for redirect even when not in pulls catalog; remove unreachable CAS retry / PR-worded _TOO_MANY.
Verify: pytest -q tests/test_github_issue_record.py tests/test_github_issue_routes.py tests/test_github_pull_timeline.py tests/test_check_goldens.py + devtools/tryscript.sh run tests/golden/cli-api-shell.tryscript.md.
