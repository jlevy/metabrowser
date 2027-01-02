---
type: is
id: is-01mbakvm68x6bcacnkjx0213zd
title: Code Analysis perf, breathing-box loading states, vizz refinements, and table footer totals
kind: task
status: in_progress
priority: 1
version: 3
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
hold: null
hold_until: null
created_at: 2027-01-02T07:12:07.879Z
updated_at: 2027-01-02T07:56:50.756Z
started_at: 2027-01-02T07:12:19.359Z
---
Layer 12 on Stack #1375: offload fdu/git parsing off the event loop, collapse harmless cache dirs in partition_clean_subtrees, add narrow /report views and max_symbols_per_file=0 for UI, add compressed RawRepoHistory disk cache and cancel_when_orphaned=True, show breathing boxes instead of premature empty-state copy while loading, eliminate cross-panel rerender loops, port 4 lean vizz refinements, and move code-line totals into a Code by Language tfoot row.

## Notes

Branch feat/ca-vizz-12-perf-loading-and-totals (PR #1474, draft) formally linked as Layer 12 of 12 in GitHub Stack #1375 on top of #1450.
