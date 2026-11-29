---
type: is
id: is-01m8mks6vmfxme3bcnep88kg06
title: "PR #965 A2: let rendered invariants own overview geometry"
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01m8mkr6ynwg2npy8ym3mxsn4r
created_at: 2026-11-29T21:36:07.534Z
updated_at: 2026-11-29T21:36:07.534Z
---
Review A, A2 Low, tests/test_design_vocabulary.py:1272. https://github.com/jlevy/metabrowser/pull/965#pullrequestreview-6104908161. The whole-rule dictionary copies the precise max expression, passes despite A1, and rejects equivalent implementations. Keep necessary token ownership checks narrow; let actual Chrome row heights, centers, gaps and wrapped strides own geometry.
