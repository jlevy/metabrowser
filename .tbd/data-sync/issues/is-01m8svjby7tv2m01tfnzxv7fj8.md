---
type: is
id: is-01m8svjby7tv2m01tfnzxv7fj8
title: Log GitHub stack readiness and pull refresh decisions
kind: bug
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1023
    at: 2026-12-02T22:44:49.070Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-02T23:16:58.346Z
created_at: 2026-12-01T22:28:24.128Z
updated_at: 2026-12-02T23:16:58.346Z
started_at: 2026-12-01T22:28:47.163Z
closed_at: 2026-12-02T23:16:58.346Z
close_reason: null
resolution: null
duplicate_of: null
---
The structured event log reports stack reads and pull-refresh HTTP statuses, but omits whether a stack is idle pending and whether an HTTP 200 refresh did any work. Record bounded semantic fields on existing spans.

## Notes

Existing structured request spans carried status and latency only. New fields record stack state, reason, pending/fetching counts, and pull number, admission mode, and refresh decision. Verified both on the live diagnostics server and with a regression for HTTP 200 not_cached and an idle pending stack. No PR content or new request bodies are logged.
