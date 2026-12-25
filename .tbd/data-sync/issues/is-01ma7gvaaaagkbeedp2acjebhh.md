---
type: is
id: is-01ma7gvaaaagkbeedp2acjebhh
title: "Phase 2: Shared Conversation, metadata rail, /issue/<n> + /pull/<n> detail parity, cross-links, and CLI/macOS contract"
kind: feature
status: in_progress
priority: 1
version: 17
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
delegate: antigravity-99f81b03@spud10.local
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
  - is-01mapps4hpnyrjcec9e3b0h8w7
  - is-01mapq06txrhh0n81q1k4byqhp
  - is-01mapq07cvpee9sm8szx28jnez
  - is-01mapq07z0c2hc2zp003hqp163
  - is-01mapq08ja5mzfktaytpsf2tfb
  - is-01mapq094jxayav1za17bgpvhh
hold: null
hold_until: null
created_at: 2026-12-19T16:06:06.900Z
updated_at: 2026-12-25T13:42:17.489Z
started_at: 2026-12-24T20:33:30.731Z
---
Implement Phase 5 of plan-2026-12-14-repository-pulse-and-overview.md (superseding mb-9rrc): extract shared builtin_plugins/github/conversation-view.js from pull-page.js, per-issue Model 3 ProviderBlobStore cache (issue-<n>.json + issue_refresh_stamps) and issue-markdown worker, /issue/<n> page and github.com/.../issues/<n> routing, bi-directional #N links across PRs/Issues, and full Overview/Activity/Contributors in-app upgrade.

## Notes

Submitted Formal GitHub Stack #1217 (PRs #1212-#1216) on top of Stack #1205 tip (stack/issues-p1-5-search-pulse-and-updates).
