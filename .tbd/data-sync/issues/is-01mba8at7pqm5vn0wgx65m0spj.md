---
type: is
id: is-01mba8at7pqm5vn0wgx65m0spj
title: "PR #1442 C1: LibYAML flow-sequence explicit-key (?) bug causes silent data corruption and accepts malformed YAML in JSON-safe loaders"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-b363bfc9@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:50:42.667Z
updated_at: 2027-01-02T04:28:53.155Z
started_at: 2027-01-02T03:50:55.891Z
closed_at: 2027-01-02T04:28:53.155Z
close_reason: "Fixed in 0ff22f1d0: fall back to pure ruamel on empty plain mapping keys (not event.style and not raw) in _load_c_fast; verified across all 12 reproducers and all 4 loaders in tests/test_frontmatter_yaml.py plus 590-case exhaustive 4-char sweep and CI."
resolution: null
duplicate_of: null
---
Review C (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587862672), severity: High, location: src/metabrowser/frontmatter_yaml.py:768-791. Return _FALLBACK on empty plain mapping key (not event.style and not raw) in _load_c_fast and add regression tests across all 4 loaders.
