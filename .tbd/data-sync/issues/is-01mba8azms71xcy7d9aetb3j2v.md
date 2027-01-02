---
type: is
id: is-01mba8azms71xcy7d9aetb3j2v
title: "PR #1442 B2: Gate _block_scalar_before_space_line on | or > in _needs_pure_parser"
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-b363bfc9@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
created_at: 2027-01-02T03:50:48.208Z
updated_at: 2027-01-02T03:51:01.636Z
started_at: 2027-01-02T03:51:01.634Z
---
Review B (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587750387), severity: Low, location: src/metabrowser/frontmatter_yaml.py:567-592. Only invoke _block_scalar_before_space_line when '|' or '>' is present alongside space-only lines, eliminating 4M iterations on space-only lines without block scalars, and add unit test.
