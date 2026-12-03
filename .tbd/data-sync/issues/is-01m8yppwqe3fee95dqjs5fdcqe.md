---
type: is
id: is-01m8yppwqe3fee95dqjs5fdcqe
title: Keep Mermaid sanitizer options under host control
kind: bug
status: closed
priority: 1
version: 3
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-03T19:39:41.671Z
updated_at: 2026-12-03T20:10:28.333Z
started_at: 2026-12-03T19:41:00.991Z
closed_at: 2026-12-03T20:10:28.332Z
close_reason: "Merged Metabrowser #1051. DOMPurify 3.4.18 is verified in the npm lock, and the shipped Mermaid bundle protects sanitizer config through the host. The full candidate CI, local browser asset checks, and npm audit passed. The embedded dependency replacement remains tracked by mb-krgo."
resolution: null
duplicate_of: null
---
Metabrowser main audit detected GHSA-qm7q-q8h9-jg8q. Pin the aged patched DOMPurify release in package-lock and protect DOMPurify configuration through the existing KPress host boundary until the prebuilt Mermaid dependency can be updated. Validate both the browser path and the npm audit.
