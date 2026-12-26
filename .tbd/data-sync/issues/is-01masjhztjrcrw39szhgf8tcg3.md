---
type: is
id: is-01masjhztjrcrw39szhgf8tcg3
title: Activity says 'Updated just now' over an empty feed while the server is down
kind: bug
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
created_at: 2026-12-26T16:22:18.194Z
updated_at: 2026-12-26T16:22:18.194Z
---
Seen in Chromium on 71b88c372 and on the fixes stack above it: with Metabrowser's server stopped, the Activity page shows 'Updated just now' above an empty feed. Found by the whole-stack review of pull request 1257; not caused by the fixes stack.
