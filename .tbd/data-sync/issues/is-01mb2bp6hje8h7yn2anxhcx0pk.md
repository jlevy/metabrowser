---
type: is
id: is-01mb2bp6hje8h7yn2anxhcx0pk
title: "Flaky CI chrome test: pulse-chrome.mjs:400 visibleAxisTicks.length >= 3"
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-30T02:15:26.001Z
updated_at: 2026-12-30T02:15:26.001Z
---
Observed on CI run 52659642032 (chrome 3.13, 2/8) in tests/test_pulse_chrome.py::test_pulse_tab_bands_releases_refs_themes_and_isolation_in_chrome: assert.ok(light.visibleAxisTicks.length >= 3) at tests/dom/pulse-chrome.mjs:400. Passed locally in 29.8s; reach(github_pulse_ready) does not wait for visibleAxisTicks/ResizeObserver layout.
