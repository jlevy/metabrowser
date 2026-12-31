---
type: is
id: is-01mb52cpf2ngsywbmerexkey9q
title: Run full verification (make verify, make macos-test) and prepare PR handoff
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-macos-first-run-and-settings-redesign.md
delegate: antigravity-cd325596@spud10.local
labels: []
dependencies: []
parent_id: is-01mb52az80g54agqevddjvm2bq
hold: null
hold_until: null
created_at: 2026-12-31T03:30:40.735Z
updated_at: 2026-12-31T04:15:33.095Z
started_at: 2026-12-31T04:15:33.091Z
---
Run make format, make verify, and METABROWSER_SHELL_TEST_METAB=... make macos-test, verify all goldens/pins/docs/icon-catalog/app-contract checks pass, close child beads, sync tbd, and open/watch PR to green CI.
