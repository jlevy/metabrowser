---
type: is
id: is-01m8jv44wsghj23229py0fxzgv
title: Show complete small branches and clear paging controls in Values
kind: bug
status: in_progress
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/959
    at: 2026-11-29T05:19:51.955Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
child_order_hints:
  - is-01m8jvkdffvrqjnb924q74xwek
  - is-01m8jvkehd2byazw346s33bq3p
hold: null
hold_until: null
created_at: 2026-11-29T05:05:57.126Z
updated_at: 2026-11-29T05:19:51.961Z
started_at: 2026-11-29T05:14:09.354Z
---
The shared inline projection budget can leave one visible item in a small branch and show More for its last few children. Show small branches together, limit explicitly expanded branch pages to sixteen items, and keep preview text, ellipsis, muted count, and the More… action separate. Align continuation controls at their item indentation across files and excerpts.
