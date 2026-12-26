---
type: is
id: is-01mar8nbggf3qgtyb0gnn52p65
title: "Phase 2: Single-source make lint/lint-check in devtools/lint.py and deduplicate doc-footer checks"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-26-retire-changelog-fragments-and-repo-ceremony.md
labels: []
dependencies: []
parent_id: is-01mar8mw1cnt0ep5kseejw44gn
created_at: 2026-12-26T04:10:08.271Z
updated_at: 2026-12-26T04:10:08.271Z
---
Single-source the repository invariant check list inside devtools/lint.py so make lint and make lint-check run identical checks. Consolidate the common-doc-guidelines.md footer check into tests/test_docs_discipline.py and keep devtools/public_hygiene.py focused on security/privacy hygiene.
