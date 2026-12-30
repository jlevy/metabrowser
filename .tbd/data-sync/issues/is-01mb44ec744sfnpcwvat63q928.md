---
type: is
id: is-01mb44ec744sfnpcwvat63q928
title: "Phase 1A: Table protocol, memory engine, SQLite/fSQLite/delimited backend fixes, and cache bounds"
kind: bug
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44edr2sez17asm2tw2ag0q
  - type: blocks
    target: is-01mb44eevh85fy6p4j6pqgzqt0
  - type: blocks
    target: is-01mb44efnj30b92e6hdee44hms
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
review: null
created_at: 2026-12-30T18:47:18.499Z
updated_at: 2026-12-30T22:12:16.169Z
started_at: 2026-12-30T18:47:26.229Z
closed_at: 2026-12-30T22:12:16.169Z
close_reason: "Landed in PR #1332 after formal Reviews A (senior), B (correctness), and C (performance), all 24 findings fixed and verified with 22/22 green CI."
resolution: null
duplicate_of: null
---
PR 1 (backend): Add optional generic TableRecord.body_markdown, TableRecord.field_diagnostics, and BackrefCount.table_label to table_source.py; fix empty contains: NULL exclusion, multi-type quick search (q), and per-column sort-index locking outside table.lock in table/memory.py; fix delimited quoted byte-cap drop, total extra cap, and .psv support; fix SQLite LIMIT+1, exact FILTER_SCAN_ROWS boundary, no-text search short-circuit, positional generation_moved, and multi-type search; make fsqlite generation() stat-only without worker RPC; register_root_callback cleanup on PARSE_CACHE, RECORDS_CACHE, _PAYLOAD_CACHE, _PROJECTIONS and add byte bound to structured _PAYLOAD_CACHE.
