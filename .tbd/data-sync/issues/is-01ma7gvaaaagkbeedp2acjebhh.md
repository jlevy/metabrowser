---
type: is
id: is-01ma7gvaaaagkbeedp2acjebhh
title: "Phase 2: Shared Conversation, metadata rail, /issue/<n> + /pull/<n> detail parity, cross-links, and CLI/macOS contract"
kind: feature
status: open
priority: 1
version: 9
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies:
  - type: blocks
    target: is-01mamjydsj214xbaa8bb2p3q67
parent_id: is-01mamkmd3m7wsbmp0zwep1gmgx
child_order_hints:
  - is-01mamkmpq95hx5mrmtxwjthwcr
  - is-01mamkmq8whfxdsqn0n3ezrdfn
  - is-01mamkmqsrpawwy9ym6f3rkkz3
  - is-01mamkmrav57rfdeegnkgf6xjq
  - is-01mamkmrvsbhen1xq4rchcpren
created_at: 2026-12-19T16:06:06.900Z
updated_at: 2026-12-24T18:05:05.784Z
---
Implement Phase 5 of plan-2026-12-14-repository-pulse-and-overview.md (superseding mb-9rrc): extract shared builtin_plugins/github/conversation-view.js from pull-page.js, per-issue Model 3 ProviderBlobStore cache (issue-<n>.json + issue_refresh_stamps) and issue-markdown worker, /issue/<n> page and github.com/.../issues/<n> routing, bi-directional #N links across PRs/Issues, and full Overview/Activity/Contributors in-app upgrade.
