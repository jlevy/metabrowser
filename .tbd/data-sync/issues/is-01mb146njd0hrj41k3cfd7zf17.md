---
type: is
id: is-01mb146njd0hrj41k3cfd7zf17
title: "Diff line numbers: add breathing room to the left of 3+ digit line numbers beside the addition/removal bar"
kind: bug
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1291
    at: 2026-12-29T16:29:22.672Z
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01mb1bgxbx7crj4hek3afavsqe
hold: null
hold_until: null
review: null
created_at: 2026-12-29T14:45:22.636Z
updated_at: 2026-12-29T18:05:48.406Z
started_at: 2026-12-29T14:45:41.831Z
closed_at: 2026-12-29T18:05:48.406Z
close_reason: "Merged in formal GitHub PR stack #1293 (#1288-#1292) to main at 2ff2e97."
resolution: null
duplicate_of: null
---
In diff views (unified and split), when line numbers reach 3+ digits (e.g. 615 or 10480), the leading digit crowds against the red/green addition or removal left bar because the gutter width or left padding does not reserve enough room beyond the rail. Inspect diff/styles.css gutter sizing and left padding, ensure clear breathing room to the left of 3-5 digit numbers without clipping or shifting alignment, and verify in Chrome and WKWebView.
