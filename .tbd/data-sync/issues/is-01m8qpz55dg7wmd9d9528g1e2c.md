---
type: is
id: is-01m8qpz55dg7wmd9d9528g1e2c
title: Box pull navigation refresh failures and truncated results
kind: bug
status: in_progress
priority: 3
version: 3
spec_path: docs/design-system.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-01T02:29:31.436Z
updated_at: 2026-12-01T02:44:16.231Z
started_at: 2026-12-01T02:29:56.855Z
---
The Pulls navigation already uses shared delayed spinners for the initial fetch and paging. Its plain count and age span also paints refresh failures and truncated-results warnings. Use the compact notice and remedy affordance appropriate to the navigation pane for those two conditions. Keep counts, freshness, passive connection metadata, and background refresh feedback in their existing locations. Confirm behavior and reflow at a narrow width.
