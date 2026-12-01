---
type: is
id: is-01m8skph5xngnkcrrm5z4q9xqd
title: Conformance asserts semantics and bounds, and goldens name no provider
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8skpg75k6ade0gc547my2e0
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T20:10:51.965Z
updated_at: 2026-12-01T23:12:42.360Z
started_at: 2026-12-01T23:10:54.328Z
---
Plan step 0.2. Python-exact values move to tests/test_python_inventory_provider.py; tests/test_inventory_provider_contract.py asserts meaning and bounds for every factory (#508's idea, rebuilt). The two goldens that print the provider's name match it as [PROVIDER], and one pin golden per installed provider prints it (claude/mb-groundwork-2-test-provider, f3b17e199). Comes second so every later Phase 0 step adds semantic cases. Needs nothing from fdu.
