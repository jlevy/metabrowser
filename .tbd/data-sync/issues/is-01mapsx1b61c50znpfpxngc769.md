---
type: is
id: is-01mapsx1b61c50znpfpxngc769
title: Git author identities keep a loading skeleton after their read fails
kind: bug
status: in_progress
priority: 2
version: 2
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappvjykq0yf1sgjxap80h0n
hold: null
hold_until: null
created_at: 2026-12-25T14:32:56.934Z
updated_at: 2026-12-25T14:33:18.365Z
started_at: 2026-12-25T14:33:18.365Z
---
contributors-model.js loaded = identityItems.length > 0 and contributors-view.js paints the skeleton whenever not loaded. Reproduced 2026-12-25 with an HTTP 500 and with progress.state failed. Fix: an explicit loading/ready/unavailable status.
