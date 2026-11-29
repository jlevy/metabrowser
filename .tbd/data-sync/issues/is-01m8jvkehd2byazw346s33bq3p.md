---
type: is
id: is-01m8jvkehd2byazw346s33bq3p
title: Verify Values previews and continuation controls across surfaces
kind: task
status: in_progress
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/959
    at: 2026-11-29T05:19:55.554Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/959#pullrequestreview-6101552786
    at: 2026-11-29T05:22:41.049Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/959#pullrequestreview-6101569334
    at: 2026-11-29T05:33:54.060Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8jv44wsghj23229py0fxzgv
hold: null
hold_until: null
created_at: 2026-11-29T05:14:18.536Z
updated_at: 2026-11-29T05:33:54.061Z
started_at: 2026-11-29T05:17:36.557Z
---
Astra first-principles design and review. Exercise short and large branches, separate preview/count/action, child alignment in Chrome, keyboard labels, focus, errors, retry offsets and disposal in the shared renderer.

## Notes

Astra reviewed first principles and then the shared renderer. Corrected visible-label inclusion in accessible names and preserved descendant DOM and focus across pending/failed pagination. The shared Node golden checks whole first pages, typed sibling offsets, focus, failures, retry, and disposal. Real Chrome checks independent preview/count/button geometry and child-level continuation indentation.
