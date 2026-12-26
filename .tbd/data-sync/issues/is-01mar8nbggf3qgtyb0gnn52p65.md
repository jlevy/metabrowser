---
type: is
id: is-01mar8nbggf3qgtyb0gnn52p65
title: "Phase 2: Single-source make lint/lint-check in devtools/lint.py and deduplicate doc-footer checks"
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-26-retire-changelog-fragments-and-repo-ceremony.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1248
    at: 2026-12-26T13:39:17.878Z
delegate: antigravity-fe959989@spud10.local
labels: []
dependencies: []
parent_id: is-01mar8mw1cnt0ep5kseejw44gn
hold: null
hold_until: null
created_at: 2026-12-26T04:10:08.271Z
updated_at: 2026-12-26T13:39:17.884Z
started_at: 2026-12-26T13:25:19.129Z
---
Single-source the repository invariant check list inside devtools/lint.py so make lint and make lint-check run identical checks. Consolidate the common-doc-guidelines.md footer check into tests/test_docs_discipline.py and keep devtools/public_hygiene.py focused on security/privacy hygiene.
