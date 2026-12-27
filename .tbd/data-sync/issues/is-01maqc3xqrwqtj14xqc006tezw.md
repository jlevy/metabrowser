---
type: is
id: is-01maqc3xqrwqtj14xqc006tezw
title: "Phase 2B: Audit and unify ad-hoc inline error UX, retire inline Details/late-wait injections across all views"
kind: feature
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1242
    at: 2026-12-26T10:40:08.414Z
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-25T19:51:16.984Z
updated_at: 2026-12-27T12:45:08.674Z
started_at: 2026-12-25T21:58:19.599Z
closed_at: 2026-12-27T12:45:08.674Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Replace all 5 fragmented inline Details/late-wait injections (mountOperationalStatus in plugin-sdk-views.js, pull-page.js header & 10s late summary, stack-page.js notices, source-freshness.js footer/late-wait) with a unified 2-tier error grammar: calm shared mb.renderInlineNotice() with at most one primary action ONLY when a view has no saved content to show or needs explicit user recovery; suppress noisy inline GitHub banners over healthy cached/local content (repo-pulse-panel.js, pulse-view.js, activity-view.js, contributors-view.js, pulls-panel.js, pull-page.js); route all diagnostics, transport causes, late waits, and logs to the unified Cloud Status minibrowser popover.

## Notes

Implemented on branch oo-04-health-and-cloud-popover -> PR #1242 (Stack #1245, layer 5/7). CI (ci-ok) green and guided-review verified ready; awaiting human review and merge.
