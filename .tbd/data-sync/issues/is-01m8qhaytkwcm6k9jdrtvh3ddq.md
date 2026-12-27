---
type: is
id: is-01m8qhaytkwcm6k9jdrtvh3ddq
title: Prefetch what each view shows first
kind: epic
status: in_progress
priority: 1
version: 18
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
delegate: claude-code@spud10
labels: []
dependencies: []
child_order_hints:
  - is-01m8qhazcxfpbfy6syq3mg3d2g
  - is-01m8qhb0732mqa10r6wza6fpa0
  - is-01m8qhb0t5dtae46y5mwjrwz74
  - is-01m8qhb1cd33sj46ndt5zdff1f
  - is-01m8qhb246d4n3tp7gmh7j5a4g
  - is-01m8qhb2r5qeedq5zn08c6snzs
  - is-01m8qhb3f0qk2y8p107g79fewx
  - is-01m8qnvxyqhrc26pfrg0cekh1w
  - is-01m8qqjj82gv72tsvkywn0v4nw
  - is-01m8r5pz39apc2mwep3x1wmt3w
  - is-01m8t2hw5pah3x7vff1k1v6cjr
  - is-01m8svzf3p3s3j1450fwn5gq9y
  - is-01m8t5ysbprkf4rtex2vac49dh
  - is-01m8t5ytzfpxf2585pgw03dqtn
hold: null
hold_until: null
created_at: 2026-12-01T00:51:06.706Z
updated_at: 2026-12-27T15:40:28.728Z
started_at: 2026-12-01T00:51:17.167Z
---
A reader never opens a pull request tab, or a visible pull request, and watches it load. Every read a tab draws its first screen from goes through an idempotent keep at the exact address the tab asks, prefetched by what each view shows at its top, then deeper while idle.

## Notes

PR #993 (plan + mb-mf9k), #994 (mb-zgoc) stacked. Next: mb-8x43 audit.
