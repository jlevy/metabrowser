---
type: is
id: is-01m8ctxmd2wprhgzwfz2xqh8em
title: Use the core YAML and JSON renderer in collection cells
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8ctvgrty5asxe2xh62gzn8v
hold: null
hold_until: null
review: null
created_at: 2026-11-26T21:06:57.053Z
updated_at: 2026-12-31T06:03:49.066Z
started_at: 2026-11-28T18:02:53.213Z
closed_at: 2026-12-31T06:03:49.066Z
close_reason: "Merged in PR #1352: honest zero-interference SoftSchema discovery, / & authored-order projection, O(1) cross-table refs, /api/plugin/softschema/describe, Collection Overview, Record/Schema views, Pause-safe live refresh, and bounded table LRU; all 4 Round-1 reviews (A-D, 43/43 findings) addressed and 25/25 CI checks passed."
resolution: null
duplicate_of: null
---
Use the shared mount for projected and original cell values with exact source where available. Check relations, the backing file and returning to the same collection row.

## Notes

Current nested collection values reuse the inline structured Tree and record navigation. Add the shared Table, Tree and Source composition for excerpts, with a typed distinction between authored source ranges and normalized or repaired payloads. Prove disposal and return to the existing row with the production JS browserless session.
