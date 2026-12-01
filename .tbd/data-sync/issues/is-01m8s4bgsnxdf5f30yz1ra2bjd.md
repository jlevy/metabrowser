---
type: is
id: is-01m8s4bgsnxdf5f30yz1ra2bjd
title: Make the GitHub timeout event-log fixture wait for its stderr marker
kind: bug
status: in_progress
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-12-01T15:42:42.481Z
updated_at: 2026-12-01T18:21:24.582Z
started_at: 2026-12-01T15:42:44.788Z
---
The reviewed typography branch pre-push failed in the unchanged gh timeout event-log test. Under host load the fake shell was not shown to have written its stderr marker before the 0.5 s finish timeout. Use the established test-only readiness handshake, preserve the actual production deadline and event assertions, and prove the test repairs the delayed-start case.

## Notes

Normal local commit 173c790dbdd2c92a83defc053461640cb04c0b99 contains Astra-reviewed test blob 245fcf14a29e99c2c84693ec0100a0d7b06c8918. The delayed original fixture failed on the empty marker. Both corrected cases passed, and 49 focused tests, Ruff, scoped type checking, and normal commit hooks passed. The guided PR body and exact proof are prepared. Full verification, normal push, and hosted checks remain.
