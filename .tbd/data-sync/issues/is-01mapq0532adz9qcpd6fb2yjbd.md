---
type: is
id: is-01mapq0532adz9qcpd6fb2yjbd
title: "Address PR #1202 review A (shell routing/tab lifecycle)"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gv981qj12njsytmqckv4s
review: null
created_at: 2026-12-25T13:42:13.342Z
updated_at: 2026-12-26T05:26:13.960Z
closed_at: 2026-12-26T05:26:13.960Z
close_reason: "Merged to main in Stack #1205 (#1200-#1204, merge commit 5ab513f274173d28dcd39cd5fe971477f7abd64e)"
resolution: null
duplicate_of: null
---

## Notes

PR #1202 (stack/issues-p1-3-keymap-shell-and-routing @ 97abf2a77). Formal GitHub Review A published on PR #1202. Fix:
- A1 (Blocker): Call issuePageHost?.release() in claimPreview() (static/app.js:4739) and window.MetabrowserIssuesNav?.routeChanged() in applyNavigationTarget (static/app.js:9274).
- A2 (High): Remove #nav-metadata-<panelId> (.nav-metadata-band) in removeNavPanel() (static/main-tabs.js:298-302).
- A3 (High): Reload out of pinned revision (METABROWSER_TREE_SOURCE) for issues just like pulls (static/main-tabs.js:529-533).
- A4 (High): Guard MetabrowserIssuesNav.init() with in-flight promise + disabled flag (race fix -> follow docs/dev-workflow.md#after-fixing-a-race-bug).
- A5/A6: Strict isIssueAddress in main-tabs.js; _cached_issues_tab_enabled in server.py checks issue_checkpoint.has_issues_enabled too; add .issue-list-host + /issues + /issue/<n> to static/page-labels.js.
Verify: pytest -q tests/test_issues_nav_session.py tests/test_keymap.py tests/test_page_labels_session.py + make browser-types.
