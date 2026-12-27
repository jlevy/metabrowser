---
type: is
id: is-01mavxb3h8t46680b1phtr9rrq
title: "Contributors non-targetLogin joined explicit refresh leaves refreshing: true on offline abort"
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-27T14:09:15.815Z
updated_at: 2026-12-27T15:41:44.352Z
---
Out-of-scope pre-existing edge case from #1237 noted during PR #1254 Review C: on non-targetLogin github-contributors joined explicit refresh(), an offline abort during the second POST leaves proj.value.refreshing === true.
