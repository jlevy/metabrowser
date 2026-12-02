---
type: is
id: is-01m8prvr6yb7zdw1hy3my1x5kb
title: Give only the PyPI promotion job trusted-publisher authority
kind: task
status: in_progress
priority: 2
version: 4
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46472439463
    at: 2026-12-01T20:16:24.711Z
delegate: codex@spud10.local
labels:
  - release
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-30T17:43:22.588Z
updated_at: 2026-12-01T20:16:24.713Z
started_at: 2026-12-01T20:16:16.968Z
---
The current tag workflow grants id-token: write to the job that installs locked dependencies, builds, verifies, and uploads. Follow the tbd release engineering and CI guidance by using a read-only build and validation job, a digest-verified artifact manifest, and a dedicated environment-scoped OIDC promotion job that uploads those same bytes. Rehearse the exact tag/commit, artifact identity, and partial-publish recovery before enabling the updated route. Keep this separate from the already tagged 0.15.0 publish run.

## Notes

Astra reviewed the v0.15.0 publish run: the serialized verify consumed 35m21s of 35m55s. Stage 1 isolates read-only build and verification from environment-scoped PyPI OIDC, retaining the full current gate, exact tag and commit, and immutable manifest and archive identities. Rehearse absent and partial publication using those same bytes. Stage 2 fans out the exact-tag checks using existing release scope and requires every lint, audit, unit, serial, golden, Chrome, distribution and installed-wheel result before promotion. Cover the workflow DAG and permissions contract, extra/missing archive and manifest mismatch, and the difference between a performed npm audit and registry failure. Projected parallel wall time remains unmeasured. Keep both changes out of an already-tagged release.
