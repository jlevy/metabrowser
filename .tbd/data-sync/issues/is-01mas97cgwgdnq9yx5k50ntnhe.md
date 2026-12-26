---
type: is
id: is-01mas97cgwgdnq9yx5k50ntnhe
title: Replace separate status dot with mirrored status-colored Cloud icon (solid green / solid yellow / red outline / slashed manual offline)
kind: feature
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
created_at: 2026-12-26T13:39:13.562Z
updated_at: 2026-12-26T13:39:41.867Z
started_at: 2026-12-26T13:39:41.866Z
---
Replace the redundant cloud + separate status dot with one custom horizontally mirrored cloud icon (smaller lobe on the left) that carries status directly by fill, stroke, and slash: solid green when online, solid yellow/amber when degraded or experiencing latency/issues, red-bordered hollow cloud (no slash) when passively offline/disconnected, and red-bordered hollow cloud with diagonal slash when actively in Work Offline mode. Use the same status cloud icon in the Cloud Status popover badge beside the Work offline toggle, and remove the separate status circle.
