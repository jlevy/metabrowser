---
type: is
id: is-01marsx4d12vvsw17d10wn7f55
title: Pull request commits requests have no deadline
kind: bug
status: in_progress
priority: 3
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T09:11:28.929Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T09:12:03.444Z
---
By reading, 2026-12-26: triggerRefresh and fetchCommits in builtin_plugins/github/pull-commits-view.js, and the filtered read in pulls-page.js, wait without end on a request that is never answered. Sibling of mb-mt16.
