---
type: is
id: is-01marck97e648sf4bw56ak4x79
title: Let a joined GitHub refresh say whether the running job covers the ask
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T05:18:54.701Z
updated_at: 2026-12-26T05:18:54.701Z
---
Found 2026-12-26 while fixing mb-fonb (real browser). With Overview and Contributors both mounted, a navigation Refresh can cost two GitHub queries: the first view's POST is aborted in the browser but its job can still start, the second joins it, and the source must send again because joined does not say what the job reads. A joined answer that says whether the running job covers the ask would remove the second query. start_refresh in builtin_plugins/github/contributors.py; the re-send loop is in the github-contributors source in static/plugin-sdk-views.js.
