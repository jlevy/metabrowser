---
type: is
id: is-01ma8wpzfj452eajahjxdg8623
title: "PR #1135 A8: Add HTTP-level test verifying retry=True uses readers_own budget"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-c7077750@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8wpedymmp1sewnsmmc5cz7
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:52:42.097Z
updated_at: 2026-12-20T05:00:53.271Z
started_at: 2026-12-20T04:54:35.625Z
closed_at: 2026-12-20T05:00:53.271Z
close_reason: "Fixed in c213596b3: added HTTP route test verifying POST /api/plugin/github/repo-metadata-refresh with retry=true runs inside gh_budget.readers_own() with 0 automatic points spent; verified by test_post_refresh_retry_runs_inside_readers_own_budget"
resolution: null
duplicate_of: null
---
Severity: Low. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: tests/test_github_repo_metadata.py:480-507, src/metabrowser/builtin_plugins/github/sidekick.py:1409-1410. Add HTTP route test posting retry=True and asserting 0 automatic points spent.
