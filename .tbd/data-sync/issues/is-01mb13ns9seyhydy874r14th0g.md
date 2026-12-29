---
type: is
id: is-01mb13ns9seyhydy874r14th0g
title: "Guided PR UI review: fix guide pager buttons overflowing text by construction and audit guided-review box/padding consistency"
kind: bug
status: closed
priority: 1
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1290
    at: 2026-12-29T16:29:21.593Z
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01mb1bgwt2qd55env24gpwdpxv
hold: null
hold_until: null
review: null
created_at: 2026-12-29T14:36:09.399Z
updated_at: 2026-12-29T18:05:48.399Z
started_at: 2026-12-29T14:40:04.900Z
closed_at: 2026-12-29T18:05:48.399Z
close_reason: "Merged in formal GitHub PR stack #1293 (#1288-#1292) to main at 2ff2e97."
resolution: null
duplicate_of: null
---
User reported that in guided PRs: (1) prev/next step arrow buttons at the bottom of a guided PR do not enclose their text when a step name is long, and (2) multiple places in guided PRs have inaccurate or inconsistent padding/box organization. Systematically audit all guided-review CSS/DOM (.github-pull-guide-*) and ALL button primitives (.btn, .chip, etc.) across core + plugins so no button can ever fail to enclose its text (by construction + invariant test in Chrome and WKWebView).
