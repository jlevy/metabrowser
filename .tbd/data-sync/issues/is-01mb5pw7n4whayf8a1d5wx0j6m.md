---
type: is
id: is-01mb5pw7n4whayf8a1d5wx0j6m
title: "PR #1363 C3: Preserve viewport position during liveRefresh() when scrolled into an evicted range"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
review: null
created_at: 2026-12-31T09:28:41.379Z
updated_at: 2026-12-31T21:34:40.469Z
started_at: 2026-12-31T09:28:50.167Z
closed_at: 2026-12-31T21:34:40.469Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
High C3 (6572349020): table-view.js:899-911,1891-1899 refreshReached() and keptPlace() snap back to baseIndex when scrolled into evicted range.
