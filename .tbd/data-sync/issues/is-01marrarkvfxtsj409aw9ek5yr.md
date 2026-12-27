---
type: is
id: is-01marrarkvfxtsj409aw9ek5yr
title: A filtered Pull requests page says nothing matches while the list is loading, and never updates
kind: bug
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T08:43:58.459Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T09:12:01.293Z
---
Found 2026-12-26 on main 05df6ab6b in a real browser with the fake gh; it arrived with the Issues stack (5caa25c92). Open /pulls?milestone=v1.3 as the first page after an upgrade, or on a home with nothing saved: '0 matching pull requests' and 'No pull requests match the current filters' for as long as watched (40 s and 100 s), while the route answered 24 (299 on a large list). A reload corrects it. Offline it stays under the 'Could not reach GitHub' banner. loadFilteredWindow in builtin_plugins/github/pulls-page.js reads rows, matched and facets, never state, refreshing or complete, and runs only on a query change, session change or mount. issues-page.js does it right under the same steps. The Issues panel also says '0 issues' beside 'Could not reach GitHub'.
