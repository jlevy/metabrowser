---
type: is
id: is-01m9vkfher4wk640terav1w8c8
title: "D4 (High): Guard pull-files-tree refresh POST 202 ack against overwriting newer GET snapshots"
kind: bug
status: closed
priority: 1
version: 2
labels: []
dependencies: []
parent_id: is-01m9vkf98qyj1ap6f8t641jwrv
review: null
created_at: 2026-12-15T01:01:13.549Z
updated_at: 2026-12-15T02:04:12.827Z
closed_at: 2026-12-15T02:04:12.827Z
close_reason: "Fixed D4: added monotonic per-visit readRevision in pull-files-tree.js so delayed POST 202 acknowledgments cannot erase newer GET snapshots or read errors; verified in github-pull-files-tree-session.js."
resolution: null
duplicate_of: null
---
