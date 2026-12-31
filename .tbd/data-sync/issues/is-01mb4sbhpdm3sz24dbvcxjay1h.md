---
type: is
id: is-01mb4sbhpdm3sz24dbvcxjay1h
title: "Flake: test_view_header_chrome.py root 1400px light header moved 30 px under CI load"
kind: bug
status: in_progress
priority: 3
version: 3
delegate: antigravity-1a0b3e4c@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-31T00:52:45.900Z
updated_at: 2026-12-31T08:52:56.020Z
started_at: 2026-12-31T05:54:27.927Z
---
Observed intermittently in CI chrome (3.13, 8/8) on PRs #1344 and #1345: AssertionError: root 1400px light {hour|pending}: header moved 30 px (tests/test_view_header_chrome.py:599). Passed cleanly on rerun without code changes.

## Notes

Closed PR #1362 as superseded by PR #1356 (commit 34fec9f58 / mb-4lya, currently running CI on 0587f580e). Close mb-zy93 once #1356 lands on main.
