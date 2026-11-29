---
type: is
id: is-01m8jvqtar7d98dexc6420bz7m
title: Run exact hosted full verify for Values pagination bugfix
kind: task
status: in_progress
priority: 1
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-29T05:16:41.672Z
updated_at: 2026-11-29T05:16:54.052Z
started_at: 2026-11-29T05:16:54.050Z
---
Prepare only an isolated Values verification worktree and single-job driver copied from verified f53d0b82ce1181b1f61dec5716908a5e3bce2566. Wait for the coordinator final remote-matched codex/values-branch-pagination source SHA before pinning, committing, pushing or launching. Then run the exact full make verify job, report run ID immediately, watch complete result and preserve durable evidence. No product, main, stable tag, existing workflow branch, or native mutations.
