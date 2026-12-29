---
type: is
id: is-01mb1gn2mn1b2qdpqa5tsvwrr4
title: "Fix test race in test_github_issues_offline.py: issues-refresh can vouch for issue before automatic issue-refresh runs"
kind: bug
status: in_progress
priority: 1
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-12-29T18:22:57.683Z
updated_at: 2026-12-29T18:23:11.014Z
started_at: 2026-12-29T18:23:11.012Z
---
main CI run 52581702186 (unit 3.14t 1/2, job 162700280202) failed at tests/test_github_issues_offline.py:151 (test_work_offline_what_is_saved_keeps_its_last_refresh) with AssertionError: assert 'not_due' == 'started'. After stand.work_offline(False), line 150 starts an async issues-refresh job before line 151 calls automatic issue-refresh (retry=False). When issues-refresh commits the refreshed catalog (catalog.fetched_at = now with unchanged row.updated_at) before issue-refresh reads issue_catalog_member, issue_record_freshness returns verdict='current' (verified_by='catalog'), so issue_route.start_issue_refresh skips the overdue full read, probes unchanged, and returns 'not_due'. Fix by asking issue-refresh before issues-refresh (refresh_issue never mutates issue_checkpoint/issue_refresh_stamps) and draining both jobs with stand.says() before teardown.
