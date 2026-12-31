---
type: is
id: is-01mb4r0p2423s9mkfrp8gyeddw
title: "PR #1342 A2, C6, D1: Unify bounded JSONL adapter sniffing, fix line splitting, and cache sniffed adapter"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
review: null
created_at: 2026-12-31T00:29:21.329Z
updated_at: 2026-12-31T01:12:16.315Z
started_at: 2026-12-31T00:29:23.970Z
closed_at: 2026-12-31T01:12:16.315Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review A (A2 High), Review C (C6 Medium), Review D (D1 High). server.py:6186-6219, 6387-6414; unknown_jsonl/source.py:881-891: single bounded 256 KiB byte read for folders & Git pins, io.StringIO line iteration (no U+2028/U+2029 split), bounded LRU cache keyed by (scope, storage_tag, fingerprint), and CR-only line splitting in parse_jsonl_table.
