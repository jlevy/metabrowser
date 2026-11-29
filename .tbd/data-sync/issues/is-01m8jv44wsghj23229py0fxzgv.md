---
type: is
id: is-01m8jv44wsghj23229py0fxzgv
title: Show complete small branches and clear paging controls in Values
kind: bug
status: closed
priority: 2
version: 12
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/959
    at: 2026-11-29T05:19:51.955Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46228786717
    at: 2026-11-29T05:22:43.658Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46229172652
    at: 2026-11-29T05:33:53.466Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46229092009
    at: 2026-11-29T05:33:53.468Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/dcb85dc6f60183674c52594c7e01faaebbf70694
    at: 2026-11-29T06:04:59.396Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46231673362
    at: 2026-11-29T06:04:59.397Z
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
updated_at: 2026-11-29T06:13:19.011Z
started_at: 2026-11-29T05:14:09.354Z
closed_at: 2026-11-29T06:13:19.008Z
close_reason: "PR #959 merged as dcb85dc6f60183674c52594c7e01faaebbf70694. Main CI 46231673362 passed and the merged tree matches the reviewed and fully verified source."
resolution: null
duplicate_of: null
---
The shared inline projection budget can leave one visible item in a small branch and show More for its last few children. Show small branches together, limit explicitly expanded branch pages to sixteen items, and keep preview text, ellipsis, muted count, and the More… action separate. Align continuation controls at their item indentation across files and excerpts.

## Notes

PR #959 uses a complete first-page rule and a shared Values page size of 16. Both actual JSON and YAML routes returned all six keys in order after opening a mapping where the ordinary shared preview had space for five. There was no next offset. The DOM golden separately covers an even smaller first preview, 16/16/3 paging, prior offsets, root and branch focus, DOM identity during failed reads, retry, and disposal. Real Chrome verified complete short expansion, root and nested paging, child indentation, compact row height, plain-text preview and muted count. The existing record grid, copy, and embedded frontmatter and fence cases ran in the same Chrome session.

Astra designed the shared contract and reviewed exact PR head dadef6dbbd40419728eb64e5798ee94242fa727d. The label-in-name and pending/failed descendant preservation findings were fixed before the final approval. Exact guided-review checks passed. Normal CI and complete make verify are running on this head.

Normal CI found one obsolete preview-as-button assumption in the shared Markdown interaction session. The test-only follow-up updates both embedded entry points and explicitly checks the 16-entry requests, separate label/count, and existing copy, Tree and Source behavior. Exact d94aaccadd39d34ea5c6833b235ea9aa33bc5855 passed focused session/golden, the complete parity checker and PR CI 46229092009. Astra independently approved exact Review B. Exact full make verify runs in 46229172652.
