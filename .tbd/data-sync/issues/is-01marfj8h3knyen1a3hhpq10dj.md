---
type: is
id: is-01marfj8h3knyen1a3hhpq10dj
title: Closing a pooled database beside its other users can corrupt it while another process writes
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
review: null
created_at: 2026-12-26T06:10:46.946Z
updated_at: 2026-12-27T16:05:44.636Z
started_at: 2026-12-26T06:40:50.705Z
closed_at: 2026-12-27T16:05:44.636Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Found 2026-12-26 while fixing mb-4esl; on main too. When LocalSqlitePool closes a database's connections while other threads use it, _slot_for replaces the slot at once, so a cold read, a file copy, or a writer's first open can meet connections of the old slot that are still open. Closing any descriptor of a file drops every POSIX lock the process holds on it, SQLite's own included. Evidence: a mixed stress at the pool level, with a plain SQLite process as the other writer, answered 'database disk image is malformed' to 14,201 of 19,528 actions in 20 s, on both main and work/cache-tidy; without the closes, or without the other process, nothing is damaged. Not yet reproduced with two servers. Closers: close_prefix in the pull record's clear (Reset saved data), the softschema indexer's stop, ensure_initialized, initialize_from, replace_database, shutdown. Candidate: put a writer's first open and the closing of a slot's connections under the per-key turn, and do not replace a slot until its connections are closed; a thread that uses the database inside its own use of the slot being closed must not deadlock.

## Notes

2026-12-26: design in local commit 9091bcd5a (work/pool-close): one slot for a database until its connections are closed, the per-database turn as the exclusion for every look and for opening and closing the pool's connections, every wait bounded. Being moved onto the cache-tidy branch as work/pool-close-2 and finished: two-server reproduction, stress before and after, recovery of an already damaged store. Until merged, avoid Reset saved data while a second server has the same repository open.
