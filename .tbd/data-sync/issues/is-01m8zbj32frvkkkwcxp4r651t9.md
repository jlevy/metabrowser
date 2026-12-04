---
type: is
id: is-01m8zbj32frvkkkwcxp4r651t9
title: Make Git ref freshness and memo admission one observation
kind: task
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z21dggyxv1pfh3x1n1vwr2
hold: null
hold_until: null
created_at: 2026-12-04T01:44:04.430Z
updated_at: 2026-12-04T01:44:29.177Z
started_at: 2026-12-04T01:44:29.176Z
---
Use one checkout/mirror read boundary to bind Git ref rows, origin fetch metadata, and memo eligibility. A read that crosses a change must never claim a newer completion for older rows or enter the memo under a mismatched generation. Represent read uncertainty separately from actual refresh activity. Reuse existing Git ref fingerprints, HTTP memoization, request deadlines, and shared operational status where they apply. Keep release remediation and broad refresh abstractions independent.
