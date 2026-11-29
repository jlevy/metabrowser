---
type: is
id: is-01m8mks6vmfxme3bcnep88kg06
title: "PR #965 A2: let rendered invariants own overview geometry"
kind: task
status: in_progress
priority: 3
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8mkr6ynwg2npy8ym3mxsn4r
hold: null
hold_until: null
created_at: 2026-11-29T21:36:07.534Z
updated_at: 2026-11-29T21:36:44.962Z
started_at: 2026-11-29T21:36:44.962Z
---
Review A, A2 Low, tests/test_design_vocabulary.py:1272. https://github.com/jlevy/metabrowser/pull/965#pullrequestreview-6104908161. The whole-rule dictionary copies the precise max expression, passes despite A1, and rejects equivalent implementations. Keep necessary token ownership checks narrow; let actual Chrome row heights, centers, gaps and wrapped strides own geometry.
