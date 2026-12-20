---
type: is
id: is-01ma8vcb6c4vjbrgnjgwkx50k6
title: "Review A A7 (pull request #1134): Handle unborn HEAD (--orphan) scope=all when other branches exist"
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
created_at: 2026-12-20T04:29:25.066Z
updated_at: 2026-12-20T04:46:58.745Z
started_at: 2026-12-20T04:36:47.798Z
closed_at: 2026-12-20T04:46:58.745Z
close_reason: "Fixed in 86bb5e488: routed unborn HEAD scope=all through PulseIndexService when current_history_scope(wants_all=True) has targets and populated commits_all in build_unborn_pulse when other refs exist; verified by test_unborn_orphan_branch_scope_all_and_default_reflect_existing_branches."
resolution: null
duplicate_of: null
---
Medium. src/metabrowser/git/routes.py:354-366, src/metabrowser/git/pulse.py:1759-1822. Unborn HEAD short-circuit reports commits_all=0 alongside active_branches. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
