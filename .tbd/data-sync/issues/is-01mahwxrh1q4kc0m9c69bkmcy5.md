---
type: is
id: is-01mahwxrh1q4kc0m9c69bkmcy5
title: Wire event-log Details disclosure into source-freshness.js mirror refresh failures and late waits
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
review: null
created_at: 2026-12-23T16:49:34.239Z
updated_at: 2026-12-24T01:26:09.375Z
closed_at: 2026-12-24T01:26:09.375Z
close_reason: "Merged in Phase 2 formal stack #1176 (#1172, #1173, #1174, #1175) -> origin/main 07ba16f"
resolution: null
duplicate_of: null
---
src/metabrowser/static/source-freshness.js already reports source:refresh waits to eventReports, but exposes no Details button on failure or late wait. Wire the shared Details disclosure for parity with Pulls and PR pages.
