---
type: is
id: is-01maqh83332axdt6g4awkq96w7
title: A view never asks again for contributor identities after its job failed
kind: bug
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:20:56.419Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-25T21:27:15.480Z
closed_at: 2026-12-26T06:51:31.499Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1237 (05df6ab6b), 2026-12-26.
resolution: null
duplicate_of: null
---
Found 2026-12-25 by running the real server (fake gh) and Chromium on main b58ec20d4. Overview's ask failed (500), the backoff lifted at 60 s, and only a GET followed; identities resolved only on opening Contributors. The view's signature is spent by asking, whatever the answer (contributors-view.js, repo-pulse-panel.js).

## Notes

Changes requested in review, 2026-12-26: createIdentityAsk could ask in a tight loop when a request failed with two views mounted. Being fixed in https://github.com/jlevy/metabrowser/pull/1237, which is a draft until then. A settle handler must judge its own request's outcome, never the shared handle's live state.
