---
type: is
id: is-01m967mp7arcb2geawh1m0b9ck
title: Populate the live Codex token meter before full catalog discovery
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8yr5wga253svk4kg25p8kj0
hold: null
hold_until: null
created_at: 2026-12-06T17:50:16.296Z
updated_at: 2026-12-06T17:53:28.584Z
started_at: 2026-12-06T17:50:45.213Z
---
Measure first populated token numbers separately from first paint and roster. Read a bounded, authorized set of recent Codex records during catalog discovery and preserve source coverage.

## Notes

At cc3e0fa88, cold Codex run with an empty cache: server banner 2.89 s, first live meter request duration 0.45 s, and browser confirmed figures and history by 5.74 s from launch while the catalog still had zero published session rows. The deterministic route test holds the full discovery pass and requires real observed tokens with partial coverage. Full catalog and pre-browser launch costs tracked separately under mb-50mb.
