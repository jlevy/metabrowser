---
type: is
id: is-01masqm09gx6hfr9eycc62n1w9
title: "Activity: name in an empty feed only the sources that can match the chosen kinds"
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T17:50:47.087Z
updated_at: 2026-12-27T15:41:44.352Z
---
From review B of PR 1255 (suggestion B4).

Under the Commits or the Branches and Tags filter, an empty Activity feed still names Issues and Pull requests ("Issues not loaded yet."), though neither source has a kind in those groups (`IssuesUpdateSource.kinds` and `PullRequestsUpdateSource.kinds` in `builtin_plugins/github/activity.py`). With Commits chosen, the local sources ready and Issues pending, the feed should say "No matching activity for the current filters."

The model (`describeActivityView` in `builtin_plugins/folder/activity-model.js`, the `awaited` and `unread` lists) cannot tell which sources can match a kind group, because `/api/updates` does not say which kinds a source serves. Copying the kinds into the model would restate the server's sets.

Fix: send each source's `kinds` in its `SourceCoverage` (the composer already has `source.kinds`), name in the empty text only the sources that can match the chosen group, and add a coverage case under Commits to `tests/dom/activity-session.js`. This changes the `/api/updates` contract and its goldens, so it was left out of PR 1255.
