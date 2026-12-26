---
type: is
id: is-01marckc712ycjk3qfpge4y0ej
title: Give the Git projections' requests a deadline
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T05:18:57.760Z
updated_at: 2026-12-26T05:18:57.760Z
---
Left over from mb-mt16, 2026-12-26. The five Git-backed projections in static/plugin-sdk-views.js still wait without end on a request that is never answered. Their routes run Git, so the bound needs its own measurement on a large repository; GITHUB_SOURCE_REQUEST_TIMEOUT_MS does not apply to them.
