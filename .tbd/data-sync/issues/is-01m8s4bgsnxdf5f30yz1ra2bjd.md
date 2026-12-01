---
type: is
id: is-01m8s4bgsnxdf5f30yz1ra2bjd
title: Make the GitHub timeout event-log fixture wait for its stderr marker
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-12-01T15:42:42.481Z
updated_at: 2026-12-01T15:42:44.791Z
started_at: 2026-12-01T15:42:44.788Z
---
The reviewed typography branch pre-push failed in the unchanged gh timeout event-log test. Under host load the fake shell was not shown to have written its stderr marker before the 0.5 s finish timeout. Use the established test-only readiness handshake, preserve the actual production deadline and event assertions, and prove the test repairs the delayed-start case.
