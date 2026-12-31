---
type: is
id: is-01mb4r1k2wr7n89z1znjsgesyg
title: "PR #1342 C7: Prevent bool/int equality aliasing on eq/ne filters while preserving sort order"
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
created_at: 2026-12-31T00:29:51.067Z
updated_at: 2026-12-31T00:29:52.016Z
started_at: 2026-12-31T00:29:52.015Z
---
Review C (C7 Low). builtin_plugins/table/memory.py:_filter_test (shared by unknown_jsonl and records.py).
