---
type: is
id: is-01m8mssza1dnwcqx4fs7t9ezc9
title: Avoid repeated indentation scans in YAML key highlighting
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
created_at: 2026-11-29T23:21:24.028Z
updated_at: 2026-11-29T23:26:04.215Z
started_at: 2026-11-29T23:23:59.890Z
closed_at: 2026-11-29T23:26:04.215Z
close_reason: Fixed in fff6e0753. Scoped contracts, bounded Node/V8 probe, live Chrome and null-root predicate all passed.
resolution: null
duplicate_of: null
---
PR #967 Review B2 (High). Reject impossible key starts before testing entry lookbehinds and verify the exact production matcher on indentation and prose. https://github.com/jlevy/metabrowser/pull/967#pullrequestreview-6105329738
