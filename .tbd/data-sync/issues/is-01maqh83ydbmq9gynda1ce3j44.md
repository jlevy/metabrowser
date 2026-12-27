---
type: is
id: is-01maqh83ydbmq9gynda1ce3j44
title: Decide whether the open Contributors tab should ask speculatively
kind: task
status: closed
priority: 3
version: 6
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:20:57.293Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-25T21:27:16.047Z
closed_at: 2026-12-26T06:51:32.268Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1237 (05df6ab6b), 2026-12-26.
resolution: null
duplicate_of: null
---
Found 2026-12-25 by running the real server (fake gh) and Chromium on main b58ec20d4. contributors-view.js sends speculative: true even for the tab in view, so with the hourly speculative share spent its ask is refused with no hold and no notice.

## Notes

Tentative decision, 2026-12-25, to review: the Contributors tab asks as the reader's own page (not speculative) while it is the tab in view, and only an ask made ahead of the reader is speculative. The hourly speculative share is priced for the Pulls prefetch and walk (gh_budget.py), and a refusal from it carries no hold, so the reader is told nothing. The hourly ceiling and the budget floor still bound the visible ask.

Done in https://github.com/jlevy/metabrowser/pull/1237, for Overview's top contributors too. The server took any non-speculative single-login request for a reader's click, so a request now says so with selected.
