---
type: is
id: is-01marsx4d12vvsw17d10wn7f55
title: Pull request commits requests have no deadline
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
review: null
created_at: 2026-12-26T09:11:28.929Z
updated_at: 2026-12-27T16:05:44.576Z
started_at: 2026-12-26T09:12:03.444Z
closed_at: 2026-12-27T16:05:44.576Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
By reading, 2026-12-26: triggerRefresh and fetchCommits in builtin_plugins/github/pull-commits-view.js, and the filtered read in pulls-page.js, wait without end on a request that is never answered. Sibling of mb-mt16.
