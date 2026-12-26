---
type: is
id: is-01mamkmsde9qd1h544vcg64wx6
title: "P3.1: Dual-source pull-commits and pull-commit-comparison backend routes, /pull/<n>/commits routing, urls/counterpart/show_cli, and key M"
kind: task
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mamkmsyerasr7tw34et1xdyj
parent_id: is-01mamjydsj214xbaa8bb2p3q67
hold: null
hold_until: null
review: null
created_at: 2026-12-24T18:05:06.349Z
updated_at: 2026-12-26T05:44:56.399Z
started_at: 2026-12-24T23:19:47.645Z
closed_at: 2026-12-26T05:44:56.399Z
close_reason: "Merged to main in Stack #1221 (#1218-#1220, merge commit c6a991c); all three GitHub Issues & PR Parity stacks (#1205, #1217, #1221) landed on main; deferred follow-ups remain open in mb-14z0, mb-03dc, mb-1w9n"
resolution: null
duplicate_of: null
---

## Notes

PR #1218 (Formal Stack #1221, branch stack/issues-p3-1-pr-commits-backend-and-routing, commit 525dac13f): local Git + REST ETag PullCommitList, Model 3 ProviderBlobStore, offline GET pull-commits, single-flight POST pull-commits-refresh, GET pull-commit-comparison admission, /pull/<n>/commits[/<sha>] routing/CLI/counterpart, arch-plugin-github.md route table, versioned-store allowlist, and goldens green.
