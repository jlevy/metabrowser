---
type: is
id: is-01mb9533qkjmzwk62e3wsevpms
title: Fix WAL ledger usage_facts query hitting DEFAULT_READ_OPCODES (100k) and silently returning 0 responses
kind: bug
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1413
    at: 2027-01-01T19:48:08.621Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
hold: null
hold_until: null
created_at: 2027-01-01T17:34:50.097Z
updated_at: 2027-01-01T19:48:08.622Z
started_at: 2027-01-01T17:38:42.915Z
---
Measured on ~/.gemini/antigravity (99,917 usage_facts rows, 9,219 in last 24h): ledger.py:query_usage_facts_for_sources runs LEFT JOIN turn_models + ORDER BY f.response_id ASC, f.at ASC (USE TEMP B-TREE FOR ORDER BY), exceeding local_sqlite.py DEFAULT_READ_OPCODES=100_000 and raising sqlite3.OperationalError: interrupted, which ledger.py:1303 silently swallows and returns [] (0 responses on 24h/7d/30d/90d/all even after 160/160 files complete). Fix: drop unnecessary SQL ORDER BY, skip LEFT JOIN turn_models when non-Codex/empty, add composite (source_id, at) index, expose read_opcodes on PluginSqliteStore.read() with a measured chunk/rollup budget, and never silently swallow SQLITE_INTERRUPT as 0 responses.
