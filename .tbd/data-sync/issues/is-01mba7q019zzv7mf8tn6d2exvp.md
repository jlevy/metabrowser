---
type: is
id: is-01mba7q019zzv7mf8tn6d2exvp
title: "PR #1441 B1: _save() writes unscanned known_stamps records as files.kind='other', dropping valid records across restarts"
kind: bug
status: in_progress
priority: 0
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-f5ffb02f@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
created_at: 2027-01-02T03:39:53.255Z
updated_at: 2027-01-02T03:40:08.427Z
started_at: 2027-01-02T03:40:08.425Z
---
Severity: Blocker. PR #1441 Review B (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587806403). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:2591-2625, 2396-2399. Never infer files.kind='other' from unscanned known_stamps entries after total_byte_limit, directory_unreadable, file_unreadable, file_too_large, or entry_limit.
