---
type: is
id: is-01m7ey9je129nf26eetwfy67c7
title: server.py keeps compatibility shims AGENTS.md forbids
kind: bug
status: open
priority: 3
version: 3
spec_path: null
labels: []
dependencies: []
parent_id: is-01m7ey9fq9v53mp3c974mg2d89
created_at: 2026-11-15T06:28:41.024Z
updated_at: 2026-12-27T15:43:53.110Z
---
server.py carries __all__ re-exports and a ROOT_DIR proxy kept for compatibility. AGENTS.md forbids speculative compatibility layers; name the consumer or remove them.
