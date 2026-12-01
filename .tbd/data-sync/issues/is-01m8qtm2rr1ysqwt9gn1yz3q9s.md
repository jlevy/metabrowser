---
type: is
id: is-01m8qtm2rr1ysqwt9gn1yz3q9s
title: Make the Chrome type-scale probe wait for a ready PR fixture
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
created_at: 2026-12-01T03:33:22.840Z
updated_at: 2026-12-01T03:33:22.840Z
---
A second native Setup push-gate run at b7b00651 passed 99 Chrome cases but the type-scale probe timed out at its first header/sidebar selector in tests/dom/type-scale-chrome.mjs before any typography assertion. That exact full Setup verification previously passed, and the stack-status branch completed this probe during its own verification. Investigate test navigation and hydration readiness under load and retain the existing typography assertions and production deadlines.
