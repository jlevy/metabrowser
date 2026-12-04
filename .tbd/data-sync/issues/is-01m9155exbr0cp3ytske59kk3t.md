---
type: is
id: is-01m9155exbr0cp3ytske59kk3t
title: Default the configurable file inventory budget to one million
kind: task
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1080
    at: 2026-12-04T18:35:31.086Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m915x93mjgqbnjqkmpgchcer
parent_id: is-01m0k5xha8rmnc747e64g6a5wa
child_order_hints:
  - is-01m9166z0w6b32cp7sjgxjxcra
hold: null
hold_until: null
review: null
created_at: 2026-12-04T18:30:47.978Z
updated_at: 2026-12-04T19:15:13.587Z
started_at: 2026-12-04T18:30:49.219Z
closed_at: 2026-12-04T19:15:13.585Z
close_reason: "Both layers of formal stack #1084 merged as 280ed1419 after pinned tbd reviews and green exact CI. The configurable 1,000,000 default, settings docs/goldens, and concise effective-limit warning are on main."
resolution: null
duplicate_of: null
---
Set the shared built-in inventory_max_files default to 1,000,000 for new folder inventories, Git revisions, and walks. Keep private operator overrides, reset semantics, and observable partial coverage. Update user docs and golden CLI and route evidence. The broader large-tree performance and truncation design remains tracked on the parent.

## Notes

Default 1,000,000 in existing inventory_max_files setting. CLI smoke verified clean default with no config created, 500,000 and 1,500,000 overrides, and reset to default. README and Files reference updated, 68 focused tests and 112 commands across all 11 changed Markdown goldens passed. No change to stored custom overrides or how partial coverage is reported. No full million-file performance benchmark was run for this setting change.
