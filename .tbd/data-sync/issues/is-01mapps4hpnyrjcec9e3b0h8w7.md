---
type: is
id: is-01mapps4hpnyrjcec9e3b0h8w7
title: Clicking an issue shows 'This issue has not been fetched yet' instead of auto-fetching with instant catalog header and visible-first prefetch
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies: []
parent_id: is-01ma7gvaaaagkbeedp2acjebhh
hold: null
hold_until: null
review: null
created_at: 2026-12-25T13:38:23.413Z
updated_at: 2026-12-26T05:35:37.219Z
started_at: 2026-12-25T13:38:24.310Z
closed_at: 2026-12-26T05:35:37.219Z
close_reason: "Merged to main in Stack #1217 (#1212-#1216, merge commit 68031bf)"
resolution: null
duplicate_of: null
---
User clicked issue #1187 in nav panel and saw 'This issue has not been fetched yet. [Fetch issue]'. Root causes: (1) issue-page.js:684-698 never auto-triggers POST issue-refresh when envelope.state === 'absent'; (2) issue-page.js:730-732 sends boolean held:false instead of omitting held or passing 64-hex record_revision, so issue_route.py:451-456 rejects every POST issue-refresh with HTTP 400 invalid_request; (3) issues-panel.js and issues-page.js never queue visible issues to POST /api/plugin/github/issues-prefetch; (4) issue-page.js does not paint the known catalog summary from mb.objects/issue-state during the first fetch.
