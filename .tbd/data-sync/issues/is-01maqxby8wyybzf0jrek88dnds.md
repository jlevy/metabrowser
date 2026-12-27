---
type: is
id: is-01maqxby8wyybzf0jrek88dnds
title: Header, Activity and Releases do not ask again after a refresh that started and then failed
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T00:52:45.468Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T01:07:50.985Z
closed_at: 2026-12-26T12:05:40.924Z
close_reason: Merged in https://github.com/jlevy/metabrowser/pull/1239
resolution: null
duplicate_of: null
---
Sibling of mb-fonb, found 2026-12-25 while fixing it. The repo-metadata, activity and releases sources, and the contributors source's own stale-profile ask, set autoRefreshAttempted when they POST and free it only when that POST's own answer names a hold. A job that starts and then fails gets a GET when its backoff lifts and no new ask. Reproduced with the production store against a recorded server, not yet in a browser (the backoffs are 180 s and 300 s). Fix: key the latch on the hold the last answer named, as createIdentityAsk in contributors-model.js does.

## Notes

In https://github.com/jlevy/metabrowser/pull/1239 (draft, in review), 2026-12-26.
