---
type: is
id: is-01mb4r1ebpeszkk764mbb6mehs
title: "PR #1342 B5: Guard Object.prototype column collisions in table-model.js and table-view.js"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
created_at: 2026-12-31T00:29:46.229Z
updated_at: 2026-12-31T00:29:47.512Z
started_at: 2026-12-31T00:29:47.511Z
---
Review B (B5 Medium). builtin_plugins/table/table-model.js and table-view.js: use Object.hasOwn / Object.create(null) for cells, widths, known, and JSON exports.
