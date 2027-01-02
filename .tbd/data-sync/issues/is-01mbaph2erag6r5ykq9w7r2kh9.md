---
type: is
id: is-01mbaph2erag6r5ykq9w7r2kh9
title: "Decision: explicit activate(mb) module contract for hot-loadable backend plugins"
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels:
  - decision
  - tentative-decision
dependencies: []
parent_id: is-01mbaf78h4wzpzbhjtthx91j82
review: pending
review_changed_at: 2027-01-02T07:58:49.552Z
created_at: 2027-01-02T07:58:47.766Z
updated_at: 2027-01-02T07:58:49.552Z
---
Options: (A) require remote/hot-loadable backend JS modules to export activate(mb) returning a disposer while built-in and --plugins-dir plugins keep top-level registration; (B) rely on top-level import side effects with cache-busting query strings.

## Notes

Tentative decision (Option A): require hot-loadable backend plugin modules to export activate(mb) returning a disposer, passed a generation-scoped registrar so disable->re-enable works cleanly on cached ES module URLs without memory-leaking duplicate module evaluations (Review A7).
