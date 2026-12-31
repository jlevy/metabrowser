---
type: is
id: is-01mb521jva3jhabg6gfjsa1yqg
title: "PR #1353 A4: Remove unpinned SQLite 3.51.3 version literal in arch-sqlite.md"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-5b14454c@spud10.local
labels: []
dependencies: []
parent_id: is-01mb51b5d80taf95rc8w6nfa3a
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:24:36.585Z
updated_at: 2026-12-31T03:41:33.271Z
started_at: 2026-12-31T03:26:37.124Z
closed_at: 2026-12-31T03:41:33.271Z
close_reason: "Fixed in commit 45faa0960ed95ca09ab1bd3ee8e9bf7c8bdcc91e on PR #1353; verified locally (make format, make lint-check, 56 pytest tests) and on CI run 52895009223 (ci-ok green)."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1353 Review A (https://github.com/jlevy/metabrowser/pull/1353#pullrequestreview-6569737225). Location: docs/project/architecture/arch-sqlite.md:183-184. Replace restated SQLite 3.51.3 / 3.7.0-3.51.2 version literal with citation to AUTOCHECKPOINT_MIN_LIBRARY in src/metabrowser/cache/local_sqlite.py per AGENTS.md Values live in code.
