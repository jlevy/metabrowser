---
type: is
id: is-01m91fmm225zz7ab2p4dh4qx1f
title: Keep linked-worktree quality checks from replacing shared dependencies
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m8sfws6p3xkv7d7faaqp3rvd
created_at: 2026-12-04T21:33:50.528Z
updated_at: 2026-12-04T21:33:50.528Z
---
A documentation-only pre-push check for PR #1097 ran npm ci against a linked node_modules and emptied the originating worktree target. uv also replaced the shared editable install with the child checkout. Both original environments were restored from identical locked artifacts. Make the standard linked-worktree setup keep writable install state private or re-use verified immutable dependencies without mutating another checkout. Time the pre-push path under normal and busy local conditions. Preserve the complete CI gate.
