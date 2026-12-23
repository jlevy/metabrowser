---
type: is
id: is-01mahwxdr50pcrtc2mjrw8074d
title: Close PullRefreshStamp.outcome to Literal enum and unify GhServerError to github_unavailable
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
created_at: 2026-12-23T16:49:23.203Z
updated_at: 2026-12-23T16:49:23.203Z
---
Narrow PullRefreshStamp.outcome (src/metabrowser/builtin_plugins/github/pull_record.py:850) from regex ^[a-z_]{1,40}$ to a closed Literal[...] (RefreshOutcome), keeping lenient admission only when reading historical on-disk stamps. Remap GhServerError (5xx) to "github_unavailable" in pulls.py:1078-1089 (and any other GitHub refresh writer) to match pull_list_refresh.py:679.
