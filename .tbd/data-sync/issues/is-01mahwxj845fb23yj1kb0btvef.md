---
type: is
id: is-01mahwxj845fb23yj1kb0btvef
title: Align pull-files-view.js ARIA roles, stack-page.js copy/Details, row-readiness.js scan.outcome, and pull-page.js status_unavailable
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
review: null
created_at: 2026-12-23T16:49:27.810Z
updated_at: 2026-12-23T17:49:33.129Z
started_at: 2026-12-23T17:34:43.695Z
closed_at: 2026-12-23T17:49:33.129Z
close_reason: Implemented in Phase 1 Layer 2 (stack/err-p1-2-mandatory-details-and-surfaces)
resolution: null
duplicate_of: null
---
Small surface consistency fixes across GitHub views: add role="alert" / role="status" to .notice.github-pull-files-notice (pull-files-view.js:513); wire shared copy + Details into pull-files-tree.js / stack-page.js (removing optional help?: on fileListFailure/notice); surface non-ok scan.outcome (including newer_cache) in row-readiness.js:594-596; distinguish status_unavailable === "newer_cache" in pull-page.js.
