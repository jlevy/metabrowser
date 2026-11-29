---
type: is
id: is-01m8jv44wsghj23229py0fxzgv
title: Show complete small branches and clear paging controls in Values
kind: bug
status: in_progress
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/959
    at: 2026-11-29T05:19:51.955Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46228786717
    at: 2026-11-29T05:22:43.658Z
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
updated_at: 2026-11-29T05:22:43.659Z
started_at: 2026-11-29T05:14:09.354Z
---
The shared inline projection budget can leave one visible item in a small branch and show More for its last few children. Show small branches together, limit explicitly expanded branch pages to sixteen items, and keep preview text, ellipsis, muted count, and the More… action separate. Align continuation controls at their item indentation across files and excerpts.

## Notes

PR #959 uses a complete first-page rule and a shared Values page size of 16. Both actual JSON and YAML routes returned all six keys in order after opening a mapping where the ordinary shared preview had space for five. There was no next offset. The DOM golden separately covers an even smaller first preview, 16/16/3 paging, prior offsets, root and branch focus, DOM identity during failed reads, retry, and disposal. Real Chrome verified complete short expansion, root and nested paging, child indentation, compact row height, plain-text preview and muted count. The existing record grid, copy, and embedded frontmatter and fence cases ran in the same Chrome session.

Astra designed the shared contract and reviewed exact PR head dadef6dbbd40419728eb64e5798ee94242fa727d. The label-in-name and pending/failed descendant preservation findings were fixed before the final approval. Exact guided-review checks passed. Normal CI and complete make verify are running on this head.
