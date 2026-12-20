---
type: is
id: is-01ma7hwksbapj6yhfjepzwwn84
title: "Object Model Phase 1.3: Pull-request object projection, shared controller, and /pulls wide-row page"
kind: task
status: in_progress
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-f9c9953b@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma7gv250zyv2vsrrfy1982cf
child_order_hints:
  - is-01ma89b1xfn3n4jd86d9s51qmr
  - is-01ma8f2x0y6t746gn5jwdg4m59
hold: null
hold_until: null
created_at: 2026-12-19T16:24:17.962Z
updated_at: 2026-12-20T00:54:32.733Z
started_at: 2026-12-19T17:16:39.440Z
---
Layer 3 of mb-ihv9 formal stack: pull-request object summary projection on /api/plugin/github/pulls + pulls-refresh with readiness/changes facet lanes and scoped ETags, shared object-backed createPullsController gated by Pulls-tab timing pair, /pulls wide-row page on mountList, headless Chrome verification, arch-object-model.md, and changelog fragment.

## Notes

Layer 3 PR #1132 (branch stack/om-p1-3-pulls-page, stack #1133)
