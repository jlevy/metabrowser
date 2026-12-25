---
type: is
id: is-01maqh83332axdt6g4awkq96w7
title: A view never asks again for contributor identities after its job failed
kind: bug
status: in_progress
priority: 2
version: 2
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:20:56.419Z
updated_at: 2026-12-25T21:27:15.480Z
started_at: 2026-12-25T21:27:15.480Z
---
Found 2026-12-25 by running the real server (fake gh) and Chromium on main b58ec20d4. Overview's ask failed (500), the backoff lifted at 60 s, and only a GET followed; identities resolved only on opening Contributors. The view's signature is spent by asking, whatever the answer (contributors-view.js, repo-pulse-panel.js).
