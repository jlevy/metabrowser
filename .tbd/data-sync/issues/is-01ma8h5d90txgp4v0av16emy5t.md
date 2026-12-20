---
type: is
id: is-01ma8h5d90txgp4v0av16emy5t
title: Snapshot inFlightEnsures and activeCollections in invalidateScope()
kind: task
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
labels: []
dependencies: []
parent_id: is-01ma7gv30rbv5rdatr45g4h8x8
created_at: 2026-12-20T01:30:52.064Z
updated_at: 2026-12-20T01:30:52.064Z
---
Follow-up from PR #1131 Review C finding C1: snapshot [...inFlightEnsures.entries()] and [...activeCollections.entries()] in MetabrowserObjectStore.invalidateScope() (src/metabrowser/static/plugin-sdk-views.js:4627-4657) matching activeProjections so synchronous re-acquisition inside invalidation/abort callbacks is not visited by the active loop.
