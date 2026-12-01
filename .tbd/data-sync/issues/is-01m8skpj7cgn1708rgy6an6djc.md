---
type: is
id: is-01m8skpj7cgn1708rgy6an6djc
title: "Phase 2: close each expected difference as its fdu item ships"
kind: feature
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8skpjqyjskcaj0bbpbkxse0
parent_id: is-01m8skp2883hjbds8e41zaknj1
hold: null
hold_until: null
created_at: 2026-12-01T20:10:53.035Z
updated_at: 2026-12-01T23:10:54.345Z
started_at: 2026-12-01T23:10:54.345Z
---
One step per fdu release: U3, U4 and G15, G11, the node budget and dominant key, G14, U9 if late. Each bump moves the extra, uv.lock, vendor/fdu, and the supply-chain record in one commit and removes the entries it closes. See docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md.
