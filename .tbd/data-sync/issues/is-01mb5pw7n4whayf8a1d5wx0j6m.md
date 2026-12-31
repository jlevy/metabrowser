---
type: is
id: is-01mb5pw7n4whayf8a1d5wx0j6m
title: "PR #1363 C3: Preserve viewport position during liveRefresh() when scrolled into an evicted range"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
created_at: 2026-12-31T09:28:41.379Z
updated_at: 2026-12-31T09:28:50.168Z
started_at: 2026-12-31T09:28:50.167Z
---
High C3 (6572349020): table-view.js:899-911,1891-1899 refreshReached() and keptPlace() snap back to baseIndex when scrolled into evicted range.
