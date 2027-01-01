---
type: is
id: is-01m9y2afygshqp2kaevcn81tnw
title: "Phase 1: OS filesystem/mount-locality detector, Doctor Cache filesystem check with reconfiguration advice, NFS cache relocation, and ~/.config DirLock"
kind: task
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb508g3y2htz5c80hebd1qsy
parent_id: is-01mb507sc0p0kb28h8qjsyr9yq
hold: null
hold_until: null
review: null
created_at: 2026-12-15T23:59:05.679Z
updated_at: 2027-01-01T01:03:16.265Z
started_at: 2026-12-31T03:43:07.186Z
closed_at: 2027-01-01T01:03:16.265Z
close_reason: "Merged to main in PR #1355 (Stack #1364, commit 12eaba519)"
resolution: null
duplicate_of: null
---
Optional orthogonal follow-up from plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md (SC-4) after Phases 1-3 shipped in PRs #1126, #1127, and #1129: add read-only OS mount-locality detection (macOS statfs MNT_LOCAL, Linux /proc/self/mountinfo with >=), auto-relocate non-local default ~/.cache/metabrowser to local 0700 temp cache (or :memory: degraded fallback), and replace flock on ~/.config/metabrowser/ (recent_targets.py, user_settings.py) with DirLock.
