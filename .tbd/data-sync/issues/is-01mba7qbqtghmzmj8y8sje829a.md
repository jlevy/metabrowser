---
type: is
id: is-01mba7qbqtghmzmj8y8sje829a
title: "PR #1441 B7: _LocalReader._discover_explicit_schemas() re-reads and double-counts _prefetched_bytes for >SNIFF_BYTES already-prefetched files"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-f5ffb02f@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:40:05.239Z
updated_at: 2027-01-02T04:20:17.701Z
started_at: 2027-01-02T03:40:16.793Z
closed_at: 2027-01-02T04:20:17.701Z
close_reason: "Fixed in 95495510d: reused complete >SNIFF_BYTES prefetched bytes and centralized _store_prefetch(); confirmed by test_discover_explicit_schemas_reuses_prefetched_large_file_without_double_counting"
resolution: null
duplicate_of: null
---
Severity: Low. PR #1441 Review B (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587806403). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:1173-1205. Reuse complete prefetched entries when len(prefix) == status.st_size and maintain exact _prefetched_bytes accounting.
