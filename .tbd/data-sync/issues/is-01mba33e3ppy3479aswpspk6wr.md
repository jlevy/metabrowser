---
type: is
id: is-01mba33e3ppy3479aswpspk6wr
title: "PR #1442 A5: Add drift-pin test comparing YAML 1.2 scalar regexes against ruamel.yaml.resolver"
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-20c11f39@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:19:18.004Z
updated_at: 2027-01-02T03:00:24.270Z
started_at: 2027-01-02T02:20:00.200Z
closed_at: 2027-01-02T03:00:24.270Z
close_reason: "Fixed in 742102204: added test_yaml_12_resolver_patterns_match_ruamel_implicit_resolvers pinning scalar tables and regexes against ruamel.yaml.resolver.implicit_resolvers for (1, 2)."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1442 Review A (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587445102). Location: src/metabrowser/frontmatter_yaml.py:598-617, tests/test_frontmatter_yaml.py. Pin _RUAMEL_INT_12, _RUAMEL_FLOAT_12, _RUAMEL_TIMESTAMP_12, _PLAIN_LITERALS, _FALLBACK_PLAIN_SCALARS against ruamel.yaml.resolver.implicit_resolvers for (1, 2).
