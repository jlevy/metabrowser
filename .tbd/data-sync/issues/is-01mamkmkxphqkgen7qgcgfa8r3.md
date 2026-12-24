---
type: is
id: is-01mamkmkxphqkgen7qgcgfa8r3
title: "P1.1: CATALOG_SCHEMA=9 (issues/issues_fts/issue_ops, pulls scalar/index upgrades) and repo_metadata hasIssuesEnabled/issueTypes/milestones"
kind: task
status: in_progress
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mamkmmgbjyyp2z56v8mwqgnq
parent_id: is-01ma7gv981qj12njsytmqckv4s
hold: null
hold_until: null
created_at: 2026-12-24T18:05:00.725Z
updated_at: 2026-12-24T18:19:01.266Z
started_at: 2026-12-24T18:05:55.097Z
---

## Notes

Implemented on branch stack/issues-p1-1-spec-and-catalog-schema: plan spec, shared object-model primitives, repo_metadata hasIssuesEnabled/issueTypes/milestones, CATALOG_SCHEMA=9 with issues/issues_fts/issue_ops and pulls parity columns, in-place upgrades from v1-v8, tests, and updated goldens.
