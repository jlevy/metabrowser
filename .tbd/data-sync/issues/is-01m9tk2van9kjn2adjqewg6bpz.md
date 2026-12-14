---
type: is
id: is-01m9tk2van9kjn2adjqewg6bpz
title: "Spec: Automatic live updates by construction"
kind: epic
status: closed
priority: 1
version: 9
spec_path: docs/project/specs/active/plan-2026-12-14-automatic-live-updates.md
delegate: antigravity-c4503dfe@macbookpro
labels: []
dependencies: []
child_order_hints:
  - is-01m9tk3dp8jcm4ybydqxdj4k1q
  - is-01m9tk3epnhxpw7a0x0dmwaxk4
  - is-01m9tk3fg6rd9j3js4dsa86n02
  - is-01m9tk3gah42k2ferm57t3w22a
  - is-01m9tk3j05jhbh6x2mm2fa4h8r
  - is-01m9tk3k27e2he0w964r6v4xtz
hold: null
hold_until: null
review: null
created_at: 2026-12-14T15:35:03.252Z
updated_at: 2026-12-14T18:11:25.665Z
started_at: 2026-12-14T15:35:29.125Z
closed_at: 2026-12-14T18:11:25.665Z
close_reason: Implemented automatic live updates by construction across all four surfaces with SDK primitives, structural gate, docs, guided review, and green CI in https://github.com/jlevy/metabrowser/pull/1117
resolution: null
duplicate_of: null
---
Eliminate withheld live-update buttons across PR changed-files tree, Stack Overview, Commits tab, and Live Data Table, backed by shared SDK primitives (resolveLiveComparison, preserveScrollAnchor, anchoredScrollTop) and a structural vocabulary test in tests/test_design_vocabulary.py. Single PR covers all child beads.
