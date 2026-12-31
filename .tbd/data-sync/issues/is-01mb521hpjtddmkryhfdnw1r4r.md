---
type: is
id: is-01mb521hpjtddmkryhfdnw1r4r
title: "PR #1353 A2: Harden AST boundary gate against sqlite3.dbapi2, _sqlite3, star imports, higher-order connect, and scope leakage"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-5b14454c@spud10.local
labels: []
dependencies: []
parent_id: is-01mb51b5d80taf95rc8w6nfa3a
hold: null
hold_until: null
created_at: 2026-12-31T03:24:35.409Z
updated_at: 2026-12-31T03:26:35.290Z
started_at: 2026-12-31T03:26:35.288Z
---
Severity: Medium. PR #1353 Review A (https://github.com/jlevy/metabrowser/pull/1353#pullrequestreview-6569737225). Location: tests/test_sqlite_pool_boundary.py:67-129. Track sqlite3.dbapi2, _sqlite3, wildcard imports, non-call references to connect, Connection subclasses, per-scope import bindings (including late module imports and no local import leakage), and decorator/default scoping before pushing scope name.
