---
type: is
id: is-01m8wpk9pvp8v6ckrqp4f5feqd
title: Prepare source-pinned hosted CLI make verify without local disk growth
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8s3chqd6ywj42jg434p2gnj
hold: null
hold_until: null
created_at: 2026-12-03T00:59:15.034Z
updated_at: 2026-12-03T00:59:33.198Z
started_at: 2026-12-03T00:59:33.197Z
---
Prepare an isolated branch-only GitHub Actions verifier for a settled full CLI source SHA. Reuse current CI action, uv, Node, and official Ubuntu/Chrome bootstrap; keep the token read-only, the performance campaign on a separate runner, and product workflows untouched. The initial publication must remain inert until the release owner supplies the settled source pin. Preserve source/workflow/run identity, full make verify output, result, and artifact digests. No tag, release, or production restart.
