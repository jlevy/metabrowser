---
type: is
id: is-01mb13n79qczgry4471xjtzhnv
title: Add macOS WKWebView header layout-invariant regression test and trigger macOS CI on CSS edits
kind: task
status: closed
priority: 1
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1292
    at: 2026-12-29T16:29:23.574Z
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01mb1bgy1wqr41e2kb1kdmdvdc
hold: null
hold_until: null
review: null
created_at: 2026-12-29T14:35:50.966Z
updated_at: 2026-12-29T18:05:48.413Z
started_at: 2026-12-29T14:36:10.418Z
closed_at: 2026-12-29T18:05:48.413Z
close_reason: "Merged in formal GitHub PR stack #1293 (#1288-#1292) to main at 2ff2e97."
resolution: null
duplicate_of: null
---
Add HeaderLayoutWebKitTests in apps/macos/Tests/ShellCoreTests/ (wired into apps/macos/Makefile webkit_suites) verifying real WKWebView geometry against production static/styles.css and github/styles.css for 1-line and 2-line PR/Issue/Stack titles, zero title-row overflow, zero title-to-badges overlap, line-2 View on GitHub alignment, and wrapped view-header-heading stability. Also add CSS paths to .github/workflows/macos-app.yml so future stylesheet changes run WKWebView layout tests on CI.
