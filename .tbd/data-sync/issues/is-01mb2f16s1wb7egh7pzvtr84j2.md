---
type: is
id: is-01mb2f16s1wb7egh7pzvtr84j2
title: "CI flake: test_ref_selector_pulls_chrome.py timed out waiting for window.__asks > 2"
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-30T03:13:52.416Z
updated_at: 2026-12-30T03:13:52.416Z
---
Observed once on PR #1309 run 52667971261 (chrome 3.13 7/8): tests/dom/ref-selector-pulls-chrome.mjs:453 timed out waiting for window.__asks > 2 && !loading && !filterPending && aria-busy === 'false'.
