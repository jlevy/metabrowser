---
type: is
id: is-01m8nq562m1nw5hewqbvvvn29g
title: "fdu adapter: patch the composed-query image from the change journal instead of rebuilding it"
kind: feature
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
review: null
created_at: 2026-11-30T07:54:20.116Z
updated_at: 2026-12-27T15:40:37.914Z
closed_at: 2026-12-27T15:40:37.914Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Follow-up to the experimental fdu provider (mb-urh5). Composed kinds (filtered/grouped tree, rollup, navigation, recent) are projected from one Flat(FULL) image at one fdu version; under sustained churn (an append every 50 ms on a 20k-file tree, 15 versions/s) no new composed read completes within the retry budget, while Python completes 62/62. fdu commits name every changed/removed/reclassified entry plus ancestors (probe_dirty.py in the 2026-11-30 design), so the image can be patched incrementally. Removed once fdu answers these kinds natively (F9-F13).
