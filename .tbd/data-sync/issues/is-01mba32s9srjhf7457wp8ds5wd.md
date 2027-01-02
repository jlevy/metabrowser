---
type: is
id: is-01mba32s9srjhf7457wp8ds5wd
title: "PR #1442 A1: Silent data loss on root block scalars in doc 2+ of multi-document streams"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-20c11f39@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:18:56.693Z
updated_at: 2027-01-02T03:00:21.560Z
started_at: 2027-01-02T02:19:45.532Z
closed_at: 2027-01-02T03:00:21.560Z
close_reason: "Fixed in 742102204: fallback in _load_c_fast when not containers and event.style in ('|', '>'), retiring doc-1-only _ROOT_BLOCK_SCALAR; confirmed by test_multi_document_root_block_scalar_parity."
resolution: null
duplicate_of: null
---
Severity: Blocker. PR #1442 Review A (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587445102). Location: src/metabrowser/frontmatter_yaml.py:578-580, 626, 725-777. Return fallback in _load_c_fast whenever not containers and event.style in ('|', '>'), retiring doc-1-only _ROOT_BLOCK_SCALAR.
