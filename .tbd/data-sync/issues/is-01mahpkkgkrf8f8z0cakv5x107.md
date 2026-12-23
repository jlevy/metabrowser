---
type: is
id: is-01mahpkkgkrf8f8z0cakv5x107
title: Fix timing flake in test_github_contributors.py:1796 (_wait_for_settle races targeted login job)
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
hold: null
hold_until: null
review: null
created_at: 2026-12-23T14:59:09.970Z
updated_at: 2026-12-23T21:30:33.862Z
started_at: 2026-12-23T18:14:59.105Z
closed_at: 2026-12-23T21:30:33.862Z
close_reason: "Merged PR #1152"
resolution: null
duplicate_of: null
---
Observed in CI run 51347466255 (job 158634352115, unit 3.13 shard 3/4) on unrelated docs-only PR #1148: tests/test_github_contributors.py:1796 failed 'assert "maintainer" in settled["profiles"]' because _wait_for_settle(client) can return after batch_1 finishes while the separate targeted login job (contributors:login:maintainer) is still in flight or committing. Ensure _wait_for_settle waits until all expected logins/jobs settle.
