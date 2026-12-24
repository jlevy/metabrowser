---
type: is
id: is-01mah8ggtjfnjwm7xhtakrx6ng
title: Rich per-commit stacked bars (add/del/merge) with PR and PR-stack hierarchy grouping
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
hold: null
hold_until: null
review: null
created_at: 2026-12-23T10:52:48.848Z
updated_at: 2026-12-24T21:53:06.365Z
started_at: 2026-12-23T19:32:49.211Z
closed_at: 2026-12-24T21:53:06.365Z
close_reason: "Merged to main via Formal Stack #1147 PR #1164 (b0ace4b63)"
resolution: null
duplicate_of: null
---
Upgrade pulse-timeline-chart.js commit timelines from flat blue bars to high-information stacked visualizations: (1) measurement gate first benchmarking git log --no-renames --numstat across small, medium (jlevy/metabrowser), and 50k-commit fixtures to set PULSE_COMMIT_BARS_MAX_COMMITS in settings.py; (2) add merge_commit_sha to PullListRow (pull_catalog.py/pull_list.py at 0 extra API calls) and reuse cached ProviderBlobStore repo_stacks (pull_stacks.py); (3) add bounded single-flight per-commit churn route and render stacked per-commit segments showing green additions (--status-success), red deletions (--status-error), and distinct design-system purple merge bars (--chart-series-merge promoted in styles.css matching --github-pull-merged hue 296) with outlier-safe scaling; (4) draw quiet hierarchical PR (#N) and PR-stack (Stack #S) grouping brackets where cached; (5) degrade cleanly to bucketed totals over cap/shallow/1y/all/timeout.
