---
type: is
id: is-01mar8n9mfbgxr2051m5avndd1
title: "Phase 1: Retire changelog.d and apps/macos/changelog.d queues and delete devtools/changelog.py"
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-26-retire-changelog-fragments-and-repo-ceremony.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1247
    at: 2026-12-26T13:39:16.240Z
delegate: antigravity-fe959989@spud10.local
labels: []
dependencies: []
parent_id: is-01mar8mw1cnt0ep5kseejw44gn
hold: null
hold_until: null
created_at: 2026-12-26T04:10:06.350Z
updated_at: 2026-12-26T13:39:16.241Z
started_at: 2026-12-26T13:10:51.955Z
---
Delete changelog.d/, apps/macos/changelog.d/, devtools/changelog.py, and tests/test_changelog.py, and remove fragment-queue plumbing across Makefile, devtools/lint.py, devtools/pre_push.py, devtools/ci_gate.py, devtools/public_hygiene.py, tests/test_docs_discipline.py, apps/macos/scripts/ci-release-check.sh, and related tests.
