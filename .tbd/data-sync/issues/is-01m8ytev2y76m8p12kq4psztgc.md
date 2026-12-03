---
type: is
id: is-01m8ytev2y76m8p12kq4psztgc
title: Recover Codex model attribution across tail boundaries
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
labels:
  - streaming
dependencies: []
parent_id: is-01m8ys9sgzqx5p3vtmr56ffr7q
review: null
created_at: 2026-12-03T20:45:12.157Z
updated_at: 2026-12-03T20:46:51.445Z
closed_at: 2026-12-03T20:46:51.444Z
close_reason: Exact-turn lookup and late-context repair verified by synthetic tests and a live 64-rollout scan.
resolution: null
duplicate_of: null
---
Resolve usage by recorded thread and turn, including indexed context before the bounded tail. Validate model switches and late or stale metadata without guessing.
