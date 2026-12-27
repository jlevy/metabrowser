---
type: is
id: is-01maqh83gq64dgrenmkx90dy4p
title: A commit GitHub does not know costs a GraphQL point on every ask
kind: bug
status: closed
priority: 3
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:20:56.855Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-25T21:27:15.767Z
closed_at: 2026-12-26T06:51:31.886Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1237 (05df6ab6b), 2026-12-26.
resolution: null
duplicate_of: null
---
Found 2026-12-25 by running the real server (fake gh) and Chromium on main b58ec20d4. The answer null for an unpushed commit is never remembered (contributors.py), so each tab change can spend a point and delay other contributors behind a wasted job: 6 POSTs and 6 calls for three tab round trips and a reload. The sample is an author's newest commit, so a developer with local commits is the usual case. Fix on the server: remember it for a bounded time.

## Notes

Fixed in https://github.com/jlevy/metabrowser/pull/1237 (3d7b8efd5), 2026-12-26. Waiting for an independent review and CI.
