---
type: is
id: is-01mb4r1a50bag88myrv8en2cyv
title: "PR #1342 B1, B4: Guard huge non-decimal ints across YAML/JSONC/table/records and cap _pretty_yaml node count"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
created_at: 2026-12-31T00:29:41.919Z
updated_at: 2026-12-31T00:29:42.971Z
started_at: 2026-12-31T00:29:42.970Z
---
Review B (B1 High, B4 High, https://github.com/jlevy/metabrowser/pull/1342#pullrequestreview-6567822440). frontmatter_yaml.py:545-551, structured/parser.py:435-447, structured/records.py, structured/nodes_route.py, table_source.py:489-495.
