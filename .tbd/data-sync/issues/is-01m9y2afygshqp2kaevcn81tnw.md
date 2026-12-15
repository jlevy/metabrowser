---
type: is
id: is-01m9y2afygshqp2kaevcn81tnw
title: "Phase 4 (optional): Cloud-agent NFS HOME auto-relocation and ~/.config DirLock"
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-15T23:59:05.679Z
updated_at: 2026-12-15T23:59:05.679Z
---
Optional orthogonal follow-up from plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md (SC-4) after Phases 1-3 shipped in PRs #1126, #1127, and #1129: add read-only OS mount-locality detection (macOS statfs MNT_LOCAL, Linux /proc/self/mountinfo with >=), auto-relocate non-local default ~/.cache/metabrowser to local 0700 temp cache (or :memory: degraded fallback), and replace flock on ~/.config/metabrowser/ (recent_targets.py, user_settings.py) with DirLock.
