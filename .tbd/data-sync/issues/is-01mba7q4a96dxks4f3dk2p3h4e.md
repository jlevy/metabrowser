---
type: is
id: is-01mba7q4a96dxks4f3dk2p3h4e
title: "PR #1441 B3: Stale records.errors_json and wrong generation when all_schemas_complete flips while snapshot.complete stays False"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-f5ffb02f@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
created_at: 2027-01-02T03:39:57.610Z
updated_at: 2027-01-02T03:40:11.509Z
started_at: 2027-01-02T03:40:11.508Z
---
Severity: High. PR #1441 Review B (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587806403). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:599-610,1945-1968,2682-2691. Check rec.errors/repairs in unchanged_record_paths, rec_key, and SQLite _save() record summary/problems diff.
