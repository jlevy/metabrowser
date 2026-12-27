---
type: is
id: is-01mapqm1sq5k34ktgfvbg0setr
title: "Phase 2A: Unified GET /api/health, JSONL schema, Cloud Status icon with MenuMeters chart, and embedded event-log minibrowser popover"
kind: feature
status: closed
priority: 1
version: 9
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1242
    at: 2026-12-26T10:40:08.064Z
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01maqc3xqrwqtj14xqc006tezw
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-25T13:53:05.334Z
updated_at: 2026-12-27T12:45:08.658Z
started_at: 2026-12-25T21:58:19.200Z
closed_at: 2026-12-27T12:45:08.658Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Build the systematic Cloud Status control beside #nav-refresh (Lucide cloud/cloud-off in shell_glyphs.py + icon-catalog.yaml, WCAG-verified OKLCH status tokens, MenuMeters-style 12-16 micro-bar real-time activity meter fed by zero-disk-I/O 30 s ActivityMeter ring buffer on GET /api/health, body-portaled dismissible scrollable popover network-status-panel). Publish event-log-record-v1.schema.yaml + connectivity kind + req_bytes/git bytes + quiet_request exclusions. Add GET /api/event-log/view/{timeline,slowest,kinds,errors} so the popover lazily mounts Metabrowser's own builtin_plugins/event_log views as an embedded minibrowser (0 eager startup bytes) plus GitHub API telemetry and Open full logs handoff. Register parity rows, shell.health-status, and Chrome E2E verification.

## Notes

Implemented on branch oo-04-health-and-cloud-popover -> PR #1242 (Stack #1245, layer 5/7). CI (ci-ok) green and guided-review verified ready; awaiting human review and merge.
