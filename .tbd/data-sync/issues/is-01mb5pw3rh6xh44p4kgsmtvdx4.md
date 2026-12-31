---
type: is
id: is-01mb5pw3rh6xh44p4kgsmtvdx4
title: "PR #1363 A1: Fix scan_pinned_collection monkeypatches in test_checkout_tree_source.py"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
review: null
created_at: 2026-12-31T09:28:37.392Z
updated_at: 2026-12-31T21:34:37.272Z
started_at: 2026-12-31T09:28:47.305Z
closed_at: 2026-12-31T21:34:37.272Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
Blocker A1 (review 6572040007): tests/test_checkout_tree_source.py:349,380,414 gated_scan/pin_gated_scan/scope_gated_scan reject progress kwargs.
