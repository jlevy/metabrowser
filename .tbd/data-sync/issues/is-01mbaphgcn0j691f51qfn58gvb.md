---
type: is
id: is-01mbaphgcn0j691f51qfn58gvb
title: "Layer 4: reversible activate(mb) browser SDK, SSE generation reconciliation, view error boundaries, and mb.federate"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphs4ztcjb9y3k9axyn56r
parent_id: is-01mbaf7t3bp11bhmptync6d9mx
review: null
created_at: 2027-01-02T07:59:02.036Z
updated_at: 2027-01-02T18:07:33.660Z
closed_at: 2027-01-02T18:07:33.660Z
close_reason: "Implemented and verified in PR #1479 (Layer 4 of Stack #1482, CI green)."
resolution: null
duplicate_of: null
---
Update static/plugin-sdk.js, static/app.js, static/surface-store.js, and static/view-composition.js: explicit activate(mb) generation-scoped registrar + ActivationRecord revocation, unchanged-URL re-enable, content-stamped replacement, late import refusal, cascade revocation, worktree-only overlay guard, SSE reconnect reconciliation, view error boundaries, mb.federate helper, Node/DOM tests, and full worktree+revision acceptance test.
