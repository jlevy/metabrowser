---
type: is
id: is-01maqxbz21d8qqcgpkj081j2zc
title: Give a projection's refresh a typed outcome
kind: task
status: in_progress
priority: 4
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T00:52:46.273Z
updated_at: 2026-12-27T15:41:44.352Z
---
handle.refresh() resolves undefined when a run was superseded. createIdentityAsk and activity-view.js both read that; a typed outcome belongs in the projection store.

## Notes

2026-12-26: refreshRun(options) on a projection handle answers applied, failed or superseded for the caller's own run, and createIdentityAsk uses it (https://github.com/jlevy/metabrowser/pull/1237). Remainder: loadNextFeedPage in activity-view.js still compares refreshed === handle.get() after its await; it is bounded to one follow-up page request and cannot loop, the worst case is a second click on Load more.
