---
type: is
id: is-01mb4sbhpdm3sz24dbvcxjay1h
title: "Flake: test_view_header_chrome.py root 1400px light header moved 30 px under CI load"
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-31T00:52:45.900Z
updated_at: 2026-12-31T00:52:45.900Z
---
Observed intermittently in CI chrome (3.13, 8/8) on PRs #1344 and #1345: AssertionError: root 1400px light {hour|pending}: header moved 30 px (tests/test_view_header_chrome.py:599). Passed cleanly on rerun without code changes.
