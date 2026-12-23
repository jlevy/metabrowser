---
type: is
id: is-01maj81fbjwy73r5rk88g76csz
title: Harden cache/probe.py _probe_locks against concurrent sweep_staging orphan lock cleanup
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-23T20:03:50.255Z
updated_at: 2026-12-23T20:03:50.255Z
---
Pre-existing race noted in PR #1152 Review A (A3): src/metabrowser/cache/probe.py:114-147 creates locks/staging/{entry}-flock.lock via raw open_private_file without a matching staging/{entry}-flock directory and unlocks before _Child finishes, leaving a cross-process window against another process's sweep_staging -> _remove_orphan_lock_files.
