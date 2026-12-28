---
type: is
id: is-01mayptkbqankvckg78675p6ws
title: "Commits nav rows: smart middle/shared-subsequence ref chip compaction (~18 chars)"
kind: task
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
created_at: 2026-12-28T16:13:06.805Z
updated_at: 2026-12-28T16:13:35.646Z
started_at: 2026-12-28T16:13:35.645Z
---
Add a generalized, corpus-aware compact ref-chip label helper (default ~18 chars, never eliding before the first 5 chars) that preferentially elides the most common/shared subsequences across all known ref names (e.g. shared prefixes/middles like claude/ or consolidation/phase1-) and falls back to clean middle elision. Apply it only in space-tight contexts—currently only Commits tab nav column rows (.git-graph-row)—keeping full ref names in tooltips, action menus, copy actions, ARIA labels, and all other surfaces (commit pages, PR/stack headers, Files ref selector, hover cards).
