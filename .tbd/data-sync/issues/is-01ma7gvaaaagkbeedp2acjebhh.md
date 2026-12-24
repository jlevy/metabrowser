---
type: is
id: is-01ma7gvaaaagkbeedp2acjebhh
title: "Issues Phase 5: Shared Conversation view extraction, /issue/<n> page, and bi-directional #N cross-links"
kind: feature
status: open
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies:
  - type: blocks
    target: is-01mamjydsj214xbaa8bb2p3q67
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
created_at: 2026-12-19T16:06:06.900Z
updated_at: 2026-12-24T17:52:53.553Z
---
Implement Phase 5 of plan-2026-12-14-repository-pulse-and-overview.md (superseding mb-9rrc): extract shared builtin_plugins/github/conversation-view.js from pull-page.js, per-issue Model 3 ProviderBlobStore cache (issue-<n>.json + issue_refresh_stamps) and issue-markdown worker, /issue/<n> page and github.com/.../issues/<n> routing, bi-directional #N links across PRs/Issues, and full Overview/Activity/Contributors in-app upgrade.
