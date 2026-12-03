---
type: is
id: is-01m8yp3gyk92h1qge8rv8zb9mb
title: Update Mermaid’s DOMPurify dependency for the npm audit advisory
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-03T19:29:07.026Z
updated_at: 2026-12-03T19:29:20.749Z
started_at: 2026-12-03T19:29:20.747Z
---
GitHub main run 47184454168 lint job 144532415329 fails npm audit for GHSA-qm7q-q8h9-jg8q. The advisory lists 3.4.18 as the patched minimum; the package was published 2026-11-14 and clears the 14-day release cool-off. Update the existing dependency through the lock and rebuild any shipped Markdown/Mermaid assets, keeping the npm audit gate unchanged. Verify the shipped browser assets and the locked npm audit.
