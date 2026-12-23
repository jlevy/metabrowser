---
type: is
id: is-01mahwxrh1q4kc0m9c69bkmcy5
title: Wire event-log Details disclosure into source-freshness.js mirror refresh failures and late waits
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
created_at: 2026-12-23T16:49:34.239Z
updated_at: 2026-12-23T16:49:34.239Z
---
src/metabrowser/static/source-freshness.js already reports source:refresh waits to eventReports, but exposes no Details button on failure or late wait. Wire the shared Details disclosure for parity with Pulls and PR pages.
