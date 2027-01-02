---
type: is
id: is-01mbaphtn2kyh2136zd7xr1rd7
title: "Layer 6: wire-backed [[table_source]], remote [[kind]].container hook verification, and polyglot conformance + measurement suite"
kind: task
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies: []
parent_id: is-01mbaf8tazkq9ty59m9fy7kg4p
review: null
created_at: 2027-01-02T07:59:12.544Z
updated_at: 2027-01-02T18:07:34.532Z
closed_at: 2027-01-02T18:07:34.532Z
close_reason: "Implemented and verified in PR #1481 (Layer 6 of Stack #1482, CI green)."
resolution: null
duplicate_of: null
---
Wire remote [[table_source]] into table_source.py and builtin_plugins/table/routes.py, verify remote [[kind]].container.children data hooks, prove non-Python Node server passes paged-table/stale-cursor/invalid-query/virtual-child/stateful-log conformance fixtures, and run multi-kind workflow-engine integration + measurement test.
