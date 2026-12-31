---
type: is
id: is-01mb44edr2sez17asm2tw2ag0q
title: "Phase 2A: Standalone JSONL/NDJSON TableSource adapter with streaming bounds and parity goldens"
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44ejtq1fxt93k09w1y72d2
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
review: null
created_at: 2026-12-30T18:47:20.063Z
updated_at: 2026-12-31T01:15:06.847Z
started_at: 2026-12-30T22:12:17.046Z
closed_at: 2026-12-31T01:15:06.847Z
close_reason: "Merged in PR #1342 (commit 817048f63ae069c83461f815179b510bb3640df2): JSONL/NDJSON TableSource, envelope-wrapped YAML/JSON record-list tables, and structured parser hardening; all 4 Round-1 reviews (A-D) addressed and 25/25 CI checks passed."
resolution: null
duplicate_of: null
---
PR 2: Priority-0 .jsonl/.ndjson TableSource adapter (yielding to specialized event-log adapters), measured bounded streaming parse, column type inference, honest malformed-line reporting, shared Table (v) + Source (s) views, unit tests, parity registry rows, and CLI goldens.
