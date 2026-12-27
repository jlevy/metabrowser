---
type: is
id: is-01marckbnksb1s8c5vtb72gwn1
title: A stale profile of the open contributor is fetched twice at once
kind: bug
status: open
priority: 4
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T05:18:57.202Z
updated_at: 2026-12-27T15:41:44.352Z
---
Found 2026-12-26 against the recorded server only, not the real one: opening a contributor whose profile is stale sends the source's own stale-profile ask and the view's ask at once.
