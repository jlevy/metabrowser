---
type: is
id: is-01maqgt236rhgpvb6xy0brn2pf
title: Scope pull_files_route._FILE_JOBS per RefreshCoordinator via WeakKeyDictionary (sibling of pull_commits_route C2)
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01mamjydsj214xbaa8bb2p3q67
created_at: 2026-12-25T21:13:16.645Z
updated_at: 2026-12-25T21:13:16.645Z
---
Follow-up from post-race sibling audit on PR #1218 (docs/dev-workflow.md#after-fixing-a-race-bug): pull_commits_route.py switched _COMMIT_JOBS to WeakKeyDictionary[RefreshCoordinator, set[str]], while sibling pull_files_route.py still uses a module-global set[str].
