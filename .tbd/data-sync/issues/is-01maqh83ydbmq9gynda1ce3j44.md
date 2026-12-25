---
type: is
id: is-01maqh83ydbmq9gynda1ce3j44
title: Decide whether the open Contributors tab should ask speculatively
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T21:20:57.293Z
updated_at: 2026-12-25T21:20:57.293Z
---
Found 2026-12-25 by running the real server (fake gh) and Chromium on main b58ec20d4. contributors-view.js sends speculative: true even for the tab in view, so with the hourly speculative share spent its ask is refused with no hold and no notice.
