---
type: is
id: is-01mba2tc3z0tky31a6xpwp8h9g
title: "PR #1441 A3: Schemas-first recovery skips schema when total_byte_limit triggers on that schema"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:14:21.023Z
updated_at: 2027-01-02T03:10:26.953Z
started_at: 2027-01-02T02:14:36.247Z
closed_at: 2027-01-02T03:10:26.953Z
close_reason: "Fixed A3 in 184aac13c: include total_byte_limit schema paths in missed_schemas and carry budget error to first unread file; confirmed by test_schemas_first_recovers_when_total_byte_limit_triggers_directly_on_schema"
resolution: null
duplicate_of: null
---
Severity: High. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:743-750. Exclude total_byte_limit from problem_paths when computing missed_schemas and carry total_byte_limit onto the first unread non-schema file.
