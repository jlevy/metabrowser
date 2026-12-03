---
type: is
id: is-01m8yppwqe3fee95dqjs5fdcqe
title: Keep Mermaid sanitizer options under host control
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-03T19:39:41.671Z
updated_at: 2026-12-03T19:41:00.992Z
started_at: 2026-12-03T19:41:00.991Z
---
Metabrowser main audit detected GHSA-qm7q-q8h9-jg8q. Pin the aged patched DOMPurify release in package-lock and protect DOMPurify configuration through the existing KPress host boundary until the prebuilt Mermaid dependency can be updated. Validate both the browser path and the npm audit.
