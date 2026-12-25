---
type: is
id: is-01mapqtydt0ww45y1k5ya5t021
title: "Prune deleted or transferred GitHub issues from issues and issues_fts on completed sweeps (PR #1201 C6)"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gv981qj12njsytmqckv4s
created_at: 2026-12-25T13:56:51.257Z
updated_at: 2026-12-25T13:56:51.257Z
---
Deferred from PR #1201 Review C (C6). Unlike PRs, GitHub issues can be deleted or transferred out of a repository. Currently issue_catalog.py only upserts via INSERT ... ON CONFLICT DO UPDATE, so deleted/transferred issues remain in issues/issues_fts and cached[state] can exceed totals[state]. Reconcile unseen issue numbers on completed uncapped full sweeps (e.g. via seen_epoch tracking or sweep reconciliation when cached[state] > totals[state]) and prune from both issues and issues_fts.
