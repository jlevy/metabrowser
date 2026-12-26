---
type: is
id: is-01mar8na7se1798fe1ncpzs117
title: "Phase 1: Replace fragment-marker checks in check_app_contract.py with direct previous-tag comparison and CHANGELOG release-section check"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-26-retire-changelog-fragments-and-repo-ceremony.md
labels: []
dependencies: []
parent_id: is-01mar8mw1cnt0ep5kseejw44gn
created_at: 2026-12-26T04:10:06.968Z
updated_at: 2026-12-26T04:10:06.968Z
---
Remove change_problems, _branch_marks, release_problems, and --against from devtools/check_app_contract.py. Add check-release/version_problems comparing declared_surface() and app-contract.txt directly against the previous v* tag, and wire it with a CHANGELOG.md version-section check into devtools/release_plan.py validate-tag and devtools/release_check.py.
