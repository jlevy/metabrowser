---
type: is
id: is-01marsx4d12vvsw17d10wn7f55
title: Pull request commits requests have no deadline
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T09:11:28.929Z
updated_at: 2026-12-26T09:11:28.929Z
---
By reading, 2026-12-26: triggerRefresh and fetchCommits in builtin_plugins/github/pull-commits-view.js, and the filtered read in pulls-page.js, wait without end on a request that is never answered. Sibling of mb-mt16.
