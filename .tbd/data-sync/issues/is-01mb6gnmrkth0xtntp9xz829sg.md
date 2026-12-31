---
type: is
id: is-01mb6gnmrkth0xtntp9xz829sg
title: Fix WebKit scrollbar-gutter misalignment between Files nav tallies and tree rows
kind: bug
status: closed
priority: 1
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1385
    at: 2026-12-31T18:02:03.102Z
delegate: antigravity-cd325596@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01mb6mq4gn39gc7jmxawpstnar
  - is-01mb6mq57zqmg32fvsew61vvw6
  - is-01mb6mq6417gpbqy8y7f9xd3kp
  - is-01mb6mq6ypb1xqrarht66xrr8z
hold: null
hold_until: null
review: null
created_at: 2026-12-31T16:59:28.396Z
updated_at: 2026-12-31T18:57:14.203Z
started_at: 2026-12-31T16:59:46.636Z
closed_at: 2026-12-31T18:57:14.203Z
close_reason: "Fixed and squash-merged into main via PR #1385 (b89c114bb)"
resolution: null
duplicate_of: null
---
In macOS WKWebView and Safari, overflow-y: auto with scrollbar-gutter: stable ignores custom ::-webkit-scrollbar width (7px / 10px) whenever the scroller does not overflow, falling back to OS scroller metrics (17px classic / 0px overlay). This shifts file/folder sizes +10px left (classic) or -7px right (overlay) relative to .nav-metadata-band tallies and causes .preview-pane and .network-status-body to jump across overflow transitions. Fix by setting overflow-y: scroll under @supports selector(::-webkit-scrollbar) on primary stable-gutter panes, sharing --pane-header-padding-x on .tree-item right padding, and pinning non-overflowing + overflowing invariants in WebKit and Chrome tests.
