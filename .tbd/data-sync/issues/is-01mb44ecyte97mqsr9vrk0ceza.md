---
type: is
id: is-01mb44ecyte97mqsr9vrk0ceza
title: "Phase 1B: Standalone Table UI fixes, live-refresh resilience, rich cells, menus, inspector, and auto-continuing search"
kind: feature
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb44edr2sez17asm2tw2ag0q
  - type: blocks
    target: is-01mb44eevh85fy6p4j6pqgzqt0
  - type: blocks
    target: is-01mb44egxbffxd8gtan4ptecdb
  - type: blocks
    target: is-01mb44ej673ceb2k2d1628w3ef
parent_id: is-01mb44eb3p2wevhdemn5gy8h7r
hold: null
hold_until: null
review: null
created_at: 2026-12-30T18:47:19.257Z
updated_at: 2026-12-30T22:12:16.198Z
started_at: 2026-12-30T18:47:26.239Z
closed_at: 2026-12-30T22:12:16.198Z
close_reason: "Landed in PR #1332 after formal Reviews A (senior), B (correctness), and C (performance), all 24 findings fixed and verified with 22/22 green CI."
resolution: null
duplicate_of: null
---
PR 1 (frontend): Fix withoutFilter clearing via; multi-filter URL/chip range parity + Clear all; field.filterable check on clickable cells; liveFailure for source_busy/snapshot_moved; awaited/cancellable live record refresh preserving last-good copy; generation-keyed LRU cards/schema cache; structured Copy record live-revision fix; right-edge menu clamping + horizontal-scroll close + Columns search/checkbox sync; .table-pinned row highlight fix; fontset-responsive --table-line-height & metric invalidation; enum/boolean filter selectors + valueless-op hiding + contains on dates/lists/unknown; auto-continuing bounded search with live progress & Stop; clickable url/uri cells, typed list chips, SQLite/fSQLite renderJson + child-table header icon/<- Tables/omit 0 B; record Prev/Next, Copy field/record, blob truncation note, body_markdown & field_diagnostics slots, narrow layout, toolbar Copy/Export; Escape/Space/position-link keyboard nav; unified empty states, shared icons, role=alert + Retry.
