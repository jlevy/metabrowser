---
type: is
id: is-01maz4cs91719b3heyq92be6zk
title: "Decision (tentative): Pulls and Issues overview page navigation (Q1-Q5)"
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-28-pulls-and-issues-overview-pages.md
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
review: null
created_at: 2026-12-28T20:10:14.172Z
updated_at: 2026-12-29T03:46:21.541Z
closed_at: 2026-12-29T03:46:21.541Z
close_reason: "Approved in maintainer browser review and merged into main via Stack #1278 (PRs #1281 at b6a41feb1 and #1282 at f68c8555a)."
resolution: null
duplicate_of: null
---
For maintainer review; mb-zyh8 proceeds on these tentative answers until confirmed. See Open Questions in docs/project/specs/active/plan-2026-12-28-pulls-and-issues-overview-pages.md:
- Q1 (Cross-tab switch Issues /issue/42 -> Files -> Issues): Tentative = restore last viewed destination on cross-tab switch + active-tab re-click returns to Overview (vs always opening Overview on every tab switch).
- Q2 (P / I shortcuts when already on Pulls/Issues): Tentative = keep P/I focusing the sidebar list while U goes up to Overview (vs P/I navigating to Overview).
- Q3 (Pinned sidebar overview row): Tentative = no extra sidebar row, keeping sidebar density lean like Files (vs pinned 'All pull requests' / 'All issues' row).
- Q4 (Filter preservation on active-tab / eyebrow return): Tentative = land on /pulls[?state=<sidebarState>] or /issues[?state=<sidebarState>] with clean search box while Browser Back restores prior filtered URLs (vs remembering lastOverviewHref on 1st click).
- Q5 (/pulls heading casing): Tentative = sentence case 'Pull requests' consistently everywhere (vs 'Pull Requests').
