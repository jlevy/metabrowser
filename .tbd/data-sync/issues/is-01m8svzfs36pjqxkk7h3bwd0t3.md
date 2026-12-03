---
type: is
id: is-01m8svzfs36pjqxkk7h3bwd0t3
title: CI selected-conversation test checks the store queue before registration
kind: bug
status: open
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47062992298/job/144102962457
    at: 2026-12-03T08:17:06.371Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8d3253fqnbq74axkcc43p4k
hold: null
hold_until: null
created_at: 2026-12-01T22:35:34.048Z
updated_at: 2026-12-03T08:17:07.141Z
started_at: 2026-12-03T08:17:00.885Z
---
Main CI run 46742322061, head e37ddaf90, failed test_selected_conversation_can_publish_while_checkout_acquisition_holds_its_turn in 3.14t with the store waiter queue still empty immediately after HTTP 202. Coordinate the test on the waiter lifecycle and verify the invariants.
