---
type: is
id: is-01ma8vcc5fr5bvyjbq9wf0mcvy
title: "Review A A9 (pull request #1134): Avoid double ref_state walk in api_git_pulse and preserve git_failed on repo_info_for_refs GitError"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:26.062Z
updated_at: 2026-12-20T04:46:59.478Z
started_at: 2026-12-20T04:36:48.539Z
closed_at: 2026-12-20T04:46:59.478Z
close_reason: "Fixed in 86bb5e488: reused a single owned_ref_state walk in api_git_pulse (falling back to ref_state only if unowned) and returned _git_failure_response on repo_info_for_refs GitError; verified by test_api_git_pulse_single_ref_walk_and_repo_info_for_refs_error_not_masked."
resolution: null
duplicate_of: null
---
Medium. src/metabrowser/git/routes.py:339-350. Calls both ref_state and owned_ref_state; masks GitError as not_a_repo. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
