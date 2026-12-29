---
type: is
id: is-01mb135w262z2bm3kpy4jks8aw
title: "WebKit/WKWebView: 2-line PR/Issue/Stack title overlaps header badges due to CSS Grid align-items: last baseline"
kind: bug
status: closed
priority: 1
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1288
    at: 2026-12-29T16:29:20.009Z
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01mb1bgvk33ctdy1smjf8fx6rg
hold: null
hold_until: null
review: null
created_at: 2026-12-29T14:27:27.930Z
updated_at: 2026-12-29T18:05:48.378Z
started_at: 2026-12-29T14:32:29.589Z
closed_at: 2026-12-29T18:05:48.378Z
close_reason: "Merged in formal GitHub PR stack #1293 (#1288-#1292) to main at 2ff2e97."
resolution: null
duplicate_of: null
---
Introduced in PR #1281 (b6a41feb1) when .github-pull-title-row changed from align-items: end to align-items: last baseline (styles.css:59) around nested grid .github-pull-title-with-state (align-items: first baseline, -webkit-line-clamp: 2). In Blink/Chrome the row computes h=60px, so all Chrome tests passed; in macOS 26.5 WKWebView/Safari, WebKit sizes the grid track from line 1 only (h=30px) while .github-pull-title renders at h=60px (overflow=30px), colliding 18px directly onto .github-pull-opened badges and stranding .view-header-end on line 1. Fix: revert grid baseline sizing to align-items: end/start on equal-line-height boxes (preserving vertical-align: middle strut alignment in both engines) and add a WKWebView layout-invariant regression test in apps/macos.
