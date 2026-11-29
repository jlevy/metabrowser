---
type: is
id: is-01m8mssxq3msc0259q1yc0rvjx
title: Recognize YAML flow keys after comments and node properties
kind: bug
status: closed
priority: 2
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8mq2vcfzvkagknfahh27qps
hold: null
hold_until: null
created_at: 2026-11-29T23:21:22.402Z
updated_at: 2026-11-29T23:26:04.201Z
started_at: 2026-11-29T23:23:59.352Z
closed_at: 2026-11-29T23:26:04.200Z
close_reason: Fixed in fff6e0753. Scoped contracts, bounded Node/V8 probe, live Chrome and null-root predicate all passed.
resolution: null
duplicate_of: null
---
PR #967 Review B1 (Medium). Keep the original flow key behavior across YAML comments, anchors and tags while retaining compact quoted keys and plain scalar classification. https://github.com/jlevy/metabrowser/pull/967#pullrequestreview-6105329738
