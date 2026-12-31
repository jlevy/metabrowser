---
type: is
id: is-01mar8na7se1798fe1ncpzs117
title: "Phase 1: Replace fragment-marker checks in check_app_contract.py with direct previous-tag comparison and CHANGELOG release-section check"
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-26-retire-changelog-fragments-and-repo-ceremony.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1247
    at: 2026-12-26T13:39:16.780Z
delegate: antigravity-fe959989@spud10.local
labels: []
dependencies: []
parent_id: is-01mar8mw1cnt0ep5kseejw44gn
hold: null
hold_until: null
review: null
created_at: 2026-12-26T04:10:06.968Z
updated_at: 2026-12-31T09:58:08.672Z
started_at: 2026-12-26T13:10:52.356Z
closed_at: 2026-12-31T09:58:08.672Z
close_reason: "Merged to main in stack #1249 (PR #1247 + PR #1248, e5e3153) with 25/25 CI and macOS checks green."
resolution: null
duplicate_of: null
---
Remove change_problems, _branch_marks, release_problems, and --against from devtools/check_app_contract.py. Add check-release/version_problems comparing declared_surface() and app-contract.txt directly against the previous v* tag, and wire it with a CHANGELOG.md version-section check into devtools/release_plan.py validate-tag and devtools/release_check.py.
