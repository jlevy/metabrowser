---
type: is
id: is-01mbabew1wzj3tps5ghm8jsa8y
title: "PR #1441 C4: Tighten tampered meta.complete, files.size, and schemas.path validation in CollectionIndex._load()"
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-d62e9e78@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
created_at: 2027-01-02T04:45:21.338Z
updated_at: 2027-01-02T04:45:24.413Z
started_at: 2027-01-02T04:45:24.413Z
---
Security Review C (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6588087358), Low. Location: src/metabrowser/builtin_plugins/softschema/indexer.py:2215-2218, 2239-2245, 2415-2422. Require complete_int in (0, 1), size >= 0, and is_schema_filename(s_path) and not pointer_enters_denied_dir(s_path.split('/')).
