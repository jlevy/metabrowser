---
type: is
id: is-01ma7gvaaaagkbeedp2acjebhh
title: "Phase 2: Shared Conversation, metadata rail, /issue/<n> + /pull/<n> detail parity, cross-links, and CLI/macOS contract"
kind: feature
status: closed
priority: 1
version: 19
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
review: null
created_at: 2026-12-19T16:06:06.900Z
updated_at: 2026-12-26T05:35:37.262Z
started_at: 2026-12-24T20:33:30.731Z
closed_at: 2026-12-26T05:35:37.261Z
close_reason: "Merged to main in Stack #1217 (#1212-#1216, merge commit 68031bf)"
resolution: null
duplicate_of: null
---
Implement Phase 5 of plan-2026-12-14-repository-pulse-and-overview.md (superseding mb-9rrc): extract shared builtin_plugins/github/conversation-view.js from pull-page.js, per-issue Model 3 ProviderBlobStore cache (issue-<n>.json + issue_refresh_stamps) and issue-markdown worker, /issue/<n> page and github.com/.../issues/<n> routing, bi-directional #N links across PRs/Issues, and full Overview/Activity/Contributors in-app upgrade.

## Notes

Stack #1217 (Phase 2: PRs #1212-#1216), stacked on Stack #1205. All 16 formal GitHub reviews published.
- #1212 (253015635): Reviews A-D + CI golden 2,000-line budget fix (cli-api-shell.tryscript.md) open -> mb-20v3.
- #1213 (5ee3ae545): Reviews A-D + user mb-ecqn pill/rail CSS open -> mb-hph3.
- #1214 (a2b91ed56): Reviews A-D + USER P0 mb-374x (auto-fetch on absent + fix boolean held 400 + visible-first prefetch) + user mb-ecqn rail container width open -> mb-ckn0.
- #1215 (fba743b16): Reviews A-B (O(N) CommonMark autolinker) open -> mb-8zx6.
- #1216 (2bdef451b): Reviews A-B open -> mb-nk6p.
