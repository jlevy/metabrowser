---
type: is
id: is-01maqh83ydbmq9gynda1ce3j44
title: Decide whether the open Contributors tab should ask speculatively
kind: task
status: in_progress
priority: 3
version: 3
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:20:57.293Z
updated_at: 2026-12-25T21:27:16.047Z
started_at: 2026-12-25T21:27:16.047Z
---
Found 2026-12-25 by running the real server (fake gh) and Chromium on main b58ec20d4. contributors-view.js sends speculative: true even for the tab in view, so with the hourly speculative share spent its ask is refused with no hold and no notice.

## Notes

Tentative decision, 2026-12-25, to review: the Contributors tab asks as the reader's own page (not speculative) while it is the tab in view, and only an ask made ahead of the reader is speculative. The hourly speculative share is priced for the Pulls prefetch and walk (gh_budget.py), and a refusal from it carries no hold, so the reader is told nothing. The hourly ceiling and the budget floor still bound the visible ask.
