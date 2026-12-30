---
type: is
id: is-01mb44edr2sez17asm2tw2ag0q
title: "Phase 2A: Standalone JSONL/NDJSON TableSource adapter with streaming bounds and parity goldens"
kind: feature
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
labels: []
dependencies:
  - type: blocks
    target: is-01mb44ejtq1fxt93k09w1y72d2
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
created_at: 2026-12-30T18:47:20.063Z
updated_at: 2026-12-30T18:47:25.269Z
---
PR 2: Priority-0 .jsonl/.ndjson TableSource adapter (yielding to specialized event-log adapters), measured bounded streaming parse, column type inference, honest malformed-line reporting, shared Table (v) + Source (s) views, unit tests, parity registry rows, and CLI goldens.
