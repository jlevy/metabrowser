---
type: is
id: is-01maqxbz21d8qqcgpkj081j2zc
title: Give a projection's refresh a typed outcome
kind: task
status: open
priority: 4
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T00:52:46.273Z
updated_at: 2026-12-26T00:52:46.273Z
---
handle.refresh() resolves undefined when a run was superseded. createIdentityAsk and activity-view.js both read that; a typed outcome belongs in the projection store.
