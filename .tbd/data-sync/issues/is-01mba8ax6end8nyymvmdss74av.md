---
type: is
id: is-01mba8ax6end8nyymvmdss74av
title: "PR #1442 B1: Pre-check raw_cost against raw-graph budget before _resolve_plain_scalar_12 in _load_c_fast"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-b363bfc9@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:50:45.709Z
updated_at: 2027-01-02T04:28:54.090Z
started_at: 2027-01-02T03:50:59.388Z
closed_at: 2027-01-02T04:28:54.090Z
close_reason: "Fixed in 0ff22f1d0: pre-check raw_cost against remaining (native) or doc_graph_size/doc_budget (non-native) before _resolve_plain_scalar_12; verified 8 MiB over-budget digit/float/near-int refusal in ~71-74 ms without fallback or regex scanning, A2 keep_last_duplicate parity, and CI."
resolution: null
duplicate_of: null
---
Review B (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587750387), severity: Low, location: src/metabrowser/frontmatter_yaml.py:748-799. Check raw_cost against remaining (native) or doc_graph_size/doc_budget (non-native) before invoking _resolve_plain_scalar_12 so over-budget 8 MiB plain scalars refuse immediately without falling back to pure ruamel or scanning regexes.
