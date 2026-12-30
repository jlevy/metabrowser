---
type: is
id: is-01mb44eevh85fy6p4j6pqgzqt0
title: "Phase 2B: Envelope-wrapped YAML/JSON record-list tables, compact Values sub-tables, and structured parser hardening"
kind: feature
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44ejtq1fxt93k09w1y72d2
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
created_at: 2026-12-30T18:47:21.199Z
updated_at: 2026-12-30T22:12:17.457Z
started_at: 2026-12-30T22:12:17.456Z
---
PR 2: Detect homogeneous mapping arrays nested inside YAML/JSON envelopes, render compact sub-tables with Open-as-table in Values, expose single/multi-list files via RecordListSource.tables() and ?table=<json-pointer>, unify multi-doc YAML behavior across projection_byte_limit, and fix structured/parser.py alias/recursion bounds (mb-1sbb), YAML dates/binary/set/non-finite handling (mb-hs06), and oversized record-list offer (mb-87vw).
