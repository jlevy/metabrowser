---
type: is
id: is-01mamkmsde9qd1h544vcg64wx6
title: "P3.1: Dual-source pull-commits and pull-commit-comparison backend routes, /pull/<n>/commits routing, urls/counterpart/show_cli, and key M"
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mamkmsyerasr7tw34et1xdyj
parent_id: is-01mamjydsj214xbaa8bb2p3q67
hold: null
hold_until: null
created_at: 2026-12-24T18:05:06.349Z
updated_at: 2026-12-24T23:47:15.418Z
started_at: 2026-12-24T23:19:47.645Z
---

## Notes

Committed P3.1 on stack/issues-p3-1-pr-commits-backend-and-routing: local Git + REST ETag PullCommitList, Model 3 ProviderBlobStore, offline GET pull-commits, single-flight POST pull-commits-refresh, GET pull-commit-comparison admission, /pull/<n>/commits[/<sha>] routing/CLI/counterpart, keymap M, and full lint-check + goldens green.
