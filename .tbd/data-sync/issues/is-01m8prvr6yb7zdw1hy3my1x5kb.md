---
type: is
id: is-01m8prvr6yb7zdw1hy3my1x5kb
title: Give only the PyPI promotion job trusted-publisher authority
kind: task
status: open
priority: 2
version: 1
labels:
  - release
dependencies: []
created_at: 2026-11-30T17:43:22.588Z
updated_at: 2026-11-30T17:43:22.588Z
---
The current tag workflow grants id-token: write to the job that installs locked dependencies, builds, verifies, and uploads. Follow the tbd release engineering and CI guidance by using a read-only build and validation job, a digest-verified artifact manifest, and a dedicated environment-scoped OIDC promotion job that uploads those same bytes. Rehearse the exact tag/commit, artifact identity, and partial-publish recovery before enabling the updated route. Keep this separate from the already tagged 0.15.0 publish run.
