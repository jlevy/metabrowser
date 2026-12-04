---
type: is
id: is-01m91e6gn5fm6ct2sx3z0f44h4
title: Rebase the Agents stack after the CLI release
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47423336736
    title: Conflict verdict with all feature jobs passing
    at: 2026-12-04T21:09:32.793Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47427013465
    title: Rebased Agents hosted verdict
    at: 2026-12-04T21:18:32.768Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
hold: null
hold_until: null
created_at: 2026-12-04T21:08:39.714Z
updated_at: 2026-12-04T21:18:32.769Z
started_at: 2026-12-04T21:09:32.367Z
---
The final exact #1091 hosted run passed all 19 executed jobs, but ci-ok detected a merge conflict against main after #1096. The merge touches docs/design-system.md, the GitHub pull page, and the plugins CLI transcript. Resolve at the owning layers while retaining the formal stack and current working copies.

## Notes

Rebased all ten stack layers in an isolated clone over 8123c583, preserving real native hooks, the release Markdown dependency and diff-table guidance, and inline PR metadata. Astra reviewed the six conflict-resolution patches in the 61-commit range comparison. All ten rebased drafts and their exact guided reviews are published and verified in stack 1064. Default preview confirmed serving e25ed9dd6. Rebased hosted run 47427013465 is in progress.
