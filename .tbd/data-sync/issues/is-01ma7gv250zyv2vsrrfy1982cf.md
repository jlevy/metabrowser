---
type: is
id: is-01ma7gv250zyv2vsrrfy1982cf
title: "Object Model Phase 1: Shared primitives, mb.objects store/projection, mountList, and /pulls wide rows"
kind: feature
status: in_progress
priority: 1
version: 8
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-f9c9953b@192.168.2.128
labels: []
dependencies:
  - type: blocks
    target: is-01ma7gv30rbv5rdatr45g4h8x8
  - type: blocks
    target: is-01ma7gv679da694p7ks1j1987b
parent_id: is-01m7f2vek3t6sca32adhd4gq33
child_order_hints:
  - is-01ma7hwjqrhfa94qjrfjgmcgad
  - is-01ma7hwk93d07mbjt5s0bbcaxy
  - is-01ma7hwksbapj6yhfjepzwwn84
hold: null
hold_until: null
created_at: 2026-12-19T16:05:58.558Z
updated_at: 2026-12-19T21:59:09.240Z
started_at: 2026-12-19T16:24:16.771Z
---
Implement Phase 1 of plan-2026-11-14-object-data-model-and-views.md (Track Order A entry point): shared Python Pydantic/JSON-Schema primitives (objects/, OD-1), PresentKind/SelectionKind + macOS app alignment (OD-6), SDK view-header frame, browser object store & projection handle (static/object-store.js, OD-5), mountList with compact Overview slices (OD-4), and /pulls wide rows over live CATALOG_SCHEMA = 6.

## Notes

Submitted formal 3-layer GitHub stack #1133: PR #1130 (mb-a642), PR #1131 (mb-11ga), PR #1132 (mb-tbuc)
