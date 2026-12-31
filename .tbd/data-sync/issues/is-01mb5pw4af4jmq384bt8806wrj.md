---
type: is
id: is-01mb5pw4af4jmq384bt8806wrj
title: "PR #1363 A2: Replace asyncio.to_thread(in_read.wait) with held_until in test_softschema_sqlite_cache.py"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
review: null
created_at: 2026-12-31T09:28:37.966Z
updated_at: 2026-12-31T21:34:37.789Z
started_at: 2026-12-31T09:28:47.701Z
closed_at: 2026-12-31T21:34:37.789Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
Blocker A2 (review 6572040007): tests/test_softschema_sqlite_cache.py:958 violates tests/test_suite_gates.py.
