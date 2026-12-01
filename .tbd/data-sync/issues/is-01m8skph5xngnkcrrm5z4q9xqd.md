---
type: is
id: is-01m8skph5xngnkcrrm5z4q9xqd
title: Conformance asserts semantics and bounds, and goldens name no provider
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
labels: []
dependencies: []
parent_id: is-01m8skpf742kp874gwbn3yf6qf
created_at: 2026-12-01T20:10:51.965Z
updated_at: 2026-12-01T20:10:51.965Z
---
Python-exact values move to tests/test_python_inventory_provider.py; the registry asserts meaning and bounds (#508's idea). Goldens that print the provider name match [PROVIDER]; one pin golden per installed provider (f3b17e199 on claude/mb-groundwork-2-test-provider). Plan step 0.4.
