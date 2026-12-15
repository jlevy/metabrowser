---
type: is
id: is-01m9vkfndz96gq1w0gkv6kqmet
title: "D7 (Medium): Cancel queued and in-flight live table updates on Pause; coalesce on Resume"
kind: bug
status: closed
priority: 2
version: 2
labels: []
dependencies: []
parent_id: is-01m9vkf98qyj1ap6f8t641jwrv
review: null
created_at: 2026-12-15T01:01:17.625Z
updated_at: 2026-12-15T02:04:15.295Z
closed_at: 2026-12-15T02:04:15.295Z
close_reason: "Fixed D7: let the table-view.js live scheduler own pause, liveDirty, and liveEpoch commit permission so Pause cancels queued timers and invalidates in-flight live reads while keeping manual refresh independent; verified in table-view-session.js."
resolution: null
duplicate_of: null
---
