---
type: is
id: is-01ma87ayxmcedqwvz4dzxhcp97
title: "PR #1130 A3: Fix UTC timestamp parsing, formatting range guards, and ASCII digit regex"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-b5b5500d@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87afha714qvzse5xzwx9yf
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:39:08.211Z
updated_at: 2026-12-19T22:47:15.589Z
started_at: 2026-12-19T22:39:55.103Z
closed_at: 2026-12-19T22:47:15.589Z
close_reason: "Fixed in 23f52e94a: cross-platform format_utc_timestamp check in parse_utc_timestamp, range error wrapping in format_utc_timestamp, and ASCII [0-9] regex; confirmed by test_objects_common.py."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: src/metabrowser/objects/common.py:76,84-120. Replace platform-dependent strftime('%Y') check with format_utc_timestamp(parsed), catch OverflowError/OSError/ValueError in format_utc_timestamp instead of dead year check, and use [0-9] instead of \d in _UTC_TIMESTAMP_PATTERN.
