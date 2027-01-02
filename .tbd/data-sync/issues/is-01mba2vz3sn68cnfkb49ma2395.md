---
type: is
id: is-01mba2vz3sn68cnfkb49ma2395
title: "PR #1441 A7: _RECORD_READ_MAX_BYTES=2 MiB risks >24s pure-Python ruamel.yaml parse on dense YAML in /describe"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:15:13.272Z
updated_at: 2027-01-02T03:10:28.598Z
started_at: 2027-01-02T02:15:25.462Z
closed_at: 2027-01-02T03:10:28.598Z
close_reason: "Fixed A7 in 184aac13c: lower _RECORD_READ_MAX_BYTES to 1 MiB matching indexer._DEFAULT_MAX_FILE_BYTES; confirmed by test_bounded_json_grid_preview_escaped_markers_and_large_record_describe"
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/routes.py:59-65,550. Lower pure-Python YAML /describe ceiling to 1 MiB (matching indexer._DEFAULT_MAX_FILE_BYTES) and record dense YAML measurements.
