---
type: is
id: is-01mbbydcrq823t10csdzjgessh
title: Implement two-column Pull Requests Overview panel with stack grouping and PR activity
kind: feature
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-02-main-overview-prs-and-activity-redesign.md
delegate: antigravity-872551ba@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mbbydzjzvcs9ser1n47nbkpc
parent_id: is-01mbbybtqjsmc88fbwnqgv9908
hold: null
hold_until: null
created_at: 2027-01-02T19:35:50.291Z
updated_at: 2027-01-02T19:36:25.629Z
started_at: 2027-01-02T19:36:25.626Z
---
Create repo-pulls-model.js and repo-pulls-panel.js (repo.pulls, order -7, GitHub roots only): side-by-side Open & Active and Recently Closed & Merged columns, native Stack #S plus offline base_ref->head_ref branch-chain stack grouping, readiness/review verdicts, comment tallies, inline latest review/comment activity from github-activity, and companion Recent Reviews & Comments 15rem rail.
