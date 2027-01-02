---
type: is
id: is-01mbaph051qt0bd3g2d4y05yf4
title: "Decision: require separate explicit approval for linked worktrees with modified backend or .venv"
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels:
  - decision
  - tentative-decision
dependencies: []
parent_id: is-01mbaf78h4wzpzbhjtthx91j82
review: pending
review_changed_at: 2027-01-02T07:58:47.572Z
created_at: 2027-01-02T07:58:45.404Z
updated_at: 2027-01-02T07:58:47.572Z
---
Options: (A) linked worktrees inherit primary checkout approved exec_cwd and launch_digest unchanged, and require separate explicit approval when a linked worktree wants to run its own modified .venv or .metabrowser/backends.toml; (B) inherit approval across modified worktrees.

## Notes

Tentative decision (Option A): inherit primary checkout exec_cwd and launch_digest strictly; require separate explicit approval whenever a linked worktree wants to execute its own modified environment or backend manifest (Review A1).
