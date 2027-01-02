---
type: is
id: is-01mba2wqe4bt67ba8a0hd8ch5c
title: "PR #1441 A9: Align pinned_index.py BOM handling and >64 KiB JSON/YAML pointer extraction"
kind: task
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
created_at: 2027-01-02T02:15:38.174Z
updated_at: 2027-01-02T02:15:44.667Z
started_at: 2027-01-02T02:15:44.645Z
---
Severity: Low (suggestion). PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/pinned_index.py:237-252. Pass window.data directly to offer.has_schema_marker and align >64 KiB JSON/YAML pointer reads with offer._schema_pointer.
