---
type: is
id: is-01m8qtm2rr1ysqwt9gn1yz3q9s
title: Diagnose the intermittent Chrome type-scale PR fixture timeout
kind: bug
status: open
priority: 3
version: 4
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-12-01T03:33:22.840Z
updated_at: 2026-12-01T03:36:03.464Z
started_at: 2026-12-01T03:36:00.401Z
---
A second native Setup push-gate run at b7b00651 passed 99 Chrome cases but the type-scale probe timed out at its first header/sidebar selector in tests/dom/type-scale-chrome.mjs before any typography assertion. That exact full Setup verification previously passed, and the stack-status branch completed this probe during its own verification. Investigate test navigation and hydration readiness under load and retain the existing typography assertions and production deadlines.

## Notes

Exact native Setup b7b00651 isolated type-scale probe passed in 11.02 s. Astra inspected the retained failed fixture: Chrome booted in 865 ms and PR 7 refresh completed in 276 ms, but the fake GitHub log had no list/catalog fetch. Initial failure combines the PR header and the first Pulls row in one DOM wait, so it did not identify which was absent. No missing action or production cause demonstrated. When addressing, add bounded failure context for shell readiness, active tab, each selector and visible error, then diagnose; preserve existing 30-second step and 120-second test bounds.
