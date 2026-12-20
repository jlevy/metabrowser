---
type: is
id: is-01ma87zdb391y2td8n08yzw2qr
title: "PR #1131 A12: Keep enforceCap() O(1) amortized when subscribed entries exceed maxEntries"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-fa288730@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87yn8yvekps0wvfezm7e90
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:50:18.338Z
updated_at: 2026-12-19T23:10:16.097Z
started_at: 2026-12-19T22:55:25.893Z
closed_at: 2026-12-19T23:10:16.097Z
close_reason: "Fixed in ec226262e: tracked per-type evictable (unsubscribed) LRU Set so enforceCap() runs in O(1) amortized when subscribed entries exceed maxEntries; confirmed by test_aborted_ensure_relaunches_direct_load_caches_facets_and_cap_stays_o1"
resolution: null
duplicate_of: null
---
Low. PR #1131 review A (https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6426807150). Where: src/metabrowser/static/plugin-sdk-views.js:4394-4409.
