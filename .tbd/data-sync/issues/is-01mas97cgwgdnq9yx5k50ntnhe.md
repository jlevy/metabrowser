---
type: is
id: is-01mas97cgwgdnq9yx5k50ntnhe
title: Replace separate status dot with mirrored status-colored Cloud icon (solid green / solid yellow / red outline / slashed manual offline)
kind: feature
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-26T13:39:13.562Z
updated_at: 2026-12-27T12:45:08.695Z
started_at: 2026-12-26T13:39:41.866Z
closed_at: 2026-12-27T12:45:08.695Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Replace the redundant cloud + separate status dot with one custom horizontally mirrored cloud icon (smaller lobe on the left) that carries status directly by fill, stroke, and slash: solid green when online, solid yellow/amber when degraded or experiencing latency/issues, red-bordered hollow cloud (no slash) when passively offline/disconnected, and red-bordered hollow cloud with diagonal slash when actively in Work Offline mode. Use the same status cloud icon in the Cloud Status popover badge beside the Work offline toggle, and remove the separate status circle.

## Notes

Includes header ordering refinement: inside #nav-network-btn put meters on the LEFT and mirrored status cloud on the RIGHT; in .app-header place #nav-refresh to the RIGHT of #nav-network-btn (before #settings-control). Delegated to visual subagent with mb-1n29 and mb-wg21.
