---
type: is
id: is-01mahwxdr50pcrtc2mjrw8074d
title: Close PullRefreshStamp.outcome to Literal enum and unify GhServerError to github_unavailable
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
review: null
created_at: 2026-12-23T16:49:23.203Z
updated_at: 2026-12-23T17:33:28.992Z
started_at: 2026-12-23T17:09:30.576Z
closed_at: 2026-12-23T17:33:28.992Z
close_reason: Implemented in Phase 1 Layer 1 (stack/err-p1-1-outcome-policy-and-gates)
resolution: null
duplicate_of: null
---
Narrow PullRefreshStamp.outcome (src/metabrowser/builtin_plugins/github/pull_record.py:850) from regex ^[a-z_]{1,40}$ to a closed Literal[...] (RefreshOutcome), keeping lenient admission only when reading historical on-disk stamps. Remap GhServerError (5xx) to "github_unavailable" in pulls.py:1078-1089 (and any other GitHub refresh writer) to match pull_list_refresh.py:679.
