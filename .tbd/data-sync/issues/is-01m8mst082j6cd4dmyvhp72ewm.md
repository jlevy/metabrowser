---
type: is
id: is-01m8mst082j6cd4dmyvhp72ewm
title: Retry the Chrome theme probe until the document root exists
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
created_at: 2026-11-29T23:21:24.989Z
updated_at: 2026-11-29T23:26:04.233Z
started_at: 2026-11-29T23:24:00.536Z
closed_at: 2026-11-29T23:26:04.233Z
close_reason: Fixed in fff6e0753. Scoped contracts, bounded Node/V8 probe, live Chrome and null-root predicate all passed.
resolution: null
duplicate_of: null
---
PR #967 Review B3 (High). Tolerate a null document element between navigation and first paint. Failing job https://github.com/jlevy/metabrowser/actions/runs/46321730506/job/141531728977.
