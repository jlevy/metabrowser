---
type: is
id: is-01m8mrq0rsy461gknww8s95vxh
title: Recognize Unicode and quoted YAML keys in source highlighting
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
created_at: 2026-11-29T23:02:18.643Z
updated_at: 2026-11-29T23:10:09.972Z
started_at: 2026-11-29T23:05:24.033Z
closed_at: 2026-11-29T23:10:09.971Z
close_reason: Fixed in 6126b3d53. Exact combined head d2a67d619 passed the SDK, live Chrome paint and lifecycle checks.
resolution: null
duplicate_of: null
---
PR #967 Review A1. Use context-aware implicit key rules for Unicode/punctuation and escaped quoted keys, including quoted flow pairs with adjacent values, while preserving plain scalars and URLs.
