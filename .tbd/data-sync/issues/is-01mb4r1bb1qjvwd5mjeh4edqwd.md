---
type: is
id: is-01mb4r1bb1qjvwd5mjeh4edqwd
title: "PR #1342 B2: Bound _json_length, cap scalar-list inference/conformance, prune wide JSONL dicts, and account nested nodes"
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
created_at: 2026-12-31T00:29:43.136Z
updated_at: 2026-12-31T01:12:16.577Z
started_at: 2026-12-31T00:29:44.658Z
closed_at: 2026-12-31T01:12:16.577Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review B (B2 High). unknown_jsonl/source.py and structured/records.py: cap _json_length, cap scalar-list elements, prune dicts when fields_cut, enforce nested node budget and account nested nodes in parsed_bytes.
